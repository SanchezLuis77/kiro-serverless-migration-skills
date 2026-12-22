"""Fixtures compartidos por las pruebas del medidor de MET-1 (tareas 22.5 a 22.8)."""
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
REPO = SCRIPTS.parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

GENERATOR = REPO / "skills" / "skill-02-persistence" / "scripts" / "generate_persistence.py"


@pytest.fixture(scope="session")
def skill02_output(tmp_path_factory) -> Path:
    """Salida del Skill 02 sobre el Monolito_Referencia: la carpeta `alembic/` que recibe T3 en la sesion real."""
    out = tmp_path_factory.mktemp("met1-skill02") / "persistence"
    subprocess.run([sys.executable, str(GENERATOR), "--manifest", str(REPO / "monolith" / "migration-manifest.json"),
                    "--monolith", str(REPO / "monolith"), "--output", str(out)],
                   check=True, capture_output=True, timeout=180)
    return out


@pytest.fixture(scope="session")
def alembic_dir(skill02_output) -> Path:
    return skill02_output / "alembic"