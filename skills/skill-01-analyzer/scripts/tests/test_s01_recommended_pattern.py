"""
test_s01_recommended_pattern.py: patrón de diseño recomendado por endpoint (Skill 01, R3).

El Analizador recomienda un Patrón_Diseño (`capas_simples` o `hexagonal`) por endpoint a partir de
su `migration_complexity` (OE3: recomendación de servicio objetivo y patrón de diseño; ALC-T:
recomendación de patrón arquitectónico según la complejidad; MAR sec. 4.1: capas simples para
endpoints CRUD, puertos y adaptadores para lógica compleja). La regla es la decisión P-2 (a):

    low -> capas_simples        medium, high, very_high -> hexagonal

Qué fija este archivo:

  R3.1  cada endpoint del Manifiesto registra `recommended_pattern` en {capas_simples, hexagonal}.
  R3.2  el valor se deriva solo de `migration_complexity`, con la tabla de arriba; un valor de
        complejidad desconocido lanza `ValueError` (nunca se recomienda por defecto).
  R3.3  determinismo: misma complejidad, mismo patrón.
  R3.4  monotonía: si A es `hexagonal` y la complejidad de B es mayor o igual, B es `hexagonal`.
  R3.5  `summary.pattern_summary` y `modules[].pattern_summary` cuentan los endpoints por patrón
        y suman `total_endpoints` y `len(endpoints)` (partición).
  R3.6  Monolito_Referencia: 6 `capas_simples` y 23 `hexagonal`. Salen de la complejidad ya
        declarada en `monolith/migration-manifest.json` (6 low, 11 medium, 11 high, 1 very_high):
        6 = low; 23 = 11 + 11 + 1, porque `very_high` cuenta como `hexagonal`; 6 + 23 = 29.
  R3.7  el `SKILL.md` instruye al agente a presentar la tabla de patrón por módulo.

**Property 5: El patrón recomendado es una función pura y monótona de la complejidad.**

API que fija design.md (C01.2, "Skill 01"), que la tarea 4.12 implementa en `analyze_monolith.py`.
Lecturas de lo que el diseño deja abierto (la más simple en cada caso):

  - `PatternRecommender.recommend(migration_complexity)` es un `@staticmethod`, como
    `ComplexityScorer.score` y `ComputeTargetClassifier.classify`: se llama sin instanciar la clase.
  - `PatternRecommender.PATTERN_BY_COMPLEXITY` es un atributo de la clase (el diseño la nombra
    dentro de `PatternRecommender`).
  - Todo `pattern_summary` lleva las DOS claves (`capas_simples` y `hexagonal`), también con
    valor 0, como en el ejemplo de "Data Models" y como lo genera `manifests()`.
  - El manifiesto versionado `monolith/migration-manifest.json` solo se lee para su distribución de
    complejidad. Sus campos nuevos los regenera la tarea 4.15, después de 4.12, de modo que aquí se
    comprueban sobre un análisis recién hecho (subproceso, salida en un directorio temporal) y el
    archivo versionado nunca se toca.

Mientras la tarea 4.12 no exista, las pruebas que dependen de `PatternRecommender` o de los campos
nuevos fallan con un mensaje que nombra la API o el campo que falta (es el rojo esperado). Las
que describen la regla con constantes (distribución declarada, lectura del `SKILL.md`) pasan hoy.

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_recommended_pattern.py -v
"""
import functools
import importlib.util
import itertools
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import pytest
from hypothesis import HealthCheck, example, given, settings, strategies as st

from _test_support.generators import manifests
from _test_support.markdown_text import fold, markdown_sections
from _test_support.skill_registry import child_env

# __file__ está en skills/skill-01-analyzer/scripts/tests/
SKILL_DIR = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[4]
ANALYZER = SKILL_DIR / "scripts" / "analyze_monolith.py"
SKILL_MD = SKILL_DIR / "SKILL.md"
MONOLITH = REPO / "monolith"
VERSIONED_MANIFEST = MONOLITH / "migration-manifest.json"

# ---------------------------------------------------------------------------
# La regla de R3.2 y la distribución del Monolito_Referencia (R3.6)
# ---------------------------------------------------------------------------

#: Orden de menor a mayor complejidad.
COMPLEXITY_ORDER = ("low", "medium", "high", "very_high")
RANK = {complexity: position for position, complexity in enumerate(COMPLEXITY_ORDER)}
PATTERNS = ("capas_simples", "hexagonal")

#: La tabla de R3.2, escrita aquí con independencia de `generators.py` y del Analizador.
EXPECTED_PATTERN = {
    "low": "capas_simples",
    "medium": "hexagonal",
    "high": "hexagonal",
    "very_high": "hexagonal",
}

#: Distribución de `migration_complexity` del Monolito_Referencia (R3.6).
DECLARED_COMPLEXITY = {"low": 6, "medium": 11, "high": 11, "very_high": 1}
EXPECTED_REFERENCE_PATTERNS = {"capas_simples": 6, "hexagonal": 23}
REFERENCE_ENDPOINTS = 29

_SETTINGS = settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])


# ---------------------------------------------------------------------------
# Acceso a la API que fija el diseño (falla con un mensaje claro si falta)
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _analyzer_module():
    """`analyze_monolith.py` cargado como archivo independiente, igual que las demás pruebas del Skill."""
    spec = importlib.util.spec_from_file_location("analyze_monolith", ANALYZER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pattern_recommender():
    """La clase `PatternRecommender` de `analyze_monolith.py` (C01.2); `AssertionError` si no existe."""
    recommender = getattr(_analyzer_module(), "PatternRecommender", None)
    assert recommender is not None, (
        "analyze_monolith.py no define la clase `PatternRecommender` (C01.2, R3.1 y R3.2): debe "
        "exponer `PATTERN_BY_COMPLEXITY` y `recommend(migration_complexity)` (la implementa la tarea 4.12)")
    assert callable(getattr(recommender, "recommend", None)), (
        "`PatternRecommender` no define `recommend(migration_complexity)` (C01.2, R3.2)")
    return recommender


def recommend(complexity: str) -> str:
    """`PatternRecommender.recommend(complexity)`."""
    return pattern_recommender().recommend(complexity)


def count_patterns(patterns: Iterable[Optional[str]]) -> Dict[str, int]:
    """Conteo por patrón con las dos claves presentes (también con 0), como `pattern_summary`."""
    counts = Counter(patterns)
    return {pattern: counts[pattern] for pattern in PATTERNS}


def endpoints_of(manifest: dict) -> List[dict]:
    return [endpoint for module in manifest["modules"] for endpoint in module["endpoints"]]


# ---------------------------------------------------------------------------
# R3.2: la tabla de la regla y los valores desconocidos
# ---------------------------------------------------------------------------

def test_pattern_by_complexity_table_is_the_rule_of_r3_2():
    """**Validates: Requirements 3.2**"""
    assert dict(pattern_recommender().PATTERN_BY_COMPLEXITY) == EXPECTED_PATTERN


@pytest.mark.parametrize("complexity", COMPLEXITY_ORDER)
def test_recommend_follows_the_rule_table(complexity):
    """**Validates: Requirements 3.1, 3.2**"""
    assert recommend(complexity) == EXPECTED_PATTERN[complexity]


@_SETTINGS
@given(value=st.text(max_size=30).filter(lambda text: text not in EXPECTED_PATTERN))
@example("extreme")
@example("")
@example("LOW")
@example("very high")
def test_unknown_complexity_raises_value_error(value):
    """
    Un valor de complejidad desconocido lanza `ValueError`: no hay patrón por defecto (design.md,
    C01.2). `KeyError` o un patrón devuelto no cumplen.

    **Validates: Requirements 3.2**
    """
    recommender = pattern_recommender()
    with pytest.raises(ValueError):
        recommender.recommend(value)


# ---------------------------------------------------------------------------
# Property 5: función pura y monótona de la complejidad (R3.1 a R3.5)
# ---------------------------------------------------------------------------

@_SETTINGS
@given(manifest=manifests())
def test_property5_pattern_is_a_pure_function_of_the_complexity(manifest):
    """
    **Property 5: El patrón recomendado es una función pura y monótona de la complejidad**

    Para todo endpoint de un manifiesto de `manifests()`: el patrón es el de la tabla (R3.2), el que
    registra el manifiesto coincide con el que recomienda el Analizador (R3.1), y dos endpoints con la
    misma complejidad reciben el mismo patrón (determinismo, R3.3), también al repetir la llamada.

    **Validates: Requirements 3.1, 3.2, 3.3**
    """
    endpoints = endpoints_of(manifest)
    assigned = [recommend(endpoint["migration_complexity"]) for endpoint in endpoints]
    for endpoint, pattern in zip(endpoints, assigned):
        complexity = endpoint["migration_complexity"]
        assert pattern == EXPECTED_PATTERN[complexity], f"{endpoint['id']} ({complexity}) -> {pattern}"
        assert endpoint["recommended_pattern"] == pattern, (
            f"{endpoint['id']}: el manifiesto registra {endpoint['recommended_pattern']} y el Analizador "
            f"recomienda {pattern} para la complejidad {complexity}")
        assert recommend(complexity) == pattern, "la misma entrada dio dos patrones distintos"
    for (a, pattern_a), (b, pattern_b) in itertools.combinations(zip(endpoints, assigned), 2):
        if a["migration_complexity"] == b["migration_complexity"]:
            assert pattern_a == pattern_b, f"{a['id']} y {b['id']} tienen la misma complejidad y distinto patrón"


@_SETTINGS
@given(manifest=manifests())
def test_property5_hexagonal_is_monotonic_in_the_complexity(manifest):
    """
    **Property 5: El patrón recomendado es una función pura y monótona de la complejidad**

    Para todo par (A, B) de endpoints con la complejidad de B mayor o igual que la de A: si A es
    `hexagonal`, B es `hexagonal` (R3.4).

    **Validates: Requirements 3.4**
    """
    endpoints = endpoints_of(manifest)
    assigned = [recommend(endpoint["migration_complexity"]) for endpoint in endpoints]
    for (a, pattern_a), (b, pattern_b) in itertools.product(zip(endpoints, assigned), repeat=2):
        if RANK[b["migration_complexity"]] >= RANK[a["migration_complexity"]] and pattern_a == "hexagonal":
            assert pattern_b == "hexagonal", (
                f"A={a['id']} ({a['migration_complexity']}) es hexagonal y B={b['id']} "
                f"({b['migration_complexity']}) tiene mayor o igual complejidad pero es {pattern_b}")


@_SETTINGS
@given(manifest=manifests())
def test_property5_pattern_counts_partition_the_endpoints(manifest):
    """
    **Property 5: El patrón recomendado es una función pura y monótona de la complejidad**

    Para todo manifiesto: el `pattern_summary` de cada módulo cuenta sus endpoints por el patrón que
    recomienda el Analizador y suma `len(endpoints)`; el de `summary` suma `total_endpoints`, que es la
    suma de los módulos (R3.5; invariantes I-3 e I-4 de design.md).

    **Validates: Requirements 3.5**
    """
    recommend("low")  # falla con un mensaje claro si falta PatternRecommender
    for module in manifest["modules"]:
        expected = count_patterns(recommend(ep["migration_complexity"]) for ep in module["endpoints"])
        assert module["pattern_summary"] == expected, f"módulo {module['name']}"
        assert sum(module["pattern_summary"].values()) == len(module["endpoints"]), f"módulo {module['name']}"
    endpoints = endpoints_of(manifest)
    summary = manifest["summary"]
    assert summary["pattern_summary"] == count_patterns(recommend(ep["migration_complexity"]) for ep in endpoints)
    assert sum(summary["pattern_summary"].values()) == summary["total_endpoints"] == len(endpoints)


# ---------------------------------------------------------------------------
# R3.1, R3.5 y R3.6: Monolito_Referencia con el Analizador real
# ---------------------------------------------------------------------------

def run_analyzer(root: Path, output: Path) -> dict:
    """Ejecuta `analyze_monolith.py --path root --output output` como subproceso y devuelve el manifiesto."""
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(root), "--output", str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=child_env(), cwd=str(REPO), timeout=180,
    )
    assert proc.returncode == 0, f"El Analizador terminó con código {proc.returncode}:\n{proc.stderr[-800:]}"
    return json.loads(output.read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def fresh_manifest(tmp_path_factory):
    """Manifiesto del Monolito_Referencia recién analizado, escrito en un directorio temporal."""
    output = tmp_path_factory.mktemp("fresh-manifest") / "migration-manifest.json"
    return run_analyzer(MONOLITH, output)


@pytest.fixture(scope="module", params=["versioned", "fresh"])
def reference_manifest(request):
    """El manifiesto versionado en `monolith/` (solo lectura) y el recién analizado."""
    if request.param == "versioned":
        return json.loads(VERSIONED_MANIFEST.read_text(encoding="utf-8-sig"))
    return request.getfixturevalue("fresh_manifest")


def test_declared_complexity_distribution_gives_6_capas_simples_and_23_hexagonal():
    """
    6 low -> 6 `capas_simples`; 11 medium + 11 high + 1 very_high -> 23 `hexagonal`; 6 + 23 = 29.
    Si `very_high` no contara como `hexagonal`, la cuenta sería 22 y no 23.

    **Validates: Requirements 3.6**
    """
    counts = count_patterns(
        pattern for complexity, number in DECLARED_COMPLEXITY.items() for pattern in [EXPECTED_PATTERN[complexity]] * number)
    assert counts == EXPECTED_REFERENCE_PATTERNS
    assert sum(counts.values()) == sum(DECLARED_COMPLEXITY.values()) == REFERENCE_ENDPOINTS
    assert EXPECTED_PATTERN["very_high"] == "hexagonal"


def test_reference_manifest_has_the_declared_complexity_distribution(reference_manifest):
    """La base de los conteos 6 y 23: 6 low, 11 medium, 11 high y 1 very_high (versionado y recién analizado)."""
    counts = Counter(endpoint["migration_complexity"] for endpoint in endpoints_of(reference_manifest))
    assert dict(counts) == DECLARED_COMPLEXITY


def test_every_reference_endpoint_records_a_recommended_pattern(fresh_manifest):
    """**Validates: Requirements 3.1**"""
    endpoints = endpoints_of(fresh_manifest)
    assert len(endpoints) == REFERENCE_ENDPOINTS
    missing = [endpoint["id"] for endpoint in endpoints if "recommended_pattern" not in endpoint]
    assert not missing, (
        f"{len(missing)} de {len(endpoints)} endpoints del Monolito_Referencia no registran "
        f"`recommended_pattern` (R3.1; lo escribe `ManifestBuilder._build_modules`, tarea 4.12): {missing[:3]}...")
    outside = {endpoint["id"]: endpoint["recommended_pattern"]
               for endpoint in endpoints if endpoint["recommended_pattern"] not in PATTERNS}
    assert not outside, f"`recommended_pattern` fuera de {PATTERNS}: {outside}"


def test_reference_recommended_pattern_follows_the_complexity_rule(fresh_manifest):
    """**Validates: Requirements 3.2**"""
    wrong = {
        endpoint["id"]: (endpoint["migration_complexity"], endpoint.get("recommended_pattern"))
        for endpoint in endpoints_of(fresh_manifest)
        if endpoint.get("recommended_pattern") != EXPECTED_PATTERN[endpoint["migration_complexity"]]
    }
    assert not wrong, f"{len(wrong)} endpoints con un patrón que no corresponde a su complejidad: {dict(list(wrong.items())[:3])}..."


def test_reference_monolith_yields_6_capas_simples_and_23_hexagonal(fresh_manifest):
    """**Validates: Requirements 3.6**"""
    counts = Counter(endpoint.get("recommended_pattern") for endpoint in endpoints_of(fresh_manifest))
    assert counts == Counter(EXPECTED_REFERENCE_PATTERNS), (
        f"patrones del Monolito_Referencia = {dict(counts)}; se esperaban {EXPECTED_REFERENCE_PATTERNS} "
        "(None = el endpoint no registra `recommended_pattern`)")


def test_reference_summary_pattern_summary_counts_6_and_23(fresh_manifest):
    """**Validates: Requirements 3.5, 3.6**"""
    summary = fresh_manifest["summary"]
    assert "pattern_summary" in summary, (
        "`summary` no contiene `pattern_summary` (R3.5; lo escribe `ManifestBuilder._build_summary`, tarea 4.12)")
    assert summary["pattern_summary"] == EXPECTED_REFERENCE_PATTERNS
    assert sum(summary["pattern_summary"].values()) == summary["total_endpoints"] == REFERENCE_ENDPOINTS


def test_reference_module_pattern_summaries_partition_their_endpoints(fresh_manifest):
    """**Validates: Requirements 3.5**"""
    broken = {}
    for module in fresh_manifest["modules"]:
        expected = count_patterns(endpoint.get("recommended_pattern") for endpoint in module["endpoints"])
        if module.get("pattern_summary") != expected or sum(expected.values()) != len(module["endpoints"]):
            broken[module["name"]] = (module.get("pattern_summary"), expected)
    assert not broken, (
        "módulos cuyo `pattern_summary` no cuenta sus endpoints por patrón (R3.5, invariante I-4; "
        f"lo escribe `ManifestBuilder._build_modules`, tarea 4.12): {broken}")


# ---------------------------------------------------------------------------
# R3.7: el SKILL.md instruye a presentar la tabla de patrón por módulo
# ---------------------------------------------------------------------------

SECTION_PATTERN = r"instrucciones para el agente"
# El punto se nombra "Patrón de diseño recomendado por módulo" (design.md, "SKILL.md resultante").
_POINT = re.compile(r"patron(?:es)? de diseno recomendad\w*[^\n]{0,30}por modulo")
# Un punto llega hasta el siguiente encabezado o el siguiente punto numerado al margen izquierdo.
_POINT_END = re.compile(r"^(?:#{1,6}\s|\d+[.)]\s)")
REQUIRED_IN_THE_POINT = ("tabla", "pattern_summary", "capas_simples", "hexagonal")


def pattern_table_instruction(skill_md: str) -> Optional[str]:
    """
    Texto (sin acentos ni mayúsculas) del punto de la sección «Instrucciones para el agente» que
    pide presentar el patrón de diseño recomendado por módulo; None si no hay tal punto.
    """
    for body in markdown_sections(skill_md, SECTION_PATTERN):
        lines = [fold(line) for line in body.split("\n")]
        for start, line in enumerate(lines):
            if _POINT.search(line):
                end = next((i for i in range(start + 1, len(lines)) if _POINT_END.match(lines[i])), len(lines))
                return "\n".join(lines[start:end])
    return None


def test_skill_md_instructs_the_agent_to_present_the_pattern_table_per_module():
    """**Validates: Requirements 3.7**"""
    point = pattern_table_instruction(SKILL_MD.read_text(encoding="utf-8-sig"))
    assert point is not None, (
        "skills/skill-01-analyzer/SKILL.md no instruye a presentar el «Patrón de diseño recomendado por "
        "módulo» en «Instrucciones para el agente» (R3.7; el punto del Paso 4 lo escribe la tarea 4.16)")
    missing = [term for term in REQUIRED_IN_THE_POINT if term not in point]
    assert not missing, (
        f"El punto «Patrón de diseño recomendado por módulo» de SKILL.md no menciona {missing}: debe pedir "
        "una tabla Módulo | capas_simples | hexagonal tomada de `modules[*].pattern_summary` (R3.7)")


_ITEM = (
    "2. **Patrón de diseño recomendado por módulo**: presenta una tabla Módulo | `capas_simples` | "
    "`hexagonal`, tomada de `modules[*].pattern_summary`."
)


@pytest.mark.parametrize("markdown, missing", [
    # Presente en el Paso 4 de las instrucciones, seguido de otro punto numerado.
    (f"## Instrucciones para el agente\n\n### Paso 4\n\n1. **Total**\n\n{_ITEM}\n\n3. **Otro**: `hexagonal`\n", []),
    # Como encabezado, con la tabla debajo.
    ("## Instrucciones para el agente\n\n#### Patrón de diseño recomendado por módulo\n\n"
     "Tabla:\n\n| Módulo | capas_simples | hexagonal |\n\ntomada de `pattern_summary`.\n\n## Prerrequisitos\n", []),
    # Nombra el punto pero no pide la tabla ni nombra el origen de los datos.
    ("## Instrucciones para el agente\n\n1. **Patrón de diseño recomendado por módulo**: capas_simples o hexagonal.\n",
     ["tabla", "pattern_summary"]),
    # Fuera de «Instrucciones para el agente» no cuenta.
    (f"## Prerrequisitos\n\n{_ITEM}\n", None),
    # Los términos de otro punto posterior no cuentan para este.
    ("## Instrucciones para el agente\n\n1. **Patrón de diseño recomendado por módulo**: pendiente.\n\n"
     "2. **Otro**: tabla de `pattern_summary` con `capas_simples` y `hexagonal`.\n",
     ["tabla", "pattern_summary", "capas_simples", "hexagonal"]),
])
def test_pattern_table_instruction_is_read_from_the_agent_instructions_only(markdown, missing):
    point = pattern_table_instruction(markdown)
    if missing is None:
        assert point is None
    else:
        assert point is not None
        assert [term for term in REQUIRED_IN_THE_POINT if term not in point] == missing
