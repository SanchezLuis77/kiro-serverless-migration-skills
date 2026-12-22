"""
Pruebas de los casos funcionales de MET-1 (tarea 22.4; R20.3, R20.5).
  - hay 29 casos y sus ids coinciden con los del manifiesto, en el mismo orden;
  - cada caso describe un evento de API Gateway coherente con el manifiesto y nombra una funcion que existe en el handler
    del Baseline; el usuario del caso existe en los datos de partida con el rol que exige el endpoint;
  - los datos de partida son coherentes (claves foraneas, totales de las ordenes) y se cargan con SQLAlchemy Core;
  - `expected.json` guarda los hashes del monolito, del manifiesto, de los casos y de los datos de partida, y todos
    coinciden con los archivos actuales;
  - `derive_expected_cases.py` es determinista: dos ejecuciones dan el mismo archivo, igual al versionado (necesita las
    dependencias del monolito; sin ellas se omite con el motivo).
"""
import ast
import datetime
import decimal
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
REPO = SCRIPTS.parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


fc = _load("functional_cases")
seed_module = _load("functional_seed")
run_info = _load("run_info")

CASES = fc.load_cases()
SEED = fc.load_json(fc.SEED_FILE)
EXPECTED = fc.load_expected()
MANIFEST = fc.load_json(fc.MANIFEST_FILE)
ENDPOINTS = {e["id"]: e for module in MANIFEST["modules"] for e in module["endpoints"]}
CASE_BY_ID = {case["endpoint_id"]: case for case in CASES["cases"]}
BASELINE = REPO / "monolith" / "serverless_taller"
EVENT_KEYS = {"httpMethod", "path", "headers", "queryStringParameters", "pathParameters", "body"}


def test_there_are_29_cases_with_the_manifest_ids_in_order():
    ids = [case["endpoint_id"] for case in CASES["cases"]]
    assert len(ids) == 29
    assert ids == fc.manifest_endpoint_ids()
    assert len(set(ids)) == 29


def test_cases_record_the_manifest_hash_and_the_postgres_image():
    assert CASES["monolith_manifest_sha256"] == fc.manifest_sha256()
    assert CASES["postgres_image"] == run_info.postgres_image()


@pytest.mark.parametrize("endpoint_id", sorted(CASE_BY_ID))
def test_each_case_matches_its_manifest_endpoint(endpoint_id):
    case, endpoint = CASE_BY_ID[endpoint_id], ENDPOINTS[endpoint_id]
    event = case["event"]
    assert set(event) == EVENT_KEYS
    assert event["httpMethod"] == endpoint["method"]
    template = re.sub(r"\\\{[^}]+\\\}", "([^/]+)", re.escape(endpoint["path"]))
    found = re.fullmatch(template, event["path"])
    assert found, f"{event['path']} no corresponde a {endpoint['path']}"
    if found.groups():
        assert list(event["pathParameters"].values()) == list(found.groups())
    else:
        assert event["pathParameters"] is None
    if event["body"] is not None:
        json.loads(event["body"])
        assert event["headers"].get("Content-Type") == "application/json"
    assert isinstance(case["expected"]["ignore"], list)


@pytest.mark.parametrize("endpoint_id", sorted(CASE_BY_ID))
def test_each_case_authenticates_with_the_role_the_endpoint_requires(endpoint_id):
    case, endpoint = CASE_BY_ID[endpoint_id], ENDPOINTS[endpoint_id]
    if not endpoint["auth_required"]:
        assert case["auth"] is None
        return
    user = fc.resolve_user(SEED, case["auth"]["email"])
    if endpoint["admin_required"]:
        assert user["rol"] == "admin"


@pytest.mark.parametrize("endpoint_id", sorted(CASE_BY_ID))
def test_each_case_names_a_function_that_exists_in_the_baseline_handler(endpoint_id):
    case = CASE_BY_ID[endpoint_id]
    assert case["handler_module"] == f"functions/{endpoint_id.split('.')[0]}/handler.py"
    tree = ast.parse((BASELINE / case["handler_module"]).read_text(encoding="utf-8"))
    functions = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    assert case["handler_function"] in functions


def test_seed_rows_are_consistent():
    tables = SEED["tables"]
    assert SEED["load_order"] == ["usuarios", "clientes", "servicios", "ordenes_trabajo", "detalles_orden"]
    assert set(SEED["load_order"]) == set(tables)
    ids = {name: {row["id"] for row in rows} for name, rows in tables.items()}
    for name, rows in tables.items():
        assert len(ids[name]) == len(rows), f"ids repetidos en {name}"
    for order in tables["ordenes_trabajo"]:
        assert order["cliente_id"] in ids["clientes"]
        assert order["tecnico_id"] in ids["usuarios"]
        lines = [d for d in tables["detalles_orden"] if d["orden_id"] == order["id"]]
        total = sum(decimal.Decimal(d["precio_unitario"]) * d["cantidad"] for d in lines)
        assert decimal.Decimal(order["total"]) == total, order["numero_orden"]
    for line in tables["detalles_orden"]:
        assert line["orden_id"] in ids["ordenes_trabajo"] and line["servicio_id"] in ids["servicios"]
    emails = [row["email"] for row in tables["usuarios"]]
    assert len(set(emails)) == len(emails) and set(SEED["passwords"]) == set(emails)


def test_seed_loads_with_sqlalchemy_core_and_converts_types():
    sa = pytest.importorskip("sqlalchemy")
    metadata = sa.MetaData()
    tables = {
        "t": sa.Table("t", metadata, sa.Column("id", sa.Integer, primary_key=True), sa.Column("when", sa.DateTime),
                      sa.Column("price", sa.Numeric(10, 2)), sa.Column("hours", sa.Float)),
    }
    seed = {"load_order": ["t"], "tables": {"t": [{"id": 1, "when": "2025-06-01T08:00:00", "price": "180000.00",
                                                    "hours": 2.0}]}}
    engine = sa.create_engine("sqlite://")
    metadata.create_all(engine)
    with engine.begin() as connection:
        assert seed_module.load_seed(connection, tables, seed) == {"t": 1}
        row = connection.execute(sa.select(tables["t"])).one()
    assert row.when == datetime.datetime(2025, 6, 1, 8, 0, 0)
    assert row.price == decimal.Decimal("180000.00") and row.hours == 2.0


def test_seed_rejects_a_column_the_table_does_not_have_and_a_missing_table():
    sa = pytest.importorskip("sqlalchemy")
    metadata = sa.MetaData()
    tables = {"t": sa.Table("t", metadata, sa.Column("id", sa.Integer, primary_key=True))}
    engine = sa.create_engine("sqlite://")
    metadata.create_all(engine)
    with engine.begin() as connection:
        with pytest.raises(seed_module.SeedError, match="columnas"):
            seed_module.load_seed(connection, tables, {"load_order": ["t"], "tables": {"t": [{"id": 1, "x": 2}]}})
        with pytest.raises(seed_module.SeedError, match="no tiene la tabla"):
            seed_module.load_seed(connection, tables, {"load_order": ["u"], "tables": {"u": []}})


def test_expected_json_hashes_match_the_current_files():
    assert EXPECTED["monolith_sha256"] == fc.monolith_sha256()
    assert EXPECTED["monolith_manifest_sha256"] == fc.manifest_sha256()
    assert EXPECTED["cases_sha256"] == fc.file_sha256(fc.CASES_FILE)
    assert EXPECTED["seed_sha256"] == fc.file_sha256(fc.SEED_FILE)


def test_expected_json_has_an_entry_per_case_and_every_case_succeeds_in_the_monolith():
    assert list(EXPECTED["expected"]) == fc.manifest_endpoint_ids()
    for endpoint_id, entry in EXPECTED["expected"].items():
        assert entry["status"] in (200, 201), endpoint_id
        assert entry["body_subset"].get("ok") is True, endpoint_id
        assert not any(fc.is_ignored(path, CASE_BY_ID[endpoint_id]["expected"]["ignore"])
                       for path in entry["body_subset"]), endpoint_id


def _derive(output):
    return subprocess.run([sys.executable, str(SCRIPTS / "derive_expected_cases.py"), "--output", str(output)],
                          capture_output=True, text=True, timeout=600)


def test_derive_expected_cases_is_deterministic_and_matches_the_committed_file(tmp_path):
    for module in ("flask_sqlalchemy", "flask_bcrypt", "flask_migrate", "flask_jwt_extended", "marshmallow", "dotenv"):
        pytest.importorskip(module, reason=f"derive_expected_cases.py necesita {module} (requirements-dev.txt)")
    first, second = tmp_path / "primera.json", tmp_path / "segunda.json"
    for target in (first, second):
        done = _derive(target)
        assert done.returncode == 0, done.stderr[-2000:]
    assert first.read_bytes() == second.read_bytes()
    assert json.loads(first.read_text(encoding="utf-8")) == EXPECTED