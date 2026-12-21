"""
Prueba estructural de la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`), la fuente única del catálogo
de brechas (D-9, R19.1, R19.2, R19.4, R16.7, R21.2).

Comprueba que el catálogo reproduce las cifras del Baseline (14 brechas, 3 críticas, 36,75
días-persona), que cada brecha tiene una sola Capa y una sola causa raíz en dominios cerrados,
que GAP-03 y GAP-14 no pasan de `parcial` y que la copia del Skill 05 es idéntica byte a byte.

Las verificaciones de identificadores por Skill (R19.3) las añaden las tareas 4.8 y 16.1; la
igualdad con `experiment/rubric.json` la añade la tarea 2.5.
"""
import ast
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


# --- Identificadores de brecha del Analizador (R19.3, decisión P-7; tarea 4.9) --------------------------
# Los siete detectores de anti-patrones de `analyze_monolith.py` declaran `CODE` y `GAP_IDS`. El `GAP_IDS` de
# cada detector debe ser igual al enlace de `anti_pattern_links` en la matriz, y la brecha enlazada debe
# existir en la matriz con un tema que no contradiga al anti-patrón. Los detectores se leen por AST: la
# prueba no importa ni ejecuta el Analizador.

ANALYZER_PATH = REPO / "skills" / "skill-01-analyzer" / "scripts" / "analyze_monolith.py"

# Raíces de palabra (sin acentos ni mayúsculas) de las que al menos una debe abrir una palabra del `title` de
# la brecha enlazada. Un detector con `GAP_IDS` vacío no se compara con ningún título. `session` no coincide
# con ninguna de las 14 brechas (GAP-06 es "VPC y cold start ElastiCache"): por eso `AP-session-flask` no
# admite enlace.
ANTI_PATTERN_TOPICS = {
    "AP-local-filesystem": ("upload", "archivo"),
    "AP-strftime-sqlite": ("strftime",),
    "AP-token-blacklist": ("token", "revocacion"),
    "AP-order-num-ts": ("idempoten", "reintent"),
    "AP-session-flask": ("sesion", "session"),
    "AP-cross-blueprint": ("blueprint", "acoplamiento"),
    "AP-in-memory-singleton": ("singleton", "memoria"),
}


def _analyzer_detectors() -> dict:
    """Detectores del Analizador por AST: `CODE` -> clase, `GAP_IDS` y línea de su declaración."""
    # `utf-8-sig`: el Analizador comienza con BOM y `ast.parse` rechaza el carácter U+FEFF en una cadena.
    tree = ast.parse(ANALYZER_PATH.read_text(encoding="utf-8-sig"))
    found = {}
    for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
        attrs = {}
        for stmt in cls.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                name, value = stmt.targets[0].id, stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value is not None:
                name, value = stmt.target.id, stmt.value
            else:
                continue
            if name in ("CODE", "GAP_IDS"):
                attrs[name] = (ast.literal_eval(value), stmt.lineno)
        if {"CODE", "GAP_IDS"} <= set(attrs):
            code = attrs["CODE"][0]
            assert code not in found, f"detector duplicado: {code}"
            found[code] = {"class": cls.name, "gap_ids": attrs["GAP_IDS"][0], "line": attrs["GAP_IDS"][1]}
    return found


@pytest.fixture(scope="module")
def detectors() -> dict:
    return _analyzer_detectors()


def test_analyzer_has_one_detector_per_anti_pattern_link_of_the_matrix(matrix, detectors):
    assert len(detectors) == 7, sorted(detectors)
    assert sorted(detectors) == sorted(matrix["anti_pattern_links"])


@pytest.mark.parametrize("code", list(ANTI_PATTERN_LINKS))
def test_detector_gap_ids_equal_the_matrix_anti_pattern_links(code, matrix, detectors):
    assert code in detectors, f"{code}: el Analizador no tiene un detector con ese CODE"
    assert code in matrix["anti_pattern_links"], f"{code}: la matriz no lo enlaza en anti_pattern_links"
    detector = detectors[code]
    expected = matrix["anti_pattern_links"][code]
    assert detector["gap_ids"] == expected, (
        f"{code}: {detector['class']}.GAP_IDS = {detector['gap_ids']} "
        f"({ANALYZER_PATH.name}:{detector['line']}), pero anti_pattern_links de la matriz = {expected}"
    )


@pytest.mark.parametrize("code", list(ANTI_PATTERN_LINKS))
def test_detector_gap_ids_exist_in_the_matrix_and_do_not_contradict_its_title(code, gaps, detectors):
    assert code in detectors, f"{code}: el Analizador no tiene un detector con ese CODE"
    detector = detectors[code]
    stems = ANTI_PATTERN_TOPICS[code]
    for gap_id in detector["gap_ids"]:
        assert gap_id in gaps, f"{code}: {gap_id} no existe en la matriz"
        title = gaps[gap_id]["title"]
        words = re.findall(r"\w+", _fold(title))
        assert any(word.startswith(stem) for word in words for stem in stems), (
            f"{code}: {detector['class']}.GAP_IDS enlaza {gap_id}, que en la matriz es {title!r}; "
            f"ninguna de sus palabras trata de {stems} ({ANALYZER_PATH.name}:{detector['line']})"
        )


# --- Identificadores de brecha en la documentación y en los scripts (R19.3, decisión P-7; tarea 19.4) ---
# Todo `GAP-NN` citado debe existir en la matriz y su línea no debe describir otra brecha. Inventario:
# `SKILL.md`, `README.md`, `IMPLEMENTATION_SUMMARY.md`, `API_DOCUMENTATION.md` y `VALIDATION_REPORT.md` de cada
# `skills/skill-0N-*`; `skills/skill-0N-*/scripts/*.py` (sin `tests/`); `skills/skill-0N-*/templates/*.reference.*`;
# y los scripts del Medidor, `experiment/scripts/*.py`. La prueba solo lee: no corrige nada.

GAP_DOC_NAMES = ("SKILL.md", "README.md", "IMPLEMENTATION_SUMMARY.md", "API_DOCUMENTATION.md", "VALIDATION_REPORT.md")
GAP_CITATION = re.compile(r"GAP-\d+")

# Palabras de un título que no identifican a su brecha porque la prosa y el código las usan en cualquier parte:
# conectores ("con"), sintaxis del título ("if/elif"), "local" (GAP-13 comparte la palabra con
# `AP-local-filesystem` y "disco local") y "tests" (cada Skill habla de sus pruebas).
GENERIC_WORDS = {"con", "if", "elif", "local", "tests"}

# Sinónimos mínimos, por frase completa. Decisión P-7: el connection pooling (RDS Proxy) es GAP-07, no GAP-01.
# "rds" ya es indicador de GAP-07 por su título; aquí van las formas que no lo contienen.
SYNONYMS = {"GAP-07": ("connection pooling", "pool de conexiones", "dbproxy")}


def _stem(word: str) -> str:
    """Raíz mínima para igualar singular y plural: 'tokens' y 'token', 'migraciones' y 'migracion'."""
    if len(word) > 5 and word.endswith("es"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s"):
        return word[:-1]
    return word


def _words(text: str) -> list:
    """Palabras de un texto, sin acentos ni mayúsculas y con raíz mínima: 'fail-open' -> ['fail', 'open']."""
    return [_stem(word) for word in re.findall(r"[a-z0-9]+", _fold(text))]


def _gap_indicators(gaps: dict) -> dict:
    """Términos indicadores de cada brecha: las palabras de su título en la matriz que ningún otro título
    comparte (así "de", "y", "API", "seguridad", "datos" y "serverless" no cuentan) y que no son genéricas."""
    title_words = {gap_id: set(_words(gap["title"])) for gap_id, gap in gaps.items()}
    generic = {_stem(word) for word in GENERIC_WORDS}
    return {
        gap_id: {w for w in words if w not in generic and sum(w in other for other in title_words.values()) == 1}
        for gap_id, words in title_words.items()
    }


def _indicated_gaps(line: str, indicators: dict) -> set:
    """Brechas con algún indicador en la línea: una palabra de su título o uno de los `SYNONYMS`."""
    folded = _fold(line)
    line_words = set(_words(line))
    hits = {gap_id for gap_id, words in indicators.items() if words & line_words}
    for gap_id, phrases in SYNONYMS.items():
        if any(re.search(rf"\b{re.escape(phrase)}\b", folded) for phrase in phrases):
            hits.add(gap_id)
    return hits


def _unknown_gap_ids(line: str, gaps: dict) -> list:
    """Existencia: los `GAP-NN` citados en la línea que no figuran en la matriz."""
    return sorted(set(GAP_CITATION.findall(line)) - set(gaps))


def _contradicts_matrix(line: str, gaps: dict, indicators: dict) -> bool:
    """No contradicción. Regla, determinista y de una sola línea: la línea contradice la matriz cuando cita
    alguna brecha de la matriz, contiene indicadores de OTRA brecha (que no cita) y ninguno de las citadas.
    Una línea que cita varias brechas se evalúa en conjunto: «GAP-04, GAP-06 y GAP-07 quedan parcial» con
    Redis y ElastiCache no contradice, porque sus indicadores pertenecen a brechas citadas. Del mismo modo,
    la línea que explica la corrección histórica («el connection pooling (RDS Proxy) es GAP-07; el Validador
    anterior lo llamaba GAP-01») cita la brecha correcta junto a su tema y no necesita exclusión."""
    cited = set(GAP_CITATION.findall(line)) & set(gaps)
    if not cited:
        return False
    hits = _indicated_gaps(line, indicators)
    return bool(hits - cited) and not hits & cited


def _gap_inventory() -> list:
    files = []
    for skill in sorted(p for p in (REPO / "skills").glob("skill-0[1-5]-*") if p.is_dir()):
        files += [skill / name for name in GAP_DOC_NAMES if (skill / name).is_file()]
        files += sorted((skill / "scripts").glob("*.py"))
        files += sorted((skill / "templates").glob("*.reference.*"))
    return files + sorted((REPO / "experiment" / "scripts").glob("*.py"))


def _cited_lines() -> list:
    """Líneas del inventario que citan una brecha: (ruta relativa, número de línea, texto)."""
    found = []
    for path in _gap_inventory():
        relative = path.relative_to(REPO).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if GAP_CITATION.search(line):
                found.append((relative, number, line))
    return found


@pytest.fixture(scope="module")
def cited_lines() -> list:
    return _cited_lines()


@pytest.fixture(scope="module")
def indicators(gaps) -> dict:
    return _gap_indicators(gaps)


def test_gap_inventory_has_the_skill_docs_the_skill_scripts_and_the_meter_scripts(cited_lines):
    files = {path.relative_to(REPO).as_posix() for path in _gap_inventory()}
    for folder in sorted(SKILL_FOLDERS):
        assert f"skills/{folder}/SKILL.md" in files, folder
        assert f"skills/{folder}/README.md" in files, folder
        assert any(f.startswith(f"skills/{folder}/scripts/") and f.endswith(".py") for f in files), folder
    assert not any("/tests/" in f for f in files)
    assert "experiment/scripts/analyze_results.py" in files
    assert len(cited_lines) >= 50, "el inventario debería citar decenas de brechas; revisar los patrones de archivo"


def test_gap_indicators_come_from_the_matrix_titles(indicators):
    assert set(indicators) == set(GAP_IDS)
    assert all(indicators[gap_id] for gap_id in GAP_IDS), "cada brecha necesita al menos un indicador"
    everything = set().union(*indicators.values())
    assert not everything & set(_words("de y con api seguridad datos serverless if elif local tests"))
    assert set(_words("routing manual")) <= indicators["GAP-01"]
    assert set(_words("RDS Redis")) <= indicators["GAP-07"]
    assert set(_words("CORS Gateway")) <= indicators["GAP-08"]


def test_every_gap_id_cited_in_docs_and_scripts_exists_in_the_matrix(cited_lines, gaps):
    unknown = [f"{path}:{number}: {', '.join(_unknown_gap_ids(line, gaps))}"
               for path, number, line in cited_lines if _unknown_gap_ids(line, gaps)]
    assert not unknown, "identificadores que no están en docs/MATRIZ_BRECHAS.json:\n" + "\n".join(unknown)


def test_no_gap_citation_is_contradicted_by_its_line(cited_lines, gaps, indicators):
    contradictions = []
    for path, number, line in cited_lines:
        if _contradicts_matrix(line, gaps, indicators):
            cited = sorted(set(GAP_CITATION.findall(line)))
            others = sorted(_indicated_gaps(line, indicators) - set(cited))
            contradictions.append(f"{path}:{number}: cita {cited} pero la línea trata de {others}: {line.strip()[:110]}")
    assert not contradictions, "citas que contradicen docs/MATRIZ_BRECHAS.json (P-7):\n" + "\n".join(contradictions)


@pytest.mark.parametrize("line", [
    "GAP-07 (infraestructura stateful: RDS y Redis; el connection pooling es RDS Proxy)",
    "GAP-01 (routing manual): un método por endpoint en el API",
    "GAP-04, GAP-06 y GAP-07 quedan `parcial`: no genera Redis ni ElastiCache ni reescribe las consultas",
    "El connection pooling (RDS Proxy) es GAP-07. El Validador anterior lo llamaba GAP-01.",
    "**GAP ID:** GAP-02",
])
def test_gap_citation_checks_accept_a_correct_citation(line, gaps, indicators):
    assert not _unknown_gap_ids(line, gaps)
    assert not _contradicts_matrix(line, gaps, indicators)


@pytest.mark.parametrize("line", [
    "GAP-01 connection pooling",
    '"GAP-01": False,  # RDS Proxy',
    "GAP-07 routing manual",
    "GAP-12 y las migraciones de base de datos",
])
def test_gap_citation_checks_detect_a_contradicted_citation(line, gaps, indicators):
    assert _contradicts_matrix(line, gaps, indicators)


def test_gap_citation_checks_detect_an_id_missing_from_the_matrix(gaps):
    assert _unknown_gap_ids("GAP-99: connection pooling", gaps) == ["GAP-99"]
    assert _unknown_gap_ids("GAP-1 y GAP-015", gaps) == ["GAP-015", "GAP-1"]
    assert _unknown_gap_ids("GAP-14", gaps) == []
