"""
CLI y guía de despliegue del Skill 03: códigos de salida, manejo del JWT secret y coherencia
entre lo que la guía manda ejecutar y lo que el generador produce.
"""
import json
import re
import shutil

import pytest

from s03_support import SENTINEL_SECRET, run_generator


def _all_text(directory):
    return {
        str(p.relative_to(directory)): p.read_text(encoding="utf-8", errors="replace")
        for p in directory.rglob("*") if p.is_file()
    }


# ---------------------------------------------------------------------------
# Códigos de salida
# ---------------------------------------------------------------------------

def test_missing_manifest_exits_with_1(tmp_path):
    proc = run_generator(tmp_path / "no-existe.json", tmp_path / "out")
    assert proc.returncode == 1


def test_manifest_without_required_keys_exits_with_2(tmp_path):
    broken = tmp_path / "manifest.json"
    broken.write_text(json.dumps({"metadata": {}}), encoding="utf-8")
    proc = run_generator(broken, tmp_path / "out")
    assert proc.returncode == 2


def test_invalid_json_exits_with_2(tmp_path):
    broken = tmp_path / "manifest.json"
    broken.write_text("{ no es json", encoding="utf-8")
    assert run_generator(broken, tmp_path / "out").returncode == 2


def test_success_writes_the_documented_files(generated):
    produced = {str(p.relative_to(generated)).replace("\\", "/") for p in generated.rglob("*") if p.is_file()}
    # design.md, «Skill 03, contrato», para el Monolito_Referencia: las seis rutas fijas, `phases/` (una plantilla por
    # fase, 1 a 5), `rollback/` (una por cada par fase k y módulo migrado en k: 5 + 4 + 3 + 2 + 1 = 15) y ninguna
    # plantilla de `compute/` (todos sus endpoints son `lambda`). No puede sobrar ningún otro archivo.
    assert produced == {
        "DEPLOYMENT_GUIDE.md", "routing-rules.json", "template-api-gateway.yaml",
        "template-authorizer.yaml", "authorizer/lambda_function.py", "authorizer/requirements.txt",
        "phases/template-api-phase-1.yaml", "phases/template-api-phase-2.yaml", "phases/template-api-phase-3.yaml",
        "phases/template-api-phase-4.yaml", "phases/template-api-phase-5.yaml",
        "rollback/template-api-phase-1-without-auth.yaml",
        "rollback/template-api-phase-2-without-auth.yaml", "rollback/template-api-phase-2-without-clientes.yaml",
        "rollback/template-api-phase-3-without-auth.yaml", "rollback/template-api-phase-3-without-clientes.yaml",
        "rollback/template-api-phase-3-without-servicios.yaml",
        "rollback/template-api-phase-4-without-auth.yaml", "rollback/template-api-phase-4-without-clientes.yaml",
        "rollback/template-api-phase-4-without-servicios.yaml", "rollback/template-api-phase-4-without-reportes.yaml",
        "rollback/template-api-phase-5-without-auth.yaml", "rollback/template-api-phase-5-without-clientes.yaml",
        "rollback/template-api-phase-5-without-servicios.yaml", "rollback/template-api-phase-5-without-reportes.yaml",
        "rollback/template-api-phase-5-without-transacciones.yaml",
    }


# ---------------------------------------------------------------------------
# JWT secret
# ---------------------------------------------------------------------------

def test_supplied_secret_is_never_written_to_any_output_or_printed(tmp_path, manifest_path):
    out = tmp_path / "with-secret"
    proc = run_generator(manifest_path, out, "--jwt-secret", SENTINEL_SECRET)
    assert proc.returncode == 0
    assert SENTINEL_SECRET not in proc.stdout + proc.stderr
    leaks = [name for name, text in _all_text(out).items() if SENTINEL_SECRET in text]
    assert leaks == []


def test_no_random_secret_is_generated_or_announced(tmp_path, manifest_path):
    """Un secreto aleatorio nunca coincidiría con el del monolito, y el authorizer rechazaría todos sus tokens."""
    out = tmp_path / "no-secret"
    proc = run_generator(manifest_path, out)
    assert proc.returncode == 0
    combined = proc.stdout + proc.stderr
    assert "secret generado" not in combined.lower()
    assert not re.search(r"JWT_SECRET_KEY:\s*\S{8,}", combined)


def test_guide_takes_the_secret_from_the_environment_and_ssm(generated):
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    assert '--value "$JWT_SECRET_KEY"' in guide
    assert "aws ssm get-parameter" in guide and "--with-decryption" in guide
    assert "JWTSecretKey=$(" in guide


# ---------------------------------------------------------------------------
# Contenido de la guía
# ---------------------------------------------------------------------------

def test_guide_documents_the_blacklist_contract_the_application_must_follow(generated):
    """La aplicación migrada debe escribir en la tabla con exactamente estos nombres de atributo."""
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    assert "token_jti" in guide and "expires_at" in guide


def test_every_template_the_guide_deploys_exists(generated):
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    referenced = re.findall(r"--template-file\s+(\S+)", guide)
    assert referenced, "la guía no despliega nada"
    assert [t for t in referenced if not (generated / t).exists()] == []


def test_authorizer_stack_is_deployed_before_the_api_stack(generated):
    """El API importa el ARN del authorizer: el orden de despliegue importa."""
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    assert guide.index("template-authorizer.yaml") < guide.index("template-api-gateway.yaml")


def test_guide_reflects_the_chosen_stage(tmp_path, manifest_path):
    out = tmp_path / "staged"
    assert run_generator(manifest_path, out, "--api-stage", "qa").returncode == 0
    assert "ApiStageName=qa" in (out / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Determinismo
# ---------------------------------------------------------------------------

def _normalized_files(directory):
    """
    Contenido de cada archivo de `directory` sin las líneas que dependen del reloj: `**Generado:**` y la línea
    que empieza por `Fecha de generación:` (D-16), de modo que la prueba no dependa de la medianoche UTC.
    """
    return {
        name: re.sub(
            r"^Fecha de generación:.*$", "Fecha de generación: <fecha>",
            re.sub(r"\*\*Generado:\*\*.*", "**Generado:** <ts>", text),
            flags=re.MULTILINE,
        )
        for name, text in _all_text(directory).items()
    }


def test_same_inputs_produce_the_same_files(tmp_path, manifest_path):
    first, second = tmp_path / "a", tmp_path / "b"
    assert run_generator(manifest_path, first).returncode == 0
    assert run_generator(manifest_path, second).returncode == 0
    assert _normalized_files(first) == _normalized_files(second)


@pytest.fixture
def two_outputs(tmp_path, manifest_path):
    """Una salida del generador y una copia exacta: lo único que falta es cambiar lo que cada prueba quiera."""
    first, second = tmp_path / "a", tmp_path / "b"
    assert run_generator(manifest_path, first).returncode == 0
    shutil.copytree(first, second)
    return first, second


def test_determinism_check_tolerates_a_day_change_in_the_generation_date(two_outputs):
    """Dos ejecuciones que cruzan la medianoche UTC solo difieren en la línea `Fecha de generación:`."""
    first, second = two_outputs
    guide = second / "DEPLOYMENT_GUIDE.md"
    text = guide.read_text(encoding="utf-8")
    changed = re.sub(r"^Fecha de generación: \d{4}-\d{2}-\d{2}", "Fecha de generación: 2000-01-01", text, flags=re.M)
    assert changed != text, "la guía no tiene una línea `Fecha de generación: AAAA-MM-DD` que cambiar"
    guide.write_text(changed, encoding="utf-8", newline="")

    assert _normalized_files(first) == _normalized_files(second)


@pytest.mark.parametrize("relative, old, new", [
    ("DEPLOYMENT_GUIDE.md", "**API Stage:** prod", "**API Stage:** otra"),
    ("template-api-gateway.yaml", "Transform: AWS::Serverless-2016-10-31", "Transform: AWS::Serverless-2000-01-01"),
    ("routing-rules.json", '"total_phases": 6', '"total_phases": 7'),
])
def test_determinism_check_still_detects_real_differences(two_outputs, relative, old, new):
    """Normalizar la fecha no vuelve ciega la comparación: un cambio en la guía, una plantilla o el JSON la rompe."""
    first, second = two_outputs
    path = second / relative
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{relative} ya no contiene {old!r}: actualizar la prueba"
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")

    assert _normalized_files(first) != _normalized_files(second)


# ===========================================================================
# Tarea 10.13 (rojo): contenido de la guía de despliegue (C03.1, `generate_deployment_guide`)
#
# Se prueba contra el DISEÑO (design.md, «Skill 03» y D-7, D-16, D-18), no contra el texto actual. La guía generada se
# analiza con funciones que devuelven la lista de incumplimientos (cada una es un «análisis»); las pruebas exigen que la
# lista esté vacía. Qué exige la guía:
#
#   R10.4  Orden de despliegue: VPC, RDS y SSM (plantillas del Skill 02), authorizer y plantilla de la fase k, en ese orden
#          (`deployment-order`). Los comandos empaquetan el código (`packaging`): una plantilla con `CodeUri` local no se
#          despliega con `aws cloudformation deploy`, que no sube archivos a S3; se usa `sam deploy` o un paso de
#          `package`. El código del desarrollador va a S3 y llega a las plantillas por `LambdaCodeBucket` y
#          `<Modulo>CodeKey` (D-7, `developer-code-s3`). Avanzar de la fase k a la k+1 es desplegar la plantilla de
#          `phases/` sobre el mismo stack del API (`phase-advance`).
#   R8.4   Contrato de escritura de la tabla de revocación: `token_jti` es la clave, `expires_at` es el TTL (Number,
#          segundos desde epoch) y la aplicación debe escribir en la tabla (`revocation-contract`). La guía no promete que
#          el monolito consulte `_tokens_revocados` (`monolith-claim`) ni que el logout lo escriba en la tabla sin
#          condicionarlo a ese contrato (`revocation-tests`).
#   R8.5   Modo de falla: `fail-open` por defecto (P-12), su riesgo y cómo cambiarlo con `RevocationFailMode` (`fail-mode`).
#          El retraso de revocación es igual al TTL de la caché del authorizer, mayor que 0 (`revocation-delay`); ninguna
#          prueba de la guía promete un 403 inmediato (`revocation-tests`).
#   R11.4  Revertir un módulo (desplegar `rollback/...`, `rollback`) e invocarlo desde un pipeline sin generar el pipeline
#          (P-13, `pipeline`; además, ningún archivo de la salida es la definición de un pipeline).
#   R28.2  Región, cuenta y nombre del entorno no son fijos en los comandos (`fixed-region`, `fixed-account`,
#          `fixed-environment`).
#   R28.4  La guía contiene `policy.PROFESSIONAL_REVIEW_PHRASE` (`review-warning`).
#   R28.5  La guía contiene `policy.PROPRIETARY_DEPENDENCY_PHRASE` (`proprietary-note`).
#   R27.1  Una línea que empieza EXACTAMENTE por `Fecha de generación:` (D-16) y dos ejecuciones iguales salvo esas líneas
#          (`generation-date`).
#   R29.1  Todo script o archivo que citan los comandos existe en la salida del generador o en el Skill (`cited-files`;
#          hoy cita `update_routing.py`) y la guía no dice ALB donde la plantilla crea un NLB (`load-balancer`).
#
# Tensión con las pruebas existentes (no se editan aquí): `test_every_template_the_guide_deploys_exists` exige que toda
# plantilla de `--template-file` exista literalmente en la salida; la guía de la tarea 10.19 debe usar nombres concretos
# (por ejemplo `phases/template-api-phase-2.yaml`) y no marcadores en esa opción. Los análisis aceptan ambas formas.
#
# Los análisis tienen controles (`test_control_*`): aceptan una guía mínima que cumple el diseño y rechazan una variante por
# criterio, de modo que un análisis que nunca marcara nada no pasa en vacío. Los controles no dependen del Skill.
# ===========================================================================
import difflib  # noqa: E402
import fnmatch  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import unicodedata  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from pathlib import Path, PurePosixPath  # noqa: E402
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple  # noqa: E402

from _test_support import cfn, policy  # noqa: E402
from _test_support.markdown_text import fold, is_fence, markdown_sections  # noqa: E402
from _test_support.skill_registry import SKILL_02, SkillEntry, created_files, run_skill  # noqa: E402
from s03_support import MANIFEST, REPO, SCRIPTS_DIR  # noqa: E402

GUIDE = "DEPLOYMENT_GUIDE.md"

#: D-16: las marcas de tiempo van solo en líneas que empiezan por este prefijo (`test_determinism.py`).
TIMESTAMP_PREFIX = "Fecha de generación:"

SKILL_DIR = SCRIPTS_DIR.parent

#: Archivos de la salida del Skill 02 que la guía nombra como paso previo (design.md: «orden de despliegue»). No están en la
#: salida del Skill 03 y se aceptan como citas válidas.
SKILL_02_OUTPUTS = frozenset({"template-vpc.yaml", "template-rds.yaml", "template-ssm.yaml", "DEPLOYMENT_GUIDE.md"})

#: Entrada del Skill 03 que produce el Skill 01.
EXTERNAL_INPUTS = frozenset({"migration-manifest.json"})


@dataclass(frozen=True)
class GuideContext:
    """Lo que los análisis necesitan saber de la salida del generador y del Skill."""
    output_files: FrozenSet[str]          # rutas relativas (con `/`) que crea el generador
    skill_files: FrozenSet[str]           # rutas relativas al Skill: scripts, plantillas y documentos
    local_code_templates: FrozenSet[str]  # plantillas de la salida con una función SAM de `CodeUri` local
    load_balancer_types: FrozenSet[str]   # `network`, `application`... de los balanceadores de las plantillas
    default_environment: str              # valor por defecto del parámetro `EnvironmentName`


def _context_from(out: Path) -> GuideContext:
    local, balancers, environment = set(), set(), ""
    files = created_files(out)
    for relative in files:
        if not relative.endswith((".yaml", ".yml")):
            continue
        template = cfn.load_template(out / relative)
        environment = environment or cfn.parameter_defaults(template).get("EnvironmentName", "")
        for spec in cfn.resources_of_type(template, "AWS::Serverless::Function").values():
            code_uri = (spec.get("Properties") or {}).get("CodeUri")
            if isinstance(code_uri, str) and not code_uri.startswith("s3://"):
                local.add(relative)
        for spec in cfn.resources_of_type(template, "AWS::ElasticLoadBalancingV2::LoadBalancer").values():
            balancers.add(str((spec.get("Properties") or {}).get("Type", "application")))
    skill_files = {"SKILL.md", "README.md"}
    for folder in ("scripts", "templates"):
        for path in (SKILL_DIR / folder).rglob("*"):
            parts = path.relative_to(SKILL_DIR).parts
            if path.is_file() and "tests" not in parts and "__pycache__" not in parts:
                skill_files.add(PurePosixPath(*parts).as_posix())
    return GuideContext(frozenset(files), frozenset(skill_files), frozenset(local), frozenset(balancers), environment)


# ---------------------------------------------------------------------------
# Lectura de la guía: bloques de código, órdenes y órdenes de despliegue
# ---------------------------------------------------------------------------

_FENCE_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*([\w+.-]*)")


def _guide_lines(markdown: str) -> List[str]:
    return markdown.replace("\r\n", "\n").split("\n")


@dataclass(frozen=True)
class CodeBlock:
    """Bloque de código: número (desde 1), línea de apertura y líneas (número, texto)."""
    number: int
    opening_line: int
    lines: Tuple[Tuple[int, str], ...]


def code_blocks(markdown: str) -> List[CodeBlock]:
    blocks: List[CodeBlock] = []
    fence: Optional[str] = None
    opening, collected = 0, []
    for number, line in enumerate(_guide_lines(markdown), start=1):
        if fence is None:
            opened = _FENCE_OPEN.match(line)
            if opened:
                fence, opening, collected = opened.group(1), number, []
            continue
        stripped = line.strip()
        if len(stripped) >= len(fence) and set(stripped) == {fence[0]}:
            blocks.append(CodeBlock(len(blocks) + 1, opening, tuple(collected)))
            fence = None
        else:
            collected.append((number, line))
    if fence is not None:
        blocks.append(CodeBlock(len(blocks) + 1, opening, tuple(collected)))
    return blocks


def command_lines(block: CodeBlock) -> List[Tuple[int, str]]:
    """Líneas lógicas del bloque: une las continuaciones (`\\` o el acento grave de PowerShell) y omite los comentarios."""
    commands: List[Tuple[int, str]] = []
    pending, start = "", 0
    for number, raw in block.lines:
        text = raw.strip()
        if not pending:
            start = number
        if text.endswith("\\") or text.endswith("`"):
            pending += text[:-1].rstrip() + " "
            continue
        full = (pending + text).strip()
        pending = ""
        if full and not full.startswith("#"):
            commands.append((start, full))
    if pending.strip():
        commands.append((start, pending.strip()))
    return commands


def all_commands(markdown: str) -> List[Tuple[int, str]]:
    return [item for block in code_blocks(markdown) for item in command_lines(block)]


def _tokens(command: str) -> List[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def _option_value(tokens: List[str], *names: str) -> str:
    for index, token in enumerate(tokens):
        for name in names:
            if token == name and index + 1 < len(tokens):
                return tokens[index + 1]
            if token.startswith(name + "="):
                return token[len(name) + 1:]
    return ""


def _normalize_path(path: str) -> str:
    return re.sub(r"^(?:\./)+", "", path)


@dataclass(frozen=True)
class DeployCommand:
    line: int
    tool: str       # `sam` o `aws`
    text: str
    template: str   # valor de `--template-file` o `-t`; "" si falta
    stack: str      # valor de `--stack-name`; "" si falta


_DEPLOY_TOOL = re.compile(r"(?:^|&&|;|\|)\s*(?P<tool>sam\s+deploy|aws\s+cloudformation\s+deploy)\b")


def deploy_commands(markdown: str) -> List[DeployCommand]:
    found = []
    for line, text in all_commands(markdown):
        match = _DEPLOY_TOOL.search(text)
        if match:
            tokens = _tokens(text[match.start("tool"):])
            found.append(DeployCommand(
                line, "sam" if match.group("tool").startswith("sam") else "aws", text,
                _normalize_path(_option_value(tokens, "--template-file", "-t")), _option_value(tokens, "--stack-name")))
    return found


PHASE_TEMPLATE = re.compile(r"(?:^|/)phases/template-api-phase-[^\s/]+\.yaml$")
API_TEMPLATE_PATH = re.compile(r"(?:^|/)template-api-gateway\.yaml$")
ROLLBACK_TEMPLATE = re.compile(r"(?:^|/)rollback/template-api-phase-[^\s/]+-without-[^\s/]+\.yaml$")


def _plain(text: str) -> str:
    return re.sub(r"[*`]", "", text)


def _fold_plain(text: str) -> str:
    return fold(_plain(text))


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.replace("\n", " ")) if s.strip()]


def _prose_and_code(markdown: str) -> Tuple[str, List[str]]:
    prose, code, fenced = [], [], False
    for line in _guide_lines(markdown):
        if is_fence(line):
            fenced = not fenced
        else:
            (code if fenced else prose).append(line)
    return "\n".join(prose), code


# ---------------------------------------------------------------------------
# R10.4: orden de despliegue, empaquetado del código y avance de fase
# ---------------------------------------------------------------------------

_STAGES = (
    ("la VPC (`template-vpc.yaml`, Skill 02)", re.compile(r"template-vpc\.yaml")),
    ("RDS (`template-rds.yaml`, Skill 02)", re.compile(r"template-rds\.yaml")),
    ("SSM (`template-ssm.yaml`, Skill 02)", re.compile(r"template-ssm\.yaml")),
    ("el authorizer (`template-authorizer.yaml`)", re.compile(r"template-authorizer\.yaml")),
    ("la plantilla de la fase k (`template-api-gateway.yaml` o `phases/template-api-phase-<k>.yaml`)",
     re.compile(r"template-api-(?:gateway|phase-[\w<>${}.-]+)\.yaml")),
)


def deployment_order_findings(guide: str, ctx: GuideContext) -> List[str]:
    """VPC, RDS, SSM, authorizer y plantilla de la fase k: cada uno se nombra y en ese orden (primera mención)."""
    found, findings = [], []
    for name, pattern in _STAGES:
        match = pattern.search(guide)
        if match is None:
            findings.append(f"la guía no menciona {name}")
        else:
            found.append((match.start(), name))
    for (before_at, before), (after_at, after) in zip(found, found[1:]):
        if after_at < before_at:
            findings.append(f"orden de despliegue: {after} aparece antes que {before}")
    return findings


_PACKAGE_COMMAND = re.compile(r"(?:^|&&|;|\|)\s*(?:sam\s+(?:deploy|package)|aws\s+cloudformation\s+package)\b")


def packaging_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Una plantilla de `CodeUri` local no se despliega con `aws cloudformation deploy`: CloudFormation no sube archivos."""
    findings = []
    for command in deploy_commands(guide):
        if command.tool == "aws" and command.template in ctx.local_code_templates:
            findings.append(f"línea {command.line}: `aws cloudformation deploy` sobre `{command.template}`, que declara un "
                            f"`CodeUri` local; CloudFormation no sube archivos locales a S3: usa `sam deploy`, `sam package` "
                            f"o `aws cloudformation package`")
    if ctx.local_code_templates and not any(_PACKAGE_COMMAND.search(text) for _, text in all_commands(guide)):
        findings.append("ninguna orden `sam deploy`, `sam package` ni `aws cloudformation package` empaqueta el código local "
                        f"de {sorted(ctx.local_code_templates)}")
    return findings


_S3_UPLOAD = re.compile(r"\baws\s+s3\s+(?:cp|sync|mv)\b.*\bs3://|\baws\s+s3api\s+put-object\b")
_BUCKET_PARAMETER = re.compile(r"\bLambdaCodeBucket\s*=")
_KEY_PARAMETER = re.compile(r"(?:<[^<>\s]+>|[A-Za-z]\w*)CodeKey\s*=")
_DEVELOPER_CODE = re.compile(r"codigo[^.\n]{0,100}desarrollador|desarrollador[^.\n]{0,100}codigo|\b(?:tu|su) codigo\b")


def developer_code_findings(guide: str, ctx: GuideContext) -> List[str]:
    """El código del desarrollador se sube a S3 y llega a la plantilla por `LambdaCodeBucket` y `<Modulo>CodeKey` (D-7)."""
    commands = [text for _, text in all_commands(guide)]
    findings = []
    if not any(_S3_UPLOAD.search(text) for text in commands):
        findings.append("ninguna orden `aws s3 cp` (o `aws s3api put-object`) sube el código de las funciones a S3")
    if not any(_BUCKET_PARAMETER.search(text) for text in commands):
        findings.append("ninguna orden pasa el parámetro `LambdaCodeBucket=`")
    if not any(_KEY_PARAMETER.search(text) for text in commands):
        findings.append("ninguna orden pasa el parámetro `<Modulo>CodeKey=`")
    if not _DEVELOPER_CODE.search(_fold_plain(guide)):
        findings.append("la guía no dice que el código de las funciones lo aporta el desarrollador (el Skill no lo genera)")
    return findings


def _api_stacks(commands: List[DeployCommand]) -> List[str]:
    return sorted({c.stack for c in commands})


def phase_advance_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Avanzar de fase es desplegar la plantilla de `phases/` de la fase siguiente sobre el mismo stack del API."""
    commands = deploy_commands(guide)
    phases = [c for c in commands if PHASE_TEMPLATE.search(c.template)]
    findings = []
    if not phases:
        findings.append("ninguna orden despliega una plantilla de `phases/template-api-phase-<k>.yaml`")
    else:
        same_stack = [c for c in commands if PHASE_TEMPLATE.search(c.template) or API_TEMPLATE_PATH.search(c.template)]
        if any(not c.stack for c in same_stack):
            findings.append("una orden de despliegue de la fase no indica `--stack-name`")
        elif len(_api_stacks(same_stack)) > 1:
            findings.append(f"avanzar de fase es desplegar sobre el mismo stack, y las órdenes de fase usan stacks "
                            f"distintos: {_api_stacks(same_stack)}")
    if not re.search(r"despl(?:ie|e)g\w*[^.\n]{0,80}(?:siguiente|k ?\+ ?1)|(?:siguiente|k ?\+ ?1)[^.\n]{0,80}despl(?:ie|e)g",
                     _fold_plain(guide)):
        findings.append("la guía no explica que avanzar a la fase siguiente es desplegar su plantilla")
    return findings


# ---------------------------------------------------------------------------
# R8.4, R8.5: contrato de revocación, modo de falla y retraso de revocación
# ---------------------------------------------------------------------------

def _attribute_line(guide: str, attribute: str) -> str:
    """Fila de tabla o elemento de lista que describe el atributo, sin acentos ni énfasis."""
    for line in _guide_lines(guide):
        if re.match(r"\s*(?:\||[-*+]\s)", line) and attribute in line:
            return _fold_plain(line)
    return ""


def revocation_contract_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Contrato de escritura de la tabla de revocación: clave `token_jti`, TTL `expires_at` y quién escribe."""
    findings = []
    key, ttl = _attribute_line(guide, "token_jti"), _attribute_line(guide, "expires_at")
    if not key:
        findings.append("`token_jti` no se describe en una fila de tabla ni en un elemento de lista")
    else:
        if not re.search(r"clave|key|particion|partition|hash", key):
            findings.append("`token_jti` no se presenta como la clave de la tabla")
        if not re.search(r"string|cadena|texto", key):
            findings.append("`token_jti` no declara su tipo (String)")
    if not ttl:
        findings.append("`expires_at` no se describe en una fila de tabla ni en un elemento de lista")
    else:
        if "ttl" not in ttl:
            findings.append("`expires_at` no se presenta como el atributo TTL de la tabla")
        if not re.search(r"number|numero|entero", ttl):
            findings.append("`expires_at` no declara su tipo (Number)")
        if not re.search(r"epoch|segundos|unix", ttl):
            findings.append("`expires_at` no declara que son segundos desde epoch")
    text = _fold_plain(guide)
    if not re.search(r"(?:aplicaci\w*|desarrollador|monolito)[^.\n]{0,100}\b(?:debe|deben|tiene que|tienen que)\b"
                     r"[^.\n]{0,100}(?:escrib|registr|insert|agreg|guard)", text):
        findings.append("la guía no dice que la aplicación debe escribir en la tabla (contrato de escritura)")
    if not re.search(r"token-blacklist|tokenblacklisttable", text):
        findings.append("la guía no nombra la tabla de revocación (`<entorno>-token-blacklist` o `TokenBlacklistTableName`)")
    return findings


_MODE = re.compile(r"(?P<open>fail[- ]?open|falla (?:en )?abiert[oa]|\bopen\b|\babiert[oa]\b)"
                   r"|(?P<closed>fail[- ]?closed|falla (?:en )?cerrad[oa]|\bclosed\b|\bcerrad[oa]\b)")
_DEFAULT_MARK = re.compile(r"por defecto|por omision|predeterminad[oa]|\bdefault\b")
_RISK = re.compile(r"revocad\w*[^.\n]{0,120}(?:acept|permit|admit|autoriz|pas[ae]n?\b|valid)"
                   r"|(?:acept|permit|admit|autoriz|dej\w+ pasar)\w*[^.\n]{0,120}revocad")


def declared_default_modes(text: str) -> List[str]:
    """Modo (`open` o `closed`) más cercano a «por defecto» en cada frase que lo declara. `text` ya sin acentos."""
    modes = []
    for clause in (c for sentence in _sentences(text) for c in sentence.split(";")):
        marker, found = _DEFAULT_MARK.search(clause), list(_MODE.finditer(clause))
        if marker and found:
            nearest = min(found, key=lambda m: min(abs(m.start() - marker.end()), abs(marker.start() - m.end())))
            modes.append("open" if nearest.group("open") else "closed")
    return modes


def _fail_mode_problems(text: str) -> List[str]:
    problems = []
    modes = declared_default_modes(text)
    if "open" not in modes or "closed" in modes:
        problems.append(f"no declara que el modo de falla por defecto es fail-open (P-12; modos por defecto declarados: {modes})")
    if "dynamodb" not in text or not _RISK.search(text) or not re.search(r"\briesgo\b", text):
        problems.append("no declara el riesgo del modo fail-open (con DynamoDB caído se aceptan tokens revocados)")
    if "revocationfailmode" not in text or "closed" not in text:
        problems.append("no explica cómo cambiar el modo con el parámetro `RevocationFailMode` (valor `closed`)")
    return problems


def fail_mode_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Una sección de la guía declara el modo de falla por defecto (fail-open), su riesgo y `RevocationFailMode`."""
    bodies = markdown_sections(guide, r".*(?:modo de falla|fail.?open|fail.?mode|revocaci|lista negra|blacklist).*")
    if not bodies:
        return ["la guía no tiene una sección sobre el modo de falla de la revocación (R8.5)"]
    best: Optional[List[str]] = None
    for body in bodies:
        problems = _fail_mode_problems(_fold_plain(body))
        if not problems:
            return []
        best = problems if best is None or len(problems) < len(best) else best
    return best or []


def _delay_problems(text: str) -> List[str]:
    problems = []
    if "cache" not in text or "ttl" not in text:
        problems.append("no relaciona la caché del authorizer con su TTL")
    if not any(re.search(r"retras|demor|latenc", sentence) and "ttl" in sentence
               and re.search(r"igual|equival|maxim|hasta|acotad", sentence) for sentence in _sentences(text)):
        problems.append("no dice que el retraso de revocación es igual (o está acotado) por el TTL de la caché")
    if not re.search(r"mayor (?:que|a) (?:0|cero)|>\s*0|\b[1-9]\d*\s*(?:s\b|seg)", text):
        problems.append("no declara que el TTL de la caché es mayor que 0")
    return problems


def revocation_delay_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Una sección explica que, con TTL de caché mayor que 0, un token revocado se acepta hasta TTL segundos."""
    bodies = markdown_sections(guide, r".*(?:retras|demora|cache|\bttl\b).*")
    if not bodies:
        return ["la guía no tiene una sección sobre el retraso de revocación y la caché del authorizer"]
    best: Optional[List[str]] = None
    for body in bodies:
        problems = _delay_problems(_fold_plain(body))
        if not problems:
            return []
        best = problems if best is None or len(problems) < len(best) else best
    return best or []


_DENIAL_CLAIM = re.compile(r"\b403\b|niega|denegad|rechaz")
_WRITE_CLAIM = re.compile(r"agregad|registrad|blacklist|lista negra")
_CONDITION = re.compile(r"contrato|implement|\bsi\b[^.\n]{0,30}aplicaci|solo aplica")


def revocation_test_findings(guide: str, ctx: GuideContext) -> List[str]:
    """
    Las pruebas de logout y de token revocado no prometen un resultado que el Skill no garantiza: dependen de que la aplicación
    escriba en la tabla (contrato) y, con la caché activa, la negación llega con el retraso del TTL, no de inmediato.
    """
    findings = []

    def around(text: str, match: "re.Match[str]") -> str:
        return text[max(0, match.start() - 40):match.end() + 40].replace("\n", " ").strip()

    for body in markdown_sections(guide, r".*(?:revocad|logout|cerrar sesion).*"):
        text = _fold_plain(body)
        denies, writes = _DENIAL_CLAIM.search(text), _WRITE_CLAIM.search(text)
        if not (denies or writes):
            continue
        if not _CONDITION.search(text):
            findings.append(f"una prueba de logout o de token revocado promete un resultado sin condicionarlo al contrato de "
                            f"escritura de la tabla (la aplicación debe escribir en ella): «...{around(text, denies or writes)}...»")
        if denies and not re.search(r"cache|ttl|retras|demor", text):
            findings.append(f"una prueba de token revocado promete la negación (403) inmediata sin mencionar la caché del "
                            f"authorizer ni su TTL: «...{around(text, denies)}...»")
    return findings


_NEGATION = re.compile(r"\b(?:no|ni|nunca|nada|ningun[oa]?|sin)\b")


def monolith_claim_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Nada del monolito de referencia consulta `_tokens_revocados`: la guía no promete que lo haga."""
    prose, code = _prose_and_code(guide)
    findings = [f"promete que el monolito usa `_tokens_revocados`, que nada consulta: «{sentence[:90]}»"
                for sentence in _sentences(_fold_plain(prose)) if "_tokens_revocados" in sentence and not _NEGATION.search(sentence)]
    findings += [f"el código de la guía consulta `_tokens_revocados`: «{line.strip()[:90]}»"
                 for line in code if "_tokens_revocados" in line and not _NEGATION.search(fold(line))]
    return findings


# ---------------------------------------------------------------------------
# R11.4, P-13: revertir un módulo e invocarlo desde un pipeline
# ---------------------------------------------------------------------------

def rollback_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Una sección explica cómo revertir un módulo: despliega `rollback/...` sobre el mismo stack sin tocar los demás módulos."""
    bodies = markdown_sections(guide, r".*(?:rollback|revert|reversi|deshac).*")
    commands = deploy_commands(guide)
    rollbacks = [c for c in commands if ROLLBACK_TEMPLATE.search(c.template)]
    if not bodies:
        return ["la guía no tiene una sección sobre revertir un módulo (rollback granular, R11.4)"]
    findings = []
    if not rollbacks or not any("rollback/template-api-phase-" in body for body in bodies):
        findings.append("la sección de rollback no contiene la orden que despliega "
                        "`rollback/template-api-phase-<k>-without-<modulo>.yaml`")
    else:
        stacks = _api_stacks([c for c in commands if ROLLBACK_TEMPLATE.search(c.template) or PHASE_TEMPLATE.search(c.template)
                              or API_TEMPLATE_PATH.search(c.template)])
        if len(stacks) > 1:
            findings.append(f"el rollback de un módulo se despliega sobre el stack del API de la fase; los stacks difieren: {stacks}")
    if not any(re.search(r"(?:demas|otros|resto)[^.\n]{0,40}modulos", _fold_plain(body)) for body in bodies):
        findings.append("la sección de rollback no dice que los demás módulos migrados no cambian")
    return findings


_NOT_GENERATED = re.compile(r"\b(?:no|nunca|ni|sin)\b[^.\n]{0,60}\b(?:genera\w*|incluye\w*|crea\w*|produce\w*|defin\w*)\b")


def pipeline_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Una sección explica cómo invocar el rollback desde un pipeline y declara que el Skill no genera el pipeline (P-13)."""
    bodies = markdown_sections(guide, r".*(?:pipeline|ci/cd|integracion continua).*")
    if not bodies:
        return ["la guía no tiene una sección sobre invocar el rollback desde un pipeline de CI/CD (R11.4)"]
    findings = []
    if not any(any(ROLLBACK_TEMPLATE.search(c.template) for c in deploy_commands(body)) for body in bodies):
        findings.append("la sección del pipeline no contiene la orden que despliega `rollback/...` para invocarla desde el pipeline")
    declares = any(re.search(r"pipeline|ci/cd", s) and _NOT_GENERATED.search(s)
                   for body in bodies for s in _sentences(_fold_plain(body)))
    if not declares:
        findings.append("la sección del pipeline no declara que el Skill no genera la definición del pipeline (P-13: no genera)")
    return findings


PIPELINE_FILE_PATTERNS = (
    ".github/workflows/*", ".gitlab-ci.yml", ".circleci/*", "*buildspec*", "*jenkinsfile*", "azure-pipelines*",
    "bitbucket-pipelines*", "*codepipeline*", "*pipeline*.yaml", "*pipeline*.yml", "*pipeline*.json", "cloudbuild*",
)


def pipeline_file_findings(files: List[str]) -> List[str]:
    """Archivos de la salida que son la definición de un pipeline de CI/CD (P-13: el Skill no los genera)."""
    return [f"{path}: definición de pipeline" for path in sorted(files)
            if any(fnmatch.fnmatch(path.lower(), pattern) for pattern in PIPELINE_FILE_PATTERNS)]


# ---------------------------------------------------------------------------
# R29.1: archivos citados y tipo de balanceador
# ---------------------------------------------------------------------------

_FILE_TOKEN = re.compile(r"[\w.\-/]+\.(?:py|sh|ps1|ya?ml|json|txt|md|toml|ini|cfg)", re.IGNORECASE)


def _file_tokens(command: str) -> List[str]:
    found = []
    for token in _tokens(command):
        if token.startswith("--") and "=" in token:
            token = token.split("=", 1)[1]
        if token.startswith("-") or "=" in token or "://" in token or any(char in token for char in "<>${}"):
            continue
        if _FILE_TOKEN.fullmatch(token):
            found.append(token)
    return found


def _known_file(path: str, ctx: GuideContext) -> bool:
    name = PurePosixPath(path).name
    known = ctx.output_files | ctx.skill_files
    if path in known or (REPO / path).is_file() or path.startswith(".aws-sam/"):
        return True
    if name in SKILL_02_OUTPUTS or name in EXTERNAL_INPUTS:
        return True
    return "/" not in path and name in {PurePosixPath(item).name for item in known}


def cited_file_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Todo script o archivo citado en un comando existe en la salida, en el Skill o lo produce un comando anterior."""
    commands = all_commands(guide)
    produced = set()
    for _, text in commands:
        produced.update(_normalize_path(value) for value in re.findall(r"(?:^|\s)>>?\s*(\S+)", text))
        tokens = _tokens(text)
        value = _option_value(tokens, "--output-template-file")
        if value:
            produced.add(_normalize_path(value))
    findings = []
    for line, text in commands:
        for token in _file_tokens(text):
            path = _normalize_path(token)
            if path not in produced and not _known_file(path, ctx):
                findings.append(f"línea {line}: la orden cita `{path}`, que no existe en la salida del generador ni en el Skill")
    return findings


def load_balancer_findings(guide: str, ctx: GuideContext) -> List[str]:
    """La guía no dice ALB donde las plantillas crean un NLB, ni al revés."""
    kinds = ctx.load_balancer_types
    findings = []
    if "network" in kinds and "application" not in kinds:
        findings += [f"la guía dice «{m.group(0)}», pero las plantillas crean un NLB (Type: network)"
                     for m in re.finditer(r"\bALB\b|Application Load Balancer", guide)]
    if "application" in kinds and "network" not in kinds:
        findings += [f"la guía dice «{m.group(0)}», pero las plantillas crean un ALB (Type: application)"
                     for m in re.finditer(r"\bNLB\b|Network Load Balancer", guide)]
    return findings


# ---------------------------------------------------------------------------
# R28.2: región, cuenta y entorno
# ---------------------------------------------------------------------------

#: Valor que es un marcador (`<REGION>`) o una variable (`$AWS_REGION`, `${AWS_REGION}`, `$env:AWS_REGION`, `%AWS_REGION%`).
_PLACEHOLDER_VALUE = re.compile(
    r"""["']?(?:<[^<>\s]+>|\$\{[A-Za-z_]\w*\}|\$[A-Za-z_]\w*|\$env:[A-Za-z_]\w*|%[A-Za-z_]\w*%)["']?""")


def is_placeholder(value: str) -> bool:
    return _PLACEHOLDER_VALUE.fullmatch(value.strip()) is not None


def fixed_region_findings(guide: str, ctx: GuideContext) -> List[str]:
    findings = []
    for line, command in all_commands(guide):
        for found in re.finditer(r"--region[\s=]+(\S+)", command):
            value = found.group(1).rstrip(");,")
            if not is_placeholder(value):
                findings.append(f"línea {line}: `--region {value}` fija la región; usa un marcador o una variable")
        for region in policy.find_regions(re.sub(r"--region[\s=]+\S+", "", command)):
            findings.append(f"línea {line}: región fija {region}")
    return findings


def fixed_account_findings(guide: str, ctx: GuideContext) -> List[str]:
    return [f"identificador de cuenta fijo: {account}" for account in policy.find_account_ids(guide)]


def fixed_environment_findings(guide: str, ctx: GuideContext) -> List[str]:
    """`EnvironmentName=` recibe un marcador o una variable y los comandos no escriben el entorno por defecto de las plantillas."""
    findings = []
    literal = (re.compile(rf"(?<![A-Za-z0-9_]){re.escape(ctx.default_environment)}(?![A-Za-z0-9_])")
               if ctx.default_environment else None)
    for line, command in all_commands(guide):
        for found in re.finditer(r"\bEnvironmentName\s*=\s*(\S+)", command):
            if not is_placeholder(found.group(1)):
                findings.append(f"línea {line}: `EnvironmentName={found.group(1)}` fija el nombre del entorno; "
                                f"usa un marcador o una variable")
        if literal and literal.search(re.sub(r"\bEnvironmentName\s*=\s*\S+", "", command)):
            findings.append(f"línea {line}: la orden escribe el entorno `{ctx.default_environment}` (nombre de pila, ruta SSM...); "
                            f"usa una variable")
    return findings


# ---------------------------------------------------------------------------
# R28.4, R28.5: advertencias
# ---------------------------------------------------------------------------

def review_warning_findings(guide: str, ctx: GuideContext) -> List[str]:
    if policy.has_professional_review_warning(guide):
        return []
    return [f"la guía no contiene «{policy.PROFESSIONAL_REVIEW_PHRASE}»"]


def proprietary_note_findings(guide: str, ctx: GuideContext) -> List[str]:
    if policy.has_proprietary_dependency_note(guide):
        return []
    return [f"la guía no contiene «{policy.PROPRIETARY_DEPENDENCY_PHRASE}»"]


# ---------------------------------------------------------------------------
# R27.1, D-16: marca de tiempo
# ---------------------------------------------------------------------------

_LEGACY_TIMESTAMP = re.compile(r"^[\W_]*(?:Generado|Fecha de generaci[oó]n)\W*:")


def generation_date_findings(guide: str, ctx: GuideContext) -> List[str]:
    """Hay una línea que empieza EXACTAMENTE por `Fecha de generación:` y ninguna otra línea lleva una marca de tiempo."""
    lines = [unicodedata.normalize("NFC", line) for line in _guide_lines(guide)]
    dated = [line for line in lines if line.startswith(TIMESTAMP_PREFIX)]
    findings = []
    if not dated:
        findings.append(f"la guía no tiene una línea que empiece por «{TIMESTAMP_PREFIX}» (D-16)")
    elif not any(re.match(rf"{re.escape(TIMESTAMP_PREFIX)}\s*\d{{4}}-\d{{2}}-\d{{2}}", line) for line in dated):
        findings.append(f"la línea «{dated[0][:50]}» no lleva una fecha (aaaa-mm-dd)")
    findings += [f"la línea «{line[:60]}» lleva una marca de tiempo y no empieza por «{TIMESTAMP_PREFIX}» (D-16)"
                 for line in lines if _LEGACY_TIMESTAMP.match(line) and not line.startswith(TIMESTAMP_PREFIX)]
    return findings


def normalize_guide(text: str) -> List[str]:
    """Líneas de la guía sin las que EMPIEZAN por `Fecha de generación:` (D-16); solo esas."""
    return [line for line in _guide_lines(text) if not unicodedata.normalize("NFC", line).startswith(TIMESTAMP_PREFIX)]


def guide_differences(first: str, second: str) -> List[str]:
    diff = difflib.unified_diff(normalize_guide(first), normalize_guide(second), "ejecución 1", "ejecución 2",
                                lineterm="", n=0)
    return [line for line in diff if not line.startswith(("---", "+++", "@@"))]


#: Los análisis de la guía, por nombre.
CHECKS: Dict[str, Callable[[str, GuideContext], List[str]]] = {
    "deployment-order": deployment_order_findings,
    "packaging": packaging_findings,
    "developer-code-s3": developer_code_findings,
    "phase-advance": phase_advance_findings,
    "revocation-contract": revocation_contract_findings,
    "fail-mode": fail_mode_findings,
    "revocation-delay": revocation_delay_findings,
    "revocation-tests": revocation_test_findings,
    "monolith-claim": monolith_claim_findings,
    "rollback": rollback_findings,
    "pipeline": pipeline_findings,
    "cited-files": cited_file_findings,
    "load-balancer": load_balancer_findings,
    "fixed-region": fixed_region_findings,
    "fixed-account": fixed_account_findings,
    "fixed-environment": fixed_environment_findings,
    "review-warning": review_warning_findings,
    "proprietary-note": proprietary_note_findings,
    "generation-date": generation_date_findings,
}


def assert_clean(check: str, guide: str, ctx: GuideContext) -> None:
    findings = CHECKS[check](guide, ctx)
    assert findings == [], f"{check}:\n" + "\n".join(findings)


@pytest.fixture(scope="module")
def real_guide(generated) -> Tuple[str, GuideContext]:
    """La guía que escribe el generador con las opciones por defecto y lo que los análisis necesitan de su salida."""
    assert (generated / GUIDE).is_file(), f"El generador no creó {GUIDE}"
    return (generated / GUIDE).read_text(encoding="utf-8"), _context_from(generated)


# ---------------------------------------------------------------------------
# La guía generada (R10.4)
# ---------------------------------------------------------------------------

def test_guide_documents_the_deployment_order_vpc_rds_ssm_authorizer_phase(real_guide):
    """**Validates: Requirements 10.4**"""
    assert_clean("deployment-order", *real_guide)


def test_guide_deploys_templates_with_local_code_through_sam_or_a_package_step(real_guide):
    """`aws cloudformation deploy` sobre `CodeUri: ./authorizer/` no sube el código a S3 (R10.4, MET-3)."""
    assert_clean("packaging", *real_guide)


def test_guide_packages_the_developer_code_in_s3_with_the_bucket_and_key_parameters(real_guide):
    """**Validates: Requirements 10.4** (D-7: `LambdaCodeBucket` y `<Modulo>CodeKey`)"""
    assert_clean("developer-code-s3", *real_guide)


def test_guide_explains_how_to_advance_to_the_next_phase_on_the_same_stack(real_guide):
    """**Validates: Requirements 10.4**"""
    assert_clean("phase-advance", *real_guide)


# ---------------------------------------------------------------------------
# La guía generada (R8.4, R8.5)
# ---------------------------------------------------------------------------

def test_guide_documents_the_revocation_table_write_contract_in_detail(real_guide):
    """**Validates: Requirements 8.4**"""
    assert_clean("revocation-contract", *real_guide)


def test_guide_declares_the_default_fail_open_mode_its_risk_and_how_to_change_it(real_guide):
    """**Validates: Requirements 8.5**"""
    assert_clean("fail-mode", *real_guide)


def test_guide_explains_the_revocation_delay_equals_the_authorizer_cache_ttl(real_guide):
    """**Validates: Requirements 8.5**"""
    assert_clean("revocation-delay", *real_guide)


def test_guide_tests_of_logout_and_revoked_tokens_promise_no_immediate_403(real_guide):
    """**Validates: Requirements 8.4, 8.5**"""
    assert_clean("revocation-tests", *real_guide)


def test_guide_does_not_promise_that_the_monolith_queries_the_in_memory_revocation_set(real_guide):
    """**Validates: Requirements 8.4** (nada consulta `_tokens_revocados`; la guía describe el contrato para quien lo implemente)"""
    assert_clean("monolith-claim", *real_guide)


# ---------------------------------------------------------------------------
# La guía generada (R11.4, P-13)
# ---------------------------------------------------------------------------

def test_guide_explains_how_to_roll_back_one_module_without_touching_the_others(real_guide):
    """**Validates: Requirements 11.4**"""
    assert_clean("rollback", *real_guide)


def test_guide_explains_how_to_invoke_the_rollback_from_a_pipeline_without_generating_it(real_guide):
    """**Validates: Requirements 11.4** (P-13: no se genera la definición del pipeline)"""
    assert_clean("pipeline", *real_guide)


def test_generator_writes_no_pipeline_definition(generated):
    """**Validates: Requirements 11.4** (P-13)"""
    files = created_files(generated)
    assert files, "El generador no creó ningún archivo"
    assert pipeline_file_findings(files) == [], files


# ---------------------------------------------------------------------------
# La guía generada (R29.1)
# ---------------------------------------------------------------------------

def test_every_script_and_file_the_guide_commands_cite_exists(real_guide):
    """Hoy la guía manda ejecutar `update_routing.py`, que ningún Skill crea. **Validates: Requirements 10.4**"""
    assert_clean("cited-files", *real_guide)


def test_guide_names_the_load_balancer_type_the_template_creates(real_guide):
    """La plantilla crea un NLB (Type: network). **Validates: Requirements 10.4**"""
    assert_clean("load-balancer", *real_guide)


# ---------------------------------------------------------------------------
# La guía generada (R28.2, R28.4, R28.5)
# ---------------------------------------------------------------------------

def test_guide_commands_fix_no_aws_region(real_guide):
    """**Validates: Requirements 28.2**"""
    assert_clean("fixed-region", *real_guide)


def test_guide_fixes_no_aws_account_id(real_guide):
    """**Validates: Requirements 28.2**"""
    assert_clean("fixed-account", *real_guide)


def test_guide_commands_take_the_environment_name_as_a_variable(real_guide):
    """**Validates: Requirements 28.2**"""
    assert_clean("fixed-environment", *real_guide)


def test_guide_carries_the_professional_review_warning(real_guide):
    """**Validates: Requirements 28.4**"""
    assert_clean("review-warning", *real_guide)


def test_guide_carries_the_proprietary_services_note(real_guide):
    """**Validates: Requirements 28.5**"""
    assert_clean("proprietary-note", *real_guide)


# ---------------------------------------------------------------------------
# La guía generada (R27.1, D-16)
# ---------------------------------------------------------------------------

def test_guide_has_a_generation_date_line_that_starts_with_the_agreed_prefix(real_guide):
    """**Validates: Requirements 27.1**"""
    assert_clean("generation-date", *real_guide)


def test_two_runs_give_a_guide_identical_except_for_generation_date_lines(tmp_path):
    """
    Dos ejecuciones con el mismo manifiesto y las mismas opciones dan la misma guía salvo las líneas que empiezan por
    `Fecha de generación:` (D-16). Hoy la guía lleva `**Generado:**` con microsegundos y difiere en cada ejecución.

    **Validates: Requirements 27.1**
    """
    entry = SkillEntry(folder="skill-03-strangler", script="generate_strangler.py",
                       args=("--manifest", "{manifest}", "--output", "{out}"))
    first_run = run_skill(entry, tmp_path).require_success()
    first = first_run.read(GUIDE)
    shutil.rmtree(first_run.out)
    second = run_skill(entry, tmp_path).require_success().read(GUIDE)
    differences = guide_differences(first, second)
    assert differences == [], (
        f"{GUIDE} difiere entre dos ejecuciones en líneas que no empiezan por «{TIMESTAMP_PREFIX}» (D-16):\n"
        + "\n".join(differences))


# ---------------------------------------------------------------------------
# Controles: guía mínima que cumple el diseño y variantes que violan cada criterio
# ---------------------------------------------------------------------------

def _design_output_files() -> FrozenSet[str]:
    """Salida que fija design.md («Skill 03, contrato») para el Monolito_Referencia: 5 fases y 15 rollbacks."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    modules = [step["module"] for step in manifest["migration_sequence"]]
    files = {"DEPLOYMENT_GUIDE.md", "routing-rules.json", "template-api-gateway.yaml", "template-authorizer.yaml",
             "authorizer/lambda_function.py", "authorizer/requirements.txt"}
    for k in range(1, len(modules) + 1):
        files.add(f"phases/template-api-phase-{k}.yaml")
        files.update(f"rollback/template-api-phase-{k}-without-{module}.yaml" for module in modules[:k])
    return frozenset(files)


CONTROL_CONTEXT = GuideContext(
    output_files=_design_output_files(),
    skill_files=frozenset({"scripts/generate_strangler.py", "SKILL.md", "README.md"}),
    local_code_templates=frozenset({"template-authorizer.yaml"}),
    load_balancer_types=frozenset({"network"}),
    default_environment="taller",
)

S_CODE_BY_DEVELOPER = "El código de las funciones lo aporta el desarrollador: el Skill no lo genera ni lo empaqueta."
S_SKILL_02_ORDER = "`template-vpc.yaml`, `template-rds.yaml` y `template-ssm.yaml`"
S_WRITER = "la aplicación migrada debe escribir el token revocado"
S_NO_MONOLITH_QUERY = ("El monolito de referencia guarda sus `jti` revocados en un conjunto en memoria (`_tokens_revocados`) "
                       "que nada consulta ni escribe en esta tabla.")
S_DEFAULT_MODE = "el authorizer aplica por defecto el modo `fail-open`"
S_RISK = "Riesgo: durante la caída de DynamoDB se aceptan tokens revocados."
S_PARAMETER = "`RevocationFailMode=closed`"
S_DELAY = ("Por eso un token revocado puede seguir aceptándose hasta que expire esa caché: el retraso de revocación es "
           "igual al TTL de la caché.")
S_TTL = "(300 por defecto, mayor que 0)"
S_NEXT_PHASE = "desplegar la plantilla de la fase siguiente sobre el mismo stack del API"
S_OTHER_MODULES = "sin tocar los demás módulos migrados"
S_NO_PIPELINE = "El Skill no genera la definición de ningún pipeline (ni GitHub Actions ni CodePipeline)."
S_TEST_CONDITION = ("Esta prueba solo aplica si tu aplicación implementa el contrato de escritura de la tabla de "
                    "revocación. ")
S_TEST_DELAY = ("Tras el logout, el token sigue aceptándose hasta que expire la caché del authorizer (TTL); pasado ese "
                "retraso, el authorizer niega el acceso con 403.")

AUTH_DEPLOY = r"""sam deploy \
  --template-file template-authorizer.yaml \
  --stack-name ${ENV_NAME}-authorizer \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
"""
AUTH_DEPLOY_PACKAGED = r"""sam package \
  --template-file template-authorizer.yaml \
  --s3-bucket $LAMBDA_CODE_BUCKET \
  --output-template-file packaged-authorizer.yaml

aws cloudformation deploy \
  --template-file packaged-authorizer.yaml \
  --stack-name ${ENV_NAME}-authorizer \
  --capabilities CAPABILITY_IAM \
"""
ROLLBACK_COMMAND = r"""sam deploy \
  --template-file rollback/template-api-phase-2-without-clientes.yaml \
  --stack-name ${ENV_NAME}-api \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName=$ENV_NAME \
  --region $AWS_REGION
"""
PIPELINE_COMMAND = r"""sam deploy \
  --template-file rollback/template-api-phase-2-without-clientes.yaml \
  --stack-name ${ENV_NAME}-api \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --no-confirm-changeset \
  --no-fail-on-empty-changeset \
  --region $AWS_REGION
"""
PHASE_COMMAND_HEAD = r"""  --template-file phases/template-api-phase-2.yaml \
  --stack-name ${ENV_NAME}-api \
"""

HEADER = (
    "# Deployment Guide — Skill 03: Orquestador Strangler Fig\n"
    "\n"
    "Fecha de generación: 2026-01-01T00:00:00+00:00\n"
    "**API Stage:** prod\n"
    "\n"
    f"> {policy.PROFESSIONAL_REVIEW_WARNING}\n"
    ">\n"
    f"> {policy.PROPRIETARY_DEPENDENCY_NOTE}\n"
    "\n"
    "---\n"
    "\n"
)

VARIABLES_SECTION = r"""## Variables

Los comandos usan variables de shell; la guía no escribe ninguna región, cuenta ni nombre de entorno fijos:

```bash
export AWS_REGION=<REGION>
export ENV_NAME=<ENV_NAME>
export LAMBDA_CODE_BUCKET=<BUCKET_DEL_CODIGO>
```

"""

ORDER_SECTION = (
    "## 🚀 Orden de despliegue\n"
    "\n"
    "Despliega en este orden: VPC, RDS, SSM, authorizer y la plantilla de la fase k.\n"
    "\n"
    "### Paso 1: VPC, RDS y SSM del Skill 02\n"
    "\n"
    f"Despliega con la guía del Skill 02, en este orden, {S_SKILL_02_ORDER}. El API importa de ellas la VPC y las subredes "
    "privadas.\n"
    "\n"
    "### Paso 2: Guardar el secreto JWT en SSM\n"
    "\n"
) + r"""```bash
export JWT_SECRET_KEY='<el mismo valor que usa el monolito Flask>'

aws ssm put-parameter \
  --name /$ENV_NAME/jwt-secret \
  --value "$JWT_SECRET_KEY" \
  --type SecureString \
  --overwrite \
  --region $AWS_REGION
```

### Paso 3: Desplegar el authorizer

```bash
cd authorizer
pip install -r requirements.txt -t .
cd ..

""" + AUTH_DEPLOY + r"""  --parameter-overrides \
      EnvironmentName=$ENV_NAME \
      JWTSecretKey=$(aws ssm get-parameter --name /$ENV_NAME/jwt-secret --with-decryption \
        --query Parameter.Value --output text --region $AWS_REGION) \
  --region $AWS_REGION
```

### Paso 4: Subir el código de tus funciones a S3

""" + S_CODE_BY_DEVELOPER + r""" Comprime el código de cada módulo y súbelo al bucket; las plantillas de fase lo reciben
en los parámetros `LambdaCodeBucket` y `<Modulo>CodeKey`:

```bash
aws s3 cp clientes.zip s3://$LAMBDA_CODE_BUCKET/clientes/clientes.zip --region $AWS_REGION
```

### Paso 5: Desplegar la plantilla de la fase

```bash
sam deploy \
  --template-file template-api-gateway.yaml \
  --stack-name ${ENV_NAME}-api \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName=$ENV_NAME \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
  --region $AWS_REGION
```

"""

CONTRACT_SECTION = (
    "## Contrato de la tabla de revocación\n"
    "\n"
    f"Al cerrar sesión, {S_WRITER} en la tabla DynamoDB `<ENV_NAME>-token-blacklist` (su nombre es la salida "
    "`TokenBlacklistTableName` del stack del authorizer). El authorizer solo lee esa tabla. " + S_NO_MONOLITH_QUERY +
    " Quien implemente la revocación debe respetar estos atributos:\n"
    "\n"
    "| Atributo | Tipo | Función | Contenido |\n"
    "|---|---|---|---|\n"
    "| `token_jti` | String | clave de partición | claim `jti` del token |\n"
    "| `expires_at` | Number | atributo TTL | expiración del token, en segundos desde epoch |\n"
    "\n"
)

FAIL_MODE_SECTION = (
    "## Modo de falla de la revocación\n"
    "\n"
    f"Si DynamoDB falla al consultar la revocación, {S_DEFAULT_MODE}: permite el token y registra el error. {S_RISK} "
    f"Para negar el acceso en esa situación, despliega el authorizer con {S_PARAMETER} (variable `REVOCATION_FAIL_MODE`); "
    "el costo es que se rechaza todo el tráfico autenticado mientras DynamoDB no responde.\n"
    "\n"
)

DELAY_SECTION = (
    "## Retraso de revocación y caché del authorizer\n"
    "\n"
    "La plantilla del API guarda en caché la decisión del authorizer durante `AuthorizerResultTtlInSeconds` segundos "
    f"{S_TTL}. {S_DELAY} Con TTL 0 la revocación es inmediata, pero cada petición invoca al authorizer.\n"
    "\n"
)

ADVANCE_SECTION = (
    "## Avanzar de fase\n"
    "\n"
    f"Pasar de la fase k a la fase k+1 requiere un solo cambio: {S_NEXT_PHASE}. Las plantillas están en `phases/`:\n"
    "\n"
    "```bash\n"
    "sam deploy \\\n"
    + PHASE_COMMAND_HEAD +
    "  --capabilities CAPABILITY_IAM \\\n"
    "  --resolve-s3 \\\n"
    "  --parameter-overrides \\\n"
    "      EnvironmentName=$ENV_NAME \\\n"
    "      LambdaCodeBucket=$LAMBDA_CODE_BUCKET \\\n"
    "      AuthCodeKey=auth/auth.zip \\\n"
    "      ClientesCodeKey=clientes/clientes.zip \\\n"
    "  --region $AWS_REGION\n"
    "```\n"
    "\n"
)

ROLLBACK_SECTION = (
    "## Revertir un módulo\n"
    "\n"
    f"Para devolver un módulo al monolito {S_OTHER_MODULES}, despliega la plantilla de rollback de ese módulo sobre el mismo "
    "stack. El resultado es la fase k sin ese módulo y repetirlo no cambia nada:\n"
    "\n"
    "```bash\n" + ROLLBACK_COMMAND + "```\n"
    "\n"
)

PIPELINE_SECTION = (
    "## Invocarlo desde un pipeline de CI/CD\n"
    "\n"
    f"{S_NO_PIPELINE} Para invocar el rollback desde tu pipeline, ejecuta este comando como un paso del trabajo, con la "
    "fase y el módulo como entradas:\n"
    "\n"
    "```bash\n" + PIPELINE_COMMAND + "```\n"
    "\n"
)

TESTS_SECTION = (
    "## 🧪 Pruebas de la fase 0\n"
    "\n"
    "### Prueba del login (público)\n"
    "\n"
) + r"""```bash
curl -X POST https://<API_URL>/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@example.com", "password": "password123"}'
```

### Prueba de revocación (logout)

""" + S_TEST_CONDITION + S_TEST_DELAY + """

## Solución de problemas

Si API Gateway responde 504, verifica que el NLB (Network Load Balancer) tiene destinos registrados:

```bash
aws elbv2 describe-target-health --target-group-arn <arn>
```
"""

COMPLIANT_GUIDE = (HEADER + VARIABLES_SECTION + ORDER_SECTION + CONTRACT_SECTION + FAIL_MODE_SECTION + DELAY_SECTION
                   + ADVANCE_SECTION + ROLLBACK_SECTION + PIPELINE_SECTION + TESTS_SECTION)


def _swap(old: str, new: str, count: int = 1) -> Callable[[str], str]:
    def apply(text: str) -> str:
        assert old in text, f"el texto de la guía mínima no contiene {old!r}"
        return text.replace(old, new, count)
    return apply


@dataclass(frozen=True)
class Violation:
    """Variante de la guía mínima que viola un criterio: el análisis que debe marcarla y el motivo que debe nombrar."""
    name: str
    check: str
    apply: Callable[[str], str]
    reason: str


VIOLATIONS = [
    Violation("rds-before-vpc", "deployment-order",
              _swap(S_SKILL_02_ORDER, "`template-rds.yaml`, `template-vpc.yaml` y `template-ssm.yaml`"), "VPC"),
    Violation("ssm-template-missing", "deployment-order", _swap(" y `template-ssm.yaml`", ""), "SSM"),
    Violation("api-template-before-the-authorizer", "deployment-order",
              _swap("Despliega con la guía del Skill 02", "Primero template-api-gateway.yaml. Despliega con la guía del Skill 02"),
              "fase k"),
    Violation("aws-deploy-of-local-code", "packaging", _swap(AUTH_DEPLOY, AUTH_DEPLOY.replace("sam deploy", "aws cloudformation deploy")
                                                              .replace("  --resolve-s3 \\\n", "")), "CodeUri"),
    Violation("no-s3-upload", "developer-code-s3",
              _swap("aws s3 cp clientes.zip s3://$LAMBDA_CODE_BUCKET/clientes/clientes.zip --region $AWS_REGION\n", ""), "aws s3"),
    Violation("no-bucket-parameter", "developer-code-s3",
              _swap("      LambdaCodeBucket=$LAMBDA_CODE_BUCKET \\\n", ""), "LambdaCodeBucket"),
    Violation("no-key-parameter", "developer-code-s3",
              _swap("      AuthCodeKey=auth/auth.zip \\\n      ClientesCodeKey=clientes/clientes.zip \\\n", ""), "CodeKey"),
    Violation("skill-claims-to-package-the-code", "developer-code-s3",
              _swap(S_CODE_BY_DEVELOPER, "El Skill empaqueta el código de las funciones."), "desarrollador"),
    Violation("no-phase-template-deploy", "phase-advance",
              _swap("phases/template-api-phase-2.yaml", "template-api-gateway.yaml"), "phases/template-api-phase"),
    Violation("phase-on-another-stack", "phase-advance",
              _swap(PHASE_COMMAND_HEAD, PHASE_COMMAND_HEAD.replace("${ENV_NAME}-api", "${ENV_NAME}-api-fase")), "stacks"),
    Violation("next-phase-not-explained", "phase-advance", _swap(S_NEXT_PHASE, "ejecutar el procedimiento de migración"),
              "fase siguiente"),
    Violation("token-jti-row-removed", "revocation-contract", _swap("| `token_jti` | String | clave de partición | claim `jti` del token |\n", ""),
              "token_jti"),
    Violation("token-jti-is-not-the-key", "revocation-contract", _swap("| clave de partición |", "| dato opcional |"), "clave"),
    Violation("expires-at-is-not-a-ttl", "revocation-contract", _swap("| atributo TTL |", "| atributo común |"), "TTL"),
    Violation("expires-at-without-epoch-seconds", "revocation-contract", _swap("en segundos desde epoch", "en texto"), "epoch"),
    Violation("application-not-told-to-write", "revocation-contract",
              _swap(S_WRITER, "se escribe el token revocado"), "debe escribir"),
    Violation("table-not-named", "revocation-contract",
              lambda text: text.replace("token-blacklist", "tabla").replace("TokenBlacklistTableName", "Salida"), "tabla de revocación"),
    Violation("fail-mode-section-removed", "fail-mode", _swap(FAIL_MODE_SECTION, ""), "fail-open"),
    Violation("no-section-about-revocation-at-all", "fail-mode",
              lambda text: text.replace(FAIL_MODE_SECTION, "").replace("## Contrato de la tabla de revocación", "## Contrato de la tabla")
              .replace("## Retraso de revocación y caché del authorizer", "## Caché del authorizer")
              .replace("### Prueba de revocación (logout)", "### Prueba de logout"), "sección"),
    Violation("default-mode-is-fail-closed", "fail-mode", _swap(S_DEFAULT_MODE, "el authorizer aplica por defecto el modo `fail-closed`"),
              "fail-open"),
    Violation("default-mode-not-declared", "fail-mode", _swap(S_DEFAULT_MODE, "el authorizer aplica un modo de falla"), "fail-open"),
    Violation("fail-open-risk-not-declared", "fail-mode", _swap(S_RISK + " ", ""), "riesgo"),
    Violation("no-parameter-to-change-the-mode", "fail-mode", _swap(S_PARAMETER, "otro ajuste"), "RevocationFailMode"),
    Violation("revocation-delay-removed", "revocation-delay", _swap(S_DELAY, "Esto reduce las llamadas al authorizer."),
              "retraso"),
    Violation("cache-ttl-is-zero", "revocation-delay", _swap(S_TTL, "(0 por defecto)"), "mayor que 0"),
    Violation("delay-section-removed", "revocation-delay", _swap(DELAY_SECTION, ""), "sección"),
    Violation("revoked-token-test-promises-an-immediate-403", "revocation-tests", _swap(S_TEST_DELAY, "Tras el logout, el authorizer niega el acceso con 403."),
              "caché"),
    Violation("logout-test-not-tied-to-the-write-contract", "revocation-tests", _swap(S_TEST_CONDITION, ""), "contrato"),
    Violation("monolith-queries-the-in-memory-set", "monolith-claim",
              _swap(S_NO_MONOLITH_QUERY, "El monolito consulta `_tokens_revocados` en cada petición."), "_tokens_revocados"),
    Violation("code-block-checks-the-in-memory-set", "monolith-claim",
              _swap("## Variables\n", "## Variables\n\n```python\nif token in _tokens_revocados: deny()\n```\n"), "_tokens_revocados"),
    Violation("rollback-section-removed", "rollback", _swap("## Revertir un módulo", "## Operaciones del módulo"), "revertir"),
    Violation("rollback-template-not-deployed", "rollback",
              lambda text: text.replace("rollback/template-api-phase-2-without-clientes.yaml", "template-api-gateway.yaml"),
              "rollback/template-api-phase"),
    Violation("rollback-on-another-stack", "rollback",
              _swap(ROLLBACK_COMMAND, ROLLBACK_COMMAND.replace("${ENV_NAME}-api", "${ENV_NAME}-api-rollback")), "stacks"),
    Violation("other-modules-not-mentioned", "rollback", _swap(S_OTHER_MODULES, "rápidamente"), "demás módulos"),
    Violation("pipeline-section-removed", "pipeline", _swap("## Invocarlo desde un pipeline de CI/CD", "## Más operaciones"), "pipeline"),
    Violation("pipeline-section-without-the-rollback-command", "pipeline",
              _swap(PIPELINE_COMMAND, PIPELINE_COMMAND.replace("rollback/template-api-phase-2-without-clientes.yaml",
                                                               "template-api-gateway.yaml")), "rollback/"),
    Violation("skill-generates-the-pipeline", "pipeline", _swap(S_NO_PIPELINE, "El Skill genera el pipeline de GitHub Actions."),
              "no genera"),
    Violation("cites-a-script-nobody-creates", "cited-files",
              _swap("### Paso 5: Desplegar la plantilla de la fase\n", "### Paso 5: Desplegar la plantilla de la fase\n\n"
                    "```bash\npython update_routing.py --phase 1\n```\n"), "update_routing.py"),
    Violation("cites-a-phase-template-that-does-not-exist", "cited-files",
              _swap("phases/template-api-phase-2.yaml", "phases/template-api-phase-9.yaml"), "template-api-phase-9"),
    Violation("says-alb-where-the-template-creates-an-nlb", "load-balancer",
              _swap("NLB (Network Load Balancer)", "ALB (Application Load Balancer)"), "NLB"),
    Violation("fixed-region-option", "fixed-region", _swap("--region $AWS_REGION", "--region us-east-1"), "us-east-1"),
    Violation("fixed-region-elsewhere", "fixed-region",
              _swap("aws s3 cp clientes.zip", "aws s3 cp --endpoint-url https://s3.eu-west-1.amazonaws.com clientes.zip"),
              "eu-west-1"),
    Violation("fixed-account", "fixed-account",
              _swap("--type SecureString", "--type SecureString --key-id arn:aws:kms:<REGION>:123456789012:key/x"), "123456789012"),
    Violation("fixed-environment-name-option", "fixed-environment", _swap("EnvironmentName=$ENV_NAME", "EnvironmentName=taller"),
              "EnvironmentName=taller"),
    Violation("fixed-environment-in-the-stack-name", "fixed-environment",
              _swap("--stack-name ${ENV_NAME}-authorizer", "--stack-name taller-authorizer"), "taller"),
    Violation("fixed-environment-in-the-ssm-path", "fixed-environment", _swap("--name /$ENV_NAME/jwt-secret", "--name /taller/jwt-secret"),
              "taller"),
    Violation("review-warning-removed", "review-warning", _swap(policy.PROFESSIONAL_REVIEW_WARNING, "Revisa esto."),
              policy.PROFESSIONAL_REVIEW_PHRASE),
    Violation("proprietary-note-removed", "proprietary-note", _swap(policy.PROPRIETARY_DEPENDENCY_NOTE, "Usa AWS."),
              policy.PROPRIETARY_DEPENDENCY_PHRASE),
    Violation("generation-date-line-removed", "generation-date", _swap("Fecha de generación: 2026-01-01T00:00:00+00:00\n", ""),
              "Fecha de generación:"),
    Violation("generation-date-uses-the-old-bold-label", "generation-date",
              _swap("Fecha de generación: 2026-01-01T00:00:00+00:00", "**Generado:** 2026-01-01T00:00:00+00:00"), "Fecha de generación:"),
    Violation("generation-date-with-bold-prefix", "generation-date",
              _swap("Fecha de generación: 2026-01-01T00:00:00+00:00", "**Fecha de generación:** 2026-01-01T00:00:00+00:00"),
              "Fecha de generación:"),
    Violation("generation-date-without-a-date", "generation-date",
              _swap("Fecha de generación: 2026-01-01T00:00:00+00:00", "Fecha de generación: ahora"), "fecha"),
]


def test_control_the_minimal_compliant_guide_passes_every_check():
    """La guía mínima cumple el diseño: ningún análisis la marca, y dos copias con otra fecha no difieren."""
    for check in CHECKS:
        assert_clean(check, COMPLIANT_GUIDE, CONTROL_CONTEXT)
    other_date = COMPLIANT_GUIDE.replace("2026-01-01T00:00:00", "2027-02-02T10:20:30")
    assert other_date != COMPLIANT_GUIDE and guide_differences(COMPLIANT_GUIDE, other_date) == []


def test_control_every_check_has_a_violating_variant():
    """Un análisis sin variante que lo rechace podría pasar en vacío sin que nadie lo note."""
    assert {violation.check for violation in VIOLATIONS} == set(CHECKS)


@pytest.mark.parametrize("violation", VIOLATIONS, ids=lambda v: f"{v.check}:{v.name}")
def test_control_each_violating_variant_is_rejected_for_its_reason(violation):
    variant = violation.apply(COMPLIANT_GUIDE)
    assert variant != COMPLIANT_GUIDE
    findings = CHECKS[violation.check](variant, CONTROL_CONTEXT)
    assert findings, f"{violation.check} aceptó la variante «{violation.name}»"
    assert violation.reason.lower() in "\n".join(findings).lower(), f"{violation.check}: {findings}"


VALID_VARIANTS = [
    ("region-braced-variable", "--region $AWS_REGION", "--region ${AWS_REGION}"),
    ("region-powershell-variable", "--region $AWS_REGION", "--region $env:AWS_REGION"),
    ("region-marker", "--region $AWS_REGION", "--region <REGION>"),
    ("environment-quoted-variable", "EnvironmentName=$ENV_NAME", 'EnvironmentName="${ENV_NAME}"'),
    ("environment-marker", "EnvironmentName=$ENV_NAME", "EnvironmentName=<ENV_NAME>"),
    ("authorizer-packaged-then-deployed", AUTH_DEPLOY, AUTH_DEPLOY_PACKAGED),
    ("template-file-with-equals", "--template-file rollback/template-api-phase-2-without-clientes.yaml",
     "--template-file=rollback/template-api-phase-2-without-clientes.yaml"),
    ("short-template-option", "--template-file phases/template-api-phase-2.yaml", "-t phases/template-api-phase-2.yaml"),
    ("template-path-with-a-placeholder", "phases/template-api-phase-2.yaml", "phases/template-api-phase-<k>.yaml"),
    ("fail-open-in-spanish", S_DEFAULT_MODE, "el authorizer aplica por defecto el modo de falla abierto"),
    ("default-mode-after-the-name", S_DEFAULT_MODE, "el modo `fail-open` es el que aplica el authorizer por defecto"),
    ("other-module-key-names", "AuthCodeKey=auth/auth.zip", "<Modulo>CodeKey=<CLAVE_DEL_CODIGO>"),
    ("a-lowercase-alb-in-a-url", "MonolithURL=<URL_DE_TU_MONOLITO>", "MonolithURL=http://internal-monolith-alb.local"),
    ("another-timestamp", "Fecha de generación: 2026-01-01T00:00:00+00:00", "Fecha de generación: 2026-12-31"),
    ("the-skill-script-by-a-placeholder-path", "cd authorizer\n",
     "cd authorizer\npython <SKILL_DIR>/scripts/generate_strangler.py --manifest migration-manifest.json\n"),
    ("the-skill-script-by-its-path", "### Paso 5: Desplegar la plantilla de la fase\n",
     "### Paso 5: Desplegar la plantilla de la fase\n\n```bash\npython scripts/generate_strangler.py --manifest migration-manifest.json\n```\n"),
    ("a-negated-mention-of-the-in-memory-set", "que nada consulta", "que ningún componente consulta"),
]


@pytest.mark.parametrize("name, old, new", VALID_VARIANTS, ids=[item[0] for item in VALID_VARIANTS])
def test_control_valid_variants_are_accepted(name, old, new):
    """Las formas válidas que la guía puede usar no se marcan: los análisis no son más estrictos que el diseño."""
    variant = _swap(old, new)(COMPLIANT_GUIDE)
    assert variant != COMPLIANT_GUIDE
    for check in CHECKS:
        assert_clean(check, variant, CONTROL_CONTEXT)


def test_control_the_minimal_guide_keeps_what_the_existing_guide_tests_require():
    """La guía mínima cumple también las pruebas existentes de la guía (las que deben seguir pasando tras la tarea 10.19)."""
    assert '--value "$JWT_SECRET_KEY"' in COMPLIANT_GUIDE
    assert "aws ssm get-parameter" in COMPLIANT_GUIDE and "--with-decryption" in COMPLIANT_GUIDE
    assert "JWTSecretKey=$(" in COMPLIANT_GUIDE
    assert "token_jti" in COMPLIANT_GUIDE and "expires_at" in COMPLIANT_GUIDE
    referenced = re.findall(r"--template-file\s+(\S+)", COMPLIANT_GUIDE)
    assert referenced and [t for t in referenced if t not in CONTROL_CONTEXT.output_files] == []
    assert COMPLIANT_GUIDE.index("template-authorizer.yaml") < COMPLIANT_GUIDE.index("template-api-gateway.yaml")
    assert "ApiStageName=prod" in COMPLIANT_GUIDE


def test_control_the_design_output_has_5_phases_15_rollbacks_and_no_compute_templates():
    files = CONTROL_CONTEXT.output_files
    assert len([f for f in files if f.startswith("phases/")]) == 5
    assert len([f for f in files if f.startswith("rollback/")]) == 15
    assert not [f for f in files if f.startswith("compute/")]


def test_control_packaging_requires_a_packaging_command_when_the_output_has_local_code():
    """Sin una orden `sam deploy`, `sam package` ni `aws cloudformation package`, el código local no llega a S3."""
    guide = COMPLIANT_GUIDE.replace("sam deploy", "aws cloudformation deploy").replace("  --resolve-s3 \\\n", "")
    context = GuideContext(frozenset(), frozenset(), frozenset({"template-other.yaml"}), frozenset(), "taller")
    findings = packaging_findings(guide, context)
    assert len(findings) == 1 and "empaqueta" in findings[0], findings
    assert packaging_findings(guide, GuideContext(frozenset(), frozenset(), frozenset(), frozenset(), "taller")) == []
    assert packaging_findings(COMPLIANT_GUIDE, context) == []


def test_control_the_default_mode_reader_picks_the_mode_nearest_to_the_default_marker():
    assert declared_default_modes("por defecto el modo fail-open; con closed se niega.") == ["open"]
    assert declared_default_modes("el modo fail-closed es el que se usa por defecto.") == ["closed"]
    assert declared_default_modes("fail-open es el modo por defecto; closed es opcional.") == ["open"]
    assert declared_default_modes("el authorizer admite fail-open y fail-closed.") == []


def test_control_the_pipeline_file_detector_flags_each_kind_and_accepts_the_skill_output():
    assert pipeline_file_findings(sorted(_design_output_files())) == []
    for path in (".github/workflows/deploy.yml", "buildspec.yml", "Jenkinsfile", ".gitlab-ci.yml", "azure-pipelines.yml",
                 "codepipeline.yaml", "rollback/pipeline.yaml", ".circleci/config.yml", "pipeline.json"):
        assert len(pipeline_file_findings([*_design_output_files(), path])) == 1, path


def test_control_the_context_reader_finds_local_code_load_balancers_and_the_default_environment(tmp_path):
    (tmp_path / "phases").mkdir()
    (tmp_path / "template-authorizer.yaml").write_text(
        "Transform: AWS::Serverless-2016-10-31\nParameters:\n  EnvironmentName:\n    Type: String\n    Default: dev\n"
        "Resources:\n  F:\n    Type: AWS::Serverless::Function\n    Properties:\n      CodeUri: ./authorizer/\n"
        "      Handler: a.b\n      Runtime: python3.11\n", encoding="utf-8")
    (tmp_path / "phases" / "template-api-phase-1.yaml").write_text(
        "Transform: AWS::Serverless-2016-10-31\nResources:\n  G:\n    Type: AWS::Serverless::Function\n    Properties:\n"
        "      CodeUri:\n        Bucket: b\n        Key: k\n      Handler: a.b\n      Runtime: python3.11\n"
        "  Balancer:\n    Type: AWS::ElasticLoadBalancingV2::LoadBalancer\n    Properties:\n      Type: network\n",
        encoding="utf-8")
    context = _context_from(tmp_path)
    assert context.local_code_templates == {"template-authorizer.yaml"}
    assert context.load_balancer_types == {"network"} and context.default_environment == "dev"
    assert context.output_files == {"template-authorizer.yaml", "phases/template-api-phase-1.yaml"}
    assert "scripts/generate_strangler.py" in context.skill_files
    assert not any("tests" in PurePosixPath(f).parts for f in context.skill_files)


def test_control_the_skill_02_template_names_match_its_registry_entry():
    """Los tres nombres de plantilla del Skill 02 que la guía cita son los que registra su entrada del registro."""
    assert {"template-vpc.reference.yaml", "template-rds.reference.yaml", "template-ssm.reference.yaml"} <= set(SKILL_02.templates)
