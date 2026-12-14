"""
test_s01_compute_target_fixtures.py: destino de cómputo con evidencia para Lambda, Fargate y App
Runner (Skill 01, R2.1 a R2.6; OE3, ALC-T, RES Skill 1, MAR sec. 4.1).

El Monolito_Referencia solo ejercita `lambda`. Para que la recomendación de los tres destinos tenga
pruebas con casos reales, estas pruebas ejecutan el Analizador (subproceso, con su CLI real y con la
salida en un directorio temporal) sobre tres monolitos de solo lectura de
`fixtures/monoliths/` y sobre el Monolito_Referencia. Los fixtures son texto que el análisis lee
sin importar: nunca se ejecutan.

  fargate_loop/          `informes.exportar_ordenes` recorre `Orden.query.all()` sin paginar (R2.2);
                         `informes.resumen_paginado` usa `.paginate()` y queda en Lambda.
  app_runner_readonly/   el único módulo (`catalogo`) expone solo GET públicos de lectura (R2.3).
  mixed_three_targets/   los tres destinos y un endpoint con transformación (R2.5):
                           catalogo.*                  app_runner  (2 GET públicos de lectura)
                           informes.exportar_ordenes   fargate     (bucle sin paginar)
                           informes.crear_informe      lambda
                           ordenes.listar_ordenes      lambda
                           ordenes.subir_adjunto       lambda + requires_architectural_transformation

Contrato de design.md ("Data Models" y C01.3): cada endpoint trae `compute_target_rule` con la regla
que produjo la asignación (`unbounded-loop`, `temp-filesystem-state`, `readonly-public-module` o
`default`; `default` si y solo si el destino es `lambda` por omisión), y `summary` reparte los
endpoints entre `lambda_candidates` (sin los que requieren transformación), `fargate_candidates`,
`app_runner_candidates` y `requires_transformation`.

**Property 3: Dominio de `compute_target` y partición del resumen** (al final del archivo).

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_compute_target_fixtures.py -v
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from _test_support.generators import monolith_trees
from _test_support.skill_registry import child_env

# ---------------------------------------------------------------------------
# Rutas y constantes
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
ANALYZER = HERE.parent / "analyze_monolith.py"
REFERENCE_MONOLITH = HERE.parents[3] / "monolith"
FIXTURES = HERE / "fixtures" / "monoliths"

COMPUTE_TARGETS = {"lambda", "fargate", "app_runner"}
RULES = {"unbounded-loop", "temp-filesystem-state", "readonly-public-module", "default"}
SUMMARY_BUCKETS = ("lambda_candidates", "fargate_candidates", "app_runner_candidates", "requires_transformation")

#: Endpoints esperados de `mixed_three_targets`: id -> (compute_target, requires_transformation, regla).
MIXED_EXPECTED = {
    "catalogo.listar_productos": ("app_runner", False, "readonly-public-module"),
    "catalogo.obtener_producto": ("app_runner", False, "readonly-public-module"),
    "informes.exportar_ordenes": ("fargate", False, "unbounded-loop"),
    "informes.crear_informe": ("lambda", False, "default"),
    "ordenes.listar_ordenes": ("lambda", False, "default"),
    "ordenes.subir_adjunto": ("lambda", True, "default"),
}

#: Número de endpoints de cada fixture.
FIXTURE_ENDPOINTS = {"fargate_loop": 2, "app_runner_readonly": 3, "mixed_three_targets": len(MIXED_EXPECTED)}


# ---------------------------------------------------------------------------
# Ayudas: ejecución del Analizador y lectura del manifiesto
# ---------------------------------------------------------------------------

def run_analyzer(monolith: Path, output: Path) -> dict:
    """Ejecuta `analyze_monolith.py --path <monolith> --output <output>` como subproceso y devuelve el manifiesto."""
    output.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(monolith), "--output", str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=child_env(), cwd=str(output.parent), timeout=180,
    )
    assert proc.returncode == 0, f"El Analizador terminó con código {proc.returncode}:\n{proc.stderr[-1500:]}"
    return json.loads(output.read_text(encoding="utf-8-sig"))


def endpoints_of(manifest: dict) -> Dict[str, dict]:
    """Los endpoints del manifiesto por id."""
    return {ep["id"]: ep for module in manifest["modules"] for ep in module["endpoints"]}


def targets_of(manifest: dict, module: str = "") -> Dict[str, str]:
    return {eid: ep["compute_target"] for eid, ep in endpoints_of(manifest).items()
            if not module or eid.startswith(f"{module}.")}


def rules_of(manifest: dict) -> Dict[str, object]:
    """Regla registrada por endpoint; `None` si el endpoint no trae `compute_target_rule`."""
    return {eid: ep.get("compute_target_rule") for eid, ep in endpoints_of(manifest).items()}


def partition_of(manifest: dict) -> Dict[str, int]:
    """
    Reparto de los endpoints en los cuatro grupos de `summary` (H-11): un endpoint que requiere
    transformación cuenta solo en `requires_transformation`; los demás, en el grupo de su destino.
    """
    counts = dict.fromkeys(SUMMARY_BUCKETS, 0)
    for ep in endpoints_of(manifest).values():
        if ep["requires_architectural_transformation"]:
            counts["requires_transformation"] += 1
        else:
            counts[f"{ep['compute_target']}_candidates"] += 1
    return counts


def assert_target_domain_and_partition(manifest: dict) -> None:
    """R2.1 y R2.5 sobre un manifiesto: dominio cerrado de `compute_target` y partición del resumen."""
    endpoints = endpoints_of(manifest)
    summary = manifest["summary"]
    outside = {eid: ep["compute_target"] for eid, ep in endpoints.items() if ep["compute_target"] not in COMPUTE_TARGETS}
    assert not outside, f"compute_target fuera de {sorted(COMPUTE_TARGETS)}: {outside}"
    declared = {bucket: summary[bucket] for bucket in SUMMARY_BUCKETS}
    assert summary["total_endpoints"] == len(endpoints)
    assert sum(declared.values()) == summary["total_endpoints"], (
        f"lambda + fargate + app_runner + requires_transformation != total_endpoints: "
        f"{declared} y total {summary['total_endpoints']}")
    assert declared == partition_of(manifest), (
        "summary no reparte los endpoints según su compute_target y su requires_architectural_transformation")


# ---------------------------------------------------------------------------
# Manifiestos: un análisis por fixture y uno del Monolito_Referencia
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def manifests_by_fixture(tmp_path_factory) -> Dict[str, dict]:
    scratch = tmp_path_factory.mktemp("compute-target-fixtures")
    return {name: run_analyzer(FIXTURES / name, scratch / f"{name}.json") for name in FIXTURE_ENDPOINTS}


@pytest.fixture(scope="module")
def reference_manifest(tmp_path_factory) -> dict:
    """Manifiesto recién analizado del Monolito_Referencia (salida fuera de `monolith/`)."""
    return run_analyzer(REFERENCE_MONOLITH, tmp_path_factory.mktemp("reference") / "migration-manifest.json")


# ---------------------------------------------------------------------------
# Control de los fixtures: se leen bien y sin advertencias
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", sorted(FIXTURE_ENDPOINTS))
def test_fixture_is_analyzed_without_warnings(manifests_by_fixture, name):
    """Un fixture mal formado haría fallar las pruebas siguientes por una razón ajena a R2."""
    manifest = manifests_by_fixture[name]
    assert manifest["metadata"]["warnings"] == []
    assert manifest["summary"]["total_endpoints"] == FIXTURE_ENDPOINTS[name]


# ---------------------------------------------------------------------------
# R2.2: bucle sin paginar sobre una consulta completa -> fargate
# ---------------------------------------------------------------------------

def test_fargate_loop_assigns_fargate_to_the_unbounded_loop_endpoint(manifests_by_fixture):
    """**Validates: Requirements 2.2**"""
    manifest = manifests_by_fixture["fargate_loop"]
    assert targets_of(manifest) == {
        "informes.exportar_ordenes": "fargate",
        "informes.resumen_paginado": "lambda",
    }
    assert endpoints_of(manifest)["informes.exportar_ordenes"]["requires_architectural_transformation"] is False


def test_fargate_loop_records_the_unbounded_loop_rule(manifests_by_fixture):
    """**Validates: Requirements 2.4** (el ejemplo requerido de R2.4; ver tarea 4.6)"""
    rules = rules_of(manifests_by_fixture["fargate_loop"])
    assert rules == {"informes.exportar_ordenes": "unbounded-loop", "informes.resumen_paginado": "default"}, (
        f"el endpoint asignado a fargate debe registrar compute_target_rule = 'unbounded-loop' (R2.4); "
        f"el Analizador devolvió {rules}")


# ---------------------------------------------------------------------------
# R2.3: módulo solo con GET públicos sin efectos secundarios -> app_runner
# ---------------------------------------------------------------------------

def test_app_runner_readonly_assigns_app_runner_to_every_endpoint_of_the_module(manifests_by_fixture):
    """**Validates: Requirements 2.3**"""
    manifest = manifests_by_fixture["app_runner_readonly"]
    endpoints = endpoints_of(manifest)
    assert sorted(endpoints) == [
        "catalogo.buscar_productos", "catalogo.listar_productos", "catalogo.obtener_producto"]
    assert all(ep["method"] == "GET" and not ep["auth_required"] for ep in endpoints.values())
    assert targets_of(manifest, "catalogo") == dict.fromkeys(endpoints, "app_runner")
    assert not any(ep["requires_architectural_transformation"] for ep in endpoints.values())


def test_app_runner_readonly_records_the_readonly_public_module_rule(manifests_by_fixture):
    """**Validates: Requirements 2.4** (el ejemplo requerido de R2.4; ver tarea 4.6)"""
    rules = rules_of(manifests_by_fixture["app_runner_readonly"])
    assert rules == dict.fromkeys(
        ["catalogo.buscar_productos", "catalogo.listar_productos", "catalogo.obtener_producto"],
        "readonly-public-module"), (
        f"cada endpoint asignado a app_runner debe registrar compute_target_rule = 'readonly-public-module' "
        f"(R2.4); el Analizador devolvió {rules}")


# ---------------------------------------------------------------------------
# R2.5: los tres destinos y el invariante de partición del resumen
# ---------------------------------------------------------------------------

def test_mixed_three_targets_assigns_each_endpoint_to_its_target(manifests_by_fixture):
    """**Validates: Requirements 2.1, 2.5**"""
    endpoints = endpoints_of(manifests_by_fixture["mixed_three_targets"])
    assert {eid: (ep["compute_target"], ep["requires_architectural_transformation"])
            for eid, ep in endpoints.items()} == {
        eid: (target, requires) for eid, (target, requires, _rule) in MIXED_EXPECTED.items()}


def test_mixed_three_targets_summary_satisfies_the_partition_invariant(manifests_by_fixture):
    """**Validates: Requirements 2.5**"""
    manifest = manifests_by_fixture["mixed_three_targets"]
    summary = manifest["summary"]
    assert summary["total_endpoints"] == len(MIXED_EXPECTED)
    assert {bucket: summary[bucket] for bucket in SUMMARY_BUCKETS} == {
        "lambda_candidates": 2, "fargate_candidates": 1, "app_runner_candidates": 2, "requires_transformation": 1}
    assert (summary["lambda_candidates"] + summary["fargate_candidates"]
            + summary["app_runner_candidates"] + summary["requires_transformation"]) == summary["total_endpoints"]
    assert_target_domain_and_partition(manifest)


def test_mixed_three_targets_records_the_rule_of_each_endpoint(manifests_by_fixture):
    """**Validates: Requirements 2.4, 2.5**"""
    rules = rules_of(manifests_by_fixture["mixed_three_targets"])
    assert rules == {eid: rule for eid, (_target, _requires, rule) in MIXED_EXPECTED.items()}, (
        f"cada endpoint debe registrar la regla que produjo su destino (R2.4); el Analizador devolvió {rules}")
    assert set(rules.values()) <= RULES


def test_partition_check_rejects_a_summary_that_counts_a_transformation_twice():
    """Control de R2.5: sin esto, el invariante pasaría aunque `summary` contara dos veces un endpoint."""
    def endpoint(eid: str, target: str, requires: bool) -> dict:
        return {"id": eid, "compute_target": target, "requires_architectural_transformation": requires}

    manifest = {
        "modules": [{"endpoints": [endpoint("m.a", "lambda", False), endpoint("m.b", "lambda", True)]}],
        "summary": {"total_endpoints": 2, "lambda_candidates": 1, "fargate_candidates": 0,
                    "app_runner_candidates": 0, "requires_transformation": 1},
    }
    assert_target_domain_and_partition(manifest)
    manifest["summary"]["lambda_candidates"] = 2  # el endpoint con transformación se cuenta también como lambda
    with pytest.raises(AssertionError):
        assert_target_domain_and_partition(manifest)


# ---------------------------------------------------------------------------
# R2.6: el Monolito_Referencia
# ---------------------------------------------------------------------------

def test_reference_monolith_assigns_lambda_to_all_29_endpoints(reference_manifest):
    """**Validates: Requirements 2.6**"""
    targets = targets_of(reference_manifest)
    assert len(targets) == 29
    assert {eid: target for eid, target in targets.items() if target != "lambda"} == {}


def test_reference_monolith_requires_transformation_only_for_transacciones_subir_adjunto(reference_manifest):
    """**Validates: Requirements 2.6**"""
    endpoints = endpoints_of(reference_manifest)
    flagged = sorted(eid for eid, ep in endpoints.items() if ep["requires_architectural_transformation"])
    assert flagged == ["transacciones.subir_adjunto"]
    assert endpoints["transacciones.subir_adjunto"]["requires_architectural_transformation"] is True
    assert reference_manifest["summary"]["requires_transformation"] == 1
    assert reference_manifest["summary"]["lambda_candidates"] == 28


# ---------------------------------------------------------------------------
# Property 3 sobre monolitos sintéticos
# ---------------------------------------------------------------------------

#: Endpoints que se añaden al primer módulo de un árbol sintético: `monolith_trees()` solo produce
#: rutas triviales (Lambda o App Runner), y sin estos el reparto nunca vería `fargate` ni
#: `requires_transformation`. Nombre -> (código, destino esperado, requiere transformación).
EXTRA_ENDPOINTS = {
    "bucle_sin_paginar": (
        "\n\nfrom flask import request\n\n\n"
        "@{bp}.route('/bucle_sin_paginar', methods=['POST'])\n"
        "def bucle_sin_paginar():\n"
        "    total = 0\n"
        "    for fila in Orden.query.all():\n"
        "        total += fila.total\n"
        "    return jsonify({{'total': total}}), 200\n",
        "fargate", False),
    "subida_local": (
        "\n\nfrom flask import request\n\n\n"
        "@{bp}.route('/subida_local', methods=['POST'])\n"
        "def subida_local():\n"
        "    archivo = request.files['archivo']\n"
        "    archivo.save(archivo.filename)\n"
        "    return jsonify({{'ok': True}}), 201\n",
        "lambda", True),
}


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(tree=monolith_trees(), extras=st.lists(st.sampled_from(sorted(EXTRA_ENDPOINTS)), unique=True))
def test_property_3_compute_target_domain_and_summary_partition(tree, extras):
    """
    **Property 3: Dominio de `compute_target` y partición del resumen.**

    Para todo monolito sintético de `monolith_trees()` (con, además, un bucle sin paginar y una
    carga de archivos local en su primer módulo cuando `extras` los incluye): cada endpoint tiene
    `compute_target` exactamente igual a uno de {`lambda`, `fargate`, `app_runner`}, y
    `lambda_candidates + fargate_candidates + app_runner_candidates + requires_transformation` es
    igual a `total_endpoints`, con cada grupo igual al número de endpoints que le corresponde.

    **Validates: Requirements 2.1, 2.5**
    """
    first = tree.modules[0]
    expected_ids: List[str] = [f"{module.name}.{ep.func_name}" for module in tree.modules for ep in module.endpoints]
    expected_ids += [f"{first.name}.{name}" for name in extras]
    with tempfile.TemporaryDirectory(prefix="s01_compute_target_") as scratch_dir:
        scratch = Path(scratch_dir)
        root = tree.write(scratch / "monolith")
        routes = root / "app" / "blueprints" / first.name / "routes.py"
        with routes.open("a", encoding="utf-8", newline="\n") as handle:
            for name in extras:
                handle.write(EXTRA_ENDPOINTS[name][0].format(bp=first.blueprint_var))
        manifest = run_analyzer(root, scratch / "out" / "migration-manifest.json")

    endpoints = endpoints_of(manifest)
    assert sorted(endpoints) == sorted(expected_ids)
    for name in extras:  # los extras sí llegan a los grupos que el árbol solo no ejercita
        _code, target, requires = EXTRA_ENDPOINTS[name]
        endpoint = endpoints[f"{first.name}.{name}"]
        assert (endpoint["compute_target"], endpoint["requires_architectural_transformation"]) == (target, requires)
    assert_target_domain_and_partition(manifest)


# ---------------------------------------------------------------------------
# Regla `temp-filesystem-state` (C01.3; R2.1, R2.4): estado temporal en disco -> fargate
# ---------------------------------------------------------------------------
#
# Ningún fixture de arriba ejercita la segunda regla de Fargate de `classify_with_rule`: un endpoint que
# crea directorios (`os.makedirs`, `tempfile.mkdtemp`, `Path(...).mkdir`) o abre un archivo para
# escribir (`open(..., 'w' | 'a' | 'wb' | 'ab')`) necesita disco entre invocaciones y no cabe en Lambda.
# Sus excepciones: `AP-local-filesystem` (subida de archivos: se transforma a S3, sigue en Lambda) y la
# precedencia del bucle sin paginar (`unbounded-loop` gana). Monolito sintético en `tmp_path`, de solo
# lectura para el Analizador: nunca se ejecuta.

#: Endpoints de `archivos` (todos POST, de modo que el módulo no es de solo lectura y
#: `readonly-public-module` no interviene). Nombre -> (líneas del cuerpo, destino, requiere
#: transformación, regla).
TEMP_FILESYSTEM_ENDPOINTS = {
    # Las cinco señales de `_requires_temp_filesystem_state` -> fargate / temp-filesystem-state.
    "crear_directorio": (
        ("os.makedirs('/tmp/trabajo', exist_ok=True)",),
        "fargate", False, "temp-filesystem-state"),
    "directorio_temporal": (
        ("carpeta = tempfile.mkdtemp()",),
        "fargate", False, "temp-filesystem-state"),
    "crear_carpeta": (
        ("Path('/tmp/trabajo').mkdir(parents=True, exist_ok=True)",),
        "fargate", False, "temp-filesystem-state"),
    "escribir_texto": (
        ("with open('/tmp/salida.txt', 'w') as salida:", "    salida.write('x')"),
        "fargate", False, "temp-filesystem-state"),
    "anexar_texto": (
        ("with open('/tmp/salida.txt', 'a') as salida:", "    salida.write('x')"),
        "fargate", False, "temp-filesystem-state"),
    "escribir_binario": (
        ("with open('/tmp/salida.bin', 'wb') as salida:", "    salida.write(b'x')"),
        "fargate", False, "temp-filesystem-state"),
    "anexar_binario": (
        ("with open('/tmp/salida.bin', 'ab') as salida:", "    salida.write(b'x')"),
        "fargate", False, "temp-filesystem-state"),
    # Leer no es estado temporal: abrir en modo 'r' o sin modo se queda en Lambda.
    "leer_archivo": (
        ("with open('/tmp/salida.txt', 'r') as entrada:", "    entrada.read()"),
        "lambda", False, "default"),
    "leer_archivo_sin_modo": (
        ("with open('/tmp/salida.txt') as entrada:", "    entrada.read()"),
        "lambda", False, "default"),
    # Precedencia: el bucle sin paginar (regla 1) gana a `makedirs` (regla 2).
    "bucle_y_directorio": (
        ("os.makedirs('/tmp/trabajo', exist_ok=True)", "for fila in Orden.query.all():", "    fila.total"),
        "fargate", False, "unbounded-loop"),
    # Excepción: con AP-local-filesystem (`.save()`), `makedirs` no cuenta; es una subida que se
    # transforma a S3 y el endpoint sigue en Lambda con `default`.
    "subida_con_directorio": (
        ("os.makedirs('/tmp/trabajo', exist_ok=True)",
         "request.files['archivo'].save('/tmp/trabajo/archivo.bin')"),
        "lambda", True, "default"),
}


def _write_temp_filesystem_monolith(root: Path) -> Path:
    """Escribe el monolito sintético: un blueprint `archivos` con los endpoints de TEMP_FILESYSTEM_ENDPOINTS."""
    routes = [
        "import os",
        "import tempfile",
        "from pathlib import Path",
        "",
        "from flask import Blueprint, jsonify, request",
        "",
        "archivos_bp = Blueprint('archivos', __name__)",
    ]
    for name, (body, _target, _requires, _rule) in TEMP_FILESYSTEM_ENDPOINTS.items():
        routes += ["", "", f"@archivos_bp.route('/{name}', methods=['POST'])", f"def {name}():"]
        routes += [f"    {line}" for line in body]
        routes += ["    return jsonify({'ok': True}), 200"]
    init = [
        "from flask import Flask",
        "",
        "",
        "def create_app():",
        "    app = Flask(__name__)",
        "    from .blueprints.archivos.routes import archivos_bp",
        "    app.register_blueprint(archivos_bp, url_prefix='/api/archivos')",
        "    return app",
    ]
    for relative, lines in {"app/__init__.py": init, "app/blueprints/archivos/routes.py": routes}.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return root


@pytest.fixture(scope="module")
def temp_filesystem_manifest(tmp_path_factory) -> dict:
    scratch = tmp_path_factory.mktemp("temp-filesystem-state")
    root = _write_temp_filesystem_monolith(scratch / "monolith")
    return run_analyzer(root, scratch / "out" / "migration-manifest.json")


@pytest.mark.parametrize("name", sorted(TEMP_FILESYSTEM_ENDPOINTS))
def test_temp_filesystem_state_rule_decides_the_target_and_is_recorded(temp_filesystem_manifest, name):
    """
    **Validates: Requirements 2.1, 2.4**

    Cada endpoint de `archivos` registra el destino, la transformación y la regla que se esperan:
    las escrituras y la creación de directorios dan `fargate` con `temp-filesystem-state`; leer o
    `AP-local-filesystem` se quedan en `lambda` con `default`; el bucle sin paginar gana con
    `unbounded-loop`.
    """
    _body, target, requires, rule = TEMP_FILESYSTEM_ENDPOINTS[name]
    endpoint = endpoints_of(temp_filesystem_manifest)[f"archivos.{name}"]
    assert (endpoint["compute_target"], endpoint["requires_architectural_transformation"],
            endpoint["compute_target_rule"]) == (target, requires, rule)


def test_temp_filesystem_state_endpoints_are_all_analyzed_and_the_summary_partitions_them(temp_filesystem_manifest):
    """**Validates: Requirements 2.1, 2.5**"""
    assert sorted(endpoints_of(temp_filesystem_manifest)) == sorted(f"archivos.{n}" for n in TEMP_FILESYSTEM_ENDPOINTS)
    summary = temp_filesystem_manifest["summary"]
    fargate = [n for n, (_b, target, _r, _rule) in TEMP_FILESYSTEM_ENDPOINTS.items() if target == "fargate"]
    assert summary["fargate_candidates"] == len(fargate) == 8
    assert summary["requires_transformation"] == 1
    assert_target_domain_and_partition(temp_filesystem_manifest)
