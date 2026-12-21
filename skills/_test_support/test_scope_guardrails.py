"""
Barandillas de alcance de los cinco Skills (tarea 19.2; R25.2, R29.5; P5).

Parte 1 (este bloque, estatica, no ejecuta la cadena):
  A. Ningun script de `skills/skill-0N-*/scripts/*.py` importa nada que no sea la biblioteca estandar o un modulo
     hermano de su propio Skill (analisis AST de todos los `import`, tambien los de dentro de funciones y los
     `importlib.import_module("literal")`). Los codigos Lambda que los Skills EMITEN como texto no cuentan: no son
     imports del script.
  B. El Monolito_Referencia cumple el minimo de ALC-T (R29.5): al menos 5 modulos, 20 endpoints y 4 tablas.

Parte 2 (en este mismo archivo, la cadena 01 a 05 con la red bloqueada y un `aws` falso) esta mas abajo.
"""
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pytest

from _test_support.skill_registry import SKILL_05, run_skill

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / "skills"
MONOLITH = REPO / "monolith"

#: Excepciones documentadas: (carpeta del Skill, archivo, modulo) -> motivo. Vacia: ningun script importa terceros.
ALLOWED_THIRD_PARTY: Dict[Tuple[str, str, str], str] = {}

MIN_MODULES, MIN_ENDPOINTS, MIN_TABLES = 5, 20, 4


def stdlib_names() -> Set[str]:
    """Modulos de la biblioteca estandar; con respaldo para Python 3.9, que no tiene `sys.stdlib_module_names`."""
    names = getattr(sys, "stdlib_module_names", None)
    if names:
        return set(names)
    root = Path(sysconfig.get_paths()["stdlib"])
    found = set(sys.builtin_module_names)
    for entry in root.iterdir():
        if entry.name in {"site-packages", "dist-packages"}:
            continue
        found.add(entry.stem if entry.suffix == ".py" else entry.name.split(".")[0])
    return found


def skill_scripts() -> List[Path]:
    """Scripts de los cinco Skills (no `tests/`)."""
    return sorted(SKILLS.glob("skill-0*/scripts/*.py"))


def imported_roots(source: str) -> List[Tuple[str, int]]:
    """(modulo raiz, linea) de cada import del codigo, incluidos los de dentro de funciones."""
    found: List[Tuple[str, int]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [(alias.name.split(".")[0], node.lineno) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:                      # relativo: el propio paquete
                continue
            found.append(((node.module or "").split(".")[0], node.lineno))
        elif isinstance(node, ast.Call) and node.args:
            first = node.args[0]
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in {"import_module", "__import__"} and isinstance(first, ast.Constant) and isinstance(first.value, str):
                found.append((first.value.split(".")[0], node.lineno))
    return found


def offenders(source: str, siblings: Set[str], stdlib: Set[str]) -> List[Tuple[str, int]]:
    """Imports que no son de la biblioteca estandar ni de un modulo hermano."""
    return [(module, line) for module, line in imported_roots(source) if module and module not in stdlib and module not in siblings]


def count_tables(sources: Dict[str, str]) -> List[str]:
    """Nombres de tabla (`__tablename__` literal en una clase) de los fuentes dados."""
    tables: List[str] = []
    for text in sources.values():
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.ClassDef):
                continue
            for stmt in node.body:
                if (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant)
                        and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in stmt.targets)):
                    tables.append(stmt.value.value)
    return sorted(tables)


# ---------------------------------------------------------------------------
# A. Solo la biblioteca estandar y modulos hermanos
# ---------------------------------------------------------------------------

def test_the_scan_covers_the_scripts_of_the_five_skills():
    folders = {path.parent.parent.name[:8] for path in skill_scripts()}
    assert folders == {"skill-01", "skill-02", "skill-03", "skill-04", "skill-05"}, sorted(folders)


def test_no_script_of_the_five_skills_imports_a_third_party_or_another_skill():
    stdlib = stdlib_names()
    problems = []
    for path in skill_scripts():
        siblings = {other.stem for other in path.parent.glob("*.py")}
        for module, line in offenders(path.read_text(encoding="utf-8-sig"), siblings, stdlib):
            if (path.parent.parent.name, path.name, module) not in ALLOWED_THIRD_PARTY:
                problems.append(f"{path.relative_to(REPO).as_posix()}:{line} importa '{module}'")
    assert problems == [], "\n".join(problems)


@pytest.mark.parametrize("source, expected", [
    ("import yaml", ["yaml"]),
    ("from flask import Flask", ["flask"]),
    ("from skills._test_support import policy", ["skills"]),
    ("import os\nimport json\nfrom template_inventory import X", []),
    ("def f():\n    import boto3", ["boto3"]),
    ("import importlib\nimportlib.import_module('jwt')", ["jwt"]),
    ("from . import hermano", []),
    ("TEXT = 'import yaml'", []),
])
def test_the_import_scan_detects_third_parties_and_accepts_the_standard_library(source, expected):
    found = [module for module, _ in offenders(source, {"template_inventory"}, stdlib_names())]
    assert found == expected


# ---------------------------------------------------------------------------
# B. Minimo del Monolito_Referencia (ALC-T, R29.5)
# ---------------------------------------------------------------------------

def test_the_table_counter_reads_literal_tablenames_only():
    sources = {
        "a.py": "class A:\n    __tablename__ = 'uno'\nclass B:\n    pass\n",
        "b.py": "class C:\n    __tablename__ = 'dos'\nclass D:\n    __tablename__ = nombre()\n",
    }
    assert count_tables(sources) == ["dos", "uno"]


@pytest.mark.skipif(not (MONOLITH / "migration-manifest.json").is_file(), reason="manifiesto versionado ausente")
def test_the_reference_monolith_meets_the_alct_minimum():
    manifest = json.loads((MONOLITH / "migration-manifest.json").read_text(encoding="utf-8-sig"))
    modules = manifest["modules"]
    endpoints = sum(len(module["endpoints"]) for module in modules)
    tables = count_tables({path.as_posix(): path.read_text(encoding="utf-8-sig")
                           for path in (MONOLITH / "app").rglob("*.py")})
    assert len(modules) >= MIN_MODULES, f"{len(modules)} modulos"
    assert endpoints >= MIN_ENDPOINTS, f"{endpoints} endpoints"
    assert len(tables) >= MIN_TABLES, f"{len(tables)} tablas: {tables}"
    assert manifest["summary"]["total_endpoints"] == endpoints


# ---------------------------------------------------------------------------
# Parte 2. La cadena 01 a 05 sobre una copia del monolito, con la red bloqueada
# ---------------------------------------------------------------------------
# Cada proceso Python hijo carga un `sitecustomize.py` (por PYTHONPATH) que anota y bloquea las conexiones de red a
# direcciones que no son locales, anota cada proceso que lanza (`subprocess`, `os.system`) y cada `sqlite3.connect`.
# Un `aws` falso al inicio del PATH anota su invocacion y falla; un `sam` falso termina bien y anota sus argumentos.
# Cubre: los procesos Python (los cinco scripts y `cfn-lint`). No cubre: un `sam` real, que no es Python.

SITECUSTOMIZE = r'''
import json, os, socket, subprocess
_LOG = os.environ.get("SCOPE_LOG")
_LOCAL = {"127.0.0.1", "::1", "localhost", "0.0.0.0", ""}

def _emit(**event):
    if _LOG:
        with open(_LOG, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(event) + "\n")

def _host(address):
    return str(address[0]) if isinstance(address, tuple) and address else str(address)

_connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex

def _blocked_connect(self, address):
    if _host(address) not in _LOCAL:
        _emit(kind="net", op="connect", host=_host(address))
        raise OSError("red bloqueada por la barandilla de alcance")
    return _connect(self, address)

def _blocked_connect_ex(self, address):
    if _host(address) not in _LOCAL:
        _emit(kind="net", op="connect_ex", host=_host(address))
        return 1
    return _connect_ex(self, address)

socket.socket.connect, socket.socket.connect_ex = _blocked_connect, _blocked_connect_ex
_getaddrinfo = socket.getaddrinfo

def _blocked_getaddrinfo(host, *args, **kwargs):
    if host is not None and str(host) not in _LOCAL:
        _emit(kind="net", op="getaddrinfo", host=str(host))
        raise socket.gaierror("red bloqueada por la barandilla de alcance")
    return _getaddrinfo(host, *args, **kwargs)

socket.getaddrinfo = _blocked_getaddrinfo
_popen_init = subprocess.Popen.__init__

def _popen(self, args, *a, **k):
    _emit(kind="popen", argv=[str(x) for x in args] if isinstance(args, (list, tuple)) else [str(args)])
    return _popen_init(self, args, *a, **k)

subprocess.Popen.__init__ = _popen
_system = os.system

def _os_system(command):
    _emit(kind="popen", argv=[str(command)])
    return _system(command)

os.system = _os_system
try:
    import sqlite3
    _sqlite_connect = sqlite3.connect

    def _sqlite(*a, **k):
        _emit(kind="db", op="sqlite3.connect", target=str(a[0]) if a else "")
        return _sqlite_connect(*a, **k)

    sqlite3.connect = _sqlite
except Exception:
    pass
'''

FORBIDDEN_PROGRAMS = {"aws", "aws.cmd", "docker", "psql", "pg_dump", "pg_restore"}


def forbidden_launch(argv: List[str]) -> Optional[str]:
    """Motivo si el proceso lanzado esta prohibido (R7.4, R18.3, R18.5, R29.4); `None` si es admisible."""
    words = [Path(part.strip('"')).name.lower() for part in argv if part]
    joined = " ".join(word for word in words)
    if any(word in FORBIDDEN_PROGRAMS for word in words):
        return "invoca la CLI de AWS, Docker o un cliente de base de datos"
    if "pytest" in joined or "unittest" in joined:
        return "ejecuta pruebas"
    if any(word.startswith("seed_dev_data") for word in words):
        return "ejecuta el script de datos"
    if any(word.split(".")[0] == "sam" for word in words) and any(w in {"local", "invoke", "start-api", "start-lambda"} for w in words):
        return "ejecuta `sam local`"
    return None


def read_events(log: Path) -> List[dict]:
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]


def tree_hashes(root: Path) -> Dict[str, str]:
    """sha256 de cada archivo bajo `root` (sin `__pycache__`), por ruta relativa."""
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file() and "__pycache__" not in path.parts}


def write_fake_tools(folder: Path) -> None:
    """`aws` (falla y se anota) y `sam` (termina bien y se anota) falsos, para Windows y para POSIX."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "aws.cmd").write_bytes(b'@echo off\r\necho %* >> "%SCOPE_AWS_LOG%"\r\nexit /b 9\r\n')
    (folder / "sam.cmd").write_bytes(b'@echo off\r\necho %* >> "%SCOPE_SAM_LOG%"\r\necho valid SAM Template\r\nexit /b 0\r\n')
    for name, body in (("aws", b'#!/bin/sh\necho "$@" >> "$SCOPE_AWS_LOG"\nexit 9\n'),
                       ("sam", b'#!/bin/sh\necho "$@" >> "$SCOPE_SAM_LOG"\necho "valid SAM Template"\nexit 0\n')):
        (folder / name).write_bytes(body)
        (folder / name).chmod(0o755)


@pytest.mark.parametrize("argv, reason", [
    (["pytest", "-q"], "ejecuta pruebas"),
    (["python", "-m", "pytest", "operations/tests"], "ejecuta pruebas"),
    (["python", "operations/seed_dev_data.py"], "ejecuta el script de datos"),
    (["sam", "local", "start-api"], "ejecuta `sam local`"),
    (["aws", "s3", "ls"], "invoca la CLI de AWS, Docker o un cliente de base de datos"),
    (["C:/x/aws.cmd", "sts"], "invoca la CLI de AWS, Docker o un cliente de base de datos"),
    (["cfn-lint", "--format", "json", "t.yaml"], None),
    (["sam", "validate", "--lint", "-t", "t.yaml"], None),
])
def test_the_launch_filter_rejects_tests_data_scripts_sam_local_and_the_aws_cli(argv, reason):
    assert forbidden_launch(argv) == reason


def test_the_sitecustomize_source_is_valid_python():
    ast.parse(SITECUSTOMIZE)


@pytest.fixture(scope="module")
def chain(tmp_path_factory):
    """Cadena 01 a 05 (`--generate all`) sobre una copia del monolito, con la red bloqueada y un `aws` falso."""
    work = tmp_path_factory.mktemp("scope")
    copy = work / "monolith-copy"
    shutil.copytree(MONOLITH, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "serverless_taller", ".pytest_cache"))
    before = tree_hashes(copy)
    hooks, tools = work / "hooks", work / "bin"
    hooks.mkdir()
    (hooks / "sitecustomize.py").write_text(SITECUSTOMIZE.lstrip("\n"), encoding="utf-8")
    write_fake_tools(tools)
    logs = {"scope": work / "scope.log", "aws": work / "aws.log", "sam": work / "sam.log"}
    env = {"PYTHONPATH": str(hooks), "PATH": os.pathsep.join([str(tools), os.environ.get("PATH", "")]),
           "SCOPE_LOG": str(logs["scope"]), "SCOPE_AWS_LOG": str(logs["aws"]), "SCOPE_SAM_LOG": str(logs["sam"])}
    entry = replace(SKILL_05, upstream=tuple((replace(step, monolith=str(copy)), folder) for step, folder in SKILL_05.upstream))
    run = run_skill(entry, work / "run", env=env, timeout=900)
    return {"run": run, "copy": copy, "before": before, "after": tree_hashes(copy), "logs": logs,
            "events": read_events(logs["scope"])}


def test_the_whole_chain_finishes_with_the_network_blocked_and_a_failing_aws(chain):
    chain["run"].require_success()
    assert any("observability" in rel for rel in chain["run"].files), "el Validador no genero la observabilidad"


def test_the_analysis_leaves_every_file_of_the_monolith_copy_unchanged(chain):
    """R29.3: los archivos bajo `app/` (y el resto del monolito) tienen el mismo hash antes y despues."""
    assert chain["before"], "la copia del monolito esta vacia"
    assert any(rel.startswith("app/") for rel in chain["before"])
    assert chain["after"] == chain["before"]


def test_no_process_of_the_chain_tried_to_reach_the_network(chain):
    attempts = [event for event in chain["events"] if event["kind"] == "net"]
    assert attempts == [], attempts[:5]


def test_the_aws_cli_was_never_invoked(chain):
    assert not chain["logs"]["aws"].exists() or chain["logs"]["aws"].read_text().strip() == ""
    launched = [event["argv"] for event in chain["events"] if event["kind"] == "popen"]
    assert [argv for argv in launched if forbidden_launch(argv)] == []


def test_the_chain_never_ran_tests_the_data_script_sam_local_or_a_database(chain):
    """Property 15: solo se lanzan `cfn-lint` y `sam validate`; ninguna conexion a base de datos."""
    launched = [event["argv"] for event in chain["events"] if event["kind"] == "popen"]
    bad = [(argv, forbidden_launch(argv)) for argv in launched if forbidden_launch(argv)]
    assert bad == [], bad[:3]
    assert [event for event in chain["events"] if event["kind"] == "db"] == []
    sam_calls = chain["logs"]["sam"].read_text().splitlines() if chain["logs"]["sam"].exists() else []
    assert not any(line.split()[:1] in (["local"], ["invoke"]) for line in sam_calls), sam_calls[:3]


def test_the_network_hook_blocks_an_external_connection_and_records_it(tmp_path):
    """Control: el `sitecustomize` bloquea de verdad (203.0.113.9 es una direccion de documentacion, nunca enrutada)."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "sitecustomize.py").write_text(SITECUSTOMIZE.lstrip("\n"), encoding="utf-8")
    log = tmp_path / "scope.log"
    code = "import socket; socket.create_connection(('203.0.113.9', 80), 1)"
    env = dict(os.environ, PYTHONPATH=str(hooks), SCOPE_LOG=str(log))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode != 0
    assert [event for event in read_events(log) if event["kind"] == "net" and event["host"] == "203.0.113.9"]


def test_the_hooks_were_active_during_the_chain_and_saw_the_external_programs(chain):
    """Control: sin esto, las pruebas anteriores podrian pasar sin haber vigilado nada."""
    launched = [" ".join(event["argv"]).lower() for event in chain["events"] if event["kind"] == "popen"]
    assert any("cfn-lint" in line or "cfn_lint" in line or "cfnlint" in line for line in launched), launched[:5]
    assert chain["logs"]["sam"].exists(), "el sam falso no se invoco: el Validador no ejecuto `sam validate`"
