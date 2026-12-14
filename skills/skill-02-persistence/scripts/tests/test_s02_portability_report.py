"""
test_s02_portability_report.py: informe de portabilidad SQL del Skill 02 (C02.2, D-12).

Fija, contra el diseño (`design.md`: C02.2, D-12, H-5 y "Informe de portabilidad SQL"):

  - `translate_format(fmt, column)` traduce cada formato de `strftime` con la tabla de D-12:
    `%Y-%m` y `%Y-%m-%d` con `to_char`, y `%Y-%W` con la expresión explícita de la semana
    de SQLite, nunca con `WW` ni `IW`. Un formato no soportado devuelve `None`.
  - El generador escribe `sql-portability-report.json` en el directorio de salida con un
    uso de `func.strftime` por llamada (archivo, línea, `resolved`, formatos y la expresión
    PostgreSQL de cada formato). Para el Monolito_Referencia: exactamente un uso en
    `app/blueprints/reportes/routes.py`, línea 149, `resolved: true`, tres formatos y
    5 modelos. Un formato no soportado o no resoluble queda `resolved: false` con marca de
    revisión manual. El informe no pierde usos y el análisis nunca modifica el monolito.

Requisitos: R6.4 y R6.5 (la parte contra PostgreSQL real, R6.7, es la tarea 7.9).

Estas pruebas son la parte roja de la tarea 7.6: fallan mientras el informe y
`scripts/sql_portability.py` no existan (tarea 7.13).

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_portability_report.py -v
"""
import ast
import datetime
import hashlib
import importlib.util
import json
import operator
import re
import sqlite3
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SCRIPTS_DIR.parent.parent.parent
GENERATOR = SCRIPTS_DIR / "generate_persistence.py"
PORTABILITY_MODULE = SCRIPTS_DIR / "sql_portability.py"
REFERENCE_MONOLITH = REPO_ROOT / "monolith"
REFERENCE_MANIFEST = REFERENCE_MONOLITH / "migration-manifest.json"
REPORT_NAME = "sql-portability-report.json"

REPORTES_ROUTES = "app/blueprints/reportes/routes.py"
REPORTES_LINE = 149
REFERENCE_FORMATS = ["%Y-%m", "%Y-%W", "%Y-%m-%d"]

# Tabla de D-12 (design.md, "Informe de portabilidad SQL"); `{col}` es la columna.
D12_EXPRESSIONS = {
    "%Y-%m": "to_char({col}, 'YYYY-MM')",
    "%Y-%m-%d": "to_char({col}, 'YYYY-MM-DD')",
    "%Y-%W": (
        "to_char({col}, 'YYYY') || '-' || lpad((((extract(doy from {col})::int - 1) + 7 "
        "- ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0')"
    ),
}

# Códigos que D-12 declara soportados y códigos de SQLite que no (design.md, C02.2).
SUPPORTED_CODES = ["%Y", "%m", "%d", "%H", "%M", "%S", "%j", "%W", "%%"]
UNSUPPORTED_FORMATS = ["%f", "%J", "%s", "%w", "%Y-%f"]

# ---------------------------------------------------------------------------
# Carga de translate_format (el script no es un paquete importable)
# ---------------------------------------------------------------------------


_LOADED: Dict[str, Any] = {}
_MODULE_NAME = "_s02_sql_portability_under_test"


def _load_portability_module():
    """Importa `scripts/sql_portability.py` desde su ruta (una sola vez por proceso)."""
    if "module" in _LOADED:
        return _LOADED["module"]
    if not PORTABILITY_MODULE.exists():
        pytest.fail(
            "scripts/sql_portability.py no existe: falta C02.2 (translate_format, D-12)",
            pytrace=False,
        )
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))  # por si importa módulos hermanos del Skill
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, PORTABILITY_MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(_MODULE_NAME, None)
        raise
    _LOADED["module"] = module
    return module


def _translate(fmt: str, column: str) -> Optional[str]:
    """Llama a `translate_format(fmt, column)` del módulo del diseño (C02.2)."""
    function = getattr(_load_portability_module(), "translate_format", None)
    if function is None:
        pytest.fail("sql_portability.py no define translate_format(fmt, column)", pytrace=False)
    return function(fmt, column)


# ---------------------------------------------------------------------------
# translate_format (D-12)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("column", ["c", "ordenes.fecha_completado"])
@pytest.mark.parametrize("fmt", ["%Y-%m", "%Y-%m-%d"])
def test_translate_format_uses_to_char_for_month_and_day(fmt, column):
    assert _translate(fmt, column) == D12_EXPRESSIONS[fmt].format(col=column)


def test_translate_format_matches_the_d12_literals_for_column_c():
    assert _translate("%Y-%m", "c") == "to_char(c, 'YYYY-MM')"
    assert _translate("%Y-%m-%d", "c") == "to_char(c, 'YYYY-MM-DD')"


@pytest.mark.parametrize("column", ["c", "ordenes.fecha_completado"])
def test_translate_format_week_is_the_explicit_sqlite_expression(column):
    assert _translate("%Y-%W", column) == D12_EXPRESSIONS["%Y-%W"].format(col=column)


def test_translate_format_week_never_uses_ww_or_iw():
    expression = _translate("%Y-%W", "c")
    assert isinstance(expression, str)
    to_char_formats = re.findall(r"to_char\([^,()]+,\s*'([^']*)'\)", expression)
    assert to_char_formats, "la expresión debe contener to_char para el año"
    for to_char_format in to_char_formats:
        assert "WW" not in to_char_format and "IW" not in to_char_format
    assert "WW" not in expression and "IW" not in expression


_INTEGER_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.floordiv,  # int / int de PostgreSQL trunca (los valores son >= 0)
    ast.Mod: operator.mod,
}


def _integer_value(node: ast.AST) -> int:
    if isinstance(node, ast.Expression):
        return _integer_value(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _INTEGER_OPERATORS:
        return _INTEGER_OPERATORS[type(node.op)](_integer_value(node.left), _integer_value(node.right))
    raise AssertionError(f"operación no prevista en la expresión de semana: {ast.dump(node)}")


def _evaluate_week_expression(sql: str, day: datetime.date) -> str:
    """Evalúa en Python la expresión PostgreSQL de `%Y-%W` para una fecha (sin servidor)."""
    day_of_year = day.timetuple().tm_yday
    day_of_week = (day.weekday() + 1) % 7  # extract(dow ...): 0 = domingo
    expression = re.sub(r"extract\(\s*doy\s+from\s+c\s*\)::int", str(day_of_year), sql, flags=re.I)
    expression = re.sub(r"extract\(\s*dow\s+from\s+c\s*\)::int", str(day_of_week), expression, flags=re.I)
    match = re.fullmatch(
        r"to_char\(c, 'YYYY'\)\s*\|\|\s*'-'\s*\|\|\s*lpad\((?P<number>.+)::text,\s*2,\s*'0'\)",
        expression,
    )
    assert match, f"forma inesperada de la expresión de semana: {sql}"
    week = _integer_value(ast.parse(match.group("number"), mode="eval"))
    return f"{day.year:04d}-{week:02d}"


def test_week_expression_reproduces_sqlite_week_numbering():
    expression = _translate("%Y-%W", "c")
    assert isinstance(expression, str)
    connection = sqlite3.connect(":memory:")
    try:
        day = datetime.date(2019, 1, 1)
        last = datetime.date(2027, 1, 10)
        while day <= last:
            expected = connection.execute("SELECT strftime('%Y-%W', ?)", (day.isoformat(),)).fetchone()[0]
            assert _evaluate_week_expression(expression, day) == expected, (
                f"la semana de {day} difiere de SQLite ({expected})"
            )
            day += datetime.timedelta(days=1)
    finally:
        connection.close()


@pytest.mark.parametrize("code", SUPPORTED_CODES)
def test_supported_codes_are_translated(code):
    assert isinstance(_translate(code, "c"), str)


@pytest.mark.parametrize("fmt", UNSUPPORTED_FORMATS)
def test_unsupported_format_returns_none(fmt):
    assert _translate(fmt, "c") is None


# ---------------------------------------------------------------------------
# Ejecución del generador por subproceso
# ---------------------------------------------------------------------------


def _tree_digest(root: Path) -> str:
    """Huella de todo el árbol (rutas, tipos y contenido), sin los `__pycache__`."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts:
            continue
        digest.update(relative.as_posix().encode("utf-8"))
        if path.is_file():
            digest.update(b"F" + hashlib.sha256(path.read_bytes()).digest())
        else:
            digest.update(b"D")
    return digest.hexdigest()


@dataclass
class GeneratorRun:
    monolith: Path
    output: Path
    returncode: int
    console: str
    digest_before: str
    digest_after: str

    @property
    def report_path(self) -> Path:
        return self.output / REPORT_NAME

    def report(self) -> Dict[str, Any]:
        """Lee el informe; falla con un mensaje claro si el generador no lo escribió."""
        if not self.report_path.exists():
            pytest.fail(
                f"el generador no escribió {REPORT_NAME} en el directorio de salida "
                f"(código de salida {self.returncode}; R6.4 / C02.2 sin implementar)",
                pytrace=False,
            )
        return json.loads(self.report_path.read_text(encoding="utf-8"))


def _run_generator(monolith: Path, output: Path) -> GeneratorRun:
    output.parent.mkdir(parents=True, exist_ok=True)
    digest_before = _tree_digest(monolith)
    completed = subprocess.run(
        [
            sys.executable,
            str(GENERATOR),
            "--manifest", str(REFERENCE_MANIFEST),
            "--monolith", str(monolith),
            "--output", str(output),
        ],
        cwd=str(output.parent),
        capture_output=True,
        timeout=120,
    )
    console = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
    return GeneratorRun(
        monolith=monolith,
        output=output,
        returncode=completed.returncode,
        console=console,
        digest_before=digest_before,
        digest_after=_tree_digest(monolith),
    )


def _write(path: Path, source: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


def _line_of(path: Path, needle: str) -> int:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if needle in line:
            return number
    raise AssertionError(f"{needle!r} no está en {path}")


def _synthetic_project(root: Path, routes: Dict[str, str]) -> Path:
    """Monolito mínimo: un modelo y los archivos de rutas indicados (ruta relativa a app/)."""
    _write(root / "app" / "models" / "cliente.py", """\
        from app.extensions import db


        class Cliente(db.Model):
            __tablename__ = 'clientes'
            id = db.Column(db.Integer, primary_key=True)
        """)
    for relative, source in routes.items():
        _write(root / "app" / relative, source)
    return root


def _normalized(expression: str) -> str:
    """Quita el marcador de columna del informe (`{col}` o `<col>`) para compararlo con D-12."""
    return expression.replace("{col}", "c").replace("<col>", "c")


def _marks_manual_review(report: Dict[str, Any], entry: Dict[str, Any]) -> bool:
    """
    True si el informe marca la entrada para revisión manual. El diseño dice que un formato
    sin resolver "exige revisión manual" pero no fija el nombre del campo; se acepta un campo
    verdadero cuyo nombre contenga manual, review o revisión, o un texto con «manual» en la
    entrada o en `adaptation_warnings`.
    """
    for key, value in entry.items():
        if value and re.search(r"manual|review|revisi", key, re.IGNORECASE):
            return True
    texts = [value for value in entry.values() if isinstance(value, str)]
    for warning in report.get("adaptation_warnings", []):
        texts.append(warning if isinstance(warning, str) else json.dumps(warning, ensure_ascii=False))
    return any(re.search(r"manual", text, re.IGNORECASE) for text in texts)


def _strftime_entries(report: Dict[str, Any]):
    return [entry for entry in report["patterns"] if entry.get("function") == "strftime"]


# ---------------------------------------------------------------------------
# Monolito_Referencia
# ---------------------------------------------------------------------------

reference_only = pytest.mark.skipif(
    not REFERENCE_MANIFEST.exists(), reason="monolito de referencia ausente"
)


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory) -> GeneratorRun:
    output = tmp_path_factory.mktemp("s02_portability_reference") / "persistence"
    return _run_generator(REFERENCE_MONOLITH, output)


@reference_only
def test_generator_succeeds_on_the_reference_monolith(reference_run):
    assert reference_run.returncode == 0, reference_run.console


@reference_only
def test_report_is_written_in_the_output_directory(reference_run):
    assert reference_run.report_path.is_file(), (
        f"falta {REPORT_NAME} en la salida: {sorted(p.name for p in reference_run.output.iterdir())}"
    )


@reference_only
def test_report_has_the_documented_structure_and_five_models(reference_run):
    report = reference_run.report()
    assert {"models_detected", "patterns", "adaptation_warnings"} <= set(report)
    assert report["models_detected"] == 5
    assert isinstance(report["patterns"], list)
    assert isinstance(report["adaptation_warnings"], list)


@reference_only
def test_report_lists_exactly_one_strftime_use_at_line_149_resolved(reference_run):
    report = reference_run.report()
    assert len(report["patterns"]) == 1, f"el informe debe listar un solo uso: {report['patterns']}"
    entry = report["patterns"][0]
    assert entry["function"] == "strftime"
    assert entry["kind"] == "func"
    assert entry["file"] == REPORTES_ROUTES
    assert entry["line"] == REPORTES_LINE
    assert entry["resolved"] is True


@reference_only
def test_report_lists_the_three_formats_with_their_postgres_expression(reference_run):
    entry = _strftime_entries(reference_run.report())[0]
    formats = entry["formats"]
    assert sorted(item["format"] for item in formats) == sorted(REFERENCE_FORMATS)
    for item in formats:
        expected = D12_EXPRESSIONS[item["format"]].format(col="c")
        assert _normalized(item["postgres"]) == expected
        assert "WW" not in item["postgres"] and "IW" not in item["postgres"]


@reference_only
def test_resolved_reference_use_is_not_marked_for_manual_review(reference_run):
    report = reference_run.report()
    assert not _marks_manual_review(report, _strftime_entries(report)[0])


@reference_only
def test_analysis_does_not_modify_the_reference_monolith(reference_run):
    assert reference_run.digest_before == reference_run.digest_after
    monolith = reference_run.monolith.resolve()
    output = reference_run.output.resolve()
    assert monolith not in output.parents and output != monolith, "la salida debe quedar fuera del monolito"


# ---------------------------------------------------------------------------
# Casos sintéticos
# ---------------------------------------------------------------------------


@reference_only
def test_report_does_not_lose_uses_in_different_files(tmp_path):
    project = _synthetic_project(tmp_path / "proj", {
        "blueprints/a/routes.py": """\
            from sqlalchemy import func


            def por_mes(db, Orden):
                return db.session.query(func.strftime('%Y-%m', Orden.fecha)).all()
            """,
        "blueprints/b/routes.py": """\
            from sqlalchemy import func


            def por_dia(db, Orden):
                return db.session.query(func.strftime('%Y-%m-%d', Orden.fecha)).all()
            """,
    })
    run = _run_generator(project, tmp_path / "out" / "persistence")
    assert run.returncode == 0, run.console
    report = run.report()
    entries = _strftime_entries(report)
    assert len(report["patterns"]) == 2
    assert {(e["file"], e["line"]) for e in entries} == {
        ("app/blueprints/a/routes.py", _line_of(project / "app/blueprints/a/routes.py", "func.strftime")),
        ("app/blueprints/b/routes.py", _line_of(project / "app/blueprints/b/routes.py", "func.strftime")),
    }
    by_file = {e["file"]: e for e in entries}
    assert all(e["resolved"] is True for e in entries)
    assert [f["format"] for f in by_file["app/blueprints/a/routes.py"]["formats"]] == ["%Y-%m"]
    assert [f["format"] for f in by_file["app/blueprints/b/routes.py"]["formats"]] == ["%Y-%m-%d"]
    assert report["models_detected"] == 1
    assert run.digest_before == run.digest_after, "el análisis modificó el monolito de prueba"


@reference_only
def test_unsupported_format_is_unresolved_and_marked_for_manual_review(tmp_path):
    project = _synthetic_project(tmp_path / "proj", {
        "blueprints/x/routes.py": """\
            from sqlalchemy import func


            def fraccion(db, Orden):
                return db.session.query(func.strftime('%f', Orden.fecha)).all()
            """,
    })
    run = _run_generator(project, tmp_path / "out" / "persistence")
    assert run.returncode == 0, run.console
    report = run.report()
    assert len(report["patterns"]) == 1
    entry = report["patterns"][0]
    assert entry["function"] == "strftime"
    assert entry["file"] == "app/blueprints/x/routes.py"
    assert entry["line"] == _line_of(project / "app/blueprints/x/routes.py", "func.strftime")
    assert entry["resolved"] is False
    assert all(item.get("postgres") is None for item in entry.get("formats", []))
    assert _marks_manual_review(report, entry)
    assert run.digest_before == run.digest_after, "el análisis modificó el monolito de prueba"


@reference_only
def test_non_constant_format_is_unresolved_and_marked_for_manual_review(tmp_path):
    project = _synthetic_project(tmp_path / "proj", {
        "blueprints/y/routes.py": """\
            from sqlalchemy import func


            def agrupar(db, Orden, formato):
                return db.session.query(func.strftime(formato, Orden.fecha)).all()
            """,
    })
    run = _run_generator(project, tmp_path / "out" / "persistence")
    assert run.returncode == 0, run.console
    report = run.report()
    assert len(report["patterns"]) == 1
    entry = report["patterns"][0]
    assert entry["function"] == "strftime"
    assert entry["resolved"] is False
    assert _marks_manual_review(report, entry)
    assert run.digest_before == run.digest_after, "el análisis modificó el monolito de prueba"
