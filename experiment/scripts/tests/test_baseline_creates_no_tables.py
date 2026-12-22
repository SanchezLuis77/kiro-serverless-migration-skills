"""
El Baseline no crea tablas (tarea 22.3; R20.14).

MET-1 mide el Baseline en el Entorno_Entregado partiendo de una base SIN tablas ni datos (R20.13); eso solo tiene sentido
si el codigo del Baseline tampoco las crea. Analisis AST de `monolith/serverless_taller/functions/` y `shared/`: ninguna
llamada a `create_all`, `create_table` ni `drop_all`, y ninguna importacion ni uso de Alembic. Si esta prueba falla, la
regla de MET-1 se revisa y se vuelve a fijar en un commit nuevo anterior a medir, y se avisa al autor.
"""
import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
BASELINE = REPO / "monolith" / "serverless_taller"
FORBIDDEN_CALLS = {"create_all", "create_table", "drop_all", "drop_table"}


TEXT_PATTERN = re.compile(r"\b(?:create_all|create_table|drop_all|drop_table)\b|\balembic\b")


def _text_findings(source: str, name: str):
    """Respaldo para un archivo que no compila: busca los mismos nombres en el texto, sin las lineas de comentario."""
    return [f"{name}:{number}: usa `{TEXT_PATTERN.search(line).group(0)}` (analizado como texto: el archivo no compila)"
            for number, line in enumerate(source.splitlines(), 1)
            if not line.lstrip().startswith("#") and TEXT_PATTERN.search(line)]


def table_creation_findings(source: str, name: str = "<fuente>"):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return _text_findings(source, name)
    findings = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if called in FORBIDDEN_CALLS:
                findings.append(f"{name}:{node.lineno}: llamada a {called}")
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            if any(module.split(".")[0] == "alembic" for module in modules):
                findings.append(f"{name}:{node.lineno}: importa Alembic")
    return findings


def baseline_sources():
    files = sorted(p for folder in ("functions", "shared") for p in (BASELINE / folder).rglob("*.py"))
    return files


def test_the_baseline_has_handlers_and_shared_code_to_analyse():
    files = baseline_sources()
    assert any("functions" in p.parts for p in files) and any("shared" in p.parts for p in files)
    assert len(files) >= 5


def test_the_baseline_never_creates_or_drops_tables_nor_uses_alembic():
    findings = []
    for path in baseline_sources():
        findings += table_creation_findings(path.read_text(encoding="utf-8"), path.relative_to(REPO).as_posix())
    assert findings == [], "el Baseline crea tablas: hay que revisar y volver a fijar la regla de MET-1\n" + "\n".join(findings)


@pytest.mark.parametrize("source", [
    "Base.metadata.create_all(engine)",
    "db.create_all()",
    "op.create_table('x')",
    "metadata.drop_all(bind)",
    "import alembic.command",
    "from alembic import command",
])
def test_the_detector_flags_every_form_of_table_creation(source):
    assert table_creation_findings(source) != []


def test_the_detector_ignores_ordinary_code():
    assert table_creation_findings("def f(session):\n    return session.query(Cliente).all()\n") == []


def test_a_file_that_does_not_compile_is_scanned_as_text():
    broken = "def f(:\n    pass\n"
    assert table_creation_findings(broken) == []
    assert any("analizado como texto" in item for item in table_creation_findings("def f(:\n    db.create_all()\n"))
    assert table_creation_findings("def f(:\n    # create_all() esta comentado\n") == []


def test_the_baseline_files_that_do_not_compile_as_delivered_are_known_and_still_scanned():
    broken = []
    for path in baseline_sources():
        try:
            ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            broken.append(path.relative_to(BASELINE).as_posix())
    # Defecto de entrega documentado en `experiment/results/handler-corrections.json` (Variante `with_declared_corrections`).
    assert broken == ["shared/db.py"], broken