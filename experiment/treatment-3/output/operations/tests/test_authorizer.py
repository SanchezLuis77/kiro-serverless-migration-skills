# BEGIN common:professional-review
# ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes
# de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la
# configuración de CORS, los costos estimados y los mecanismos de autenticación.
# END common:professional-review
"""
Pruebas del authorizer que genera el Skill 03 (generadas por el Skill 05, C05.5; R18.2). Casos de éxito (token válido: Allow) y
de error (sin token, sin prefijo Bearer, firma inválida, token vencido, token revocado, `methodArn` inesperado y fallo de
DynamoDB según REVOCATION_FAIL_MODE: Deny).

La ruta del handler es un parámetro: la variable de entorno AUTHORIZER_HANDLER_PATH (por defecto se busca `../../strangler/authorizer/lambda_function.py`,
relativa a esta carpeta). Si el archivo no existe, cada prueba se omite con un mensaje. El authorizer lee su configuración al
importarse: la prueba la pone solo mientras lo importa (JWT_SECRET_KEY, BLACKLIST_TABLE_NAME y credenciales ficticias) y
reemplaza la tabla de DynamoDB por un doble, de modo que no usa la red ni AWS. Dependencias: pytest, PyJWT y boto3.
Uso:
    python -m pytest operations/tests/test_authorizer.py -q
"""
import importlib.util
import os
import time
from pathlib import Path
from unittest import mock

import pytest

PATH_VARIABLE = "AUTHORIZER_HANDLER_PATH"
DEFAULT_HANDLER_PATH = "../../strangler/authorizer/lambda_function.py"
SECRET = "clave-solo-para-pruebas-locales-0123456789abcdef"
LOAD_ENVIRONMENT = {
    "JWT_SECRET_KEY": SECRET,
    "BLACKLIST_TABLE_NAME": "tabla-de-revocacion-de-prueba",
    "REVOCATION_FAIL_MODE": "open",
    "AWS_ACCESS_KEY_ID": "credencial-ficticia",
    "AWS_SECRET_ACCESS_KEY": "credencial-ficticia",
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_REGION": "us-east-1",
}
METHOD_ARN = "arn:aws:execute-api:us-east-1:123456789012:ejemplo/dev/GET/api/clientes/"


class FakeTable:
    """Doble de la tabla de revocación de DynamoDB: no abre ninguna conexión."""

    def __init__(self):
        self.revoked = False
        self.error = None

    def get_item(self, **kwargs):
        if self.error is not None:
            raise self.error
        return {"Item": {"token_jti": "revocado"}} if self.revoked else {}


def handler_path():
    configured = os.environ.get(PATH_VARIABLE)
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent / DEFAULT_HANDLER_PATH


@pytest.fixture(scope="module")
def authorizer():
    path = handler_path()
    if not path.is_file():
        pytest.skip("El archivo del authorizer no existe: defina " + PATH_VARIABLE + " con la ruta de su lambda_function.py "
                    "(por defecto se busca " + DEFAULT_HANDLER_PATH + ")")
    spec = importlib.util.spec_from_file_location("authorizer_generado", str(path))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, LOAD_ENVIRONMENT):
        os.environ.pop("AWS_PROFILE", None)
        spec.loader.exec_module(module)
    return module


@pytest.fixture
def table(authorizer, monkeypatch):
    """Cambia la tabla de revocación del authorizer por un doble: ninguna prueba consulta DynamoDB."""
    if not hasattr(authorizer, "blacklist_table"):
        pytest.skip("El authorizer no expone `blacklist_table`: estas pruebas no aplican a este código")
    fake = FakeTable()
    monkeypatch.setattr(authorizer, "blacklist_table", fake)
    return fake


def make_token(secret=SECRET, **claims):
    import jwt
    payload = {"sub": "42", "email": "usuario@example.com", "rol": "tecnico", "jti": "jti-de-prueba",
               "exp": int(time.time()) + 3600}
    payload.update(claims)
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token.decode("utf-8") if isinstance(token, bytes) else token


def call(authorizer, header=None, arn=METHOD_ARN):
    event = {"type": "TOKEN", "methodArn": arn}
    if header is not None:
        event["authorizationToken"] = header
    return authorizer.lambda_handler(event, None)


def effect_of(policy):
    return policy["policyDocument"]["Statement"][0]["Effect"]


# --- Casos de éxito: el acceso se permite ---------------------------------------------------------------------------

def test_valid_token_is_allowed(authorizer, table):
    policy = call(authorizer, "Bearer " + make_token())
    assert effect_of(policy) == "Allow"
    assert policy["principalId"] == "42"
    assert policy["context"]["userRole"] == "tecnico"


def test_admin_role_of_the_token_reaches_the_context(authorizer, table):
    policy = call(authorizer, "Bearer " + make_token(rol="admin"))
    assert effect_of(policy) == "Allow"
    assert policy["context"]["userRole"] == "admin"


def test_dynamodb_failure_in_open_mode_allows_a_valid_token(authorizer, table, monkeypatch):
    if not hasattr(authorizer, "REVOCATION_FAIL_MODE"):
        pytest.skip("El authorizer no tiene REVOCATION_FAIL_MODE")
    monkeypatch.setattr(authorizer, "REVOCATION_FAIL_MODE", "open")
    table.error = RuntimeError("fallo simulado de DynamoDB")
    assert effect_of(call(authorizer, "Bearer " + make_token())) == "Allow"


# --- Casos de error: el acceso se niega -----------------------------------------------------------------------------

def test_missing_token_is_denied(authorizer, table):
    assert effect_of(call(authorizer)) == "Deny"
    assert effect_of(call(authorizer, "")) == "Deny"


def test_header_without_the_bearer_prefix_is_denied(authorizer, table):
    assert effect_of(call(authorizer, make_token())) == "Deny"


def test_token_signed_with_another_secret_is_denied(authorizer, table):
    token = make_token(secret="otra-clave-de-prueba-que-no-es-la-del-authorizer-0123456789")
    assert effect_of(call(authorizer, "Bearer " + token)) == "Deny"


def test_expired_token_is_denied(authorizer, table):
    token = make_token(exp=int(time.time()) - 3600)
    assert effect_of(call(authorizer, "Bearer " + token)) == "Deny"


def test_revoked_token_is_denied(authorizer, table):
    table.revoked = True
    assert effect_of(call(authorizer, "Bearer " + make_token())) == "Deny"


def test_unexpected_method_arn_is_denied(authorizer, table):
    assert effect_of(call(authorizer, "Bearer " + make_token(), arn="no-es-un-arn")) == "Deny"


def test_dynamodb_failure_in_closed_mode_denies_a_valid_token(authorizer, table, monkeypatch):
    if not hasattr(authorizer, "REVOCATION_FAIL_MODE"):
        pytest.skip("El authorizer no tiene REVOCATION_FAIL_MODE")
    monkeypatch.setattr(authorizer, "REVOCATION_FAIL_MODE", "closed")
    table.error = RuntimeError("fallo simulado de DynamoDB")
    assert effect_of(call(authorizer, "Bearer " + make_token())) == "Deny"
