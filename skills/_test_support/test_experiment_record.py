"""
Registro de los datos del experimento preliminar y de las reglas de medición fijadas antes de medir
(tarea 2.8; R19.5 a R19.7, R19.15, R20.5, R20.10, R20.16 a R20.18, R21.9, R22.10, R22.17 a R22.21, R23.6).

`experiment/EXPERIMENT_DESIGN.md` conserva sus secciones 1 a 11 y añade cinco secciones con encabezado
exacto. Esta prueba comprueba que existen y que dicen lo que los requisitos fijan:

  - Experimento preliminar y Baseline: prompt, fecha, versión de Kiro tal como consta (sin número),
    procedencia de las cifras de Claude, aclaración de la fila T1 y el 62 % sin pesos declarados.
  - Regla de MET-1: las ocho cifras, su rol y el hash del diff de las correcciones declaradas.
  - Reglas de MET-2: ruta y hash de `experiment/rubric.json`, factores, umbral de 14,7 días-persona.
  - Regla de MET-3: unidad, tope de 10 USD compartido y procedimiento del Baseline.
  - Métricas complementarias y pruebas inferenciales.

También comprueba `experiment/results/handler-corrections.json`: su diff, aplicado a `shared/db.py` del
Baseline, hace que compile; coincide con la corrección de `package_lambdas.py`; y su hash es el declarado.

La ESTRUCTURA y el contenido se comprueban siempre. Con `REQUIRE_USER_EVIDENCE=1` (puerta final) se exige
además que la sección preliminar no conserve ningún marcador `PENDIENTE`:

    $env:REQUIRE_USER_EVIDENCE="1"; python -m pytest skills/_test_support/test_experiment_record.py -q
"""
import ast
import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DESIGN = REPO / "experiment" / "EXPERIMENT_DESIGN.md"
CORRECTIONS = REPO / "experiment" / "results" / "handler-corrections.json"
RUBRIC = REPO / "experiment" / "rubric.json"
PACKAGE_LAMBDAS = REPO / "experiment" / "treatment-3" / "package_lambdas.py"

PENDING = "PENDIENTE"
REQUIRE_USER_EVIDENCE = os.environ.get("REQUIRE_USER_EVIDENCE") == "1"

H_PRELIMINARY = "Experimento preliminar y Baseline"
H_MET1 = "Regla de medición de MET-1 fijada antes de medir"
H_MET2 = "Reglas de medición fijadas antes de medir T3 (MET-2)"
H_MET3 = "Regla de medición de MET-3 fijada antes de medir"
H_COMPLEMENTARY = "Métricas complementarias y pruebas inferenciales"
HEADINGS = (H_PRELIMINARY, H_MET1, H_MET2, H_MET3, H_COMPLEMENTARY)

PROMPT_START = "me gustaria transformar la aplicacion a una arquitectura serverless"


# --- Lectura y análisis del documento ---------------------------------------------------------

def _norm(text):
    """Minúsculas, sin acentos, sin marcas de formato y con espacios colapsados."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("`", "").replace("*", "")
    return re.sub(r"\s+", " ", text).strip().lower()


def _read(path):
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _sections(text):
    """Secciones `## titulo` como [(titulo, cuerpo)]; los `##` dentro de bloques de código no cuentan."""
    found, title, body, in_fence = [], None, [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else re.match(r"^## (.+?)\s*$", line)
        if match:
            if title is not None:
                found.append((title, "\n".join(body)))
            title, body = match.group(1), []
        elif title is not None:
            body.append(line)
    if title is not None:
        found.append((title, "\n".join(body)))
    return found


def _body(text, heading):
    bodies = [body for title, body in _sections(text) if title == heading]
    assert len(bodies) == 1, f"debe haber exactamente una sección '## {heading}' y hay {len(bodies)}"
    return bodies[0]


def _fenced_blocks(body):
    blocks, current, in_fence = [], [], False
    for line in body.split("\n"):
        if line.lstrip().startswith("```"):
            if in_fence:
                blocks.append("\n".join(current))
                current = []
            in_fence = not in_fence
        elif in_fence:
            current.append(line)
    return blocks


def _table_rows(body):
    rows = []
    for line in body.split("\n"):
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            rows.append([c.strip().replace("`", "").replace("*", "") for c in stripped[1:-1].split("|")])
    return rows


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _missing(body, phrases):
    """Frases (normalizadas) que el cuerpo no contiene."""
    normalized = _norm(body)
    return [p for p in phrases if _norm(p) not in normalized]


def kiro_version_numbers(text):
    """Números de versión atribuidos a Kiro: 'Kiro 1.2', 'Kiro IDE v0.3.1' o 'versión 1.2.3 (de Kiro)'."""
    patterns = (
        r"Kiro(?:\s+IDE)?\s+v?\d+(?:\.\d+)+",
        r"versi[oó]n\s+(?:de\s+Kiro\s+)?v?\d+(?:\.\d+)+",
    )
    return [m.group(0) for p in patterns for m in re.finditer(p, text, flags=re.IGNORECASE)]


def pending_lines(body):
    """Líneas del cuerpo que conservan el marcador `PENDIENTE`."""
    return [line for line in body.split("\n") if PENDING in line]


def apply_unified_diff(original, diff):
    """Aplica un diff unificado de un solo archivo; falla si el contexto o las líneas quitadas no coinciden."""
    old = original.split("\n")
    out, pos = [], 0
    lines = diff.split("\n")
    i = 0
    while i < len(lines) and not lines[i].startswith("@@"):
        i += 1
    while i < len(lines):
        header = re.match(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@", lines[i])
        if header is None:
            if lines[i] == "" and i == len(lines) - 1:
                break
            raise ValueError(f"se esperaba una cabecera de bloque y hay {lines[i]!r}")
        start = int(header.group(1)) - 1
        out.extend(old[pos:start])
        pos = start
        i += 1
        while i < len(lines) and not lines[i].startswith("@@"):
            tag, content = lines[i][:1], lines[i][1:]
            if tag == " ":
                if old[pos] != content:
                    raise ValueError(f"el contexto de la línea {pos + 1} no coincide: {old[pos]!r}")
                out.append(content)
                pos += 1
            elif tag == "-":
                if old[pos] != content:
                    raise ValueError(f"la línea quitada {pos + 1} no coincide: {old[pos]!r}")
                pos += 1
            elif tag == "+":
                out.append(content)
            elif not (lines[i] == "" and i == len(lines) - 1):
                raise ValueError(f"línea de diff no válida: {lines[i]!r}")
            i += 1
    out.extend(old[pos:])
    return "\n".join(out)


def _script_constants():
    """DB_BROKEN y DB_FIXED de package_lambdas.py, leídas por AST sin ejecutar el módulo."""
    tree = ast.parse(PACKAGE_LAMBDAS.read_text(encoding="utf-8"))
    values = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("DB_BROKEN", "DB_FIXED")
        ):
            values[node.targets[0].id] = ast.literal_eval(node.value)
    return values


DESIGN_TEXT = _read(DESIGN)


# --- Los cinco encabezados y el contenido previo ----------------------------------------------

def test_the_five_headings_exist_exactly_once():
    titles = [title for title, _ in _sections(DESIGN_TEXT)]
    for heading in HEADINGS:
        assert titles.count(heading) == 1, f"'## {heading}' debe existir exactamente una vez"


def test_the_previous_numbered_sections_are_kept():
    numbers = [int(m.group(1)) for m in re.finditer(r"^## (\d+)\. ", DESIGN_TEXT, flags=re.MULTILINE)]
    assert numbers == list(range(1, 12)), numbers


# --- Experimento preliminar y Baseline (R19.5, R19.6, R19.7, R19.15) ---------------------------

def test_kiro_data_has_prompt_date_output_and_version_as_recorded():
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    fields = {r[0]: r[1] for r in _table_rows(body) if len(r) == 2}
    assert fields.get("Fecha") == "2026-04-16"
    assert fields.get("Salida archivada (el Baseline)") == "monolith/serverless_taller/"
    # La versión consta tal como la fija R19.5, sin atribuir un número.
    assert fields.get("Versión de Kiro") == (
        "versión disponible en abril de 2026; número de versión no registrado "
        "(session.json no lo guarda)"
    )
    assert "número de versión no registrado (`session.json` no lo guarda)" in body
    assert kiro_version_numbers(body) == []

    blocks = [b for b in _fenced_blocks(body) if _norm(b).startswith(PROMPT_START)]
    assert len(blocks) == 1, "el prompt exacto debe estar en un bloque de código"
    recorded = re.search(r"SHA-256 del prompt[^`]*`([0-9a-f]{64})`", body)
    assert recorded, "falta el SHA-256 del prompt"
    assert recorded.group(1) == _sha256(blocks[0]), "el SHA-256 no corresponde al prompt registrado"


def test_the_preliminary_section_has_no_local_paths_or_emails():
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    assert not re.search(r"[A-Za-z]:\\|\\Users\\|/Users/|/home/", body)
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", body)


def test_claude_figures_are_cited_with_their_provenance():
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    assert not _missing(body, [
        "aproximadamente un 18 % de cobertura funcional",
        "4 de 29 funciones Lambda con código funcional",
        "78 gaps",
        "Ninguna se modifica",
        "Informe_Claude",
        "fechado 2026-04-16",
        "conservado fuera del repositorio",
        "Claude Sonnet 4.6",
        "dato declarado por el investigador, sin confirmación en archivo",
        'solo dice "Claude (Anthropic)"',
        "13,8 % (4 de 29 endpoints con código)",
        "aproximadamente 15-20 % de lo necesario para un despliegue funcional",
        "78 gaps documentados",
        "18 brechas",
        "enumera 22",
        "cubre solo las 18 de la versión en Word",
    ])


def test_equivalence_table_is_linked_and_the_linked_files_exist():
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    assert "experiment/claude_gap_equivalences.json" in body
    for link in re.findall(r"\]\(([^)]+)\)", body):
        assert (DESIGN.parent / link).is_file(), f"el enlace {link} no existe"


def test_t1_row_clarification_and_the_decision_not_to_rerun():
    assert "| **T1: Claude Baseline** | Claude 3.5 Sonnet sin contexto especializado |" in DESIGN_TEXT
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    assert not _missing(body, [
        "T1 y T2 no se re-ejecutan",
        "los modelos actuales no serían comparables",
        "la fila T1: Claude Baseline",
        "Claude 3.5 Sonnet sin contexto especializado",
        "con Claude API y prompt manual",
        "describe un T1 formal que no se ejecutó",
        "una sesión de chat con Claude Sonnet 4.6",
        "formalizar y documentar ese experimento, no repetirlo",
    ])


def test_the_repository_content_is_declared():
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    assert not _missing(body, [
        "solo conserva la documentación de los Skills y lo necesario para evaluarlos",
        "Prueba-monolito/",
        "la exportación de la sesión de Kiro",
        "el historial reconstruido",
        "el PDF del chat",
    ])


def test_the_62_percent_is_described_as_gap_analysis_presents_it():
    body = _body(DESIGN_TEXT, H_PRELIMINARY)
    assert not _missing(body, [
        "GAP_ANALYSIS.md, sec. 6",
        "Promedio ponderado: ~62% de automatización",
        "estimación de Kiro por capas; los pesos no se declaran en el documento",
        "Tampoco es una proporción de endpoints",
        "La cifra no se modifica",
        "36,75 días-persona",
        "37 a 40",
        "el rango de 37 a 40 del anteproyecto no se modifica",
    ])
    # No se afirma que el 62 % sea reproducible ni una proporción de endpoints.
    assert "es reproducible" not in _norm(body)
    assert not re.search(r"(?<!tampoco )es una proporcion de endpoints", _norm(body))


def test_user_evidence_is_complete_when_required():
    """Puerta final: con REQUIRE_USER_EVIDENCE=1 la sección preliminar no conserva ningún `PENDIENTE`."""
    pending = pending_lines(_body(DESIGN_TEXT, H_PRELIMINARY))
    if REQUIRE_USER_EVIDENCE:
        assert not pending, f"faltan datos que solo el investigador puede aportar (R19.5): {pending[:3]}"


T3_PROMPT = REPO / "experiment" / "treatment-3" / "session-workspace" / "T3_PROMPT.md"


def test_t3_prompt_is_the_recorded_baseline_prompt_when_the_workspace_exists():
    """Tarea 21.1: el prompt de T3 es el del Baseline (mismo SHA-256 registrado) y no conserva `PENDIENTE`.

    El espacio de trabajo lo crea `experiment/scripts/prepare_t3_workspace.py` y no se versiona; si no existe, la prueba
    solo falla con `REQUIRE_USER_EVIDENCE=1` (puerta final: la sesion T3 no puede hacerse sin el prompt).
    """
    if not T3_PROMPT.is_file():
        assert not REQUIRE_USER_EVIDENCE, "falta experiment/treatment-3/session-workspace/T3_PROMPT.md: ejecuta prepare_t3_workspace.py"
        return
    text = T3_PROMPT.read_text(encoding="utf-8")
    assert text.strip() and PENDING not in text
    recorded = re.search(r"SHA-256 del prompt[^`]*`([0-9a-f]{64})`", _body(DESIGN_TEXT, H_PRELIMINARY))
    assert recorded and _sha256(text) == recorded.group(1), "T3_PROMPT.md no es el prompt que recibio el Baseline"

# --- Regla de MET-1 (R20.5, R20.10, R20.16, R20.17, R20.18) -----------------------------------

def test_met1_rule_lists_the_eight_figures_with_their_roles():
    body = _body(DESIGN_TEXT, H_MET1)
    rows = [r for r in _table_rows(body) if len(r) == 6 and r[0].isdigit()]
    assert [r[0] for r in rows] == [str(n) for n in range(1, 9)]
    combos = {(r[1], r[2], r[3]) for r in rows}
    assert combos == {
        (t, e, v)
        for t in ("T3", "Baseline")
        for e in ("Entorno_Entregado", "Entorno_Común")
        for v in ("as_delivered", "with_declared_corrections")
    }
    assert rows[0][1:4] == ["T3", "Entorno_Entregado", "with_declared_corrections"]
    assert rows[0][5] == "Principal"
    assert rows[1][1:4] == ["Baseline", "Entorno_Entregado", "with_declared_corrections"]
    assert rows[1][5] == "Comparable"
    assert {r[5] for r in rows[2:]} == {"Control"}


def test_met1_rule_fixes_threshold_conditions_and_the_declared_corrections():
    body = _body(DESIGN_TEXT, H_MET1)
    assert not _missing(body, [
        "ocho cifras",
        "una sola tabla",
        "al menos 25 de 29",
        "solo sobre la cifra principal",
        "el Baseline recibe una base sin tablas ni datos",
        "la misma versión del Monolito_Referencia (verificada por hash)",
        "la misma imagen de PostgreSQL_Prueba",
        "los mismos casos de prueba por endpoint",
        "únicamente por el esquema y los datos de cada Entorno",
        "No se ajusta el esquema ni el handler más allá de experiment/results/handler-corrections.json",
        "baseline_reused",
        "no medido",
    ])
    record = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    assert record["diff_sha256"] in body, "la regla debe citar el SHA-256 del diff de las correcciones"


# --- Reglas de MET-2 (R21.9) ------------------------------------------------------------------

def test_met2_rules_record_the_rubric_path_hash_and_thresholds():
    body = _body(DESIGN_TEXT, H_MET2)
    assert "experiment/rubric.json" in body
    hashes = re.findall(r"\b[0-9a-f]{64}\b", body)
    rubric_lf = hashlib.sha256(RUBRIC.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert hashes == [rubric_lf], "el SHA-256 de la Rúbrica (con LF) no es el registrado en la sección"

    assert not _missing(body, [
        "cerrada 0, parcial 0,5 y sin_automatizar 1",
        "Cifra_Principal",
        "Cota",
        "36,75",
        "14,7 días-persona",
        "solo sobre la Cifra_Principal",
        "no declara cumplido el umbral",
        "prueba automatizada en verde",
        "no depende de código reutilizado del Baseline",
        "GAP-03",
        "GAP-14",
        "como máximo a parcial",
        "de 37 a 40",
    ])
    rubric = json.loads(RUBRIC.read_text(encoding="utf-8"))
    threshold = rubric["baseline_total"] * (1 - rubric["threshold_reduction_percent"] / 100)
    assert round(threshold, 2) == 14.7


# --- Regla de MET-3 (R22.10, R22.17 a R22.21) -------------------------------------------------

def test_met3_rule_fixes_the_counting_unit_cost_cap_and_cleanup():
    body = _body(DESIGN_TEXT, H_MET3)
    assert not _missing(body, [
        "sam deploy",
        "cfn-lint y sam validate",
        "no sustituyen a MET-3",
        "recurso lógico tal como lo ve CloudFormation después de la transformación SAM",
        "Recurso no creado = no desplegado",
        "una sola pasada",
        "sin editar ningún archivo generado",
        "con solo los parámetros que declaran las plantillas",
        "se anota aparte",
        "sensibilidad",
        "imagen de contenedor propia",
        "con y sin ella",
        "123677442970",
        "us-east-1",
        "El tope es de 10 USD",
        "lo comparten el despliegue de T3 y el intento sobre el Baseline",
        "cleanup_infrastructure.ps1",
        "el mismo día",
    ])


def test_met3_baseline_procedure_and_threshold_scope():
    body = _body(DESIGN_TEXT, H_MET3)
    assert not _missing(body, [
        "serverless package",
        "sin modificar",
        "Tiempo acotado de 4 horas de trabajo",
        "no aplicable",
        "nunca 0 %",
        "el motivo exacto y la evidencia del intento (comando, salida y fecha)",
        "kiro-migration-baseline",
        "solo al escenario con Skills (T3)",
        "serverless.yml",
        "Plantilla_SAM",
        "Serverless Framework 3",
        "más de 80 %",
    ])


# --- Métricas complementarias y pruebas inferenciales (R23.6) ---------------------------------

def test_complementary_metrics_and_inferential_tests_are_declared():
    body = _body(DESIGN_TEXT, H_COMPLEMENTARY)
    assert not _missing(body, [
        "tiempo de desarrollo",
        "intervenciones manuales",
        "anti-patrones detectados",
        "páginas de documentación",
        "métricas complementarias",
        "No son criterios de cumplimiento del anteproyecto",
        "ANOVA",
        "Wilcoxon",
        "d de Cohen",
        "no aplican",
        "una sola ejecución por tratamiento",
    ])


# --- handler-corrections.json (R20.5, R20.16) -------------------------------------------------

def test_handler_corrections_record_has_its_fields_and_a_matching_hash():
    record = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    assert {"version", "target", "description", "diff", "diff_sha256"} <= set(record)
    assert record["target"] == "monolith/serverless_taller/shared/db.py"
    assert record["description"].strip()
    assert record["diff"].startswith(f"--- a/{record['target']}\n+++ b/{record['target']}\n")
    assert record["diff_sha256"] == _sha256(record["diff"])


def test_the_declared_correction_makes_shared_db_compile():
    record = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    original = _read(REPO / record["target"])
    with pytest.raises(SyntaxError):
        ast.parse(original)  # H-1: tal como se entregó, shared/db.py no compila
    corrected = apply_unified_diff(original, record["diff"])
    ast.parse(corrected)
    assert corrected != original


def test_the_declared_correction_is_the_one_package_lambdas_applies():
    record = json.loads(CORRECTIONS.read_text(encoding="utf-8"))
    original = _read(REPO / record["target"])
    constants = _script_constants()
    assert set(constants) == {"DB_BROKEN", "DB_FIXED"}
    assert constants["DB_BROKEN"] in original
    assert apply_unified_diff(original, record["diff"]) == original.replace(
        constants["DB_BROKEN"], constants["DB_FIXED"]
    )


# --- Comprobación de los verificadores con datos sintéticos -----------------------------------

def test_version_check_rejects_a_number_attributed_to_kiro_and_accepts_the_recorded_text():
    recorded = (
        "versión disponible en abril de 2026; número de versión no registrado "
        "(`session.json` no lo guarda); Claude Sonnet 4.6"
    )
    assert kiro_version_numbers(recorded) == []
    assert kiro_version_numbers("Kiro 0.2.13") != []
    assert kiro_version_numbers("Kiro IDE v1.4") != []
    assert kiro_version_numbers("versión 1.2.3 de Kiro") != []


def test_pending_check_detects_the_marker():
    assert pending_lines("| Fecha | PENDIENTE (acción del usuario) |\n| Ruta | `x` |") == [
        "| Fecha | PENDIENTE (acción del usuario) |"
    ]
    assert pending_lines("| Fecha | 2026-04-16 |") == []


def test_diff_applier_rejects_a_diff_whose_context_does_not_match():
    diff = "--- a/f\n+++ b/f\n@@ -1,2 +1,2 @@\n uno\n-dos\n+tres\n"
    assert apply_unified_diff("uno\ndos\n", diff) == "uno\ntres\n"
    with pytest.raises(ValueError):
        apply_unified_diff("otro\ndos\n", diff)
    with pytest.raises(ValueError):
        apply_unified_diff("uno\ncuatro\n", diff)
