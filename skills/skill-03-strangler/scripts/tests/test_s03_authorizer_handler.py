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
    # D-14 (tarea 10.15): el Allow cubre todas las rutas y métodos de la etapa del API, no solo la de la petición.
    assert statement["Resource"] == "arn:aws:execute-api:us-east-1:123456789012:abc123/prod/*/*"
    assert apigw.evaluate_policy(policy, METHOD_ARN) == "Allow"  # sigue cubriendo la ruta de la petición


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

# Tarea 10.6 (R9.4, R25.5): sin marca `xfail`. La plantilla del API activa AuthorizerResultTtlInSeconds=300 y la
# política Allow nombra solo el methodArn de la petición; con la caché de API Gateway, las otras rutas con ese
# token se deniegan. Falla hasta que el authorizer cubra todas las rutas de la etapa (D-14, tarea 10.15); la
# Propiedad 19 de más abajo simula la caché (`_test_support/apigw.py`).
def test_allow_policy_covers_other_routes_of_the_same_api(authorizer):
    policy = call(authorizer, make_token())
    resource = policy["policyDocument"]["Statement"][0]["Resource"]
    other_route = "arn:aws:execute-api:us-east-1:123456789012:abc123/prod/POST/api/servicios"
    from fnmatch import fnmatchcase
    assert fnmatchcase(other_route, resource)


# ===========================================================================
# Tokens emitidos por Flask-JWT-Extended (tarea 10.2; R8.1 a R8.3; Propiedad 16)
# ===========================================================================
#
# Este bloque se añade al final del archivo para no mover las pruebas anteriores (los números de
# línea de `docs/ITERACION_SKILL_03.md` y de `tasks.md` apuntan a ellas); por eso sus importaciones
# están aquí. Los tokens los emite la biblioteca real Flask-JWT-Extended con la configuración del
# monolito (`_test_support/monolith_jwt.py`, que cita los archivos del monolito de los que la copia)
# y la misma clave que el authorizer (`JWT_SECRET`). El handler se carga con
# `_test_support/lambda_loader.py` (fixture `authorizer`) y DynamoDB está simulado
# (`FakeBlacklistTable`: sin red ni AWS). Un token sin `exp` no se prueba aquí: el monolito siempre
# lo escribe y la caracterización de la línea 69 ya fija el comportamiento actual.
import base64  # noqa: E402
import binascii  # noqa: E402
import hashlib  # noqa: E402
import hmac  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import uuid  # noqa: E402
from collections import Counter  # noqa: E402

from hypothesis import example, given, settings, strategies as st  # noqa: E402

from _test_support import monolith_jwt  # noqa: E402
from _test_support.generators import jwt_tokens  # noqa: E402

#: Ejemplos generados por Hypothesis para la Propiedad 16 (cada uno emite un token real y llama
#: dos veces al handler cargado). Se suman los ejemplos explícitos, uno por tipo de token.
PROPERTY_16_MAX_EXAMPLES = 30


def issue(kind, **kwargs):
    """Token del tipo `kind` emitido con Flask-JWT-Extended y la clave configurada en el authorizer."""
    return monolith_jwt.issue_jwt(kind, secret=JWT_SECRET, **kwargs)


def _b64url_decode(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def oracle_decision(token, secret, revoked, now=None):
    """
    Oráculo de la Propiedad 16, independiente del authorizer: no usa PyJWT, ni el código generado,
    ni la biblioteca que emite los tokens; solo `hmac`, `hashlib`, `json` y `base64`.

    Devuelve "Allow" si y solo si la firma HMAC-SHA256 es válida con `secret`, el encabezado declara
    `alg: HS256`, el token no está vencido (`exp` posterior a `now`) y su `jti` no figura en `revoked`.
    """
    now = time.time() if now is None else now
    parts = token.split(".")
    if len(parts) != 3:
        return "Deny"
    try:
        header = json.loads(_b64url_decode(parts[0]))
        payload = json.loads(_b64url_decode(parts[1]))
        signature = _b64url_decode(parts[2])
    except (ValueError, binascii.Error):
        return "Deny"
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        return "Deny"
    signed = f"{parts[0]}.{parts[1]}".encode("ascii")
    if not hmac.compare_digest(signature, hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).digest()):
        return "Deny"
    if "exp" not in payload:
        raise ValueError("el oráculo no modela tokens sin `exp`: el generador no los produce")
    if payload["exp"] <= now:
        return "Deny"
    if payload.get("jti") in revoked:
        return "Deny"
    return "Allow"


def assert_denied_for_validation(authorizer, caplog, token):
    """`Deny` por validación del token y no por un error inesperado del handler (que también da `Deny`)."""
    caplog.clear()
    policy = call(authorizer, token)
    assert effect(policy) == "Deny"
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR], caplog.text
    return policy


# ---------------------------------------------------------------------------
# R8.1: un token del mecanismo del monolito da Allow con usuario y rol
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("role", monolith_jwt.MONOLITH_ROLES)
def test_token_issued_by_the_monolith_mechanism_is_allowed_with_user_id_and_role(authorizer, role):
    issued = issue("valid", user_id=7, role=role, email="t@taller.co")

    # Control del arnés: es un token de la biblioteca, con sus claims y la vigencia del monolito (24 h),
    # y la propia biblioteca lo acepta.
    claims = monolith_jwt.claims_of(issued.token)
    assert set(claims) == {"sub", "jti", "iat", "nbf", "exp", "type", "fresh", "rol", "email"}
    assert (claims["type"], claims["fresh"], claims["sub"]) == ("access", False, "7")
    assert claims["exp"] - claims["iat"] == 24 * 3600
    assert monolith_jwt.decodes_with_monolith_mechanism(issued.token, JWT_SECRET)

    policy = call(authorizer, issued.token)
    assert effect(policy) == "Allow"
    assert policy["principalId"] == "7"
    assert policy["context"] == {"userId": "7", "userEmail": "t@taller.co", "userRole": role}
    assert policy["policyDocument"]["Statement"][0]["Action"] == "execute-api:Invoke"


# ---------------------------------------------------------------------------
# R8.2: vencido, firma alterada y alg none dan Deny
# ---------------------------------------------------------------------------

def test_token_expired_by_the_library_is_denied(authorizer, caplog):
    issued = issue("expired", lifetime_seconds=600)
    assert monolith_jwt.claims_of(issued.token)["exp"] < time.time()
    assert not monolith_jwt.decodes_with_monolith_mechanism(issued.token, JWT_SECRET)  # control
    assert_denied_for_validation(authorizer, caplog, issued.token)


@pytest.mark.parametrize("kind", ["tampered_signature", "tampered_payload"])
def test_real_token_with_altered_signature_is_denied(authorizer, caplog, kind):
    issued = issue(kind, position=5)
    # Control: la carga útil sigue vigente, de modo que solo la firma explica la negación.
    assert monolith_jwt.claims_of(issued.token)["exp"] > time.time()
    assert not monolith_jwt.decodes_with_monolith_mechanism(issued.token, JWT_SECRET)
    assert_denied_for_validation(authorizer, caplog, issued.token)


def test_alg_none_token_built_from_a_real_token_is_denied(authorizer, caplog):
    issued = issue("alg_none")
    header, payload, signature = monolith_jwt.split_token(issued.token)
    # Control: encabezado `none`, firma vacía y carga útil vigente de un token real.
    assert json.loads(_b64url_decode(header))["alg"] == "none"
    assert signature == ""
    assert monolith_jwt.claims_of(issued.token)["exp"] > time.time()
    assert not monolith_jwt.decodes_with_monolith_mechanism(issued.token, JWT_SECRET)
    assert_denied_for_validation(authorizer, caplog, issued.token)


@pytest.mark.parametrize("kind", ["wrong_key", "hs512"])
def test_token_signed_with_another_key_or_algorithm_by_the_library_is_denied(authorizer, caplog, kind):
    issued = issue(kind)
    assert monolith_jwt.claims_of(issued.token)["exp"] > time.time()
    assert not monolith_jwt.decodes_with_monolith_mechanism(issued.token, JWT_SECRET)
    assert_denied_for_validation(authorizer, caplog, issued.token)


# ---------------------------------------------------------------------------
# R8.3: un jti de la tabla de revocación da Deny
# ---------------------------------------------------------------------------

def test_monolith_token_whose_jti_is_in_the_revocation_table_is_denied(authorizer):
    issued = issue("valid")
    assert effect(call(authorizer, issued.token)) == "Allow"  # control: antes de revocarlo
    authorizer.table.revoked.add(issued.jti)
    authorizer.table.calls.clear()
    assert effect(call(authorizer, issued.token)) == "Deny"
    assert authorizer.table.calls == [{"token_jti": issued.jti}]


def test_revoking_one_jti_does_not_deny_other_tokens_of_the_same_user(authorizer):
    first, second = issue("valid", user_id=9), issue("valid", user_id=9)
    uuid.UUID(first.jti)  # la biblioteca asigna un UUID aleatorio por token
    assert first.jti != second.jti
    authorizer.table.revoked.add(first.jti)
    assert effect(call(authorizer, first.token)) == "Deny"
    assert effect(call(authorizer, second.token)) == "Allow"


# ---------------------------------------------------------------------------
# Controles de no-vacuidad del arnés
# ---------------------------------------------------------------------------

def test_oracle_marks_manipulated_tokens_invalid_and_intact_ones_valid():
    now = time.time()
    for kind in monolith_jwt.JWT_TOKEN_KINDS:
        issued = issue(kind)
        intact = kind == "valid"
        assert oracle_decision(issued.token, JWT_SECRET, set(), now) == ("Allow" if intact else "Deny"), kind
        # Sin revocación, la propia biblioteca del monolito coincide con el oráculo.
        assert monolith_jwt.decodes_with_monolith_mechanism(issued.token, JWT_SECRET) == intact, kind

    valid = issue("valid")
    assert oracle_decision(valid.token, JWT_SECRET, {"otro-jti"}, now) == "Allow"
    assert oracle_decision(valid.token, JWT_SECRET, {valid.jti}, now) == "Deny"  # revocación
    assert oracle_decision(valid.token, JWT_SECRET + "x", set(), now) == "Deny"  # otra clave
    assert oracle_decision(valid.token, JWT_SECRET, set(), valid.expires_at + 1) == "Deny"  # vencimiento


@pytest.mark.parametrize("position", [0, 1, 40, 41, 42, 83, 10 ** 6 + 3])
def test_manipulations_alter_only_the_part_they_claim_to_alter(position):
    real = monolith_jwt.issue_monolith_token(secret=JWT_SECRET)
    header, payload, signature = monolith_jwt.split_token(real)

    h2, p2, s2 = monolith_jwt.split_token(monolith_jwt.tamper_signature(real, position))
    assert (h2, p2) == (header, payload)
    assert _b64url_decode(s2) != _b64url_decode(signature)

    h3, p3, s3 = monolith_jwt.split_token(monolith_jwt.tamper_payload(real))
    assert (h3, s3) == (header, signature)
    assert p3 != payload

    h4, p4, s4 = monolith_jwt.split_token(monolith_jwt.make_alg_none(real))
    assert (p4, s4) == (payload, "")
    assert h4 != header


@settings(max_examples=15, deadline=None)
@given(issued=jwt_tokens(secret=JWT_SECRET, kinds=("valid", "expired")))
def test_jwt_tokens_strategy_honours_the_kinds_and_the_configured_key(issued):
    assert issued.kind in ("valid", "expired")
    assert issued.secret == JWT_SECRET
    uuid.UUID(issued.jti)
    assert oracle_decision(issued.token, JWT_SECRET, set()) == ("Allow" if issued.kind == "valid" else "Deny")


# ---------------------------------------------------------------------------
# Property 16
# ---------------------------------------------------------------------------

def test_property_16_authorizer_decision_is_a_pure_function_of_token_validity_and_revocation(
        authorizer, caplog):
    """
    **Property 16: La decisión del authorizer es una función pura de la validez del token y de su
    revocación.**

    Para todo token de `jwt_tokens()` y todo estado de revocación, el authorizer devuelve Allow, con
    el identificador de usuario y el rol del token, si y solo si la firma es válida con la clave
    configurada, el algoritmo es HS256, el token no está vencido y su `jti` no figura en la tabla de
    revocación; en cualquier otro caso devuelve Deny. Se compara con `oracle_decision`, que no
    comparte código con el handler.

    **Validates: Requirements 8.1, 8.2, 8.3**

    Hypothesis genera `PROPERTY_16_MAX_EXAMPLES` ejemplos (`deadline=None`: cada uno emite un token y
    llama dos veces al handler) y se añade un ejemplo explícito por tipo de token, más uno con el
    `jti` revocado y otro con `jti` ajenos en la tabla: así todos los tipos y la revocación se
    ejercitan siempre, no solo con probabilidad. Control de no-vacuidad al final de la prueba.
    """
    seen = Counter()

    def check(token, revoke_this, decoys):
        revoked = set(decoys) | ({token.jti} if revoke_this else set())
        expected = oracle_decision(token.token, JWT_SECRET, revoked)
        intact = oracle_decision(token.token, JWT_SECRET, set())
        label = f"tipo={token.kind} revocado={token.jti in revoked}"

        policies = []
        for _ in range(2):  # función pura: el mismo token y el mismo estado dan la misma política
            caplog.clear()
            authorizer.table.revoked = set(revoked)
            authorizer.table.calls.clear()
            authorizer.table.error = None
            policies.append(call(authorizer, token.token))
            assert not [r for r in caplog.records if r.levelno >= logging.ERROR], (label, caplog.text)
        policy = policies[0]

        assert effect(policy) == expected, label
        assert policies[0] == policies[1], label
        if expected == "Allow":
            claims = json.loads(_b64url_decode(token.token.split(".")[1]))
            assert policy["principalId"] == claims["sub"], label
            assert policy["context"] == {
                "userId": claims["sub"], "userEmail": claims["email"], "userRole": claims["rol"]}, label
        # Control del arnés: sin revocación, la propia biblioteca coincide con el oráculo.
        assert monolith_jwt.decodes_with_monolith_mechanism(token.token, JWT_SECRET) == (intact == "Allow"), label
        seen[(token.kind, expected, token.jti in revoked)] += 1

    body = check
    for kind in monolith_jwt.JWT_TOKEN_KINDS:
        body = example(token=issue(kind), revoke_this=False, decoys=frozenset())(body)
    body = example(token=issue("valid"), revoke_this=True, decoys=frozenset())(body)
    body = example(token=issue("valid"), revoke_this=False, decoys=frozenset({str(uuid.uuid4())}))(body)

    run = settings(max_examples=PROPERTY_16_MAX_EXAMPLES, deadline=None)(given(
        token=jwt_tokens(secret=JWT_SECRET),
        revoke_this=st.booleans(),
        decoys=st.frozensets(st.uuids().map(str), max_size=3),
    )(body))
    run()

    # No-vacuidad: se vieron las dos decisiones, todos los tipos de token y la revocación como única
    # causa de Deny; y solo el token íntegro dio Allow (el oráculo marca como inválidos los manipulados).
    assert {decision for (_kind, decision, _revoked) in seen} == {"Allow", "Deny"}
    assert {kind for (kind, _decision, _revoked) in seen} == set(monolith_jwt.JWT_TOKEN_KINDS)
    assert {kind for (kind, decision, _revoked) in seen if decision == "Allow"} == {"valid"}
    assert ("valid", "Deny", True) in seen and ("valid", "Allow", False) in seen
    assert sum(seen.values()) >= PROPERTY_16_MAX_EXAMPLES


# ===========================================================================
# Contrato de revocación y modo de falla de DynamoDB (tarea 10.3; R8.4, R8.5, R21.10; decisión P-12)
# ===========================================================================
#
# Este bloque se añade tras el de la tarea 10.2 sin tocar nada de lo anterior. Fija:
#   - R8.4: la tabla de revocación de `template-authorizer.yaml` usa `token_jti` (clave HASH, String) y
#     `expires_at` (TTL), y el rol del authorizer solo lee esa tabla.
#   - R8.5 y P-12: con `REVOCATION_FAIL_MODE=open` (valor por defecto) un error de DynamoDB permite el token con
#     firma válida y lo registra (WARNING o ERROR con el `jti` o su hash y el tipo de error, nunca el token ni
#     el secreto); con `closed` lo niega. La firma se valida antes de consultar la tabla: un token con firma
#     inválida se niega siempre, también con DynamoDB caído. El parámetro `RevocationFailMode` (`open` o
#     `closed`, por defecto `open`) de la plantilla llega a la variable de entorno de la función.
#   - R21.10: el `xfail` estricto del contrato de revocación del Baseline sigue en su sitio con su motivo.
#
# Lecturas del diseño que esta tarea asume (no están escritas en `design.md`, que solo dice "`open` por
# defecto"): la variable ausente y un valor desconocido se comportan como `open`. La variable se lee cargando
# el módulo de nuevo con cada valor (`load_authorizer`), de modo que la prueba no depende de si el handler la
# lee al importar o en cada llamada. Las comprobaciones se escriben como cláusulas reutilizables (`clause_*`)
# y se ejercitan también contra un authorizer sintético en memoria que cumple el contrato y contra variantes
# rotas que deben rechazarse (control de no-vacuidad). Hypothesis no se usa: la Propiedad 17 es la tarea 10.4.
import ast  # noqa: E402
import types  # noqa: E402

from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError  # noqa: E402

from _test_support import cfn  # noqa: E402
from _test_support.lambda_loader import load_module  # noqa: E402
from s03_support import REPO, FakeBlacklistTable, FakeDynamoResource  # noqa: E402

FAIL_MODE_ENV = "REVOCATION_FAIL_MODE"
FAIL_MODE_PARAMETER = "RevocationFailMode"
INVALID_KINDS = tuple(kind for kind in monolith_jwt.JWT_TOKEN_KINDS if kind != "valid")

_DYNAMODB_ENDPOINT = "https://dynamodb.us-east-1.amazonaws.com"

#: Fallos de la consulta a la tabla de revocación (`get_item`) con los que se prueba cada modo.
DYNAMODB_FAILURES = {
    "throughput-exceeded": lambda: ClientError(
        {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "simulado"}}, "GetItem"),
    "read-timeout": lambda: ReadTimeoutError(endpoint_url=_DYNAMODB_ENDPOINT),
    "connection-error": lambda: EndpointConnectionError(endpoint_url=_DYNAMODB_ENDPOINT),
    "builtin-timeout": lambda: TimeoutError("timed out"),
    "plain-exception": lambda: RuntimeError("ProvisionedThroughputExceededException"),
}


@pytest.fixture
def load_authorizer(generated, monkeypatch):
    """
    `load(mode)`: carga el authorizer generado con `REVOCATION_FAIL_MODE=mode` (`None`: variable ausente) y
    una tabla DynamoDB simulada nueva. Devuelve lo mismo que el fixture `authorizer` (módulo, tabla, nombre
    de la clave y plantilla). Cada llamada carga el módulo de nuevo, así que el valor del entorno rige tanto
    si el handler lo lee al importar como si lo lee en cada petición.
    """
    pytest.importorskip("jwt")
    template = cfn.load_template(generated / "template-authorizer.yaml")
    table_spec = next(iter(cfn.resources_of_type(template, "AWS::DynamoDB::Table").values()))
    key_name = table_spec["Properties"]["KeySchema"][0]["AttributeName"]

    def load(mode):
        table = FakeBlacklistTable(key_name)
        fake_boto3 = types.SimpleNamespace(
            resource=lambda *_a, **_k: FakeDynamoResource(table), client=lambda *_a, **_k: None)
        env = {"JWT_SECRET_KEY": JWT_SECRET, "BLACKLIST_TABLE_NAME": "taller-token-blacklist"}
        if mode is None:
            monkeypatch.delenv(FAIL_MODE_ENV, raising=False)
        else:
            env[FAIL_MODE_ENV] = mode
        module = load_module(
            generated / "authorizer" / "lambda_function.py", "authorizer_under_test",
            env=env, monkeypatch=monkeypatch, fake_modules={"boto3": fake_boto3})
        return types.SimpleNamespace(module=module, table=table, key_name=key_name, template=template)

    return load


# ---------------------------------------------------------------------------
# Observación y cláusulas del contrato de modo de falla (R8.5)
# ---------------------------------------------------------------------------

def observe(authorizer, caplog, token, *, error=None, revoked=()):
    """Una petición al authorizer: decisión, política, consultas a la tabla y registros WARNING o superiores."""
    authorizer.table.revoked, authorizer.table.error = set(revoked), error
    authorizer.table.calls.clear()
    caplog.clear()
    policy = call(authorizer, token)
    records = [r for r in caplog.records if r.levelno >= logging.WARNING]
    return types.SimpleNamespace(
        effect=effect(policy), policy=policy, lookups=list(authorizer.table.calls),
        log="\n".join(logging.Formatter().format(record) for record in records))


def names_the_jti(text, jti):
    """El texto identifica el token por su `jti` o por un prefijo de 8 caracteres de su SHA-256."""
    return jti in text or hashlib.sha256(jti.encode("utf-8")).hexdigest()[:8] in text


def names_the_error_type(text, error):
    """El texto nombra la clase de la excepción o, en un `ClientError`, el código de error de AWS."""
    names = {type(error).__name__}
    if isinstance(error, ClientError):
        names.add(error.response["Error"]["Code"])
    return any(name in text for name in names)


def valid_token():
    return issue("valid", user_id=7, role="tecnico", email="t@taller.co")


def clause_allows(load, caplog, make_error, mode):
    """Con DynamoDB caído y este modo (o variable), un token válido recibe Allow con su usuario y rol."""
    authorizer, issued = load(mode), valid_token()
    obs = observe(authorizer, caplog, issued.token, error=make_error())
    problems = []
    if obs.effect != "Allow":
        problems.append(f"devolvió {obs.effect} en lugar de Allow con DynamoDB caído")
    elif obs.policy["principalId"] != "7" or obs.policy.get("context") != {
            "userId": "7", "userEmail": "t@taller.co", "userRole": "tecnico"}:
        problems.append("la política Allow no lleva el usuario y el rol del token")
    if obs.lookups != [{authorizer.key_name: issued.jti}]:
        problems.append(f"la tabla no se consultó una vez con la clave del token: {obs.lookups}")
    return problems


def clause_denies(load, caplog, make_error, mode):
    """Con DynamoDB caído y este modo, un token válido recibe Deny (y la Deny viene de la consulta fallida)."""
    authorizer, issued = load(mode), valid_token()
    obs = observe(authorizer, caplog, issued.token, error=make_error())
    problems = []
    if obs.effect != "Deny":
        problems.append(f"devolvió {obs.effect} en lugar de Deny con DynamoDB caído")
    if obs.lookups != [{authorizer.key_name: issued.jti}]:
        problems.append(f"la tabla no se consultó una vez con la clave del token: {obs.lookups}")
    return problems


def clause_registers(load, caplog, make_error, mode):
    """El fallo de DynamoDB deja un registro WARNING o ERROR, y una consulta sana no lo deja."""
    authorizer, issued = load(mode), valid_token()
    problems = []
    if observe(authorizer, caplog, issued.token).log:
        problems.append("sin fallo de DynamoDB ya registra WARNING o ERROR: el registro no distingue el fallo")
    if not observe(authorizer, caplog, issued.token, error=make_error()).log:
        problems.append("no registra ningún mensaje WARNING o ERROR cuando DynamoDB falla")
    return problems


def clause_log_content(load, caplog, make_error, mode):
    """El registro identifica el `jti` (o su hash) y el tipo de error; no contiene el token ni el secreto."""
    authorizer, issued, error = load(mode), valid_token(), make_error()
    log = observe(authorizer, caplog, issued.token, error=error).log
    problems = []
    if not names_the_jti(log, issued.jti):
        problems.append("el registro no identifica el jti ni su hash")
    if not names_the_error_type(log, error):
        problems.append(f"el registro no nombra el tipo de error ({type(error).__name__})")
    if issued.token in log:
        problems.append("el registro contiene el token completo")
    if JWT_SECRET in log:
        problems.append("el registro contiene el secreto de firma")
    return problems


def clause_invalid_denied(load, caplog, make_error, kinds, modes=("open", "closed", None)):
    """Un token con firma inválida (o vencido) se niega en todo modo, con DynamoDB caído y sin consultarlo."""
    problems = []
    for mode in modes:
        authorizer = load(mode)
        for kind in kinds:
            obs = observe(authorizer, caplog, issue(kind).token, error=make_error())
            if obs.effect != "Deny":
                problems.append(f"modo {mode!r}, token {kind}: {obs.effect} con la firma inválida")
            if obs.lookups:
                problems.append(f"modo {mode!r}, token {kind}: consultó la tabla antes de validar la firma")
    return problems


def evaluate_contract(load, caplog):
    """Todas las cláusulas contra un authorizer (el generado o uno sintético): `{cláusula: [problemas]}`."""
    make_error = DYNAMODB_FAILURES["throughput-exceeded"]
    return {
        "open-allows": clause_allows(load, caplog, make_error, "open"),
        "open-registers": clause_registers(load, caplog, make_error, "open"),
        "open-log-content": clause_log_content(load, caplog, make_error, "open"),
        "closed-denies": clause_denies(load, caplog, make_error, "closed"),
        "default-is-open": clause_allows(load, caplog, make_error, None),
        "unknown-is-open": clause_allows(load, caplog, make_error, "banana"),
        "invalid-always-denied": clause_invalid_denied(load, caplog, make_error, INVALID_KINDS),
    }


# ---------------------------------------------------------------------------
# R8.5 / P-12: modo `open` (caracterización) y modo `closed`
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("failure", list(DYNAMODB_FAILURES))
def test_open_mode_allows_the_valid_token_when_dynamodb_fails(load_authorizer, caplog, failure):
    """Caracterización del modo `open` que el usuario confirmó en P-12: el fallo de DynamoDB no niega el acceso."""
    problems = clause_allows(load_authorizer, caplog, DYNAMODB_FAILURES[failure], "open")
    assert not problems, problems


@pytest.mark.parametrize("failure", list(DYNAMODB_FAILURES))
def test_open_mode_registers_the_dynamodb_failure(load_authorizer, caplog, failure):
    problems = clause_registers(load_authorizer, caplog, DYNAMODB_FAILURES[failure], "open")
    assert not problems, problems


@pytest.mark.parametrize("failure", list(DYNAMODB_FAILURES))
def test_open_mode_log_names_the_jti_and_the_error_type_but_never_the_token_or_the_secret(
        load_authorizer, caplog, failure):
    problems = clause_log_content(load_authorizer, caplog, DYNAMODB_FAILURES[failure], "open")
    assert not problems, problems


@pytest.mark.parametrize("failure", list(DYNAMODB_FAILURES))
def test_closed_mode_denies_the_valid_token_when_dynamodb_fails(load_authorizer, caplog, failure):
    problems = clause_denies(load_authorizer, caplog, DYNAMODB_FAILURES[failure], "closed")
    assert not problems, problems


def test_closed_mode_decides_like_any_other_mode_when_dynamodb_is_healthy(load_authorizer, caplog):
    """Control: `closed` solo cambia qué pasa cuando la consulta falla; con la tabla sana no niega todo."""
    authorizer, issued = load_authorizer("closed"), valid_token()
    assert observe(authorizer, caplog, issued.token).effect == "Allow"
    revoked = observe(authorizer, caplog, issued.token, revoked={issued.jti})
    assert revoked.effect == "Deny"
    assert revoked.lookups == [{authorizer.key_name: issued.jti}]


def test_characterization_absent_mode_variable_behaves_as_open(load_authorizer, caplog):
    """P-12: el valor por defecto es `open`; sin la variable, un fallo de DynamoDB no niega el acceso."""
    problems = clause_allows(load_authorizer, caplog, DYNAMODB_FAILURES["throughput-exceeded"], None)
    assert not problems, problems


@pytest.mark.parametrize("value", ["banana", ""])
def test_characterization_unknown_mode_value_falls_back_to_the_default_open(load_authorizer, caplog, value):
    """
    `design.md` no dice qué hace un valor desconocido; se lee como el valor por defecto (`open`). La
    plantilla solo permite `open` y `closed`, así que solo ocurre si alguien edita la variable a mano.
    """
    problems = clause_allows(load_authorizer, caplog, DYNAMODB_FAILURES["throughput-exceeded"], value)
    assert not problems, problems


@pytest.mark.parametrize("kind", INVALID_KINDS)
def test_token_with_invalid_signature_is_denied_in_every_mode_with_dynamodb_down(
        load_authorizer, caplog, kind):
    """La firma se valida antes de consultar la tabla: ningún modo deja pasar un token inválido."""
    problems = clause_invalid_denied(load_authorizer, caplog, DYNAMODB_FAILURES["throughput-exceeded"], (kind,))
    assert not problems, problems


# ---------------------------------------------------------------------------
# Control de no-vacuidad de las cláusulas: authorizer sintético y variantes rotas
# ---------------------------------------------------------------------------

class SyntheticAuthorizer:
    """
    Authorizer en memoria que cumple el contrato de modo de falla y no comparte código con el generado.
    Cada defecto de `flaws` lo rompe de una manera distinta; las cláusulas deben detectarla. Expone la
    misma forma que el módulo cargado (`.module.lambda_handler`, `.table`, `.key_name`).
    """

    log = logging.getLogger("synthetic_authorizer")
    key_name = "token_jti"

    def __init__(self, mode, flaws=()):
        self.mode, self.flaws = mode, frozenset(flaws)
        self.table = FakeBlacklistTable(self.key_name)
        self.module = self

    def _closed(self):
        if "always_closed" in self.flaws:
            return True
        if "ignore_mode" in self.flaws:
            return False
        if self.mode is None:
            return "absent_is_closed" in self.flaws
        if self.mode in ("open", "closed"):
            return self.mode == "closed"
        return "unknown_is_closed" in self.flaws

    def _lookup(self, jti, token):
        """`revoked`, `clear` o `failed` (y registra el fallo salvo que el defecto lo impida)."""
        try:
            response = self.table.get_item(Key={self.key_name: jti})
        except Exception as exc:  # noqa: BLE001 (cualquier fallo de la consulta)
            if "silent" in self.flaws:
                pass
            elif "anonymous_log" in self.flaws:
                self.log.warning("revocation lookup failed")
            elif "leaky_log" in self.flaws:
                self.log.warning("revocation lookup failed: token=%s jti=%s error=%s", token, jti, type(exc).__name__)
            else:
                self.log.warning("revocation lookup failed: jti=%s error=%s", jti, type(exc).__name__)
            return "failed"
        return "revoked" if "Item" in response else "clear"

    @staticmethod
    def _policy(decision, arn, claims=None):
        policy = {"principalId": str((claims or {}).get("sub", "unknown")), "policyDocument": {
            "Version": "2012-10-17",
            "Statement": [{"Action": "execute-api:Invoke", "Effect": decision,
                           "Resource": arn if decision == "Allow" else "*"}]}}
        if decision == "Allow":
            policy["context"] = {"userId": str(claims["sub"]), "userEmail": claims["email"], "userRole": claims["rol"]}
        return policy

    def lambda_handler(self, event, context):
        header, arn = event.get("authorizationToken", ""), event["methodArn"]
        token = header[len("Bearer "):] if header.startswith("Bearer ") else ""
        try:
            claims = json.loads(_b64url_decode(token.split(".")[1]))
        except (IndexError, ValueError, binascii.Error):
            claims = {}
        jti = claims.get("jti")
        state = None
        if jti and ("table_first" in self.flaws or "trust_token_on_failure" in self.flaws):
            state = self._lookup(jti, token)
        if not token or oracle_decision(token, JWT_SECRET, set()) != "Allow":
            if "trust_token_on_failure" in self.flaws and state == "failed" and not self._closed():
                return self._policy("Allow", arn, claims)
            return self._policy("Deny", arn)
        if state is None:
            state = self._lookup(jti, token) if jti else "clear"
        if state == "revoked" or (state == "failed" and self._closed()):
            return self._policy("Deny", arn)
        return self._policy("Allow", arn, claims)


#: Defecto de cada variante rota y cláusulas que lo deben detectar (y solo esas).
SYNTHETIC_FLAWS = {
    "ignore_mode": {"closed-denies"},
    "always_closed": {"open-allows", "default-is-open", "unknown-is-open"},
    "silent": {"open-registers", "open-log-content"},
    "anonymous_log": {"open-log-content"},
    "leaky_log": {"open-log-content"},
    "table_first": {"invalid-always-denied"},
    "trust_token_on_failure": {"invalid-always-denied"},
    "unknown_is_closed": {"unknown-is-open"},
    "absent_is_closed": {"default-is-open"},
}


def violated(results):
    return {clause for clause, problems in results.items() if problems}


def test_failure_mode_clauses_accept_a_conforming_authorizer_and_reject_each_broken_variant(caplog):
    reference = evaluate_contract(lambda mode: SyntheticAuthorizer(mode), caplog)
    assert violated(reference) == set(), reference
    for flaw, expected in SYNTHETIC_FLAWS.items():
        results = evaluate_contract(lambda mode, flaw=flaw: SyntheticAuthorizer(mode, {flaw}), caplog)
        assert violated(results) == expected, (flaw, results)
    # Cada cláusula tiene al menos una variante rota que la activa: ninguna es vacía.
    assert set().union(*SYNTHETIC_FLAWS.values()) == set(reference)


def test_failure_helpers_recognise_the_jti_its_hash_and_the_error_type():
    jti = str(uuid.uuid4())
    digest = hashlib.sha256(jti.encode("utf-8")).hexdigest()
    assert names_the_jti(f"fallo para jti={jti}", jti)
    assert names_the_jti(f"fallo para sha256={digest[:12]}", jti)
    assert not names_the_jti("fallo al consultar la lista negra", jti)
    throttled = DYNAMODB_FAILURES["throughput-exceeded"]()
    assert names_the_error_type("error=ClientError", throttled)
    assert names_the_error_type("error=ProvisionedThroughputExceededException", throttled)
    assert not names_the_error_type("error=desconocido", throttled)
    assert names_the_error_type("error=TimeoutError", TimeoutError("timed out"))
    assert not names_the_error_type("timed out", TimeoutError("timed out"))


# ---------------------------------------------------------------------------
# R8.4: contrato de la tabla de revocación en `template-authorizer.yaml`
# ---------------------------------------------------------------------------

def revocation_table(template):
    tables = cfn.resources_of_type(template, "AWS::DynamoDB::Table")
    assert len(tables) == 1, sorted(tables)
    table_id, spec = next(iter(tables.items()))
    return table_id, spec["Properties"]


def authorizer_function(template):
    functions = cfn.resources_of_type(template, "AWS::Serverless::Function")
    assert len(functions) == 1, sorted(functions)
    return next(iter(functions.items()))


def authorizer_template(generated):
    return cfn.load_template(generated / "template-authorizer.yaml")


def test_revocation_table_key_is_token_jti(generated):
    _table_id, table = revocation_table(authorizer_template(generated))
    assert table["KeySchema"] == [{"AttributeName": "token_jti", "KeyType": "HASH"}]


def test_revocation_table_attribute_definitions_match_its_keys(generated):
    _table_id, table = revocation_table(authorizer_template(generated))
    assert table["AttributeDefinitions"] == [{"AttributeName": "token_jti", "AttributeType": "S"}]
    defined = {a["AttributeName"] for a in table["AttributeDefinitions"]}
    keys = {k["AttributeName"] for k in table["KeySchema"]}
    indexes = table.get("GlobalSecondaryIndexes") or table.get("LocalSecondaryIndexes")
    # DynamoDB rechaza definiciones que no usa ninguna clave: `expires_at` es el TTL y no se define.
    assert defined == keys and not indexes and "expires_at" not in defined


def test_revocation_table_expires_entries_through_expires_at(generated):
    _table_id, table = revocation_table(authorizer_template(generated))
    assert table["TimeToLiveSpecification"] == {"AttributeName": "expires_at", "Enabled": True}


def test_template_declares_the_revocation_fail_mode_parameter(generated):
    parameter = (authorizer_template(generated).get("Parameters") or {}).get(FAIL_MODE_PARAMETER)
    assert parameter is not None, f"falta el parámetro `{FAIL_MODE_PARAMETER}` en template-authorizer.yaml"
    assert parameter.get("Type") == "String"
    assert sorted(parameter.get("AllowedValues") or []) == ["closed", "open"]
    assert parameter.get("Default") == "open"  # P-12: fail-open confirmado por el usuario


def test_template_passes_the_fail_mode_parameter_to_the_function_environment(generated):
    _function_id, function = authorizer_function(authorizer_template(generated))
    variables = function["Properties"]["Environment"]["Variables"]
    assert FAIL_MODE_ENV in variables, f"la función no recibe `{FAIL_MODE_ENV}`: {sorted(variables)}"
    for value in ("open", "closed"):
        assert cfn.resolve(variables[FAIL_MODE_ENV], {FAIL_MODE_PARAMETER: value}) == value


# --- Rol del authorizer: solo lectura sobre la tabla de revocación ---------------------------------------

#: Acciones que concede cada plantilla de política de SAM (documentación de AWS SAM, "policy template list").
SAM_DYNAMODB_POLICY_TEMPLATES = {
    "DynamoDBReadPolicy": ("dynamodb:GetItem", "dynamodb:Scan", "dynamodb:Query", "dynamodb:BatchGetItem",
                           "dynamodb:DescribeTable"),
    "DynamoDBWritePolicy": ("dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:BatchWriteItem"),
    "DynamoDBCrudPolicy": ("dynamodb:GetItem", "dynamodb:Scan", "dynamodb:Query", "dynamodb:BatchGetItem",
                           "dynamodb:DescribeTable", "dynamodb:PutItem", "dynamodb:UpdateItem",
                           "dynamodb:DeleteItem", "dynamodb:BatchWriteItem", "dynamodb:ConditionCheckItem"),
}
DYNAMODB_READ_ACTIONS = frozenset(SAM_DYNAMODB_POLICY_TEMPLATES["DynamoDBReadPolicy"])


def _as_list(value):
    return [] if value is None else list(value) if isinstance(value, list) else [value]


def dynamodb_grants(template, function_id):
    """`[(acciones, recursos)]` de DynamoDB que recibe la función por `Policies` y por el rol de `Role`."""
    resources = template["Resources"]
    properties = resources[function_id]["Properties"]
    entries = _as_list(properties.get("Policies"))
    role = properties.get("Role")
    for role_id in (_as_list(role.get("Fn::GetAtt"))[:1] if isinstance(role, dict) else []):
        role_properties = resources.get(role_id, {}).get("Properties", {})
        entries += [policy.get("PolicyDocument") for policy in _as_list(role_properties.get("Policies"))]
        entries += _as_list(role_properties.get("ManagedPolicyArns"))
    grants = []
    for entry in entries:
        if isinstance(entry, str):
            if "DynamoDB" in entry:  # política administrada de AWS (por ejemplo AmazonDynamoDBFullAccess)
                grants.append((("dynamodb:*",), ("*",)))
        elif isinstance(entry, dict) and "Statement" in entry:
            for statement in _as_list(entry["Statement"]):
                actions = tuple(a for a in _as_list(statement.get("Action")) if a == "*" or a.startswith("dynamodb:"))
                if statement.get("Effect") == "Allow" and actions:
                    grants.append((actions, tuple(_as_list(statement.get("Resource")))))
        elif isinstance(entry, dict) and len(entry) == 1:
            (name, arguments), = entry.items()
            if name in SAM_DYNAMODB_POLICY_TEMPLATES:
                table = (arguments or {}).get("TableName")
                target = {"Fn::GetAtt": [table["Ref"], "Arn"]} if isinstance(table, dict) and "Ref" in table else "?"
                grants.append((SAM_DYNAMODB_POLICY_TEMPLATES[name], (target,)))
    return grants


def table_arn_matches(resource, table_id, table_name, params):
    """El recurso es el ARN de la tabla de revocación (o sus índices); `*` o la tabla de otro no lo son."""
    expected = f"arn:aws:dynamodb:us-east-1:123456789012:table/{table_name}"
    if isinstance(resource, dict) and resource.get("Fn::GetAtt") == [table_id, "Arn"]:
        return True
    scope = {**params, table_id: table_name, f"{table_id}.Arn": expected, "AWS::Partition": "aws"}
    try:
        return cfn.resolve(resource, scope) in (expected, expected + "/index/*")
    except (KeyError, ValueError):
        return False


def role_findings(template):
    """`(permisos, excesos, otras acciones)`: excesos son escrituras o recursos que no son la tabla; otras
    acciones son las de lectura distintas de `dynamodb:GetItem`."""
    function_id, _function = authorizer_function(template)
    table_id, table = revocation_table(template)
    params = {**cfn.parameter_defaults(template), "AWS::Region": "us-east-1", "AWS::AccountId": "123456789012"}
    table_name = cfn.resolve(table["TableName"], params)
    grants = dynamodb_grants(template, function_id)
    excess, others = [], set()
    for actions, resources in grants:
        excess += [f"acción {a}: no es de lectura" for a in actions if a not in DYNAMODB_READ_ACTIONS]
        excess += [f"recurso {r!r}: no es el ARN de {table_id}"
                   for r in resources if not table_arn_matches(r, table_id, table_name, params)]
        others |= {a for a in actions if a != "dynamodb:GetItem"}
    return grants, excess, sorted(others)


def test_authorizer_role_only_reads_the_revocation_table_and_never_writes(generated):
    grants, excess, _others = role_findings(authorizer_template(generated))
    assert grants, "el rol del authorizer no concede ningún permiso de DynamoDB: no podría leer la revocación"
    assert excess == [], excess


def test_authorizer_role_grants_only_dynamodb_get_item(generated):
    """El handler solo llama a `get_item`: el rol concede esa acción y ninguna otra (mínimo privilegio, R28.3)."""
    _grants, _excess, others = role_findings(authorizer_template(generated))
    assert others == [], f"además de dynamodb:GetItem se concede: {others}"


def test_role_checks_accept_get_item_on_the_table_and_reject_broader_grants():
    table_arn = {"Fn::GetAtt": ["TokenBlacklistTable", "Arn"]}
    other_arn = {"Fn::Sub": "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}:table/otra-tabla"}
    sub_arn = {"Fn::Sub": "arn:${AWS::Partition}:dynamodb:${AWS::Region}:${AWS::AccountId}"
                          ":table/${EnvironmentName}-token-blacklist"}

    def document(action, resource):
        return {"Version": "2012-10-17",
                "Statement": [{"Effect": "Allow", "Action": action, "Resource": resource}]}

    def build(policies, role_policies=None):
        resources = {
            "AuthorizerFunction": {"Type": "AWS::Serverless::Function", "Properties": {"Policies": policies}},
            "TokenBlacklistTable": {"Type": "AWS::DynamoDB::Table", "Properties": {
                "TableName": {"Fn::Sub": "${EnvironmentName}-token-blacklist"}}},
        }
        if role_policies is not None:
            resources["AuthorizerFunction"]["Properties"]["Role"] = {"Fn::GetAtt": ["AuthorizerRole", "Arn"]}
            resources["AuthorizerRole"] = {"Type": "AWS::IAM::Role", "Properties": {
                "Policies": [{"PolicyName": "p", "PolicyDocument": d} for d in role_policies]}}
        return {"Parameters": {"EnvironmentName": {"Type": "String", "Default": "taller"}}, "Resources": resources}

    read_template = {"DynamoDBReadPolicy": {"TableName": {"Ref": "TokenBlacklistTable"}}}
    cases = {  # nombre: (plantilla, ¿hay excesos?, ¿hay acciones distintas de GetItem?)
        "get_item_on_the_table": (build([document("dynamodb:GetItem", table_arn)]), False, False),
        "get_item_with_a_sub_arn": (build([document("dynamodb:GetItem", sub_arn)]), False, False),
        "get_item_through_the_role": (build([], [document("dynamodb:GetItem", table_arn)]), False, False),
        "sam_read_policy": (build([read_template]), False, True),
        "sam_crud_policy": (build([{"DynamoDBCrudPolicy": read_template["DynamoDBReadPolicy"]}]), True, True),
        "put_item": (build([document(["dynamodb:GetItem", "dynamodb:PutItem"], table_arn)]), True, True),
        "dynamodb_wildcard_action": (build([document("dynamodb:*", table_arn)]), True, True),
        "wildcard_resource": (build([document("dynamodb:GetItem", "*")]), True, False),
        "another_table": (build([document("dynamodb:GetItem", other_arn)]), True, False),
        "wildcard_resource_through_the_role": (build([], [document("dynamodb:GetItem", "*")]), True, False),
        "managed_full_access": (build(["arn:aws:iam::aws:policy/AmazonDynamoDBFullAccess"]), True, True),
    }
    for name, (template, expect_excess, expect_others) in cases.items():
        grants, excess, others = role_findings(template)
        assert grants, name
        assert bool(excess) == expect_excess, (name, excess)
        assert bool(others) == expect_others, (name, others)
    assert role_findings(build([]))[0] == []  # sin permisos de DynamoDB no hay concesión que comprobar


# ---------------------------------------------------------------------------
# R21.10: el `xfail` del contrato de revocación del Baseline sigue en su sitio
# ---------------------------------------------------------------------------

BASELINE_CONTRACT_TEST = REPO / "experiment" / "treatment-3" / "tests" / "test_blacklist_contract.py"
BASELINE_XFAIL_TEST = "test_baseline_logout_revokes_in_the_skill_table"
#: Fragmentos del motivo, con las palabras exactas del archivo del Baseline: el código base sin Skills no cumple
#: el contrato de la tabla (`token_jti` / `expires_at`), adaptar `revocar_token()` es esfuerzo residual del
#: desarrollador y en el experimento no se aplicó (ningún Skill modifica el código reutilizado, ALC-X).
BASELINE_XFAIL_REASON_PARTS = (
    "El código base de Kiro sin Skills no cumple el contrato de la tabla que genera el Skill 03",
    "token_jti / expires_at",
    "auth_utils.revocar_token()",
    "esfuerzo residual del desarrollador",
    "NO se aplicó",
)


def xfail_marks(source):
    """`{función: [marca]}` de los decoradores `xfail` del código fuente (análisis AST, no texto)."""
    marks = {}
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            invocation = decorator if isinstance(decorator, ast.Call) else None
            target = invocation.func if invocation else decorator
            if not (isinstance(target, ast.Attribute) and target.attr == "xfail"):
                continue
            keywords = {kw.arg: kw.value for kw in invocation.keywords} if invocation else {}
            strict, reason = keywords.pop("strict", None), keywords.pop("reason", None)
            marks.setdefault(node.name, []).append({
                "strict": strict.value if isinstance(strict, ast.Constant) else None,
                "reason": reason.value if isinstance(reason, ast.Constant) else None,
                "extra": sorted(keywords) + (["condición"] if invocation and invocation.args else []),
            })
    return marks


def baseline_xfail_problems(source):
    marks = xfail_marks(source)
    problems = []
    if set(marks) != {BASELINE_XFAIL_TEST}:
        problems.append(f"las marcas están en {sorted(marks)}; se esperaba solo {BASELINE_XFAIL_TEST}")
    for mark in marks.get(BASELINE_XFAIL_TEST, []):
        if mark["strict"] is not True:
            problems.append("la marca no es strict=True")
        if mark["extra"]:
            problems.append(f"la marca tiene parámetros que cambian su efecto: {mark['extra']}")
        reason = mark["reason"] if isinstance(mark["reason"], str) else ""
        problems += [f"el motivo ya no dice {part!r}" for part in BASELINE_XFAIL_REASON_PARTS if part not in reason]
    if len(marks.get(BASELINE_XFAIL_TEST, [])) > 1:
        problems.append("la función tiene más de una marca")
    return problems


def test_baseline_revocation_contract_stays_a_strict_expected_failure_with_its_reason():
    """
    **Validates: Requirements 21.10**. `revocar_token()` del Baseline escribe `jti` y `expira_en` y la tabla
    generada exige `token_jti` y `expires_at`: es código reutilizado que ningún Skill modifica, y por eso GAP-03
    no puede llegar a `cerrada`. La prueba que lo documenta debe seguir marcada, estricta y con su motivo.
    """
    assert BASELINE_CONTRACT_TEST.is_file(), f"no existe {BASELINE_CONTRACT_TEST.relative_to(REPO).as_posix()}"
    problems = baseline_xfail_problems(BASELINE_CONTRACT_TEST.read_text(encoding="utf-8-sig"))
    assert problems == [], problems


def test_baseline_xfail_check_rejects_every_way_of_losing_the_marker():
    reason = " ".join(BASELINE_XFAIL_REASON_PARTS)
    marker = f"@pytest.mark.xfail(strict=True, reason={reason!r})"

    def source(decorator, function=BASELINE_XFAIL_TEST, extra=""):
        return f"import pytest\n\n{decorator}\ndef {function}(baseline):\n    assert True\n{extra}"

    assert baseline_xfail_problems(source(marker)) == []
    broken = {
        "sin marca": source(""),
        "marca sin llamada": source("@pytest.mark.xfail"),
        "sin strict": source(f"@pytest.mark.xfail(reason={reason!r})"),
        "strict falso": source(f"@pytest.mark.xfail(strict=False, reason={reason!r})"),
        "sin ejecutar": source(f"@pytest.mark.xfail(strict=True, run=False, reason={reason!r})"),
        "condicional": source(f"@pytest.mark.xfail(sys.platform == 'win32', strict=True, reason={reason!r})"),
        "otro motivo": source("@pytest.mark.xfail(strict=True, reason='pendiente')"),
        "sin motivo": source("@pytest.mark.xfail(strict=True)"),
        "otra función": source(marker, function="test_otra_cosa"),
        "marca adicional": source(marker, extra=f"\n{marker}\ndef test_otra():\n    assert True\n"),
        "marca duplicada": source(f"{marker}\n{marker}"),
    }
    for name, text in broken.items():
        assert baseline_xfail_problems(text) != [], name


# ===========================================================================
# Caché del authorizer: la decisión efectiva no cambia (tarea 10.6; R9.3, R9.4; Propiedad 19; D-14)
# ===========================================================================
#
# Este bloque se añade al final sin tocar lo anterior. La plantilla del API activa
# `AuthorizerResultTtlInSeconds: 300` y API Gateway guarda la política que devolvió el authorizer en la primera
# petición con un token; durante el TTL la aplica a las demás peticiones con ese token sin volver a invocarlo.
# Hoy el `Allow` nombra solo el `methodArn` de esa primera petición, de modo que el mismo token válido se
# deniega en cualquier otra ruta. D-14 pide que el `Allow` cubra todas las rutas de la etapa
# (`arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/*/*`) y que el `Deny` conserve `Resource: '*'`.
#
# La Propiedad 19 usa `_test_support/apigw.py` (la caché de API Gateway y la regla de comodines de IAM) y dos
# referencias: (1) el authorizer invocado en cada petición (la caché desactivada, que es lo que dice R9.3) y
# (2) el oráculo de la Propiedad 16 (`oracle_decision`): el authorizer decide solo por el token y su
# revocación, nunca por la ruta, así que la decisión correcta es la misma para cualquier ruta del API. Que un
# endpoint sea público o exija token lo decide la plantilla del API (R9.1), no el authorizer.
#
# La caché y el TTL: se supone TTL > 0 y todas las peticiones dentro de él. Que la plantilla fije el TTL no se
# prueba aquí. La revocación sí tiene un retraso con la caché activa (un token revocado sigue permitido hasta que
# vence la entrada); es un límite de API Gateway que documenta la guía, no una diferencia entre la decisión
# con y sin caché sobre un estado de revocación fijo, que es lo que compara esta propiedad.
import pathlib  # noqa: E402
import re  # noqa: E402

from hypothesis import Phase  # noqa: E402

from _test_support import apigw  # noqa: E402

#: Ejemplos generados por Hypothesis para la Propiedad 19 (cada uno emite un token real y simula cuatro
#: decisiones con el handler cargado). Se suman los ejemplos explícitos.
PROPERTY_19_MAX_EXAMPLES = 35

#: Rutas que no están en el manifiesto, para no depender solo de él: la raíz, otro método sobre una ruta
#: conocida, el login con un método que el manifiesto no declara y un módulo que no existe.
SYNTHETIC_ROUTES = (
    ("GET", "/"), ("OPTIONS", "/api/clientes/"), ("DELETE", "/api/auth/login"),
    ("POST", "/api/modulo-nuevo/{id}/accion"))

PATH_PARAMETER = re.compile(r"\{[^}]+\}")


def manifest_routes(manifest):
    """`(método, ruta)` de cada endpoint del manifiesto versionado (`monolith/migration-manifest.json`)."""
    return [(endpoint["method"], endpoint["path"])
            for module in manifest["modules"] for endpoint in module["endpoints"]]


def concrete_request(route, value=7):
    """La petición que un cliente envía de verdad: cada `{parámetro}` de la ruta recibe un valor concreto."""
    method, path = route
    return method, PATH_PARAMETER.sub(str(value), path)


def describe_policy(policy):
    return "; ".join(f"{s['Effect']} {s['Action']} {s['Resource']}" for s in policy["policyDocument"]["Statement"])


def cache_decision_problems(handler, header, routes, expected):
    """
    Incumplimientos de la Propiedad 19 para las peticiones `routes` con el mismo encabezado `header`: la decisión
    con la caché de API Gateway debe ser igual a la del authorizer invocado en cada petición, y las dos iguales a
    `expected` (la decisión del oráculo de la Propiedad 16). Incluye controles de que el simulador se comporta
    como una caché (invoca una vez) y como su ausencia (invoca en cada petición).
    """
    cached = apigw.simulate_api_gateway_cache(header, routes, handler)
    fresh = apigw.simulate_api_gateway_cache(header, routes, handler, use_cache=False)
    problems = []
    if [d.authorizer_invoked for d in cached] != [True] + [False] * (len(routes) - 1):
        problems.append("control del simulador: con caché solo la primera petición invoca al authorizer")
    if [d.authorizer_invoked for d in fresh] != [True] * len(routes):
        problems.append("control del simulador: sin caché cada petición invoca al authorizer")
    for number, (with_cache, without_cache) in enumerate(zip(cached, fresh), start=1):
        where = f"petición {number} ({with_cache.method} {with_cache.path})"
        if without_cache.effect != expected:
            problems.append(
                f"{where}: el authorizer invocado en cada petición dio {without_cache.effect} y el oráculo {expected}")
        if with_cache.effect != without_cache.effect:
            problems.append(
                f"{where}: con caché {with_cache.effect} y sin caché {without_cache.effect}; "
                f"política en caché: [{describe_policy(with_cache.policy)}]; ARN de la petición: {with_cache.method_arn}")
    return problems


# ---------------------------------------------------------------------------
# R9.4: la prueba «política con caché» ya no es xfail (arriba, `test_allow_policy_covers_other_routes_...`)
# ---------------------------------------------------------------------------

def test_the_cache_policy_test_is_a_normal_test_without_xfail():
    """La marca `xfail` se retiró (R9.4, R25.5): ninguna prueba de este archivo la conserva."""
    source = pathlib.Path(__file__).read_text(encoding="utf-8-sig")
    assert xfail_marks(source) == {}, "este archivo no debe tener pruebas xfail"
    assert "test_allow_policy_covers_other_routes_of_the_same_api" in source


# ---------------------------------------------------------------------------
# Controles de no-vacuidad (pasan hoy): el arnés distingue una política amplia de una de ruta única
# ---------------------------------------------------------------------------

STAGE_WIDE, SINGLE_ROUTE = "stage", "route"


def synthetic_authorizer(shape):
    """
    Authorizer sintético que decide por token con el oráculo de la Propiedad 16 y devuelve la política con la
    forma pedida: `SINGLE_ROUTE` (el `Allow` nombra solo el `methodArn` de la petición, como el generado hoy) o
    `STAGE_WIDE` (el `Allow` cubre `<api>/<etapa>/*/*`, como pide D-14). El `Deny` lleva `Resource: '*'`.
    No comparte código con el authorizer generado ni con el simulador.
    """
    def handler(event, context):
        bearer_token = event["authorizationToken"].removeprefix("Bearer ")
        method_arn = event["methodArn"]
        if oracle_decision(bearer_token, JWT_SECRET, set()) == "Allow":
            decision = "Allow"
            resource = method_arn if shape == SINGLE_ROUTE else "/".join(method_arn.split("/")[:2]) + "/*/*"
        else:
            decision, resource = "Deny", "*"
        return {"principalId": "unknown", "policyDocument": {"Version": "2012-10-17", "Statement": [
            {"Action": "execute-api:Invoke", "Effect": decision, "Resource": resource}]}}
    return handler


def test_manifest_routes_come_from_the_versioned_manifest_and_become_concrete_requests(manifest):
    routes = manifest_routes(manifest)
    assert len(routes) == manifest["summary"]["total_endpoints"] > 1
    assert any("{" in path for _method, path in routes)  # el manifiesto tiene rutas con parámetros
    assert not any("{" in concrete_request(route)[1] for route in routes)
    assert concrete_request(("GET", "/api/clientes/{cliente_id}/historial"), 9) == ("GET", "/api/clientes/9/historial")


def test_property_19_check_accepts_a_stage_wide_allow_and_flags_a_single_route_allow(manifest):
    routes = manifest_routes(manifest)
    pair = [concrete_request(routes[0]), concrete_request(routes[-1])]
    assert pair[0] != pair[1]
    header = f"Bearer {issue('valid').token}"

    assert cache_decision_problems(synthetic_authorizer(STAGE_WIDE), header, pair, "Allow") == []

    problems = cache_decision_problems(synthetic_authorizer(SINGLE_ROUTE), header, pair, "Allow")
    assert len(problems) == 1, problems
    assert problems[0].startswith("petición 2 (") and "con caché Deny y sin caché Allow" in problems[0]
    assert pair[0][1] in problems[0] or pair[1][1] in problems[0]

    # La misma ruta dos veces no distingue las dos formas de política: hace falta un par de rutas distintas.
    assert cache_decision_problems(synthetic_authorizer(SINGLE_ROUTE), header, [pair[0], pair[0]], "Allow") == []


def test_property_19_check_compares_against_the_oracle_and_the_cache_semantics(manifest):
    routes = manifest_routes(manifest)
    pair = [concrete_request(routes[0]), concrete_request(routes[-1])]
    header = f"Bearer {issue('valid').token}"
    # Un oráculo que no coincide con el authorizer sin caché se detecta aunque la caché no cambie nada.
    wrong = cache_decision_problems(synthetic_authorizer(STAGE_WIDE), header, pair, "Deny")
    assert len(wrong) == 2 and all("el oráculo Deny" in problem for problem in wrong), wrong
    # Un authorizer que no responde al token no pasa por la caché: la deficiencia es de la política, no del token.
    for kind in INVALID_KINDS:
        header_invalid = f"Bearer {issue(kind).token}"
        for shape in (SINGLE_ROUTE, STAGE_WIDE):
            assert cache_decision_problems(synthetic_authorizer(shape), header_invalid, pair, "Deny") == [], (kind, shape)


def test_the_real_authorizer_denies_every_route_with_the_cache_when_the_token_is_not_accepted(authorizer, manifest):
    """Pasa hoy: un `Deny` con `Resource: '*'` es seguro con la caché (vencido, firma alterada, `alg: none`, revocado)."""
    routes = manifest_routes(manifest)
    pair = [concrete_request(routes[0]), concrete_request(routes[-1])]
    handler = authorizer.module.lambda_handler
    for kind in INVALID_KINDS:
        assert cache_decision_problems(handler, f"Bearer {issue(kind).token}", pair, "Deny") == [], kind
    revoked = issue("valid")
    authorizer.table.revoked.add(revoked.jti)
    assert cache_decision_problems(handler, f"Bearer {revoked.token}", pair, "Deny") == []


def test_the_real_authorizer_policy_in_the_cache_allows_the_route_it_was_issued_for(authorizer, manifest):
    """Pasa hoy: la política del authorizer permite la ruta de la primera petición (el defecto está en las demás)."""
    route = concrete_request(manifest_routes(manifest)[0])
    header = f"Bearer {issue('valid').token}"
    decisions = apigw.simulate_api_gateway_cache(header, [route, route], authorizer.module.lambda_handler)
    assert [(d.effect, d.authorizer_invoked) for d in decisions] == [("Allow", True), ("Allow", False)]
    assert cache_decision_problems(authorizer.module.lambda_handler, header, [route, route], "Allow") == []


# ---------------------------------------------------------------------------
# Property 19
# ---------------------------------------------------------------------------

def test_property_19_authorizer_cache_does_not_change_the_effective_access_decision(authorizer, manifest, caplog):
    """
    **Property 19: La caché del authorizer no cambia la decisión efectiva de acceso.**

    Para todo par de peticiones (método, ruta) presentadas con el mismo token dentro del TTL de la caché, la
    decisión simulada con la caché de API Gateway (la política de la primera petición aplicada a la segunda con
    la regla de comodines de IAM) es igual a la del authorizer invocado en cada petición y a la del oráculo de la
    Propiedad 16 (`Allow` si y solo si el token es válido y no está revocado, para cualquier ruta del API).

    **Validates: Requirements 9.3**

    Los tokens salen de `jwt_tokens()` (válidos y no válidos, emitidos con Flask-JWT-Extended) y las rutas, del
    manifiesto real (con sus parámetros sustituidos por valores concretos) más cuatro rutas sintéticas.
    Hypothesis genera `PROPERTY_19_MAX_EXAMPLES` ejemplos (`deadline=None`) y se añaden ejemplos explícitos: un
    token de cada tipo con dos rutas distintas, uno revocado, uno con `jti` ajenos en la tabla, la misma ruta
    dos veces y un par con una ruta con parámetros. Sin fase de reducción: los ejemplos explícitos ya son
    mínimos y un fallo se informa con el mensaje de `cache_decision_problems`, que nombra la política en caché y
    la petición denegada. Controles de no-vacuidad al final.
    """
    manifest_only = manifest_routes(manifest)
    routes = manifest_only + list(SYNTHETIC_ROUTES)
    seen = Counter()

    def check(token, revoke_this, decoys, first, second):
        revoked = set(decoys) | ({token.jti} if revoke_this else set())
        expected = oracle_decision(token.token, JWT_SECRET, revoked)
        authorizer.table.revoked, authorizer.table.error = set(revoked), None
        caplog.clear()
        problems = cache_decision_problems(
            authorizer.module.lambda_handler, f"Bearer {token.token}", [first, second], expected)
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR], caplog.text
        assert not problems, f"tipo={token.kind} revocado={token.jti in revoked}: " + "; ".join(problems)
        seen[(expected, first == second)] += 1

    first_route, last_route = concrete_request(manifest_only[0]), concrete_request(manifest_only[-1])
    detail_route = concrete_request(next(route for route in manifest_only if "{" in route[1]), 42)
    assert len({first_route, last_route, detail_route}) == 3

    body = check
    for kind in monolith_jwt.JWT_TOKEN_KINDS:
        body = example(token=issue(kind), revoke_this=False, decoys=frozenset(),
                       first=first_route, second=last_route)(body)
    body = example(token=issue("valid"), revoke_this=True, decoys=frozenset(), first=first_route, second=last_route)(body)
    body = example(token=issue("valid"), revoke_this=False, decoys=frozenset({str(uuid.uuid4())}),
                   first=detail_route, second=first_route)(body)
    body = example(token=issue("valid"), revoke_this=False, decoys=frozenset(), first=first_route, second=first_route)(body)

    request_strategy = st.tuples(st.sampled_from(routes), st.integers(1, 9999)).map(
        lambda pair: concrete_request(*pair))
    run = settings(
        max_examples=PROPERTY_19_MAX_EXAMPLES, deadline=None,
        phases=(Phase.explicit, Phase.reuse, Phase.generate))(given(
            token=jwt_tokens(secret=JWT_SECRET),
            revoke_this=st.booleans(),
            decoys=st.frozensets(st.uuids().map(str), max_size=3),
            first=request_strategy,
            second=request_strategy,
        )(body))
    run()

    # No-vacuidad: se vieron las dos decisiones, el par de rutas distintas con un token aceptado (el caso que
    # rompe una política de ruta única) y la misma ruta repetida, y se corrieron todos los ejemplos pedidos.
    assert {decision for (decision, _same_route) in seen} == {"Allow", "Deny"}
    assert ("Allow", False) in seen and ("Deny", False) in seen and ("Allow", True) in seen
    assert sum(seen.values()) >= PROPERTY_19_MAX_EXAMPLES


# ===========================================================================
# Tiempos de espera del cliente de DynamoDB (tarea 10.15, ajuste; R8.5; decisión P-12)
# ===========================================================================
#
# Este bloque se añade al final sin tocar nada de lo anterior. P-12 regula qué hace el authorizer cuando
# DynamoDB falla (`open` permite y registra, `closed` niega), pero solo se aplica si la excepción salta ANTES de
# que la función agote su `Timeout`: con la configuración por defecto de botocore (60 s para conectar, 60 s para
# leer y varios reintentos) y `Timeout: 5`, una caída real de DynamoDB haría que API Gateway recibiera un error de
# la función (500) y no se aplicara ni `open` ni `closed`. Las pruebas de la tarea 10.3 simulan el fallo con una
# excepción inmediata del doble de la tabla y no pueden detectarlo.
#
# La prueba lee la configuración que el handler generado pasa a `boto3` al importarse (el doble de `boto3` la
# registra; no hay red), calcula el peor caso de UNA consulta con la misma fórmula que documenta el comentario
# «Cliente DynamoDB» del handler y lo compara con el `Timeout` de la función en `template-authorizer.yaml`.
import sys  # noqa: E402

from botocore.config import Config  # noqa: E402

from _test_support.lambda_loader import offline_aws_env  # noqa: E402

#: Cada espera de red (conexión y lectura) de una consulta, como máximo, en segundos.
DYNAMODB_MAX_PHASE_TIMEOUT_SECONDS = 2
#: Intentos de una consulta (el inicial y los reintentos): a lo sumo un reintento.
DYNAMODB_MAX_ATTEMPTS = 2
#: Holgura mínima entre el peor caso y el `Timeout` de la función: resolución de DNS (que `connect_timeout` no
#: cubre), resto del handler y devolver la política `open` o `closed`.
DYNAMODB_MIN_TIMEOUT_MARGIN_SECONDS = 1


def worst_case_dynamodb_seconds(connect_timeout, read_timeout, attempts):
    """
    Peor caso de UNA consulta a DynamoDB: cada intento agota la conexión y después la lectura, y antes del reintento
    n el modo `standard` de botocore espera hasta 2 ** (n - 1) s (retardo aleatorio con ese tope). Es el cálculo del
    comentario «Cliente DynamoDB» del handler generado: 2 intentos * (1 s + 1 s) + 1 s = 5 s.
    """
    waits = sum(2 ** (retry - 1) for retry in range(1, attempts))
    return attempts * (connect_timeout + read_timeout) + waits


def attempts_of(retries):
    """
    Intentos totales que permite `retries` (o `None` si no los acota). En `Config`, `max_attempts` cuenta los
    reintentos sin el intento inicial y `total_max_attempts` los cuenta con él.
    """
    if "total_max_attempts" in retries:
        return retries["total_max_attempts"]
    if "max_attempts" in retries:
        return retries["max_attempts"] + 1
    return None


def function_timeout(template):
    """`Timeout` (segundos) de la función del authorizer: el propio de la función o, si no lo declara, el de `Globals`."""
    _function_id, function = authorizer_function(template)
    globals_function = (template.get("Globals") or {}).get("Function") or {}
    value = function["Properties"].get("Timeout", globals_function.get("Timeout"))
    if isinstance(value, dict) and "Ref" in value:
        value = cfn.parameter_defaults(template)[value["Ref"]]
    return float(value)


def dynamodb_clients_built_on_import(generated):
    """
    Importa el `lambda_function.py` generado con un `boto3` de pruebas que registra cada cliente o recurso que se
    le pide: `[(fábrica, argumentos, argumentos con nombre)]`. El `boto3` de pruebas y las variables de entorno se
    retiran al terminar, de modo que `boto3` real vuelve a estar disponible para quien llame después.
    """
    calls = []
    table = FakeBlacklistTable("token_jti")

    def recorder(factory):
        def build(*args, **kwargs):
            calls.append((factory, args, kwargs))
            return FakeDynamoResource(table) if factory == "resource" else None
        return build

    module_name = "authorizer_timeouts_under_test"
    with pytest.MonkeyPatch.context() as patch:
        load_module(
            generated / "authorizer" / "lambda_function.py", module_name,
            env={"JWT_SECRET_KEY": JWT_SECRET, "BLACKLIST_TABLE_NAME": "taller-token-blacklist"},
            monkeypatch=patch,
            fake_modules={"boto3": types.SimpleNamespace(resource=recorder("resource"), client=recorder("client"))})
    sys.modules.pop(module_name, None)
    return calls


def dynamodb_timeout_problems(calls, function_timeout_seconds):
    """
    Incumplimientos del cliente de DynamoDB que pidió el handler: un solo cliente, con conexión y lectura de a lo
    sumo `DYNAMODB_MAX_PHASE_TIMEOUT_SECONDS` s, reintentos acotados en modo `standard` y un peor caso que cabe en
    `function_timeout_seconds` con `DYNAMODB_MIN_TIMEOUT_MARGIN_SECONDS` s de holgura.
    """
    if len(calls) != 1 or calls[0][1][:1] != ("dynamodb",):
        return [f"se esperaba un único cliente de 'dynamodb' al importar el handler; se pidió: "
                f"{[(factory, args) for factory, args, _kwargs in calls]}"]
    config = calls[0][2].get("config")
    if not isinstance(config, Config):
        return ["el cliente de DynamoDB se crea sin `config=Config(...)`: botocore espera 60 s para conectar y 60 s "
                "para leer, y reintenta varias veces"]
    connect, read, retries = config.connect_timeout, config.read_timeout, config.retries or {}
    attempts = attempts_of(retries)
    problems = []
    for name, value in (("connect_timeout", connect), ("read_timeout", read)):
        if not isinstance(value, (int, float)) or not 0 < value <= DYNAMODB_MAX_PHASE_TIMEOUT_SECONDS:
            problems.append(f"{name}={value!r}: debe ser mayor que 0 y como máximo {DYNAMODB_MAX_PHASE_TIMEOUT_SECONDS} s")
    if not isinstance(attempts, int) or not 1 <= attempts <= DYNAMODB_MAX_ATTEMPTS:
        problems.append(f"retries={retries!r}: debe acotar los intentos a {DYNAMODB_MAX_ATTEMPTS} como máximo "
                        f"(un reintento)")
    if retries.get("mode") != "standard":
        problems.append(f"retries={retries!r}: el peor caso solo se calcula para el modo 'standard'")
    if problems:
        return problems
    worst_case = worst_case_dynamodb_seconds(connect, read, attempts)
    if worst_case + DYNAMODB_MIN_TIMEOUT_MARGIN_SECONDS > function_timeout_seconds:
        problems.append(
            f"peor caso de una consulta = {attempts} intentos * ({connect:g} + {read:g}) s + esperas = {worst_case:g} s; "
            f"el Timeout de la función es {function_timeout_seconds:g} s y debe superarlo en al menos "
            f"{DYNAMODB_MIN_TIMEOUT_MARGIN_SECONDS} s para poder devolver la política `open` o `closed`")
    return problems


def test_dynamodb_client_has_short_timeouts_and_its_worst_case_fits_in_the_function_timeout(generated, monkeypatch):
    """
    **Validates: Requirements 8.5** (P-12). El cliente de DynamoDB se crea al importar, con `connect_timeout` y
    `read_timeout` de a lo sumo 2 s y reintentos acotados (modo `standard`, un reintento), y el peor caso de una
    consulta, calculado con esos valores, es menor que el `Timeout` de la función de `template-authorizer.yaml`
    con margen: así la excepción salta antes de que la función se agote y se aplica `REVOCATION_FAIL_MODE`.
    """
    calls = dynamodb_clients_built_on_import(generated)
    timeout = function_timeout(authorizer_template(generated))
    problems = dynamodb_timeout_problems(calls, timeout)
    assert problems == [], problems

    # Control con botocore real: la configuración del handler la acepta boto3 (crear el cliente no abre ninguna
    # conexión) y la resuelve con los mismos intentos totales y tiempos de espera que calcula la prueba.
    boto3 = pytest.importorskip("boto3")
    offline_aws_env(monkeypatch)
    config = calls[0][2]["config"]
    resolved = boto3.client("dynamodb", config=config).meta.config
    assert (resolved.connect_timeout, resolved.read_timeout) == (config.connect_timeout, config.read_timeout)
    assert resolved.retries["total_max_attempts"] == attempts_of(config.retries)
    assert resolved.retries["mode"] == "standard"


def test_dynamodb_timeout_check_accepts_the_chosen_values_and_rejects_each_way_of_breaking_them():
    """Control de no-vacuidad de `dynamodb_timeout_problems`: acepta lo elegido y rechaza cada incumplimiento."""
    def built(config=None, factory="resource"):
        return [(factory, ("dynamodb",), {} if config is None else {"config": config})]

    def standard(**retries):
        return {"mode": "standard", **retries}

    chosen = Config(connect_timeout=1, read_timeout=1, retries=standard(max_attempts=1))
    assert dynamodb_timeout_problems(built(chosen), 8) == []
    assert dynamodb_timeout_problems(built(Config(connect_timeout=1, read_timeout=1, retries=standard(
        total_max_attempts=2))), 8) == []  # la otra forma de decir «un reintento»
    assert dynamodb_timeout_problems(built(Config(connect_timeout=0.5, read_timeout=0.5, retries=standard(
        max_attempts=1))), 5) == []  # peor caso 3 s: cabe en el Timeout de 5 s original

    broken = {
        "sin config (valores por defecto de botocore)": built(),
        "config sin tiempos de espera": built(Config(retries=standard(max_attempts=1))),
        "conexión de 5 s": built(Config(connect_timeout=5, read_timeout=1, retries=standard(max_attempts=1))),
        "lectura de 60 s": built(Config(connect_timeout=1, read_timeout=60, retries=standard(max_attempts=1))),
        "reintentos sin acotar": built(Config(connect_timeout=1, read_timeout=1)),
        "demasiados reintentos": built(Config(connect_timeout=1, read_timeout=1, retries=standard(max_attempts=4))),
        "demasiados intentos totales": built(Config(connect_timeout=1, read_timeout=1, retries=standard(
            total_max_attempts=3))),
        "modo legacy": built(Config(connect_timeout=1, read_timeout=1, retries={"max_attempts": 1, "mode": "legacy"})),
        "modo adaptive": built(Config(connect_timeout=1, read_timeout=1, retries={
            "max_attempts": 1, "mode": "adaptive"})),
        "ningún cliente": [],
        "dos clientes": built(chosen) + built(chosen),
        "otro servicio": [("resource", ("s3",), {"config": chosen})],
    }
    for name, calls in broken.items():
        assert dynamodb_timeout_problems(calls, 8) != [], name

    # El peor caso de los valores elegidos son 5 s: el Timeout original de 5 s no lo cubre y 6 s no deja holgura real.
    assert worst_case_dynamodb_seconds(1, 1, 2) == 5
    assert worst_case_dynamodb_seconds(1, 1, 1) == 2
    assert worst_case_dynamodb_seconds(0.5, 0.5, 2) == 3
    assert dynamodb_timeout_problems(built(chosen), 5) != []
    assert dynamodb_timeout_problems(built(chosen), 5.9) != []
    assert dynamodb_timeout_problems(built(chosen), 6) == []

    # El `Timeout` se lee de la función y, si no lo declara, de `Globals`.
    def template(function_timeout_value=None, global_timeout=None):
        properties = {} if function_timeout_value is None else {"Timeout": function_timeout_value}
        return {"Globals": {"Function": {"Timeout": global_timeout}}, "Resources": {
            "AuthorizerFunction": {"Type": "AWS::Serverless::Function", "Properties": properties}}}

    assert function_timeout(template(global_timeout=8)) == 8
    assert function_timeout(template(function_timeout_value=3, global_timeout=8)) == 3
