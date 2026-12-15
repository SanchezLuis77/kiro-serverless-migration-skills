"""
Pruebas del simulador de la caché del authorizer (`_test_support/apigw.py`; tarea 10.6, R9.3).

El simulador es el instrumento con el que la Propiedad 19 mide el defecto de la política `Allow` de una
sola ruta, de modo que primero se comprueba él mismo: la regla de comodines de IAM con casos concretos
y contra una implementación de referencia basada en expresiones regulares (que el simulador no usa), la
evaluación de la política (un `Deny` explícito gana, una acción distinta no coincide) y la caché (una sola
invocación y la política de la primera petición aplicada a las demás). Todo con políticas escritas aquí y
sin AWS; la comprobación con el authorizer generado está en `test_s03_authorizer_handler.py`.
"""
import re

import pytest
from hypothesis import given, settings, strategies as st

from _test_support import apigw

ARN_PREFIX = "arn:aws:execute-api:us-east-1:123456789012:abc123/prod"
CLIENTES_ARN = f"{ARN_PREFIX}/GET/api/clientes"
SERVICIOS_ARN = f"{ARN_PREFIX}/POST/api/servicios"


def policy(*statements):
    return {"principalId": "42", "policyDocument": {"Version": "2012-10-17", "Statement": list(statements)}}


def statement(effect, resource, action="execute-api:Invoke"):
    return {"Action": action, "Effect": effect, "Resource": resource}


# ---------------------------------------------------------------------------
# Regla de comodines de IAM
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("pattern, value, expected", [
    # `*`: cero o más caracteres, también `/` y `:`.
    ("*", "", True),
    ("*", "arn:aws:execute-api:us-east-1:123456789012:abc123/prod/GET/api/clientes", True),
    ("a*", "a", True),
    ("a*", "abc", True),
    ("*c", "abc", True),
    ("*c", "abd", False),
    ("a*c", "ac", True),
    ("a*c", "abbbc", True),
    ("a*c", "abbbd", False),
    ("a/*", "a/b/c/d", True),
    ("a/*/*", "a/GET/api/clientes/7", True),
    ("a/*/*", "a/GET/", True),
    ("a/*/*", "a/GET", False),
    ("a:*", "a:b:c", True),
    # Retroceso: el primer `*` debe poder absorber más de lo que parece necesario.
    ("a*b*c", "aXbXbYc", True),
    ("*ab", "aab", True),
    ("*a*a*", "bab", False),
    ("*a*a*", "baba", True),
    ("**", "xyz", True),
    # `?`: exactamente un carácter.
    ("GE?", "GET", True),
    ("GE?", "GE", False),
    ("GE?", "GETS", False),
    ("?", "", False),
    ("?/?", "a/b", True),
    ("?/?", "ab/c", False),
    ("a?c", "a/c", True),
    ("?*", "", False),
    ("?*", "x", True),
    # Sin coincidencia.
    ("abc", "abd", False),
    ("abc", "ab", False),
    ("abc", "abcd", False),
    ("", "", True),
    ("", "a", False),
    # Nada más que `*` y `?` es comodín: el resto es literal (sin clases de caracteres ni expresiones regulares).
    ("[ab]", "a", False),
    ("[ab]", "[ab]", True),
    ("a.c", "abc", False),
    ("a.c", "a.c", True),
    ("a+", "aa", False),
    ("a+", "a+", True),
    ("(a|b)", "a", False),
    ("a\\*", "a\\x", True),   # la barra invertida es un carácter más, no escapa el `*`
    # El `Resource` distingue mayúsculas.
    ("GET", "get", False),
])
def test_wildcard_rule_with_concrete_cases(pattern, value, expected):
    assert apigw.wildcard_match(pattern, value) is expected


def test_wildcard_rule_can_ignore_case_for_action_names():
    assert apigw.wildcard_match("execute-api:invoke", "execute-api:Invoke", ignore_case=True)
    assert not apigw.wildcard_match("execute-api:invoke", "execute-api:Invoke")
    assert apigw.wildcard_match("EXECUTE-API:*", "execute-api:Invoke", ignore_case=True)


def reference_match(pattern, value):
    """Referencia independiente de `wildcard_match`: la regla de IAM traducida a una expresión regular."""
    regex = "".join(".*" if char == "*" else "." if char == "?" else re.escape(char) for char in pattern)
    return re.fullmatch(regex, value, flags=re.DOTALL) is not None


@settings(max_examples=300, deadline=None)
@given(pattern=st.text(alphabet="ab/:*?", max_size=8), value=st.text(alphabet="ab/:*?", max_size=10))
def test_wildcard_rule_agrees_with_the_regular_expression_reference(pattern, value):
    assert apigw.wildcard_match(pattern, value) == reference_match(pattern, value)


# ---------------------------------------------------------------------------
# ARN del método
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method, path, expected", [
    ("GET", "/api/clientes", f"{ARN_PREFIX}/GET/api/clientes"),
    ("get", "/api/clientes/7/historial", f"{ARN_PREFIX}/GET/api/clientes/7/historial"),
    ("POST", "/api/servicios/", f"{ARN_PREFIX}/POST/api/servicios/"),
    ("GET", "/", f"{ARN_PREFIX}/GET/"),
    ("GET", "api/clientes", f"{ARN_PREFIX}/GET/api/clientes"),
])
def test_method_arn_has_the_execute_api_shape(method, path, expected):
    assert apigw.build_method_arn("us-east-1", "123456789012", "abc123", "prod", method, path) == expected


def test_synthetic_values_are_the_documentation_ones():
    assert apigw.SYNTHETIC_ACCOUNT == "123456789012"
    assert apigw.build_method_arn(
        apigw.SYNTHETIC_REGION, apigw.SYNTHETIC_ACCOUNT, apigw.SYNTHETIC_API_ID, apigw.SYNTHETIC_STAGE,
        "GET", "/api/clientes") == CLIENTES_ARN


# ---------------------------------------------------------------------------
# Evaluación de la política
# ---------------------------------------------------------------------------

def test_stage_wide_allow_covers_every_route_of_the_stage():
    stage_policy = policy(statement("Allow", f"{ARN_PREFIX}/*/*"))
    for arn in (CLIENTES_ARN, SERVICIOS_ARN, f"{ARN_PREFIX}/DELETE/api/clientes/7", f"{ARN_PREFIX}/GET/"):
        assert apigw.evaluate_policy(stage_policy, arn) == "Allow", arn


def test_stage_wide_allow_does_not_cover_another_stage_or_another_api():
    stage_policy = policy(statement("Allow", f"{ARN_PREFIX}/*/*"))
    assert apigw.evaluate_policy(stage_policy, CLIENTES_ARN.replace("/prod/", "/dev/")) == "Deny"
    assert apigw.evaluate_policy(stage_policy, CLIENTES_ARN.replace("abc123", "zzz999")) == "Deny"


def test_single_route_allow_covers_only_that_route():
    route_policy = policy(statement("Allow", CLIENTES_ARN))
    assert apigw.evaluate_policy(route_policy, CLIENTES_ARN) == "Allow"
    assert apigw.evaluate_policy(route_policy, SERVICIOS_ARN) == "Deny"
    assert apigw.evaluate_policy(route_policy, f"{CLIENTES_ARN}/7") == "Deny"


def test_explicit_deny_wins_over_a_matching_allow_in_any_order():
    allow, deny = statement("Allow", f"{ARN_PREFIX}/*/*"), statement("Deny", SERVICIOS_ARN)
    for statements in ((allow, deny), (deny, allow)):
        decided = policy(*statements)
        assert apigw.evaluate_policy(decided, SERVICIOS_ARN) == "Deny"
        assert apigw.evaluate_policy(decided, CLIENTES_ARN) == "Allow"


def test_deny_with_star_resource_denies_everything_even_next_to_an_allow():
    decided = policy(statement("Allow", f"{ARN_PREFIX}/*/*"), statement("Deny", "*"))
    assert apigw.evaluate_policy(decided, CLIENTES_ARN) == "Deny"


def test_a_different_action_does_not_match():
    assert apigw.evaluate_policy(policy(statement("Allow", "*", "execute-api:ManageConnections")), CLIENTES_ARN) == "Deny"
    assert apigw.evaluate_policy(policy(statement("Allow", "*", "lambda:InvokeFunction")), CLIENTES_ARN) == "Deny"
    # Una acción con comodín o con otra capitalización sí coincide: los nombres de acción no distinguen mayúsculas.
    assert apigw.evaluate_policy(policy(statement("Allow", "*", "execute-api:*")), CLIENTES_ARN) == "Allow"
    assert apigw.evaluate_policy(policy(statement("Allow", "*", "*")), CLIENTES_ARN) == "Allow"
    assert apigw.evaluate_policy(policy(statement("Allow", "*", "EXECUTE-API:INVOKE")), CLIENTES_ARN) == "Allow"
    # Una acción que no es `Invoke` en una sentencia `Deny` no deniega.
    mixed = policy(statement("Allow", "*"), statement("Deny", "*", "execute-api:ManageConnections"))
    assert apigw.evaluate_policy(mixed, CLIENTES_ARN) == "Allow"


def test_no_matching_statement_is_an_implicit_deny():
    assert apigw.evaluate_policy(policy(), CLIENTES_ARN) == "Deny"
    assert apigw.evaluate_policy(policy(statement("Allow", f"{ARN_PREFIX}/GET/api/otra")), CLIENTES_ARN) == "Deny"


def test_resource_and_statement_can_be_lists_or_single_values():
    listed = policy(statement("Allow", [SERVICIOS_ARN, CLIENTES_ARN]))
    assert apigw.evaluate_policy(listed, CLIENTES_ARN) == "Allow"
    single = {"policyDocument": {"Statement": statement("Allow", CLIENTES_ARN, ["execute-api:Invoke"])}}
    assert apigw.evaluate_policy(single, CLIENTES_ARN) == "Allow"


@pytest.mark.parametrize("element", ["NotAction", "NotResource", "Condition", "Principal"])
def test_statement_elements_the_simulator_does_not_model_are_rejected_not_ignored(element):
    unsupported = {**statement("Allow", "*"), element: {"x": "y"}}
    with pytest.raises(ValueError, match=element):
        apigw.evaluate_policy(policy(unsupported), CLIENTES_ARN)


def test_unknown_effect_is_rejected():
    with pytest.raises(ValueError, match="Effect"):
        apigw.evaluate_policy(policy(statement("Permit", "*")), CLIENTES_ARN)


# ---------------------------------------------------------------------------
# Caché
# ---------------------------------------------------------------------------

class RecordingHandler:
    """Authorizer de prueba: guarda cada evento y devuelve `make_policy(evento, número de invocación)`."""

    def __init__(self, make_policy):
        self.make_policy, self.events = make_policy, []

    def __call__(self, event, context):
        self.events.append(event)
        assert context is None
        return self.make_policy(event, len(self.events))


def one_route(event, _n):
    """Como el authorizer de hoy: el `Allow` nombra solo el `methodArn` de la petición."""
    return policy(statement("Allow", event["methodArn"]))


def whole_stage(event, _n):
    """Como D-14: el `Allow` cubre todas las rutas de la etapa (`<api>/<etapa>/*/*`)."""
    api_and_stage = "/".join(event["methodArn"].split("/")[:2])
    return policy(statement("Allow", f"{api_and_stage}/*/*"))


def denies_everything(_event, _n):
    return policy(statement("Deny", "*"))


ROUTES = [("GET", "/api/clientes"), ("POST", "/api/servicios"), ("DELETE", "/api/clientes/7")]


def test_cache_invokes_the_authorizer_once_and_with_the_first_request_only():
    handler = RecordingHandler(one_route)
    decisions = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, handler)
    assert [d.authorizer_invoked for d in decisions] == [True, False, False]
    assert len(handler.events) == 1
    assert handler.events[0] == {"type": "TOKEN", "authorizationToken": "Bearer abc", "methodArn": CLIENTES_ARN}
    assert [(d.method, d.path) for d in decisions] == ROUTES
    assert [d.method_arn for d in decisions][:2] == [CLIENTES_ARN, SERVICIOS_ARN]


def test_without_cache_the_authorizer_is_invoked_on_every_request():
    handler = RecordingHandler(one_route)
    decisions = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, handler, use_cache=False)
    assert [d.authorizer_invoked for d in decisions] == [True, True, True]
    assert [event["methodArn"] for event in handler.events] == [d.method_arn for d in decisions]


def test_cache_applies_the_policy_of_the_first_request_to_the_later_ones():
    """Con una política distinta en cada invocación, la caché usa la primera y la ausencia de caché cada una."""
    def changing(event, n):
        return whole_stage(event, n) if n == 1 else denies_everything(event, n)

    cached = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(changing))
    fresh = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(changing), use_cache=False)
    assert [d.effect for d in cached] == ["Allow", "Allow", "Allow"]
    assert [d.effect for d in fresh] == ["Allow", "Deny", "Deny"]


def test_broad_allow_policy_gives_the_right_decision_for_every_route_with_the_cache():
    cached = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(whole_stage))
    fresh = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(whole_stage), use_cache=False)
    assert [d.effect for d in cached] == ["Allow"] * 3 == [d.effect for d in fresh]


def test_single_route_allow_policy_gives_the_wrong_decision_for_the_other_routes_with_the_cache():
    cached = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(one_route))
    fresh = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(one_route), use_cache=False)
    assert [d.effect for d in fresh] == ["Allow", "Allow", "Allow"]
    assert [d.effect for d in cached] == ["Allow", "Deny", "Deny"]


def test_a_cached_deny_policy_denies_every_route():
    cached = apigw.simulate_api_gateway_cache("Bearer abc", ROUTES, RecordingHandler(denies_everything))
    assert [d.effect for d in cached] == ["Deny", "Deny", "Deny"]
    assert [d.authorizer_invoked for d in cached] == [True, False, False]


def test_an_empty_list_of_requests_does_not_invoke_the_authorizer():
    handler = RecordingHandler(one_route)
    assert apigw.simulate_api_gateway_cache("Bearer abc", [], handler) == []
    assert handler.events == []
