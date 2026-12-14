"""
test_s01_pattern_table_output.py: el resumen final del Analizador imprime la tabla de Patrón_Diseño
recomendado por módulo (Skill 01, R3.7 en su parte de resumen; tarea 4.14).

El resumen por `stderr` termina con la tabla `Módulo | capas_simples | hexagonal`, una fila por módulo,
tomada de `modules[*].pattern_summary` del manifiesto. Es la misma tabla que el `SKILL.md` instruye al
agente a presentar al desarrollador (esa instrucción la comprueba `test_s01_recommended_pattern.py`).

La prueba ejecuta el Analizador como subproceso (CLI real, con la salida en un directorio temporal)
sobre el Monolito_Referencia: sus 5 módulos reparten 6 endpoints `capas_simples` y 23 `hexagonal` (R3.6).
El subproceso usa `PYTHONIOENCODING=utf-8` para que la salida de error tenga una codificación fija en
cualquier sistema (en Windows, sin ella, `stderr` sale en la página de códigos de la consola).

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_pattern_table_output.py -v
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import pytest

from _test_support.skill_registry import child_env

HERE = Path(__file__).resolve().parent
ANALYZER = HERE.parent / "analyze_monolith.py"
REFERENCE_MONOLITH = HERE.parents[3] / "monolith"

EXPECTED_MODULES = {"auth", "clientes", "servicios", "transacciones", "reportes"}
HEADER_CELLS = ["Módulo", "capas_simples", "hexagonal"]


def _cells(line: str) -> List[str]:
    return [cell.strip() for cell in line.split("|")]


def parse_pattern_table(stderr: str) -> Tuple[List[str], Dict[str, Tuple[int, int]]]:
    """
    Cabecera y filas de la tabla de patrón del resumen: la primera línea con las tres celdas de
    cabecera, la línea de guiones y las filas siguientes, hasta la primera línea que no es fila.
    Devuelve (celdas de la cabecera, {módulo: (capas_simples, hexagonal)}).
    """
    lines = stderr.splitlines()
    start = next((i for i, line in enumerate(lines) if _cells(line) == HEADER_CELLS), None)
    assert start is not None, f"el resumen no imprime la cabecera {' | '.join(HEADER_CELLS)}:\n{stderr[-1500:]}"
    assert re.fullmatch(r"\s*-+(-\+-+)+\s*", lines[start + 1]), (
        f"falta la línea de guiones bajo la cabecera: {lines[start + 1]!r}")
    rows: Dict[str, Tuple[int, int]] = {}
    for line in lines[start + 2:]:
        cells = _cells(line)
        if len(cells) != 3 or not (cells[1].isdigit() and cells[2].isdigit()):
            break
        rows[cells[0]] = (int(cells[1]), int(cells[2]))
    return _cells(lines[start]), rows


@pytest.fixture(scope="module")
def analysis(tmp_path_factory):
    """(stderr del Analizador, manifiesto escrito) sobre el Monolito_Referencia, con la salida en un temporal."""
    scratch = tmp_path_factory.mktemp("pattern-table")
    output = scratch / "out" / "migration-manifest.json"
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(REFERENCE_MONOLITH), "--output", str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=child_env({"PYTHONIOENCODING": "utf-8"}), cwd=str(scratch), timeout=180,
    )
    assert proc.returncode == 0, f"El Analizador terminó con código {proc.returncode}:\n{proc.stderr[-1500:]}"
    return proc.stderr, json.loads(output.read_text(encoding="utf-8-sig"))


def test_summary_prints_the_pattern_table_header(analysis):
    """**Validates: Requirements 3.7**"""
    stderr, _manifest = analysis
    header, _rows = parse_pattern_table(stderr)
    assert header == HEADER_CELLS
    assert "Patrón de diseño recomendado por módulo" in stderr


def test_summary_prints_one_row_per_module_with_its_counts(analysis):
    """**Validates: Requirements 3.7**"""
    stderr, manifest = analysis
    _header, rows = parse_pattern_table(stderr)
    assert set(rows) == EXPECTED_MODULES
    expected = {
        module["name"]: (module["pattern_summary"]["capas_simples"], module["pattern_summary"]["hexagonal"])
        for module in manifest["modules"]
    }
    assert rows == expected
    # Las filas siguen el orden de `modules` del manifiesto.
    assert list(rows) == [module["name"] for module in manifest["modules"]]


def test_the_printed_counts_add_up_to_the_reference_distribution(analysis):
    """**Validates: Requirements 3.6, 3.7** (6 `capas_simples` y 23 `hexagonal` en 29 endpoints)"""
    stderr, manifest = analysis
    _header, rows = parse_pattern_table(stderr)
    assert (sum(row[0] for row in rows.values()), sum(row[1] for row in rows.values())) == (6, 23)
    assert sum(sum(row) for row in rows.values()) == manifest["summary"]["total_endpoints"] == 29


def test_parse_pattern_table_rejects_a_summary_without_the_table():
    """Control: sin la tabla, el analizador de la salida falla en vez de pasar en vacío."""
    with pytest.raises(AssertionError):
        parse_pattern_table("Total de endpoints:          29\nBloqueadores críticos:       1\n")
