"""
El descubrimiento de blueprints no depende del orden en que el sistema de archivos entrega
directorios y archivos (R27.1, R1.5, R26.1).

`BlueprintDiscoverer._iter_python_files` recorre el monolito con `os.walk` sin ordenar y su lista
`SKIP_DIRS` no excluye `serverless_taller/` (código serverless ya generado, con el defecto conocido
del Baseline: `serverless_taller/shared/db.py` línea 90, `finally` sin `try`). Si el recorrido llega a
ese archivo antes que a `app/`, cada búsqueda de un blueprint registra una advertencia `SyntaxError`:
en Linux la prueba `test_discovers_exactly_5_blueprints` falla por eso (CI de GitHub); en Windows el
orden alfabético recorre `app/` primero y pasa por casualidad.

Estas pruebas no dependen del sistema operativo: sustituyen el `os.walk` que usa el Analizador por una
versión que devuelve directorios y archivos en orden alfabético INVERSO (con `serverless_taller/` y
`tests/` antes que `app/`), y comparan el descubrimiento con el del recorrido normal.
"""
import importlib.util
import os
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Carga de analyze_monolith.py mediante importlib.util (archivo standalone)
# ---------------------------------------------------------------------------
_script_path = Path(__file__).parent.parent / "analyze_monolith.py"
_spec = importlib.util.spec_from_file_location("analyze_monolith", _script_path)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

BlueprintDiscoverer = _mod.BlueprintDiscoverer

# __file__ está en skills/skill-01-analyzer/scripts/tests/
MONOLITH_PATH = Path(__file__).parents[4] / "monolith"

EXPECTED_BLUEPRINT_VARS = ["auth_bp", "clientes_bp", "servicios_bp", "transacciones_bp", "reportes_bp"]

_REAL_WALK = os.walk


def _reversed_walk(top, topdown=True, onerror=None, followlinks=False):
    """
    `os.walk` con directorios y archivos en orden alfabético inverso, igual en cualquier sistema.

    Ordena `dirs` y `files` EN SITIO antes de cederlos: con `topdown=True`, `os.walk` recorre los
    subdirectorios en el orden de esa lista y respeta las podas que el llamador hace sobre ella.
    """
    for root, dirs, files in _REAL_WALK(top, topdown=topdown, onerror=onerror, followlinks=followlinks):
        dirs.sort(reverse=True)
        files.sort(reverse=True)
        yield root, dirs, files


def _discover():
    discoverer = BlueprintDiscoverer(MONOLITH_PATH)
    blueprints = discoverer.discover()
    return blueprints, list(discoverer.warnings)


def _describe(blueprints):
    """Lo que identifica a cada blueprint descubierto, en el orden en que se descubrieron."""
    return [(var, info["prefix"], info["module_name"], str(info["routes_file"])) for var, info in blueprints.items()]


def test_the_reversed_walk_reaches_serverless_taller_before_app():
    """Control de la prueba: el recorrido inverso es el que expone la dependencia del orden."""
    if not MONOLITH_PATH.is_dir():
        pytest.skip(f"Monolito de referencia no encontrado en '{MONOLITH_PATH}'.")
    visited = [Path(root).name for root, _dirs, _files in _reversed_walk(MONOLITH_PATH)]
    assert visited.index("serverless_taller") < visited.index("app")


@pytest.fixture(scope="module")
def both_orders():
    """Descubrimiento sobre `monolith/` con el recorrido normal y con el inverso."""
    if not MONOLITH_PATH.is_dir():
        pytest.skip(f"Monolito de referencia no encontrado en '{MONOLITH_PATH}'.")
    normal = _discover()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_mod.os, "walk", _reversed_walk)
        reverse = _discover()
    return {"normal": normal, "reverse": reverse}


def test_reversed_walk_discovers_the_same_five_blueprints_in_the_same_order(both_orders):
    """**Validates: Requirements 1.5, 27.1**"""
    normal, _ = both_orders["normal"]
    reverse, _ = both_orders["reverse"]
    assert sorted(reverse) == sorted(EXPECTED_BLUEPRINT_VARS)
    assert list(reverse) == list(normal)
    assert _describe(reverse) == _describe(normal)


def test_reversed_walk_discovers_the_blueprints_without_warnings(both_orders):
    """
    **Validates: Requirements 1.5, 26.1, 27.1**

    Con el orden inverso el recorrido llega a `serverless_taller/shared/db.py` (SyntaxError conocido
    del Baseline) antes que a `app/`; el descubrimiento no debe leer código serverless ya generado ni
    depender del orden del sistema de archivos.
    """
    _, warnings = both_orders["reverse"]
    assert warnings == [], (
        f"Se esperaban 0 advertencias con el recorrido inverso, se obtuvieron {len(warnings)}: {warnings}")
