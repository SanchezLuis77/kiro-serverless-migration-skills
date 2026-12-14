"""
Contrato del Manifiesto del Analizador (R1.1 a R1.5; OE3, RES Skill 1, ALC-S monolito fijado).

El Manifiesto es el único contrato entre el Skill 01 y los Skills 02 a 05. Estas pruebas fijan:

  R1.1  El Monolito_Referencia produce 29 endpoints en 5 módulos y los conteos de
        `summary.anti_pattern_summary` registrados en `docs/CORRECCIONES_POST_VALIDACION.md`.
  R1.2  El Manifiesto valida contra `templates/migration-manifest.schema.json` (C01.1), y el
        esquema cierra los campos y los dominios (no basta con que acepte todo).
  R1.5  Dos módulos con la misma puntuación de acoplamiento se ordenan por nombre (en un
        monolito de prueba con empate) y dos ejecuciones dan la misma `migration_sequence`.

La ida y vuelta, el BOM y los cargadores de los Skills 02 a 05 (R1.3 y R1.4) están en
`skills/_test_support/test_manifest_bom.py` (Property 1).
"""
import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings

from _test_support.generators import EndpointSpec, ModuleSpec, MonolithTree, manifests
from _test_support.manifest_schema import (
    SCHEMA_RELATIVE_PATH, assert_valid, load_schema, validation_errors, validator_class,
)
from _test_support.skill_registry import child_env

# __file__ está en skills/skill-01-analyzer/scripts/tests/
SKILL_DIR = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[4]
ANALYZER = SKILL_DIR / "scripts" / "analyze_monolith.py"
MONOLITH = REPO / "monolith"
VERSIONED_MANIFEST = MONOLITH / "migration-manifest.json"
POST_VALIDATION_REPORT = REPO / "docs" / "CORRECCIONES_POST_VALIDACION.md"

EXPECTED_MODULES = {"auth", "clientes", "servicios", "transacciones", "reportes"}

# Conteos de `summary.anti_pattern_summary` del Monolito_Referencia (R1.1), tal como los registra
# `docs/CORRECCIONES_POST_VALIDACION.md` ("Cifras que cambian en el manifiesto").
EXPECTED_ANTI_PATTERN_SUMMARY = {
    "AP-token-blacklist": 5,
    "AP-cross-blueprint": 12,
    "AP-session-flask": 2,
    "AP-order-num-ts": 2,
    "AP-local-filesystem": 1,
    "AP-strftime-sqlite": 1,
    "AP-in-memory-singleton": 2,
}


def run_analyzer(root: Path, output: Path) -> dict:
    """Ejecuta `analyze_monolith.py --path root --output output` como subproceso y devuelve el manifiesto."""
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(root), "--output", str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=child_env(), cwd=str(REPO), timeout=180,
    )
    assert proc.returncode == 0, f"El Analizador terminó con código {proc.returncode}:\n{proc.stderr[-800:]}"
    return json.loads(output.read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module", params=["versioned", "fresh"])
def reference_manifest(request, tmp_path_factory):
    """El Manifiesto del Monolito_Referencia: el versionado en `monolith/` y uno recién analizado."""
    if request.param == "versioned":
        return json.loads(VERSIONED_MANIFEST.read_text(encoding="utf-8-sig"))
    output = tmp_path_factory.mktemp("fresh-manifest") / "migration-manifest.json"
    return run_analyzer(MONOLITH, output)


# ---------------------------------------------------------------------------
# R1.2: esquema JSON del Manifiesto
# ---------------------------------------------------------------------------

def test_schema_is_a_valid_json_schema():
    """**Validates: Requirements 1.2**"""
    schema = load_schema()
    validator_class().check_schema(schema)


def test_reference_manifest_validates_against_the_schema(reference_manifest):
    """**Validates: Requirements 1.2**"""
    assert_valid(reference_manifest, "el manifiesto del Monolito_Referencia")


_MUTATIONS = {
    "un campo desconocido en un endpoint": lambda m: m["modules"][0]["endpoints"][0].update(campo_inventado=1),
    "un campo desconocido en un módulo": lambda m: m["modules"][0].update(campo_inventado=1),
    "un campo desconocido en summary": lambda m: m["summary"].update(campo_inventado=1),
    "un campo desconocido en metadata": lambda m: m["metadata"].update(campo_inventado=1),
    "compute_target fuera de su dominio": lambda m: m["modules"][0]["endpoints"][0].update(compute_target="ecs"),
    "migration_complexity fuera de su dominio":
        lambda m: m["modules"][0]["endpoints"][0].update(migration_complexity="extreme"),
    "recommended_pattern fuera de su dominio":
        lambda m: m["modules"][0]["endpoints"][0].update(recommended_pattern="microservicios"),
    "compute_target_rule fuera de su dominio":
        lambda m: m["modules"][0]["endpoints"][0].update(compute_target_rule="otra-regla"),
    "sin la clave modules": lambda m: m.pop("modules"),
}


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(manifest=manifests(max_modules=2, max_endpoints=2))
def test_schema_rejects_unknown_fields_and_values_outside_the_closed_domains(manifest):
    """
    El esquema fija `additionalProperties: false` en metadata, summary, módulo y endpoint, y los
    dominios cerrados de `compute_target`, `migration_complexity`, `recommended_pattern` y
    `compute_target_rule` (design.md, "Data Models"). Un esquema que aceptara todo no sirve de contrato.

    **Validates: Requirements 1.2**
    """
    assert_valid(manifest, "el manifiesto generado")
    for description, mutate in _MUTATIONS.items():
        broken = copy.deepcopy(manifest)
        mutate(broken)
        assert validation_errors(broken), f"El esquema {SCHEMA_RELATIVE_PATH} acepta un manifiesto con {description}"


# ---------------------------------------------------------------------------
# R1.1: 29 endpoints en 5 módulos y conteos de anti-patrones
# ---------------------------------------------------------------------------

def test_reference_manifest_has_29_endpoints_in_5_modules(reference_manifest):
    """**Validates: Requirements 1.1**"""
    modules = reference_manifest["modules"]
    assert {module["name"] for module in modules} == EXPECTED_MODULES
    assert len(modules) == 5
    assert sum(len(module["endpoints"]) for module in modules) == 29
    assert reference_manifest["summary"]["total_endpoints"] == 29
    assert reference_manifest["metadata"]["total_endpoints"] == 29


def test_reference_manifest_anti_pattern_counts_match_the_post_validation_report(reference_manifest):
    """**Validates: Requirements 1.1**"""
    assert reference_manifest["summary"]["anti_pattern_summary"] == EXPECTED_ANTI_PATTERN_SUMMARY


def test_expected_counts_are_the_ones_the_post_validation_report_records():
    """Las constantes de esta prueba no se desvían de `docs/CORRECCIONES_POST_VALIDACION.md`."""
    report = POST_VALIDATION_REPORT.read_text(encoding="utf-8")
    row = next(line for line in report.splitlines() if line.startswith("| `anti_pattern_summary`"))
    recorded = {f"AP-{name}": int(count) for name, count in re.findall(r"`([a-z][a-z-]*)` (\d+)", row)}
    assert recorded == EXPECTED_ANTI_PATTERN_SUMMARY


# ---------------------------------------------------------------------------
# R1.5: desempate por nombre y repetibilidad de la migration_sequence
# ---------------------------------------------------------------------------

def _module(name: str, imports=()) -> ModuleSpec:
    endpoints = (EndpointSpec("listar", "GET", jwt_required=True), EndpointSpec("crear", "POST", jwt_required=True))
    return ModuleSpec(name, endpoints, tuple(imports))


def _tie_monolith() -> MonolithTree:
    """
    Monolito con empate de puntuación de acoplamiento. `zeta`, `beta` y `alfa` no importan a nadie
    (puntuación 0) y se registran en orden NO alfabético. `acoplado` importa a `zeta` (puntuación 20)
    y se registra primero: su nombre es el menor, así que solo la puntuación lo deja al final.
    """
    return MonolithTree((_module("acoplado", imports=["zeta"]), _module("zeta"), _module("beta"), _module("alfa")))


def _module_order(manifest: dict) -> list:
    return [step["module"] for step in manifest["migration_sequence"]]


def test_tied_modules_are_ordered_by_module_name(tmp_path):
    """
    **Validates: Requirements 1.5**

    Sin desempate, los módulos empatados quedan en el orden en que `create_app` registra sus
    blueprints (H-11): el orden depende del descubrimiento, no del contenido del monolito.
    """
    manifest = run_analyzer(_tie_monolith().write(tmp_path / "monolith"), tmp_path / "manifest.json")
    order = _module_order(manifest)
    assert order == ["alfa", "beta", "zeta", "acoplado"], (
        f"migration_sequence = {order}: los módulos con la misma puntuación (alfa, beta, zeta) deben ordenarse "
        "por nombre y el acoplado, con mayor puntuación, va al final (R1.5; SKILL.md: desempate por nombre)")
    assert [step["phase"] for step in manifest["migration_sequence"]] == [1, 2, 3, 4]


def test_two_runs_give_the_same_migration_sequence(tmp_path):
    """**Validates: Requirements 1.5**"""
    root = _tie_monolith().write(tmp_path / "monolith")
    first = run_analyzer(root, tmp_path / "first.json")
    second = run_analyzer(root, tmp_path / "second.json")
    assert first["migration_sequence"] == second["migration_sequence"]
