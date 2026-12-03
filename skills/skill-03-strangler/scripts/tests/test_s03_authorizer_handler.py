"""
Comportamiento del Lambda Authorizer generado (lambda_function.py).

Se ejecuta el código generado con tokens JWT reales firmados con PyJWT y una tabla
DynamoDB simulada. Es el componente de seguridad de la migración: aquí se comprueba
qué tokens deja pasar y cuáles niega.
"""
import time

import pytest

from s03_support import JWT_SECRET, METHOD_ARN

jwt = pytest.importorskip("jwt")


def make_token(secret=JWT_SECRET, algorithm="HS256", expires_in=3600, **claims):
    payload = {"sub": "42", "jti": "jti-abc-123", "rol": "admin", "email": "ana@taller.co",
               "iat": int(time.time()), "exp": int(time.time()) + expires_in}
    payload.update(claims)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, secret, algorithm=algorithm)


def call(authorizer, token=None, header=None):
    value = header if header is not None else (f"Bearer {token}" if token else "")
    event = {"type": "TOKEN", "authorizationToken": value, "methodArn": METHOD_ARN}
    return authorizer.module.lambda_handler(event, None)


def effect(policy):
    return policy["policyDocument"]["Statement"][0]["Effect"]


# ---------------------------------------------------------------------------
# Token válido
# ---------------------------------------------------------------------------

def test_valid_token_is_allowed_with_user_context(authorizer):
    policy = call(authorizer, make_token())
    assert effect(policy) == "Allow"
    assert policy["principalId"] == "42"
    assert policy["context"] == {"userId": "42", "userEmail": "ana@taller.co", "userRole": "admin"}
    statement = policy["policyDocument"]["Statement"][0]
    assert statement["Action"] == "execute-api:Invoke"
    assert statement["Resource"] == METHOD_ARN


def test_claims_issued_by_the_monolith_are_understood(authorizer):
    """Flask-JWT-Extended emite sub (texto), jti, rol y email: los mismos que lee el authorizer."""
    policy = call(authorizer, make_token(sub="7", rol="tecnico", email="t@taller.co"))
    assert policy["context"]["userRole"] == "tecnico"
    assert policy["principalId"] == "7"


# ---------------------------------------------------------------------------
# Tokens que deben negarse
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("header", ["", "Basic abc", "Bearer", "Bearer   ", "token-sin-esquema"])
def test_missing_or_malformed_header_is_denied(authorizer, header):
    assert effect(call(authorizer, header=header)) == "Deny"


def test_expired_token_is_denied(authorizer):
    assert effect(call(authorizer, make_token(expires_in=-60))) == "Deny"


def test_token_without_expiration_is_not_rejected_by_the_library(authorizer):
    """Caracterización: PyJWT sólo exige 'exp' si se pide con options['require']; hoy no se pide."""
    token = jwt.encode({"sub": "42", "jti": "j"}, JWT_SECRET, algorithm="HS256")
    assert effect(call(authorizer, token)) == "Allow"


def test_token_signed_with_another_secret_is_denied(authorizer):
    assert effect(call(authorizer, make_token(secret="otro-secreto-completamente-distinto-01"))) == "Deny"


def test_tampered_payload_is_denied(authorizer):
    header, payload, signature = make_token().split(".")
    forged = jwt.utils.base64url_encode(b'{"sub":"1","rol":"admin","jti":"x","exp":9999999999}').decode()
    assert effect(call(authorizer, ".".join([header, forged, signature]))) == "Deny"


def test_unsigned_token_with_alg_none_is_denied(authorizer):
    unsigned = jwt.encode({"sub": "1", "jti": "j", "exp": int(time.time()) + 600}, None, algorithm="none")
    assert effect(call(authorizer, unsigned)) == "Deny"


def test_token_signed_with_a_different_hmac_algorithm_is_denied(authorizer):
    assert effect(call(authorizer, make_token(algorithm="HS512"))) == "Deny"


def test_garbage_token_is_denied(authorizer):
    assert effect(call(authorizer, "esto.no.es-un-jwt")) == "Deny"


def test_deny_policy_never_names_a_specific_resource(authorizer):
    policy = call(authorizer, make_token(expires_in=-1))
    statement = policy["policyDocument"]["Statement"][0]
    assert statement["Resource"] == "*"
    assert "context" not in policy


# ---------------------------------------------------------------------------
# Lista negra (logout)
# ---------------------------------------------------------------------------

def test_revoked_token_is_denied(authorizer):
    authorizer.table.revoked.add("jti-revocado")
    assert effect(call(authorizer, make_token(jti="jti-revocado"))) == "Deny"


def test_token_not_in_blacklist_is_allowed(authorizer):
    authorizer.table.revoked.add("jti-de-otro-usuario")
    assert effect(call(authorizer, make_token(jti="jti-vigente"))) == "Allow"


def test_blacklist_lookup_uses_the_key_name_of_the_generated_table(authorizer):
    """Si el nombre de clave del código y el de la tabla difieren, DynamoDB rechaza la consulta."""
    call(authorizer, make_token(jti="jti-1"))
    assert authorizer.table.calls == [{authorizer.key_name: "jti-1"}]


def test_blacklist_is_only_consulted_for_otherwise_valid_tokens(authorizer):
    call(authorizer, make_token(expires_in=-60))
    call(authorizer, header="")
    assert authorizer.table.calls == []


def test_token_without_jti_cannot_be_revoked_and_is_allowed(authorizer):
    """Caracterización: sin jti no hay nada que buscar en la lista negra."""
    assert effect(call(authorizer, make_token(jti=None))) == "Allow"
    assert authorizer.table.calls == []


def test_dynamodb_failure_currently_fails_open(authorizer):
    """
    Caracterización de una decisión de diseño con implicaciones de seguridad: si la consulta a
    DynamoDB falla, el authorizer permite el token (fail-open), incluso uno revocado.
    Si se decide cambiar a fail-closed, esta prueba debe invertirse.
    """
    authorizer.table.revoked.add("jti-revocado")
    authorizer.table.error = RuntimeError("ProvisionedThroughputExceededException")
    assert effect(call(authorizer, make_token(jti="jti-revocado"))) == "Allow"


# ---------------------------------------------------------------------------
# Defecto conocido fuera del alcance de esta corrección
# ---------------------------------------------------------------------------

@pytest.mark.xfail(strict=True, reason=(
    "La plantilla del API activa AuthorizerResultTtlInSeconds=300 y la política Allow nombra solo "
    "el methodArn de la petición. API Gateway reutiliza la política en caché para el mismo token, "
    "por lo que otras rutas con ese token se deniegan. Comportamiento documentado de API Gateway; "
    "no reproducido localmente."))
def test_allow_policy_covers_other_routes_of_the_same_api(authorizer):
    policy = call(authorizer, make_token())
    resource = policy["policyDocument"]["Statement"][0]["Resource"]
    other_route = "arn:aws:execute-api:us-east-1:123456789012:abc123/prod/POST/api/servicios"
    from fnmatch import fnmatchcase
    assert fnmatchcase(other_route, resource)
