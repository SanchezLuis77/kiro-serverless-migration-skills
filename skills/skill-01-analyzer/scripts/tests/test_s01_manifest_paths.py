"""
test_s01_manifest_paths.py: el manifiesto no revela la ruta local del usuario (Skill 01, R4 / ETI)

El Analizador resolvía `--path` a una ruta absoluta y la escribía en `metadata.monolith_path`. El
repositorio es público: el manifiesto versionado `monolith/migration-manifest.json` publicaba la
ruta local de quien lo generó (unidad, carpeta de usuario y nombre de usuario). ETI (privacidad por
diseño) y R4 piden que el análisis no exponga más de lo necesario.

Regla que fijan estas pruebas: `metadata.monolith_path` guarda la cadena EXACTA que recibió
`--path`, sin `resolve()` y sin normalizar separadores (el esquema
`templates/migration-manifest.schema.json` ya lo dice: "tal como se recibió en --path"). El
escaneo sigue usando la ruta resuelta internamente, de modo que el resto del manifiesto no cambia.

  (a) `--path monolith` ejecutado desde la raíz del repositorio escribe `"monolith"`.
  (b) con una ruta absoluta, el campo es exactamente esa cadena (sin normalizar).
  (c) el manifiesto versionado del Monolito_Referencia no contiene ninguna ruta local.
  (d) control: con la ruta relativa y con la absoluta el análisis es el mismo, salvo ese campo.

Cada prueba ejecuta el script como lo haría el usuario (subproceso con su CLI real) y escribe el
manifiesto en un directorio temporal: ni el repositorio ni el monolito de referencia se tocan.

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_manifest_paths.py -v
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, Tuple

import pytest

from _test_support.skill_registry import child_env

# ---------------------------------------------------------------------------
# Rutas y constantes
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
ANALYZER = HERE.parent / "analyze_monolith.py"
REPO_ROOT = HERE.parents[3]
REFERENCE_MONOLITH = REPO_ROOT / "monolith"
VERSIONED_MANIFEST = REFERENCE_MONOLITH / "migration-manifest.json"

ANALYZED_AT = "2026-01-01T00:00:00+00:00"

#: Textos que delatan una ruta local del autor. No deben aparecer en ningún lugar del manifiesto.
LOCAL_PATH_MARKERS = ("Users", "/home/", "Desktop")

#: Una ruta absoluta empieza por letra de unidad (`C:`), por una barra (`/ruta`, `\\servidor`) o por `~`.
ABSOLUTE_PATH_START = re.compile(r"^(?:[A-Za-z]:|\\|/|~)")


# ---------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------

def run_analyzer(path_argument: str, cwd: Path, output: Path) -> Dict:
    """
    Ejecuta `analyze_monolith.py --path <path_argument>` con `cwd` como directorio de trabajo, con la
    fecha fijada (así dos ejecuciones son comparables) y devuelve el manifiesto escrito en `output`.
    """
    cwd.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", path_argument, "--output", str(output),
         "--analyzed-at", ANALYZED_AT],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=child_env(), cwd=str(cwd), timeout=120)
    assert proc.returncode == 0, (
        f"el análisis con --path {path_argument!r} no terminó bien (código {proc.returncode})\n"
        f"stderr: ...{proc.stderr[-800:]}")
    return json.loads(output.read_text(encoding="utf-8-sig"))


def without_monolith_path(manifest: Dict) -> Dict:
    """Copia del manifiesto sin `metadata.monolith_path`, el único campo que debe depender de la ruta."""
    copy = json.loads(json.dumps(manifest))
    copy["metadata"].pop("monolith_path")
    return copy


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> Tuple[Dict, Dict]:
    """Manifiestos del monolito de referencia con la ruta relativa `monolith` y con la absoluta."""
    base = tmp_path_factory.mktemp("manifest-paths")
    relative = run_analyzer("monolith", REPO_ROOT, base / "relative" / "m.json")
    absolute = run_analyzer(str(REFERENCE_MONOLITH), base / "elsewhere", base / "absolute" / "m.json")
    return relative, absolute


# ---------------------------------------------------------------------------
# (a) y (b): el campo guarda la cadena recibida
# ---------------------------------------------------------------------------

def test_relative_path_is_recorded_exactly_as_received(runs):
    """(a) `--path monolith` desde la raíz del repositorio escribe "monolith", no su resolución."""
    relative, _absolute = runs
    assert relative["metadata"]["monolith_path"] == "monolith"


def test_absolute_path_is_recorded_exactly_as_received_without_normalising(runs, tmp_path):
    """(b) con una ruta absoluta, el campo es esa cadena tal cual (también sin normalizar)."""
    _relative, absolute = runs
    plain = str(REFERENCE_MONOLITH)
    assert absolute["metadata"]["monolith_path"] == plain

    # Una ruta absoluta válida pero no normalizada (`..` y barra final): se guarda tal cual. Un
    # `resolve()` la colapsaría a `plain`.
    unnormalised = f"{REFERENCE_MONOLITH}{os.sep}..{os.sep}{REFERENCE_MONOLITH.name}{os.sep}"
    assert unnormalised != plain
    manifest = run_analyzer(unnormalised, tmp_path / "elsewhere", tmp_path / "out" / "m.json")
    assert manifest["metadata"]["monolith_path"] == unnormalised


# ---------------------------------------------------------------------------
# (c): el manifiesto versionado no publica ninguna ruta local
# ---------------------------------------------------------------------------

def test_versioned_reference_manifest_contains_no_local_absolute_path():
    """(c) `monolith/migration-manifest.json` no lleva unidad, usuario ni carpeta del autor."""
    text = VERSIONED_MANIFEST.read_text(encoding="utf-8-sig")
    recorded = json.loads(text)["metadata"]["monolith_path"]

    assert not ABSOLUTE_PATH_START.match(recorded), (
        f"metadata.monolith_path del manifiesto versionado es una ruta absoluta local: {recorded!r}")
    leaked = [marker for marker in LOCAL_PATH_MARKERS if marker in text]
    assert leaked == [], f"el manifiesto versionado contiene rastros de una ruta local: {leaked}"


# ---------------------------------------------------------------------------
# (d): control, el escaneo no depende de cómo se escribió la ruta
# ---------------------------------------------------------------------------

def test_analysis_is_identical_with_relative_and_absolute_path_except_the_recorded_path(runs):
    """(d) endpoints, módulos y secuencia salen igual: el escaneo usa la ruta resuelta internamente."""
    relative, absolute = runs
    assert relative["summary"]["total_endpoints"] > 0, "el análisis no encontró endpoints: la comparación sería vacía"
    assert len(relative["modules"]) > 0 and len(relative["migration_sequence"]) > 0

    assert without_monolith_path(relative) == without_monolith_path(absolute)
