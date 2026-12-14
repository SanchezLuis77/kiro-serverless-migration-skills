"""
test_s02_exit_codes.py: códigos de salida 0, 1 y 2 de `generate_persistence.py` (C02.4; R29.1, R5.3).

El docstring del script documenta cinco códigos: 0 éxito, 1 manifiesto inexistente o inválido, 2 monolito inexistente,
3 ciclo de claves foráneas y 4 opción inválida. El 3 lo cubre `test_s02_alembic.py` y el 4 `test_s02_cli_inputs.py`.
Aquí se fijan el 0, el 1 y el 2 y que el docstring documenta los cinco.

Qué fija cada bloque:

  Código 0       El Monolito_Referencia con su manifiesto termina con 0 y escribe archivos. Un manifiesto con BOM
                 UTF-8 se acepta y da la misma lista de archivos (control).
  Código 1       Un manifiesto inexistente, uno que no es JSON y uno JSON sin alguna de las claves que el script exige
                 (se leen del propio script por AST) terminan con 1.
  Código 2       Un monolito inexistente (con un manifiesto válido) termina con 2.
  Errores        En cada caso de error stderr nombra la causa, no hay traza de Python (un error no controlado también
                 termina con 1) y no se escribe nada: la carpeta de salida ni siquiera se crea.
  Documentación  El docstring documenta los cinco códigos, 0 a 4, y son los que el script emite con `sys.exit`.

El generador se ejecuta por subproceso, con el directorio temporal como directorio de trabajo.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_exit_codes.py -v
"""
import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import List, NamedTuple

import pytest

from _test_support.skill_registry import DEFAULT_MANIFEST, DEFAULT_MONOLITH, REPO, SKILL_02, child_env, created_files, run_skill

GENERATOR = SKILL_02.script_path
REFERENCE_MANIFEST = REPO / DEFAULT_MANIFEST
REFERENCE_MONOLITH = REPO / DEFAULT_MONOLITH


class Result(NamedTuple):
    returncode: int
    stdout: str
    stderr: str
    out: Path


def generate(work: Path, manifest: Path, monolith: Path) -> Result:
    """Ejecuta el generador por subproceso con `--output <work>/out` y `work` como directorio de trabajo."""
    out = work / "out"
    proc = subprocess.run(
        [sys.executable, str(GENERATOR), "--manifest", str(manifest), "--monolith", str(monolith), "--output", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(work), env=child_env(), timeout=300,
    )
    return Result(proc.returncode, proc.stdout, proc.stderr, out)


def assert_failed_cleanly(result: Result, work: Path, before: List[str], code: int, *causes: str) -> None:
    """Código esperado, causa nombrada en stderr, sin traza y sin que el generador haya escrito nada."""
    assert result.returncode == code, f"código {result.returncode} en lugar de {code}\nstderr: {result.stderr}"
    assert result.stderr.strip(), "stderr está vacío: el error no se explica"
    assert "Traceback" not in result.stderr, f"error no controlado:\n{result.stderr}"
    for cause in causes:
        assert cause in result.stderr, f"stderr no nombra la causa {cause!r}:\n{result.stderr}"
    assert not result.out.exists(), f"el generador creó la carpeta de salida: {created_files(result.out)}"
    assert sorted(path.name for path in work.iterdir()) == before, "el generador dejó archivos en el directorio de trabajo"


def listing(work: Path) -> List[str]:
    return sorted(path.name for path in work.iterdir())


def required_manifest_keys() -> List[str]:
    """Las claves que `ManifestLoader.load` exige, leídas del script: la lista literal `required_keys`."""
    for node in ast.walk(ast.parse(GENERATOR.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "required_keys" for t in node.targets):
            return [element.value for element in node.value.elts]
    raise AssertionError("generate_persistence.py no tiene una lista `required_keys`")


@pytest.fixture(scope="module")
def reference_manifest() -> dict:
    return json.loads(REFERENCE_MANIFEST.read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory):
    """Código 0 con el Monolito_Referencia: la línea base contra la que se comparan los controles."""
    return run_skill(SKILL_02, tmp_path_factory.mktemp("s02-exit-codes-ok")).require_success()


# ---------------------------------------------------------------------------
# Código 0 y control del BOM
# ---------------------------------------------------------------------------

def test_reference_monolith_exits_0_and_writes_files(reference_run):
    """**Validates: Requirements 29.1**"""
    assert reference_run.returncode == 0
    assert {"template-vpc.yaml", "template-rds.yaml", "template-ssm.yaml", "DEPLOYMENT_GUIDE.md"} <= set(reference_run.files)


def test_manifest_with_utf8_bom_is_accepted_and_gives_the_same_files(tmp_path, reference_run):
    """Control: un manifiesto válido con BOM UTF-8 no es un error (código 0), y la salida es la de siempre."""
    manifest = tmp_path / "manifest-bom.json"
    manifest.write_bytes(b"\xef\xbb\xbf" + REFERENCE_MANIFEST.read_bytes())
    result = generate(tmp_path, manifest, REFERENCE_MONOLITH)
    assert result.returncode == 0, f"código {result.returncode}\nstderr: {result.stderr}"
    assert created_files(result.out) == reference_run.files
    assert (result.out / "template-rds.yaml").read_bytes() == reference_run.path("template-rds.yaml").read_bytes()


# ---------------------------------------------------------------------------
# Código 1: manifiesto inexistente o inválido
# ---------------------------------------------------------------------------

def test_missing_manifest_exits_1_and_names_it(tmp_path):
    """**Validates: Requirements 29.1**"""
    before = listing(tmp_path)
    result = generate(tmp_path, tmp_path / "no-existe.json", REFERENCE_MONOLITH)
    assert_failed_cleanly(result, tmp_path, before, 1, "Manifest not found", "no-existe.json")


@pytest.mark.parametrize("content", [b"esto no es json", b"{", b"", b"\xef\xbb\xbf{'comillas': 'simples'}"],
                         ids=["texto", "llave-abierta", "vacio", "bom-con-json-invalido"])
def test_manifest_that_is_not_json_exits_1_and_says_so(tmp_path, content):
    """**Validates: Requirements 29.1**"""
    manifest = tmp_path / "manifest.json"
    manifest.write_bytes(content)
    before = listing(tmp_path)
    result = generate(tmp_path, manifest, REFERENCE_MONOLITH)
    assert_failed_cleanly(result, tmp_path, before, 1, "Invalid JSON")


def test_the_script_requires_manifest_keys_and_the_test_reads_them_from_it():
    """Control: la lista que parametriza las pruebas siguientes sale del script y no está vacía."""
    keys = required_manifest_keys()
    assert keys and all(isinstance(key, str) for key in keys), keys
    assert "metadata" in keys, "main() lee manifest['metadata']['total_endpoints']"


@pytest.mark.parametrize("missing", required_manifest_keys())
def test_manifest_without_a_required_key_exits_1_and_names_the_key(tmp_path, reference_manifest, missing):
    """**Validates: Requirements 29.1**"""
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({key: value for key, value in reference_manifest.items() if key != missing}), encoding="utf-8")
    before = listing(tmp_path)
    result = generate(tmp_path, manifest, REFERENCE_MONOLITH)
    assert_failed_cleanly(result, tmp_path, before, 1, "missing required keys", missing)


@pytest.mark.parametrize("content", ["{}", "[]"], ids=["objeto-vacio", "lista-vacia"])
def test_manifest_with_none_of_the_required_keys_exits_1_and_names_them_all(tmp_path, content):
    """**Validates: Requirements 29.1**"""
    manifest = tmp_path / "manifest.json"
    manifest.write_text(content, encoding="utf-8")
    before = listing(tmp_path)
    result = generate(tmp_path, manifest, REFERENCE_MONOLITH)
    assert_failed_cleanly(result, tmp_path, before, 1, "missing required keys", *required_manifest_keys())


def test_manifest_without_total_endpoints_exits_1_and_names_the_field(tmp_path, reference_manifest):
    """`main()` imprime `metadata.total_endpoints`: si falta, es un manifiesto inválido y no una traza."""
    manifest = tmp_path / "manifest.json"
    metadata = {key: value for key, value in reference_manifest["metadata"].items() if key != "total_endpoints"}
    manifest.write_text(json.dumps({**reference_manifest, "metadata": metadata}), encoding="utf-8")
    before = listing(tmp_path)
    result = generate(tmp_path, manifest, REFERENCE_MONOLITH)
    assert_failed_cleanly(result, tmp_path, before, 1, "total_endpoints")


# ---------------------------------------------------------------------------
# Código 2: monolito inexistente
# ---------------------------------------------------------------------------

def test_missing_monolith_exits_2_and_names_it(tmp_path):
    """**Validates: Requirements 29.1**"""
    before = listing(tmp_path)
    result = generate(tmp_path, REFERENCE_MANIFEST, tmp_path / "monolito-inexistente")
    assert_failed_cleanly(result, tmp_path, before, 2, "Monolith directory not found", "monolito-inexistente")


# ---------------------------------------------------------------------------
# Documentación de los códigos
# ---------------------------------------------------------------------------

def documented_exit_codes() -> List[int]:
    """Códigos de la sección «Códigos de salida:» del docstring del módulo: líneas `    N — texto`."""
    docstring = ast.get_docstring(ast.parse(GENERATOR.read_text(encoding="utf-8"))) or ""
    section = docstring.split("Códigos de salida:", 1)[1] if "Códigos de salida:" in docstring else ""
    return [int(code) for code in re.findall(r"^\s+(\d+) — \S", section, re.MULTILINE)]


def emitted_exit_codes() -> List[int]:
    """Literales enteros que el script pasa a `sys.exit(...)`."""
    tree = ast.parse(GENERATOR.read_text(encoding="utf-8"))
    return sorted({
        node.args[0].value for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "exit"
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "sys"
        and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, int)
    })


def test_docstring_documents_the_five_exit_codes_zero_to_four_once_each():
    """**Validates: Requirements 29.1**"""
    assert sorted(documented_exit_codes()) == [0, 1, 2, 3, 4], documented_exit_codes()


def test_the_codes_the_script_emits_are_the_documented_ones():
    """**Validates: Requirements 29.1**"""
    assert emitted_exit_codes() == sorted(documented_exit_codes()), (emitted_exit_codes(), documented_exit_codes())
