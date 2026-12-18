"""
Profundidad de la validación del Skill 05: plantillas con cfn-lint real (R15.1, R15.6, R15.7; Property 26).

Hecho comprobado con la ejecución original de T3 (commit 8e21ac6): con el template-s3.yaml tal como lo
generó el Skill 04 (YAML inválido) el Skill 05 declaraba "Validación EXITOSA", 100 % de cobertura y 3/3
gaps, mientras que cfn-lint reporta un error en esa misma plantilla. Hasta la tarea 16.2 esa comprobación
era un `xfail` estricto; R15.7 y R25.5 la convierten en una prueba normal.

Qué fija este archivo (fase roja de la tarea 16.2; la tarea 16.16 las pone en verde):
  - `test_skill_05_rejects_a_template_that_cfn_lint_rejects`: la plantilla S3 rota se rechaza (R15.7).
  - `test_skill_05_reports_exactly_the_findings_cfn_lint_gives_for_the_broken_template`: el reporte
    declara inválida la plantilla y lista el hallazgo de nivel Error con regla, línea y mensaje (R15.1).
  - `test_skill_05_rejects_a_mutated_template_of_phases_or_rollback`: una plantilla de `phases/` o de
    `rollback/` del Skill 03 que el Validador hoy no revisa (fila 5 del registro) también se rechaza.
  - Property 26 (Hypothesis): (a) con plantillas válidas y mutaciones inválidas, la plantilla se declara
    inválida si y solo si cfn-lint da al menos un Error y el reporte lista los mismos hallazgos; (b) para
    toda combinación de pasos ejecutados u omitidos, `deployment_ready` es verdadero si y solo si todos
    los pasos ejecutados pasaron.

El oráculo es cfn-lint ejecutado con el mismo mecanismo que `_test_support/cfn.py` (`lint_findings`).

Decisiones aprobadas del Skill 05 que estas pruebas suponen (ver `docs/ITERACION_SKILL_05.md`):
  - cfn-lint y `sam` se localizan con `shutil.which`: el Validador se ejecuta con un `PATH` que contiene
    una copia del ejecutable de cfn-lint y, según el caso, un `sam` falso o ningún `sam` (se quitan del
    `PATH` las carpetas que contienen `sam`). Así la propiedad compara contra cfn-lint y no contra
    `sam validate --lint` (que además tarda unos 8 s por plantilla).
  - las advertencias no cambian el código de salida (0); un Error de validación da el código 2.
  - `deployment_ready` depende solo de los pasos de validación (R15.6), no del estado de las brechas.
  - las 6 plantillas esperadas son obligatorias y cfn-lint revisa además las demás `*.yaml` bajo
    `serverless-output/` (por ejemplo las de `phases/` y `rollback/`).

El formato de `validation-report.json` no está fijado en el diseño; estas pruebas aceptan cualquiera que cumpla:
  - cada hallazgo de nivel Error es un objeto con regla, línea y mensaje (claves `rule`/`line`/`message`,
    `rule_id`/`line_number`/`message` o la forma cruda de cfn-lint) o una cadena que contiene los tres datos
    («E3003 línea 62: ...» o «ruta.yaml:62: E3003 ...»), y cada dato coincide con el de cfn-lint;
  - cada plantilla tiene un objeto con su ruta (`path`, `file`, `template` o `name`, que termina en la ruta
    relativa a `serverless-output/`) y su estado (`status`, `state` o `estado`): `invalid`/`inválido` si tiene
    al menos un Error; el hallazgo cuelga de ese objeto o lo nombra;
  - los pasos no ejecutados se listan con el estado `no ejecutado` junto al nombre del paso (`sam`) o bajo
    una clave `no_ejecutados`/`not_executed`.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_validation_depth.py -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from hypothesis import HealthCheck, Phase, example, given, settings, strategies as st

from _test_support import cfn
from _test_support.skill_registry import child_env

SCRIPTS = Path(__file__).resolve().parent.parent
REPO = SCRIPTS.parent.parent.parent
VALIDATOR = SCRIPTS / "validate_infrastructure.py"
S03 = REPO / "skills/skill-03-strangler/scripts/generate_strangler.py"
S04 = REPO / "skills/skill-04-uploads/scripts/generate_uploads.py"
S02 = REPO / "skills/skill-02-persistence/scripts/generate_persistence.py"
MANIFEST = REPO / "monolith" / "migration-manifest.json"

pytest.importorskip("cfnlint")

#: Las 6 plantillas que el Validador espera (EXPECTED_TEMPLATES), relativas a `serverless-output/`.
EXPECTED_TEMPLATES = (
    "persistence/template-vpc.yaml",
    "persistence/template-rds.yaml",
    "strangler/template-api-gateway.yaml",
    "strangler/template-authorizer.yaml",
    "uploads/template-s3.yaml",
    "uploads/template-presigned-lambda.yaml",
)

#: Paquetes de código Lambda que el Validador revisa (EXPECTED_LAMBDA_CODE), relativos a `serverless-output/`.
LAMBDA_PACKAGES = ("strangler/authorizer", "uploads/presigned-function")

PHASE_TEMPLATE = "strangler/phases/template-api-phase-3.yaml"
ROLLBACK_TEMPLATE = "strangler/rollback/template-api-phase-4-without-reportes.yaml"

#: Mutaciones inválidas por plantilla: (plantilla, nombre) -> (patrón de la línea, reemplazo | None).
#: Con `None` se quita el bloque que empieza en esa línea (la línea y lo que cuelga de ella con más sangría).
#: Cada una produce exactamente un Error de cfn-lint (comprobado con cfn-lint 1.61.0); la propiedad lo vuelve
#: a comprobar con el oráculo, de modo que una fila obsoleta de esta tabla hace fallar la prueba.
MUTATIONS: Dict[Tuple[str, str], Tuple[str, Optional[str]]] = {
    ("uploads/template-s3.yaml", "required_removed"): (r"^      PolicyDocument:\s*$", None),
    ("uploads/template-s3.yaml", "wrong_type"): (r"^(\s+MaxAge: ).*$", r"\g<1>forever"),
    ("uploads/template-s3.yaml", "unknown_resource_type"):
        (r"^(    Type: )AWS::S3::BucketPolicy\s*$", r"\1AWS::S3::BucketPolicyy"),
    ("uploads/template-s3.yaml", "broken_getatt"): (r"(- !GetAtt )UploadBucket\.Arn", r"\1NoSuchBucket.Arn"),
    ("uploads/template-presigned-lambda.yaml", "wrong_type"): (r"^(\s+MemorySize: ).*$", r"\g<1>big"),
    ("strangler/template-authorizer.yaml", "unknown_resource_type"):
        (r"^(    Type: )AWS::DynamoDB::Table\s*$", r"\1AWS::DynamoDB::Tabel"),
    ("strangler/template-authorizer.yaml", "wrong_type"): (r"^(\s+Timeout: ).*$", r"\g<1>slow"),
    ("persistence/template-rds.yaml", "broken_getatt"):
        (r"(RoleArn: !GetAtt )DBProxyRole\.Arn", r"\1NoSuchRole.Arn"),
    ("persistence/template-rds.yaml", "wrong_type"): (r"^(\s+BackupRetentionPeriod: ).*$", r"\g<1>week"),
    ("strangler/template-api-gateway.yaml", "required_removed"): (r"^      PathPart: api\s*$", None),
    ("strangler/template-api-gateway.yaml", "wrong_type"):
        (r"^(\s+HealthCheckIntervalSeconds: ).*$", r"\g<1>often"),
    (PHASE_TEMPLATE, "required_removed"): (r"^      PathPart: api\s*$", None),
    (ROLLBACK_TEMPLATE, "wrong_type"): (r"^(\s+HealthCheckIntervalSeconds: ).*$", r"\g<1>often"),
}

#: Mutaciones que cfn-lint acepta: el Validador no debe inventar un Error.
BENIGN = ("none", "comment")

#: Dominio de la Propiedad 26 (a): cada plantilla esperada sin tocar, con un comentario añadido y con cada
#: mutación inválida de la tabla.
CASES = (
    [(rel, name) for rel in EXPECTED_TEMPLATES for name in BENIGN]
    + sorted(key for key in MUTATIONS if key[0] in EXPECTED_TEMPLATES)
)


# ---------------------------------------------------------------------------
# Cadena 02 a 04 y espacios de trabajo
# ---------------------------------------------------------------------------

def _run(*args, **kwargs):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(REPO), **kwargs)


def _read(path: Path) -> str:
    return Path(path).read_bytes().decode("utf-8")


def _write(path: Path, text: str) -> None:
    """Escribe con LF en cualquier sistema, como los Skills (decisión 6 de Luis)."""
    Path(path).write_bytes(text.encode("utf-8"))


@pytest.fixture(scope="module")
def pristine_chain(tmp_path_factory):
    """Cadena 01->05 con la disposición por defecto y sin tocar: <ws>/monolith y <ws>/serverless-output."""
    ws = tmp_path_factory.mktemp("depth_chain")
    (ws / "monolith").mkdir()
    shutil.copyfile(MANIFEST, ws / "monolith" / "migration-manifest.json")
    out = ws / "serverless-output"
    for cmd in (
        [S02, "--manifest", MANIFEST, "--monolith", REPO / "monolith", "--output", out / "persistence"],
        [S03, "--manifest", MANIFEST, "--output", out / "strangler"],
        [S04, "--manifest", MANIFEST, "--output", out / "uploads", "--bucket-name", "depth-test"],
    ):
        assert _run(*cmd).returncode == 0
    return ws


def _copy_workspace(source: Path, dest: Path, *, only_expected: bool = False) -> Path:
    """Copia el espacio de trabajo (manifiesto y salida). Con `only_expected`, solo las 6 plantillas
    esperadas y los 2 paquetes de código Lambda: la validación completa tarda menos."""
    (dest / "monolith").mkdir(parents=True)
    shutil.copyfile(source / "monolith" / "migration-manifest.json", dest / "monolith" / "migration-manifest.json")
    src_out, dst_out = source / "serverless-output", dest / "serverless-output"
    if not only_expected:
        shutil.copytree(src_out, dst_out)
        return dest
    for rel in EXPECTED_TEMPLATES:
        (dst_out / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_out / rel, dst_out / rel)
    for rel in LAMBDA_PACKAGES:
        shutil.copytree(src_out / rel, dst_out / rel)
    return dest


@pytest.fixture(scope="module")
def workspace_with_broken_template(tmp_path_factory, pristine_chain):
    """Cadena 01->05 con la disposición por defecto, tras romper la plantilla S3 (YAML inválido)."""
    ws = _copy_workspace(pristine_chain, tmp_path_factory.mktemp("depth"))

    # El defecto original de T3: el primer origen CORS sin sangría.
    s3 = ws / "serverless-output" / "uploads" / "template-s3.yaml"
    _write(s3, _read(s3).replace("          - AllowedOrigins: !Ref AllowedOrigins",
                                 "- AllowedOrigins: !Ref AllowedOrigins"))
    return ws


# ---------------------------------------------------------------------------
# El Validador con cfn-lint localizable y `sam` ausente o falso
# ---------------------------------------------------------------------------

def _cfn_lint_executable() -> Path:
    """El ejecutable de cfn-lint del mismo entorno que el intérprete de las pruebas."""
    search = os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")])
    found = shutil.which("cfn-lint", path=search)
    assert found, "cfn-lint no está instalado como programa (python -m pip install -r requirements-dev.txt)"
    return Path(found)


def _install_fake_sam(directory: Path, passes: bool) -> None:
    """Un `sam` falso que contesta `--version` y sale con 0 (plantilla válida) o con 1 (inválida)."""
    if os.name == "nt":
        lines = ["@echo off", 'if "%~1"=="--version" goto version',
                 "echo plantilla valida" if passes else "echo sam falso: plantilla invalida 1>&2",
                 f"exit /b {0 if passes else 1}", ":version", "echo SAM CLI, version 1.175.0", "exit /b 0"]
        (directory / "sam.cmd").write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))
        return
    script = ('#!/bin/sh\nif [ "$1" = "--version" ]; then echo "SAM CLI, version 1.175.0"; exit 0; fi\n'
              + ('echo "plantilla valida"\nexit 0\n' if passes
                 else 'echo "sam falso: plantilla invalida" >&2\nexit 1\n'))
    path = directory / "sam"
    path.write_text(script, encoding="ascii")
    path.chmod(0o755)


def run_validator(ws: Path, sam: str = "absent") -> Tuple[subprocess.CompletedProcess, Optional[Dict[str, Any]]]:
    """
    Ejecuta el Validador sobre `ws` y devuelve (proceso, reporte JSON o None).

    `sam`: "absent" (ninguna carpeta del `PATH` contiene `sam`), "pass" o "fail" (un `sam` falso que sale con
    0 o con 1). Con cualquiera de los tres, `cfn-lint` se resuelve en el primer lugar del `PATH`.
    """
    tools = ws.with_name(ws.name + "-tools")
    if tools.exists():
        shutil.rmtree(tools)
    tools.mkdir()
    cfn_lint = _cfn_lint_executable()
    shutil.copy2(cfn_lint, tools / cfn_lint.name)
    if sam != "absent":
        _install_fake_sam(tools, passes=(sam == "pass"))
    without_sam = [entry for entry in os.environ.get("PATH", "").split(os.pathsep)
                   if entry and shutil.which("sam", path=entry) is None]
    proc = _run(VALIDATOR, "--manifest", ws / "monolith" / "migration-manifest.json",
                "--output", ws / "serverless-output" / "validation",
                env=child_env({"PATH": os.pathsep.join([str(tools), *without_sam])}), timeout=900)
    report_path = ws / "serverless-output" / "validation" / "validation-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    return proc, report


def _tail(proc: subprocess.CompletedProcess) -> str:
    return f"{proc.stdout[-700:]}\n{proc.stderr[-300:]}"


# ---------------------------------------------------------------------------
# Oráculo (cfn-lint) y lectura de lo que informa el Validador
# ---------------------------------------------------------------------------

Finding = Tuple[str, int, str]
_ORACLE: Dict[str, List[Finding]] = {}


def cfn_lint_errors(path: Path) -> List[Finding]:
    """Hallazgos de nivel Error de cfn-lint, (regla, línea, mensaje), con `_test_support/cfn.py`."""
    text = _read(path)
    if text not in _ORACLE:  # la salida de cfn-lint depende solo del contenido
        _ORACLE[text] = sorted(
            (f["Rule"]["Id"], f["Location"]["Start"]["LineNumber"], f["Message"])
            for f in cfn.lint_findings(Path(path)) if f.get("Level") == "Error")
    return _ORACLE[text]


_RULE_ID = re.compile(r"[EWI]\d{4}")
_LINE_IN_TEXT = re.compile(r"(?:l[ií]nea|line)\D{0,3}(\d+)|\.(?:ya?ml|json|template):(\d+)", re.IGNORECASE)
_PATH_KEYS = ("path", "file", "filename", "template", "name")
_STATE_KEYS = ("status", "state", "estado", "resultado")
_INVALID_STATES = {"invalid", "invalido", "inválido", "invalida", "inválida", "error", "failed", "fail"}
_NOT_EXECUTED = {"no ejecutado", "no_ejecutado", "not executed", "not_executed", "skipped"}


def _label(node: Dict[str, Any]) -> str:
    return " ".join(str(v).replace("\\", "/") for k, v in node.items()
                    if isinstance(v, str) and k.lower() in _PATH_KEYS)


def reported_error_findings(report: Any) -> List[Tuple[str, Optional[int], str, str]]:
    """
    Hallazgos de nivel Error que el reporte informa: (regla, línea, mensaje o texto, propietario).
    El propietario reúne las rutas y claves de los objetos que contienen el hallazgo.
    """
    found: List[Tuple[str, Optional[int], str, str]] = []

    def walk(node: Any, owner: str) -> None:
        if isinstance(node, dict):
            owner = f"{owner} {_label(node)}"
            rule = node.get("rule") or node.get("rule_id") or node.get("Rule") or node.get("id")
            if isinstance(rule, dict):
                rule = rule.get("Id")
            if isinstance(rule, str) and _RULE_ID.fullmatch(rule):
                location = node.get("Location")
                start = location.get("Start") if isinstance(location, dict) else None
                line = node.get("line") or node.get("line_number") or node.get("LineNumber") or \
                    (start or {}).get("LineNumber")
                found.append((rule, line, str(node.get("message") or node.get("Message") or ""), owner))
                return
            for key, value in node.items():
                walk(value, f"{owner} {key}")
        elif isinstance(node, list):
            for item in node:
                walk(item, owner)
        elif isinstance(node, str):
            rule = _RULE_ID.search(node)
            if rule:
                line = _LINE_IN_TEXT.search(node)
                number = (line.group(1) or line.group(2)) if line else None
                found.append((rule.group(0), int(number) if number else None, node, owner))

    walk(report, "")
    return [item for item in found if item[0].startswith("E")]


def same_findings(oracle: List[Finding], reported: List[Tuple[str, Optional[int], str, str]]) -> bool:
    """Cada hallazgo de cfn-lint aparece una vez, con su regla, su línea y su mensaje, y no hay otros."""
    pending = list(reported)
    for rule, line, message in oracle:
        hit = next((r for r in pending if r[0] == rule and r[1] == line and message in r[2]), None)
        if hit is None:
            return False
        pending.remove(hit)
    return not pending


def _entries_for(report: Any, rel: str) -> List[Dict[str, Any]]:
    """Objetos del reporte cuya ruta termina en `rel` (con / o \\)."""
    hits: List[Dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if any(isinstance(v, str) and k.lower() in _PATH_KEYS and v.replace("\\", "/").endswith(rel)
                   for k, v in node.items()):
                hits.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(report)
    return hits


def _states(node: Any) -> List[str]:
    if isinstance(node, dict):
        own = [str(v).lower() for k, v in node.items() if k.lower() in _STATE_KEYS and isinstance(v, str)]
        return own + [s for v in node.values() for s in _states(v)]
    if isinstance(node, list):
        return [s for item in node for s in _states(item)]
    return []


def declared_invalid(report: Any, rel: str) -> Optional[bool]:
    """True si el reporte declara inválida la plantilla `rel`, False si la declara de otro modo, None si no aparece."""
    entries = _entries_for(report, rel)
    if not entries:
        return None
    return any(state in _INVALID_STATES for entry in entries for state in _states(entry))


def lists_as_not_executed(report: Any, step: str) -> bool:
    """True si el reporte lista el paso `step` (por ejemplo `sam`) entre los pasos no ejecutados."""
    word = re.compile(rf"(?<![A-Za-z]){re.escape(step)}(?![A-Za-z])", re.IGNORECASE)

    def walk(node: Any, context: str) -> bool:
        if isinstance(node, dict):
            for key, value in node.items():
                by_value = isinstance(value, str) and value.strip().lower() in _NOT_EXECUTED
                by_key = any(token in key.lower() for token in ("no_ejecut", "not_exec", "skipped", "omitid"))
                if by_value and word.search(context + json.dumps(node, ensure_ascii=False)):
                    return True
                if by_key and word.search(json.dumps(value, ensure_ascii=False)):
                    return True
            return any(walk(value, f"{context} {key} ") for key, value in node.items())
        if isinstance(node, list):
            return any(walk(item, context) for item in node)
        return False

    return walk(report, "")


def _mutate(text: str, pattern: str, replacement: Optional[str]) -> str:
    regex = re.compile(pattern, re.MULTILINE)
    match = regex.search(text)
    assert match, f"el patrón de la mutación ya no coincide con la plantilla generada: {pattern}"
    if replacement is not None:
        return regex.sub(replacement, text, count=1)
    lines = text.splitlines(keepends=True)
    start = text.count("\n", 0, match.start())
    indent = len(lines[start]) - len(lines[start].lstrip(" "))
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip(" ")) > indent):
        end += 1
    return "".join(lines[:start] + lines[end:])


def apply_mutation(ws: Path, rel: str, name: str) -> Path:
    """Aplica la mutación `name` a la plantilla `rel` del espacio de trabajo y devuelve su ruta."""
    path = ws / "serverless-output" / rel
    text = _read(path)
    if name == "comment":
        text = text.rstrip("\n") + "\n# comentario agregado por la prueba\n"
    elif name != "none":
        text = _mutate(text, *MUTATIONS[(rel, name)])
    _write(path, text)
    return path


@pytest.fixture(scope="module")
def broken_validation(workspace_with_broken_template):
    """Salida del Validador sobre la cadena con la plantilla S3 rota: (proceso, reporte)."""
    proc, report = run_validator(workspace_with_broken_template)
    assert report is not None, f"el Validador no escribió validation-report.json:\n{_tail(proc)}"
    return proc, report


# ---------------------------------------------------------------------------
# R15.7 y R15.1: la plantilla S3 inválida
# ---------------------------------------------------------------------------

def test_the_broken_template_really_is_invalid(workspace_with_broken_template):
    """Control: cfn-lint sí detecta la plantilla rota."""
    errors = cfn.lint_errors(workspace_with_broken_template / "serverless-output" / "uploads" / "template-s3.yaml")
    assert errors and errors[0].startswith("E0000")


def test_skill_05_rejects_a_template_that_cfn_lint_rejects(broken_validation):
    proc, report = broken_validation
    assert proc.returncode != 0 and report["deployment_ready"] is False


def test_skill_05_reports_exactly_the_findings_cfn_lint_gives_for_the_broken_template(
        workspace_with_broken_template, broken_validation):
    """R15.1: plantilla declarada inválida e informe de cada hallazgo de nivel Error con regla, línea y mensaje."""
    proc, report = broken_validation
    oracle = cfn_lint_errors(workspace_with_broken_template / "serverless-output" / "uploads" / "template-s3.yaml")
    assert [rule for rule, _, _ in oracle] == ["E0000"], "control: cfn-lint da un solo Error E0000"

    reported = reported_error_findings(report)
    assert same_findings(oracle, reported), f"cfn-lint da {oracle}; el reporte informa {reported}"
    assert all("template-s3.yaml" in owner for _, _, _, owner in reported), \
        f"los hallazgos no se atribuyen a template-s3.yaml: {reported}"
    assert declared_invalid(report, "uploads/template-s3.yaml") is True
    assert proc.returncode == 2, f"validación con al menos un Error debe salir con 2:\n{_tail(proc)}"
    assert "EXITOSA" not in proc.stdout, "no debe imprimir «Validación EXITOSA» con una plantilla inválida"


@pytest.mark.parametrize("rel, mutation", [(PHASE_TEMPLATE, "required_removed"), (ROLLBACK_TEMPLATE, "wrong_type")],
                         ids=["phases", "rollback"])
def test_skill_05_rejects_a_mutated_template_of_phases_or_rollback(pristine_chain, tmp_path_factory, rel, mutation):
    """Fila 5 del registro: las plantillas que se despliegan fase a fase también se validan con cfn-lint."""
    ws = _copy_workspace(pristine_chain, tmp_path_factory.mktemp("depth_extra"))
    mutated = apply_mutation(ws, rel, mutation)
    oracle = cfn_lint_errors(mutated)
    assert len(oracle) == 1 and oracle[0][0].startswith("E"), f"control: cfn-lint da un Error: {oracle}"

    proc, report = run_validator(ws)
    assert report is not None, f"el Validador no escribió validation-report.json:\n{_tail(proc)}"
    assert proc.returncode != 0 and report["deployment_ready"] is False, \
        f"la plantilla {rel} es inválida para cfn-lint {oracle} y el Validador la deja pasar:\n{_tail(proc)}"
    reported = reported_error_findings(report)
    assert same_findings(oracle, reported), f"cfn-lint da {oracle}; el reporte informa {reported}"
    assert all(Path(rel).name in owner for _, _, _, owner in reported), f"hallazgos sin atribuir a {rel}: {reported}"


# ---------------------------------------------------------------------------
# Property 26 (a): lo que cfn-lint encuentra es lo que el Validador informa
# ---------------------------------------------------------------------------

_RUNS_A: Dict[Tuple[str, str], Tuple[subprocess.CompletedProcess, Optional[Dict[str, Any]]]] = {}

PROPERTY_26_MAX_EXAMPLES = 10


@settings(max_examples=PROPERTY_26_MAX_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow],
          phases=(Phase.explicit, Phase.reuse, Phase.generate))
@given(case=st.sampled_from(CASES))
@example(case=("uploads/template-s3.yaml", "required_removed"))
@example(case=("uploads/template-presigned-lambda.yaml", "wrong_type"))
@example(case=("strangler/template-authorizer.yaml", "unknown_resource_type"))
@example(case=("persistence/template-rds.yaml", "broken_getatt"))
@example(case=("uploads/template-s3.yaml", "none"))
def test_property_26_the_validator_reports_exactly_what_cfn_lint_finds(case, pristine_chain, tmp_path_factory):
    """
    **Validates: Requirements 15.1, 15.7**

    Property 26 (a). Con una plantilla esperada válida o mutada (propiedad requerida eliminada, tipo
    incorrecto, tipo de recurso inexistente, `GetAtt` roto), el Validador declara la plantilla inválida si y
    solo si cfn-lint da al menos un Error, sale con 2 (o con 0 si no hay ninguno), pone `deployment_ready` en
    falso (o verdadero) y lista los mismos hallazgos, con su regla, su línea y su mensaje.
    """
    rel, name = case
    ws = _copy_workspace(pristine_chain, tmp_path_factory.mktemp("p26a"), only_expected=True)
    mutated = apply_mutation(ws, rel, name)

    oracle = cfn_lint_errors(mutated)
    if name in BENIGN:
        assert not oracle, f"control: cfn-lint no debe dar Errores para {case}: {oracle}"
    else:
        assert oracle, f"control: la mutación {case} ya no produce ningún Error en cfn-lint"

    if case not in _RUNS_A:  # misma entrada, misma salida: no se repite la ejecución del Validador
        _RUNS_A[case] = run_validator(ws)
    proc, report = _RUNS_A[case]
    assert report is not None, f"el Validador no escribió validation-report.json:\n{_tail(proc)}"

    expect_invalid = bool(oracle)
    assert report["deployment_ready"] is (not expect_invalid), \
        f"{case}: cfn-lint da {oracle} y el Validador informa deployment_ready={report['deployment_ready']}"
    assert proc.returncode == (2 if expect_invalid else 0), \
        f"{case}: código de salida {proc.returncode} con cfn-lint {oracle}:\n{_tail(proc)}"
    assert declared_invalid(report, rel) is expect_invalid, f"{case}: estado de la plantilla en el reporte"
    reported = reported_error_findings(report)
    assert same_findings(oracle, reported), f"{case}: cfn-lint da {oracle}; el reporte informa {reported}"
    assert all(Path(rel).name in owner for _, _, _, owner in reported), f"{case}: hallazgos sin atribuir: {reported}"


# ---------------------------------------------------------------------------
# Property 26 (b): deployment_ready solo si todo lo ejecutado pasó
# ---------------------------------------------------------------------------

_RUNS_B: Dict[Tuple[bool, str, bool], Tuple[subprocess.CompletedProcess, Optional[Dict[str, Any]]]] = {}


@settings(max_examples=PROPERTY_26_MAX_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow],
          phases=(Phase.explicit, Phase.reuse, Phase.generate))
@given(lint_ok=st.booleans(), sam=st.sampled_from(["absent", "pass", "fail"]), code_ok=st.booleans())
@example(lint_ok=True, sam="absent", code_ok=True)
@example(lint_ok=True, sam="pass", code_ok=True)
@example(lint_ok=True, sam="fail", code_ok=True)
@example(lint_ok=False, sam="absent", code_ok=True)
@example(lint_ok=True, sam="pass", code_ok=False)
@example(lint_ok=False, sam="fail", code_ok=False)
def test_property_26_deployment_ready_only_when_every_executed_step_passed(
        lint_ok, sam, code_ok, pristine_chain, tmp_path_factory):
    """
    **Validates: Requirements 15.6**

    Property 26 (b). Pasos: cfn-lint sobre las plantillas (pasa o da un Error), `sam validate --lint` (no
    ejecutado porque `sam` no está, o un `sam` falso que pasa o falla) y el código Lambda (válido o con un
    error de sintaxis). `deployment_ready` es verdadero si y solo si todos los pasos ejecutados pasaron; el
    código de salida sale del mismo resultado, no se imprime «Validación EXITOSA» si algún paso falló y el
    reporte lista `sam` entre los pasos no ejecutados exactamente cuando no se ejecutó.
    """
    key = (lint_ok, sam, code_ok)
    if key not in _RUNS_B:
        ws = _copy_workspace(pristine_chain, tmp_path_factory.mktemp("p26b"), only_expected=True)
        if not lint_ok:
            mutated = apply_mutation(ws, "uploads/template-s3.yaml", "required_removed")
            assert cfn_lint_errors(mutated), "control: la plantilla mutada debe dar un Error en cfn-lint"
        if not code_ok:
            handler = ws / "serverless-output" / "strangler" / "authorizer" / "lambda_function.py"
            _write(handler, _read(handler).rstrip("\n") + "\n\ndef roto(:\n    pass\n")
        _RUNS_B[key] = run_validator(ws, sam=sam)
    proc, report = _RUNS_B[key]
    assert report is not None, f"el Validador no escribió validation-report.json:\n{_tail(proc)}"

    all_executed_passed = lint_ok and code_ok and sam in ("absent", "pass")
    assert report["deployment_ready"] is all_executed_passed, \
        f"{key}: deployment_ready={report['deployment_ready']}, esperado {all_executed_passed}"
    assert (proc.returncode == 0) is all_executed_passed, f"{key}: código de salida {proc.returncode}:\n{_tail(proc)}"
    if not all_executed_passed:
        assert "EXITOSA" not in proc.stdout, f"{key}: imprime «Validación EXITOSA» con un paso fallido"
    assert lists_as_not_executed(report, "sam") is (sam == "absent"), \
        f"{key}: el reporte debe listar `sam` como no ejecutado exactamente cuando no se ejecutó"
