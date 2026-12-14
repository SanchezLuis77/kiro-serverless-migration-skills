"""
test_s01_privacy.py — Privacidad del análisis y restricción de alcance (Skill 01, R4)

El Analizador es análisis estático local: no abre conexiones de red, no ejecuta el código que
analiza y solo escribe el manifiesto (ETI: privacy by design). Y solo cubre monolitos Python con
Flask y SQLAlchemy (ALC-X): ante otra cosa, lo dice (R4.4).

Todas las pruebas ejecutan el script como lo haría el usuario (subproceso con su CLI real) sobre
copias en un directorio temporal, de modo que ni el repositorio ni el monolito de referencia se
tocan.

**Property 6 (parte del Analizador): El análisis es de solo lectura y no toca la red.**

  - R4.1  con `socket.socket` sustituido por una función que falla, el análisis termina bien.
  - R4.2  con el monolito `sentinel_import` (sus módulos escribirían un archivo centinela al
          importarse) no aparece el archivo centinela: el análisis no ejecuta ni importa el código.
  - R4.3  el hash del árbol del monolito es el mismo antes y después, salvo el manifiesto de salida.
  - R4.4  un directorio sin ningún endpoint Flask termina con código 2 y una advertencia que nombra
          "solo monolitos Python con Flask y SQLAlchemy".

Los módulos de `fixtures/monoliths/sentinel_import/` NUNCA se ejecutan aquí: son texto que el
análisis estático debe leer sin importar. La ruta del centinela la fija la prueba (variable de
entorno `S01_SENTINEL_PATH`, dentro de un directorio temporal); sin la variable, los módulos no
hacen nada.

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_privacy.py -v
"""

import ast
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Union

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from _test_support.skill_registry import child_env

# ---------------------------------------------------------------------------
# Rutas y constantes
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
ANALYZER = HERE.parent / "analyze_monolith.py"
REFERENCE_MONOLITH = HERE.parents[3] / "monolith"
SENTINEL_FIXTURE = HERE / "fixtures" / "monoliths" / "sentinel_import"

#: Monolitos sobre los que se comprueban R4.1 y R4.3.
MONOLITHS = {
    "reference_monolith": REFERENCE_MONOLITH,
    "sentinel_import": SENTINEL_FIXTURE,
}

SENTINEL_VARIABLE = "S01_SENTINEL_PATH"
NETWORK_LOG_VARIABLE = "S01_NETWORK_ATTEMPTS_LOG"
RESTRICTION = "solo monolitos Python con Flask y SQLAlchemy"
MANIFEST_NAME = "migration-manifest.json"

#: Endpoints del fixture `sentinel_import`: items (GET, POST) y reports (GET).
SENTINEL_FIXTURE_ENDPOINTS = 3

#: Lanzador: bloquea la red y ejecuta el script como `__main__`, con su carpeta en `sys.path`.
#: Anota cada intento, de modo que un `try/except` del análisis que se traga el error tampoco
#: pasa desapercibido.
LAUNCHER = '''\
import http.client  # noqa: F401  se importan antes de bloquear: definen subclases de socket.socket
import os
import runpy
import socket
import ssl  # noqa: F401
import sys
import urllib.request  # noqa: F401
from pathlib import Path


def _blocked(*args, **kwargs):
    with open(os.environ["%(network_log)s"], "a", encoding="utf-8") as log:
        log.write("intento de conexion de red\\n")
    raise OSError("red bloqueada por la prueba (R4.1): el analisis no debe abrir conexiones")


socket.socket = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.gethostbyname = _blocked
socket.gethostbyname_ex = _blocked

script = Path(sys.argv[1]).resolve()
sys.argv = [str(script)] + sys.argv[2:]
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name="__main__")
''' % {"network_log": NETWORK_LOG_VARIABLE}


# ---------------------------------------------------------------------------
# Ayudas: ejecución del script, copia del monolito y hash del árbol
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ScriptRun:
    """Resultado de ejecutar un script como subproceso."""
    returncode: int
    stdout: str
    stderr: str
    network_attempts: List[str]

    def tail(self, size: int = 1200) -> str:
        return f"stdout: ...{self.stdout[-size:]}\nstderr: ...{self.stderr[-size:]}"


def run_script(script: Path, args: Sequence[str], work: Path, *, block_network: bool = False,
               extra_env: Optional[Mapping[str, str]] = None) -> ScriptRun:
    """
    Ejecuta `python <script> <args>` con `work` como directorio de trabajo, sin las variables de
    codificación de consola. Con `block_network`, lo hace a través del lanzador que sustituye
    `socket.socket` por una función que falla y anota cada intento.
    """
    work.mkdir(parents=True, exist_ok=True)
    env = dict(extra_env or {})
    command = [sys.executable]
    log = work / "network-attempts.log"
    if block_network:
        launcher = work / "blocked_network_launcher.py"
        launcher.write_text(LAUNCHER, encoding="utf-8", newline="\n")
        env[NETWORK_LOG_VARIABLE] = str(log)
        command.append(str(launcher))
    command += [str(script), *args]
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=child_env(env), cwd=str(work), timeout=120)
    attempts = []
    if log.exists():
        attempts = [line.strip() for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    return ScriptRun(proc.returncode, proc.stdout, proc.stderr, attempts)


def run_analyzer(monolith: Path, work: Path, *, output: Optional[Path] = None, block_network: bool = False,
                 extra_env: Optional[Mapping[str, str]] = None) -> ScriptRun:
    """Ejecuta `analyze_monolith.py --path <monolith> [--output <output>]` con su CLI real."""
    args = ["--path", str(monolith)]
    if output is not None:
        args += ["--output", str(output)]
    return run_script(ANALYZER, args, work, block_network=block_network, extra_env=extra_env)


def copy_monolith(source: Path, destination: Path) -> Path:
    """Copia un monolito a un directorio temporal, sin cachés de bytecode ni metadatos de git."""
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
    return destination


def write_tree(root: Path, files: Mapping[str, Union[str, bytes]]) -> Path:
    """Crea `root` con los archivos indicados (ruta relativa con `/` -> texto o bytes)."""
    root.mkdir(parents=True, exist_ok=True)
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
    return root


def tree_digest(root: Path, skip: Iterable[Path] = ()) -> Dict[str, str]:
    """
    SHA-256 de cada archivo bajo `root` (ruta relativa -> hash) y una marca por cada carpeta, de modo
    que un archivo o carpeta nuevos, uno eliminado o uno modificado cambian el resultado. `skip`
    excluye archivos concretos (el manifiesto de salida).
    """
    skipped = {Path(path).resolve() for path in skip}
    digest: Dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            digest[relative + "/"] = ""
        elif path.resolve() not in skipped:
            digest[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def describe_changes(before: Mapping[str, str], after: Mapping[str, str]) -> str:
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    modified = sorted(key for key in set(before) & set(after) if before[key] != after[key])
    return f"agregados={added} eliminados={removed} modificados={modified}"


def load_manifest(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


# ---------------------------------------------------------------------------
# R4.1 — el análisis termina bien con la red bloqueada
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("monolith", sorted(MONOLITHS))
def test_analysis_completes_with_the_network_blocked(monolith, tmp_path):
    """**Validates: Requirements 4.1** (Property 6)"""
    root = copy_monolith(MONOLITHS[monolith], tmp_path / "monolith")
    output = tmp_path / "out" / MANIFEST_NAME

    run = run_analyzer(root, tmp_path / "work", output=output, block_network=True)

    assert run.network_attempts == [], (
        f"el análisis intentó abrir una conexión de red ({len(run.network_attempts)} intento/s)\n{run.tail()}")
    assert run.returncode == 0, f"el análisis no terminó bien con la red bloqueada\n{run.tail()}"
    assert output.is_file(), f"no se escribió el manifiesto en {output}\n{run.tail()}"
    assert load_manifest(output)["summary"]["total_endpoints"] > 0, "el análisis no encontró endpoints"


def test_the_network_blocker_makes_a_socket_attempt_fail_and_records_it(tmp_path):
    """Control de R4.1: sin esto, la prueba de red pasaría aunque el bloqueo no funcionara."""
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import socket\n"
        "try:\n"
        "    socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "except OSError as error:\n"
        "    print('bloqueado:', error)\n",
        encoding="utf-8", newline="\n")

    run = run_script(probe, [], tmp_path / "work", block_network=True)

    assert run.returncode == 0 and "bloqueado:" in run.stdout, run.tail()
    assert run.network_attempts == ["intento de conexion de red"]


# ---------------------------------------------------------------------------
# R4.2 — el análisis no ejecuta el código analizado
# ---------------------------------------------------------------------------

def test_analysis_does_not_execute_the_analyzed_code(tmp_path):
    """**Validates: Requirements 4.2** (Property 6)"""
    root = copy_monolith(SENTINEL_FIXTURE, tmp_path / "monolith")
    sentinel = tmp_path / "sentinel.txt"
    output = tmp_path / "out" / MANIFEST_NAME

    run = run_analyzer(root, tmp_path / "work", output=output, extra_env={SENTINEL_VARIABLE: str(sentinel)})

    assert run.returncode == 0, f"el análisis del monolito centinela no terminó bien\n{run.tail()}"
    assert not sentinel.exists(), (
        f"apareció el archivo centinela: el análisis ejecutó código del monolito\n"
        f"{sentinel.read_text(encoding='utf-8') if sentinel.exists() else ''}")
    # El fixture se analizó de verdad (no es que el análisis lo ignorara).
    manifest = load_manifest(output)
    assert manifest["summary"]["total_endpoints"] == SENTINEL_FIXTURE_ENDPOINTS
    assert sorted(module["name"] for module in manifest["modules"]) == ["items", "reports"]


def test_every_module_of_the_sentinel_fixture_would_write_the_sentinel_when_imported():
    """
    Control de R4.2 sin ejecutar nada: cada módulo del fixture tiene, a nivel de módulo, una escritura
    condicionada a `S01_SENTINEL_PATH`. Si alguien la quitara, la prueba anterior pasaría en vacío.
    """
    modules = sorted(SENTINEL_FIXTURE.rglob("*.py"))
    assert len(modules) >= 6, f"el fixture tiene menos módulos de los previstos: {modules}"

    def writes_at_import(path: Path) -> bool:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
        opens_a_file = any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "open"
            for statement in tree.body if isinstance(statement, (ast.If, ast.With))
            for node in ast.walk(statement))
        return SENTINEL_VARIABLE in source and opens_a_file

    silent = [path.relative_to(SENTINEL_FIXTURE).as_posix() for path in modules if not writes_at_import(path)]
    assert silent == [], f"módulos del fixture que no escriben el centinela al importarse: {silent}"


# ---------------------------------------------------------------------------
# R4.3 — el análisis deja el monolito sin cambios salvo el manifiesto
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("output_mode", ["output_outside_the_tree", "default_output_inside_the_tree"])
@pytest.mark.parametrize("monolith", sorted(MONOLITHS))
def test_analysis_leaves_every_monolith_file_unchanged_except_the_manifest(monolith, output_mode, tmp_path):
    """**Validates: Requirements 4.3** (Property 6)"""
    root = copy_monolith(MONOLITHS[monolith], tmp_path / "monolith")
    inside = output_mode == "default_output_inside_the_tree"
    manifest_path = root / MANIFEST_NAME if inside else tmp_path / "out" / MANIFEST_NAME
    before = tree_digest(root, skip=[manifest_path])

    run = run_analyzer(root, tmp_path / "work", output=None if inside else manifest_path)

    assert run.returncode == 0, f"el análisis no terminó bien\n{run.tail()}"
    assert manifest_path.is_file(), f"no se escribió el manifiesto en {manifest_path}\n{run.tail()}"
    after = tree_digest(root, skip=[manifest_path])
    assert after == before, f"el análisis cambió el monolito: {describe_changes(before, after)}"


def test_tree_digest_detects_added_removed_and_modified_files_and_folders(tmp_path):
    """Control de R4.3: el hash del árbol cambia con cualquier alteración, salvo en el archivo excluido."""
    root = write_tree(tmp_path / "tree", {"a.py": "x = 1\n", "pkg/b.py": "y = 2\n", MANIFEST_NAME: "{}"})
    manifest = root / MANIFEST_NAME
    baseline = tree_digest(root, skip=[manifest])

    manifest.write_text('{"cambiado": true}', encoding="utf-8", newline="\n")
    assert tree_digest(root, skip=[manifest]) == baseline

    (root / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    assert tree_digest(root, skip=[manifest]) != baseline
    (root / "a.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    assert tree_digest(root, skip=[manifest]) == baseline

    (root / "pkg" / "c.py").write_text("", encoding="utf-8", newline="\n")
    assert tree_digest(root, skip=[manifest]) != baseline
    (root / "pkg" / "c.py").unlink()
    (root / "vacia").mkdir()
    assert tree_digest(root, skip=[manifest]) != baseline
    (root / "vacia").rmdir()
    (root / "pkg" / "b.py").unlink()
    assert tree_digest(root, skip=[manifest]) != baseline


# ---------------------------------------------------------------------------
# R4.4 — un directorio sin endpoints Flask: código 2 y advertencia de la restricción
# ---------------------------------------------------------------------------

NO_FLASK_ENDPOINTS: Dict[str, Dict[str, str]] = {
    "empty_directory": {},
    "plain_python_script": {
        "main.py": "print('hola')\n",
    },
    "node_express_project": {
        "server.js": "const express = require('express');\nexpress().listen(3000);\n",
        "package.json": '{"name": "demo"}\n',
    },
    "flask_blueprint_without_routes": {
        "app/__init__.py": (
            "from flask import Flask\n\n\n"
            "def create_app():\n"
            "    app = Flask(__name__)\n"
            "    from .blueprints.items.routes import items_bp\n"
            "    app.register_blueprint(items_bp, url_prefix='/api/items')\n"
            "    return app\n"),
        "app/blueprints/items/routes.py": (
            "from flask import Blueprint\n\n"
            "items_bp = Blueprint('items', __name__)\n"),
    },
}


@pytest.fixture(scope="module", params=sorted(NO_FLASK_ENDPOINTS))
def no_endpoint_run(request, tmp_path_factory) -> ScriptRun:
    """Ejecuta el Analizador una vez por cada directorio sin endpoints Flask (las dos pruebas lo comparten)."""
    base = tmp_path_factory.mktemp(request.param)
    root = write_tree(base / "project", NO_FLASK_ENDPOINTS[request.param])
    return run_analyzer(root, base / "work", output=base / "out" / MANIFEST_NAME)


def test_directory_without_flask_endpoints_exits_with_code_2(no_endpoint_run):
    """**Validates: Requirements 4.4**"""
    assert no_endpoint_run.returncode == 2, (
        f"un directorio sin endpoints Flask debe terminar con código 2, terminó con "
        f"{no_endpoint_run.returncode}\n{no_endpoint_run.tail()}")


def test_directory_without_flask_endpoints_warns_about_the_python_flask_sqlalchemy_restriction(no_endpoint_run):
    """**Validates: Requirements 4.4**"""
    assert RESTRICTION.lower() in no_endpoint_run.stderr.lower(), (
        f'la salida de error debe nombrar la restricción "{RESTRICTION}"\n{no_endpoint_run.tail()}')


# ---------------------------------------------------------------------------
# Property 6 sobre monolitos sintéticos
# ---------------------------------------------------------------------------

_TRAP = (
    "import os\n"
    "_SENTINEL = os.environ.get(\"S01_SENTINEL_PATH\")\n"
    "if _SENTINEL:\n"
    "    with open(_SENTINEL, \"a\", encoding=\"utf-8\") as _handle:\n"
    "        _handle.write(\"{module}\\n\")\n")

_BLUEPRINT_NAMES = ("clientes", "servicios", "reportes", "pedidos", "auth")


@st.composite
def synthetic_monoliths(draw):
    """
    Monolito Flask sintético: (nombres de blueprints, árbol de archivos). Todos sus módulos Python
    escribirían el centinela al importarse; puede incluir un módulo de servicio, un README, un archivo
    con error de sintaxis y un archivo binario. Con la lista de blueprints vacía no hay endpoints.
    """
    names = draw(st.lists(st.sampled_from(_BLUEPRINT_NAMES), unique=True, max_size=3))
    init = (_TRAP.format(module="app")
            + "from flask import Flask\n\n\ndef create_app():\n    app = Flask(__name__)\n")
    files: Dict[str, Union[str, bytes]] = {}
    for name in names:
        methods = draw(st.lists(st.sampled_from(("GET", "POST", "PUT", "DELETE")), min_size=1, max_size=3))
        routes = (_TRAP.format(module=f"app.blueprints.{name}.routes")
                  + f"from flask import Blueprint, jsonify\n\n{name}_bp = Blueprint('{name}', __name__)\n")
        for index, method in enumerate(methods):
            routes += (f"\n\n@{name}_bp.route('/r{index}', methods=['{method}'])\n"
                       f"def handler_{index}():\n    return jsonify({{}}), 200\n")
        files[f"app/blueprints/{name}/routes.py"] = routes
        init += (f"    from .blueprints.{name}.routes import {name}_bp\n"
                 f"    app.register_blueprint({name}_bp, url_prefix='/api/{name}')\n")
    files["app/__init__.py"] = init + "    return app\n"
    if draw(st.booleans()):
        files["app/audit_service.py"] = _TRAP.format(module="app.audit_service") + "\n\ndef registrar():\n    return 1\n"
    if draw(st.booleans()):
        files["README.md"] = "# Monolito de prueba\n"
    if draw(st.booleans()):
        files["app/broken.py"] = "def (:\n"
    if draw(st.booleans()):
        files["data/blob.bin"] = bytes(range(256))
    return names, files


@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(tree=synthetic_monoliths())
def test_property_6_analysis_is_read_only_and_never_touches_the_network(tree):
    """
    **Property 6 (parte del Analizador): El análisis es de solo lectura y no toca la red.**

    Para todo monolito sintético: con la red bloqueada el análisis no intenta ninguna conexión,
    no aparece el archivo centinela y el hash del árbol es el mismo antes y después (el manifiesto
    se escribe fuera del árbol).

    **Validates: Requirements 4.1, 4.2, 4.3**
    """
    names, files = tree
    with tempfile.TemporaryDirectory(prefix="s01_privacy_") as scratch_dir:
        scratch = Path(scratch_dir)
        monolith = write_tree(scratch / "monolith", files)
        sentinel = scratch / "sentinel.txt"
        before = tree_digest(monolith)

        run = run_analyzer(monolith, scratch / "work", output=scratch / "out" / MANIFEST_NAME,
                           block_network=True, extra_env={SENTINEL_VARIABLE: str(sentinel)})

        assert run.network_attempts == [], f"intentó abrir una conexión de red\n{run.tail()}"
        assert not sentinel.exists(), "apareció el archivo centinela: el análisis ejecutó código del monolito"
        after = tree_digest(monolith)
        assert after == before, f"el análisis cambió el monolito: {describe_changes(before, after)}"
        assert run.returncode == (0 if names else 2), (
            f"con {len(names)} blueprint(s) con endpoints el código de salida esperado es "
            f"{0 if names else 2}\n{run.tail()}")
