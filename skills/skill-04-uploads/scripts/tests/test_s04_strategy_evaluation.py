"""
test_s04_strategy_evaluation.py: evaluación de estrategias de almacenamiento del Skill 04
(`STORAGE_STRATEGY_EVALUATION.md`), tarea 13.2 (rojo).

Hoy el generador (`generate_uploads.py`) no escribe `STORAGE_STRATEGY_EVALUATION.md` ni tiene
`scripts/strategy_evaluation.py`: siempre emite el mismo POST prefirmado a S3 sin comparar
estrategias. Estas pruebas fijan, con el generador como subproceso sobre el Manifiesto_Referencia
versionado (`monolith/migration-manifest.json`), lo que R13.1 a R13.5 exigen del documento de
evaluación. Las implementan las tareas 13.10 (`StrategyEvaluator`) y 13.12 (`OutputWriter` y `main`).

Decisiones aplicadas (ver `docs/ITERACION_SKILL_04.md`, «Hallazgos sin fila»):
  1. La heurística de detección por ruta (`adjunto`, `upload`, `archivo`, `file`, `attach` en un
     `POST`) se conserva como detección secundaria; no se toca aquí. R13.5 (código 2 y mensaje de
     que no hay subida de archivos a disco) aplica solo cuando el Manifiesto no tiene NINGUNA
     detección, ni por `AP-local-filesystem` ni por ruta: la prueba de R13.5 de este archivo usa un
     Manifiesto sin ninguna de las dos.
  5. Las guías no llevan suma de costos en dólares; el documento de evaluación sí cita fuente y
     fecha de cada cifra en la sección «Fuentes y fecha de las cifras» (estructura fija de
     `design.md`, «Skill 04 — Migrador de uploads»). Ninguna cifra de costo debe quedar sin fuente.

La propiedad opcional de la tarea 13.3 (generadores Hypothesis sobre `--max-file-size` y
`--allowed-extensions`) NO se incluye en este archivo: es opcional (marca `[ ]*` en `tasks.md`) y
queda pendiente de una tarea aparte. Los ejemplos requeridos de R13.2 y R13.3 sí están aquí.

Uso:
    python -m pytest skills/skill-04-uploads/scripts/tests/test_s04_strategy_evaluation.py -q
"""
import json
import re
import unicodedata
from pathlib import Path

import pytest

import generate_uploads as gu
from s04_support import run_generator

EVALUATION_FILE = "STORAGE_STRATEGY_EVALUATION.md"

# Las cuatro estrategias que Luis confirmó en la decisión P-10 (requirements.md R13.1).
STRATEGIES = [
    "POST prefirmado a S3",
    "carga a través de API Gateway y Lambda",
    "EFS",
    "CloudFront",
]

# Las seis dimensiones de comparación que R13.2 exige sin celdas vacías.
DIMENSIONS = [
    "límite de tamaño de carga",
    "costo",
    "latencia",
    "cambio de contrato para el cliente",
    "seguridad",
    "complejidad operativa",
]


# ---------------------------------------------------------------------------
# Ayudantes
# ---------------------------------------------------------------------------

def _norm(text: str) -> str:
    """Minúsculas, sin acentos y con espacios colapsados (para comparar encabezados de tabla)."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


def _markdown_tables(text: str):
    """Tablas markdown como (encabezado, filas); descarta la fila separadora `|---|---|`."""
    blocks, block = [], []
    for line in text.splitlines() + [""]:
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1:
            block.append([cell.strip() for cell in stripped[1:-1].split("|")])
        elif block:
            blocks.append(block)
            block = []
    return [
        (b[0], [row for row in b[1:] if not all(re.fullmatch(r":?-{3,}:?", c) for c in row)])
        for b in blocks if b
    ]


def read_evaluation(generated: Path) -> str:
    """Contenido de `STORAGE_STRATEGY_EVALUATION.md`, o un fallo claro si el Skill no lo generó."""
    path = generated / EVALUATION_FILE
    assert path.exists(), (
        f"No se generó {EVALUATION_FILE} (R13.1): el Skill aún no implementa la evaluación de "
        f"estrategias de almacenamiento (StrategyEvaluator, tareas 13.10 y 13.12)."
    )
    return path.read_text(encoding="utf-8")


def strategy_table(text: str):
    """La tabla cuyo encabezado nombra las seis dimensiones de R13.2 (la tabla de comparación)."""
    for header, rows in _markdown_tables(text):
        normalized = [_norm(cell) for cell in header]
        if all(any(_norm(dim) in cell for cell in normalized) for dim in DIMENSIONS):
            return header, rows
    return None, []


def sources_section(text: str):
    """Texto de la sección «Fuentes y fecha de las cifras», o None si no existe."""
    lower = text.lower()
    marker = "fuentes y fecha de las cifras"
    if marker not in lower:
        return None
    start = lower.index(marker) + len(marker)
    rest = text[start:]
    next_heading = re.search(r"^#{1,6}\s+\S", rest, re.MULTILINE)
    return rest[: next_heading.start()] if next_heading else rest


@pytest.fixture(scope="module")
def detected_endpoints(manifest_path, manifest):
    """Endpoints de upload del Manifiesto_Referencia, con la misma lógica que usa el generador."""
    loader = gu.ManifestLoader(manifest_path)
    return loader.extract_upload_endpoints(manifest)


# ---------------------------------------------------------------------------
# R13.1: el documento se genera y compara las cuatro estrategias confirmadas en P-10
# ---------------------------------------------------------------------------

def test_evaluation_document_is_generated_for_the_reference_monolith(generated):
    """**Validates: Requirements 13.1**"""
    produced = {str(p.relative_to(generated)) for p in generated.rglob("*") if p.is_file()}
    assert EVALUATION_FILE in produced, (
        f"{EVALUATION_FILE} no está entre los archivos generados: {sorted(produced)}"
    )


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_evaluation_document_names_each_confirmed_strategy(generated, strategy):
    """**Validates: Requirements 13.1**"""
    text = read_evaluation(generated)
    assert strategy.lower() in text.lower(), (
        f"{EVALUATION_FILE} no menciona la estrategia confirmada en P-10: {strategy!r}"
    )


# ---------------------------------------------------------------------------
# R13.2: ninguna celda de las seis dimensiones está vacía; costos con fuente y fecha
# ---------------------------------------------------------------------------

def test_comparison_table_has_the_six_required_dimensions(generated):
    """**Validates: Requirements 13.2**"""
    text = read_evaluation(generated)
    header, rows = strategy_table(text)
    assert header is not None, (
        f"{EVALUATION_FILE} no tiene una tabla con las seis dimensiones exigidas por R13.2: "
        f"{', '.join(DIMENSIONS)}"
    )
    assert len(rows) >= len(STRATEGIES), (
        f"La tabla de comparación tiene {len(rows)} fila(s) de datos; se esperaba al menos una por "
        f"cada una de las {len(STRATEGIES)} estrategias confirmadas en P-10"
    )


def test_comparison_table_has_no_empty_cells(generated):
    """**Validates: Requirements 13.2**"""
    text = read_evaluation(generated)
    header, rows = strategy_table(text)
    assert header is not None, f"{EVALUATION_FILE} no tiene la tabla de comparación de estrategias"
    empty = [
        (fila, columna)
        for fila, row in enumerate(rows)
        for columna, cell in enumerate(row)
        if not cell.strip(" *")
    ]
    assert not empty, f"Celdas vacías (fila, columna, 0-indexado) en la tabla de comparación: {empty}"


def test_cost_figures_cite_a_source_and_a_date(generated):
    """
    Decisión 5 del investigador: el documento de evaluación cita fuente y fecha de cada cifra de
    costo en la sección «Fuentes y fecha de las cifras» (estructura fija, design.md).
    **Validates: Requirements 13.2**
    """
    text = read_evaluation(generated)
    section = sources_section(text)
    assert section is not None, f"{EVALUATION_FILE} no tiene la sección «Fuentes y fecha de las cifras»"
    assert section.strip(), "La sección «Fuentes y fecha de las cifras» está vacía"
    assert re.search(r"\b(19|20)\d{2}\b", section), (
        f"La sección «Fuentes y fecha de las cifras» no cita ninguna fecha: {section.strip()[:200]!r}"
    )


def test_no_cost_figure_in_the_table_is_left_without_a_citable_source(generated):
    """
    Ninguna cifra en dólares de la columna «Costo» queda sin una referencia citable en la sección
    «Fuentes y fecha de las cifras» (decisión 5).
    **Validates: Requirements 13.2**
    """
    text = read_evaluation(generated)
    header, rows = strategy_table(text)
    assert header is not None, f"{EVALUATION_FILE} no tiene la tabla de comparación de estrategias"
    cost_index = next((i for i, cell in enumerate(header) if "costo" in _norm(cell)), None)
    assert cost_index is not None, f"{EVALUATION_FILE} no tiene una columna 'Costo' en la tabla (R13.2)"
    section = sources_section(text)
    assert section is not None, f"{EVALUATION_FILE} no tiene la sección «Fuentes y fecha de las cifras»"
    section_lower = section.lower()
    for row in rows:
        cell = row[cost_index] if cost_index < len(row) else ""
        if not re.search(r"\$|usd|dólar", cell, re.IGNORECASE):
            continue
        reference = re.search(r"\[([^\]]+)\]|\(([^)]+)\)", cell)
        assert reference, f"La celda de costo {cell!r} no cita ninguna fuente referenciable"
        cited = next(group for group in reference.groups() if group)
        assert cited.lower() in section_lower, (
            f"La referencia {cited!r} de la celda de costo {cell!r} no aparece en la sección "
            f"«Fuentes y fecha de las cifras»"
        )


# ---------------------------------------------------------------------------
# R13.3 (ejemplos; la propiedad opcional queda en la tarea 13.3): recomendación y justificación
# ---------------------------------------------------------------------------

def test_each_detected_endpoint_has_a_recommended_strategy_mentioned_by_id(generated, detected_endpoints):
    """**Validates: Requirements 13.3**"""
    assert detected_endpoints, "El Manifiesto_Referencia no tiene ningún endpoint de upload detectado"
    text = read_evaluation(generated)
    for endpoint in detected_endpoints:
        assert endpoint["endpoint_id"] in text, (
            f"{EVALUATION_FILE} no menciona el endpoint detectado {endpoint['endpoint_id']!r} con "
            f"su estrategia recomendada"
        )


def test_recommendation_is_justified_with_a_datum_from_the_manifest_or_the_options(generated, detected_endpoints):
    """
    La justificación de cada endpoint cita al menos un dato real: el código del anti-patrón
    `AP-local-filesystem` (si lo tiene) o el valor configurado de `--max-file-size` /
    `--allowed-extensions` (16 MB y las extensiones por defecto en esta ejecución).
    **Validates: Requirements 13.3**
    """
    text = read_evaluation(generated)
    text_lower = text.lower()
    has_manifest_datum = any(
        endpoint["has_antipattern"] and "ap-local-filesystem" in text_lower
        for endpoint in detected_endpoints
    )
    has_option_datum = "16" in text and ("pdf" in text_lower or "docx" in text_lower)
    assert has_manifest_datum or has_option_datum, (
        f"{EVALUATION_FILE} no justifica ninguna recomendación con un dato del manifiesto "
        f"(código del anti-patrón) ni de las opciones (--max-file-size, --allowed-extensions)"
    )


def test_default_max_file_size_discards_the_api_gateway_and_lambda_upload(generated):
    """
    Ejemplo fijado por el diseño (design.md, `StrategyEvaluator.recommend`): con el valor por
    defecto `--max-file-size 16`, la carga a través de API Gateway y Lambda queda descartada porque
    Lambda admite 6 MB de carga síncrona y API Gateway 10 MB.
    **Validates: Requirements 13.3**
    """
    text_lower = read_evaluation(generated).lower()
    assert "api gateway y lambda" in text_lower, (
        f"{EVALUATION_FILE} no nombra la estrategia de carga a través de API Gateway y Lambda"
    )
    assert "6 mb" in text_lower, f"{EVALUATION_FILE} no cita el límite de carga síncrona de Lambda (6 MB)"
    assert "10 mb" in text_lower, f"{EVALUATION_FILE} no cita el límite de carga de API Gateway (10 MB)"
    assert re.search(r"descart|no se recomienda|queda (fuera|exclu)|se excluye", text_lower), (
        f"{EVALUATION_FILE} no indica que la carga a través de API Gateway y Lambda queda descartada "
        f"con el límite de 16 MB configurado por defecto"
    )


# ---------------------------------------------------------------------------
# R13.4: solo se genera IaC de la estrategia seleccionada; el documento dice cuáles quedan sin IaC
# ---------------------------------------------------------------------------

def test_document_states_the_strategy_with_generated_iac(generated):
    """**Validates: Requirements 13.4**"""
    text_lower = read_evaluation(generated).lower()
    assert "post prefirmado a s3" in text_lower, (
        f"{EVALUATION_FILE} no nombra el POST prefirmado a S3 como la estrategia seleccionada"
    )
    assert "iac" in text_lower, f"{EVALUATION_FILE} no usa la palabra 'IaC' para describir qué se generó"


def test_document_lists_the_strategies_left_without_iac(generated):
    """**Validates: Requirements 13.4**"""
    text_lower = read_evaluation(generated).lower()
    assert re.search(r"sin iac|no se genera|sin generar|quedan? sin", text_lower), (
        f"{EVALUATION_FILE} no indica qué estrategias evaluadas quedan sin IaC generado"
    )
    for strategy in ("carga a través de api gateway y lambda", "efs", "cloudfront"):
        assert strategy in text_lower, (
            f"{EVALUATION_FILE} no nombra {strategy!r} entre las estrategias evaluadas sin IaC"
        )


# ---------------------------------------------------------------------------
# R13.5: sin ninguna detección (ni antipatrón ni ruta), código 2 y mensaje de "sin subida a disco"
# ---------------------------------------------------------------------------

def test_no_detection_by_antipattern_or_path_exits_with_2_and_mentions_no_disk_upload(tmp_path):
    """
    Decisión 1 del investigador: R13.5 aplica cuando el Manifiesto no tiene NINGUNA detección, ni
    por el anti-patrón `AP-local-filesystem` ni por la heurística de ruta (que se conserva sin
    cambios). Este Manifiesto no tiene ninguna de las dos. R13.5 exige además un mensaje que indica
    que no hay subida de archivos a disco; el mensaje actual («No se detectaron endpoints con
    uploads a filesystem») no usa esa frase.
    **Validates: Requirements 13.5**
    """
    manifest = {"modules": [{"name": "pagos", "endpoints": [
        {"id": "pagos.confirmar", "method": "POST", "path": "/api/pagos/confirmar", "anti_patterns": []},
        {"id": "pagos.listar", "method": "GET", "path": "/api/pagos", "anti_patterns": []},
    ]}]}
    manifest_file = tmp_path / "sin_uploads.json"
    manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
    out = tmp_path / "out"

    proc = run_generator(manifest_file, out)

    assert proc.returncode == 2, (
        f"código {proc.returncode} (se esperaba 2)\nstdout: ...{proc.stdout[-400:]}\n"
        f"stderr: ...{proc.stderr[-400:]}"
    )
    assert not out.exists(), f"El generador escribió archivos sin ningún endpoint de upload detectado: {out}"
    mensaje = (proc.stdout + proc.stderr).lower()
    assert "disco" in mensaje or "no hay subida de archivos" in mensaje, (
        f"El mensaje no indica que no hay subida de archivos a disco (R13.5): "
        f"...{proc.stdout[-400:]!r}"
    )


def test_reference_monolith_still_has_one_endpoint_with_the_filesystem_antipattern(manifest_path, detected_endpoints):
    """
    Control del escenario de R13.5: el Manifiesto_Referencia SÍ tiene un endpoint con
    `AP-local-filesystem` (no entra por el código 2). Si esto deja de ser cierto, las demás pruebas
    de este archivo pierden su caso de uso real.
    """
    assert any(endpoint["has_antipattern"] for endpoint in detected_endpoints), (
        f"{manifest_path} ya no tiene ningún endpoint con AP-local-filesystem: revisar el "
        f"Manifiesto_Referencia antes de depender de él en estas pruebas"
    )
