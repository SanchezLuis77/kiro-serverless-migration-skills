"""
phase_builder.py — Skill 03: funciones Lambda por módulo, API Gateway por fase y rollback por módulo (C03.2, C03.3 y C03.5)

Módulo hermano de `generate_strangler.py` (D-3): solo biblioteca estándar, sin escribir archivos ni
imprimir. Devuelve texto YAML y tablas de datos; `generate_strangler.py` lo importa por la ruta de su
propia carpeta y es quien escribe los archivos.

Qué contiene:

    migration_order(manifest)              módulos de `migration_sequence` en el orden en que se migran.
    phase_module_sets(manifest)            [S_0, S_1, ..., S_N]: S_k son los primeros k módulos (S_0 es vacío).
    endpoint_routes(manifest, migrated, uploads_integration)
                                           tabla de destinos por endpoint, con los campos de cada entrada de
                                           `routing-rules.json` 1.1.0: `endpoint_id`, `module`, `method`, `path`,
                                           `target`, `integration_type`, `authorization` y `deferred_target`.
    CATCH_ALL_ROUTE                        la clave `catch_all` de cada fase de `routing-rules.json`.
    PhaseApiOptions                        `--api-stage`, `--monolith-url` y `--uploads-integration`.
    ModuleFunctionBuilder                  una función Lambda por módulo con endpoints `lambda` (C03.2, D-7).
    PhaseApiBuilder(manifest, options)     la plantilla del API de una fase (C03.3, D-4, D-5, D-6, D-13):
        .render(migrated, comment_lines=()) -> str
        .routes(migrated) -> list           la misma tabla de `endpoint_routes`, con las opciones del builder
        .deployment_id(migrated) -> str     `ApiDeployment<hash8>`
    RollbackBuilder(manifest, options)     el rollback de un módulo en una fase (C03.5, D-5, R11):
        .pairs() -> [(k, modulo)]           cada par fase k y módulo migrado en k (5 + 4 + 3 + 2 + 1 = 15 en el monolito de referencia)
        .file_name(k, modulo) -> str        `rollback/template-api-phase-<k>-without-<modulo>.yaml`
        .render(k, modulo, comment_lines=()) -> str
        .header_lines(k, modulo) -> tuple   líneas de comentario que identifican el rollback

Uso desde el generador:

    options = PhaseApiOptions(api_stage=..., monolith_url=..., uploads_integration=...)
    builder = PhaseApiBuilder(manifest, options)
    sets = phase_module_sets(manifest)
    text0 = builder.render(sets[0])          # fase 0: `template-api-gateway.yaml`
    textk = builder.render(sets[k])          # fase k: `phases/template-api-phase-<k>.yaml`
    rollbacks = RollbackBuilder(manifest, options)
    for k, m in rollbacks.pairs():           # rollback de m en la fase k: `render(S_k - {m})`
        text = rollbacks.render(k, m, rollbacks.header_lines(k, m))   # va en `rollbacks.file_name(k, m)`

`render` es una función pura del CONJUNTO de módulos migrados (D-5): el mismo conjunto produce el mismo
texto, byte a byte, sin fechas ni números de fase. La información de la fase (qué fase es, qué módulo se
migró o se revierte) solo puede viajar en los comentarios del encabezado, con `comment_lines`; una
`Description`, un `Metadata` o un `Outputs` con ese dato harían que la plantilla de una fase y el rollback
del último módulo migrado de la fase siguiente dejaran de ser iguales (R10.4, R11.1, R11.3).

Qué hace la plantilla de una fase:

  - Un `AWS::ApiGateway::Method` por endpoint del manifiesto (R10.3). `AuthorizationType: NONE` si
    `auth_required` es falso y `CUSTOM` con el authorizer en otro caso (D-13, R9.1). El login queda público
    desde la fase 0 (R9.2).
  - El destino de cada endpoint es `lambda:<modulo>` si el módulo está migrado y el endpoint es `lambda`;
    `lambda:uploads` solo con `uploads_integration='uploads'` y `requires_architectural_transformation` (D-6);
    y `monolith` en cualquier otro caso. Los endpoints `fargate` y `app_runner` quedan en el monolito y su
    destino diferido se registra en `deferred_target` (P-8). La integración con el monolito no depende de la
    fase, de modo que el rollback devuelve exactamente la de la fase 0.
  - Un catch-all `ANY /{proxy+}` hacia el monolito, con authorizer, para las rutas que el manifiesto no lista.
  - `ApiDeployment<hash8>` (SHA-256 del conjunto ordenado de rutas e integraciones, D-4) que depende de todos
    los `Method`, y una etapa con `TracingEnabled: true` y solo métricas.
  - Una función `AWS::Serverless::Function` por módulo migrado con endpoints `lambda`, con su rol, su permiso de
    invocación y su salida `<Modulo>FunctionName`.

Decisiones que el diseño deja abiertas:

  - La etapa no activa registro de ejecución ni de acceso: API Gateway exige el rol de CloudWatch Logs de la
    cuenta (`aws apigateway get-account`) y la creación de la etapa falla sin él. Tampoco hay
    `AWS::ApiGateway::Account` ni grupo de logs del API. El registro de acceso se documenta en la guía.
  - El TTL de la caché del authorizer es el parámetro `AuthorizerResultTtlInSeconds` (300 por defecto).
  - El balanceador del monolito es un NLB (`Type: network`), con comprobación de salud HTTP en `/health`; el
    monolito de referencia no define esa ruta y la guía debe declararlo.
  - Los parámetros de las funciones (`FunctionRuntime`, `LambdaCodeBucket`, `JWTSecretKey`, `AttachToVpc`, ...)
    solo existen en las plantillas que tienen al menos una función: un parámetro sin uso sería un hallazgo de
    cfn-lint, y así la diferencia entre fases se limita a lo que usa la función del módulo (R10.4).
  - `AttachToVpc` vale `true` por defecto: el RDS Proxy del Skill 02 está en subredes privadas y las funciones solo
    lo alcanzan desde la VPC (con `false` no tienen `VpcConfig` ni la política de interfaces de red). `<Modulo>CodeKey`
    y `LambdaCodeBucket` no tienen valor por defecto: el código es del desarrollador y la plantilla no adivina dónde está.
    `FunctionTimeout` vale 29 s, el límite de integración de API Gateway.
  - Un manifiesto cuyas rutas no se pueden expresar como `Resource` de API Gateway (un segmento con caracteres no
    permitidos, o dos parámetros de ruta con nombres distintos en el mismo nivel) hace que el constructor de
    `PhaseApiBuilder` lance `ValueError` con el endpoint que lo causa.
  - Dos endpoints con el mismo método y la misma ruta comparten el `Method`; manda el primero del manifiesto.

Rollback por módulo (C03.5, R11):

  - `RollbackBuilder.render(k, m)` es `PhaseApiBuilder.render(S_k - {m})`: la plantilla de la fase k con `m` sin
    migrar. Solo depende del conjunto de módulos, así que aplicar el rollback dos veces da el mismo texto, las rutas
    de los demás módulos migrados no cambian y el rollback del último módulo migrado de la fase k es, byte a byte, la
    plantilla de la fase k-1. No hay pipeline de CI/CD ni script de despliegue (P-13): el archivo se despliega sobre
    el mismo stack, y la guía explica cómo invocarlo desde un pipeline.
  - El nombre del archivo lleva el módulo tal como está en el manifiesto. El esquema del Skill 01 solo exige un
    texto no vacío para el nombre de un módulo, así que el constructor rechaza con `ValueError` un nombre que no
    cumpla `[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}` (separadores de ruta, espacios, signos reservados de Windows, caracteres
    de control y fuera de ASCII): el generador no inventa un nombre saneado que dos módulos podrían compartir.
    Tampoco admite dos módulos cuyos archivos coincidirían en un sistema de archivos que no distingue mayúsculas.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

# Advertencia de revisión profesional (R28.4) y nota de dependencia de servicios propietarios (R28.5),
# D-2 y D-18. Es una copia del bloque común que llevan los scripts de los Skills: cada Skill es
# independiente (no importa código de otro Skill ni de las pruebas) y los textos son los de
# `skills/_test_support/policy.py`. La advertencia va como primer comentario de cada plantilla YAML.
# BEGIN common:professional-review
PROFESSIONAL_REVIEW_WARNING = (
    "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. "
    "Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de "
    "IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación."
)

PROPRIETARY_DEPENDENCY_NOTE = (
    "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios "
    "propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y "
    "Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura."
)
# END common:professional-review

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

DEFAULT_API_STAGE = "prod"
DEFAULT_MONOLITH_URL = "http://internal-monolith-nlb.local"
DEFAULT_ENVIRONMENT = "taller"

#: Carpeta de salida de las plantillas de rollback (design.md, "Skill 03 / Contrato").
ROLLBACK_DIR = "rollback"

UPLOADS_MODULE = "module"
UPLOADS_FUNCTION = "uploads"
UPLOADS_INTEGRATIONS = (UPLOADS_MODULE, UPLOADS_FUNCTION)

TARGET_MONOLITH = "monolith"
TARGET_UPLOADS = "lambda:uploads"
DEFERRED_TARGETS = ("fargate", "app_runner")

#: Clave `catch_all` de cada fase de `routing-rules.json` (design.md, "Data Models").
CATCH_ALL_ROUTE = {"path": "/{proxy+}", "method": "ANY", "target": TARGET_MONOLITH, "authorization": "CUSTOM"}

TEMPLATE_DESCRIPTION = "API Gateway con VPC Link y NLB hacia el monolito para el patrón Strangler Fig - Skill 03"
SKILL_TAG = "Skill-03-Strangler"
TOKEN_BLACKLIST_PATTERN = "AP-token-blacklist"

REST_API_ID = "RestAPI"
AUTHORIZER_ID = "Authorizer"
PROXY_RESOURCE_ID = "ProxyResource"
PROXY_METHOD_ID = "ProxyMethod"
STAGE_ID = "ApiStage"
UPLOADS_PERMISSION_ID = "UploadsInvokePermission"
VPC_CONDITION = "AttachToVpcCondition"

# Identificadores lógicos, parámetros, condiciones y salidas fijos de la plantilla. Los identificadores
# derivados del manifiesto (rutas y módulos) se asignan sin chocar con estos (`_Ids`).
_FIXED_IDS = (
    REST_API_ID, AUTHORIZER_ID, "AuthorizerInvokePermission", "VpcLink", "MonolithNLB", "MonolithTargetGroup",
    "MonolithListener", PROXY_RESOURCE_ID, PROXY_METHOD_ID, STAGE_ID, UPLOADS_PERMISSION_ID, VPC_CONDITION,
    "EnvironmentName", "ApiStageName", "MonolithURL", "AuthorizerResultTtlInSeconds", "FunctionRuntime",
    "FunctionMemorySize", "FunctionTimeout", "FunctionHandler", "LambdaCodeBucket", "JWTSecretKey",
    "DBProxyEndpoint", "DBName", "DBSecretArn", "AttachToVpc", "AttachmentsBucketName", "UploadsFunctionArn",
    "ApiId", "ApiGatewayUrl", "VpcLinkId", "AuthorizerId",
)

#: Nombre de módulo que se puede escribir tal cual en el nombre de archivo del rollback.
_SAFE_MODULE_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")
_STAGE_RULE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_URL_FORBIDDEN = re.compile(r"[\s'\"\x00-\x1f\x7f]")


def _is_monolith_url(value: str) -> bool:
    """URL `http` o `https` con host y, si lo hay, un puerto válido; sin comillas, espacios ni caracteres de control."""
    if not value or _URL_FORBIDDEN.search(value):
        return False
    try:
        parts = urlsplit(value)
        parts.port  # urlsplit valida el puerto al leerlo
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)
_LITERAL_SEGMENT = re.compile(r"[A-Za-z0-9._~:-]+")
_PARAM_SEGMENT = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


# ---------------------------------------------------------------------------
# Serialización YAML mínima
# ---------------------------------------------------------------------------
# Las plantillas se escriben con funciones intrínsecas en forma corta (`!Ref`, `!Sub`, `!GetAtt`, `!If`,
# `!Equals`), como el resto de las plantillas del repositorio. PyYAML no es una dependencia de los Skills, así
# que este módulo trae un serializador de bloque suficiente para lo que genera: mapas, listas, escalares,
# etiquetas intrínsecas y comentarios.

class _Tag:
    """Función intrínseca en forma corta; `value` es un texto o una lista."""
    __slots__ = ("name", "value")

    def __init__(self, name: str, value: Any) -> None:
        self.name = name
        self.value = value


class _Note:
    """Valor con comentarios (y una línea en blanco opcional) antes de su clave o de su elemento."""
    __slots__ = ("value", "comments", "blank")

    def __init__(self, value: Any, comments: Sequence[str] = (), blank: bool = False) -> None:
        self.value = value
        self.comments = tuple(comments)
        self.blank = blank


def _ref(name: str) -> _Tag:
    return _Tag("Ref", name)


def _sub(text: str) -> _Tag:
    return _Tag("Sub", text)


def _get_att(path: str) -> _Tag:
    return _Tag("GetAtt", path)


def _if(condition: str, when_true: Any, when_false: Any) -> _Tag:
    return _Tag("If", [condition, when_true, when_false])


def _import(name_template: str) -> Dict[str, Any]:
    return {"Fn::ImportValue": _sub(name_template)}


_NO_VALUE = _ref("AWS::NoValue")

_PLAIN = re.compile(r"[A-Za-z_](?:[A-Za-z0-9_./:\-]*[A-Za-z0-9_])?")
_YAML_WORDS = frozenset({"true", "false", "yes", "no", "on", "off", "null", "y", "n"})
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _quote(text: str) -> str:
    if _CONTROL.search(text):
        raise ValueError(f"No se puede escribir en YAML un texto con saltos de línea o caracteres de control: {text!r}")
    return "'" + text.replace("'", "''") + "'"


def _text(text: str) -> str:
    """Texto sin comillas si es un identificador seguro (y no una palabra reservada de YAML); con comillas simples si no."""
    if _PLAIN.fullmatch(text) and text.lower() not in _YAML_WORDS:
        return text
    return _quote(text)


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return _text(value)
    raise TypeError(f"Valor no serializable en la plantilla: {value!r}")


def _tag_scalar(tag: _Tag) -> str:
    if not isinstance(tag.value, str):
        raise TypeError(f"!{tag.name} espera un texto o una lista: {tag.value!r}")
    return _quote(tag.value) if tag.name == "Sub" else _text(tag.value)


def _unwrap(node: Any) -> Tuple[Any, Optional[_Note]]:
    return (node.value, node) if isinstance(node, _Note) else (node, None)


def _dump_note(note: _Note, indent: int, out: List[str]) -> None:
    if note.blank:
        out.append("")
    pad = " " * indent
    for comment in note.comments:
        if _CONTROL.search(comment):
            raise ValueError(f"Un comentario no puede tener saltos de línea ni caracteres de control: {comment!r}")
        out.append(f"{pad}# {comment}" if comment else f"{pad}#")


def _dump_value(head: str, value: Any, indent: int, out: List[str]) -> None:
    if isinstance(value, _Tag):
        if isinstance(value.value, list):
            out.append(f"{head} !{value.name}")
            _dump_sequence(value.value, indent + 2, out)
        else:
            out.append(f"{head} !{value.name} {_tag_scalar(value)}")
    elif isinstance(value, dict):
        if value:
            out.append(head)
            _dump_mapping(value, indent + 2, out)
        else:
            out.append(f"{head} {{}}")
    elif isinstance(value, list):
        if value:
            out.append(head)
            _dump_sequence(value, indent + 2, out)
        else:
            out.append(f"{head} []")
    else:
        out.append(f"{head} {_scalar(value)}")


def _dump_mapping(mapping: Dict[str, Any], indent: int, out: List[str]) -> None:
    pad = " " * indent
    for key, raw in mapping.items():
        value, note = _unwrap(raw)
        if note is not None:
            _dump_note(note, indent, out)
        _dump_value(f"{pad}{_text(str(key))}:", value, indent, out)


def _dump_sequence(items: Sequence[Any], indent: int, out: List[str]) -> None:
    pad = " " * indent
    for raw in items:
        value, note = _unwrap(raw)
        if note is not None:
            _dump_note(note, indent, out)
        if isinstance(value, _Tag):
            if isinstance(value.value, list):
                out.append(f"{pad}- !{value.name}")
                _dump_sequence(value.value, indent + 2, out)
            else:
                out.append(f"{pad}- !{value.name} {_tag_scalar(value)}")
        elif isinstance(value, dict) and value:
            block: List[str] = []
            _dump_mapping(value, indent + 2, block)
            out.append(f"{pad}- {block[0][indent + 2:]}")
            out.extend(block[1:])
        elif isinstance(value, (dict, list)):
            raise TypeError("Un elemento de lista vacío o anidado no se usa en estas plantillas")
        else:
            out.append(f"{pad}- {_scalar(value)}")


def _dump_document(header: Sequence[str], document: Dict[str, Any]) -> str:
    out: List[str] = []
    _dump_note(_Note(None, header), 0, out)
    _dump_mapping(document, 0, out)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Manifiesto: módulos, fases y destinos
# ---------------------------------------------------------------------------

def _modules(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list(manifest.get("modules", []))


def _is_lambda(endpoint: Dict[str, Any]) -> bool:
    return endpoint.get("compute_target", "lambda") == "lambda"


def migration_order(manifest: Dict[str, Any]) -> List[str]:
    """
    Módulos de `migration_sequence` en el orden en que se migran (el del Skill 01: puntuación de acoplamiento
    ascendente, desempate por nombre). Se ignora un paso que nombre un módulo que el manifiesto no tiene.
    """
    known = {module["name"] for module in _modules(manifest)}
    return [step["module"] for step in manifest.get("migration_sequence", []) if step.get("module") in known]


def phase_module_sets(manifest: Dict[str, Any]) -> List[FrozenSet[str]]:
    """`[S_0, S_1, ..., S_N]`: S_k son los módulos migrados en la fase k, los primeros k de `migration_order`."""
    order = migration_order(manifest)
    return [frozenset(order[:k]) for k in range(len(order) + 1)]


def _validated_set(manifest: Dict[str, Any], migrated: Iterable[str]) -> FrozenSet[str]:
    chosen = frozenset(migrated)
    unknown = sorted(chosen - {module["name"] for module in _modules(manifest)})
    if unknown:
        raise ValueError(f"El manifiesto no tiene los módulos migrados {unknown}")
    return chosen


def _check_uploads_integration(value: str) -> None:
    if value not in UPLOADS_INTEGRATIONS:
        raise ValueError(f"--uploads-integration debe ser uno de {list(UPLOADS_INTEGRATIONS)}: {value!r}")


def _target_of(endpoint: Dict[str, Any], module: str, migrated: FrozenSet[str], uploads_integration: str) -> str:
    """Destino único del endpoint en una fase (R10.3, D-6): `monolith`, `lambda:<modulo>` o `lambda:uploads`."""
    if module not in migrated or not _is_lambda(endpoint):
        return TARGET_MONOLITH
    if uploads_integration == UPLOADS_FUNCTION and endpoint.get("requires_architectural_transformation"):
        return TARGET_UPLOADS
    return f"lambda:{module}"


def _route_of(endpoint: Dict[str, Any], module: str, migrated: FrozenSet[str], uploads_integration: str) -> Dict[str, Any]:
    target = _target_of(endpoint, module, migrated, uploads_integration)
    compute = endpoint.get("compute_target", "lambda")
    return {
        "endpoint_id": endpoint["id"],
        "module": module,
        "method": endpoint["method"],
        "path": endpoint["path"],
        "target": target,
        "integration_type": "HTTP_PROXY" if target == TARGET_MONOLITH else "AWS_PROXY",
        "authorization": "CUSTOM" if endpoint.get("auth_required", True) else "NONE",
        "deferred_target": compute if compute in DEFERRED_TARGETS else None,
    }


def endpoint_routes(manifest: Dict[str, Any], migrated: Iterable[str],
                    uploads_integration: str = UPLOADS_MODULE) -> List[Dict[str, Any]]:
    """
    Tabla de destinos de una fase: una entrada por endpoint del manifiesto, en el orden del manifiesto, con los
    campos de `endpoint_routes` de `routing-rules.json` 1.1.0. La plantilla de la fase se construye con esta misma
    tabla, de modo que el archivo de reglas y la plantilla no pueden discrepar (R10.3).
    """
    _check_uploads_integration(uploads_integration)
    chosen = _validated_set(manifest, migrated)
    return [
        _route_of(endpoint, module["name"], chosen, uploads_integration)
        for module in _modules(manifest) for endpoint in module["endpoints"]
    ]


# ---------------------------------------------------------------------------
# Opciones
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PhaseApiOptions:
    """
    Opciones del CLI que llegan a la plantilla. Un valor inválido lanza `ValueError` con un mensaje que nombra la
    opción (`--api-stage`, `--monolith-url` o `--uploads-integration`); el generador lo traduce al código de salida 4.
    Las reglas son las de AWS para el nombre de etapa (`[A-Za-z0-9_-]{1,128}`) y una URL `http` o `https` con host y
    sin comillas, espacios ni caracteres de control, de modo que el valor se escribe en el YAML sin riesgo.
    """
    api_stage: str = DEFAULT_API_STAGE
    monolith_url: str = DEFAULT_MONOLITH_URL
    uploads_integration: str = UPLOADS_MODULE

    def __post_init__(self) -> None:
        if not _STAGE_RULE.fullmatch(self.api_stage):
            raise ValueError(f"--api-stage debe cumplir [A-Za-z0-9_-]{{1,128}}: {self.api_stage!r}")
        if not _is_monolith_url(self.monolith_url):
            raise ValueError(
                f"--monolith-url debe ser una URL http o https con host, sin comillas, espacios ni caracteres de control: "
                f"{self.monolith_url!r}")
        _check_uploads_integration(self.uploads_integration)


# ---------------------------------------------------------------------------
# Identificadores lógicos
# ---------------------------------------------------------------------------

def _pascal(text: str) -> str:
    """`ordenes_trabajo` -> `OrdenesTrabajo`: solo letras y dígitos, apto como identificador lógico de CloudFormation."""
    parts = re.findall(r"[A-Za-z0-9]+", text)
    return "".join(part[:1].upper() + part[1:] for part in parts)


def _one_line(text: str) -> str:
    return _CONTROL.sub(" ", text)


class _Ids:
    """
    Asignador determinista de identificadores lógicos. Reserva los fijos y, ante un choque (por ejemplo, un
    segmento `proxy` frente a `ProxyResource`), añade cuatro caracteres hexadecimales del hash de la clave.
    """

    def __init__(self) -> None:
        self._used = {name: "fijo" for name in _FIXED_IDS}

    def take(self, base: str, key: str) -> str:
        candidate = base
        if candidate in self._used:
            tag = hashlib.sha256(key.encode("utf-8")).hexdigest()[:4]
            candidate = f"{base}{tag}"
            counter = 2
            while candidate in self._used:
                candidate = f"{base}{tag}{counter}"
                counter += 1
        self._used[candidate] = key
        return candidate

    def take_family(self, base: str, suffixes: Sequence[str], key: str) -> str:
        """Un prefijo para varios identificadores (`<Prefijo>Function`, `<Prefijo>CodeKey`, ...) que quedan todos libres."""
        prefix = base or "Module"
        if prefix[0].isdigit():
            prefix = "M" + prefix
        tag = hashlib.sha256(key.encode("utf-8")).hexdigest()[:4]
        candidate, counter = prefix, 1
        while any(candidate + suffix in self._used for suffix in suffixes):
            counter += 1
            candidate = f"{prefix}{tag}" if counter == 2 else f"{prefix}{tag}{counter}"
        for suffix in suffixes:
            self._used[candidate + suffix] = key
        return candidate


_MODULE_SUFFIXES = ("Function", "FunctionRole", "FunctionInvokePermission", "CodeKey", "FunctionName")


# ---------------------------------------------------------------------------
# C03.2: función Lambda por módulo
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _ModuleFacts:
    name: str
    ident: str
    has_function: bool
    uses_token_table: bool
    needs_attachments_bucket: bool


class ModuleFunctionBuilder:
    """
    Un `AWS::Serverless::Function` por módulo con endpoints `compute_target = lambda` (R10.1, D-7).

    La función lleva `Runtime`, `MemorySize`, `Timeout` y `Handler` como parámetros, `CodeUri` como objeto S3
    (`LambdaCodeBucket` y `<Modulo>CodeKey`), `Tracing: Active`, las variables `ENVIRONMENT`, `TOKENS_TABLE`,
    `DB_PROXY_ENDPOINT`, `DB_NAME`, `DB_SECRET_ARN` y `JWT_SECRET_KEY` (y `S3_BUCKET_ADJUNTOS` solo si el módulo
    tiene un endpoint de transformación) y un rol propio de permisos mínimos derivados del manifiesto:
    `secretsmanager:GetSecretValue` sobre el secreto de la base; `dynamodb:GetItem` y `dynamodb:PutItem` sobre la
    tabla de revocación solo si algún endpoint del módulo tiene `AP-token-blacklist`; `s3:PutObject` sobre
    `<bucket>/*` solo con un endpoint de transformación; `AWSLambdaBasicExecutionRole` y `AWSXRayDaemonWriteAccess`;
    y `AWSLambdaVPCAccessExecutionRole` con `VpcConfig` solo con `AttachToVpc = true`.

    El Skill no genera ni empaqueta handlers (ALC-X). Los permisos que el manifiesto no revela (por ejemplo SES)
    los agrega el desarrollador.

    `ids` se comparte con `PhaseApiBuilder` para que los identificadores de módulos y rutas no choquen.
    """

    def __init__(self, manifest: Dict[str, Any], ids: Optional[_Ids] = None) -> None:
        self._ids = ids if ids is not None else _Ids()
        self._facts: Dict[str, _ModuleFacts] = {}
        for module in _modules(manifest):
            endpoints = module["endpoints"]
            name = module["name"]
            self._facts[name] = _ModuleFacts(
                name=name,
                ident=self._ids.take_family(_pascal(name), _MODULE_SUFFIXES, f"module:{name}"),
                has_function=any(_is_lambda(endpoint) for endpoint in endpoints),
                uses_token_table=any(
                    pattern.get("code") == TOKEN_BLACKLIST_PATTERN
                    for endpoint in endpoints for pattern in endpoint.get("anti_patterns", [])),
                needs_attachments_bucket=any(endpoint.get("requires_architectural_transformation") for endpoint in endpoints),
            )

    # --- consultas -------------------------------------------------------

    def modules(self) -> List[str]:
        """Módulos que tienen función (al menos un endpoint `lambda`), en el orden del manifiesto."""
        return [name for name, facts in self._facts.items() if facts.has_function]

    def has_function(self, module: str) -> bool:
        return self._facts[module].has_function

    def needs_attachments_bucket(self, module: str) -> bool:
        return self._facts[module].needs_attachments_bucket

    def function_id(self, module: str) -> str:
        return self._facts[module].ident + "Function"

    def role_id(self, module: str) -> str:
        return self._facts[module].ident + "FunctionRole"

    def permission_id(self, module: str) -> str:
        return self._facts[module].ident + "FunctionInvokePermission"

    def code_key_parameter(self, module: str) -> str:
        """`<Modulo>CodeKey`: la clave S3 del paquete del módulo (D-7)."""
        return self._facts[module].ident + "CodeKey"

    def output_id(self, module: str) -> str:
        """`<Modulo>FunctionName`: salida y export `${EnvironmentName}-<Modulo>FunctionName` (contrato de exports)."""
        return self._facts[module].ident + "FunctionName"

    # --- piezas de la plantilla -----------------------------------------

    def shared_parameters(self, attachments_bucket: bool) -> Dict[str, Any]:
        """Parámetros que comparten todas las funciones; la plantilla los declara solo si tiene al menos una."""
        parameters: Dict[str, Any] = {
            "FunctionRuntime": {
                "Type": "String", "Default": "python3.11",
                "Description": "Runtime de las funciones Lambda de los módulos migrados",
            },
            "FunctionMemorySize": {
                "Type": "Number", "Default": 512, "MinValue": 128, "MaxValue": 10240,
                "Description": "Memoria en MB de las funciones Lambda de los módulos migrados",
            },
            "FunctionTimeout": {
                "Type": "Number", "Default": 29, "MinValue": 1, "MaxValue": 900,
                "Description": "Tiempo máximo en segundos de las funciones (API Gateway corta la integración a los 29 s)",
            },
            "FunctionHandler": {
                "Type": "String", "Default": "handler.handler",
                "Description": "Handler del código del desarrollador (archivo.función); el Skill no genera ni empaqueta handlers",
            },
            "LambdaCodeBucket": {
                "Type": "String",
                "Description": "Bucket S3 con los paquetes .zip del código de cada módulo (el desarrollador los sube; ver la guía)",
            },
            "JWTSecretKey": {
                "Type": "String", "NoEcho": True,
                "Description": "Clave JWT: la MISMA del monolito y del authorizer. Sin valor por defecto; no se escribe en ningún archivo",
            },
            "DBProxyEndpoint": {
                "Type": "AWS::SSM::Parameter::Value<String>", "Default": f"/{DEFAULT_ENVIRONMENT}/db/proxy-endpoint",
                "Description": "Ruta SSM del punto de enlace del RDS Proxy (template-ssm.yaml del Skill 02; cambia el prefijo si usas otro EnvironmentName)",
            },
            "DBName": {
                "Type": "AWS::SSM::Parameter::Value<String>", "Default": f"/{DEFAULT_ENVIRONMENT}/db/name",
                "Description": "Ruta SSM del nombre de la base de datos (template-ssm.yaml del Skill 02)",
            },
            "DBSecretArn": {
                "Type": "AWS::SSM::Parameter::Value<String>", "Default": f"/{DEFAULT_ENVIRONMENT}/db/secret-arn",
                "Description": "Ruta SSM del ARN del secreto con las credenciales de la base (template-ssm.yaml del Skill 02)",
            },
            "AttachToVpc": {
                "Type": "String", "Default": "true", "AllowedValues": ["true", "false"],
                "Description": "Con true, las funciones se conectan a las subredes privadas de la VPC del Skill 02 (necesario para alcanzar el RDS Proxy)",
            },
        }
        if attachments_bucket:
            parameters["AttachmentsBucketName"] = {
                "Type": "String",
                "Description": "Bucket S3 de adjuntos (salida BucketName de template-s3.yaml del Skill 04), para los módulos con un endpoint de transformación",
            }
        return parameters

    def conditions(self) -> Dict[str, Any]:
        return {VPC_CONDITION: _Tag("Equals", [_ref("AttachToVpc"), "true"])}

    def module_parameters(self, module: str) -> Dict[str, Any]:
        return {
            self.code_key_parameter(module): {
                "Type": "String",
                "Description": f"Clave S3 del paquete .zip del módulo {_one_line(module)} dentro de LambdaCodeBucket",
            },
        }

    def resources(self, module: str) -> Dict[str, Any]:
        """Rol, función y permiso de invocación del módulo, listos para insertar en `Resources`."""
        facts = self._facts[module]
        function_id, role_id = self.function_id(module), self.role_id(module)
        statements: List[Dict[str, Any]] = [{
            "Sid": "ReadDatabaseSecret", "Effect": "Allow",
            "Action": "secretsmanager:GetSecretValue", "Resource": _ref("DBSecretArn"),
        }]
        if facts.uses_token_table:
            statements.append({
                "Sid": "TokenBlacklistTable", "Effect": "Allow",
                "Action": ["dynamodb:GetItem", "dynamodb:PutItem"],
                "Resource": _import("${EnvironmentName}-TokenBlacklistTableArn"),
            })
        if facts.needs_attachments_bucket:
            statements.append({
                "Sid": "PutAttachments", "Effect": "Allow",
                "Action": "s3:PutObject",
                "Resource": _sub("arn:${AWS::Partition}:s3:::${AttachmentsBucketName}/*"),
            })
        role = {
            "Type": "AWS::IAM::Role",
            "Properties": {
                "AssumeRolePolicyDocument": {
                    "Version": "2012-10-17",
                    "Statement": [{
                        "Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole",
                    }],
                },
                "ManagedPolicyArns": [
                    _sub("arn:${AWS::Partition}:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"),
                    _sub("arn:${AWS::Partition}:iam::aws:policy/AWSXRayDaemonWriteAccess"),
                    _if(VPC_CONDITION,
                        _sub("arn:${AWS::Partition}:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"),
                        _NO_VALUE),
                ],
                "Policies": [{
                    "PolicyName": f"{facts.ident}FunctionAccess",
                    "PolicyDocument": {"Version": "2012-10-17", "Statement": statements},
                }],
            },
        }
        variables: Dict[str, Any] = {
            "ENVIRONMENT": _ref("EnvironmentName"),
            "TOKENS_TABLE": _import("${EnvironmentName}-TokenBlacklistTableName"),
            "DB_PROXY_ENDPOINT": _ref("DBProxyEndpoint"),
            "DB_NAME": _ref("DBName"),
            "DB_SECRET_ARN": _ref("DBSecretArn"),
            "JWT_SECRET_KEY": _ref("JWTSecretKey"),
        }
        if facts.needs_attachments_bucket:
            variables["S3_BUCKET_ADJUNTOS"] = _ref("AttachmentsBucketName")
        function = {
            "Type": "AWS::Serverless::Function",
            "Properties": {
                "Description": f"Función Lambda del módulo {_one_line(module)} (Strangler Fig, Skill 03)",
                "Runtime": _ref("FunctionRuntime"),
                "Handler": _ref("FunctionHandler"),
                "MemorySize": _ref("FunctionMemorySize"),
                "Timeout": _ref("FunctionTimeout"),
                "CodeUri": {"Bucket": _ref("LambdaCodeBucket"), "Key": _ref(self.code_key_parameter(module))},
                "Role": _get_att(f"{role_id}.Arn"),
                "Tracing": "Active",
                "Environment": {"Variables": variables},
                "VpcConfig": {
                    "Fn::If": [
                        VPC_CONDITION,
                        {
                            "SecurityGroupIds": [_import("${EnvironmentName}-LambdaSG")],
                            "SubnetIds": [
                                _import("${EnvironmentName}-PrivateSubnet1"),
                                _import("${EnvironmentName}-PrivateSubnet2"),
                            ],
                        },
                        _NO_VALUE,
                    ],
                },
                "Tags": {"ManagedBy": SKILL_TAG},
            },
        }
        permission = {
            "Type": "AWS::Lambda::Permission",
            "Properties": {
                "FunctionName": _ref(function_id),
                "Action": "lambda:InvokeFunction",
                "Principal": "apigateway.amazonaws.com",
                "SourceArn": _sub(f"arn:${{AWS::Partition}}:execute-api:${{AWS::Region}}:${{AWS::AccountId}}:${{{REST_API_ID}}}/*/*/*"),
            },
        }
        banner = f"Módulo {_one_line(module)}: rol de permisos mínimos, función y permiso para que este API la invoque"
        return {role_id: _Note(role, [banner], blank=True), function_id: function, self.permission_id(module): permission}

    def outputs(self, module: str) -> Dict[str, Any]:
        return {
            self.output_id(module): {
                "Description": f"Nombre de la función Lambda del módulo {_one_line(module)}",
                "Value": _ref(self.function_id(module)),
                "Export": {"Name": _sub(f"${{EnvironmentName}}-{self.output_id(module)}")},
            },
        }


# ---------------------------------------------------------------------------
# C03.3: la plantilla del API de una fase
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Entry:
    """Un endpoint del manifiesto con lo que la plantilla necesita de él."""
    module: str
    endpoint: Dict[str, Any]
    method: str
    uri_path: str
    segments: Tuple[str, ...]
    params: Tuple[str, ...]
    method_key: Tuple[Tuple[str, ...], str]


class PhaseApiBuilder:
    """
    La plantilla completa del API de una fase (D-4, D-5): `RestApi`, `Authorizer`, un `Resource` por segmento de
    ruta, un `Method` por endpoint del manifiesto, `ApiDeployment<hash8>`, la etapa, el VPC Link y el NLB hacia el
    monolito, el catch-all `{proxy+}` al monolito con authorizer y las funciones de los módulos migrados.

    `render(migrated)` es una función pura del conjunto de módulos migrados: no cambia el estado del builder y el
    mismo conjunto da el mismo texto. Los identificadores lógicos de `Resource` y `Method` salen del manifiesto, no de
    la fase, y por eso son estables entre fases (R10.4).
    """

    def __init__(self, manifest: Dict[str, Any], options: Optional[PhaseApiOptions] = None) -> None:
        self.manifest = manifest
        self.options = options if options is not None else PhaseApiOptions()
        self._ids = _Ids()
        self.functions = ModuleFunctionBuilder(manifest, self._ids)
        self._module_names = [module["name"] for module in _modules(manifest)]
        self._entries = self._read_entries()
        self._check_sibling_parameters()
        self._resource_ids: Dict[Tuple[str, ...], str] = {}
        self._method_ids: Dict[Tuple[Tuple[str, ...], str], str] = {}
        self._allocate_route_ids()

    # --- lectura del manifiesto -----------------------------------------

    def _read_entries(self) -> List[_Entry]:
        entries: List[_Entry] = []
        for module in _modules(self.manifest):
            for endpoint in module["endpoints"]:
                path = endpoint["path"] if endpoint["path"].startswith("/") else "/" + endpoint["path"]
                segments = tuple(part for part in path.split("/") if part)
                params: List[str] = []
                for part in segments:
                    found = _PARAM_SEGMENT.fullmatch(part)
                    if found:
                        params.append(found.group(1))
                    elif not _LITERAL_SEGMENT.fullmatch(part):
                        raise ValueError(
                            f"El endpoint {endpoint['id']} tiene la ruta {endpoint['path']!r}: el segmento {part!r} no se puede "
                            f"expresar como recurso de API Gateway (solo letras, números y . _ ~ : -, o un parámetro {{nombre}})")
                entries.append(_Entry(
                    module=module["name"], endpoint=endpoint, method=endpoint["method"].upper(), uri_path=path,
                    segments=segments, params=tuple(params), method_key=(segments, endpoint["method"].upper())))
        return entries

    def _check_sibling_parameters(self) -> None:
        """API Gateway admite un solo parámetro de ruta por nivel: `/x/{a}` y `/x/{b}` no pueden convivir."""
        seen: Dict[Tuple[str, ...], Dict[str, str]] = {}
        for entry in self._entries:
            for end in range(1, len(entry.segments) + 1):
                key = entry.segments[:end]
                if _PARAM_SEGMENT.fullmatch(key[-1]):
                    seen.setdefault(key[:-1], {}).setdefault(key[-1], entry.endpoint["id"])
        for parent, names in seen.items():
            if len(names) > 1:
                (first, first_id), (second, second_id) = list(names.items())[:2]
                raise ValueError(
                    f"Los endpoints {first_id} y {second_id} usan los parámetros de ruta {first} y {second} en el mismo nivel "
                    f"de /{'/'.join(parent)}: API Gateway admite un solo parámetro por nivel")

    def _allocate_route_ids(self) -> None:
        keys = set()
        for entry in self._entries:
            keys.update(entry.segments[:end] for end in range(1, len(entry.segments) + 1))
        for key in sorted(keys):
            core = "".join(_pascal(_PARAM_SEGMENT.sub(r"\1", part)) for part in key)
            self._resource_ids[key] = self._ids.take(f"{core or 'Path'}Resource", "resource:" + "/".join(key))
        for method_key in sorted({entry.method_key for entry in self._entries}):
            segments, method = method_key
            core = "".join(_pascal(_PARAM_SEGMENT.sub(r"\1", part)) for part in segments) or "Root"
            self._method_ids[method_key] = self._ids.take(
                f"{core}{method.capitalize()}Method", f"method:{method} /{'/'.join(segments)}")

    # --- tabla de destinos y despliegue ---------------------------------

    def routes(self, migrated: Iterable[str]) -> List[Dict[str, Any]]:
        """Tabla de destinos de la fase con las opciones de este builder (ver `endpoint_routes`)."""
        return endpoint_routes(self.manifest, migrated, self.options.uploads_integration)

    def _method_rows(self, routes: Sequence[Dict[str, Any]]) -> List[Tuple[_Entry, Dict[str, Any]]]:
        """El primer endpoint de cada (método, ruta) con su ruta: lo que se convierte en un `Method`."""
        seen = set()
        rows = []
        for entry, route in zip(self._entries, routes):
            if entry.method_key not in seen:
                seen.add(entry.method_key)
                rows.append((entry, route))
        return rows

    @staticmethod
    def _digest(rows: Sequence[Tuple[_Entry, Dict[str, Any]]]) -> str:
        """Primeros 8 caracteres hexadecimales del SHA-256 del conjunto ordenado de rutas e integraciones (D-4)."""
        described = sorted([entry.method, entry.uri_path, route["authorization"], route["target"]] for entry, route in rows)
        described.append([CATCH_ALL_ROUTE["method"], CATCH_ALL_ROUTE["path"], CATCH_ALL_ROUTE["authorization"], TARGET_MONOLITH])
        text = json.dumps(described, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]

    def deployment_id(self, migrated: Iterable[str]) -> str:
        """`ApiDeployment<hash8>`: cambia cuando cambian las rutas o sus integraciones, y solo entonces."""
        routes = self.routes(migrated)
        return "ApiDeployment" + self._digest(self._method_rows(routes))

    # --- piezas -----------------------------------------------------------

    def _parameters(self, functions: Sequence[str], uploads_used: bool) -> Dict[str, Any]:
        parameters: Dict[str, Any] = {
            "EnvironmentName": {
                "Type": "String", "Default": DEFAULT_ENVIRONMENT,
                "Description": "Nombre del entorno; debe coincidir con el de los stacks de VPC y del authorizer",
            },
            "ApiStageName": {
                "Type": "String", "Default": self.options.api_stage,
                "Description": "Nombre de la etapa de API Gateway",
            },
            "MonolithURL": {
                "Type": "String", "Default": self.options.monolith_url,
                "Description": "URL del monolito Flask (NLB interno o servicio ECS)",
            },
            "AuthorizerResultTtlInSeconds": {
                "Type": "Number", "Default": 300, "MinValue": 0, "MaxValue": 3600,
                "Description": "Segundos que API Gateway guarda en caché la decisión del authorizer (0 la desactiva); con un valor mayor que 0, un token revocado se acepta hasta que la caché expire",
            },
        }
        if functions:
            parameters.update(self.functions.shared_parameters(
                any(self.functions.needs_attachments_bucket(module) for module in functions)))
            for module in functions:
                parameters.update(self.functions.module_parameters(module))
        if uploads_used:
            parameters["UploadsFunctionArn"] = {
                "Type": "String",
                "Description": "ARN de la función de subida de archivos (Skill 04) a la que van los endpoints de transformación",
            }
        return parameters

    def _api_resources(self) -> Dict[str, Any]:
        resources: Dict[str, Any] = {}
        resources[REST_API_ID] = _Note({
            "Type": "AWS::ApiGateway::RestApi",
            "Properties": {
                "Name": _sub("${EnvironmentName}-api"),
                "Description": "API Gateway para la migración Strangler Fig",
                "EndpointConfiguration": {"Types": ["REGIONAL"]},
                "Tags": [
                    {"Key": "Name", "Value": _sub("${EnvironmentName}-api")},
                    {"Key": "ManagedBy", "Value": SKILL_TAG},
                ],
            },
        }, ["API y authorizer (la función del authorizer se crea en template-authorizer.yaml y su ARN se importa)"])
        resources[AUTHORIZER_ID] = {
            "Type": "AWS::ApiGateway::Authorizer",
            "Properties": {
                "Name": _sub("${EnvironmentName}-jwt-authorizer"),
                "Type": "TOKEN",
                "AuthorizerUri": {
                    "Fn::Sub": [
                        "arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${AuthorizerArn}/invocations",
                        {"AuthorizerArn": _import("${EnvironmentName}-AuthorizerFunctionArn")},
                    ],
                },
                "AuthorizerResultTtlInSeconds": _ref("AuthorizerResultTtlInSeconds"),
                "IdentitySource": "method.request.header.Authorization",
                "RestApiId": _ref(REST_API_ID),
            },
        }
        resources["AuthorizerInvokePermission"] = {
            "Type": "AWS::Lambda::Permission",
            "Properties": {
                "FunctionName": _import("${EnvironmentName}-AuthorizerFunctionArn"),
                "Action": "lambda:InvokeFunction",
                "Principal": "apigateway.amazonaws.com",
                "SourceArn": _sub(f"arn:${{AWS::Partition}}:execute-api:${{AWS::Region}}:${{AWS::AccountId}}:${{{REST_API_ID}}}/authorizers/${{{AUTHORIZER_ID}}}"),
            },
        }
        resources["VpcLink"] = _Note({
            "Type": "AWS::ApiGateway::VpcLink",
            "Properties": {
                "Name": _sub("${EnvironmentName}-vpc-link"),
                "Description": "Conexión privada al monolito Flask",
                "TargetArns": [_ref("MonolithNLB")],
            },
        }, ["Acceso privado al monolito: VPC Link y NLB interno (el monolito registra sus destinos en el grupo de destino)"], blank=True)
        resources["MonolithNLB"] = {
            "Type": "AWS::ElasticLoadBalancingV2::LoadBalancer",
            "Properties": {
                "Name": _sub("${EnvironmentName}-monolith-nlb"),
                "Type": "network",
                "Scheme": "internal",
                "Subnets": [_import("${EnvironmentName}-PrivateSubnet1"), _import("${EnvironmentName}-PrivateSubnet2")],
                "Tags": [{"Key": "Name", "Value": _sub("${EnvironmentName}-monolith-nlb")}],
            },
        }
        resources["MonolithTargetGroup"] = _Note({
            "Type": "AWS::ElasticLoadBalancingV2::TargetGroup",
            "Properties": {
                "Name": _sub("${EnvironmentName}-monolith-tg"),
                "Port": 5000,
                "Protocol": "TCP",
                "VpcId": _import("${EnvironmentName}-VPCId"),
                "HealthCheckEnabled": True,
                "HealthCheckProtocol": "HTTP",
                "HealthCheckPath": "/health",
                "HealthCheckIntervalSeconds": 30,
                "TargetType": "ip",
            },
        }, ["La comprobación de salud HTTP consulta /health: el monolito debe responder en esa ruta (ver la guía)"])
        resources["MonolithListener"] = {
            "Type": "AWS::ElasticLoadBalancingV2::Listener",
            "Properties": {
                "DefaultActions": [{"Type": "forward", "TargetGroupArn": _ref("MonolithTargetGroup")}],
                "LoadBalancerArn": _ref("MonolithNLB"),
                "Port": 5000,
                "Protocol": "TCP",
            },
        }
        return resources

    def _resource_nodes(self) -> Dict[str, Any]:
        """Un `Resource` por segmento de ruta del manifiesto (iguales en todas las fases) y el de `{proxy+}`."""
        nodes: Dict[str, Any] = {}
        for key in sorted(self._resource_ids):
            parent = self._resource_ids.get(key[:-1])
            nodes[self._resource_ids[key]] = {
                "Type": "AWS::ApiGateway::Resource",
                "Properties": {
                    "ParentId": _ref(parent) if parent else _get_att(f"{REST_API_ID}.RootResourceId"),
                    "PathPart": key[-1],
                    "RestApiId": _ref(REST_API_ID),
                },
            }
        if nodes:
            first = next(iter(nodes))
            nodes[first] = _Note(nodes[first], ["Rutas del manifiesto: un recurso por segmento"], blank=True)
        nodes[PROXY_RESOURCE_ID] = _Note({
            "Type": "AWS::ApiGateway::Resource",
            "Properties": {
                "ParentId": _get_att(f"{REST_API_ID}.RootResourceId"),
                "PathPart": "{proxy+}",
                "RestApiId": _ref(REST_API_ID),
            },
        }, ["Cualquier otra ruta va al monolito"], blank=True)
        return nodes

    def _function_uri(self, function_arn_reference: str) -> _Tag:
        return _sub("arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/"
                    + function_arn_reference + "/invocations")

    def _integration(self, entry: _Entry, route: Dict[str, Any]) -> Dict[str, Any]:
        target = route["target"]
        if target == TARGET_MONOLITH:
            integration: Dict[str, Any] = {
                "Type": "HTTP_PROXY",
                "IntegrationHttpMethod": entry.method,
                "Uri": _sub("${MonolithURL}" + entry.uri_path),
                "ConnectionType": "VPC_LINK",
                "ConnectionId": _ref("VpcLink"),
            }
            if entry.params:
                integration["RequestParameters"] = {
                    f"integration.request.path.{name}": f"method.request.path.{name}" for name in entry.params}
            return integration
        if target == TARGET_UPLOADS:
            uri = self._function_uri("${UploadsFunctionArn}")
        else:
            uri = self._function_uri("${" + self.functions.function_id(route["module"]) + ".Arn}")
        return {"Type": "AWS_PROXY", "IntegrationHttpMethod": "POST", "Uri": uri}

    def _method_nodes(self, rows: Sequence[Tuple[_Entry, Dict[str, Any]]]) -> Dict[str, Any]:
        nodes: Dict[str, Any] = {}
        ordered = sorted(rows, key=lambda row: row[0].method_key)
        for entry, route in ordered:
            parent = self._resource_ids.get(entry.segments)
            properties: Dict[str, Any] = {
                "RestApiId": _ref(REST_API_ID),
                "ResourceId": _ref(parent) if parent else _get_att(f"{REST_API_ID}.RootResourceId"),
                "HttpMethod": entry.method,
                "AuthorizationType": route["authorization"],
            }
            if route["authorization"] == "CUSTOM":
                properties["AuthorizerId"] = _ref(AUTHORIZER_ID)
            if entry.params:
                properties["RequestParameters"] = {f"method.request.path.{name}": True for name in entry.params}
            properties["Integration"] = self._integration(entry, route)
            node = {"Type": "AWS::ApiGateway::Method", "Properties": properties}
            nodes[self._method_ids[entry.method_key]] = node
        if nodes:
            first = next(iter(nodes))
            nodes[first] = _Note(nodes[first], ["Un Method por endpoint del manifiesto: NONE si auth_required es falso, CUSTOM si es verdadero"], blank=True)
        nodes[PROXY_METHOD_ID] = {
            "Type": "AWS::ApiGateway::Method",
            "Properties": {
                "RestApiId": _ref(REST_API_ID),
                "ResourceId": _ref(PROXY_RESOURCE_ID),
                "HttpMethod": "ANY",
                "AuthorizationType": "CUSTOM",
                "AuthorizerId": _ref(AUTHORIZER_ID),
                "RequestParameters": {"method.request.path.proxy": True},
                "Integration": {
                    "Type": "HTTP_PROXY",
                    "IntegrationHttpMethod": "ANY",
                    "Uri": _sub("${MonolithURL}/{proxy}"),
                    "ConnectionType": "VPC_LINK",
                    "ConnectionId": _ref("VpcLink"),
                    "RequestParameters": {"integration.request.path.proxy": "method.request.path.proxy"},
                    "PassthroughBehavior": "WHEN_NO_MATCH",
                },
            },
        }
        return nodes

    def _outputs(self, functions: Sequence[str]) -> Dict[str, Any]:
        outputs: Dict[str, Any] = {
            "ApiId": {
                "Description": "ID de la REST API",
                "Value": _ref(REST_API_ID),
                "Export": {"Name": _sub("${EnvironmentName}-ApiId")},
            },
            "ApiGatewayUrl": {
                "Description": "URL de la etapa del API",
                "Value": _sub("https://${" + REST_API_ID + "}.execute-api.${AWS::Region}.${AWS::URLSuffix}/${ApiStageName}"),
                "Export": {"Name": _sub("${EnvironmentName}-ApiGatewayUrl")},
            },
            "VpcLinkId": {
                "Description": "ID del VPC Link",
                "Value": _ref("VpcLink"),
                "Export": {"Name": _sub("${EnvironmentName}-VpcLinkId")},
            },
            "AuthorizerId": {
                "Description": "ID del authorizer del API",
                "Value": _ref(AUTHORIZER_ID),
                "Export": {"Name": _sub("${EnvironmentName}-AuthorizerId")},
            },
        }
        for module in functions:
            outputs.update(self.functions.outputs(module))
        return outputs

    # --- render ----------------------------------------------------------

    def _header(self, chosen: FrozenSet[str], comment_lines: Sequence[str]) -> List[str]:
        in_lambda = [module for module in migration_order(self.manifest) if module in chosen]
        in_monolith = [name for name in self._module_names if name not in chosen]
        lines = [
            PROFESSIONAL_REVIEW_WARNING,
            "",
            "Skill 03 (Strangler Fig): plantilla completa del API. Para cambiar de fase se despliega la plantilla de la fase",
            "siguiente, o la de rollback, sobre el mismo stack.",
            "Módulos migrados a Lambda: " + (", ".join(_one_line(m) for m in in_lambda) or "ninguno"),
            "Módulos en el monolito: " + (", ".join(_one_line(m) for m in in_monolith) or "ninguno"),
        ]
        extra = [str(line) for line in comment_lines]
        if extra:
            lines.append("")
            lines.extend(extra)
        return lines

    def render(self, migrated: Iterable[str] = (), comment_lines: Sequence[str] = ()) -> str:
        """
        Texto YAML de la plantilla del API con los módulos `migrated` en Lambda y los demás en el monolito.

        Función pura del conjunto `migrated` (D-5). `comment_lines` añade líneas al encabezado de comentarios (por
        ejemplo, la fase y el módulo que se migra o se revierte); es la única forma de dar información de fase.
        Lanza `ValueError` si `migrated` nombra un módulo que el manifiesto no tiene.
        """
        chosen = _validated_set(self.manifest, migrated)
        routes = self.routes(chosen)
        rows = self._method_rows(routes)
        functions = [module for module in self._module_names if module in chosen and self.functions.has_function(module)]
        uploads_used = any(route["target"] == TARGET_UPLOADS for _entry, route in rows)

        resources = self._api_resources()
        resources.update(self._resource_nodes())
        method_nodes = self._method_nodes(rows)
        resources.update(method_nodes)
        for module in functions:
            resources.update(self.functions.resources(module))
        if uploads_used:
            resources[UPLOADS_PERMISSION_ID] = _Note({
                "Type": "AWS::Lambda::Permission",
                "Properties": {
                    "FunctionName": _ref("UploadsFunctionArn"),
                    "Action": "lambda:InvokeFunction",
                    "Principal": "apigateway.amazonaws.com",
                    "SourceArn": _sub(f"arn:${{AWS::Partition}}:execute-api:${{AWS::Region}}:${{AWS::AccountId}}:${{{REST_API_ID}}}/*/*/*"),
                },
            }, ["Permiso para que este API invoque la función de subida de archivos (Skill 04)"], blank=True)

        deployment_id = "ApiDeployment" + self._digest(rows)
        resources[deployment_id] = _Note({
            "Type": "AWS::ApiGateway::Deployment",
            "DependsOn": sorted(method_nodes),
            "Properties": {"RestApiId": _ref(REST_API_ID)},
        }, ["Despliegue: el identificador lleva el hash de las rutas y sus integraciones, de modo que cada cambio fuerza uno nuevo"],
            blank=True)
        resources[STAGE_ID] = _Note({
            "Type": "AWS::ApiGateway::Stage",
            "Properties": {
                "StageName": _ref("ApiStageName"),
                "RestApiId": _ref(REST_API_ID),
                "DeploymentId": _ref(deployment_id),
                "Description": _sub("Stage ${ApiStageName} - Strangler Fig"),
                "TracingEnabled": True,
                "MethodSettings": [{"ResourcePath": "/*", "HttpMethod": "*", "MetricsEnabled": True}],
            },
        }, ["Etapa: trazado X-Ray y métricas. El registro de ejecución y de acceso no se activa porque exige el rol de",
            "CloudWatch Logs de la cuenta (ver la guía)"])

        document: Dict[str, Any] = {
            "AWSTemplateFormatVersion": "2010-09-09",
            "Transform": "AWS::Serverless-2016-10-31",
            "Description": TEMPLATE_DESCRIPTION,
            "Parameters": _Note(self._parameters(functions, uploads_used), blank=True),
        }
        if functions:
            document["Conditions"] = _Note(self.functions.conditions(), blank=True)
        document["Resources"] = _Note(resources, blank=True)
        document["Outputs"] = _Note(self._outputs(functions), blank=True)
        return _dump_document(self._header(chosen, comment_lines), document)


# ---------------------------------------------------------------------------
# C03.5: rollback por módulo
# ---------------------------------------------------------------------------

class RollbackBuilder:
    """
    El rollback de un módulo migrado en una fase (R11, D-5): `render(k, m)` es `PhaseApiBuilder.render(S_k \\ {m})`,
    la plantilla de la fase k con `m` sin migrar.

    Como `PhaseApiBuilder.render` es una función pura del conjunto de módulos migrados, el resultado solo depende de
    `S_k \\ {m}`: aplicar el rollback dos veces da el mismo texto (R11.3), las rutas de los demás módulos migrados no
    cambian (R11.2), las de `m` vuelven a la integración del monolito de la fase 0 (R11.1) y el rollback del último
    módulo migrado de la fase k es la plantilla de la fase k-1. No genera pipeline de CI/CD ni script de despliegue
    (P-13, R11.4).

    Un rollback existe para cada par `(k, m)` con `1 <= k <= N` y `m` entre los k primeros módulos de
    `migration_sequence` (`pairs()`); pedir otro par lanza `ValueError`. La información de fase y de módulo solo
    puede ir en comentarios YAML (`comment_lines`, `header_lines`), nunca en `Description`, `Metadata` ni `Outputs`.

    El constructor lanza `ValueError` si el nombre de un módulo de la secuencia no sirve como parte del nombre de
    archivo (`[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}`) o si dos módulos darían el mismo archivo en un sistema de archivos
    que no distingue mayúsculas, y también lo que lance el constructor de `PhaseApiBuilder`.
    """

    def __init__(self, manifest: Dict[str, Any], options: Optional[PhaseApiOptions] = None) -> None:
        self._api = PhaseApiBuilder(manifest, options)
        self._order = migration_order(manifest)
        self._sets = phase_module_sets(manifest)
        for module in dict.fromkeys(self._order):
            if not isinstance(module, str) or not _SAFE_MODULE_FILE.fullmatch(module):
                raise ValueError(
                    f"El nombre del módulo {module!r} no sirve para el nombre del archivo de rollback "
                    f"({ROLLBACK_DIR}/template-api-phase-<k>-without-<modulo>.yaml): debe cumplir "
                    f"[A-Za-z0-9_][A-Za-z0-9_.-]{{0,127}}. El generador no lo sanea porque dos módulos podrían quedar con el mismo archivo")
        written: Dict[str, Tuple[int, str]] = {}
        for k, module in self.pairs():
            name = self.file_name(k, module)
            other = written.setdefault(name.lower(), (k, module))
            if other != (k, module):
                raise ValueError(
                    f"Los módulos {other[1]!r} y {module!r} dan el mismo archivo de rollback en un sistema de archivos que no "
                    f"distingue mayúsculas de minúsculas: {name}")

    # --- pares y nombres --------------------------------------------------

    @property
    def phase_count(self) -> int:
        """N: el número de fases con módulos migrados (las fases 1 a N)."""
        return len(self._order)

    def pairs(self) -> List[Tuple[int, str]]:
        """
        Cada par (fase k, módulo migrado en k) en el orden de la secuencia: primero la fase 1, luego la 2, y dentro de
        cada fase los módulos en el orden en que se migran. 5 + 4 + 3 + 2 + 1 = 15 en el monolito de referencia.
        """
        return [(k, module) for k in range(1, self.phase_count + 1) for module in dict.fromkeys(self._order[:k])]

    def file_name(self, k: int, module: str) -> str:
        """`rollback/template-api-phase-<k>-without-<modulo>.yaml`, relativo a la carpeta de salida (con `/`)."""
        self._check(k, module)
        return f"{ROLLBACK_DIR}/template-api-phase-{k}-without-{module}.yaml"

    def _check(self, k: int, module: str) -> None:
        if not isinstance(k, int) or isinstance(k, bool):
            raise ValueError(f"La fase debe ser un número entero: {k!r}")
        if self.phase_count == 0:
            raise ValueError("El manifiesto no tiene fases de migración (migration_sequence vacía): no hay rollback que generar")
        if not 1 <= k <= self.phase_count:
            raise ValueError(f"La fase debe estar entre 1 y {self.phase_count}: {k}")
        migrated = self._sets[k]
        if not isinstance(module, str) or module not in migrated:
            raise ValueError(
                f"El módulo {module!r} no está migrado en la fase {k}; los módulos migrados en esa fase son "
                f"{list(dict.fromkeys(self._order[:k]))}")

    # --- plantilla --------------------------------------------------------

    def header_lines(self, k: int, module: str) -> Tuple[str, ...]:
        """Líneas de comentario para el encabezado del rollback de `module` en la fase k (la información de fase va solo en comentarios)."""
        self._check(k, module)
        return (
            f"Rollback del módulo {module} en la fase {k}: la plantilla de la fase {k} con ese módulo devuelto al monolito.",
            f"Los demás módulos migrados en la fase {k} conservan sus rutas y sus funciones. Se despliega sobre el mismo stack,",
            "y desplegarla otra vez no cambia nada más.",
        )

    def render(self, k: int, module: str, comment_lines: Sequence[str] = ()) -> str:
        """
        Texto YAML del rollback de `module` en la fase k: `PhaseApiBuilder.render(S_k \\ {module}, comment_lines)`.
        Lanza `ValueError` si `k` no está entre 1 y N o si `module` no está migrado en la fase k.
        """
        self._check(k, module)
        return self._api.render(self._sets[k] - {module}, comment_lines)


__all__ = [
    "CATCH_ALL_ROUTE", "DEFAULT_API_STAGE", "DEFAULT_MONOLITH_URL", "ModuleFunctionBuilder", "PhaseApiBuilder",
    "PhaseApiOptions", "PROFESSIONAL_REVIEW_WARNING", "ROLLBACK_DIR", "RollbackBuilder", "UPLOADS_FUNCTION",
    "UPLOADS_INTEGRATIONS", "UPLOADS_MODULE", "endpoint_routes", "migration_order", "phase_module_sets",
]
