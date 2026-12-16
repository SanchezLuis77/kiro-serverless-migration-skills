"""
test_s04_strategy_module.py: pruebas unitarias del módulo `strategy_evaluation.py` (C04.1), tarea 13.10.

A diferencia de `test_s04_strategy_evaluation.py` (que ejecuta el generador como subproceso y depende de la
integración de la tarea 13.12), estas pruebas importan el módulo y comprueban `StrategyEvaluator` directamente:
la tabla de datos `STRATEGIES`, la recomendación por endpoint (R13.3), las estrategias sin IaC (R13.4) y las
reglas del código (solo biblioteca estándar, salida determinista, UTF-8 sin BOM con LF, sin rutas locales).

Uso:
    python -m pytest skills/skill-04-uploads/scripts/tests/test_s04_strategy_module.py -q
"""
import ast
import getpass
import re
import sys

import pytest

import strategy_evaluation as se
from s04_support import SCRIPTS_DIR

# Las cuatro estrategias que Luis confirmó en la decisión P-10 (R13.1).
P10_NAMES = [
    "POST prefirmado a S3",
    "Carga a través de API Gateway y Lambda",
    "Sistema de archivos EFS",
    "Distribución con CloudFront",
]

# Endpoint con el formato que devuelve `ManifestLoader.extract_upload_endpoints`.
UPLOAD = {
    "endpoint_id": "transacciones.subir_adjunto", "method": "POST",
    "path": "/api/transacciones/{orden_id}/adjunto", "module": "transacciones", "has_antipattern": True,
}
BY_PATH = {
    "endpoint_id": "clientes.subir_foto", "method": "POST", "path": "/api/clientes/{id}/upload",
    "module": "clientes", "has_antipattern": False,
}
MANIFEST = {"modules": [{"name": "transacciones", "endpoints": [{
    "id": "transacciones.subir_adjunto", "method": "POST", "path": "/api/transacciones/{orden_id}/adjunto",
    "auth_required": True,
    "anti_patterns": [{"code": "AP-local-filesystem", "location": "función 'subir_adjunto()'"}],
}]}]}
DEFAULT_EXTENSIONS = "pdf,png,jpg,jpeg,docx,xlsx"


def evaluator(endpoints=(UPLOAD,), max_mb=16, extensions=DEFAULT_EXTENSIONS, manifest=MANIFEST):
    return se.StrategyEvaluator(list(endpoints), max_mb, extensions, manifest=manifest)


# ---------------------------------------------------------------------------
# R13.1 y R13.2: la tabla de datos STRATEGIES
# ---------------------------------------------------------------------------

def test_strategies_are_the_four_confirmed_in_p10():
    """**Validates: Requirements 13.1**"""
    assert [s.name for s in se.STRATEGIES] == P10_NAMES
    assert se.StrategyEvaluator.STRATEGIES is se.STRATEGIES


def test_every_strategy_has_a_non_empty_text_cell_for_each_of_the_six_dimensions():
    """**Validates: Requirements 13.2**"""
    assert [label for _, label in se.DIMENSIONS] == [
        "Límite de tamaño de carga", "Costo", "Latencia", "Cambio de contrato para el cliente",
        "Seguridad", "Complejidad operativa",
    ]
    for strategy in se.STRATEGIES:
        for key, label in se.DIMENSIONS:
            cell = strategy.cells.get(key)
            assert isinstance(cell, str) and cell.strip(" *"), f"{strategy.name}: celda vacía en «{label}»"


def test_every_source_is_cited_and_every_citation_has_a_source_with_url_and_date():
    """**Validates: Requirements 13.2**"""
    defined = {source.id for source in se.SOURCES}
    cited = {ref for strategy in se.STRATEGIES for cell in strategy.cells.values()
             for ref in re.findall(r"\[(F\d+)\]", cell)}
    assert cited == defined
    for source in se.SOURCES:
        assert source.url.startswith("https://") and "amazon.com" in source.url
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", source.consulted_on)
        assert source.subject.strip() and source.value.strip()


def test_cost_cells_carry_no_dollar_amount_because_no_price_could_be_confirmed():
    """Decisión 5 y regla de cifras: sin un importe confirmado, el costo se describe como modelo de cobro."""
    for strategy in se.STRATEGIES:
        assert not re.search(r"\$|usd|dólar", strategy.cells["cost"], re.IGNORECASE), strategy.name


# ---------------------------------------------------------------------------
# R13.3: recomendación por endpoint y justificación con un dato del manifiesto o de las opciones
# ---------------------------------------------------------------------------

def test_default_size_discards_the_api_gateway_and_lambda_upload_and_recommends_the_presigned_post():
    """**Validates: Requirements 13.3**"""
    ev = evaluator()
    verdicts = {v.strategy.key: v for v in ev.verdicts()}
    assert verdicts[se.API_GATEWAY_LAMBDA].status == se.DISCARDED
    assert "6 MB" in verdicts[se.API_GATEWAY_LAMBDA].reason and "10 MB" in verdicts[se.API_GATEWAY_LAMBDA].reason
    (recommendation,) = ev.recommend()
    assert recommendation.endpoint_id == "transacciones.subir_adjunto"
    assert recommendation.strategy.key == se.S3_PRESIGNED_POST
    text = " ".join(recommendation.justification)
    assert "AP-local-filesystem" in text and "función 'subir_adjunto()'" in text
    assert "--max-file-size 16" in text and "6 MB" in text and "10 MB" in text
    assert "pdf" in text and "--allowed-extensions" in text


@pytest.mark.parametrize("max_mb, expected_status", [
    (5, se.VIABLE), (6, se.VIABLE), (7, se.DISCARDED), (10, se.DISCARDED), (16, se.DISCARDED),
])
def test_api_gateway_and_lambda_is_discarded_only_above_the_lambda_synchronous_payload(max_mb, expected_status):
    """**Validates: Requirements 13.3**"""
    verdicts = {v.strategy.key: v for v in evaluator(max_mb=max_mb).verdicts()}
    assert verdicts[se.API_GATEWAY_LAMBDA].status == expected_status
    assert verdicts[se.EFS].status == (se.DISCARDED if max_mb > 6 else se.VIABLE)
    assert verdicts[se.CLOUDFRONT].status == se.COMPLEMENT


def test_between_6_and_10_mb_the_reason_names_lambda_and_that_api_gateway_alone_would_admit_it():
    reason = {v.strategy.key: v for v in evaluator(max_mb=8).verdicts()}[se.API_GATEWAY_LAMBDA].reason
    assert "6 MB" in reason and "10 MB" in reason and "rige el menor" in reason


def test_a_size_above_a_single_s3_request_recommends_the_post_with_a_reservation():
    ev = evaluator(max_mb=6 * 1024)
    verdict = {v.strategy.key: v for v in ev.verdicts()}[se.S3_PRESIGNED_POST]
    assert verdict.status == se.RECOMMENDED_WITH_RESERVATIONS and "multiparte" in verdict.reason
    assert ev.recommend()[0].strategy.key == se.S3_PRESIGNED_POST


def test_an_endpoint_found_only_by_path_is_justified_and_declares_the_secondary_detection():
    (recommendation,) = evaluator(endpoints=(BY_PATH,), manifest=None).recommend()
    text = " ".join(recommendation.justification)
    assert "detección secundaria" in text and "AP-local-filesystem" in text
    assert "--max-file-size 16" in text


def test_the_document_lists_each_endpoint_in_a_stable_order_whatever_the_input_order():
    first = evaluator(endpoints=(UPLOAD, BY_PATH)).render()
    second = evaluator(endpoints=(BY_PATH, UPLOAD)).render()
    assert first == second
    assert first.index("clientes.subir_foto") < first.index("transacciones.subir_adjunto")


# ---------------------------------------------------------------------------
# R13.4: IaC solo de la estrategia seleccionada
# ---------------------------------------------------------------------------

def test_only_the_presigned_post_has_generated_iac_and_the_other_three_are_listed_without_it():
    """**Validates: Requirements 13.4**"""
    ev = evaluator()
    assert ev.iac_strategy.key == se.S3_PRESIGNED_POST
    assert [s.name for s in ev.strategies_without_iac()] == P10_NAMES[1:]
    text = ev.render()
    section = text.split("## 4.")[1].split("## 5.")[0]
    for name in P10_NAMES[1:]:
        assert name in section
    assert "sin IaC" in section.lower() or "sin iac" in section.lower()


# ---------------------------------------------------------------------------
# Estructura del documento (design.md, «Skill 04, contrato»)
# ---------------------------------------------------------------------------

def test_document_has_the_six_sections_of_the_design_in_order_and_the_review_warning():
    text = evaluator().render()
    headings = re.findall(r"^## (\d)\. (.+)$", text, re.MULTILINE)
    assert [number for number, _ in headings] == ["1", "2", "3", "4", "5", "6"]
    titles = [title.lower() for _, title in headings]
    assert titles[0].startswith("endpoints detectados y parámetros usados")
    assert titles[4] == "fuentes y fecha de las cifras"
    assert titles[5] == "advertencia de revisión profesional"
    assert text.lower().count("fuentes y fecha de las cifras") == 1   # una sola mención: el encabezado de la sección 5
    assert se.PROFESSIONAL_REVIEW_WARNING in text and se.PROPRIETARY_DEPENDENCY_NOTE in text


def test_every_figure_marker_in_the_document_resolves_to_a_row_of_the_sources_table():
    text = evaluator().render()
    section = text.split("## 5.")[1].split("## 6.")[0]
    cited = set(re.findall(r"\[(F\d+)\]", text.split("## 5.")[0]))
    listed = set(re.findall(r"^\| (F\d+) \|", section, re.MULTILINE))
    assert cited and cited <= listed
    assert all("2026" in line for line in section.splitlines() if re.match(r"^\| F\d+ \|", line))


def test_the_warning_constants_are_the_canonical_texts_of_the_policy():
    from _test_support import policy
    assert se.PROFESSIONAL_REVIEW_WARNING == policy.PROFESSIONAL_REVIEW_WARNING
    assert se.PROPRIETARY_DEPENDENCY_NOTE == policy.PROPRIETARY_DEPENDENCY_NOTE


def test_untrusted_manifest_values_cannot_break_a_table_row():
    hostile = dict(UPLOAD, endpoint_id="a|b\nc", path="/x|y`z", module="m|n")
    text = evaluator(endpoints=(hostile,), manifest=None).render()
    rows = [line for line in text.split("## 1.")[1].split("## 2.")[0].splitlines() if line.startswith("|")]
    widths = {len(re.findall(r"(?<!\\)\|", row)) for row in rows}
    assert len(rows) >= 2 and len(widths) == 1, rows      # cada fila conserva el número de columnas del encabezado


# ---------------------------------------------------------------------------
# Reglas del código: determinismo, escritura, privacidad, biblioteca estándar
# ---------------------------------------------------------------------------

def test_same_manifest_and_options_give_the_same_document():
    assert evaluator().render() == evaluator().render()


def test_the_document_is_written_as_utf8_without_bom_and_with_lf_only(tmp_path):
    path = evaluator().write(tmp_path / "out")
    raw = path.read_bytes()
    assert path.name == se.EVALUATION_FILENAME == "STORAGE_STRATEGY_EVALUATION.md"
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and raw.endswith(b"\n")
    assert raw.decode("utf-8") == evaluator().render()


def test_the_document_has_no_local_paths_account_ids_or_personal_data():
    text = evaluator().render()
    assert not re.search(r"[A-Za-z]:\\|/home/|/Users/|Desktop", text)
    # Ni el nombre de usuario de quien ejecuta la prueba (sin fijar ningún nombre en el repositorio).
    assert not re.search(rf"\b{re.escape(getpass.getuser())}\b", text, re.IGNORECASE)
    assert not re.search(r"(?<![0-9A-Za-z])\d{12}(?![0-9A-Za-z])", text)
    assert not re.search(r"^Fecha de generaci", text, re.MULTILINE)      # el módulo no escribe la fecha del reloj


def test_the_module_uses_only_the_standard_library_and_never_the_network():
    source = (SCRIPTS_DIR / "strategy_evaluation.py").read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            imported.add((node.module or "").split(".")[0])
    if hasattr(sys, "stdlib_module_names"):                  # Python 3.10 o posterior
        assert imported <= set(sys.stdlib_module_names), imported - set(sys.stdlib_module_names)
    assert not imported & {"socket", "urllib", "http", "ssl", "requests", "boto3", "botocore", "subprocess", "yaml"}


@pytest.mark.parametrize("endpoints, max_mb, extensions", [
    ([], 16, DEFAULT_EXTENSIONS),
    ([UPLOAD], 0, DEFAULT_EXTENSIONS),
    ([UPLOAD], -3, DEFAULT_EXTENSIONS),
    ([UPLOAD], 16, " , ,"),
])
def test_invalid_inputs_are_rejected_with_a_clear_error(endpoints, max_mb, extensions):
    with pytest.raises(ValueError):
        se.StrategyEvaluator(endpoints, max_mb, extensions)


def test_extensions_are_normalised_like_the_generator_does():
    text = evaluator(extensions=" PDF, .png ,,JPG,pdf").render()
    assert "`pdf`, `png`, `jpg`" in text and "`PDF`" not in text
