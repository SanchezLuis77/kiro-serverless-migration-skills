"""
Pruebas del Medidor de MET-1 (tarea 22.5; R20.2 a R20.9, R20.12, R20.13, R20.15, R20.17).

Sin Docker (arbol de handlers sintetico y dobles del Entorno y del arnes):
  - tres comprobaciones estaticas por endpoint con la linea de evidencia; solo los que pasan las tres llegan a la
    dinamica (R20.2); funcional = estatica y dinamica (R20.4);
  - el mismo procedimiento, hash del monolito, imagen, reglas y casos para ambos tratamientos, que difieren solo en el
    Entorno (R20.5); cada archivo por tratamiento tiene exactamente cuatro `runs` en orden fijo (R20.12, R20.17);
  - sin PostgreSQL_Prueba las cuatro ejecuciones son `no medido` (R20.9); un Entorno mal preparado aborta la ejecucion.
Con PostgreSQL_Prueba (marcador `postgres`):
  - el esquema de T3 (Entorno_Entregado) y el de ambos tratamientos (Entorno_Comun) sale de la revision de Alembic del
    Skill 02 sin editar, con el mismo `alembic_revision_sha256` y `schema_fingerprint` y los mismos datos de partida; el
    Baseline entregado parte de una base sin tablas ni datos y una base mal preparada aborta (R20.6, R20.13);
  - un endpoint que falla por diferencia modelo-esquema es no funcional y deja `schema_diff`, sin tocar esquema ni
    handler (R20.15); la medicion no ejecuta ningun comando `aws` (R20.8).
"""
import contextlib
import copy
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

import environments as env
import functional_cases as fc
import functional_figures as figures
import handler_harness as harness
import measure_functional_coverage as mfc
import run_info

REPO = Path(__file__).resolve().parents[3]
EXPECTED_RUNS = [("entregado", "with_declared_corrections"), ("entregado", "as_delivered"),
                 ("comun", "with_declared_corrections"), ("comun", "as_delivered")]
RUN_BLOCK = {"commit": "a" * 40, "date": "2026-12-23", "python": "3.11.9", "postgres_image": "postgres:15.4",
             "tools": {"cfn-lint": None, "sam": None, "aws": None, "docker": {"client": None, "engine": None}}}
RULE_BLOCK = {"file": "experiment/EXPERIMENT_DESIGN.md", "commit": "b" * 40, "section_sha256": "c" * 64}

DEMO_HANDLER = '''\
from shared.db import DBSession
from shared.response import ok, error, get_body


def handler(event, context):
    return ok(None)


def _good(event):
    try:
        datos = schema.load(get_body(event))
    except ValidationError as e:
        return error("invalido", 422)
    with DBSession() as session:
        session.query(Cosa).all()
    return ok(datos)


def _no_db(event):
    datos = schema.load(get_body(event))
    return ok(datos)


def _no_validation(event):
    nombre = event.get("x")
    with DBSession() as session:
        session.add(nombre)
    return ok(None)


def _no_response(event):
    datos = schema.load(get_body(event))
    with DBSession() as session:
        session.add(datos)
    return "hecho"


def _no_input(event):
    with DBSession() as session:
        session.query(Cosa).count()
    return ok(1)


def _dict_response(event):
    claims, err = requerir_jwt(event)
    if err:
        return err
    with DBSession() as session:
        session.query(Cosa).all()
    return {"statusCode": 200, "body": "{}"}
'''
DEMO_FUNCTIONS = ["_good", "_no_db", "_no_validation", "_no_response", "_no_input", "_dict_response"]
PASSING = {"demo._good", "demo._no_input", "demo._dict_response"}
DEMO_DB = "x = 1\ny = 2\n"
DEMO_DIFF = "--- a/shared/db.py\n+++ b/shared/db.py\n@@ -1,2 +1,2 @@\n-x = 1\n+x = 5\n y = 2\n"
OK_RESPONSE = {"status": 200, "body": json.dumps({"ok": True}), "failure": None, "schema_diff": []}


def _event():
    return {"httpMethod": "GET", "path": "/demo", "headers": {}, "queryStringParameters": None,
            "pathParameters": None, "body": None}


class Demo:
    """Arbol de handlers sintetico con sus casos, resultado esperado, datos de partida y correccion."""

    def __init__(self, root: Path):
        self.root = root / "handlers"
        (self.root / "functions" / "demo").mkdir(parents=True)
        (self.root / "shared").mkdir()
        (self.root / "functions" / "demo" / "handler.py").write_text(DEMO_HANDLER, encoding="utf-8")
        (self.root / "shared" / "db.py").write_text(DEMO_DB, encoding="utf-8")
        self.cases = [{"endpoint_id": f"demo.{name}", "handler_module": "functions/demo/handler.py",
                       "handler_function": name, "event": _event(),
                       "auth": {"email": "admin@taller.com"} if name == "_dict_response" else None,
                       "expected": {"ignore": []}} for name in DEMO_FUNCTIONS]
        self.expected = {case["endpoint_id"]: {"status": 200, "body_subset": {"ok": True}} for case in self.cases}
        self.seed = {"tables": {"usuarios": [{"id": 1, "rol": "admin", "email": "admin@taller.com"}]}}
        self.corrections = {"target": "monolith/serverless_taller/shared/db.py", "diff": DEMO_DIFF,
                            "diff_sha256": hashlib.sha256(DEMO_DIFF.encode("utf-8")).hexdigest()}
        self.files = {}
        for name, value in (("cases", {"cases": self.cases}), ("expected", {"expected": self.expected}),
                            ("seed", self.seed), ("corrections", self.corrections)):
            self.files[name] = root / f"{name}.json"
            self.files[name].write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def demo(tmp_path):
    return Demo(tmp_path)


class FakeBuilder:
    """Constructor de Entornos sin PostgreSQL: registra lo que se le pide."""

    def __init__(self, server=None, seed=None, alembic_dir=None, abort=()):
        self.prepared, self.case_databases, self.abort = [], [], tuple(abort)

    def prepare(self, treatment, environment, variant):
        if (treatment, environment) in self.abort:
            raise env.EnvironmentAborted("la base no esta vacia")
        self.prepared.append((treatment, environment, variant))
        schema = env.has_schema(treatment, environment)
        database = {"has_schema": schema, "alembic_revision_sha256": "r" * 64 if schema else None,
                    "schema_fingerprint": ("f1" if schema else "f0") * 32, "seed_loaded": schema,
                    "tables": 5 if schema else 0}
        return env.PreparedRun(f"base_{len(self.prepared)}", "url", treatment, environment, variant, database)

    @contextlib.contextmanager
    def case_database(self, run, number):
        self.case_databases.append((run.name, number))
        yield f"url_caso_{number}"

    def close(self):
        pass


class FakeRunner:
    def __init__(self, response=None):
        self.calls, self.response = [], response or OK_RESPONSE

    def __call__(self, tree, case, url, token=None, diagnose_schema=False, **kwargs):
        self.calls.append((Path(tree), case["endpoint_id"], url, token is not None, diagnose_schema))
        return copy.deepcopy(self.response)


def _measure(demo, treatment, runner=None, builder=None, **kwargs):
    builder = builder or FakeBuilder()
    runner = runner or FakeRunner()
    payload = mfc.measure_treatment(
        treatment=treatment, handlers_root=demo.root, server=None, alembic_dir=None, run=RUN_BLOCK, rule=RULE_BLOCK,
        runner=runner, builder_factory=lambda server, seed, alembic: builder, cases_path=demo.files["cases"],
        seed_path=demo.files["seed"], expected_path=demo.files["expected"],
        corrections_path=demo.files["corrections"], **kwargs)
    return payload, builder, runner


# --- Precondicion estatica (R20.2) ---------------------------------------------------------------
def _line_of(text, needle):
    return next(number for number, line in enumerate(text.splitlines(), 1) if needle in line)


def test_static_checks_are_three_independent_checks_with_their_evidence_line(demo):
    handler = demo.root / "functions" / "demo" / "handler.py"
    text = handler.read_text(encoding="utf-8")
    good = mfc.static_checks(handler, "_good")
    assert set(good) == {"input_validation", "db_access", "http_response"}
    assert all(good[check]["ok"] for check in good)
    assert good["input_validation"]["line"] == _line_of(text, "schema.load(get_body(event))")
    assert good["db_access"]["line"] == _line_of(text, "with DBSession() as session:")
    assert good["http_response"]["line"] == _line_of(text, 'return error("invalido", 422)')
    assert "DBSession" in good["db_access"]["evidence"]


@pytest.mark.parametrize("function, failing", [("_no_db", "db_access"), ("_no_validation", "input_validation"),
                                               ("_no_response", "http_response")])
def test_each_static_check_fails_on_its_own(demo, function, failing):
    result = mfc.static_checks(demo.root / "functions" / "demo" / "handler.py", function)
    assert [check for check, value in result.items() if not value["ok"]] == [failing]
    assert result[failing]["line"] is None and result[failing]["evidence"]


def test_an_endpoint_without_inputs_and_a_dict_response_pass_their_checks(demo):
    handler = demo.root / "functions" / "demo" / "handler.py"
    assert mfc.static_checks(handler, "_no_input")["input_validation"]["evidence"].startswith("sin entradas")
    dict_result = mfc.static_checks(handler, "_dict_response")
    assert all(value["ok"] for value in dict_result.values())


def test_a_missing_function_or_a_file_that_does_not_compile_fails_all_three_with_the_reason(demo):
    handler = demo.root / "functions" / "demo" / "handler.py"
    missing = mfc.static_checks(handler, "_no_existe")
    assert not any(value["ok"] for value in missing.values()) and "_no_existe" in missing["db_access"]["evidence"]
    broken = demo.root / "functions" / "demo" / "roto.py"
    broken.write_text("def _x(:\n", encoding="utf-8")
    result = mfc.static_checks(broken, "_x")
    assert not any(value["ok"] for value in result.values()) and "no compila" in result["db_access"]["evidence"]
    assert not any(v["ok"] for v in mfc.static_checks(demo.root / "no-existe.py", "_x").values())


def test_only_endpoints_that_pass_the_three_static_checks_reach_the_dynamic_check(demo, tmp_path):
    runner = FakeRunner()
    run = mfc.measure_run(treatment="t3", environment="comun", variant="as_delivered", handlers_root=demo.root,
                          cases=demo.cases, expected=demo.expected, seed=demo.seed, builder=FakeBuilder(),
                          corrections=demo.corrections, workdir=tmp_path, runner=runner)
    assert {call[1] for call in runner.calls} == PASSING
    assert run["functional"] == 3 and run["percent"] == figures.percent(3)
    skipped = [e for e in run["endpoints"] if e["id"] not in PASSING]
    assert len(skipped) == 3 and all(e["dynamic"] is None and e["functional"] is False for e in skipped)
    assert {e["failure"]["kind"] for e in skipped} == {"static_check_failed"}
    assert all("no pasa la precondicion estatica" in e["failure"]["message"] for e in skipped)


def test_an_endpoint_is_functional_only_if_static_and_dynamic_pass(demo, tmp_path):
    different = {"status": 200, "body": json.dumps({"ok": False}), "failure": None, "schema_diff": []}
    run = mfc.measure_run(treatment="t3", environment="comun", variant="as_delivered", handlers_root=demo.root,
                          cases=demo.cases, expected=demo.expected, seed=demo.seed, builder=FakeBuilder(),
                          corrections=demo.corrections, workdir=tmp_path, runner=FakeRunner(different))
    assert run["functional"] == 0
    good = next(e for e in run["endpoints"] if e["id"] == "demo._good")
    assert good["static"]["db_access"]["ok"] and good["dynamic"]["ok"] is False and good["functional"] is False
    assert good["failure"]["kind"] == "response_mismatch"
    assert good["failure"]["diff"] == [{"path": "ok", "expected": True, "actual": False}]


def test_each_failure_kind_is_classified(demo, tmp_path):
    outcomes = {
        "import": {"status": None, "body": None, "schema_diff": [], "failure": {
            "kind": "import_error", "class": "SyntaxError", "message": "invalid syntax", "traceback": "tb"}},
        "postgres": {"status": 500, "body": "{}", "failure": {"kind": "postgres_error", "class": "UndefinedTable",
                                                                "message": 'relation "usuarios" does not exist'},
                     "schema_diff": [{"table": "usuarios", "problem": "tabla ausente en la base"}]},
    }
    expected = {"status": 200, "body_subset": {"ok": True}}
    comparison = fc.compare_response(expected, outcomes["import"]["status"], None)
    failure = mfc.classify_failure(outcomes["import"], comparison, True)
    assert failure["kind"] == "import_error" and failure["message"] == "SyntaxError: invalid syntax"
    comparison = fc.compare_response(expected, 500, "{}")
    with_diagnosis = mfc.classify_failure(outcomes["postgres"], comparison, True)
    assert with_diagnosis["kind"] == "postgres_error" and with_diagnosis["schema_diff"][0]["table"] == "usuarios"
    assert "schema_diff" not in mfc.classify_failure(outcomes["postgres"], comparison, False)
    assert mfc.classify_failure({"status": 500, "body": "{}", "failure": None}, comparison, True)["kind"] == "response_mismatch"


def test_the_corrected_variant_runs_on_a_copy_and_the_delivered_variant_on_the_original(demo, tmp_path):
    runner = FakeRunner()
    for variant in ("with_declared_corrections", "as_delivered"):
        mfc.measure_run(treatment="t3", environment="comun", variant=variant, handlers_root=demo.root,
                        cases=demo.cases[:1], expected=demo.expected, seed=demo.seed, builder=FakeBuilder(),
                        corrections=demo.corrections, workdir=tmp_path, runner=runner)
    corrected, delivered = runner.calls
    assert delivered[0] == demo.root and corrected[0] != demo.root and corrected[4] is True and delivered[4] is False
    assert (demo.root / "shared" / "db.py").read_text(encoding="utf-8") == DEMO_DB
    assert "x = 5" in (corrected[0] / "shared" / "db.py").read_text(encoding="utf-8")


# --- Mismo procedimiento y cuatro ejecuciones por tratamiento (R20.5, R20.12, R20.17) -----------------
def test_both_treatments_use_the_same_procedure_cases_image_and_monolith_hash(demo):
    (t3, t3_builder, t3_runner), (base, base_builder, base_runner) = _measure(demo, "t3"), _measure(demo, "baseline")
    for key in ("monolith_manifest_sha256", "postgres_image", "rule", "corrections", "total_endpoints",
                "threshold_percent", "threshold_min_endpoints", "metric", "handlers_tree_sha256"):
        assert t3[key] == base[key], key
    assert t3["monolith_manifest_sha256"] == fc.manifest_sha256() and t3["postgres_image"] == run_info.postgres_image()
    assert [call[1:3] for call in t3_runner.calls] == [call[1:3] for call in base_runner.calls]
    assert t3_builder.case_databases == base_builder.case_databases
    summary = lambda payload: [[(e["id"], e["static"], e["functional"]) for e in r["endpoints"]] for r in payload["runs"]]
    assert summary(t3) == summary(base)


def test_the_treatments_differ_only_in_the_environment_database(demo):
    (t3, _, _), (base, _, _) = _measure(demo, "t3"), _measure(demo, "baseline")
    databases = lambda payload: {(r["environment"], r["variant"]): r["database"] for r in payload["runs"]}
    differing = {key for key in databases(t3) if databases(t3)[key] != databases(base)[key]}
    assert differing == {("entregado", "with_declared_corrections"), ("entregado", "as_delivered")}
    assert all(databases(base)[key]["has_schema"] is False and databases(base)[key]["tables"] == 0 for key in differing)
    assert all(databases(t3)[key]["has_schema"] is True for key in differing)


def test_each_file_has_exactly_four_runs_in_fixed_order_and_is_a_valid_result(demo):
    t3, _, _ = _measure(demo, "t3")
    base, _, _ = _measure(demo, "baseline")
    for payload in (t3, base):
        assert [(r["environment"], r["variant"]) for r in payload["runs"]] == EXPECTED_RUNS
        assert payload["status"] == "medido" and payload["metric"] == "MET-1"
        assert run_info.validate_result(payload) == []
    rows = figures.build_figures(t3, base)
    assert [row["n"] for row in rows] == list(range(1, 9)) and all("functional" in row for row in rows)


def test_without_postgres_the_four_runs_are_not_measured_and_carry_no_figures():
    payload = mfc.unmeasured_result("t3", "motor de Docker sin iniciar", RUN_BLOCK, RULE_BLOCK)
    assert payload["status"] == "no medido" and payload["reason"] == "motor de Docker sin iniciar"
    assert [(r["environment"], r["variant"]) for r in payload["runs"]] == EXPECTED_RUNS
    assert all(r["status"] == "no medido" and r["reason"] and "functional" not in r and "percent" not in r
               for r in payload["runs"])
    assert run_info.validate_result(payload) == []
    other = mfc.unmeasured_result("baseline", "motor de Docker sin iniciar", RUN_BLOCK, RULE_BLOCK)
    summary = figures.summarize(payload, other, RUN_BLOCK)
    assert summary["status"] == "no medido" and "threshold_met_on_principal" not in summary


def test_an_environment_that_cannot_be_prepared_aborts_its_run_and_is_not_counted(demo):
    payload, builder, runner = _measure(demo, "baseline", builder=FakeBuilder(abort=[("baseline", "entregado")]))
    aborted = [r for r in payload["runs"] if r["environment"] == "entregado"]
    assert all(r["status"] == "no medido" and "Entorno no preparado" in r["reason"] and "functional" not in r
               for r in aborted)
    assert not any("entregado" in str(call) for call in builder.prepared)
    assert payload["status"] == "no medido" and "entregado/as_delivered" in payload["reason"]
    assert run_info.validate_result(payload) == []


# --- Procedencia y resumen de las ocho cifras (R20.10, R20.16, R20.17) ----------------------------
def test_provenance_labels_come_from_the_origin_of_each_handler_file(demo):
    cases = [dict(case, handler_module=f"functions/{name}/handler.py", endpoint_id=f"{name}.x")
             for name, case in zip(("auth", "clientes", "servicios", "reportes", "transacciones"), demo.cases)]
    document = {"commit": "a" * 40, "artifacts": [
        {"path": "functions/auth/handler.py", "origin": "baseline_reused"},
        {"path": "salida/functions/clientes/handler.py", "origin": "skill_script", "skill": "skill-04-uploads"},
        {"path": "functions\\servicios\\handler.py", "origin": "edited", "diff_sha256": "d" * 64},
        {"path": "functions/reportes/handler.py", "origin": "kiro_session"},
        {"path": "functions/transacciones/handler.py", "origin": "desconocido"}]}
    assert mfc.provenance_labels(cases, document) == {
        "auth.x": "baseline_reused", "clientes.x": "skill", "servicios.x": "kiro_session", "reportes.x": "kiro_session"}
    assert mfc.provenance_labels(cases, {"artifacts": []}) == {}


def test_each_endpoint_carries_its_provenance_label_and_the_baseline_has_none(demo):
    labels = {case["endpoint_id"]: "baseline_reused" for case in demo.cases[:2]}
    t3, _, _ = _measure(demo, "t3", provenance=labels)
    base, _, _ = _measure(demo, "baseline")
    found = {e["id"]: e["provenance"] for e in t3["runs"][0]["endpoints"]}
    assert found["demo._good"] == found["demo._no_db"] == "baseline_reused" and found["demo._no_input"] is None
    assert {e["provenance"] for r in base["runs"] for e in r["endpoints"]} == {None}


def test_the_summary_program_writes_the_eight_figures_from_the_two_files_without_new_measurements(demo, tmp_path):
    for treatment in ("t3", "baseline"):
        payload, _, _ = _measure(demo, treatment)
        run_info.write_result(tmp_path / f"functional-coverage-{treatment}.json", payload)
    assert figures.main(["--results-dir", str(tmp_path)]) == 0
    summary = json.loads((tmp_path / "functional-coverage-summary.json").read_text(encoding="utf-8"))
    assert summary["metric"] == "MET-1" and summary["status"] == "medido" and run_info.validate_result(summary) == []
    assert [row["n"] for row in summary["figures"]] == list(range(1, 9))
    assert [row["role"] for row in summary["figures"]] == ["principal", "comparable"] + ["control"] * 6
    assert all(row["functional"] == 3 for row in summary["figures"])
    assert summary["threshold_met_on_principal"] is False and summary["baseline_common_ge_t3"] is True
    assert summary["improvement"]["absolute_endpoints"] == 0 and summary["improvement"]["relative_percent"] == 0.0


def test_the_summary_program_reports_not_measured_when_a_file_is_not_measured(tmp_path):
    for treatment in ("t3", "baseline"):
        payload = mfc.unmeasured_result(treatment, "motor de Docker sin iniciar", RUN_BLOCK, RULE_BLOCK)
        run_info.write_result(tmp_path / f"functional-coverage-{treatment}.json", payload)
    assert figures.main(["--results-dir", str(tmp_path), "--output", str(tmp_path / "resumen.json")]) == 0
    summary = json.loads((tmp_path / "resumen.json").read_text(encoding="utf-8"))
    assert summary["status"] == "no medido" and "1, 2, 3, 4, 5, 6, 7, 8" in summary["reason"]
    assert not {"threshold_met_on_principal", "improvement", "baseline_common_ge_t3"} & set(summary)


# --- Con PostgreSQL_Prueba ----------------------------------------------------------------------
TABLE_ROWS = {"usuarios": 3, "clientes": 3, "servicios": 4, "ordenes_trabajo": 4, "detalles_orden": 6}


def _count(url, table):
    return env.query(url, f'SELECT count(*) FROM "{table}"')[0][0]


def _empty_fingerprint(server):
    server.create_database("vacia_para_huella", template="template0")
    try:
        return env.schema_fingerprint(server.url_for("vacia_para_huella"))
    finally:
        server.drop_database("vacia_para_huella")


@pytest.mark.postgres
def test_schema_comes_from_the_unedited_alembic_revision_and_the_baseline_delivered_database_is_empty(
        postgres_server, alembic_dir):
    revision_file = alembic_dir / "versions" / "0001_initial.py"
    before = revision_file.read_bytes()
    builder = env.EnvironmentBuilder(postgres_server, fc.load_json(fc.SEED_FILE), alembic_dir)
    try:
        t3 = builder.prepare("t3", "entregado", "with_declared_corrections")
        t3_common = builder.prepare("t3", "comun", "as_delivered")
        base_common = builder.prepare("baseline", "comun", "with_declared_corrections")
        base_delivered = builder.prepare("baseline", "entregado", "as_delivered")
        revision = fc.file_sha256(revision_file)
        for run in (t3, t3_common, base_common):
            assert run.database["alembic_revision_sha256"] == revision
            assert run.database["has_schema"] and run.database["seed_loaded"] and run.database["tables"] == 5
            assert {table: _count(run.url, table) for table in TABLE_ROWS} == TABLE_ROWS
        assert len({run.database["schema_fingerprint"] for run in (t3, t3_common, base_common)}) == 1
        assert base_delivered.database == {"has_schema": False, "alembic_revision_sha256": None, "seed_loaded": False,
                                           "schema_fingerprint": _empty_fingerprint(postgres_server), "tables": 0}
        assert env.catalog_objects(base_delivered.url) == {"tables": [], "sequences": [], "types": []}
        assert base_delivered.database["schema_fingerprint"] != t3.database["schema_fingerprint"]
    finally:
        builder.close()
    assert revision_file.read_bytes() == before


@pytest.mark.postgres
def test_a_badly_prepared_database_aborts_the_baseline_delivered_run(postgres_server, demo, tmp_path):
    class Poisoned:
        def __init__(self, inner):
            self.inner = inner

        def create_database(self, name, template=None):
            import sqlalchemy as sa

            url = self.inner.create_database(name, template=template)
            if name.startswith("entorno_baseline_entregado"):
                engine = sa.create_engine(url)
                with engine.begin() as connection:
                    connection.execute(sa.text("CREATE TABLE intruso (id integer)"))
                engine.dispose()
            return url

        def drop_database(self, name):
            self.inner.drop_database(name)

    builder = env.EnvironmentBuilder(Poisoned(postgres_server), fc.load_json(fc.SEED_FILE), None)
    try:
        with pytest.raises(env.EnvironmentAborted, match="intruso"):
            builder.prepare("baseline", "entregado", "as_delivered")
        run = mfc.measure_run(treatment="baseline", environment="entregado", variant="with_declared_corrections",
                              handlers_root=demo.root, cases=demo.cases, expected=demo.expected, seed=demo.seed,
                              builder=builder, corrections=demo.corrections, workdir=tmp_path, runner=FakeRunner())
        assert run["status"] == "no medido" and "Entorno no preparado" in run["reason"] and "functional" not in run
    finally:
        builder.close()


MODELS_DB = '''\
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class DBSession:
    def __enter__(self):
        self.engine = create_engine(os.environ["DATABASE_URL"])
        self.session = sessionmaker(bind=self.engine)()
        return self.session

    def __exit__(self, exc_type, exc, tb):
        self.session.rollback() if exc_type else self.session.commit()
        self.session.close()
        self.engine.dispose()
        return False
'''
MODELS_MODELS = '''\
from sqlalchemy import Column, Integer, String
from shared.db import Base


class Cliente(Base):
    __tablename__ = "clientes"
    id = Column(Integer, primary_key=True)
    nombre = Column(String(100))
    apodo = Column(String(50))
'''
MODELS_HANDLER = '''\
import json
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from shared.db import DBSession
from shared.models import Cliente

logger = logging.getLogger(__name__)


def ok(datos):
    return {"statusCode": 200, "body": json.dumps({"ok": True, "datos": datos})}


def error(mensaje, codigo):
    return {"statusCode": codigo, "body": json.dumps({"ok": False, "error": mensaje})}


def handler(event, context):
    try:
        return _listar(event)
    except Exception:
        logger.exception("fallo")
        return error("Error interno", 500)


def _listar(event):
    if not isinstance(event, dict):
        return error("evento invalido", 400)
    with DBSession() as session:
        return ok([c.nombre for c in session.query(Cliente).order_by(Cliente.id).all()])
'''


@pytest.mark.postgres
def test_a_model_schema_difference_is_not_functional_and_leaves_schema_and_handler_untouched(
        postgres_server, alembic_dir, tmp_path):
    root = tmp_path / "handlers"
    for name, text in (("shared/db.py", MODELS_DB), ("shared/models.py", MODELS_MODELS),
                       ("functions/clientes/handler.py", MODELS_HANDLER)):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    case = {"endpoint_id": "clientes.listar_clientes", "handler_module": "functions/clientes/handler.py",
            "handler_function": "_listar", "event": _event(), "auth": None, "expected": {"ignore": []}}
    expected = {case["endpoint_id"]: {"status": 200, "body_subset": {"ok": True, "datos[0]": "Diaz"}}}
    seed = fc.load_json(fc.SEED_FILE)
    tree_before = fc.tree_sha256(root)
    builder = env.EnvironmentBuilder(postgres_server, seed, alembic_dir)
    try:
        results = {}
        for variant in ("with_declared_corrections", "as_delivered"):
            results[variant] = mfc.measure_run(
                treatment="t3", environment="entregado", variant=variant, handlers_root=root, cases=[case],
                expected=expected, seed=seed, builder=builder, corrections=fc.load_json(mfc.CORRECTIONS_FILE),
                workdir=tmp_path / variant)
        fingerprint = results["as_delivered"]["database"]["schema_fingerprint"]
    finally:
        builder.close()
    for variant, run in results.items():
        endpoint = run["endpoints"][0]
        assert run["functional"] == 0 and endpoint["functional"] is False
        assert endpoint["failure"]["kind"] == "postgres_error" and "apodo" in endpoint["failure"]["message"]
    diff = results["with_declared_corrections"]["endpoints"][0]["failure"]["schema_diff"]
    assert {"table": "clientes", "column": "apodo", "problem": "columna ausente en la base"} in diff
    assert "schema_diff" not in results["as_delivered"]["endpoints"][0]["failure"]
    assert fingerprint == results["with_declared_corrections"]["database"]["schema_fingerprint"]
    assert fc.tree_sha256(root) == tree_before


@pytest.mark.postgres
def test_the_measurement_never_runs_the_aws_cli(postgres_server, alembic_dir, tmp_path, monkeypatch):
    commands = []
    real_run = subprocess.run

    def recording(command, *args, **kwargs):
        commands.append([command] if isinstance(command, str) else [str(part) for part in command])
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", recording)
    wanted = ("auth.logout", "servicios.listar_servicios", "transacciones.subir_adjunto")
    cases = [case for case in fc.load_cases()["cases"] if case["endpoint_id"] in wanted]
    builder = env.EnvironmentBuilder(postgres_server, fc.load_json(fc.SEED_FILE), alembic_dir)
    try:
        run = mfc.measure_run(treatment="baseline", environment="comun", variant="with_declared_corrections",
                              handlers_root=REPO / "monolith" / "serverless_taller", cases=cases,
                              expected=fc.load_expected()["expected"], seed=fc.load_json(fc.SEED_FILE),
                              builder=builder, corrections=fc.load_json(mfc.CORRECTIONS_FILE), workdir=tmp_path)
    finally:
        builder.close()
    assert run["status"] == "medido" and len(run["endpoints"]) == 3
    assert commands, "la prueba no observo ningun subproceso"
    assert not [c for c in commands if Path(c[0]).stem.lower().startswith("aws")]