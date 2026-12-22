"""
Property 43 (tarea 22.5; R20.11, R20.12, R20.13): cada ejecucion de MET-1 parte de una base aislada, y el Baseline
entregado parte de una base sin tablas ni datos.

Cada caso se ejecuta sobre una copia nueva de la base de la ejecucion (`CREATE DATABASE ... TEMPLATE`), asi que el
resultado de cada endpoint es el mismo ejecutado solo que dentro de cualquier orden de casos, con altas, cambios y
bajas de por medio. Y en el Baseline entregado ninguna copia contiene tablas, secuencias ni tipos antes de un caso.
Estas pruebas necesitan PostgreSQL_Prueba: sin motor de Docker ni `POSTGRES_TEST_URL` se omiten con el motivo de R7.9.
"""
import json
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings

import environments as env
import functional_cases as fc
import handler_harness as hh
from _test_support.generators import case_orders

pytestmark = pytest.mark.postgres

REPO = Path(__file__).resolve().parents[3]
BASELINE = REPO / "monolith" / "serverless_taller"
#: Altas, cambios, bajas y lecturas de las mismas tablas: si un caso filtrara su estado a otro, el orden importaria.
CASE_IDS = ["clientes.crear_cliente", "clientes.actualizar_cliente", "clientes.eliminar_cliente",
            "clientes.listar_clientes", "clientes.obtener_cliente", "servicios.crear_servicio",
            "servicios.listar_servicios", "transacciones.crear_orden", "transacciones.cancelar_orden",
            "transacciones.listar_ordenes"]
EMPTY = {"tables": [], "sequences": [], "types": []}
CASES = {case["endpoint_id"]: case for case in fc.load_cases()["cases"]}
SEED = fc.load_json(fc.SEED_FILE)
PROPERTY = settings(max_examples=3, deadline=None, suppress_health_check=list(HealthCheck))


def run_case(builder, run, tree, endpoint_id):
    """Resultado comparable de un caso: estado y hojas del cuerpo sin los campos volatiles."""
    case = CASES[endpoint_id]
    token = hh.make_token(fc.resolve_user(SEED, case["auth"]["email"])) if case["auth"] else None
    with builder.case_database(run, CASE_IDS.index(endpoint_id)) as url:
        outcome = hh.run_case(tree, case, url, token)
    assert outcome["failure"] is None, outcome["failure"]
    return outcome["status"], fc.body_subset(fc.parse_body(outcome["body"]), case["expected"]["ignore"])


@pytest.fixture(scope="module")
def corrected_tree(tmp_path_factory):
    tree = tmp_path_factory.mktemp("met1-aislamiento") / "handlers"
    hh.apply_corrections(BASELINE, fc.load_json(REPO / "experiment" / "results" / "handler-corrections.json"), tree)
    return tree


@pytest.fixture(scope="module")
def with_schema(postgres_server, alembic_dir, corrected_tree):
    builder = env.EnvironmentBuilder(postgres_server, SEED, alembic_dir)
    run = builder.prepare("t3", "comun", "with_declared_corrections")
    alone = {endpoint_id: run_case(builder, run, corrected_tree, endpoint_id) for endpoint_id in CASE_IDS}
    yield builder, run, alone
    builder.close()


@pytest.fixture(scope="module")
def baseline_delivered(postgres_server, alembic_dir):
    builder = env.EnvironmentBuilder(postgres_server, SEED, alembic_dir)
    yield builder, builder.prepare("baseline", "entregado", "with_declared_corrections")
    builder.close()


@PROPERTY
@given(order=case_orders(CASE_IDS))
def test_property_43_a_case_gives_the_same_result_alone_and_in_any_order(with_schema, corrected_tree, order):
    builder, run, alone = with_schema
    in_order = {endpoint_id: run_case(builder, run, corrected_tree, endpoint_id) for endpoint_id in order}
    assert in_order == alone


def test_two_executions_over_the_same_input_give_the_same_results(with_schema, corrected_tree):
    builder, run, alone = with_schema
    repeated = {endpoint_id: run_case(builder, run, corrected_tree, endpoint_id) for endpoint_id in reversed(CASE_IDS)}
    assert json.dumps(repeated, sort_keys=True) == json.dumps(alone, sort_keys=True)


def test_a_change_made_by_one_case_is_not_visible_to_the_next_nor_to_the_run_database(with_schema, corrected_tree):
    builder, run, _ = with_schema
    created = run_case(builder, run, corrected_tree, "clientes.crear_cliente")
    assert created[0] == 201 and created[1]["datos.id"] == 4
    listed = run_case(builder, run, corrected_tree, "clientes.listar_clientes")
    assert listed[1]["datos.total"] == 3
    assert env.query(run.url, 'SELECT count(*) FROM "clientes"')[0][0] == 3


@PROPERTY
@given(order=case_orders(CASE_IDS))
def test_property_43_the_baseline_delivered_database_has_no_tables_sequences_or_data_before_each_case(
        baseline_delivered, corrected_tree, order):
    builder, run = baseline_delivered
    assert run.database["has_schema"] is False and run.database["tables"] == 0 and run.database["seed_loaded"] is False
    for endpoint_id in order:
        case = CASES[endpoint_id]
        with builder.case_database(run, CASE_IDS.index(endpoint_id)) as url:
            assert env.catalog_objects(url) == EMPTY
            token = hh.make_token(fc.resolve_user(SEED, case["auth"]["email"])) if case["auth"] else None
            outcome = hh.run_case(corrected_tree, case, url, token)
            assert outcome["failure"]["kind"] == "postgres_error" and "does not exist" in outcome["failure"]["message"]
            assert env.catalog_objects(url) == EMPTY
    assert env.catalog_objects(run.url) == EMPTY