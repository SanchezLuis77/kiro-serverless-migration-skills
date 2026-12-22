"""Configuración de pytest en la raíz del repositorio.

Asigna a cada prueba el marcador del Skill al que pertenece (R25.1), de modo que
`python -m pytest -m skill03` ejecute solo las pruebas de ese Skill sin editar
cada archivo de pruebas. Los marcadores `skill01` a `skill05` están registrados
en `pytest.ini`.

Aplica además la política de PostgreSQL_Prueba (R7.9): las pruebas marcadas `postgres`
se omiten con un motivo explícito cuando no hay PostgreSQL, y el resumen final cuenta
cuántas se omitieron y por qué. Los fixtures están en `skills/_test_support/postgres.py`.
"""
import re
from collections import Counter
from pathlib import Path

import pytest

# Los fixtures `postgres_server` y `pg_database` (PostgreSQL_Prueba, D-10) se importan aquí
# para que pytest los vea en todas las pruebas.
from _test_support.postgres import pg_database, postgres_server, require_postgres  # noqa: F401

# `skills/skill-03-strangler/...` -> `skill03`
_SKILL_DIR = re.compile(r"^skill-0([1-5])-")


def _skill_marker_for(path: Path, rootpath: Path):
    """Devuelve el nombre del marcador (`skillNN`) para una ruta, o None si no es de un Skill."""
    try:
        parts = path.resolve().relative_to(rootpath.resolve()).parts
    except ValueError:
        return None  # prueba fuera de la raíz del repositorio
    if len(parts) < 2 or parts[0] != "skills":
        return None
    match = _SKILL_DIR.match(parts[1])
    return f"skill0{match.group(1)}" if match else None


def _is_evaluation_test(path: Path, rootpath: Path) -> bool:
    """True para las pruebas de los medidores de la evaluacion (`experiment/scripts/tests/`): marcador `evaluation`."""
    try:
        parts = path.resolve().relative_to(rootpath.resolve()).parts
    except ValueError:
        return False
    return parts[:3] == ("experiment", "scripts", "tests")


def pytest_collection_modifyitems(config, items):
    rootpath = Path(config.rootpath)
    for item in items:
        name = _skill_marker_for(Path(str(item.path)), rootpath)
        if name is not None:
            item.add_marker(getattr(pytest.mark, name))
        if _is_evaluation_test(Path(str(item.path)), rootpath):
            item.add_marker(pytest.mark.evaluation)


def pytest_runtest_setup(item):
    """Sin PostgreSQL_Prueba, omite (o con CI_REQUIRE_POSTGRES=1, falla) toda prueba `postgres`."""
    if item.get_closest_marker("postgres") is not None:
        require_postgres()


def _skip_reason(report) -> str:
    longrepr = report.longrepr
    text = longrepr[2] if isinstance(longrepr, tuple) else str(longrepr)
    return text.removeprefix("Skipped: ")


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Informa cuántas pruebas `postgres` se omitieron y por qué (R7.9)."""
    def marked(outcome):
        return [r for r in terminalreporter.stats.get(outcome, [])
                if "postgres" in getattr(r, "keywords", {})]

    passed, failed = marked("passed"), marked("failed") + marked("error")
    skipped = marked("skipped")
    if not (passed or failed or skipped):
        return
    terminalreporter.section("PostgreSQL_Prueba")
    terminalreporter.write_line(
        f"pruebas `postgres`: {len(passed)} aprobadas, {len(skipped)} omitidas, "
        f"{len(failed)} con fallo o error")
    for reason, count in Counter(_skip_reason(r) for r in skipped).most_common():
        terminalreporter.write_line(f"  {count} omitidas: {reason}")
