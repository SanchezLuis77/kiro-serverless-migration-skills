"""
Pruebas del arnes de handlers de MET-1 (tarea 22.7; R20.3, R20.8, R20.15).
  - la correccion declarada se aplica a una copia, con el SHA-256 registrado, sin tocar el original; si no aplica, se
    informa y no se inventa otra;
  - el handler se ejecuta en un subproceso con dobles de `boto3` (S3, DynamoDB, SES): sin red y sin credenciales reales;
  - un error de importacion y una excepcion quedan como fallo del caso con su `traceback`;
  - el error de PostgreSQL se reconoce por su clase y su mensaje.
"""
import hashlib
import json
import logging
from pathlib import Path

import jwt
import pytest

import functional_cases as fc
import handler_harness as hh

REPO = Path(__file__).resolve().parents[3]
BASELINE = REPO / "monolith" / "serverless_taller"
CORRECTIONS = fc.load_json(REPO / "experiment" / "results" / "handler-corrections.json")
EVENT = {"httpMethod": "GET", "path": "/demo", "headers": {}, "queryStringParameters": None, "pathParameters": None,
         "body": None}
AWS_HANDLER = '''\
import json
import os


def handler(event, context):
    import boto3
    url = boto3.client("s3", region_name="us-east-1").generate_presigned_url(
        "put_object", Params={"Bucket": os.environ["S3_BUCKET_ADJUNTOS"], "Key": "k.png"}, ExpiresIn=300)
    boto3.resource("dynamodb", region_name="us-east-1").Table("t").put_item(Item={"jti": "1"})
    boto3.client("ses").send_email(Source="a@example.com")
    return {"statusCode": 200, "body": json.dumps({"url": url, "authorization": event["headers"].get("Authorization"),
                                                   "database": os.environ["DATABASE_URL"],
                                                   "redis": os.environ.get("REDIS_URL")})}
'''


def _case(module="functions/demo/handler.py"):
    return {"endpoint_id": "demo.listar", "handler_module": module, "handler_function": "handler", "event": EVENT,
            "auth": None, "expected": {"ignore": []}}


def _tree(tmp_path, source):
    (tmp_path / "functions" / "demo").mkdir(parents=True)
    (tmp_path / "functions" / "demo" / "handler.py").write_text(source, encoding="utf-8")
    return tmp_path


# --- Correccion declarada ------------------------------------------------------------------------
def test_unified_diff_applies_one_block_and_refuses_a_missing_or_repeated_one():
    diff = "--- a/f\n+++ b/f\n@@ -1,3 +1,2 @@\n a\n-b\n c\n"
    assert hh.apply_unified_diff("a\nb\nc\nd\n", diff) == "a\nc\nd\n"
    with pytest.raises(hh.CorrectionError, match="0 veces"):
        hh.apply_unified_diff("a\nx\nc\n", diff)
    with pytest.raises(hh.CorrectionError, match="2 veces"):
        hh.apply_unified_diff("a\nb\nc\na\nb\nc\n", diff)
    with pytest.raises(hh.CorrectionError, match="no tiene bloques"):
        hh.apply_unified_diff("a\n", "--- a/f\n+++ b/f\n")


def test_the_declared_correction_makes_shared_db_compile_on_a_copy_and_leaves_the_original_untouched(tmp_path):
    original = (BASELINE / "shared" / "db.py").read_bytes()
    with pytest.raises(SyntaxError):
        compile(original.decode("utf-8"), "db.py", "exec")
    info = hh.apply_corrections(BASELINE, CORRECTIONS, tmp_path / "copia")
    assert info == {"applied": True, "target": "shared/db.py", "reason": None,
                    "diff_sha256": CORRECTIONS["diff_sha256"]}
    patched = (tmp_path / "copia" / "shared" / "db.py").read_bytes()
    compile(patched.decode("utf-8"), "db.py", "exec")
    assert b"\r" not in patched and b"finally" not in patched
    assert (BASELINE / "shared" / "db.py").read_bytes() == original
    others = [p for p in (tmp_path / "copia").rglob("*") if p.is_file() and p.name != "db.py"]
    assert others and all(p.read_bytes() == (BASELINE / p.relative_to(tmp_path / "copia")).read_bytes() for p in others)


def test_a_correction_that_does_not_apply_is_reported_and_a_tampered_diff_is_refused(tmp_path):
    first = hh.apply_corrections(BASELINE, CORRECTIONS, tmp_path / "primera")
    again = hh.apply_corrections(tmp_path / "primera", CORRECTIONS, tmp_path / "segunda")
    assert first["applied"] is True and again["applied"] is False and "no aplica" in again["reason"]
    empty = tmp_path / "vacio"
    empty.mkdir()
    assert hh.apply_corrections(empty, CORRECTIONS, tmp_path / "tercera")["reason"].startswith("el arbol no tiene")
    tampered = dict(CORRECTIONS, diff=CORRECTIONS["diff"] + " ")
    with pytest.raises(hh.CorrectionError, match="SHA-256"):
        hh.apply_corrections(BASELINE, tampered, tmp_path / "cuarta")
    assert hashlib.sha256(CORRECTIONS["diff"].encode("utf-8")).hexdigest() == CORRECTIONS["diff_sha256"]


# --- Ejecucion de un caso ------------------------------------------------------------------------
def test_the_handler_runs_in_a_subprocess_with_boto3_doubles_and_the_test_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "personal")
    monkeypatch.setenv("REDIS_URL", "redis://no-debe-usarse:6379")
    root = _tree(tmp_path, AWS_HANDLER)
    token = hh.make_token({"id": 1, "rol": "admin", "email": "admin@taller.com"})
    result = hh.run_case(root, _case(), "postgresql://usuario@localhost/base_del_caso", token)
    assert result["failure"] is None and result["status"] == 200
    body = json.loads(result["body"])
    assert body["url"].startswith("https://bucket-de-prueba-met1.s3.amazonaws.com/k.png")
    assert body["authorization"] == f"Bearer {token}" and body["database"].endswith("/base_del_caso")
    assert body["redis"] is None


def test_the_child_environment_drops_aws_and_redis_settings_and_sets_the_test_ones():
    base = {"PATH": "/bin", "AWS_PROFILE": "personal", "AWS_SESSION_TOKEN": "x", "REDIS_URL": "redis://r",
            "DATABASE_URL": "postgresql://otra", "POSTGRES_TEST_URL": "postgresql://admin"}
    environment = hh.child_environment("postgresql://caso", base)
    assert environment["DATABASE_URL"] == "postgresql://caso" and environment["PATH"] == "/bin"
    assert not {"AWS_PROFILE", "AWS_SESSION_TOKEN", "REDIS_URL", "POSTGRES_TEST_URL"} & set(environment)
    assert environment["AWS_ACCESS_KEY_ID"] == "prueba" and environment["AWS_EC2_METADATA_DISABLED"] == "true"
    assert environment["JWT_SECRET_KEY"] == hh.JWT_TEST_SECRET


def test_the_token_carries_the_claims_the_baseline_validates():
    token = hh.make_token({"id": 7, "rol": "tecnico", "email": "juan.perez@taller.com"}, now=1_700_000_000)
    claims = jwt.decode(token, hh.JWT_TEST_SECRET, algorithms=["HS256"], options={"verify_exp": False})
    assert claims == {"sub": "7", "rol": "tecnico", "email": "juan.perez@taller.com", "iat": 1_700_000_000,
                      "exp": 1_700_003_600, "jti": "7-1700000000"}


def test_an_import_error_is_a_failure_of_the_case_with_its_traceback():
    case = _case("functions/servicios/handler.py")
    result = hh.run_case(BASELINE, case, "postgresql://usuario@localhost/inexistente")
    assert result["status"] is None
    assert result["failure"]["kind"] == "import_error" and result["failure"]["class"] == "SyntaxError"
    assert "db.py" in result["failure"]["traceback"]


def test_an_exception_from_the_handler_is_a_failure_with_its_traceback(tmp_path):
    root = _tree(tmp_path, "def handler(event, context):\n    raise KeyError('falta')\n")
    result = hh.run_case(root, _case(), "postgresql://x/y")
    assert result["failure"]["kind"] == "exception" and result["failure"]["class"] == "KeyError"
    assert "KeyError" in result["failure"]["traceback"] and result["status"] is None


def test_a_handler_that_never_answers_is_a_timeout_failure(tmp_path):
    root = _tree(tmp_path, "import time\n\n\ndef handler(event, context):\n    time.sleep(60)\n")
    result = hh.run_case(root, _case(), "postgresql://x/y", timeout=3)
    assert result["failure"]["kind"] == "timeout" and result["status"] is None


def test_running_a_case_does_not_leave_bytecode_in_the_handlers_tree(tmp_path):
    root = _tree(tmp_path, AWS_HANDLER)
    before = fc.tree_sha256(root)
    hh.run_case(root, _case(), "postgresql://x/y")
    assert not list(root.rglob("__pycache__")) and fc.tree_sha256(root) == before


# --- Error de PostgreSQL -------------------------------------------------------------------------
class UndefinedTable(Exception):
    pass


def _record(error):
    try:
        raise error
    except Exception:
        import sys

        return logging.LogRecord("x", logging.ERROR, __file__, 1, "fallo", None, sys.exc_info())


def test_a_database_error_is_recognized_by_class_and_first_message_line():
    sa = pytest.importorskip("sqlalchemy")
    wrapped = sa.exc.ProgrammingError("SELECT 1", {}, UndefinedTable('relation "usuarios" does not exist\nLINE 1'))
    assert hh._postgres_error(_record(wrapped)) == {"class": "UndefinedTable",
                                                    "message": 'relation "usuarios" does not exist'}
    assert hh._postgres_error(_record(ValueError("otra cosa"))) is None
    assert hh._postgres_error(logging.LogRecord("x", logging.ERROR, __file__, 1, "sin excepcion", None, None)) is None