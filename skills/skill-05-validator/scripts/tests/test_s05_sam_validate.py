"""
test_s05_sam_validate.py: SAM CLI ausente, cfn-lint ausente y pasos no ejecutados (tarea 16.3, en rojo).

Cubre R15.2, R15.3, R15.4 y R15.6 (cláusulas RES del Skill 5 y MET-3: una plantilla que no se valida no
puede darse por desplegable) y los dos hallazgos que el registro `docs/ITERACION_SKILL_05.md` asigna a esta
tarea: la opción `--workspace` (fila 12) y el código de salida 1 de una entrada inválida (fila 13).

El Validador se ejecuta como subproceso con un `--manifest` y un espacio de trabajo temporales construidos
con la salida real de los Skills 02 a 04 (disposición por defecto), y con un `PATH` controlado:

  - `sam` ausente: un `PATH` sin ninguna carpeta que contenga `sam` (el Validador localiza `sam` y `cfn-lint`
    con `shutil.which`, decisión 11 del registro);
  - `sam` presente: un ejecutable falso (`sam.cmd` en Windows, `sam` en el resto) al principio del `PATH`,
    que anota sus argumentos en un registro y termina con el código que fija la prueba;
  - cfn-lint ausente: un `PATH` sin ninguna carpeta que contenga `cfn-lint`.

El `PATH` de las ejecuciones con cfn-lint incluye la carpeta del intérprete (`Scripts` en un entorno virtual
de Windows, `bin` en Linux), donde pip instala `cfn-lint` aunque el entorno virtual no esté activado; sin ella,
`cfn-lint` podría no resolverse y toda ejecución esperaría `no verificado`. Una prueba de control comprueba que
`cfn-lint` se resuelve con ese `PATH` y otra que cada `PATH` simulado oculta solo la herramienta que simula.
Ninguna prueba ejecuta el `sam` real (cada `sam validate --lint` tarda unos 8 s).

Contrato del reporte que fijan estas pruebas (diseño, "Jerarquía de errores", Property 26):

  - `validation-report.json["steps"]`: lista de pasos, cada uno con `name` (el nombre menciona la herramienta:
    `cfn-lint` o `sam`) y `status`, uno de `aprobado`, `no ejecutado`, `no verificado` o `inválido`.
  - `validation-report.json["not_executed"]`: los nombres de los pasos en estado `no ejecutado`.
  - `validation-report.json["deployment_ready"]`: verdadero si y solo si todo paso ejecutado (cualquier estado
    distinto de `no ejecutado`) es `aprobado`; los pasos `no ejecutado` no lo bajan ni cuentan como aprobados.
  - Códigos de salida: 0 sin hallazgos de nivel Error, 1 entrada inválida o ausente, 2 al menos un Error,
    3 cfn-lint no disponible (`no verificado`).

Estas pruebas no se escriben contra una implementación: antes de la tarea 16.16 fallan por la aserción de
comportamiento (el Validador no ejecuta ninguna herramienta externa, no informa pasos y sale con 0 y
"Validación EXITOSA" sin haber validado nada).

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_sam_validate.py -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Set

import pytest

from _test_support.skill_registry import child_env

SCRIPTS = Path(__file__).resolve().parent.parent
REPO = SCRIPTS.parent.parent.parent
VALIDATOR = SCRIPTS / "validate_infrastructure.py"
S02 = REPO / "skills/skill-02-persistence/scripts/generate_persistence.py"
S03 = REPO / "skills/skill-03-strangler/scripts/generate_strangler.py"
S04 = REPO / "skills/skill-04-uploads/scripts/generate_uploads.py"
MONOLITH = REPO / "monolith"
MANIFEST = MONOLITH / "migration-manifest.json"

#: Las 6 plantillas que el Validador espera siempre (decisión 2 del registro).
EXPECTED_TEMPLATES = (
    "persistence/template-vpc.yaml",
    "persistence/template-rds.yaml",
    "strangler/template-api-gateway.yaml",
    "strangler/template-authorizer.yaml",
    "uploads/template-s3.yaml",
    "uploads/template-presigned-lambda.yaml",
)
#: Código Lambda que el Validador espera (y que la salida real trae con su `requirements.txt`).
EXPECTED_LAMBDA_CODE = (
    "strangler/authorizer/lambda_function.py",
    "uploads/presigned-function/lambda_function.py",
)
#: Plantillas de fases y de rollback: solo `cfn-lint` las revisa como "descubiertas"; `sam` no las toca.
PHASE_TEMPLATE = "strangler/phases/template-api-phase-1.yaml"
ROLLBACK_FOLDER = "strangler/rollback"
OBSERVABILITY_TEMPLATE = "observability/template-observability.yaml"

PASSED, NOT_EXECUTED, UNVERIFIED, INVALID = "aprobado", "no ejecutado", "no verificado", "inválido"
SAM, CFN_LINT = r"\bsam\b", r"cfn-?lint"

SAM_LOG, SAM_EXIT, SAM_MESSAGE = "S05_FAKE_SAM_LOG", "S05_FAKE_SAM_EXIT", "S05_FAKE_SAM_MESSAGE"
SAM_OK_MESSAGE = "FAKE-SAM-RESULT-VALID-TEMPLATE"
SAM_ERROR_MESSAGE = "FAKE-SAM-ERROR-SIMULATED-FAILURE"

_FAKE_SAM_WINDOWS = (
    "@echo off\r\n"
    "echo sam %* >> \"%S05_FAKE_SAM_LOG%\"\r\n"
    "if \"%S05_FAKE_SAM_EXIT%\"==\"0\" (echo %S05_FAKE_SAM_MESSAGE%) else (echo %S05_FAKE_SAM_MESSAGE% 1>&2)\r\n"
    "exit /b %S05_FAKE_SAM_EXIT%\r\n"
)
_FAKE_SAM_POSIX = (
    "#!/bin/sh\n"
    "echo \"sam $@\" >> \"$S05_FAKE_SAM_LOG\"\n"
    "if [ \"$S05_FAKE_SAM_EXIT\" = \"0\" ]; then echo \"$S05_FAKE_SAM_MESSAGE\"; "
    "else echo \"$S05_FAKE_SAM_MESSAGE\" >&2; fi\n"
    "exit \"$S05_FAKE_SAM_EXIT\"\n"
)


# ---------------------------------------------------------------------------
# PATH simulado y `sam` falso
# ---------------------------------------------------------------------------

def _folder_has(tool: str, folder: str) -> bool:
    return shutil.which(tool, path=folder) is not None


def search_path(*, hide: Sequence[str] = (), first: Sequence[Path] = ()) -> str:
    """
    `PATH` del subproceso: las carpetas de `first`, la del intérprete y las del `PATH` actual, sin ninguna
    carpeta que contenga alguna de las herramientas de `hide`. La carpeta del intérprete va incluida porque en
    un entorno virtual sin activar es donde pip instala `cfn-lint`.
    """
    folders: List[str] = [str(folder) for folder in first]
    for folder in [str(Path(sys.executable).parent), *os.environ.get("PATH", "").split(os.pathsep)]:
        if not folder or folder in folders or any(_folder_has(tool, folder) for tool in hide):
            continue
        folders.append(folder)
    return os.pathsep.join(folders)


def install_fake_sam(bin_dir: Path) -> Path:
    """Crea el `sam` falso en `bin_dir` (`sam.cmd` en Windows) y devuelve la carpeta."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        (bin_dir / "sam.cmd").write_bytes(_FAKE_SAM_WINDOWS.encode("ascii"))
    else:
        fake = bin_dir / "sam"
        fake.write_bytes(_FAKE_SAM_POSIX.encode("ascii"))
        fake.chmod(0o755)
    return bin_dir


def sam_calls(log: Path) -> List[str]:
    """Una línea por llamada al `sam` falso, con sus argumentos."""
    if not log.is_file():
        return []
    return [line.strip() for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.strip()]


def templates_in(call: str) -> Set[str]:
    """Plantillas (ruta relativa a `serverless-output/`, con `/`) que aparecen en una llamada a `sam`."""
    return {found.replace("\\", "/") for found in re.findall(r"serverless-output[\\/](\S+?\.ya?ml)", call)}


# ---------------------------------------------------------------------------
# Ejecución del Validador
# ---------------------------------------------------------------------------

@dataclass
class Run:
    proc: subprocess.CompletedProcess
    out: Path
    sam_log: Path

    @property
    def console(self) -> str:
        return f"{self.proc.stdout}\n{self.proc.stderr}"

    @property
    def report(self) -> Optional[dict]:
        path = self.out / "validation-report.json"
        return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else None

    @property
    def everything(self) -> str:
        """Consola y todos los archivos que escribió el Validador, para buscar texto en cualquiera de ellos."""
        texts = [self.console]
        if self.out.is_dir():
            texts += [path.read_text(encoding="utf-8-sig", errors="replace")
                      for path in sorted(self.out.iterdir()) if path.is_file()]
        return "\n".join(texts)

    def calls(self) -> List[str]:
        return sam_calls(self.sam_log)


def run_validator(manifest: Path, out: Path, *, path: str, workspace: Optional[Path] = None,
                  sam_exit: int = 0, sam_message: str = SAM_OK_MESSAGE) -> Run:
    """Ejecuta el Validador con un `PATH` fijo; `cwd` es la carpeta de salida, no el repositorio."""
    out.parent.mkdir(parents=True, exist_ok=True)
    log = out.parent / f"{out.name}-sam-calls.log"
    command = [sys.executable, str(VALIDATOR), "--manifest", str(manifest), "--output", str(out)]
    if workspace is not None:
        command += ["--workspace", str(workspace)]
    env = child_env({"PATH": path, SAM_LOG: str(log), SAM_EXIT: str(sam_exit), SAM_MESSAGE: sam_message})
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=str(out.parent), env=env, timeout=900)
    return Run(proc, out, log)


# ---------------------------------------------------------------------------
# Lectura del reporte
# ---------------------------------------------------------------------------

def steps_of(report: Optional[dict], tool: str) -> List[dict]:
    """Pasos del reporte cuyo nombre menciona la herramienta (expresión regular `tool`)."""
    assert report is not None, "el Validador no escribió validation-report.json"
    steps = report.get("steps")
    assert isinstance(steps, list) and steps, (
        "el reporte no informa el estado de cada paso de validación (`steps`, R15.6): "
        f"hoy solo tiene las claves {sorted(report)}")
    selected = [step for step in steps if re.search(tool, str(step.get("name", "")), re.IGNORECASE)]
    assert selected, f"el reporte no tiene ningún paso de `{tool}`: {[step.get('name') for step in steps]}"
    return selected


def not_executed_names(report: dict) -> Set[str]:
    listed = report.get("not_executed")
    assert isinstance(listed, list), (
        "el reporte no lista los pasos no ejecutados (`not_executed`, R15.6): "
        f"hoy solo tiene las claves {sorted(report)}")
    return {item if isinstance(item, str) else str(item.get("name")) for item in listed}


def expected_deployment_ready(report: dict) -> bool:
    """R15.6: verdadero si y solo si todo paso ejecutado (todo el que no es `no ejecutado`) está aprobado."""
    statuses = [step.get("status") for step in report["steps"] if step.get("status") != NOT_EXECUTED]
    return all(status == PASSED for status in statuses)


# ---------------------------------------------------------------------------
# Salida de los Skills 02 a 04 y escenarios (una ejecución del Validador por escenario)
# ---------------------------------------------------------------------------

def _run_generator(name: str, cwd: Path, *args) -> None:
    proc = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=str(cwd), env=child_env(), timeout=300)
    assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"


@pytest.fixture(scope="module")
def chain(tmp_path_factory) -> Path:
    """Espacio de trabajo con la disposición por defecto: <ws>/monolith y <ws>/serverless-output (Skills 02 a 04)."""
    root = tmp_path_factory.mktemp("s05-sam-validate")
    ws = root / "ws"
    (ws / "monolith").mkdir(parents=True)
    shutil.copyfile(MANIFEST, ws / "monolith" / "migration-manifest.json")
    out = ws / "serverless-output"
    _run_generator("skill-02", root, S02, "--manifest", MANIFEST, "--monolith", MONOLITH,
                   "--output", out / "persistence")
    _run_generator("skill-03", root, S03, "--manifest", MANIFEST, "--output", out / "strangler")
    _run_generator("skill-04", root, S04, "--manifest", MANIFEST, "--output", out / "uploads",
                   "--bucket-name", "sam-validate-test")
    for relative in (*EXPECTED_TEMPLATES, *EXPECTED_LAMBDA_CODE, PHASE_TEMPLATE):
        assert (out / relative).is_file(), f"la salida de los Skills 02 a 04 no trae {relative}"
    assert any((out / ROLLBACK_FOLDER).glob("*.yaml")), "la salida no trae plantillas de rollback"
    return ws


@pytest.fixture(scope="module")
def fake_sam_bin(tmp_path_factory) -> Path:
    return install_fake_sam(tmp_path_factory.mktemp("s05-fake-sam") / "bin")


@pytest.fixture(scope="module")
def chain_with_observability(chain, tmp_path_factory) -> Path:
    """Copia de la cadena con una plantilla de observabilidad (una plantilla válida cualquiera)."""
    ws = tmp_path_factory.mktemp("s05-observability") / "ws"
    shutil.copytree(chain, ws)
    target = ws / "serverless-output" / OBSERVABILITY_TEMPLATE
    target.parent.mkdir(parents=True)
    shutil.copyfile(ws / "serverless-output" / "persistence" / "template-vpc.yaml", target)
    return ws


def _manifest(ws: Path) -> Path:
    return ws / "monolith" / "migration-manifest.json"


@pytest.fixture(scope="module")
def sam_absent(chain, tmp_path_factory) -> Run:
    out = tmp_path_factory.mktemp("s05-sam-absent") / "validation"
    return run_validator(_manifest(chain), out, path=search_path(hide=("sam",)))


@pytest.fixture(scope="module")
def sam_ok(chain_with_observability, fake_sam_bin, tmp_path_factory) -> Run:
    out = tmp_path_factory.mktemp("s05-sam-ok") / "validation"
    return run_validator(_manifest(chain_with_observability), out, path=search_path(first=[fake_sam_bin]),
                         sam_exit=0, sam_message=SAM_OK_MESSAGE)


@pytest.fixture(scope="module")
def sam_fails(chain, fake_sam_bin, tmp_path_factory) -> Run:
    out = tmp_path_factory.mktemp("s05-sam-fails") / "validation"
    return run_validator(_manifest(chain), out, path=search_path(first=[fake_sam_bin]),
                         sam_exit=1, sam_message=SAM_ERROR_MESSAGE)


@pytest.fixture(scope="module")
def cfn_lint_absent(chain, fake_sam_bin, tmp_path_factory) -> Run:
    out = tmp_path_factory.mktemp("s05-cfn-lint-absent") / "validation"
    return run_validator(_manifest(chain), out, path=search_path(hide=("cfn-lint",), first=[fake_sam_bin]))


# ---------------------------------------------------------------------------
# Controles: el entorno de la prueba es el que se dice que es
# ---------------------------------------------------------------------------

def test_control_cfn_lint_resolves_with_the_path_the_tests_give_the_validator():
    """Sin esto, toda prueba que espera `deployment_ready: true` daría `no verificado` por el entorno."""
    found = shutil.which("cfn-lint", path=search_path(hide=("sam",)))
    assert found is not None, (
        "`cfn-lint` no se resuelve con el PATH de las pruebas ni en la carpeta del intérprete: "
        "instalar las dependencias de desarrollo (python -m pip install -r requirements-dev.txt)")


def test_control_each_simulated_path_hides_only_the_tool_it_simulates():
    without_sam = search_path(hide=("sam",))
    without_cfn_lint = search_path(hide=("cfn-lint",))
    assert shutil.which("sam", path=without_sam) is None
    assert shutil.which("cfn-lint", path=without_sam) is not None, (
        "`sam` y `cfn-lint` están en la misma carpeta: ocultar `sam` ocultó también `cfn-lint`; "
        "instalar una de las dos herramientas en otra carpeta para que la prueba pueda simular su ausencia")
    assert shutil.which("cfn-lint", path=without_cfn_lint) is None


def test_control_the_fake_sam_is_first_in_the_path_records_the_call_and_returns_the_exit_code(
        fake_sam_bin, tmp_path):
    path = search_path(first=[fake_sam_bin])
    found = shutil.which("sam", path=path)
    assert found is not None and Path(found).parent == fake_sam_bin

    log = tmp_path / "calls.log"
    env = child_env({SAM_LOG: str(log), SAM_EXIT: "1", SAM_MESSAGE: SAM_ERROR_MESSAGE})
    proc = subprocess.run([found, "validate", "--lint", "--template-file", str(tmp_path / "t.yaml")],
                          capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 1 and SAM_ERROR_MESSAGE in proc.stderr
    calls = sam_calls(log)
    assert len(calls) == 1 and calls[0].startswith("sam validate --lint --template-file") and "t.yaml" in calls[0]


# ---------------------------------------------------------------------------
# R15.3: sam ausente se informa "no ejecutado" y no suma como aprobado
# ---------------------------------------------------------------------------

def test_without_sam_the_sam_validate_step_is_reported_as_not_executed(sam_absent):
    """**Validates: Requirements 15.3**"""
    statuses = {step["name"]: step.get("status") for step in steps_of(sam_absent.report, SAM)}
    assert all(status == NOT_EXECUTED for status in statuses.values()), statuses
    assert NOT_EXECUTED in sam_absent.console.lower(), (
        f"la consola no dice que `sam validate` no se ejecutó:\n{sam_absent.console[-600:]}")


def test_without_sam_the_step_is_not_counted_as_passed(sam_absent):
    """**Validates: Requirements 15.3**"""
    sam_steps = steps_of(sam_absent.report, SAM)
    assert not [step for step in sam_steps if step.get("status") == PASSED], sam_steps
    assert sam_absent.calls() == [], "se llamó a un `sam` que no está en el PATH"


def test_without_sam_the_report_lists_the_step_and_deployment_ready_depends_only_on_the_executed_steps(sam_absent):
    """**Validates: Requirements 15.6**"""
    report = sam_absent.report
    sam_names = {step["name"] for step in steps_of(report, SAM)}
    assert sam_names <= not_executed_names(report)
    assert all(step.get("status") == PASSED for step in steps_of(report, CFN_LINT)), (
        "con cfn-lint disponible y la salida real de los Skills 02 a 04, cfn-lint debe quedar aprobado")
    assert report["deployment_ready"] is True and sam_absent.proc.returncode == 0, sam_absent.console[-800:]


# ---------------------------------------------------------------------------
# R15.2: con sam presente se ejecuta `sam validate --lint` y se informa su resultado
# ---------------------------------------------------------------------------

def test_with_sam_present_the_validator_runs_sam_validate_lint(sam_ok):
    """**Validates: Requirements 15.2**"""
    calls = sam_ok.calls()
    assert calls, f"el Validador no invocó a `sam`:\n{sam_ok.console[-800:]}"
    for call in calls:
        words = call.split()
        assert "validate" in words and "--lint" in words, call


def test_sam_validate_lint_runs_only_on_the_expected_templates_and_the_observability_one(sam_ok):
    """**Validates: Requirements 15.2** (decisión 2 del registro: no sobre las plantillas "descubiertas")."""
    validated: Set[str] = set()
    for call in sam_ok.calls():
        validated |= templates_in(call)
    assert validated == {*EXPECTED_TEMPLATES, OBSERVABILITY_TEMPLATE}, sorted(validated)


def test_with_sam_present_and_passing_the_steps_are_approved_and_not_listed_as_not_executed(sam_ok):
    """**Validates: Requirements 15.2, 15.6**"""
    report = sam_ok.report
    sam_steps = steps_of(report, SAM)
    assert all(step.get("status") == PASSED for step in sam_steps), sam_steps
    assert not ({step["name"] for step in sam_steps} & not_executed_names(report))
    assert report["deployment_ready"] is True and sam_ok.proc.returncode == 0, sam_ok.console[-800:]


def test_a_failing_sam_validate_is_reported_and_blocks_deployment_ready(sam_fails):
    """**Validates: Requirements 15.2, 15.6**"""
    report = sam_fails.report
    sam_steps = steps_of(report, SAM)
    assert any(step.get("status") == INVALID for step in sam_steps), sam_steps
    assert SAM_ERROR_MESSAGE in sam_fails.everything, "el resultado de `sam validate` no aparece en la consola ni en los reportes"
    assert report["deployment_ready"] is False
    assert sam_fails.proc.returncode == 2, sam_fails.console[-800:]


@pytest.mark.parametrize("scenario", ["sam_absent", "sam_ok", "sam_fails"])
def test_deployment_ready_is_true_only_when_every_executed_step_passed(scenario, request):
    """**Validates: Requirements 15.6**"""
    run: Run = request.getfixturevalue(scenario)
    report = run.report
    steps_of(report, CFN_LINT)  # exige que el reporte tenga pasos
    assert report["deployment_ready"] is expected_deployment_ready(report), report["steps"]


# ---------------------------------------------------------------------------
# R15.4: cfn-lint ausente es `no verificado`, código 3, con el mensaje de instalación
# ---------------------------------------------------------------------------

def test_without_cfn_lint_the_result_is_not_verified_and_the_exit_code_is_3(cfn_lint_absent):
    """**Validates: Requirements 15.4**"""
    assert cfn_lint_absent.proc.returncode == 3, cfn_lint_absent.console[-800:]
    assert UNVERIFIED in cfn_lint_absent.console.lower(), cfn_lint_absent.console[-800:]
    report = cfn_lint_absent.report
    if report is not None:  # el Validador puede terminar antes de escribir el reporte
        assert report.get("deployment_ready") is not True
        assert all(step.get("status") == UNVERIFIED for step in steps_of(report, CFN_LINT)), report["steps"]


def test_without_cfn_lint_the_message_says_how_to_install_it(cfn_lint_absent):
    """**Validates: Requirements 15.4**"""
    assert re.search(r"pip\s+install[^\n]*cfn-lint", cfn_lint_absent.console, re.IGNORECASE), (
        f"el mensaje no indica cómo instalar cfn-lint:\n{cfn_lint_absent.console[-800:]}")


def test_without_cfn_lint_no_successful_validation_is_declared(cfn_lint_absent):
    """**Validates: Requirements 15.4**"""
    # Se busca solo la palabra sin tilde: la consola de Windows no imprime "Validación" en UTF-8.
    assert "EXITOSA" not in cfn_lint_absent.everything.upper(), (
        "el Validador declaró una validación exitosa sin poder ejecutar cfn-lint")


# ---------------------------------------------------------------------------
# Fila 12 del registro: --workspace
# ---------------------------------------------------------------------------

def test_workspace_option_finds_the_output_when_the_manifest_is_not_next_to_it(chain, tmp_path):
    """El manifiesto está en una carpeta que no es hermana de `serverless-output/`; `--workspace` la señala."""
    manifest = tmp_path / "elsewhere" / "deep" / "migration-manifest.json"
    manifest.parent.mkdir(parents=True)
    shutil.copyfile(_manifest(chain), manifest)

    run = run_validator(manifest, tmp_path / "validation", path=search_path(hide=("sam",)), workspace=chain)

    assert "unrecognized arguments" not in run.proc.stderr, run.proc.stderr[-400:]
    assert run.proc.returncode == 0, run.console[-800:]
    assert run.report is not None and run.report["deployment_ready"] is True


def test_workspace_option_replaces_the_workspace_derived_from_the_manifest(chain, tmp_path):
    """Con el manifiesto en `<ws>/monolith/`, `--workspace` hacia una carpeta vacía sustituye a `<ws>`."""
    empty = tmp_path / "empty-workspace"
    empty.mkdir()

    run = run_validator(_manifest(chain), tmp_path / "validation", path=search_path(hide=("sam",)),
                        workspace=empty)

    assert "unrecognized arguments" not in run.proc.stderr, run.proc.stderr[-400:]
    assert run.report is not None, f"el Validador no escribió el reporte:\n{run.console[-800:]}"
    assert run.report["deployment_ready"] is False and run.proc.returncode == 2, run.console[-800:]


# ---------------------------------------------------------------------------
# Fila 13 del registro: entrada inválida, código 1, mensaje con el archivo y sin traceback
# ---------------------------------------------------------------------------

INVALID_MANIFESTS = {
    "missing": None,
    "invalid-json": '{"modules": [',
    "without-summary": '{"modules": []}',
}


@pytest.mark.parametrize("case", list(INVALID_MANIFESTS))
def test_an_invalid_manifest_exits_with_1_names_the_file_and_shows_no_traceback(case, tmp_path):
    """**Validates: Requirements 15.4** (el código 3 es solo de `no verificado`; el 1 es entrada inválida)."""
    manifest = tmp_path / "monolith" / f"manifiesto-{case}.json"
    manifest.parent.mkdir()
    if INVALID_MANIFESTS[case] is not None:
        manifest.write_text(INVALID_MANIFESTS[case], encoding="utf-8")

    run = run_validator(manifest, tmp_path / "validation", path=search_path(hide=("sam",)))

    # La línea "Cargando manifest: <ruta>" ya nombra el archivo antes de leerlo; el mensaje de error debe nombrarlo
    # por su cuenta, de modo que esa línea no cuenta.
    message = [line for line in run.console.splitlines() if not re.search(r"cargando|loading|leyendo", line, re.I)]
    problems: List[str] = []
    if run.proc.returncode != 1:
        problems.append(f"el código de salida es {run.proc.returncode} y debería ser 1")
    if not any(manifest.name in line for line in message):
        problems.append(f"el mensaje de error no nombra el archivo {manifest.name}")
    if "Traceback" in run.console:
        problems.append("la salida contiene un traceback")
    assert not problems, "; ".join(problems) + f"\n{run.console[-600:]}"
