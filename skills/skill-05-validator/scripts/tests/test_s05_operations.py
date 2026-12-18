"""
test_s05_operations.py — Operación: pruebas de handler, datos de desarrollo y entorno local (tarea 16.12, rojo).

Fija el contrato de `--generate operations` del Validador (R18.1 a R18.6; OG, PLA, ALC-X; GAP-10, GAP-11 y
GAP-13) con la salida real de los Skills 01 a 04 sobre el Monolito_Referencia, generada una sola vez por sesión
de pytest en una carpeta temporal. El Validador se ejecuta como subproceso, igual que en las demás pruebas del
Skill. Lo que el Validador genera se ejecuta aquí SOLO donde la prueba lo pide (las pruebas del authorizer y de
la función prefirmada, las de handler con un handler de prueba y el script de datos contra una base SQLite
temporal): esas ejecuciones las hace la prueba, nunca el Validador (R18.5).

Contrato de archivos que fija este archivo (relativo a `<workspace>/serverless-output/operations/`; el espacio
de trabajo es `--workspace` o, por defecto, `manifest.parent.parent`, y `--generate operations` genera primero y
valida después, de modo que el `gap-coverage.json` de esa misma ejecución ya ve los artefactos):
  events/<id del endpoint>.json    un evento de API Gateway (proxy REST) por endpoint de despliegue directo: 28
                                   archivos; el endpoint con `requires_architectural_transformation` no tiene.
  tests/test_handlers_<modulo>.py  una prueba por endpoint de despliegue directo de ese módulo (5 archivos).
                                   La ruta del handler es un parámetro: variable de entorno
                                   `HANDLER_PATH_<MODULO en mayúsculas>`; si el archivo no existe, CADA prueba de
                                   endpoint se omite (no el módulo entero) con un mensaje que nombra la variable y
                                   dice «no existe». Con un handler que cumple verifica `statusCode` (entero; éxito por
                                   método: GET, PUT y PATCH 200, POST 200 o 201, DELETE 200 o 204) y el formato de la
                                   respuesta (`body` texto JSON, `headers` diccionario si existe). El id del endpoint
                                   figura en el id de la prueba. El nombre de la función del handler queda libre: los
                                   handlers de prueba de este archivo definen `handler` (el `FunctionHandler` por
                                   defecto de las plantillas es `handler.handler`) y `lambda_handler`.
  tests/test_authorizer.py         pruebas del authorizer (`strangler/authorizer/lambda_function.py`; variable
                                   `AUTHORIZER_HANDLER_PATH` para cambiar la ruta), con casos de éxito y de error.
  tests/test_presigned_upload.py   pruebas de la función prefirmada (`uploads/presigned-function/lambda_function.py`;
                                   variable `PRESIGNED_HANDLER_PATH`), con casos de éxito y de error.
  seed_dev_data.py                 `--database-url <url>` (o la variable `DATABASE_URL`) y `--confirm-target <url>`:
                                   solo escribe si la confirmación es idéntica al destino; si falta o difiere, termina
                                   con código distinto de 0, nombra el destino (contraseña enmascarada) y
                                   `--confirm-target`, y no abre la base. Mecanismo que el diseño no fija: lo fija
                                   esta prueba. La URL nunca está en el archivo y no hay credenciales incrustadas.
  env.json                         formato de `sam local start-api --env-vars`: un objeto por id lógico de función,
                                   con las variables de entorno que la función declara y valores de texto. SIN
                                   `_warning` ni ninguna otra clave en la raíz (ver más abajo).
  LOCAL_DEV.md                     `sam local start-api --env-vars <env.json> -t <plantilla que existe>`, la
                                   advertencia de revisión profesional (el párrafo nombra env.json) y la nota de
                                   servicios propietarios.

Decisiones aprobadas del Skill 05 que estas pruebas aplican
  * (2)/(11) cfn-lint y `sam` se localizan con `shutil.which` y el PATH del subproceso incluye la carpeta del
    intérprete; aquí `sam` es un programa falso que registra cada llamada.
  * (7) Los JSON generados llevan `_warning` y no llevan marca de tiempo. EXCEPCIÓN que verificó la tarea:
    `env.json` NO puede llevar `_warning`. SAM CLI (1.175.0, `local_lambda.py::_make_env_vars`) exige que cada valor
    de la raíz sea un objeto y, si no, responde «Environment variables <texto> in incorrect format» (comprobado con
    `sam local invoke --env-vars` y una clave `_warning` de texto: código 1). Por eso la advertencia de `env.json`
    va en `LOCAL_DEV.md` (D-18: «en cada archivo que admita comentarios o en la guía asociada»).
  * Los scripts Python generados (`seed_dev_data.py` y las pruebas) llevan el bloque común `professional-review`
    como comentario; `LOCAL_DEV.md` lleva la advertencia y la nota de servicios propietarios (R28.4, R28.5).
  * R18.6: el Validador informa `cerrada` por artefacto (D-8): GAP-10, GAP-11 y GAP-13 son `cerrada` con sus
    archivos y `verifying_tests` apunta a ESTE archivo, que el Medidor ejecuta. La parte «pasa la prueba de R18.2»
    la cubre este mismo archivo (las pruebas generadas se ejecutan y pasan); el Validador no las ejecuta (R18.5).

Qué no está aquí: la propiedad opcional 16.13 (Property 32 con `manifests()`), las pruebas de la observabilidad
(16.11) ni el cierre de GAP-09.

Controles que ya pasan hoy: las pruebas `test_control_...` validan los detectores de este archivo.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_operations.py -q
"""
import getpass
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tokenize
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pytest

from _test_support import cfn

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL_DIR = SCRIPTS.parent
SKILLS = SKILL_DIR.parent
REPO = SKILLS.parent
MONOLITH = REPO / "monolith"
S01 = SKILLS / "skill-01-analyzer" / "scripts" / "analyze_monolith.py"
S02 = SKILLS / "skill-02-persistence" / "scripts" / "generate_persistence.py"
S03 = SKILLS / "skill-03-strangler" / "scripts" / "generate_strangler.py"
S04 = SKILLS / "skill-04-uploads" / "scripts" / "generate_uploads.py"
THIS_TEST = "skills/skill-05-validator/scripts/tests/test_s05_operations.py"

pytestmark = pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")

REVIEW_PHRASE = "ADVERTENCIA DE REVISIÓN PROFESIONAL"
PROPRIETARY_PHRASE = "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS"
EXAMPLE_ACCOUNT = "123456789012"

#: Variables y opciones que el contrato fija (ver la cabecera).
HANDLER_PATH_VAR = "HANDLER_PATH_{MODULE}"
AUTHORIZER_PATH_VAR = "AUTHORIZER_HANDLER_PATH"
PRESIGNED_PATH_VAR = "PRESIGNED_HANDLER_PATH"
DATABASE_URL_VAR = "DATABASE_URL"
URL_OPTION = "--database-url"
CONFIRM_OPTION = "--confirm-target"

#: Cifras del Monolito_Referencia (R16.2): 28 endpoints de despliegue directo y 1 con transformación.
DIRECT_COUNT, TRANSFORMATION_COUNT, MODULE_COUNT = 28, 1, 5
#: Funciones Lambda de las plantillas de la cadena: 5 de módulo, el authorizer y la función prefirmada.
FUNCTION_IDS = {"AuthFunction", "ClientesFunction", "ServiciosFunction", "TransaccionesFunction",
                "ReportesFunction", "AuthorizerFunction", "PresignedUrlFunction"}


# ---------------------------------------------------------------------------
# Manifiesto
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Endpoint:
    id: str
    module: str
    method: str
    path: str
    auth_required: bool
    admin_required: bool
    transformation: bool

    @property
    def placeholders(self) -> List[str]:
        return re.findall(r"\{(\w+)\}", self.path)


def load_endpoints(manifest_path: Path) -> List[Endpoint]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    return [Endpoint(e["id"], module["name"], e["method"], e["path"], bool(e["auth_required"]),
                     bool(e.get("admin_required")), bool(e["requires_architectural_transformation"]))
            for module in manifest["modules"] for e in module["endpoints"]]


def direct_of(endpoints: Sequence[Endpoint]) -> List[Endpoint]:
    return [e for e in endpoints if not e.transformation]


def modules_of(endpoints: Sequence[Endpoint]) -> List[str]:
    return sorted({e.module for e in direct_of(endpoints)})


# ---------------------------------------------------------------------------
# Registrador de lanzamientos (R18.5)
# ---------------------------------------------------------------------------

#: `sitecustomize.py` que el Validador carga por `PYTHONPATH`: anota cada subproceso, cada `os.system`/`exec`/`spawn`,
#: cada `runpy` y cada carga por ruta, y al salir los módulos de pytest o de `operations/` que quedaron importados.
#: Los hijos del Validador (cfn-lint, por ejemplo) lo cargan igual, de modo que un `python -m pytest` lanzado por el
#: Validador tampoco pasa desapercibido. Es evidencia de la ejecución, no una prueba de imposibilidad.
RECORDER = '''\
import atexit, json, os, sys
_LOG = os.environ.get("S05_LAUNCH_LOG")
_OPS = (os.environ.get("S05_OPS_DIR") or "").replace("\\\\", "/").lower()
if _LOG:
    def _emit(**entry):
        try:
            with open(_LOG, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\\n")
        except Exception:
            pass
    _emit(kind="loaded", argv=[str(a) for a in sys.argv])
    import subprocess
    _init = subprocess.Popen.__init__
    def _popen(self, args, *a, **kw):
        _emit(kind="popen", argv=[str(x) for x in args] if isinstance(args, (list, tuple)) else [str(args)])
        return _init(self, args, *a, **kw)
    subprocess.Popen.__init__ = _popen
    def _wrap(owner, name, label):
        original = getattr(owner, name)
        def inner(*a, **kw):
            _emit(kind=label + name, argv=[str(x) for x in a[:3]])
            return original(*a, **kw)
        setattr(owner, name, inner)
    for _name in ("system", "execv", "execve", "execvp", "execvpe", "execl", "execle", "execlp", "execlpe", "spawnv",
                  "spawnve", "spawnvp", "spawnvpe", "spawnl", "spawnle", "spawnlp", "spawnlpe", "startfile"):
        if hasattr(os, _name):
            _wrap(os, _name, "os.")
    import runpy
    _wrap(runpy, "run_path", "runpy.")
    _wrap(runpy, "run_module", "runpy.")
    import importlib.util
    _wrap(importlib.util, "spec_from_file_location", "importlib.")
    def _bye():
        suspicious = []
        for name, module in list(sys.modules.items()):
            file = str(getattr(module, "__file__", "") or "").replace("\\\\", "/")
            if name in ("pytest", "_pytest") or (_OPS and file.lower().startswith(_OPS)):
                suspicious.append(name)
        _emit(kind="exit", argv=[str(a) for a in sys.argv], modules=sorted(suspicious))
    atexit.register(_bye)
'''


def forbidden_launches(entries: List[dict], ops_dir: Optional[str] = None) -> List[str]:
    """
    Lanzamientos que el Validador no debe hacer: pytest, el script de datos, un `.py` de `operations/` (la carpeta
    `ops_dir` del espacio de trabajo; sin ella, cualquier `/operations/*.py`) o `sam local`.
    """
    problems = []
    ops_prefix = ops_dir.replace("\\", "/").lower() if ops_dir else None
    for entry in entries:
        kind = entry.get("kind", "")
        if kind == "exit":
            if entry.get("modules"):
                problems.append(f"módulos cargados al salir: {entry['modules']} ({' '.join(entry.get('argv', []))[:120]})")
            continue
        tokens = [t.replace("\\", "/") for t in entry.get("argv", [])]
        names = [Path(t).name.lower() for t in tokens]
        flat = " ".join(tokens).lower()
        if kind == "loaded":
            continue
        label = f"{kind}: {' '.join(tokens)[:140]}"
        if any(n in ("pytest", "pytest.exe", "py.test", "py.test.exe", "_pytest") for n in names) or \
                any(a == "-m" and b == "pytest" for a, b in zip(tokens, tokens[1:])):
            problems.append("pytest " + label)
        if "seed_dev_data" in flat:
            problems.append("script de datos " + label)
        in_operations = (ops_prefix in flat) if ops_prefix else re.search(r"/operations/[^ ]*\.py", flat)
        if in_operations and ".py" in flat:
            problems.append("archivo de operations " + label)
        if names and names[0].startswith("sam") and any(t in ("local", "start-api", "invoke", "start-lambda")
                                                        for t in tokens[1:3]):
            problems.append("sam local " + label)
    return problems


# ---------------------------------------------------------------------------
# Ejecución del Validador
# ---------------------------------------------------------------------------

def _child_env(fake_sam_dir: Path) -> Dict[str, str]:
    """Entorno del Validador: `sam` falso primero y la carpeta del intérprete (donde pip instala cfn-lint) después."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")}
    env["PATH"] = os.pathsep.join([str(fake_sam_dir), str(Path(sys.executable).parent), env.get("PATH", "")])
    env["FAKE_SAM_LOG"] = str(fake_sam_dir / "sam-calls.txt")
    return env


def _fake_sam(directory: Path) -> Path:
    """
    `sam` falso que registra sus argumentos en `FAKE_SAM_LOG`, imprime «valid SAM Template» y termina bien. Estas
    pruebas leen lo que el Validador genera y no dependen de SAM CLI (con el Validador completo, cada
    `sam validate --lint` real tarda unos 8 s por plantilla).
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sam.cmd").write_text(
        '@echo off\r\necho %* >> "%FAKE_SAM_LOG%"\r\necho valid SAM Template\r\nexit /b 0\r\n', encoding="ascii")
    posix = directory / "sam"
    posix.write_text('#!/bin/sh\necho "$@" >> "$FAKE_SAM_LOG"\necho \'valid SAM Template\'\nexit 0\n', encoding="ascii")
    posix.chmod(posix.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return directory


@dataclass
class Run:
    """Una ejecución del Validador sobre un espacio de trabajo de prueba."""
    ws: Path
    proc: subprocess.CompletedProcess
    launch_log: Optional[Path] = None
    sam_log: Optional[Path] = None

    @property
    def serverless(self) -> Path:
        return self.ws / "serverless-output"

    @property
    def ops(self) -> Path:
        return self.serverless / "operations"

    @property
    def out(self) -> Path:
        return self.serverless / "validation"

    def tail(self) -> str:
        return f"código {self.proc.returncode}\nstdout: ...{self.proc.stdout[-700:]}\nstderr: ...{self.proc.stderr[-400:]}"

    def require_generated(self) -> "Run":
        """Falla con la salida del Validador si `--generate operations` no terminó bien o no escribió `operations/`."""
        assert self.proc.returncode == 0, (
            "`--generate operations` debe terminar con código 0 y generar operations/\n" + self.tail())
        assert self.ops.is_dir(), f"el Validador no creó {self.ops.name}/ en serverless-output/\n{self.tail()}"
        return self

    def entries(self) -> Dict[str, dict]:
        path = self.out / "gap-coverage.json"
        assert path.is_file(), f"el Validador no escribió gap-coverage.json\n{self.tail()}"
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        gaps = document.get("gaps")
        assert isinstance(gaps, list), (
            f"gap-coverage.json no informa `gaps` (estado y evidencia por brecha); sus claves son {sorted(document)}")
        return {g["id"]: g for g in gaps if isinstance(g, dict) and "id" in g}

    def launches(self) -> List[dict]:
        if self.launch_log is None or not self.launch_log.is_file():
            return []
        return [json.loads(line) for line in self.launch_log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def sam_calls(self) -> List[str]:
        if self.sam_log is None or not self.sam_log.is_file():
            return []
        return [line.strip() for line in self.sam_log.read_text(encoding="utf-8", errors="replace").splitlines()
                if line.strip()]


def _run_skill(fake_sam: Path, cwd: Path, script: Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(cwd), env=_child_env(fake_sam), timeout=900)


def run_validator(ws: Path, fake_sam: Path, *extra, recorder_dir: Optional[Path] = None,
                  log_dir: Optional[Path] = None) -> Run:
    """El Validador sobre `ws` (`monolith/` y `serverless-output/`); el directorio de trabajo es `ws`."""
    env = _child_env(fake_sam)
    launch_log = sam_log = None
    if recorder_dir is not None and log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        launch_log, sam_log = log_dir / "launches.jsonl", log_dir / "sam-calls.txt"
        env.update(PYTHONPATH=str(recorder_dir), S05_LAUNCH_LOG=str(launch_log), FAKE_SAM_LOG=str(sam_log),
                   S05_OPS_DIR=(ws / "serverless-output" / "operations").as_posix())
    proc = subprocess.run(
        [sys.executable, str(SKILL_DIR / "scripts" / "validate_infrastructure.py"),
         "--manifest", str(ws / "monolith" / "migration-manifest.json"),
         "--output", str(ws / "serverless-output" / "validation"), *map(str, extra)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(ws), env=env, timeout=900)
    return Run(ws, proc, launch_log, sam_log)


def copy_workspace(source: Path, destination: Path) -> Path:
    shutil.copytree(source, destination, dirs_exist_ok=True, ignore=shutil.ignore_patterns("validation", "__pycache__"))
    return destination


# ---------------------------------------------------------------------------
# Ejecución de lo generado (la hace la prueba, nunca el Validador)
# ---------------------------------------------------------------------------

@dataclass
class Case:
    classname: str
    name: str
    outcome: str  # passed, failed, error, skipped
    message: str

    @property
    def label(self) -> str:
        return f"{self.classname}.{self.name}"


@dataclass
class PytestRun:
    proc: subprocess.CompletedProcess
    cases: List[Case]

    def count(self, outcome: str) -> int:
        return sum(1 for c in self.cases if c.outcome == outcome)

    def tail(self) -> str:
        return f"código {self.proc.returncode}\n{self.proc.stdout[-1500:]}\n{self.proc.stderr[-500:]}"


def parse_junit(path: Path) -> List[Case]:
    if not path.is_file():
        return []
    cases = []
    for testcase in ET.parse(path).getroot().iter("testcase"):
        outcome, message = "passed", ""
        for child in testcase:
            if child.tag in ("failure", "error"):
                outcome, message = ("failed" if child.tag == "failure" else "error"), child.get("message", "")
            elif child.tag == "skipped":
                outcome, message = "skipped", child.get("message", "")
        cases.append(Case(testcase.get("classname", ""), testcase.get("name", ""), outcome, message))
    return cases


def _test_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Entorno de los subprocesos de pytest: sin variables de AWS ni de rutas heredadas y sin escribir `.pyc`."""
    drop = ("HANDLER_PATH_", "AWS_", "JWT_SECRET_KEY", "BLACKLIST_TABLE_NAME", "REVOCATION_FAIL_MODE", "BUCKET_NAME",
            "DATABASE_URL", "AUTHORIZER_HANDLER_PATH", "PRESIGNED_HANDLER_PATH", "PYTHONPATH", "PYTHONIOENCODING",
            "PYTHONUTF8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "")])
    env.update(extra or {})
    return env


def run_generated_tests(files: Sequence[Path], rootdir: Path, report_dir: Path,
                        env_extra: Optional[Dict[str, str]] = None) -> PytestRun:
    """Ejecuta pytest en un subproceso sobre las pruebas generadas y lee su informe JUnit."""
    report_dir.mkdir(parents=True, exist_ok=True)
    report = report_dir / f"junit-{len(list(report_dir.glob('junit-*.xml')))}.xml"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *map(str, files), "-p", "no:cacheprovider", "--rootdir", str(rootdir),
         f"--junitxml={report}", "-q", "-rs"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(rootdir),
        env=_test_env(env_extra), timeout=600)
    return PytestRun(proc, parse_junit(report))


def read_text(path: Path) -> str:
    assert path.is_file(), f"no existe {path.name}"
    return path.read_text(encoding="utf-8-sig")


def only_file(directory: Path, pattern: str) -> Path:
    matches = sorted(directory.glob(pattern)) if directory.is_dir() else []
    assert len(matches) == 1, f"se esperaba un archivo `{pattern}` en {directory.name}/ y hay {[m.name for m in matches]}"
    return matches[0]


def endpoint_cases(cases: Sequence[Case], ep: Endpoint) -> List[Case]:
    """Pruebas cuyo id nombra al endpoint (`auth.login`, o `auth_login` si la prueba es una función por endpoint)."""
    forms = [re.escape(ep.id.lower()), re.escape(ep.id.lower().replace(".", "_"))]
    pattern = re.compile(r"(?<![a-z0-9])(?:" + "|".join(forms) + r")(?![a-z0-9])")
    return [c for c in cases if pattern.search(c.label.lower())]


# ---------------------------------------------------------------------------
# Fixtures de sesión: la salida de los Skills 01 a 04 y el Validador se ejecutan pocas veces
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def fake_sam_dir(tmp_path_factory) -> Path:
    return _fake_sam(tmp_path_factory.mktemp("s05_ops_fake_sam"))


@pytest.fixture(scope="session")
def recorder_dir(tmp_path_factory) -> Path:
    directory = tmp_path_factory.mktemp("s05_ops_recorder")
    (directory / "sitecustomize.py").write_text(RECORDER, encoding="utf-8")
    return directory


@pytest.fixture(scope="session")
def chain_ws(tmp_path_factory, fake_sam_dir) -> Path:
    """Espacio de trabajo con la disposición por defecto: `<ws>/monolith/` y `<ws>/serverless-output/` (Skills 01 a 04)."""
    ws = tmp_path_factory.mktemp("s05_ops_chain")
    (ws / "monolith").mkdir()
    manifest = ws / "monolith" / "migration-manifest.json"
    out = ws / "serverless-output"
    steps = [
        ("skill-01", S01, "--path", MONOLITH, "--output", manifest),
        ("skill-02", S02, "--manifest", manifest, "--monolith", MONOLITH, "--output", out / "persistence"),
        ("skill-03", S03, "--manifest", manifest, "--output", out / "strangler"),
        ("skill-04", S04, "--manifest", manifest, "--output", out / "uploads", "--bucket-name", "operations-test"),
    ]
    for name, script, *args in steps:
        proc = _run_skill(fake_sam_dir, ws, script, *args)
        assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"
    return ws


@pytest.fixture(scope="session")
def endpoints(chain_ws) -> List[Endpoint]:
    return load_endpoints(chain_ws / "monolith" / "migration-manifest.json")


@pytest.fixture(scope="session")
def gen_run(chain_ws, tmp_path_factory, fake_sam_dir, recorder_dir) -> Run:
    """`--generate operations` sobre la salida sin tocar, con el registrador de lanzamientos activo."""
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_ops_gen"))
    return run_validator(ws, fake_sam_dir, "--generate", "operations", recorder_dir=recorder_dir,
                         log_dir=tmp_path_factory.mktemp("s05_ops_gen_logs"))


@pytest.fixture(scope="session")
def second_run(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """La misma generación, por segunda vez, sobre otra copia (determinismo, R27.1)."""
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_ops_gen2"))
    return run_validator(ws, fake_sam_dir, "--generate", "operations")


@pytest.fixture(scope="session")
def without_models_run(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """`--generate operations` cuando la salida del Skill 02 no tiene modelos adaptados."""
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_ops_nomodels"))
    shutil.rmtree(ws / "serverless-output" / "persistence" / "db-layer")
    return run_validator(ws, fake_sam_dir, "--generate", "operations")


EXTRA_MODEL = '''\
from sqlalchemy import Boolean, Column, Integer, Numeric, String
from .base import Base


class Producto(Base):
    __tablename__ = 'productos'
    id = Column(Integer, primary_key=True)
    sku = Column(String(20), unique=True, nullable=False)
    nombre = Column(String(50), nullable=False)
    precio = Column(Numeric(10, 2), nullable=False)
    activo = Column(Boolean, default=True, nullable=False)
'''


@pytest.fixture(scope="session")
def extra_model_run(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """`--generate operations` cuando los modelos adaptados incluyen un modelo que el monolito no tiene."""
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_ops_extramodel"))
    models = ws / "serverless-output" / "persistence" / "db-layer" / "models"
    (models / "producto.py").write_bytes(EXTRA_MODEL.encode("utf-8"))
    with open(models / "__init__.py", "ab") as handle:
        handle.write(b"\nfrom .producto import Producto  # noqa: E402,F401\n")
    return run_validator(ws, fake_sam_dir, "--generate", "operations")


def _validate_after_deleting(source: Run, destination: Path, fake_sam: Path, deletions) -> Run:
    """Copia lo generado, borra artefactos y valida SIN `--generate` (no debe regenerar nada)."""
    ws = copy_workspace(source.ws, destination)
    ops = ws / "serverless-output" / "operations"
    for delete in deletions:
        delete(ops)
    return run_validator(ws, fake_sam)


def _delete(relative: str):
    def action(ops: Path):
        target = ops / relative
        assert target.is_file(), f"la prueba espera que exista {relative}"
        target.unlink()
    return action


def _delete_matching(pattern: str):
    def action(ops: Path):
        matches = sorted(ops.glob(pattern))
        assert matches, f"la prueba espera algún archivo {pattern}"
        matches[0].unlink()
    return action


def _strip_sam_local(ops: Path) -> None:
    guide = ops / "LOCAL_DEV.md"
    text = guide.read_text(encoding="utf-8")
    assert "sam local start-api" in text, "la prueba espera `sam local start-api` en LOCAL_DEV.md"
    guide.write_bytes(text.replace("sam local start-api", "sam local invoke").encode("utf-8"))


class Scenario:
    """
    Ejecución diferida del Validador: se construye en el cuerpo de la prueba, no al preparar el fixture, para que un
    `--generate` que todavía no existe falle como aserción de comportamiento y no como error de fixture.
    """

    def __init__(self, build):
        self._build, self._run = build, None

    def get(self) -> Run:
        if self._run is None:
            self._run = self._build()
        return self._run


@pytest.fixture(scope="session")
def missing_a(gen_run, tmp_path_factory, fake_sam_dir) -> Scenario:
    """Sin env.json, sin seed_dev_data.py y sin la prueba de la función prefirmada: un artefacto por brecha."""
    return Scenario(lambda: _validate_after_deleting(
        gen_run.require_generated(), tmp_path_factory.mktemp("s05_ops_missing_a"), fake_sam_dir,
        [_delete("env.json"), _delete("seed_dev_data.py"), _delete_matching("tests/test_*presigned*.py")]))


@pytest.fixture(scope="session")
def missing_b(gen_run, tmp_path_factory, fake_sam_dir) -> Scenario:
    """Sin un evento de un endpoint directo y con LOCAL_DEV.md sin `sam local start-api`; el seed sigue."""
    return Scenario(lambda: _validate_after_deleting(
        gen_run.require_generated(), tmp_path_factory.mktemp("s05_ops_missing_b"), fake_sam_dir,
        [_delete("events/auth.login.json"), _strip_sam_local]))


# ---------------------------------------------------------------------------
# Funciones y variables de entorno que declaran las plantillas generadas (R18.4)
# ---------------------------------------------------------------------------

def declared_environment(serverless: Path) -> List[tuple]:
    """
    `(plantilla, id lógico, variables)` de cada función Lambda de las plantillas de la salida. Las variables son las de
    `Globals.Function.Environment` más las de la propia función (SAM las combina antes de que `sam local` las lea).
    """
    found = []
    for template in sorted(serverless.rglob("*.yaml")):
        relative = template.relative_to(serverless).as_posix()
        if relative.split("/")[0] in ("operations", "validation", "observability"):
            continue
        document = cfn.load_template(template)
        if not isinstance(document, dict):
            continue
        defaults = (((document.get("Globals") or {}).get("Function") or {}).get("Environment") or {}).get("Variables") or {}
        for logical_id, resource in (document.get("Resources") or {}).items():
            if isinstance(resource, dict) and resource.get("Type") in ("AWS::Serverless::Function", "AWS::Lambda::Function"):
                own = ((resource.get("Properties") or {}).get("Environment") or {}).get("Variables") or {}
                found.append((relative, logical_id, set(defaults) | set(own)))
    return found


# ---------------------------------------------------------------------------
# Controles: los detectores de este archivo (pasan hoy)
# ---------------------------------------------------------------------------

def test_control_reference_manifest_has_28_direct_endpoints_and_one_with_transformation(endpoints):
    """Control (R16.2): el Monolito_Referencia tiene 28 endpoints de despliegue directo y 1 con transformación."""
    assert len(direct_of(endpoints)) == DIRECT_COUNT
    assert [e.id for e in endpoints if e.transformation] == ["transacciones.subir_adjunto"]
    assert len(endpoints) == DIRECT_COUNT + TRANSFORMATION_COUNT
    assert len(modules_of(endpoints)) == MODULE_COUNT


def test_control_template_functions_of_the_chain_are_the_seven_expected(chain_ws):
    """Control: las plantillas de la cadena definen 5 funciones de módulo, el authorizer y la función prefirmada."""
    declared = declared_environment(chain_ws / "serverless-output")
    assert {fid for _, fid, _ in declared} == FUNCTION_IDS
    assert all(variables for _, _, variables in declared)


def test_control_launch_detector_flags_only_what_the_validator_must_not_run():
    """Control (R18.5): el detector marca pytest, el script de datos, un .py de operations y `sam local`; deja cfn-lint y `sam validate`."""
    bad = [
        {"kind": "popen", "argv": ["C:/venv/python.exe", "-m", "pytest", "operations/tests"]},
        {"kind": "popen", "argv": ["pytest.exe", "operations"]},
        {"kind": "popen", "argv": ["python", "seed_dev_data.py"]},
        {"kind": "os.system", "argv": ["python C:/ws/serverless-output/operations/tests/test_authorizer.py"]},
        {"kind": "popen", "argv": ["C:/Program Files/Amazon/sam.cmd", "local", "start-api"]},
        {"kind": "popen", "argv": ["sam", "local", "invoke", "AuthFunction"]},
        {"kind": "exit", "argv": ["validate_infrastructure.py"], "modules": ["_pytest"]},
    ]
    good = [
        {"kind": "popen", "argv": ["cfn-lint", "--format", "json", "template.yaml"]},
        {"kind": "popen", "argv": ["python", "-c", "from cfnlint.runner import main; main()", "template.yaml"]},
        {"kind": "popen", "argv": ["C:/Users/x/AppData/Local/Temp/sam.cmd", "validate", "--lint", "-t", "t.yaml"]},
        {"kind": "loaded", "argv": ["validate_infrastructure.py", "--generate", "operations"]},
        {"kind": "exit", "argv": ["validate_infrastructure.py"], "modules": []},
    ]
    assert all(forbidden_launches([entry]) for entry in bad)
    assert forbidden_launches(good) == []
    elsewhere = {"kind": "popen", "argv": ["python", "C:/venv/Lib/site-packages/otra/operations/tool.py"]}
    assert forbidden_launches([elsewhere]) and not forbidden_launches([elsewhere], "C:/ws/serverless-output/operations")


def test_control_recorder_logs_subprocesses_and_pytest_imports(recorder_dir, tmp_path):
    """Control (R18.5): con `PYTHONPATH` apuntando al registrador, un subproceso y un `import pytest` quedan anotados."""
    log = tmp_path / "launches.jsonl"
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env.update(PYTHONPATH=str(recorder_dir), S05_LAUNCH_LOG=str(log))
    code = "import subprocess, sys; subprocess.run([sys.executable, '-c', 'pass']); import pytest"
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)
    assert proc.returncode == 0, proc.stderr[-400:]
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    kinds = [e["kind"] for e in entries]
    assert "loaded" in kinds and "popen" in kinds and "exit" in kinds
    assert any(e["kind"] == "exit" and "pytest" in e.get("modules", []) for e in entries)
    assert forbidden_launches(entries), "el detector debe marcar el `import pytest` del control"


# ---------------------------------------------------------------------------
# R18.1: un evento de ejemplo y una prueba pytest por endpoint de despliegue directo
# ---------------------------------------------------------------------------

def test_generation_creates_every_operations_artifact(gen_run, endpoints):
    """R18.1, R18.3, R18.4: `--generate operations` termina bien y crea eventos, pruebas, script de datos, env.json y guía."""
    run = gen_run.require_generated()
    ops = run.ops
    expected = ["seed_dev_data.py", "env.json", "LOCAL_DEV.md"]
    expected += [f"events/{e.id}.json" for e in direct_of(endpoints)]
    expected += [f"tests/test_handlers_{m}.py" for m in modules_of(endpoints)]
    missing = [name for name in expected if not (ops / name).is_file()]
    for pattern in ("tests/test_*authorizer*.py", "tests/test_*presigned*.py"):
        if len(list(ops.glob(pattern))) != 1:
            missing.append(pattern)
    assert not missing, f"faltan en operations/: {missing}\n{run.tail()}"


def test_events_cover_exactly_the_direct_endpoints(gen_run, endpoints):
    """R18.1, R16.2: 28 eventos, uno por endpoint de despliegue directo; el endpoint con transformación no tiene evento."""
    run = gen_run.require_generated()
    found = {p.name for p in (run.ops / "events").glob("*.json")}
    expected = {f"{e.id}.json" for e in direct_of(endpoints)}
    assert len(expected) == DIRECT_COUNT
    assert found == expected, f"sobran {sorted(found - expected)}; faltan {sorted(expected - found)}"
    assert not (run.ops / "events" / "transacciones.subir_adjunto.json").exists()


def test_each_event_is_an_api_gateway_proxy_event_for_its_endpoint(gen_run, endpoints):
    """R18.1: cada evento describe su endpoint (método, ruta, parámetros, autorización, cuerpo) y no lleva datos reales."""
    run = gen_run.require_generated()
    jwt_like = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*$")
    problems = []
    for ep in direct_of(endpoints):
        path = run.ops / "events" / f"{ep.id}.json"
        if not path.is_file():
            problems.append(f"{ep.id}: falta {path.name}")
            continue
        event = json.loads(path.read_text(encoding="utf-8-sig"))
        warning = event.get("_warning")
        if not (isinstance(warning, str) and warning.startswith(REVIEW_PHRASE)):
            problems.append(f"{ep.id}: `_warning` debe empezar por la advertencia de revisión profesional")
        if "timestamp" in event:
            problems.append(f"{ep.id}: lleva `timestamp`")
        if event.get("httpMethod") != ep.method:
            problems.append(f"{ep.id}: httpMethod {event.get('httpMethod')!r} != {ep.method!r}")
        if str(event.get("resource", "")).rstrip("/") != ep.path.rstrip("/"):
            problems.append(f"{ep.id}: resource {event.get('resource')!r} != {ep.path!r}")
        params = event.get("pathParameters") or {}
        if sorted(params) != sorted(ep.placeholders) or not all(isinstance(v, str) and v for v in params.values()):
            problems.append(f"{ep.id}: pathParameters {event.get('pathParameters')!r} no corresponde a {ep.placeholders}")
        concrete = ep.path
        for name, value in params.items():
            concrete = concrete.replace("{" + name + "}", str(value))
        if str(event.get("path", "")).rstrip("/") != concrete.rstrip("/"):
            problems.append(f"{ep.id}: path {event.get('path')!r} != {concrete!r}")
        context = event.get("requestContext")
        if not isinstance(context, dict):
            problems.append(f"{ep.id}: sin requestContext")
            context = {}
        if context.get("httpMethod") != ep.method or str(context.get("resourcePath", "")).rstrip("/") != ep.path.rstrip("/"):
            problems.append(f"{ep.id}: requestContext.httpMethod/resourcePath no corresponden al endpoint")
        if str(context.get("accountId", EXAMPLE_ACCOUNT)) != EXAMPLE_ACCOUNT:
            problems.append(f"{ep.id}: accountId {context.get('accountId')!r} (solo {EXAMPLE_ACCOUNT} como ejemplo)")
        headers = event.get("headers") if isinstance(event.get("headers"), dict) else {}
        authorization = headers.get("Authorization")
        if ep.auth_required:
            token = str(authorization or "")[len("Bearer "):] if str(authorization or "").startswith("Bearer ") else ""
            if not token or jwt_like.match(token):
                problems.append(f"{ep.id}: Authorization debe ser `Bearer <marcador>` y no un JWT real: {authorization!r}")
            authorizer = context.get("authorizer")
            role = authorizer.get("userRole") if isinstance(authorizer, dict) else None
            if not (isinstance(authorizer, dict) and authorizer.get("userId")):
                problems.append(f"{ep.id}: endpoint con auth_required sin requestContext.authorizer.userId")
            if ep.admin_required and role != "admin":
                problems.append(f"{ep.id}: endpoint de administrador con userRole {role!r}")
        else:
            if authorization:
                problems.append(f"{ep.id}: endpoint público con encabezado Authorization")
            if context.get("authorizer"):
                problems.append(f"{ep.id}: endpoint público con requestContext.authorizer")
        body = event.get("body")
        if ep.method in ("POST", "PUT", "PATCH"):
            try:
                ok = isinstance(body, str) and isinstance(json.loads(body), dict)
            except ValueError:
                ok = False
            if not ok:
                problems.append(f"{ep.id}: body debe ser un objeto JSON en texto: {body!r}")
        elif body is not None:
            problems.append(f"{ep.id}: {ep.method} sin cuerpo, y body es {body!r}")
        if event.get("isBase64Encoded") is not False:
            problems.append(f"{ep.id}: isBase64Encoded debe ser false")
    assert not problems, "\n".join(problems)


def test_handler_tests_are_skipped_one_by_one_with_an_explicit_message_when_the_handler_is_missing(
        gen_run, endpoints, tmp_path_factory):
    """
    R18.1: sin el archivo del handler (la ruta es un parámetro), cada prueba de endpoint se omite con un mensaje que
    nombra la variable de la ruta y dice que no existe; no se cuenta como fallo y el endpoint con transformación no tiene prueba.
    """
    run = gen_run.require_generated()
    copy = copy_workspace(run.ws, tmp_path_factory.mktemp("s05_ops_skip"))
    ops = copy / "serverless-output" / "operations"
    files = sorted((ops / "tests").glob("test_handlers_*.py"))
    assert [f.name for f in files] == [f"test_handlers_{m}.py" for m in modules_of(endpoints)]
    result = run_generated_tests(files, ops, tmp_path_factory.mktemp("s05_ops_skip_report"))
    problems = []
    for ep in direct_of(endpoints):
        found = endpoint_cases(result.cases, ep)
        if len(found) != 1:
            problems.append(f"{ep.id}: {len(found)} pruebas (se espera exactamente una)")
            continue
        variable = HANDLER_PATH_VAR.format(MODULE=ep.module.upper())
        if found[0].outcome != "skipped":
            problems.append(f"{ep.id}: {found[0].outcome}, se esperaba skipped")
        elif variable not in found[0].message or "no existe" not in found[0].message.lower():
            problems.append(f"{ep.id}: el mensaje de omisión debe nombrar {variable} y decir «no existe»: {found[0].message!r}")
    transformation = next(e for e in endpoints if e.transformation)
    if endpoint_cases(result.cases, transformation):
        problems.append(f"{transformation.id}: tiene prueba de despliegue directo y no debe")
    assert not problems, "\n".join(problems) + "\n" + result.tail()
    assert result.proc.returncode == 0, "omitir todas las pruebas no es un fallo\n" + result.tail()


STUB_CONFORMING = '''\
import json


def handler(event, context):
    method = event.get("httpMethod")
    return {"statusCode": 201 if method == "POST" else 200,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"ok": True, "metodo": method})}


lambda_handler = handler
'''
STUB_BAD_STATUS = '''\
import json


def handler(event, context):
    return {"statusCode": 500, "headers": {"Content-Type": "application/json"}, "body": json.dumps({"error": "boom"})}


lambda_handler = handler
'''
STUB_BAD_FORMAT = '''\
def handler(event, context):
    return {"status": 200, "body": {"ok": True}}


lambda_handler = handler
'''


@pytest.mark.parametrize("kind,source,outcomes", [
    pytest.param("conforming", STUB_CONFORMING, ("passed",), id="conforming"),
    pytest.param("bad_status_code", STUB_BAD_STATUS, ("failed", "error"), id="bad_status_code"),
    pytest.param("bad_response_format", STUB_BAD_FORMAT, ("failed", "error"), id="bad_response_format"),
])
def test_handler_tests_check_status_code_and_response_format(kind, source, outcomes, gen_run, endpoints,
                                                             tmp_path_factory):
    """
    R18.1: con la ruta del handler dada por `HANDLER_PATH_<MODULO>`, la prueba de cada endpoint invoca el handler con su
    evento y pasa con una respuesta de API Gateway correcta (200 o 201 según el método) y falla con un código 500 o con
    una respuesta sin `statusCode` ni `body` en texto.
    """
    run = gen_run.require_generated()
    copy = copy_workspace(run.ws, tmp_path_factory.mktemp(f"s05_ops_handlers_{kind}"))
    ops = copy / "serverless-output" / "operations"
    stubs = {}
    for module in modules_of(endpoints):
        stub = ops.parent.parent / "stubs" / module / "handler.py"
        stub.parent.mkdir(parents=True)
        stub.write_text(source, encoding="utf-8")
        stubs[HANDLER_PATH_VAR.format(MODULE=module.upper())] = str(stub)
    files = sorted((ops / "tests").glob("test_handlers_*.py"))
    result = run_generated_tests(files, ops, tmp_path_factory.mktemp(f"s05_ops_handlers_{kind}_report"), stubs)
    problems = []
    for ep in direct_of(endpoints):
        found = endpoint_cases(result.cases, ep)
        if len(found) != 1:
            problems.append(f"{ep.id}: {len(found)} pruebas (se espera exactamente una)")
        elif found[0].outcome not in outcomes:
            problems.append(f"{ep.id}: {found[0].outcome}, se esperaba {'/'.join(outcomes)}: {found[0].message[:120]!r}")
    assert not problems, "\n".join(problems) + "\n" + result.tail()
    assert (result.proc.returncode == 0) == (kind == "conforming"), result.tail()


# ---------------------------------------------------------------------------
# R18.2: las pruebas del authorizer y de la función prefirmada se ejecutan y pasan, con casos de éxito y de error
# ---------------------------------------------------------------------------

#: Mutantes: el handler real, envuelto para que un solo tipo de caso cambie de resultado. Si los casos de éxito y de
#: error de la prueba generada son reales, cada mutante rompe exactamente un tipo y deja pasar el otro.
AUTHORIZER_MUTANTS = {
    "allows_what_it_should_deny": '''\
_real_lambda_handler = lambda_handler


def lambda_handler(event, context):
    result = _real_lambda_handler(event, context)
    if result["policyDocument"]["Statement"][0]["Effect"] == "Deny":
        return generate_policy("mutant", "Allow", "*")
    return result
''',
    "denies_what_it_should_allow": '''\
_real_lambda_handler = lambda_handler


def lambda_handler(event, context):
    result = _real_lambda_handler(event, context)
    if result["policyDocument"]["Statement"][0]["Effect"] == "Allow":
        return deny_policy()
    return result
''',
}
PRESIGNED_MUTANTS = {
    "accepts_what_it_should_reject": '''\
_real_lambda_handler = lambda_handler


def lambda_handler(event, context):
    result = _real_lambda_handler(event, context)
    if result["statusCode"] != 200:
        return json_response(200, {"upload_url": "https://example.invalid", "fields": {}, "file_key": "uploads/x"})
    return result
''',
    "rejects_what_it_should_accept": '''\
_real_lambda_handler = lambda_handler


def lambda_handler(event, context):
    result = _real_lambda_handler(event, context)
    if result["statusCode"] == 200:
        return error_response(400, "mutante")
    return result
''',
}
TARGETS = {
    "authorizer": ("tests/test_*authorizer*.py", AUTHORIZER_PATH_VAR, "strangler/authorizer/lambda_function.py"),
    "presigned": ("tests/test_*presigned*.py", PRESIGNED_PATH_VAR, "uploads/presigned-function/lambda_function.py"),
}


@pytest.mark.parametrize("target", ["authorizer", "presigned"])
def test_generated_tests_for_authorizer_and_presigned_function_run_in_a_pytest_subprocess_and_pass(
        target, gen_run, tmp_path_factory):
    """R18.2: pytest, en un subproceso, ejecuta las pruebas generadas contra el código real de los Skills 03 y 04 y todas pasan."""
    run = gen_run.require_generated()
    copy = copy_workspace(run.ws, tmp_path_factory.mktemp(f"s05_ops_{target}"))
    ops = copy / "serverless-output" / "operations"
    pattern = TARGETS[target][0]
    result = run_generated_tests([only_file(ops, pattern)], ops, tmp_path_factory.mktemp(f"s05_ops_{target}_report"))
    assert result.proc.returncode == 0, result.tail()
    assert result.count("passed") >= 4, f"se esperaban al menos 4 casos (éxito y error): {len(result.cases)}\n{result.tail()}"
    assert result.count("failed") == result.count("error") == result.count("skipped") == 0, result.tail()


@pytest.mark.parametrize("target,mutant", [
    ("authorizer", "allows_what_it_should_deny"),
    ("authorizer", "denies_what_it_should_allow"),
    ("presigned", "accepts_what_it_should_reject"),
    ("presigned", "rejects_what_it_should_accept"),
])
def test_generated_tests_have_error_cases_and_success_cases(target, mutant, gen_run, tmp_path_factory):
    """
    R18.2: las pruebas generadas tienen casos de error y de éxito: un handler que cambia solo uno de los dos tipos de
    resultado hace fallar algunos casos y deja pasar otros (la ruta del handler es un parámetro).
    """
    run = gen_run.require_generated()
    copy = copy_workspace(run.ws, tmp_path_factory.mktemp(f"s05_ops_{target}_{mutant}"))
    ops = copy / "serverless-output" / "operations"
    pattern, variable, relative = TARGETS[target]
    mutants = AUTHORIZER_MUTANTS if target == "authorizer" else PRESIGNED_MUTANTS
    handler = copy / "mutants" / mutant / "lambda_function.py"
    handler.parent.mkdir(parents=True)
    handler.write_text((copy / "serverless-output" / relative).read_text(encoding="utf-8") + "\n\n" + mutants[mutant],
                       encoding="utf-8")
    result = run_generated_tests([only_file(ops, pattern)], ops, tmp_path_factory.mktemp(f"s05_ops_{target}_m_report"),
                                 {variable: str(handler)})
    assert result.proc.returncode != 0, f"las pruebas generadas no detectan el mutante {mutant}\n{result.tail()}"
    assert result.count("failed") >= 1, f"ningún caso falla con el mutante {mutant}\n{result.tail()}"
    assert result.count("passed") >= 1, f"ningún caso pasa con el mutante {mutant}: falta un tipo de caso\n{result.tail()}"


# ---------------------------------------------------------------------------
# R18.3: script de datos de desarrollo, con confirmación explícita del destino
# ---------------------------------------------------------------------------

CREATE_SCHEMA = '''\
import sys
from sqlalchemy import create_engine
sys.path.insert(0, sys.argv[1])
import models
models.Base.metadata.create_all(create_engine(sys.argv[2]))
'''
COUNT_ROWS = '''\
import json, sys
from sqlalchemy import create_engine, inspect, text
engine = create_engine(sys.argv[1])
with engine.connect() as connection:
    counts = {t: connection.execute(text('select count(*) from "%s"' % t)).scalar()
              for t in inspect(engine).get_table_names()}
    violations = len(connection.execute(text("PRAGMA foreign_key_check")).fetchall())
print(json.dumps({"counts": counts, "fk_violations": violations}))
'''


def sqlite_url(path: Path) -> str:
    return "sqlite:///" + path.as_posix()


def _python(code: str, *args, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=_test_env(), timeout=timeout)


def create_schema(ws: Path, url: str) -> None:
    """Crea las tablas de los modelos adaptados en la base de prueba (lo que haría Alembic en un entorno real)."""
    proc = _python(CREATE_SCHEMA, ws / "serverless-output" / "persistence" / "db-layer", url)
    assert proc.returncode == 0, f"no se pudo crear el esquema de prueba:\n{proc.stderr[-600:]}"


def count_rows(url: str) -> dict:
    proc = _python(COUNT_ROWS, url)
    assert proc.returncode == 0, f"no se pudo leer la base de prueba:\n{proc.stderr[-600:]}"
    return json.loads(proc.stdout)


def run_seed(ws: Path, *args, env_extra: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
    ops = ws / "serverless-output" / "operations"
    return subprocess.run([sys.executable, str(ops / "seed_dev_data.py"), *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", cwd=str(ops), env=_test_env(env_extra),
                          timeout=180)


def model_tables(ws: Path) -> set:
    models = ws / "serverless-output" / "persistence" / "db-layer" / "models"
    return {name for path in models.glob("*.py")
            for name in re.findall(r"__tablename__\s*=\s*['\"](\w+)['\"]", path.read_text(encoding="utf-8"))}


@pytest.fixture
def seed_ws(gen_run, tmp_path_factory) -> Path:
    """Copia de lo generado donde se ejecuta el script de datos contra una base SQLite temporal (no afirma nada)."""
    return copy_workspace(gen_run.ws, tmp_path_factory.mktemp("s05_ops_seed"))


def test_seed_script_takes_the_url_and_confirmation_as_parameters_and_embeds_no_credentials(gen_run, seed_ws):
    """R18.3: `--help` nombra la URL y la confirmación; el archivo no trae ninguna URL con credenciales."""
    gen_run.require_generated()
    seed = seed_ws / "serverless-output" / "operations" / "seed_dev_data.py"
    source = read_text(seed)
    compile(source, str(seed), "exec")
    assert not re.search(r"://[^/\s:@<>'\"]+:[^/\s@<>'\"]+@", source), "el script no debe incrustar una URL con usuario y clave"
    proc = run_seed(seed_ws, "--help")
    assert proc.returncode == 0, proc.stderr[-400:]
    assert URL_OPTION in proc.stdout and CONFIRM_OPTION in proc.stdout and DATABASE_URL_VAR in proc.stdout, proc.stdout[-800:]


def test_seed_refuses_to_write_without_the_exact_target_confirmation(gen_run, seed_ws, tmp_path_factory):
    """
    R18.3: sin `--confirm-target`, o con uno distinto del destino, el script termina con código distinto de 0 sin
    escribir, nombra el destino con la contraseña enmascarada y la opción que falta. La negativa ocurre antes de abrir
    la base (un destino PostgreSQL sin controlador ni servidor también se rechaza por esa vía).
    """
    gen_run.require_generated()
    url = sqlite_url(tmp_path_factory.mktemp("s05_ops_seed_db") / "dev.db")
    create_schema(seed_ws, url)
    assert sum(count_rows(url)["counts"].values()) == 0
    for label, args in (("sin confirmación", [URL_OPTION, url]),
                        ("confirmación distinta", [URL_OPTION, url, CONFIRM_OPTION, url + "-otra"])):
        proc = run_seed(seed_ws, *args)
        output = proc.stdout + proc.stderr
        assert proc.returncode != 0, f"{label}: el script debe negarse\n{output[-500:]}"
        assert CONFIRM_OPTION in output, f"{label}: el mensaje debe nombrar {CONFIRM_OPTION}\n{output[-500:]}"
        assert sum(count_rows(url)["counts"].values()) == 0, f"{label}: no debe escribir ninguna fila"
    remote = "postgresql://dev_user:s3cr3t-pass@127.0.0.1:1/devdb"
    proc = run_seed(seed_ws, URL_OPTION, remote)
    output = proc.stdout + proc.stderr
    assert proc.returncode != 0 and CONFIRM_OPTION in output, output[-500:]
    assert "127.0.0.1" in output and "devdb" in output, f"la negativa debe nombrar el destino\n{output[-500:]}"
    assert "s3cr3t-pass" not in output, "la contraseña del destino no debe aparecer en la salida"


def test_seed_writes_rows_in_every_adapted_table_once_the_target_is_confirmed(gen_run, seed_ws, tmp_path_factory):
    """R18.3: con la confirmación idéntica al destino (por opción o por la variable DATABASE_URL) inserta filas en cada tabla de los modelos adaptados, con las claves foráneas íntegras."""
    gen_run.require_generated()
    tables = model_tables(seed_ws)
    assert len(tables) >= 5, tables
    for label, url_args, env_extra in (("por opción", True, None), ("por variable de entorno", False, True)):
        url = sqlite_url(tmp_path_factory.mktemp("s05_ops_seed_ok") / "dev.db")
        create_schema(seed_ws, url)
        args = ([URL_OPTION, url] if url_args else []) + [CONFIRM_OPTION, url]
        proc = run_seed(seed_ws, *args, env_extra={DATABASE_URL_VAR: url} if env_extra else None)
        assert proc.returncode == 0, f"{label}: {(proc.stdout + proc.stderr)[-800:]}"
        result = count_rows(url)
        empty = sorted(t for t in tables if not result["counts"].get(t))
        assert not empty, f"{label}: tablas sin filas: {empty}; conteos {result['counts']}"
        assert result["fk_violations"] == 0, f"{label}: {result['fk_violations']} filas con clave foránea rota"


def test_seed_covers_a_model_added_to_the_adapted_models(extra_model_run, tmp_path_factory):
    """R18.3: el script sale de los modelos adaptados: un modelo nuevo en `db-layer/models` recibe filas sin tocar el Validador."""
    run = extra_model_run.require_generated()
    ws = copy_workspace(run.ws, tmp_path_factory.mktemp("s05_ops_seed_extra"))
    assert "productos" in model_tables(ws)
    url = sqlite_url(tmp_path_factory.mktemp("s05_ops_seed_extra_db") / "dev.db")
    create_schema(ws, url)
    proc = run_seed(ws, URL_OPTION, url, CONFIRM_OPTION, url)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-800:]
    assert count_rows(url)["counts"].get("productos", 0) >= 1


def test_without_adapted_models_no_seed_script_is_written_and_gap_11_is_not_closed(without_models_run):
    """
    R18.3, R18.6: sin `persistence/db-layer/models` el Validador no inventa datos: no escribe `seed_dev_data.py`, nombra
    lo que falta, genera lo demás y no informa GAP-11 como `cerrada`. (Decisión de esta prueba: el diseño no lo dice.)
    """
    run = without_models_run
    assert run.ops.is_dir(), f"el Validador no generó operations/ aunque falten los modelos\n{run.tail()}"
    assert not (run.ops / "seed_dev_data.py").exists(), "no debe haber script de datos sin modelos adaptados"
    assert (run.ops / "LOCAL_DEV.md").is_file() and (run.ops / "env.json").is_file(), "lo demás sí se genera"
    assert "db-layer" in run.proc.stdout + run.proc.stderr, "el Validador debe nombrar la carpeta de modelos que falta"
    assert run.entries()["GAP-11"]["status"] != "cerrada"


# ---------------------------------------------------------------------------
# R18.4: env.json y LOCAL_DEV.md con `sam local start-api`
# ---------------------------------------------------------------------------

def test_env_json_keys_equal_the_environment_variables_each_function_declares(gen_run):
    """R18.4: por cada función de las plantillas generadas hay una entrada en env.json con exactamente sus variables de entorno."""
    run = gen_run.require_generated()
    environment = json.loads(read_text(run.ops / "env.json"))
    assert isinstance(environment, dict)
    declared = declared_environment(run.serverless)
    assert FUNCTION_IDS <= {fid for _, fid, _ in declared}, "las plantillas de la cadena deben definir las 7 funciones"
    problems = []
    for template, function_id, variables in declared:
        entry = environment.get(function_id)
        if not isinstance(entry, dict):
            problems.append(f"{template}: {function_id} no tiene entrada en env.json")
        elif set(entry) != variables:
            problems.append(f"{template}: {function_id}: faltan {sorted(variables - set(entry))}, "
                            f"sobran {sorted(set(entry) - variables)}")
    stray = sorted(set(environment) - {fid for _, fid, _ in declared})
    if stray:
        problems.append(f"env.json tiene claves que no son funciones: {stray}")
    assert not problems, "\n".join(problems)


def test_env_json_has_only_function_objects_with_text_values_and_no_secrets(gen_run):
    """
    R18.4, ETI: formato de `sam local start-api --env-vars`. SAM CLI rechaza una raíz con un valor que no es objeto
    (por eso env.json no lleva `_warning`), los valores son texto y las variables de secretos solo traen un marcador.
    """
    run = gen_run.require_generated()
    environment = json.loads(read_text(run.ops / "env.json"))
    assert environment, "env.json vacío"
    assert all(isinstance(entry, dict) for entry in environment.values()), "cada valor de la raíz debe ser un objeto (SAM CLI)"
    assert not [key for key in environment if key.startswith("_")], "claves de la raíz que no son funciones"
    problems = []
    for function_id, entry in environment.items():
        for name, value in entry.items():
            if not isinstance(value, str):
                problems.append(f"{function_id}.{name}: el valor debe ser texto, es {type(value).__name__}")
                continue
            if re.search(r"SECRET|PASSWORD|PASSWD", name) and value != "" and "REEMPLAZAR" not in value.upper():
                problems.append(f"{function_id}.{name}: una variable de secreto solo lleva un marcador `REEMPLAZAR...`")
            for number in re.findall(r"(?<!\d)\d{12}(?!\d)", value):
                if number != EXAMPLE_ACCOUNT:
                    problems.append(f"{function_id}.{name}: identificador de cuenta {number}")
    assert not problems, "\n".join(problems)


def test_local_dev_guide_has_the_sam_local_command_the_review_warning_and_the_proprietary_note(gen_run):
    """
    R18.4, R28.4, R28.5, D-18: LOCAL_DEV.md trae `sam local start-api` con `--env-vars` hacia env.json y una plantilla que
    existe, la advertencia de revisión profesional (su párrafo nombra env.json, que no admite comentarios) y la nota de
    servicios propietarios.
    """
    run = gen_run.require_generated()
    text = read_text(run.ops / "LOCAL_DEV.md")
    starts = [m.start() for m in re.finditer(r"sam local start-api", text)]
    assert starts, "LOCAL_DEV.md no contiene `sam local start-api`"
    commands = []
    for start in starts:  # el comando puede nombrarse también en un título: vale la aparición que lleva opciones
        block = re.split(r"\n[ \t]*\n|\n```", text[start:], maxsplit=1)[0]
        commands.append(re.sub(r"[ \t]*(?:\\|`)[ \t]*\n[ \t]*", " ", block))
    with_env = [c for c in commands if "--env-vars" in c]
    assert with_env, f"ningún `sam local start-api` lleva --env-vars: {commands!r}"
    command = with_env[0]
    env_arg = re.search(r"--env-vars\s+[`'\"]?(\S+?)[`'\"]?(?:\s|$)", command)
    assert env_arg and Path(env_arg.group(1)).name == "env.json", f"el comando debe pasar env.json con --env-vars: {command!r}"
    template_arg = re.search(r"(?:-t|--template(?:-file)?)\s+[`'\"]?(\S+?)[`'\"]?(?:\s|$)", command)
    assert template_arg, f"el comando debe indicar la plantilla con -t: {command!r}"
    bases = [run.serverless, run.ops, run.ws]
    for label, value in (("env.json", env_arg.group(1)), ("plantilla", template_arg.group(1))):
        assert any((base / value).is_file() for base in bases), f"el {label} del comando no existe: {value}"
    paragraphs = re.split(r"\n[ \t]*\n", text)
    assert any(REVIEW_PHRASE in p and "env.json" in p for p in paragraphs), (
        "la advertencia de revisión profesional debe estar en un párrafo que nombre env.json")
    assert PROPRIETARY_PHRASE in text, "falta la nota de dependencia de servicios propietarios"


def test_generated_python_files_parse_and_carry_the_review_warning_as_a_comment(gen_run):
    """R18.3, D-18: el script de datos y las pruebas son Python válido y su advertencia de revisión está en un comentario."""
    run = gen_run.require_generated()
    files = [run.ops / "seed_dev_data.py", *sorted((run.ops / "tests").glob("*.py"))]
    assert len(files) >= 8, [f.name for f in files]
    problems = []
    for path in files:
        source = read_text(path)
        try:
            compile(source, str(path), "exec")
        except SyntaxError as exc:
            problems.append(f"{path.name}: sintaxis inválida en la línea {exc.lineno}")
            continue
        comments = " ".join(" ".join(t.string.lstrip("# ").split())
                            for t in tokenize.generate_tokens(io.StringIO(source).readline) if t.type == tokenize.COMMENT)
        if REVIEW_PHRASE not in comments:
            problems.append(f"{path.name}: la advertencia de revisión profesional no está en un comentario")
    assert not problems, "\n".join(problems)


def test_generated_files_do_not_leak_paths_user_names_or_account_ids(gen_run):
    """ETI, privacidad: ningún archivo generado nombra el espacio de trabajo, el usuario del equipo, rutas personales ni cuentas reales."""
    run = gen_run.require_generated()
    user = re.escape(getpass.getuser())
    forbidden = [str(run.ws), run.ws.as_posix(), str(Path.home()), Path.home().as_posix()]
    patterns = [re.compile(rf"[\\/]{user}[\\/]"), re.compile(r"[A-Za-z]:[\\/]+(?:Users|Documents and Settings)", re.IGNORECASE),
                re.compile(r"/(?:ho" + r"me|Users)/"), re.compile(r"Desk" + r"top", re.IGNORECASE)]
    problems = []
    for path in sorted(p for p in run.ops.rglob("*") if p.is_file()):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        relative = path.relative_to(run.ops).as_posix()
        problems += [f"{relative}: contiene {value!r}" for value in forbidden if value and value in text]
        problems += [f"{relative}: coincide con {p.pattern!r}" for p in patterns if p.search(text)]
        problems += [f"{relative}: identificador de cuenta {n}" for n in re.findall(r"(?<!\d)\d{12}(?!\d)", text)
                     if n != EXAMPLE_ACCOUNT]
    assert not problems, "\n".join(problems[:20])


def test_two_generations_are_identical_except_date_lines_and_use_lf_line_endings(gen_run, second_run):
    """R27.1, D-16: dos generaciones con el mismo manifiesto dan los mismos archivos, salvo líneas `Fecha de generación:`; todos con LF."""
    first, second = gen_run.require_generated().ops, second_run.require_generated().ops

    def tree(root: Path) -> Dict[str, bytes]:
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}

    def stable(data: bytes) -> bytes:
        return b"\n".join(line for line in data.split(b"\n") if not line.startswith("Fecha de generación:".encode("utf-8")))

    a, b = tree(first), tree(second)
    assert sorted(a) == sorted(b), f"archivos distintos: {sorted(set(a) ^ set(b))[:6]}"
    differing = [name for name in a if stable(a[name]) != stable(b[name])]
    assert not differing, f"salida no determinista: {differing[:6]}"
    crlf = [name for name, data in a.items() if b"\r\n" in data]
    assert not crlf, f"fin de línea CRLF en {crlf[:6]}"


# ---------------------------------------------------------------------------
# R18.5: el Validador nunca ejecuta lo generado
# ---------------------------------------------------------------------------

def test_validator_never_runs_generated_tests_the_seed_script_or_sam_local(gen_run):
    """
    R18.5: durante `--generate operations` el Validador no lanza pytest, el script de datos, un archivo de `operations/`
    ni `sam local` (registrador de lanzamientos cargado en él y en sus hijos, y `sam` falso que anota sus llamadas) y no
    deja rastros de haber ejecutado algo: `__pycache__`, caché de pytest ni bases de datos.
    """
    run = gen_run.require_generated()
    entries = run.launches()
    assert any(e.get("kind") == "loaded" and any("validate_infrastructure" in a for a in e.get("argv", []))
               for e in entries), "el registrador no se cargó en el proceso del Validador: la prueba no demuestra nada"
    assert any(e.get("kind") == "exit" and any("validate_infrastructure" in a for a in e.get("argv", []))
               for e in entries), "el Validador terminó sin que el registrador anotara su salida"
    assert forbidden_launches(entries, run.ops.as_posix()) == []
    sam_subcommands = [call.split()[0].lower() for call in run.sam_calls()]
    assert not [c for c in sam_subcommands if c in ("local", "start-api", "invoke", "start-lambda")], sam_subcommands
    traces = [p.relative_to(run.ws).as_posix() for p in run.ws.rglob("*")
              if p.name in ("__pycache__", ".pytest_cache") or p.suffix in (".pyc", ".db", ".sqlite", ".sqlite3")]
    assert not traces, f"rastros de ejecución de lo generado: {traces[:6]}"


# ---------------------------------------------------------------------------
# R18.6: GAP-10, GAP-11 y GAP-13 solo `cerrada` con los artefactos (y la prueba de R18.2)
# ---------------------------------------------------------------------------

STATUS_RANK = {"sin_automatizar": 0, "parcial": 1, "cerrada": 2}
OPERATIONS_PREFIX = "serverless-output/operations/"
GAP_EVIDENCE_PATTERNS = {
    "GAP-10": ["events/*.json", "tests/test_handlers_*.py", "tests/test_*authorizer*.py", "tests/test_*presigned*.py"],
    "GAP-11": ["seed_dev_data.py"],
    "GAP-13": ["env.json", "LOCAL_DEV.md"],
}


def test_gaps_10_11_13_are_closed_with_evidence_when_the_artifacts_exist(gen_run):
    """
    R18.6, R16.3, D-8: con los artefactos generados GAP-10, GAP-11 y GAP-13 son `cerrada`, con evidencia (archivos que
    existen) y con esta prueba como `verifying_tests`, que el Medidor ejecuta y que ya ejecuta las pruebas de R18.2.
    """
    run = gen_run.require_generated()
    entries = run.entries()
    problems = []
    for gap_id, patterns in GAP_EVIDENCE_PATTERNS.items():
        entry = entries.get(gap_id)
        if entry is None:
            problems.append(f"{gap_id}: no figura en gap-coverage.json")
            continue
        if entry.get("status") != "cerrada" or entry.get("max_status") != "cerrada":
            problems.append(f"{gap_id}: status {entry.get('status')!r}, max_status {entry.get('max_status')!r}")
        if entry.get("missing"):
            problems.append(f"{gap_id}: `missing` debe estar vacía: {entry.get('missing')}")
        files = [item.get("file", "") for item in entry.get("evidence", []) if isinstance(item, dict)]
        if not files or not all((run.ws / f).is_file() for f in files):
            problems.append(f"{gap_id}: la evidencia cita archivos que no existen: {files[:4]}")
        relative = [f[len(OPERATIONS_PREFIX):] for f in files if f.startswith(OPERATIONS_PREFIX)]
        for pattern in patterns:
            if not any(fnmatchcase(r, pattern) for r in relative):
                problems.append(f"{gap_id}: ninguna evidencia corresponde a {pattern}")
        if THIS_TEST not in entry.get("verifying_tests", []) or not (REPO / THIS_TEST).is_file():
            problems.append(f"{gap_id}: `verifying_tests` debe citar {THIS_TEST}: {entry.get('verifying_tests')}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("gap_id,artifact", [
    ("GAP-13", "env.json"),
    ("GAP-11", "seed_dev_data.py"),
    ("GAP-10", "presigned"),
])
def test_gap_is_not_closed_when_its_artifact_is_missing_from_the_output(gap_id, artifact, missing_a):
    """R18.6, R16.5: sin env.json, sin el script de datos o sin la prueba de la función prefirmada, la brecha baja de `cerrada` y `missing` lo nombra."""
    entry = missing_a.get().entries()[gap_id]
    assert STATUS_RANK[entry["status"]] < STATUS_RANK["cerrada"], f"{gap_id} sigue `cerrada` sin {artifact}"
    assert artifact in json.dumps(entry.get("missing"), ensure_ascii=False), f"{gap_id}: `missing` no nombra {artifact}: {entry.get('missing')}"


def test_gap_10_and_13_are_not_closed_without_an_event_or_the_sam_local_command_and_gap_11_stays_closed(missing_b):
    """R18.6: sin el evento de un endpoint directo baja GAP-10; sin `sam local start-api` en la guía baja GAP-13; GAP-11 no cambia."""
    entries = missing_b.get().entries()
    assert STATUS_RANK[entries["GAP-10"]["status"]] < STATUS_RANK["cerrada"], "GAP-10 sigue `cerrada` sin el evento de auth.login"
    assert STATUS_RANK[entries["GAP-13"]["status"]] < STATUS_RANK["cerrada"], "GAP-13 sigue `cerrada` sin `sam local start-api`"
    assert entries["GAP-11"]["status"] == "cerrada", "GAP-11 no depende de esos archivos"
    assert "events" in json.dumps(entries["GAP-10"].get("missing"), ensure_ascii=False)
    assert "sam local start-api" in json.dumps(entries["GAP-13"].get("missing"), ensure_ascii=False)
