"""
Prueba estructural de la Tabla_Equivalencias (`experiment/claude_gap_equivalences.json`, con la vista
`experiment/claude_gap_equivalences.md`), R19.8 a R19.14 y D-20.

Comprueba que las 18 brechas del Inventario_Claude (CL-01 a CL-18) aparecen una sola vez; que cada
destino distinto de `sin_equivalente` existe en `docs/MATRIZ_BRECHAS.json`; que cada fila lleva
justificación y la marca de revisión fijada; que la Capa y la causa raíz de las filas con equivalencia
son las de su destino y las de las `sin_equivalente` están en los dominios cerrados de la matriz; que
la tabla no añade cifras ni suma el esfuerzo (queda en horas, como texto); y que la vista `.md`
coincide con el render del JSON.

No juzga si una asignación es acertada: eso lo revisa el investigador (campo `revision`). La
comparación de la vista tolera que Git cambie los saltos de línea (CRLF en Windows, LF en la
integración continua) siempre que sean uniformes; el render, en cambio, siempre produce CRLF.
"""
import copy
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
EQUIV_PATH = REPO / "experiment" / "claude_gap_equivalences.json"
VIEW_PATH = REPO / "experiment" / "claude_gap_equivalences.md"
RENDERER_PATH = REPO / "experiment" / "scripts" / "render_claude_equivalences.py"
MATRIX_PATH = REPO / "docs" / "MATRIZ_BRECHAS.json"

CL_IDS = [f"CL-{n:02d}" for n in range(1, 19)]
NO_EQUIVALENT = "sin_equivalente"
REVISION = "propuesta del agente, pendiente de revisión del investigador"
BOM = b"\xef\xbb\xbf"

# Dominios cerrados de la Matriz_Brechas (R19.2) y severidades del Informe_Claude normalizadas.
LAYERS = {"persistencia", "autenticacion", "observabilidad", "operacion", "otra"}
ROOT_CAUSES = {
    "falta_contexto_entorno",
    "decision_arquitectura_tradeoffs",
    "cambio_contrato_externo",
    "ausencia_codigo_infraestructura_operaciones",
}
SEVERITIES = {"critica", "alta", "media", "baja"}

TOP_KEYS = {"version", "source", "target_matrix", "effort_note", "equivalences"}
SOURCE_KEYS = {"report", "model", "scope", "numbering_note"}
ROW_REQUIRED = {
    "id", "claude_severity", "description", "claude_effort_hours", "maps_to",
    "layer", "root_cause", "justification", "revision",
}
ROW_OPTIONAL = {"layer_justification"}

# Esfuerzo del Informe_Claude: texto en horas o minutos ("4-8h", "1h", "30 min"), nunca días-persona.
EFFORT_TEXT = re.compile(r"^\d+(-\d+)?\s?(h|min)$")
# Ningún campo puede ser un total, una suma ni un esfuerzo en días-persona.
FORBIDDEN_KEY = re.compile(r"total|suma|sum|person|dias|days", re.IGNORECASE)
LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]|/Users/|\.docx", re.IGNORECASE)


def _walk(node, path=()):
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, path + (key,))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, path + (index,))


@pytest.fixture(scope="module")
def raw_text() -> str:
    return EQUIV_PATH.read_bytes().decode("utf-8")


@pytest.fixture(scope="module")
def doc(raw_text) -> dict:
    return json.loads(raw_text)


@pytest.fixture(scope="module")
def rows(doc) -> list:
    return doc["equivalences"]


@pytest.fixture(scope="module")
def matrix_gaps() -> dict:
    matrix = json.loads(MATRIX_PATH.read_text(encoding="utf-8-sig"))
    return {g["id"]: g for g in matrix["gaps"]}


@pytest.fixture(scope="module")
def renderer():
    spec = importlib.util.spec_from_file_location("render_claude_equivalences", RENDERER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------------------------
# Archivo y estructura general (R19.8)
# ---------------------------------------------------------------------------------------------
def test_json_is_utf8_without_bom_and_ends_with_newline():
    raw = EQUIV_PATH.read_bytes()
    assert not raw.startswith(BOM), "el JSON no debe llevar BOM"
    raw.decode("utf-8")
    assert raw.endswith(b"\n"), "el JSON debe terminar con salto de línea"


def test_top_level_structure_and_provenance(doc):
    assert set(doc) == TOP_KEYS
    assert set(doc["source"]) == SOURCE_KEYS
    assert doc["target_matrix"] == "docs/MATRIZ_BRECHAS.json"
    source = " ".join(doc["source"].values())
    for expected in ("2026-04-16", "conservado fuera del repositorio", "Claude Sonnet 4.6", "18 brechas", "Word", "CL-01 a CL-18"):
        assert expected in source, f"la procedencia no menciona {expected!r}"
    assert "horas" in doc["effort_note"] and "días-persona" in doc["effort_note"]


def test_no_local_paths_or_report_file_names(raw_text):
    assert not LOCAL_PATH.search(raw_text), "el JSON no debe contener rutas locales ni el nombre del archivo del informe"


# ---------------------------------------------------------------------------------------------
# (a) Identificadores CL-01 a CL-18, una sola vez (R19.9)
# ---------------------------------------------------------------------------------------------
def test_ids_cl01_to_cl18_appear_exactly_once(rows, raw_text):
    ids = [row["id"] for row in rows]
    assert ids == CL_IDS
    assert all(count == 1 for count in Counter(ids).values())
    for cl_id in CL_IDS:
        assert raw_text.count(f'"id": "{cl_id}"') == 1, cl_id


def test_row_keys_are_the_documented_ones(rows):
    for row in rows:
        keys = set(row)
        assert ROW_REQUIRED <= keys, f"{row['id']}: faltan {sorted(ROW_REQUIRED - keys)}"
        assert keys <= ROW_REQUIRED | ROW_OPTIONAL, f"{row['id']}: campos no previstos {sorted(keys - ROW_REQUIRED - ROW_OPTIONAL)}"
        assert all(isinstance(row[k], str) for k in keys), row["id"]


# ---------------------------------------------------------------------------------------------
# (b) Destinos que existen en la Matriz_Brechas (R19.8, R19.10)
# ---------------------------------------------------------------------------------------------
def test_every_target_exists_in_the_gap_matrix_or_is_sin_equivalente(rows, matrix_gaps):
    for row in rows:
        target = row["maps_to"]
        assert target == NO_EQUIVALENT or target in matrix_gaps, f"{row['id']}: destino {target!r} no está en la matriz"


# ---------------------------------------------------------------------------------------------
# (c) Justificación y marca de revisión (R19.10, R19.13)
# ---------------------------------------------------------------------------------------------
def test_every_row_has_justification_and_the_fixed_revision_text(rows):
    for row in rows:
        assert row["justification"].strip(), f"{row['id']}: justificación vacía"
        assert row["revision"] == REVISION, row["id"]


# ---------------------------------------------------------------------------------------------
# (d) Capa y causa raíz (R19.11)
# ---------------------------------------------------------------------------------------------
def test_rows_with_equivalence_inherit_layer_and_root_cause_from_the_target(rows, matrix_gaps):
    with_target = [r for r in rows if r["maps_to"] != NO_EQUIVALENT]
    assert with_target, "la tabla no tiene ninguna fila con equivalencia"
    for row in with_target:
        target = matrix_gaps[row["maps_to"]]
        assert row["layer"] == target["layer"], row["id"]
        assert row["root_cause"] == target["root_cause"], row["id"]
        assert row.get("layer_justification") == target.get("layer_justification"), row["id"]


def test_rows_without_equivalence_use_the_closed_domains(rows):
    for row in rows:
        if row["maps_to"] != NO_EQUIVALENT:
            continue
        assert row["layer"] in LAYERS, row["id"]
        assert row["root_cause"] in ROOT_CAUSES, row["id"]


def test_layer_otra_always_carries_a_layer_justification(rows):
    for row in rows:
        assert row["layer"] in LAYERS and row["root_cause"] in ROOT_CAUSES, row["id"]
        if row["layer"] == "otra":
            assert row.get("layer_justification", "").strip(), f"{row['id']}: `otra` sin layer_justification"


# ---------------------------------------------------------------------------------------------
# (e) Severidad y esfuerzo sin cifras nuevas (R19.12)
# ---------------------------------------------------------------------------------------------
def test_severity_is_normalized_and_effort_is_text_in_hours(rows):
    for row in rows:
        assert row["claude_severity"] in SEVERITIES, row["id"]
        assert isinstance(row["claude_effort_hours"], str), row["id"]
        assert EFFORT_TEXT.fullmatch(row["claude_effort_hours"]), f"{row['id']}: {row['claude_effort_hours']!r}"


def test_the_table_adds_no_figures_no_totals_and_no_person_day_fields(doc, raw_text):
    for path, node in _walk(doc):
        assert not isinstance(node, (int, float)), f"cifra numérica en {path}"
        if isinstance(node, dict):
            for key in node:
                assert not FORBIDDEN_KEY.search(key), f"campo no permitido {key!r} en {path}"
        if isinstance(node, str) and EFFORT_TEXT.fullmatch(node):
            assert path[-1] == "claude_effort_hours", f"esfuerzo fuera de su campo en {path}"
    assert not re.search(r"\btotal(es)?\b", raw_text, re.IGNORECASE)


# ---------------------------------------------------------------------------------------------
# (f) La vista `.md` coincide con el render del JSON (R19.14)
# ---------------------------------------------------------------------------------------------
def test_view_equals_the_render_of_the_json(doc, renderer):
    raw = VIEW_PATH.read_bytes()
    assert not raw.startswith(BOM), "la vista no debe llevar BOM"
    raw.decode("utf-8")
    assert raw.count(b"\r\n") in (0, raw.count(b"\n")), "la vista mezcla saltos de línea CRLF y LF"
    normalized = raw.replace(b"\r\n", b"\n")
    assert b"\r" not in normalized, "la vista tiene saltos de línea CR sueltos"
    expected = renderer.render_bytes(doc).replace(b"\r\n", b"\n")
    assert normalized == expected, "la vista está desactualizada: python experiment/scripts/render_claude_equivalences.py"


def test_render_is_utf8_without_bom_with_crlf_and_carries_provenance_and_review_mark(doc, renderer):
    data = renderer.render_bytes(doc)
    assert not data.startswith(BOM)
    assert data.count(b"\r\n") == data.count(b"\n") and b"\r" not in data.replace(b"\r\n", b"")
    text = data.decode("utf-8")
    for cl_id in CL_IDS:
        assert text.count(f"| {cl_id} |") == 1, cl_id
    assert text.count(REVISION) == len(CL_IDS)
    for expected in ("2026-04-16", "Claude Sonnet 4.6", "18 brechas", "Word", "CL-01 a CL-18", "horas"):
        assert expected in text, expected
    assert not LOCAL_PATH.search(text)
    assert not re.search(r"\btotal(es)?\b", text, re.IGNORECASE)


def test_render_changes_when_the_json_changes(doc, renderer):
    mutated = copy.deepcopy(doc)
    mutated["equivalences"][0]["maps_to"] = "sin_equivalente"
    assert renderer.render_bytes(mutated) != renderer.render_bytes(doc)
