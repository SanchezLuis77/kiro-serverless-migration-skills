"""
Prueba estructural de la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`), la fuente única del catálogo
de brechas (D-9, R19.1, R19.2, R19.4, R16.7, R21.2).

Comprueba que el catálogo reproduce las cifras del Baseline (14 brechas, 3 críticas, 36,75
días-persona), que cada brecha tiene una sola Capa y una sola causa raíz en dominios cerrados,
que GAP-03 y GAP-14 no pasan de `parcial` y que la copia del Skill 05 es idéntica byte a byte.

Las verificaciones de identificadores por Skill (R19.3) las añaden las tareas 4.8 y 16.1; la
igualdad con `experiment/rubric.json` la añade la tarea 2.5.
"""
import json
import re
import unicodedata
from fractions import Fraction
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MATRIX_PATH = REPO / "docs" / "MATRIZ_BRECHAS.json"
SKILL05_COPY = REPO / "skills" / "skill-05-validator" / "templates" / "gap-matrix.json"
RUBRIC_PATH = REPO / "experiment" / "rubric.json"
GAP_ANALYSIS = REPO / "monolith" / "serverless_taller" / "GAP_ANALYSIS.md"

GAP_IDS = [f"GAP-{n:02d}" for n in range(1, 15)]
CRITICAL_IDS = {"GAP-02", "GAP-05", "GAP-07"}

# Valores puntuales de la Rúbrica (R21.1): días-persona, 1 día-persona = 8 horas.
EFFORT = {
    "GAP-01": Fraction(2), "GAP-02": Fraction(5), "GAP-03": Fraction(1), "GAP-04": Fraction(1, 4),
    "GAP-05": Fraction(5), "GAP-06": Fraction(2), "GAP-07": Fraction(5), "GAP-08": Fraction(2),
    "GAP-09": Fraction(4), "GAP-10": Fraction(4), "GAP-11": Fraction(1, 2), "GAP-12": Fraction(1),
    "GAP-13": Fraction(2), "GAP-14": Fraction(3),
}
EFFORT_TOTAL = Fraction("36.75")

LAYERS = {"persistencia", "autenticacion", "observabilidad", "operacion", "otra"}
ROOT_CAUSES = {
    "falta_contexto_entorno",
    "decision_arquitectura_tradeoffs",
    "cambio_contrato_externo",
    "ausencia_codigo_infraestructura_operaciones",
}
SEVERITIES = {"critica", "alta", "media", "baja"}
STATUSES = {"cerrada", "parcial", "sin_automatizar"}
SKILL_FOLDERS = {p.name for p in (REPO / "skills").glob("skill-0[1-5]-*") if p.is_dir()}

# Tabla "Reglas de brecha (GapTracker)" de design.md: tope de cada brecha.
MAX_STATUS = {
    "GAP-01": "parcial", "GAP-02": "parcial", "GAP-03": "parcial", "GAP-04": "parcial",
    "GAP-05": "cerrada", "GAP-06": "parcial", "GAP-07": "parcial", "GAP-08": "parcial",
    "GAP-09": "cerrada", "GAP-10": "cerrada", "GAP-11": "cerrada", "GAP-12": "parcial",
    "GAP-13": "cerrada", "GAP-14": "parcial",
}

# Decisión P-7: numeración canónica de GAP_ANALYSIS.md, catálogo de 14, AP-session-flask sin brecha.
ANTI_PATTERN_LINKS = {
    "AP-local-filesystem": ["GAP-02"],
    "AP-strftime-sqlite": ["GAP-04"],
    "AP-token-blacklist": ["GAP-03"],
    "AP-order-num-ts": ["GAP-14"],
    "AP-session-flask": [],
    "AP-cross-blueprint": [],
    "AP-in-memory-singleton": [],
}

RULE_KEYS = {"template", "resource_type", "property", "parameter", "file", "contains", "per", "at_least"}
RULE_PER = {"lambda_function", "module", "endpoint", "direct_endpoint"}
TEST_PATH = re.compile(r"^skills/(skill-0[1-5]-[a-z]+)/scripts/tests/test_\w+\.py$")


def load_matrix() -> dict:
    return json.loads(MATRIX_PATH.read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def matrix() -> dict:
    return load_matrix()


@pytest.fixture(scope="module")
def gaps(matrix) -> dict:
    return {g["id"]: g for g in matrix["gaps"]}


def _fold(text: str) -> str:
    """Minúsculas y sin acentos: 'Crítica' -> 'critica'."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _source_table() -> dict:
    """Filas de la tabla de la sec. 4 de GAP_ANALYSIS.md: id -> (gap, severidad, esfuerzo en días)."""
    text = GAP_ANALYSIS.read_text(encoding="utf-8")
    section = text.split("## 4.", 1)[1].split("## 5.", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 6 or not re.fullmatch(r"GAP-\d\d", cells[0]):
            continue
        amount = re.fullmatch(r"(\d+)\+?\s+(dias?|horas?)", _fold(cells[5]))
        assert amount, f"esfuerzo con formato inesperado en {cells[0]}: {cells[5]!r}"
        value = Fraction(int(amount.group(1)))
        days = value if amount.group(2).startswith("dia") else value / 8
        rows[cells[0]] = (cells[1], _fold(cells[3]), days)
    return rows


def test_file_is_utf8_without_bom_and_ends_with_newline():
    raw = MATRIX_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "la matriz no debe llevar BOM"
    raw.decode("utf-8")
    assert raw.endswith(b"\n"), "la matriz debe terminar con salto de línea"


def test_catalog_has_the_14_gaps_in_order(matrix):
    assert [g["id"] for g in matrix["gaps"]] == GAP_IDS
    assert matrix["source"] == "monolith/serverless_taller/GAP_ANALYSIS.md"


def test_titles_and_severities_match_gap_analysis_table(gaps):
    source = _source_table()
    assert sorted(source) == GAP_IDS
    for gap_id, (title, severity, _days) in source.items():
        assert gaps[gap_id]["title"] == title, gap_id
        assert gaps[gap_id]["severity"] == severity, gap_id


def test_effort_values_follow_gap_analysis_and_the_rubric_values(gaps):
    source = _source_table()
    for gap_id in GAP_IDS:
        value = gaps[gap_id]["effort_person_days"]
        assert isinstance(value, (int, float)) and not isinstance(value, bool), gap_id
        assert Fraction(str(value)) == EFFORT[gap_id], gap_id
        assert source[gap_id][2] == EFFORT[gap_id], f"{gap_id}: la matriz se aparta de GAP_ANALYSIS.md"


def test_three_critical_gaps(gaps):
    assert {i for i, g in gaps.items() if g["severity"] == "critica"} == CRITICAL_IDS
    assert all(g["severity"] in SEVERITIES for g in gaps.values())


def test_effort_sum_is_36_75_person_days(gaps):
    total = sum(Fraction(str(g["effort_person_days"])) for g in gaps.values())
    assert total == EFFORT_TOTAL


def test_effort_note_declares_the_difference_with_the_proposal_range(matrix):
    note = matrix["effort_note"]
    assert "36,75" in note
    assert "37 a 40" in note
    assert "no se modifica" in note


def test_each_gap_has_one_layer_and_one_root_cause_in_closed_domains(gaps):
    for gap_id, gap in gaps.items():
        assert isinstance(gap["layer"], str) and gap["layer"] in LAYERS, gap_id
        assert isinstance(gap["root_cause"], str) and gap["root_cause"] in ROOT_CAUSES, gap_id
        justification = gap.get("layer_justification")
        if gap["layer"] == "otra":
            assert isinstance(justification, str) and justification.strip(), f"{gap_id}: falta layer_justification"
        else:
            assert justification is None, f"{gap_id}: layer_justification solo aplica a la capa 'otra'"


def test_owner_skill_is_an_existing_skill_folder_or_ninguno(gaps):
    assert len(SKILL_FOLDERS) == 5
    for gap_id, gap in gaps.items():
        assert gap["owner_skill"] in SKILL_FOLDERS | {"ninguno"}, gap_id
    assert gaps["GAP-14"]["owner_skill"] == "ninguno"


def test_gap_03_and_gap_14_are_capped_at_parcial(gaps):
    assert gaps["GAP-03"]["max_status"] == "parcial"
    assert gaps["GAP-14"]["max_status"] == "parcial"


def test_max_status_follows_the_gap_tracker_table(gaps):
    assert {i: g["max_status"] for i, g in gaps.items()} == MAX_STATUS
    assert set(MAX_STATUS.values()) <= STATUSES


def test_rules_and_verifying_tests_are_well_formed(gaps):
    for gap_id, gap in gaps.items():
        for field in ("closed_when", "partial_when"):
            assert isinstance(gap[field], list), f"{gap_id}.{field}"
            for rule in gap[field]:
                where = f"{gap_id}.{field}: {rule}"
                assert set(rule) <= RULE_KEYS, where
                assert set(rule) & {"resource_type", "property", "parameter", "file"}, where
                if "resource_type" in rule or "parameter" in rule:
                    assert rule.get("template", "").endswith(".yaml"), where
                if "resource_type" in rule:
                    assert re.fullmatch(r"AWS::\w+::\w+", rule["resource_type"]), where
                if "contains" in rule:
                    assert "file" in rule, where
                for key in ("template", "file"):
                    assert not rule.get(key, "").startswith(("serverless-output/", "/")), where
                assert "per" not in rule or rule["per"] in RULE_PER, where
                at_least = rule.get("at_least", 1)
                assert isinstance(at_least, int) and not isinstance(at_least, bool) and at_least >= 1, where

        tests = gap["verifying_tests"]
        assert isinstance(tests, list), gap_id
        for path in tests:
            match = TEST_PATH.match(path)
            assert match and match.group(1) in SKILL_FOLDERS, f"{gap_id}: {path}"
        if gap["closed_when"]:
            assert tests, f"{gap_id}: una brecha con regla de cierre necesita al menos una prueba verificadora"
        if gap["max_status"] == "cerrada":
            assert gap["closed_when"], f"{gap_id}: puede cerrarse, así que necesita una regla de cierre"

    # GAP-14 exige una decisión humana: ningún Skill la toca, de modo que no tiene regla ni prueba.
    assert gaps["GAP-14"]["closed_when"] == []
    assert gaps["GAP-14"]["partial_when"] == []
    assert gaps["GAP-14"]["verifying_tests"] == []


def test_anti_pattern_links_follow_decision_p7(matrix, gaps):
    links = matrix["anti_pattern_links"]
    assert links == ANTI_PATTERN_LINKS
    assert links["AP-session-flask"] == []
    assert {gap_id for ids in links.values() for gap_id in ids} <= set(gaps)
    assert "GAP-07" in matrix["numbering_note"] and "GAP-01" in matrix["numbering_note"]


def test_skill_05_copy_is_identical_byte_for_byte():
    assert SKILL05_COPY.is_file(), "falta skills/skill-05-validator/templates/gap-matrix.json (D-9)"
    assert SKILL05_COPY.read_bytes() == MATRIX_PATH.read_bytes()


# --- Rúbrica de MET-2 (`experiment/rubric.json`; R21.1, R21.4, R21.5, R21.8; tarea 2.5) ---------------
# La Rúbrica se congela en un commit antes de calcular T3 (R21.9). Estas pruebas fijan sus valores y su
# igualdad con la Matriz_Brechas; la comprobación contra el historial de git es de la tarea 23.1.

RUBRIC_REQUIRED_FIELDS = {
    "version", "person_day_hours", "source", "status_factor", "threshold_reduction_percent",
    "baseline_total", "efforts",
}
# Factores de R21.3 por Estado_Brecha.
STATUS_FACTOR = {"cerrada": Fraction(0), "parcial": Fraction(1, 2), "sin_automatizar": Fraction(1)}
THRESHOLD_REDUCTION_PERCENT = 60
# Con 36,75 días-persona de línea base, la reducción de al menos 60 % es un Esfuerzo_T3 de 14,7 o menos (R21.5).
THRESHOLD_EFFORT = Fraction("14.7")
PROPOSAL_RANGE = (37, 40)  # rango del anteproyecto: no se modifica (R21.8)


def _exact(value, where: str = "") -> Fraction:
    """Valor numérico JSON (sin booleanos) como fracción exacta, para comparar sin error de coma flotante."""
    assert isinstance(value, (int, float)) and not isinstance(value, bool), f"{where}: {value!r}"
    return Fraction(str(value))


@pytest.fixture(scope="module")
def rubric() -> dict:
    return json.loads(RUBRIC_PATH.read_text(encoding="utf-8"))


def test_rubric_file_is_utf8_without_bom_and_ends_with_newline():
    raw = RUBRIC_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "la rúbrica no debe llevar BOM"
    raw.decode("utf-8")
    assert raw.endswith(b"\n"), "la rúbrica debe terminar con salto de línea"


def test_rubric_has_the_designed_fields_and_cites_its_source(rubric):
    assert RUBRIC_REQUIRED_FIELDS <= set(rubric)
    assert re.fullmatch(r"\d+\.\d+\.\d+", rubric["version"])
    hours = rubric["person_day_hours"]
    assert hours == 8 and isinstance(hours, int) and not isinstance(hours, bool)
    assert rubric["source"] == "monolith/serverless_taller/GAP_ANALYSIS.md#4"
    assert (REPO / rubric["source"].split("#")[0]).is_file()


def test_rubric_efforts_equal_the_matrix_efforts(rubric, gaps):
    efforts = rubric["efforts"]
    assert list(efforts) == GAP_IDS
    for gap_id in GAP_IDS:
        value = _exact(efforts[gap_id], gap_id)
        assert value == _exact(gaps[gap_id]["effort_person_days"], gap_id), gap_id
        assert value == EFFORT[gap_id], gap_id


def test_rubric_efforts_follow_the_gap_analysis_table(rubric):
    source = _source_table()
    for gap_id in GAP_IDS:
        assert _exact(rubric["efforts"][gap_id], gap_id) == source[gap_id][2], gap_id


def test_rubric_effort_sum_is_36_75_and_is_the_baseline_total(rubric):
    total = sum(_exact(v, k) for k, v in rubric["efforts"].items())
    assert total == EFFORT_TOTAL
    assert _exact(rubric["baseline_total"]) == EFFORT_TOTAL


def test_rubric_status_factors_are_the_fixed_ones(rubric):
    factors = rubric["status_factor"]
    assert set(factors) == STATUSES
    assert {status: _exact(factor, status) for status, factor in factors.items()} == STATUS_FACTOR


def test_rubric_threshold_is_60_percent_which_is_14_7_person_days(rubric):
    percent = rubric["threshold_reduction_percent"]
    assert percent == THRESHOLD_REDUCTION_PERCENT
    assert isinstance(percent, int) and not isinstance(percent, bool)
    assert _exact(rubric["baseline_total"]) * (100 - percent) / 100 == THRESHOLD_EFFORT


def test_rubric_declares_the_difference_with_the_proposal_range(rubric):
    low, high = PROPOSAL_RANGE
    declared = rubric["anteproyecto_range_person_days"]
    assert (declared["min"], declared["max"]) == (low, high)
    total = _exact(rubric["baseline_total"])
    difference = rubric["difference_from_range_person_days"]
    assert _exact(difference["min"]) == low - total
    assert _exact(difference["max"]) == high - total
    note = rubric["effort_note"]
    for text in ("36,75", "37 a 40", "0,25", "3,25", "no se modifica"):
        assert text in note, text
