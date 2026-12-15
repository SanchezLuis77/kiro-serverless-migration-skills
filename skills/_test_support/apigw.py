"""
apigw.py: simulación de la caché de un Lambda Authorizer de tipo TOKEN en API Gateway (REST), sin AWS.

Qué reproduce (R9.3, Propiedad 19; decisión D-14 de `.kiro/specs/skills-anteproyecto-compliance/design.md`):

  1. Con la caché del authorizer activa (`AuthorizerResultTtlInSeconds` > 0), API Gateway invoca la función
     solo en la PRIMERA petición con una fuente de identidad (aquí, el valor del encabezado
     `Authorization`) y guarda la política que esa función devolvió. Durante el TTL, las peticiones con la
     misma fuente de identidad se resuelven con la política guardada, SIN volver a invocar al authorizer,
     aunque lleguen a otra ruta del mismo API. Se guarda la política `Allow` y también la `Deny`.
     Fuentes: AWS re:Post, "Fix authorization HTTP 403 errors from API Gateway Lambda authorizers"
     (https://repost.aws/knowledge-center/api-gateway-lambda-authorization-errors) y la guía de
     desarrolladores de API Gateway, "Use API Gateway Lambda authorizers"
     (https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html).

  2. Con la política guardada, API Gateway decide cada petición evaluando la política contra el ARN del
     método de ESA petición: `arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/<MÉTODO>/<ruta>`
     (la ruta sin la barra inicial). La petición se permite si y solo si alguna sentencia `Allow` coincide
     con la acción `execute-api:Invoke` y con ese ARN, y ninguna sentencia `Deny` coincide: un `Deny`
     explícito gana y, sin coincidencia, la denegación es implícita. Fuente: reglas de evaluación de IAM
     (https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic.html).

  3. La coincidencia de `Resource` (y de `Action`) usa la regla de comodines de IAM: `*` coincide con
     cualquier cadena de cero o más caracteres y `?` con exactamente un carácter. Un `*` que termina un
     segmento del ARN puede extenderse más allá de los dos puntos y, en la parte final de un ARN de
     `execute-api` (`<api>/<etapa>/<MÉTODO>/<ruta>`), cruza las barras. No hay clases de caracteres ni
     expresiones regulares: `[`, `.`, `+` y similares son literales. Fuente: IAM, elemento `Resource`
     (https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_elements_resource.html).
     El `Resource` se compara distinguiendo mayúsculas; los nombres de acción de IAM no las distinguen.

Qué NO modela: el paso del tiempo (se supone que todas las peticiones llegan dentro del TTL), la clave de
caché por fuente de identidad con varios tokens a la vez (se simula un token por llamada), la caché de la
política de recursos del API ni las condiciones de IAM (`Condition`, `NotAction`, `NotResource`: si una
sentencia las usa se lanza `ValueError` en lugar de ignorarlas en silencio).

Solo biblioteca estándar. Los valores del ARN son sintéticos: la cuenta `123456789012` es la que usa la
documentación de AWS como ejemplo, no una cuenta real.
"""
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Mapping, Tuple

#: Acción que API Gateway evalúa contra la política de un authorizer.
INVOKE_ACTION = "execute-api:Invoke"

#: Valores sintéticos para construir ARN de método (los de los ejemplos de la documentación de AWS).
SYNTHETIC_REGION = "us-east-1"
SYNTHETIC_ACCOUNT = "123456789012"
SYNTHETIC_API_ID = "abc123"
SYNTHETIC_STAGE = "prod"

#: Elementos de sentencia de IAM que este simulador no evalúa; se rechazan en lugar de ignorarse.
_UNSUPPORTED_STATEMENT_ELEMENTS = frozenset(
    {"NotAction", "NotResource", "Principal", "NotPrincipal", "Condition"})

Handler = Callable[[Dict[str, Any], Any], Mapping[str, Any]]


# ---------------------------------------------------------------------------
# Regla de comodines de IAM
# ---------------------------------------------------------------------------

def wildcard_match(pattern: str, value: str, *, ignore_case: bool = False) -> bool:
    """
    True si `value` coincide por completo con `pattern` según la regla de comodines de IAM: `*` coincide
    con cualquier cadena (vacía incluida, y también `/` y `:`), `?` con exactamente un carácter y todo lo
    demás es literal. Sin expresiones regulares ni clases de caracteres.

    Recorre `pattern` y `value` con dos índices y, al fallar tras un `*`, retrocede al último `*` para
    que absorba un carácter más (coste O(len(pattern) * len(value)), sin retroceso exponencial).
    """
    def same(a: str, b: str) -> bool:
        return a.lower() == b.lower() if ignore_case else a == b

    p = v = 0
    star = -1   # posición en `pattern` del último `*` visto
    mark = 0    # posición en `value` desde la que ese `*` absorbe caracteres
    while v < len(value):
        if p < len(pattern) and pattern[p] == "*":
            star, mark = p, v
            p += 1
        elif p < len(pattern) and (pattern[p] == "?" or same(pattern[p], value[v])):
            p += 1
            v += 1
        elif star != -1:
            mark += 1
            v = mark
            p = star + 1
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


# ---------------------------------------------------------------------------
# ARN del método y evaluación de la política
# ---------------------------------------------------------------------------

def build_method_arn(region: str, account: str, api_id: str, stage: str, method: str, path: str) -> str:
    """
    ARN del método de una petición, tal como lo recibe el authorizer en `methodArn`:
    `arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/<MÉTODO>/<ruta sin la barra inicial>`.
    La ruta es la de la petición con sus valores reales (por ejemplo `/api/clientes/7`).
    """
    return (f"arn:aws:execute-api:{region}:{account}:{api_id}/{stage}/"
            f"{method.upper()}/{path.lstrip('/')}")


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def evaluate_policy(policy: Mapping[str, Any], method_arn: str, action: str = INVOKE_ACTION) -> str:
    """
    Decisión efectiva de API Gateway para una petición con `method_arn`, a partir de la política que
    devolvió el authorizer (`policyDocument.Statement[]` con `Effect`, `Action` y `Resource`): "Allow" si
    alguna sentencia `Allow` coincide con `action` y con `method_arn` y ninguna sentencia `Deny` coincide;
    "Deny" en cualquier otro caso (un `Deny` explícito gana; sin coincidencia, denegación implícita).
    """
    allowed = False
    for statement in _as_list(policy["policyDocument"]["Statement"]):
        unsupported = _UNSUPPORTED_STATEMENT_ELEMENTS & set(statement)
        if unsupported:
            raise ValueError(f"el simulador no evalúa {sorted(unsupported)} en una sentencia de la política")
        effect = statement["Effect"]
        if effect not in ("Allow", "Deny"):
            raise ValueError(f"Effect desconocido: {effect!r}")
        applies = (
            any(wildcard_match(pattern, action, ignore_case=True) for pattern in _as_list(statement.get("Action")))
            and any(wildcard_match(pattern, method_arn) for pattern in _as_list(statement.get("Resource"))))
        if not applies:
            continue
        if effect == "Deny":
            return "Deny"
        allowed = True
    return "Allow" if allowed else "Deny"


# ---------------------------------------------------------------------------
# Simulación de la caché
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RequestDecision:
    """
    Resultado de una petición. `effect` es la decisión efectiva ("Allow" o "Deny"); `policy` es la
    política con la que se decidió (la que devolvió el authorizer en esta petición, o la guardada en la
    caché) y `authorizer_invoked` indica si en esta petición se invocó la función.
    """
    method: str
    path: str
    method_arn: str
    effect: str
    authorizer_invoked: bool
    policy: Mapping[str, Any]


def simulate_api_gateway_cache(
        token: str, requests: Iterable[Tuple[str, str]], handler: Handler, *, use_cache: bool = True,
        region: str = SYNTHETIC_REGION, account: str = SYNTHETIC_ACCOUNT,
        api_id: str = SYNTHETIC_API_ID, stage: str = SYNTHETIC_STAGE) -> List[RequestDecision]:
    """
    Decisión de API Gateway para cada petición `(método, ruta)` presentada con el mismo `token`.

    `token` es el valor del encabezado `Authorization` tal como lo envía el cliente (por ejemplo
    `Bearer <jwt>`): la fuente de identidad que va en `authorizationToken` y que forma la clave de la
    caché. `handler(event, context)` es el `lambda_handler` del authorizer; recibe el evento TOKEN que
    construye API Gateway (`type`, `authorizationToken`, `methodArn`) y devuelve la política.

    Con `use_cache=True` (TTL > 0) el handler se invoca solo en la primera petición y su política se
    aplica a todas las siguientes con la regla de comodines de IAM. Con `use_cache=False` (TTL de 0) se
    invoca en cada petición y cada una se decide con la política que el handler devolvió para ella.
    """
    cached = None
    decisions = []
    for method, path in requests:
        arn = build_method_arn(region, account, api_id, stage, method, path)
        invoked = cached is None or not use_cache
        if invoked:
            policy = handler({"type": "TOKEN", "authorizationToken": token, "methodArn": arn}, None)
            if use_cache:
                cached = policy
        else:
            policy = cached
        decisions.append(RequestDecision(
            method=method, path=path, method_arn=arn, effect=evaluate_policy(policy, arn),
            authorizer_invoked=invoked, policy=policy))
    return decisions
