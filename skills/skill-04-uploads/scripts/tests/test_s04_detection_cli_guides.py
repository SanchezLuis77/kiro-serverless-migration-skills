"""
Detección de endpoints de upload, CLI y guías del Skill 04.
"""
import json
import re
import shutil
import sys
import unicodedata

import pytest

import generate_uploads as gu
from _test_support import policy
from _test_support.markdown_text import fold, is_fence, markdown_sections
from s04_support import BUCKET, run_generator


def manifest_with(*endpoints, module="mod"):
    return {"modules": [{"name": module, "endpoints": list(endpoints)}]}


def endpoint(id_, method, path, antipatterns=()):
    return {"id": id_, "method": method, "path": path,
            "anti_patterns": [{"code": c} for c in antipatterns]}


def detect(manifest, tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    loader = gu.ManifestLoader(path)
    return loader.extract_upload_endpoints(loader.load())


# ---------------------------------------------------------------------------
# Detección
# ---------------------------------------------------------------------------

def test_endpoint_with_the_filesystem_antipattern_is_detected(tmp_path):
    found = detect(manifest_with(endpoint("m.f", "POST", "/api/x/guardar", ["AP-local-filesystem"])), tmp_path)
    assert [(e["endpoint_id"], e["has_antipattern"]) for e in found] == [("m.f", True)]


@pytest.mark.parametrize("path", ["/api/x/adjunto", "/api/x/UPLOAD", "/api/x/archivo", "/api/x/file", "/api/x/attach"])
def test_post_with_an_upload_hint_in_the_path_is_detected(tmp_path, path):
    found = detect(manifest_with(endpoint("m.f", "POST", path)), tmp_path)
    assert [(e["endpoint_id"], e["has_antipattern"]) for e in found] == [("m.f", False)]


@pytest.mark.parametrize("method", ["GET", "DELETE", "PUT"])
def test_non_post_methods_are_only_detected_through_the_antipattern(tmp_path, method):
    assert detect(manifest_with(endpoint("m.f", method, "/api/x/adjunto")), tmp_path) == []


def test_unrelated_endpoints_are_not_detected(tmp_path):
    manifest = manifest_with(
        endpoint("m.a", "GET", "/api/x"), endpoint("m.b", "POST", "/api/x/clientes"),
        endpoint("m.c", "POST", "/api/x", ["AP-token-blacklist"]),
    )
    assert detect(manifest, tmp_path) == []


def test_reference_monolith_has_exactly_one_upload_endpoint_found_by_the_antipattern(manifest_path, tmp_path):
    """
    Enlaza con la corrección del Skill 01: el manifiesto ahora conserva AP-local-filesystem, así que
    el endpoint se detecta por el anti-patrón y no solo por la heurística del nombre de la ruta.
    """
    loader = gu.ManifestLoader(manifest_path)
    found = loader.extract_upload_endpoints(loader.load())
    assert [(e["endpoint_id"], e["has_antipattern"]) for e in found] == [("transacciones.subir_adjunto", True)]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def test_missing_manifest_exits_with_1(tmp_path):
    assert run_generator(tmp_path / "no.json", tmp_path / "out").returncode == 1


def test_manifest_without_modules_exits_with_1(tmp_path):
    broken = tmp_path / "m.json"
    broken.write_text(json.dumps({"metadata": {}}), encoding="utf-8")
    assert run_generator(broken, tmp_path / "out").returncode == 1


def test_no_upload_endpoints_exits_with_2_and_writes_nothing(tmp_path):
    clean = tmp_path / "m.json"
    clean.write_text(json.dumps(manifest_with(endpoint("m.a", "GET", "/api/x"))), encoding="utf-8")
    out = tmp_path / "out"
    assert run_generator(clean, out).returncode == 2
    assert not out.exists()


def test_success_writes_the_documented_files(generated):
    produced = {str(p.relative_to(generated)).replace("\\", "/") for p in generated.rglob("*") if p.is_file()}
    # design.md, «Skill 04, contrato»: las seis rutas anteriores y STORAGE_STRATEGY_EVALUATION.md (R13.1, R13.4).
    assert produced == {
        "template-s3.yaml", "template-presigned-lambda.yaml", "MIGRATION_GUIDE.md", "DEPLOYMENT_GUIDE.md",
        "presigned-function/lambda_function.py", "presigned-function/requirements.txt",
        "STORAGE_STRATEGY_EVALUATION.md",
    }


def _all_text(directory):
    """Contenido de cada archivo de `directory` por ruta relativa (UTF-8; los saltos de línea se normalizan al leer)."""
    return {str(p.relative_to(directory)).replace("\\", "/"): p.read_text(encoding="utf-8")
            for p in directory.rglob("*") if p.is_file()}


def _normalized_files(directory):
    """
    Contenido de cada archivo de `directory` sin las líneas que dependen del reloj: solo la que empieza por
    `Fecha de generación:` (D-16), de modo que la prueba no dependa de la medianoche UTC.
    """
    return {
        name: re.sub(r"^Fecha de generación:.*$", "Fecha de generación: <fecha>", text, flags=re.MULTILINE)
        for name, text in _all_text(directory).items()
    }


def test_same_inputs_produce_the_same_files(tmp_path, manifest_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert run_generator(manifest_path, a).returncode == 0
    assert run_generator(manifest_path, b).returncode == 0
    assert _normalized_files(a) == _normalized_files(b)


def test_lambda_requirements_only_list_what_the_runtime_does_not_provide(generated):
    """boto3 ya viene en el runtime de Lambda; el handler no usa nada más fuera de la biblioteca estándar."""
    text = (generated / "presigned-function" / "requirements.txt").read_text(encoding="utf-8")
    assert [line.split(">")[0].split("=")[0] for line in text.split() if line] == ["boto3"]


# ---------------------------------------------------------------------------
# Guías: deben describir lo que el handler realmente hace
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def migration_guide(generated):
    return (generated / "MIGRATION_GUIDE.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def deployment_guide(generated):
    return (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")


def test_migration_guide_describes_a_post_upload_to_s3(migration_guide):
    after = migration_guide.split("## Flujo DESPUÉS")[1].split("## Implementación")[0]
    assert "new FormData()" in after
    assert "Object.entries(fields)" in after or "fields" in after
    assert "method: 'POST'" in after
    assert "method: 'PUT'" not in after


def test_migration_guide_sends_the_file_as_the_last_form_field(migration_guide):
    """S3 ignora los campos que van después de 'file': el archivo debe agregarse al final."""
    after = migration_guide.split("## Flujo DESPUÉS")[1].split("## Implementación")[0]
    assert after.index("formData.append('file', file)") > after.index("formData.append(name, value)")


def test_no_guide_mentions_put_uploads_or_the_unsupported_parameter(migration_guide, deployment_guide):
    for text in (migration_guide, deployment_guide):
        assert "ContentLengthRange" not in text
        assert not re.search(r"curl -X PUT|xhr\.open\('PUT'|method: 'PUT'", text)


def test_deployment_guide_tests_the_upload_with_form_fields(deployment_guide):
    assert "curl -X POST" in deployment_guide or "curl -s -X POST" in deployment_guide
    assert "-F" in deployment_guide


def test_guides_use_the_real_presign_route_not_an_invented_one(migration_guide, deployment_guide):
    for text in (migration_guide, deployment_guide):
        assert "/adjunto/upload-url" not in text


def test_migration_guide_matches_the_configured_limits(tmp_path, manifest_path):
    out = tmp_path / "limits"
    proc = run_generator(manifest_path, out, "--max-file-size", "5", "--allowed-extensions", "pdf,png")
    assert proc.returncode == 0
    guide = (out / "MIGRATION_GUIDE.md").read_text(encoding="utf-8")
    assert "MAX_FILE_SIZE_MB = 5" in guide
    assert "['pdf', 'png']" in guide
    assert "'docx'" not in guide


def test_migration_guide_lists_the_detected_endpoints(migration_guide):
    assert "[POST] /api/transacciones/{orden_id}/adjunto" in migration_guide


# ===========================================================================
# Tarea 13.8 (rojo): guías con el cambio de contrato, `AuthorizerFunctionArn` y las advertencias (R14.7, R28.4, R28.5)
#
# Se prueba contra el DISEÑO (design.md, «Skill 04, contrato») y las decisiones aprobadas del investigador, no contra
# el texto actual de las guías:
#   - «dos pasos» (pedir el POST firmado y subir a S3); el registro del archivo en el backend se describe aparte, y
#     ninguna salida habla de «3 pasos» o «tres pasos» para el flujo de subida.
#   - Las guías no suman costos en dólares: remiten a STORAGE_STRATEGY_EVALUATION.md, que cita fuente y fecha.
#   - D-16: una línea `Fecha de generación: AAAA-MM-DD` (solo la fecha) en cada guía y ninguna otra marca de tiempo.
#   - `--allowed-origins` por defecto es `https://localhost:3000,https://example.com`; las guías no llevan `tu-app.com`.
#   - Un origen `*` emite una advertencia en la consola y en las dos guías (R14.3, coordinado con la tarea 13.4).
#   - Las guías llevan los textos canónicos de `_test_support/policy.py` (los mismos que comprueban los Skills 01 a 03).
#   - Los archivos se escriben en UTF-8 sin BOM y con saltos LF (como el Skill 03), para que la salida no cambie con el
#     sistema operativo y las Plantillas_Referencia se puedan comparar byte a byte (R24.3).
# ===========================================================================

GUIDES = ["MIGRATION_GUIDE.md", "DEPLOYMENT_GUIDE.md"]

#: D-16: las marcas de tiempo van solo en líneas que empiezan por este prefijo (`test_determinism.py`).
TIMESTAMP_PREFIX = "Fecha de generación:"
_LEGACY_TIMESTAMP = re.compile(r"^[\W_]*(?:Generado|Fecha(?: de generaci[oó]n)?)\W*:")

#: Descripciones del flujo de subida con tres pasos (decisión: el lenguaje unificado es «dos pasos»).
THREE_STEPS = re.compile(r"\b(?:3|tres)\s+(?:pasos|requests|solicitudes|peticiones)\b", re.IGNORECASE)

#: Cifras de costo (por ejemplo `$0.23`, `~$4.83/mes`, `10 USD`, `5 dólares`) fuera de los bloques de código.
MONEY_FIGURE = re.compile(r"\$\s?\d|\bUSD\s?\d|\d\s?USD\b|\d\s?d[oó]lares|/\s?mes\b", re.IGNORECASE)

#: Un `*` solo (el comodín de CORS), no un énfasis de Markdown ni `https://*.ejemplo.com`.
_BARE_WILDCARD = re.compile(r"(?<![\w*.])\*(?![\w*.])")


def _lf(text):
    return text.replace("\r\n", "\n")


def _guide(directory, name):
    return (directory / name).read_text(encoding="utf-8")


def _commands(markdown):
    """Órdenes de los bloques de código: (línea, texto), con las continuaciones `\\` unidas y sin comentarios."""
    commands, in_fence, pending, start = [], False, "", 0
    for number, raw in enumerate(_lf(markdown).split("\n"), start=1):
        if is_fence(raw):
            in_fence, pending = not in_fence, ""
            continue
        if not in_fence:
            continue
        text = raw.strip()
        if not pending:
            start = number
        if text.endswith("\\"):
            pending += text[:-1].rstrip() + " "
            continue
        full = (pending + text).strip()
        pending = ""
        if full and not full.startswith("#"):
            commands.append((start, full))
    return commands


def _prose(markdown):
    """El texto de la guía sin los bloques de código (cada bloque se reemplaza por una línea en blanco)."""
    kept, in_fence = [], False
    for line in _lf(markdown).split("\n"):
        if is_fence(line):
            in_fence = not in_fence
            kept.append("")
        elif not in_fence:
            kept.append(line)
    return "\n".join(kept)


def _paragraphs(text):
    """Párrafos (separados por líneas en blanco) con los espacios y saltos de línea colapsados."""
    return [" ".join(block.split()) for block in re.split(r"\n\s*\n", _lf(text)) if block.strip()]


def _wildcard_warnings(text):
    """
    Párrafos que advierten del origen `*`: nombran la advertencia, el comodín y CORS u orígenes. Las expresiones evitan
    las letras con tilde para tolerar la consola de Windows, que no las conserva.
    """
    found = []
    for paragraph in _paragraphs(text):
        plain = fold(paragraph.replace("**", ""))
        wildcard = _BARE_WILDCARD.search(plain) or "comod" in plain
        if re.search(r"advertencia|warning", plain) and wildcard and re.search(r"cors|origen|origin", plain):
            found.append(paragraph)
    return found


@pytest.fixture(scope="module")
def default_run(tmp_path_factory, manifest_path):
    """Ejecución con los valores por defecto, con la consola capturada."""
    out = tmp_path_factory.mktemp("s04-console") / "uploads"
    proc = run_generator(manifest_path, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return proc


@pytest.fixture(scope="module", params=["*", "https://localhost:3000,*"], ids=["only-wildcard", "wildcard-among-origins"])
def wildcard_run(request, tmp_path_factory, manifest_path):
    """Ejecución con un origen `*`: la advertencia no detiene la generación (R14.3 pide advertir, no rechazar)."""
    out = tmp_path_factory.mktemp("s04-wildcard") / "uploads"
    proc = run_generator(manifest_path, out, "--allowed-origins", request.param)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return proc, out


@pytest.fixture
def two_outputs(tmp_path, manifest_path):
    """Una salida del generador y una copia exacta: lo único que falta es cambiar lo que cada prueba quiera."""
    first, second = tmp_path / "a", tmp_path / "b"
    assert run_generator(manifest_path, first).returncode == 0
    shutil.copytree(first, second)
    return first, second


# ---------------------------------------------------------------------------
# R27.1, D-16: la marca de tiempo y la reproducibilidad
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("guide", GUIDES)
def test_each_guide_has_one_generation_date_line_that_starts_with_the_agreed_prefix(generated, guide):
    """Una sola línea `Fecha de generación: AAAA-MM-DD` y ninguna otra marca de tiempo (hoy la guía lleva `**Fecha:**`)."""
    lines = [unicodedata.normalize("NFC", line) for line in _lf(_guide(generated, guide)).split("\n")]
    dated = [line for line in lines if line.startswith(TIMESTAMP_PREFIX)]
    assert len(dated) == 1, f"{guide} debe tener una línea que empiece por «{TIMESTAMP_PREFIX}» (D-16); tiene {len(dated)}"
    assert re.fullmatch(rf"{re.escape(TIMESTAMP_PREFIX)}\s*\d{{4}}-\d{{2}}-\d{{2}}\s*", dated[0]), (
        f"la línea «{dated[0][:50]}» no lleva solo la fecha (AAAA-MM-DD)")
    legacy = [line[:60] for line in lines if _LEGACY_TIMESTAMP.match(line) and not line.startswith(TIMESTAMP_PREFIX)]
    assert legacy == [], f"{guide}: marcas de tiempo que no empiezan por «{TIMESTAMP_PREFIX}» (D-16): {legacy}"


@pytest.mark.parametrize("guide", GUIDES)
def test_determinism_check_tolerates_a_day_change_in_the_generation_date(two_outputs, guide):
    """Dos ejecuciones que cruzan la medianoche UTC solo difieren en la línea `Fecha de generación:`."""
    first, second = two_outputs
    path = second / guide
    text = path.read_bytes().decode("utf-8")
    changed = re.sub(r"^Fecha de generación: \d{4}-\d{2}-\d{2}", "Fecha de generación: 2000-01-01", text, flags=re.M)
    assert changed != text, f"{guide} no tiene una línea `Fecha de generación: AAAA-MM-DD` que cambiar (D-16)"
    path.write_bytes(changed.encode("utf-8"))

    assert _normalized_files(first) == _normalized_files(second)


@pytest.mark.parametrize("relative, old, new", [
    ("DEPLOYMENT_GUIDE.md", f"{BUCKET}-dev", "otro-bucket-dev"),
    ("MIGRATION_GUIDE.md", "MAX_FILE_SIZE_MB = 16", "MAX_FILE_SIZE_MB = 17"),
    ("template-s3.yaml", "AWSTemplateFormatVersion: '2010-09-09'", "AWSTemplateFormatVersion: '2000-01-01'"),
])
def test_determinism_check_still_detects_real_differences(two_outputs, relative, old, new):
    """Normalizar la fecha no vuelve ciega la comparación: un cambio en una guía o en una plantilla la rompe."""
    first, second = two_outputs
    path = second / relative
    text = path.read_bytes().decode("utf-8")
    assert old in text, f"{relative} ya no contiene {old!r}: actualizar la prueba"
    path.write_bytes(text.replace(old, new, 1).encode("utf-8"))

    assert _normalized_files(first) != _normalized_files(second)


def test_generated_files_are_utf8_without_bom_and_use_lf_line_endings(generated):
    """Como el Skill 03: `newline="\\n"` al escribir. En Windows, `open(..., "w")` convertiría cada salto en CRLF."""
    offenders = []
    for path in sorted(p for p in generated.rglob("*") if p.is_file()):
        raw = path.read_bytes()
        relative = path.relative_to(generated).as_posix()
        raw.decode("utf-8")
        if raw.startswith(b"\xef\xbb\xbf"):
            offenders.append(f"{relative}: lleva BOM")
        carriage_returns = raw.count(b"\r")
        if carriage_returns:
            offenders.append(f"{relative}: lleva {carriage_returns} CR (saltos CRLF)")
    assert offenders == []


# ---------------------------------------------------------------------------
# R14.7: el cambio de contrato (de multipart/form-data a dos pasos) y el procedimiento para actualizar el cliente
# ---------------------------------------------------------------------------

def test_migration_guide_states_the_contract_change_from_multipart_to_two_steps(migration_guide):
    paragraphs = [fold(p.replace("**", "")) for p in _paragraphs(_prose(migration_guide))]
    assert any("multipart/form-data" in p and "dos pasos" in p and re.search(r"breaking change|cambio de contrato", p)
               for p in paragraphs), (
        "ningún párrafo de MIGRATION_GUIDE.md anuncia el cambio de contrato de `multipart/form-data` a «dos pasos»")


@pytest.mark.parametrize("guide", GUIDES)
def test_no_guide_describes_the_upload_as_three_steps(generated, guide):
    found = [match.group(0) for match in THREE_STEPS.finditer(_guide(generated, guide))]
    assert found == [], f"{guide} describe la subida con tres pasos {found}: el lenguaje unificado es «dos pasos»"


def test_console_does_not_describe_the_upload_as_three_steps(default_run):
    found = [match.group(0) for match in THREE_STEPS.finditer(default_run.stdout + default_run.stderr)]
    assert found == [], f"la consola describe la subida con tres pasos {found}: el lenguaje unificado es «dos pasos»"


def test_migration_guide_has_a_procedure_to_update_the_client(migration_guide):
    """Una sección cuyo título nombra la actualización del cliente y que lista al menos tres pasos (numerados o casillas)."""
    title = (r".*(?:actualiz|procedimiento).*(?:cliente|frontend).*"
             r"|.*(?:cliente|frontend).*(?:actualiz|procedimiento).*")
    sections = markdown_sections(migration_guide, title)
    assert sections, "MIGRATION_GUIDE.md no tiene una sección con el procedimiento para actualizar el cliente"
    steps = [len(re.findall(r"^\s*(?:\d+[.)]|- \[[ xX]\])\s+\S", body, flags=re.MULTILINE)) for body in sections]
    assert max(steps) >= 3, f"el procedimiento para actualizar el cliente lista {max(steps)} pasos (se esperan al menos 3)"


def test_migration_guide_sends_the_token_when_requesting_the_signed_post(migration_guide):
    """El endpoint `/upload-url` ya exige un authorizer (R14.2): el cliente envía el token al pedir el POST firmado."""
    after = migration_guide.split("## Flujo DESPUÉS")[1].split("## Implementación")[0]
    request_step = after.split("new FormData()")[0]
    assert "Authorization" in request_step, "el paso de pedir el POST firmado no envía el encabezado Authorization"


# ---------------------------------------------------------------------------
# R14.2, R14.7: el orden de despliegue y el parámetro `AuthorizerFunctionArn`
# ---------------------------------------------------------------------------

def test_deployment_guide_deploys_the_bucket_first_and_then_the_function_with_the_authorizer_arn(deployment_guide):
    deploys = [text for _, text in _commands(deployment_guide)
               if re.search(r"\b(?:sam|aws\s+cloudformation)\s+deploy\b", text)]
    bucket = next((i for i, text in enumerate(deploys) if "template-s3.yaml" in text), None)
    function = next((i for i, text in enumerate(deploys) if "template-s3.yaml" not in text
                     and (re.search(r"\bsam\s+deploy\b", text) or "template-presigned-lambda.yaml" in text)), None)
    assert bucket is not None, "la guía no despliega template-s3.yaml"
    assert function is not None, "la guía no despliega la función de POST prefirmado (`sam deploy`)"
    assert bucket < function, "la guía debe desplegar el bucket (S3) antes que la función"
    assert re.search(r"\bAuthorizerFunctionArn=\S+", deploys[function]), (
        f"el despliegue de la función no pasa `AuthorizerFunctionArn=`: {deploys[function]}")
    assert "AuthorizerFunctionArn" not in deploys[bucket], "el parámetro es de la función, no del bucket"


def test_deployment_guide_takes_the_authorizer_arn_from_the_skill_03_stack_output(deployment_guide):
    paragraphs = [fold(p) for p in _paragraphs(_prose(deployment_guide))]
    explaining = [p for p in paragraphs if "authorizerfunctionarn" in p]
    assert explaining, "la guía no explica el parámetro `AuthorizerFunctionArn` fuera de las órdenes"
    assert any(re.search(r"skill[- ]?0?3", p) and re.search(r"salida|output", p) for p in explaining), (
        "la guía no dice que `AuthorizerFunctionArn` se toma de la salida del stack del Skill 03")


def test_deployment_guide_calls_the_presign_endpoint_with_the_token(deployment_guide):
    """Con el authorizer asociado, una petición sin token no llega a la función: los `curl` de prueba envían el token."""
    calls = [text for _, text in _commands(deployment_guide) if re.search(r"\bcurl\b", text)]
    presign = [text for text in calls if not re.search(r"(?:^|\s)(?:-F|--form)\b", text)]  # `-F` es la subida a S3
    assert presign, "la guía no prueba el endpoint de POST firmado con `curl`"
    assert any("Authorization" in text for text in presign), (
        f"ninguna petición `curl` al endpoint de POST firmado envía el encabezado Authorization: {presign}")


# ---------------------------------------------------------------------------
# R14.3: la advertencia de orígenes (y el valor por defecto de `--allowed-origins`)
# ---------------------------------------------------------------------------

def test_default_allowed_origins_are_localhost_and_a_reserved_example_domain(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["generate_uploads.py", "--manifest", "manifest.json"])
    assert gu.parse_csv(gu.parse_args().allowed_origins) == ["https://localhost:3000", "https://example.com"]


@pytest.mark.parametrize("guide", GUIDES)
def test_guides_do_not_carry_the_placeholder_domain(generated, guide):
    assert "tu-app.com" not in _guide(generated, guide)


def test_deployment_guide_documents_the_origins_parameter_and_warns_about_the_wildcard(deployment_guide):
    sections = markdown_sections(deployment_guide, r".*(?:cors|origen|origin).*")
    assert sections, "DEPLOYMENT_GUIDE.md no tiene una sección sobre CORS ni sobre los orígenes permitidos"

    def documents(body):
        prose = fold(_prose(body).replace("**", ""))
        return ("allowedorigins" in fold(body) and (_BARE_WILDCARD.search(prose) or "comod" in prose)
                and re.search(r"advertencia|⚠|riesgo", prose))

    assert any(documents(body) for body in sections), (
        "la sección de CORS no explica el parámetro `AllowedOrigins` ni advierte del origen `*`")


def test_default_origins_do_not_trigger_the_wildcard_warning_in_the_console(default_run):
    """Control: la advertencia depende de las opciones; con los orígenes por defecto la consola no la emite."""
    assert _wildcard_warnings(default_run.stdout + default_run.stderr) == []


def test_wildcard_origin_warns_in_the_console(wildcard_run):
    proc, _ = wildcard_run
    assert _wildcard_warnings(proc.stdout + proc.stderr), (
        "un origen `*` no emite una advertencia en la consola (debe nombrar la advertencia, el comodín y CORS)")


@pytest.mark.parametrize("guide", GUIDES)
def test_wildcard_origin_warns_in_each_guide(wildcard_run, guide):
    _, out = wildcard_run
    assert _wildcard_warnings(_prose(_guide(out, guide))), (
        f"un origen `*` no emite una advertencia en {guide} (debe nombrar la advertencia, el comodín y CORS)")


# ---------------------------------------------------------------------------
# R28.4, R28.5: advertencia de revisión profesional y nota de servicios propietarios (textos de `policy.py`)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("guide", GUIDES)
def test_guide_carries_the_professional_review_warning(generated, guide):
    text = _guide(generated, guide)
    assert policy.has_professional_review_warning(text), f"{guide} no contiene «{policy.PROFESSIONAL_REVIEW_PHRASE}»"
    assert policy.PROFESSIONAL_REVIEW_WARNING in text, f"{guide} no lleva el texto canónico de la advertencia (D-2, D-18)"


@pytest.mark.parametrize("guide", GUIDES)
def test_guide_carries_the_proprietary_services_note(generated, guide):
    text = _guide(generated, guide)
    assert policy.has_proprietary_dependency_note(text), f"{guide} no contiene «{policy.PROPRIETARY_DEPENDENCY_PHRASE}»"
    assert policy.PROPRIETARY_DEPENDENCY_NOTE in text, f"{guide} no lleva el texto canónico de la nota (D-2, D-18)"


# ---------------------------------------------------------------------------
# Costos: las guías no suman dólares; remiten al documento de evaluación, que cita fuente y fecha (R13.2)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("guide", GUIDES)
def test_guides_carry_no_monthly_cost_figures_in_dollars(generated, guide):
    prose = _prose(_guide(generated, guide))
    found = [prose[max(m.start() - 25, 0):m.end() + 25].replace("\n", " ") for m in MONEY_FIGURE.finditer(prose)]
    assert found == [], f"{guide} lleva cifras de costo (la fuente y la fecha están en STORAGE_STRATEGY_EVALUATION.md): {found}"


def test_deployment_guide_points_to_the_strategy_evaluation_document(deployment_guide):
    assert "STORAGE_STRATEGY_EVALUATION.md" in deployment_guide
