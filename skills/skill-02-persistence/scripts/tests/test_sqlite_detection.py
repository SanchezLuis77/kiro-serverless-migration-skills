"""
test_sqlite_detection.py — Pruebas de la detección de funciones SQLite del Skill 02.

Cubren los defectos corregidos:
  - El escaneo solo miraba app/models, por lo que func.strftime (que vive en
    blueprints/reportes/routes.py) nunca se reportaba.
  - La detección era una regex textual: no distinguía func.strftime de SQLAlchemy
    del datetime.strftime de la biblioteca estándar.
  - La guía de despliegue terminaba antes de la tabla de patrones SQLite.

Uso:
    pytest skills/skill-02-persistence/scripts/tests -v
"""
import sys
import textwrap
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import generate_persistence as gp  # noqa: E402

REPO_ROOT = SCRIPTS_DIR.parent.parent.parent
REFERENCE_MONOLITH = REPO_ROOT / "monolith"


def _write(path: Path, source: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


def _analyze(project: Path):
    app = project / "app"
    analyzer = gp.ModelAnalyzer(app / "models", scan_root=app, project_root=project)
    return analyzer.analyze()


@pytest.fixture
def project(tmp_path):
    (tmp_path / "app" / "models").mkdir(parents=True)
    return tmp_path


# ---------------------------------------------------------------------------
# Alcance del escaneo
# ---------------------------------------------------------------------------

def test_detects_func_strftime_in_blueprint_routes(project):
    _write(project / "app" / "blueprints" / "reportes" / "routes.py", """\
        from sqlalchemy import func

        def ingresos(db, Orden):
            return db.session.query(
                func.strftime('%Y-%m', Orden.fecha).label('periodo')
            ).all()
        """)
    result = _analyze(project)
    assert len(result["sqlite_patterns"]) == 1
    hit = result["sqlite_patterns"][0]
    assert hit["function"] == "strftime"
    assert hit["file"] == "app/blueprints/reportes/routes.py"
    assert hit["line"] == 5
    assert hit["kind"] == "func"


def test_detects_in_models_directory_too(project):
    _write(project / "app" / "models" / "orden.py", """\
        from sqlalchemy import func
        expr = func.julianday('now')
        """)
    result = _analyze(project)
    assert [p["function"] for p in result["sqlite_patterns"]] == ["julianday"]


def test_detects_db_func_attribute_form(project):
    _write(project / "app" / "utils.py", """\
        def f(db, col):
            return db.func.strftime('%Y', col)
        """)
    assert len(_analyze(project)["sqlite_patterns"]) == 1


# ---------------------------------------------------------------------------
# Falsos positivos
# ---------------------------------------------------------------------------

def test_python_datetime_strftime_is_not_flagged(project):
    _write(project / "app" / "utils" / "helpers.py", """\
        from datetime import datetime

        def numero():
            ahora = datetime.utcnow()
            return f"OT-{ahora.strftime('%Y%m%d')}"
        """)
    assert _analyze(project)["sqlite_patterns"] == []


def test_python_datetime_constructor_is_not_flagged(project):
    _write(project / "app" / "models" / "m.py", """\
        from datetime import datetime
        EPOCH = datetime(2020, 1, 1)
        """)
    assert _analyze(project)["sqlite_patterns"] == []


def test_string_mentioning_function_outside_sql_call_is_not_flagged(project):
    _write(project / "app" / "docs.py", """\
        NOTA = "usar strftime( de SQLite no es portable"
        """)
    assert _analyze(project)["sqlite_patterns"] == []


# ---------------------------------------------------------------------------
# SQL crudo
# ---------------------------------------------------------------------------

def test_detects_raw_sql_in_text_call(project):
    _write(project / "app" / "reportes.py", """\
        from sqlalchemy import text

        def q(db):
            return db.session.execute(text("SELECT strftime('%Y', fecha) FROM ordenes"))
        """)
    patterns = _analyze(project)["sqlite_patterns"]
    assert len(patterns) == 1
    assert patterns[0]["kind"] == "raw_sql"
    assert patterns[0]["function"] == "strftime"


# ---------------------------------------------------------------------------
# Directorios excluidos
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("excluded", ["tests", "__pycache__", "serverless_taller"])
def test_excluded_directories_are_skipped(project, excluded):
    _write(project / "app" / excluded / "x.py", """\
        from sqlalchemy import func
        e = func.strftime('%Y', c)
        """)
    assert _analyze(project)["sqlite_patterns"] == []


def test_syntax_error_is_reported_as_warning_and_does_not_stop_scan(project):
    _write(project / "app" / "roto.py", "def (:\n")
    _write(project / "app" / "ok.py", """\
        from sqlalchemy import func
        e = func.strftime('%Y', c)
        """)
    result = _analyze(project)
    assert len(result["sqlite_patterns"]) == 1
    assert any("SyntaxError" in w for w in result["warnings"])


def test_same_finding_is_not_duplicated(project):
    _write(project / "app" / "a.py", """\
        from sqlalchemy import func
        e = func.strftime('%Y', c)
        """)
    analyzer = gp.ModelAnalyzer(project / "app" / "models", scan_root=project / "app",
                                project_root=project)
    analyzer.analyze()
    analyzer._scan_sqlite_usage()  # segunda pasada sobre los mismos archivos
    assert len(analyzer.sqlite_patterns_detected) == 1


# ---------------------------------------------------------------------------
# Guía de despliegue
# ---------------------------------------------------------------------------

def _guide(patterns):
    analysis = {"total_models": 5, "models": [], "sqlite_patterns": patterns, "warnings": []}
    return gp.generate_deployment_guide("taller_db", "10.0.0.0/16", analysis)


def test_guide_is_complete_when_patterns_exist():
    guide = _guide([{
        "file": "app/blueprints/reportes/routes.py", "line": 149, "function": "strftime",
        "kind": "func", "replacement": "to_char",
    }])
    assert "| `app/blueprints/reportes/routes.py` | 149 | `strftime()` | `to_char()` |" in guide
    assert "Acción requerida" in guide
    assert "Referencias" in guide
    assert "Patrones SQLite detectados:** 1" in guide


def test_guide_is_complete_when_no_patterns():
    guide = _guide([])
    assert "No se detectaron funciones SQLite incompatibles" in guide
    assert "Referencias" in guide
    assert "Acción requerida" not in guide


def test_julianday_replacement_is_not_rendered_with_extra_parentheses():
    guide = _guide([{
        "file": "app/x.py", "line": 3, "function": "julianday",
        "kind": "func", "replacement": gp.SQLITE_FUNCTIONS_TO_REPLACE["julianday"],
    }])
    assert "EXTRACT(EPOCH FROM {}) / 86400`" in guide
    assert "86400()" not in guide


# ---------------------------------------------------------------------------
# Monolito de referencia
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not REFERENCE_MONOLITH.exists(), reason="monolito de referencia ausente")
def test_reference_monolith_reports_exactly_the_reportes_strftime():
    app = REFERENCE_MONOLITH / "app"
    analyzer = gp.ModelAnalyzer(app / "models", scan_root=app, project_root=REFERENCE_MONOLITH)
    result = analyzer.analyze()
    assert result["total_models"] == 5
    assert [(p["file"], p["function"]) for p in result["sqlite_patterns"]] == [
        ("app/blueprints/reportes/routes.py", "strftime"),
    ]
