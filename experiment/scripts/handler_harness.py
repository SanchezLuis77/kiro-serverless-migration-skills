"""Arnes de handlers de MET-1 (tarea 22.7; R20.3, R20.8, R20.10, R20.15).

Ejecuta `handler(event, None)` de un handler Lambda en un subproceso por caso, con `DATABASE_URL` hacia la base
del caso, un `JWT_SECRET_KEY` de prueba y dobles de `boto3` para S3, DynamoDB y SES: la medicion no usa recursos de
AWS. Devuelve estado y cuerpo como JSON. Un error de importacion o una excepcion se registra como fallo del caso con
su `traceback`; un error de PostgreSQL registra clase y mensaje y, si se pide, `schema_diff` (tablas y columnas de
`Base.metadata` del handler que faltan o difieren en la base). El diagnostico solo se registra: el arnes nunca
modifica el esquema ni el handler del tratamiento. `apply_corrections` copia el arbol de handlers a una carpeta
temporal y le aplica `experiment/results/handler-corrections.json` (Variante `with_declared_corrections`).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

HARNESS = Path(__file__).resolve()
RESULT_MARKER = "@@RESULTADO-DEL-ARNES@@"
JWT_TEST_SECRET = "clave-de-prueba-de-la-medicion-de-met1-32-bytes"
CASE_TIMEOUT_SECONDS = 120

#: Variables que el arnes fija para el handler; el resto del entorno de AWS se descarta.
HANDLER_ENVIRONMENT = {
    "JWT_SECRET_KEY": JWT_TEST_SECRET,
    "S3_BUCKET_ADJUNTOS": "bucket-de-prueba-met1",
    "SES_SENDER_EMAIL": "remitente@example.com",
    "TOKENS_TABLE": "tokens-de-prueba-met1",
    "AWS_REGION": "us-east-1",
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_ACCESS_KEY_ID": "prueba",
    "AWS_SECRET_ACCESS_KEY": "prueba",
    "AWS_EC2_METADATA_DISABLED": "true",
    "LOG_LEVEL": "ERROR",
    "PYTHONDONTWRITEBYTECODE": "1",
}
DROPPED_ENVIRONMENT = ("DATABASE_URL", "REDIS_URL", "POSTGRES_TEST_URL", "AWS_PROFILE", "AWS_SESSION_TOKEN",
                       "AWS_ENDPOINT_URL")


class CorrectionError(Exception):
    """La correccion declarada no es la que se fijo antes de medir, o no se puede aplicar."""


# --- Lado del Medidor ----------------------------------------------------------------------------
def make_token(user: Mapping[str, Any], secret: str = JWT_TEST_SECRET, now: Optional[float] = None) -> str:
    """JWT HS256 con los claims que valida `shared/auth_utils.py`: sub, rol, email, iat, exp y jti."""
    import jwt

    issued = int(now if now is not None else time.time())
    claims = {"sub": str(user["id"]), "rol": user["rol"], "email": user["email"], "iat": issued,
              "exp": issued + 3600, "jti": f"{user['id']}-{issued}"}
    return jwt.encode(claims, secret, algorithm="HS256")


def child_environment(database_url: str, base: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    environment = {key: value for key, value in (base if base is not None else os.environ).items()
                   if key not in DROPPED_ENVIRONMENT}
    environment.update(HANDLER_ENVIRONMENT)
    environment["DATABASE_URL"] = database_url
    return environment


def run_case(handlers_root: Path, case: Mapping[str, Any], database_url: str, token: Optional[str] = None,
             diagnose_schema: bool = False, timeout: float = CASE_TIMEOUT_SECONDS) -> Dict[str, Any]:
    """Ejecuta el handler del caso en un subproceso; no lanza: todo fallo queda en `failure`."""
    event = json.loads(json.dumps(case["event"]))
    if token:
        event["headers"] = dict(event.get("headers") or {}, Authorization=f"Bearer {token}")
    payload = {"handlers_root": str(handlers_root), "module": case["handler_module"], "event": event,
               "diagnose_schema": diagnose_schema}
    try:
        done = subprocess.run([sys.executable, str(HARNESS), "--child"], input=json.dumps(payload), text=True,
                              capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
                              env=child_environment(database_url))
    except subprocess.TimeoutExpired:
        return {"status": None, "body": None, "schema_diff": [],
                "failure": {"kind": "timeout", "message": f"el handler no respondio en {timeout:g} s"}}
    for line in reversed(done.stdout.splitlines()):
        if line.startswith(RESULT_MARKER):
            return json.loads(line[len(RESULT_MARKER):])
    return {"status": None, "body": None, "schema_diff": [],
            "failure": {"kind": "exception", "message": f"el arnes termino con codigo {done.returncode}",
                        "traceback": (done.stderr or done.stdout)[-2000:]}}


# --- Correcciones declaradas (Variante with_declared_corrections) ------------------------------
def apply_unified_diff(original: str, diff: str) -> str:
    """Aplica un diff unificado (LF) sobre `original`; falla si el bloque anterior no esta tal cual."""
    lines = original.split("\n")
    hunks: List[Dict[str, List[str]]] = []
    for raw in diff.split("\n"):
        if raw.startswith(("--- ", "+++ ")) or raw == "":
            continue
        if raw.startswith("@@"):
            hunks.append({"old": [], "new": []})
        elif hunks and raw[0] in " -+":
            if raw[0] in " -":
                hunks[-1]["old"].append(raw[1:])
            if raw[0] in " +":
                hunks[-1]["new"].append(raw[1:])
    if not hunks:
        raise CorrectionError("el diff no tiene bloques")
    for hunk in hunks:
        old, size = hunk["old"], len(hunk["old"])
        matches = [i for i in range(len(lines) - size + 1) if lines[i:i + size] == old]
        if len(matches) != 1:
            raise CorrectionError(f"el bloque anterior aparece {len(matches)} veces; debe aparecer una")
        lines[matches[0]:matches[0] + size] = hunk["new"]
    return "\n".join(lines)


def locate_target(root: Path, target: str) -> Optional[Path]:
    """Archivo del arbol que corresponde a `target` (por ejemplo `shared/db.py`), con el sufijo mas largo."""
    parts = Path(target).parts
    for start in range(len(parts)):
        candidate = Path(root).joinpath(*parts[start:])
        if candidate.is_file():
            return candidate
    return None


def apply_corrections(handlers_root: Path, corrections: Mapping[str, Any], destination: Path) -> Dict[str, Any]:
    """Copia el arbol a `destination` y aplica el diff declarado. Devuelve `{applied, target, reason, diff_sha256}`."""
    digest = hashlib.sha256(corrections["diff"].encode("utf-8")).hexdigest()
    if digest != corrections["diff_sha256"]:
        raise CorrectionError("el diff declarado no coincide con su SHA-256 registrado")
    shutil.copytree(handlers_root, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    info: Dict[str, Any] = {"applied": False, "target": None, "reason": None, "diff_sha256": digest}
    target = locate_target(destination, corrections["target"])
    if target is None:
        info["reason"] = f"el arbol no tiene {corrections['target']}"
        return info
    info["target"] = target.relative_to(destination).as_posix()
    original = target.read_bytes().decode("utf-8").replace("\r\n", "\n")
    try:
        patched = apply_unified_diff(original, corrections["diff"])
    except CorrectionError as error:
        info["reason"] = f"la correccion no aplica: {error}"
        return info
    target.write_bytes(patched.encode("utf-8"))
    info["applied"] = True
    return info


# --- Lado del subproceso -------------------------------------------------------------------------
class _Fake:
    """Doble generico de un cliente de AWS: cualquier metodo devuelve un diccionario vacio."""

    def __init__(self, service: str):
        self.service = service

    def __getattr__(self, name: str):
        return lambda *args, **kwargs: {}


class _FakeS3(_Fake):
    def generate_presigned_url(self, operation, Params=None, ExpiresIn=3600, **kwargs):
        params = Params or {}
        return f"https://{params.get('Bucket', 'bucket')}.s3.amazonaws.com/{params.get('Key', '')}?firma=de-prueba"


class _FakeSES(_Fake):
    def send_email(self, **kwargs):
        return {"MessageId": "mensaje-de-prueba"}

    send_raw_email = send_email


class _FakeTable:
    def put_item(self, **kwargs):
        return {}

    def get_item(self, **kwargs):
        return {}

    def delete_item(self, **kwargs):
        return {}


class _FakeDynamoDB(_Fake):
    def Table(self, name):
        return _FakeTable()


def install_boto3_doubles() -> None:
    import boto3

    clients = {"s3": _FakeS3, "ses": _FakeSES, "dynamodb": _FakeDynamoDB}
    boto3.client = lambda service, *args, **kwargs: clients.get(service, _Fake)(service)
    boto3.resource = lambda service, *args, **kwargs: clients.get(service, _Fake)(service)


def _postgres_error(record) -> Optional[Dict[str, str]]:
    """Clase y primera linea del mensaje del error de PostgreSQL de un registro de log con excepcion."""
    if not record.exc_info:
        return None
    error = record.exc_info[1]
    original = getattr(error, "orig", None)
    module = type(error).__module__ or ""
    if original is None and not module.startswith(("sqlalchemy", "psycopg2")):
        return None
    cause = original if original is not None else error
    lines = str(cause).strip().splitlines()
    return {"class": type(cause).__name__, "message": lines[0] if lines else ""}


def _normalized_type(column_type: Any, dialect: Any) -> str:
    text = column_type.compile(dialect=dialect).upper()
    return {"FLOAT": "DOUBLE PRECISION"}.get(text, text)


def schema_diff(database_url: str) -> List[Dict[str, str]]:
    """Tablas y columnas de `Base.metadata` del handler que faltan o difieren en la base. Solo diagnostico."""
    import sqlalchemy as sa

    module = sys.modules.get("shared.db")
    base = getattr(module, "Base", None)
    if base is None:
        return []
    engine = sa.create_engine(database_url, poolclass=sa.pool.NullPool)
    differences: List[Dict[str, str]] = []
    try:
        inspector = sa.inspect(engine)
        for table in base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                differences.append({"table": table.name, "problem": "tabla ausente en la base"})
                continue
            found = {column["name"]: column for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in found:
                    differences.append({"table": table.name, "column": column.name,
                                        "problem": "columna ausente en la base"})
                    continue
                model_type = _normalized_type(column.type, engine.dialect)
                database_type = _normalized_type(found[column.name]["type"], engine.dialect)
                if model_type != database_type:
                    differences.append({"table": table.name, "column": column.name,
                                        "problem": f"tipo distinto: modelo {model_type}, base {database_type}"})
    finally:
        engine.dispose()
    return differences


def child_main() -> int:
    import importlib.util
    import logging
    import traceback

    sys.dont_write_bytecode = True
    payload = json.loads(sys.stdin.read())
    result: Dict[str, Any] = {"status": None, "body": None, "failure": None, "schema_diff": []}
    postgres_errors: List[Dict[str, str]] = []

    class Capture(logging.Handler):
        def emit(self, record):
            found = _postgres_error(record)
            if found:
                postgres_errors.append(found)

    logging.getLogger().addHandler(Capture(level=logging.NOTSET))
    logging.getLogger().setLevel(logging.ERROR)

    def finish() -> int:
        sys.stdout.write("\n" + RESULT_MARKER + json.dumps(result) + "\n")
        sys.stdout.flush()
        return 0

    root = Path(payload["handlers_root"])
    sys.path.insert(0, str(root))
    try:
        install_boto3_doubles()
        spec = importlib.util.spec_from_file_location("handler_bajo_prueba", root / payload["module"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except BaseException as error:  # SyntaxError, ImportError o cualquier fallo al importar
        result["failure"] = {"kind": "import_error", "class": type(error).__name__, "message": str(error)[:500],
                             "traceback": traceback.format_exc()[-2000:]}
        return finish()
    try:
        response = module.handler(payload["event"], None)
        result["status"] = response.get("statusCode")
        body = response.get("body")
        result["body"] = body if isinstance(body, str) or body is None else json.dumps(body)
    except BaseException as error:
        result["failure"] = {"kind": "exception", "class": type(error).__name__, "message": str(error)[:500],
                             "traceback": traceback.format_exc()[-2000:]}
    if postgres_errors:
        first = postgres_errors[0]
        if result["failure"] is None:
            result["failure"] = {"kind": "postgres_error", **first}
        if payload.get("diagnose_schema"):
            try:
                result["schema_diff"] = schema_diff(os.environ["DATABASE_URL"])
            except Exception as error:  # el diagnostico nunca debe tapar el resultado
                result["schema_diff"] = [{"problem": f"no se pudo calcular: {type(error).__name__}"}]
    return finish()


if __name__ == "__main__":
    sys.exit(child_main() if "--child" in sys.argv[1:] else 2)