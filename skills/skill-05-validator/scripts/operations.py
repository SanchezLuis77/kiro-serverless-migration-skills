"""
operations.py: Skill 05 (C05.5), generador de la operación: eventos, pruebas, datos de desarrollo y entorno local (R18.1 a R18.5).

Módulo hermano de `validate_infrastructure.py` (D-3): `main` lo importa por la ruta del propio script y, con
`--generate operations`, escribe la carpeta `operations/` (la integración con `main` es de la tarea 16.21). Solo biblioteca
estándar, sin red y sin programas externos. No ejecuta nada de lo que genera: ni las pruebas, ni `seed_dev_data.py`, ni
`sam local` (R18.5), y no migra datos de producción (ALC-X).

API:

    OperationsBuilder(manifest, serverless_dir)
        .build(operations_dir=None)   devuelve `OperationsOutput` y no toca el disco
        .write(operations_dir=None)   escribe exactamente esos archivos y devuelve lo mismo
    generate_operations(ruta_del_manifiesto, serverless_dir, operations_dir=None)
                                      lee el Manifiesto (con o sin BOM), escribe y devuelve `OperationsOutput`

`manifest` es el diccionario del Manifiesto (`modules[*].endpoints[*]`). `serverless_dir` es la carpeta de salida de los
Skills 02 a 04 (la que contiene `persistence/`, `strangler/` y `uploads/`). `operations_dir` vale `<serverless_dir>/operations`
por defecto. `OperationsOutput` trae `files` (ruta relativa con `/` a `operations/` -> bytes), `notes` (avisos en español) y
`destination` (la carpeta). Un Manifiesto ilegible lanza `OperationsError` (subclase de `ValueError`) con un mensaje de una
línea que nombra solo el archivo.

Qué genera (rutas relativas a `operations/`):

    events/<id del endpoint>.json    un evento de API Gateway (proxy REST) por endpoint de despliegue directo; ninguno para el
                                     endpoint con `requires_architectural_transformation`. `_warning` primero, sin marca de
                                     tiempo, token marcador `REEMPLAZAR_TOKEN_DE_PRUEBA` y la cuenta de ejemplo.
    tests/test_handlers_<modulo>.py  una prueba por endpoint del módulo. La ruta del handler es un parámetro
                                     (`HANDLER_PATH_<MODULO>`): si el archivo no existe, cada prueba se omite con un mensaje.
    tests/test_authorizer.py         pruebas del authorizer del Skill 03 (`AUTHORIZER_HANDLER_PATH`), casos de éxito y de error.
    tests/test_presigned_upload.py   pruebas de la función prefirmada del Skill 04 (`PRESIGNED_HANDLER_PATH`), éxito y error.
    seed_dev_data.py                 datos de desarrollo desde los modelos adaptados del Skill 02; URL por parámetro y
                                     confirmación explícita del destino. Sin `persistence/db-layer/models` no se escribe y una
                                     nota nombra la carpeta que falta.
    env.json                         formato de `sam local start-api --env-vars`: un objeto por función con las variables que
                                     declara. Sin `_warning` (SAM CLI exige que cada valor de la raíz sea un objeto).
    LOCAL_DEV.md                     guía con `sam local start-api`, las advertencias, los límites y las dependencias.

Reglas de `env.json`: `!Ref` a un parámetro con valor por defecto escalar toma ese valor; un literal se copia; los parámetros
SSM, los secretos (por el nombre de la variable o del parámetro), las importaciones, las demás expresiones y cualquier valor con
un identificador de cuenta distinto del de ejemplo llevan un marcador `REEMPLAZAR_<VARIABLE>`. Si una función aparece en varias
plantillas se unen sus variables y, si una se repite, vale la de la plantilla que va después en el orden natural de las rutas
(las fases posteriores sustituyen a las anteriores). Solo se leen plantillas YAML (`.yaml` y `.yml`) fuera de `operations/`,
`validation/`, `observability/` y las carpetas ocultas; una plantilla ilegible se informa en `notes` y no detiene la generación.

Reglas del módulo: determinista (los mismos datos dan los mismos bytes: sin reloj, sin uuid y sin rutas del equipo), UTF-8 sin
BOM, LF, Python 3.9 o posterior, y `write` nunca borra archivos (un evento que ya no corresponde a ningún endpoint se queda y se
borra a mano). Lo generado es Python 3.9 y usa `pytest` (y `sqlalchemy` el script de datos); las dependencias están en la guía.
"""
import ast
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from template_inventory import Resource, TemplateInventory, TemplateInventoryError
except ImportError:  # el Validador importa este módulo por su ruta: se añade la carpeta hermana
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from template_inventory import Resource, TemplateInventory, TemplateInventoryError

# Advertencia de revisión profesional (R28.4, D-2, D-18) y nota de servicios propietarios (R28.5). Es una copia del
# bloque común que llevan los scripts de los Skills: cada Skill es independiente (no importa código de otro Skill ni
# de las pruebas) y una prueba comprueba que los textos coinciden con los de la política.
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

#: Nombre del bloque común; los marcadores de lo generado se arman con él (un Python generado lleva el bloque como comentario).
COMMON_BLOCK_NAME = "common:professional-review"

#: Carpeta de salida y carpetas de la salida de los Skills que no son plantillas de entrada (ver `validate_infrastructure.py`).
OPERATIONS_FOLDER = "operations"
NON_TEMPLATE_FOLDERS = ("operations", "validation", "observability")

#: Rutas de lo que prueba o lee `operations/`, relativas a `serverless_dir` (disposición por defecto de los Skills 02 a 04).
MODELS_FOLDER = "persistence/db-layer/models"
DB_LAYER_FOLDER = "persistence/db-layer"
AUTHORIZER_FILE = "strangler/authorizer/lambda_function.py"
PRESIGNED_FILE = "uploads/presigned-function/lambda_function.py"
PRESIGNED_TEMPLATE_FILE = "template-presigned-lambda.yaml"
#: Carpeta (junto a `operations/`) donde se busca por defecto el handler de cada módulo: `functions/<modulo>/handler.py`.
HANDLER_FOLDER = "functions"
PHASE_TEMPLATE = re.compile(r"(?:^|/)phases/template-api-phase-(\d+)\.ya?ml$")

#: Ejemplos que llevan los eventos y las pruebas: la cuenta de ejemplo (R28.2) y el marcador del token.
EXAMPLE_ACCOUNT = "123456789012"
TOKEN_PLACEHOLDER = "REEMPLAZAR_TOKEN_DE_PRUEBA"
PLACEHOLDER_PREFIX = "REEMPLAZAR_"
SUCCESS_BODY_METHODS = ("POST", "PUT", "PATCH")

#: Variables de `env.json` cuyo valor nunca se copia: secretos, por el nombre de la variable o del parámetro al que apuntan.
SECRET_NAME = re.compile(r"SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE_?KEY|API_?KEY|ACCESS_?KEY|(?:^|_)TOKEN$", re.IGNORECASE)
ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")


class OperationsError(ValueError):
    """No se pudo generar la operación (por ejemplo, el Manifiesto no se puede leer). El mensaje es de una línea."""


@dataclass
class OperationsOutput:
    """Lo que genera `OperationsBuilder`: archivos (ruta relativa a `operations/` -> bytes), avisos y carpeta de destino."""
    files: Dict[str, bytes] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    destination: Optional[Path] = None


@dataclass(frozen=True)
class _Endpoint:
    id: str
    module: str
    method: str
    path: str
    auth_required: bool
    admin_required: bool


# ---------------------------------------------------------------------------
# Texto, rutas y bloque común
# ---------------------------------------------------------------------------

def _wrap(text: str, width: int) -> List[str]:
    """Parte un texto en líneas de hasta `width` caracteres, sin cortar palabras."""
    lines: List[str] = []
    current = ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = current + " " + word if current else word
    if current:
        lines.append(current)
    return lines


def _common_block() -> str:
    """El bloque común `professional-review` como comentario de Python (solo líneas que empiezan por `#`)."""
    lines = ["# " + "BEGIN " + COMMON_BLOCK_NAME]
    lines.extend("# " + line for line in _wrap(PROFESSIONAL_REVIEW_WARNING, 96))
    lines.append("# " + "END " + COMMON_BLOCK_NAME)
    return "\n".join(lines)


def _fill(template: str, values: Dict[str, str]) -> str:
    """Sustituye `@@NOMBRE@@` por su valor; un nombre que falta es un error del generador, no de los datos."""
    return re.sub(r"@@([A-Z_]+)@@", lambda found: values[found.group(1)], template)


def _literal(value: str) -> str:
    """Un texto como literal de Python entre comillas dobles (JSON es un literal válido de Python)."""
    return json.dumps(value, ensure_ascii=False)


def _relative(target: Path, start: Path) -> str:
    """Ruta de `target` respecto de la carpeta `start`, con `/`; nunca una ruta absoluta del equipo."""
    try:
        return Path(os.path.relpath(os.path.abspath(str(target)), os.path.abspath(str(start)))).as_posix()
    except ValueError:
        raise OperationsError("la carpeta de operations/ y la salida de los Skills están en unidades distintas: "
                              "use una carpeta de la misma unidad") from None


def _natural_key(text: str) -> List[Tuple[int, int, str]]:
    """Orden natural de rutas: `phase-2` antes que `phase-10`."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", text)]


def _json_bytes(document: Any) -> bytes:
    """JSON con sangría de 2 espacios, UTF-8 sin BOM y LF; las claves conservan su orden de inserción."""
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _text_bytes(text: str) -> bytes:
    return (text.rstrip("\n") + "\n").encode("utf-8")


def _module_key(name: str) -> str:
    """Nombre de módulo apto para un archivo y una variable: letras y dígitos, el resto es `_` (`mi-modulo` -> `mi_modulo`)."""
    return re.sub(r"[^0-9A-Za-z]+", "_", name).strip("_") or "modulo"


def _file_name(endpoint_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", endpoint_id)


# ---------------------------------------------------------------------------
# Manifiesto y endpoints
# ---------------------------------------------------------------------------

def _read_manifest(manifest_path: Any) -> Dict[str, Any]:
    """Lee el Manifiesto (UTF-8 con o sin BOM). Todo error es un `OperationsError` que nombra solo el archivo."""
    path = Path(manifest_path)
    try:
        raw = path.read_bytes()
    except OSError:
        raise OperationsError(f"{path.name}: el Manifiesto no existe o no se puede leer") from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise OperationsError(f"{path.name}: el Manifiesto no está codificado en UTF-8") from None
    if not text.strip():
        raise OperationsError(f"{path.name}: el Manifiesto está vacío")
    try:
        document = json.loads(text)
    except ValueError as error:
        line = getattr(error, "lineno", None)
        where = f" (línea {line})" if line else ""
        raise OperationsError(f"{path.name}: el Manifiesto no es JSON válido{where}") from None
    if not isinstance(document, dict):
        raise OperationsError(f"{path.name}: el Manifiesto debe ser un objeto JSON")
    return document


def _endpoints(manifest: Dict[str, Any], notes: List[str]) -> List[_Endpoint]:
    """Endpoints de despliegue directo, ordenados por (módulo, id): no dependen del orden del Manifiesto."""
    modules = manifest.get("modules")
    if modules is None:
        modules = []
    if not isinstance(modules, list):
        notes.append("El Manifiesto no tiene `modules` como lista: no se generaron eventos ni pruebas de handler.")
        modules = []
    found: List[_Endpoint] = []
    for module in modules:
        entries = module.get("endpoints") if isinstance(module, dict) else None
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or entry.get("requires_architectural_transformation"):
                continue
            endpoint_id, method, path = entry.get("id"), entry.get("method"), entry.get("path")
            if not (isinstance(endpoint_id, str) and endpoint_id and isinstance(method, str) and method
                    and isinstance(path, str) and path):
                notes.append("Se omitió un endpoint del Manifiesto sin `id`, `method` o `path`.")
                continue
            name = str(module.get("name") or "") or endpoint_id.split(".")[0]
            found.append(_Endpoint(endpoint_id, name, method.upper(), path, bool(entry.get("auth_required")),
                                   bool(entry.get("admin_required"))))
    found.sort(key=lambda e: (e.module, e.id, e.method, e.path, e.auth_required, e.admin_required))
    unique: List[_Endpoint] = []
    names: Dict[str, str] = {}
    for endpoint in found:
        file_name = _file_name(endpoint.id)
        if file_name in names:
            notes.append(f"El endpoint `{endpoint.id}` repite el id (o el nombre de archivo) de `{names[file_name]}`: se omitió.")
            continue
        names[file_name] = endpoint.id
        unique.append(endpoint)
    return unique


def _by_module(endpoints: Sequence[_Endpoint]) -> Dict[str, List[_Endpoint]]:
    """Endpoints por clave de módulo (nombre saneado), en orden; dos nombres que sanean igual comparten archivo."""
    grouped: Dict[str, List[_Endpoint]] = {}
    for endpoint in endpoints:
        grouped.setdefault(_module_key(endpoint.module), []).append(endpoint)
    return dict(sorted(grouped.items()))


# ---------------------------------------------------------------------------
# Eventos de API Gateway (R18.1)
# ---------------------------------------------------------------------------

def _path_parameters(path: str) -> List[str]:
    return re.findall(r"\{(\w+)\+?\}", path)


def _example_value(name: str) -> str:
    """Valor de ejemplo de un parámetro de ruta: `1` si parece un identificador, `ejemplo` si no."""
    return "1" if re.search(r"id$", name, re.IGNORECASE) else "ejemplo"


def _event(endpoint: _Endpoint) -> Dict[str, Any]:
    """Evento de API Gateway (proxy REST, formato 1.0) del endpoint, sin marca de tiempo y con datos de ejemplo."""
    values = {name: _example_value(name) for name in _path_parameters(endpoint.path)}
    concrete = re.sub(r"\{(\w+)\+?\}", lambda found: values[found.group(1)], endpoint.path)
    has_body = endpoint.method in SUCCESS_BODY_METHODS
    headers = {"Accept": "application/json"}
    if has_body:
        headers["Content-Type"] = "application/json"
    context: Dict[str, Any] = {
        "accountId": EXAMPLE_ACCOUNT,
        "apiId": "ejemplo",
        "stage": "dev",
        "requestId": "ejemplo-request-id",
        "resourcePath": endpoint.path,
        "httpMethod": endpoint.method,
        "path": "/dev" + concrete,
        "identity": {"sourceIp": "127.0.0.1", "userAgent": "ejemplo"},
    }
    if endpoint.auth_required:
        headers["Authorization"] = "Bearer " + TOKEN_PLACEHOLDER
        context["authorizer"] = {
            "principalId": "1",
            "userId": "1",
            "userEmail": "usuario@example.com",
            "userRole": "admin" if endpoint.admin_required else "tecnico",
        }
    return {
        "_warning": PROFESSIONAL_REVIEW_WARNING,
        "resource": endpoint.path,
        "path": concrete,
        "httpMethod": endpoint.method,
        "headers": headers,
        "queryStringParameters": None,
        "pathParameters": values or None,
        "stageVariables": None,
        "requestContext": context,
        "body": "{}" if has_body else None,
        "isBase64Encoded": False,
    }


def _event_files(endpoints: Sequence[_Endpoint]) -> Dict[str, bytes]:
    return {"events/" + _file_name(e.id) + ".json": _json_bytes(_event(e)) for e in endpoints}


# ---------------------------------------------------------------------------
# Pruebas de handler por módulo (R18.1)
# ---------------------------------------------------------------------------

_HANDLER_TEST = r'''@@COMMON_BLOCK@@
"""
Pruebas de los handlers del módulo @@MODULE_TEXT@@ (generadas por el Skill 05, C05.5; R18.1). Una prueba por endpoint de
despliegue directo: invoca el handler con el evento de `../events/<id>.json` y comprueba el código de estado y el formato de
la respuesta (`body` en texto JSON y `headers` como diccionario si existe).

La ruta del handler es un parámetro. La variable de entorno @@PATH_VARIABLE@@ da la ruta del archivo del handler; sin ella
se busca @@DEFAULT_PATH@@ (relativa a esta carpeta). Si el archivo no existe, cada prueba se omite con un mensaje que
nombra la variable. @@FUNCTION_VARIABLE@@ cambia el nombre de la función (por defecto `handler` y `lambda_handler`).

El handler se importa tal como está: sus variables de entorno (las de `env.json`) y sus dependencias las pone quien ejecuta.
Uso:
    @@PATH_VARIABLE@@=<ruta>/handler.py python -m pytest operations/tests/test_handlers_@@FILE_KEY@@.py -q
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

MODULE_NAME = @@MODULE_LITERAL@@
MODULE_KEY = "@@FILE_KEY@@"
PATH_VARIABLE = "@@PATH_VARIABLE@@"
FUNCTION_VARIABLE = "@@FUNCTION_VARIABLE@@"
DEFAULT_HANDLER_PATH = @@DEFAULT_LITERAL@@
FUNCTION_NAMES = ("handler", "lambda_handler")
EVENTS_DIR = Path(__file__).resolve().parent.parent / "events"

# Códigos de estado de éxito por método. Ajuste la tabla si el handler responde otros códigos.
EXPECTED_STATUS = {"GET": (200,), "PUT": (200,), "PATCH": (200,), "POST": (200, 201), "DELETE": (200, 204)}

# (id del endpoint, método, archivo del evento)
ENDPOINTS = [
@@ENDPOINT_ROWS@@
]


class FakeContext:
    """Contexto de Lambda mínimo para invocar el handler."""
    function_name = "handler-de-prueba"
    function_version = "$LATEST"
    memory_limit_in_mb = 512
    aws_request_id = "ejemplo-request-id"

    @staticmethod
    def get_remaining_time_in_millis():
        return 29000


def handler_path():
    configured = os.environ.get(PATH_VARIABLE)
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent / DEFAULT_HANDLER_PATH


def load_handler(path):
    """Importa el archivo del handler y devuelve su función; falla con un mensaje claro si no la encuentra."""
    spec = importlib.util.spec_from_file_location("handler_" + MODULE_KEY, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    configured = os.environ.get(FUNCTION_VARIABLE)
    names = (configured,) if configured else FUNCTION_NAMES
    for name in names:
        function = getattr(module, name, None)
        if callable(function):
            return function
    pytest.fail("El archivo " + path.name + " no define la función " + " ni ".join(names)
                + " (use " + FUNCTION_VARIABLE + " para indicar otro nombre).", pytrace=False)


@pytest.fixture(scope="module")
def handler():
    path = handler_path()
    if not path.is_file():
        pytest.skip("El archivo del handler no existe: defina " + PATH_VARIABLE + " con la ruta de su handler.py "
                    "(por defecto se busca " + DEFAULT_HANDLER_PATH + ")")
    folder = str(path.resolve().parent)
    sys.path.insert(0, folder)  # los módulos hermanos del handler, como en el paquete de Lambda
    try:
        yield load_handler(path)
    finally:
        if folder in sys.path:
            sys.path.remove(folder)


@pytest.mark.parametrize("endpoint_id,method,event_file", ENDPOINTS, ids=[row[0] for row in ENDPOINTS])
def test_endpoint(handler, endpoint_id, method, event_file):
    event = json.loads((EVENTS_DIR / event_file).read_text(encoding="utf-8"))
    event.pop("_warning", None)
    response = handler(event, FakeContext())
    assert isinstance(response, dict), "El handler debe devolver un diccionario (respuesta de API Gateway)"
    status = response.get("statusCode")
    assert isinstance(status, int) and not isinstance(status, bool), "Falta `statusCode` (entero) en la respuesta"
    expected = EXPECTED_STATUS.get(method, (200,))
    assert status in expected, "statusCode " + str(status) + " en " + endpoint_id + "; se esperaba uno de " + str(expected)
    headers = response.get("headers")
    assert headers is None or isinstance(headers, dict), "`headers` debe ser un diccionario"
    body = response.get("body")
    if status == 204 and body in (None, ""):
        return
    assert isinstance(body, str), "`body` debe ser texto (JSON), no " + type(body).__name__
    json.loads(body)
'''


# ---------------------------------------------------------------------------
# Pruebas del authorizer y de la función prefirmada (R18.2)
# ---------------------------------------------------------------------------

_AUTHORIZER_TEST = r'''@@COMMON_BLOCK@@
"""
Pruebas del authorizer que genera el Skill 03 (generadas por el Skill 05, C05.5; R18.2). Casos de éxito (token válido: Allow) y
de error (sin token, sin prefijo Bearer, firma inválida, token vencido, token revocado, `methodArn` inesperado y fallo de
DynamoDB según REVOCATION_FAIL_MODE: Deny).

La ruta del handler es un parámetro: la variable de entorno @@PATH_VARIABLE@@ (por defecto se busca @@DEFAULT_PATH@@,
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

PATH_VARIABLE = "@@PATH_VARIABLE@@"
DEFAULT_HANDLER_PATH = @@DEFAULT_LITERAL@@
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
METHOD_ARN = "arn:aws:execute-api:us-east-1:@@ACCOUNT@@:ejemplo/dev/GET/api/clientes/"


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
'''

_PRESIGNED_TEST = r'''@@COMMON_BLOCK@@
"""
Pruebas de la función prefirmada que genera el Skill 04 (generadas por el Skill 05, C05.5; R18.2). Casos de éxito (200 con un
POST firmado: URL, campos y clave del archivo) y de error (400 sin `filename`, con una extensión no permitida, con un
`content_type` inválido y con un cuerpo que no es JSON).

La ruta del handler es un parámetro: la variable de entorno @@PATH_VARIABLE@@ (por defecto se busca @@DEFAULT_PATH@@,
relativa a esta carpeta). Si el archivo no existe, cada prueba se omite con un mensaje. La función lee su configuración al
importarse: la prueba la pone solo mientras la importa (BUCKET_NAME y credenciales ficticias). La firma del POST se calcula en
el equipo, sin red ni AWS. Dependencias: pytest y boto3.
Uso:
    python -m pytest operations/tests/test_presigned_upload.py -q
"""
import importlib.util
import json
import os
from pathlib import Path
from unittest import mock

import pytest

PATH_VARIABLE = "@@PATH_VARIABLE@@"
DEFAULT_HANDLER_PATH = @@DEFAULT_LITERAL@@
LOAD_ENVIRONMENT = {
    "BUCKET_NAME": "bucket-de-prueba",
    "ALLOWED_EXTENSIONS": "pdf,png",
    "ALLOWED_ORIGIN": "https://localhost:3000",
    "MAX_FILE_SIZE_MB": "5",
    "URL_EXPIRATION_SECONDS": "300",
    "AWS_ACCESS_KEY_ID": "credencial-ficticia",
    "AWS_SECRET_ACCESS_KEY": "credencial-ficticia",
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_REGION": "us-east-1",
}


def handler_path():
    configured = os.environ.get(PATH_VARIABLE)
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent / DEFAULT_HANDLER_PATH


@pytest.fixture(scope="module")
def presigned():
    path = handler_path()
    if not path.is_file():
        pytest.skip("El archivo de la función prefirmada no existe: defina " + PATH_VARIABLE + " con la ruta de su "
                    "lambda_function.py (por defecto se busca " + DEFAULT_HANDLER_PATH + ")")
    spec = importlib.util.spec_from_file_location("presigned_generada", str(path))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(os.environ, LOAD_ENVIRONMENT):
        os.environ.pop("AWS_PROFILE", None)
        spec.loader.exec_module(module)
    return module


def call(presigned, query=None, body=None):
    event = {"httpMethod": "POST", "path": "/upload-url", "headers": {}, "queryStringParameters": query,
             "body": body, "isBase64Encoded": False}
    return presigned.lambda_handler(event, None)


def data_of(response):
    return json.loads(response["body"])


# --- Casos de éxito: 200 con un POST firmado -------------------------------------------------------------------------

def test_filename_in_the_query_string_gets_a_signed_post(presigned):
    response = call(presigned, query={"filename": "informe.pdf"})
    assert response["statusCode"] == 200
    data = data_of(response)
    assert data["upload_url"] and isinstance(data["fields"], dict)
    assert data["file_key"].startswith("uploads/") and data["file_key"].endswith("informe.pdf")


def test_filename_and_content_type_in_the_json_body_get_a_signed_post(presigned):
    response = call(presigned, body=json.dumps({"filename": "foto.png", "content_type": "image/png"}))
    assert response["statusCode"] == 200
    assert data_of(response)["file_key"].endswith("foto.png")


def test_a_success_response_is_json(presigned):
    response = call(presigned, query={"filename": "otro.pdf"})
    assert response["statusCode"] == 200
    assert response["headers"]["Content-Type"] == "application/json"


# --- Casos de error: 400 con un mensaje --------------------------------------------------------------------------------

def test_missing_filename_is_rejected(presigned):
    response = call(presigned)
    assert response["statusCode"] == 400
    assert data_of(response)["error"]


def test_extension_that_is_not_allowed_is_rejected(presigned):
    response = call(presigned, query={"filename": "programa.exe"})
    assert response["statusCode"] == 400
    assert data_of(response)["error"]


def test_invalid_content_type_is_rejected(presigned):
    response = call(presigned, query={"filename": "informe.pdf", "content_type": "esto no es un tipo"})
    assert response["statusCode"] == 400


def test_body_that_is_not_json_is_rejected(presigned):
    response = call(presigned, body="esto no es JSON")
    assert response["statusCode"] == 400
'''


# ---------------------------------------------------------------------------
# Script de datos de desarrollo (R18.3)
# ---------------------------------------------------------------------------

#: Filas que el script de datos inserta en cada tabla.
SEED_ROWS = 3

_SEED_SCRIPT = r'''#!/usr/bin/env python3
@@COMMON_BLOCK@@
"""
Datos de DESARROLLO desde los modelos adaptados (generado por el Skill 05, C05.5; R18.3).

Inserta @@ROWS@@ filas de ejemplo en cada tabla de los modelos adaptados por el Skill 02 (carpeta @@MODELS_LITERAL@@, relativa a
este archivo). Tablas detectadas al generar: @@TABLES@@. Los tipos, las longitudes, las claves foráneas y los valores por
defecto salen de `Base.metadata`, de modo que un modelo que se añada después a esa carpeta también recibe filas.

SOLO PARA DATOS DE DESARROLLO (ALC-X): este script no migra datos de producción y el Validador nunca lo ejecuta. El destino
debe ser una base de desarrollo. Se niega a escribir si alguna tabla ya tiene filas.

La URL no está en este archivo ni hay credenciales incrustadas: llega por `--database-url` o por la variable de entorno
DATABASE_URL, y solo se escribe si `--confirm-target` es idéntico al destino. Sin confirmación, o con una distinta, termina con
código 2 sin abrir la base y nombra el destino con la contraseña oculta.
Uso:
    python seed_dev_data.py --database-url <url> --confirm-target <url>
    DATABASE_URL=<url> python seed_dev_data.py --confirm-target <url>
Requiere SQLAlchemy y el controlador de la base de destino. Códigos de salida: 0 (datos escritos), 1 (error o tablas con datos),
2 (falta la URL o la confirmación del destino).
"""
import argparse
import os
import re
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

try:
    import sqlalchemy as sa
except ImportError:
    sa = None

MODELS_DIR = @@MODELS_LITERAL@@
ROWS_PER_TABLE = @@ROWS@@
URL_VARIABLE = "DATABASE_URL"
URL_WITH_USER = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*://)(.*)@([^@]*)$", re.DOTALL)
SKIP = object()


class SeedError(Exception):
    """No se pueden generar los datos de una tabla."""


def mask_url(url):
    """La URL con la contraseña oculta: todo lo que sigue al primer `:` de la parte del usuario."""
    match = URL_WITH_USER.match(url)
    if match:
        user = match.group(2).split(":", 1)[0]
        hidden = ":***" if ":" in match.group(2) else ""
        url = match.group(1) + user + hidden + "@" + match.group(3)
    return re.sub(r"(?i)([?&;](?:password|pwd|passwd)=)[^&;]*", r"\1***", url)


def scrub(text, url):
    """Quita de un mensaje la URL y la contraseña del destino."""
    match = URL_WITH_USER.match(url)
    secret = match.group(2).split(":", 1)[1] if match and ":" in match.group(2) else ""
    text = text.replace(url, mask_url(url))
    return text.replace(secret, "***") if secret else text


def first_line(error):
    lines = str(getattr(error, "orig", None) or error).strip().splitlines()
    return lines[0] if lines else ""


def refuse(message):
    print(message, file=sys.stderr)
    return 2


def build_parser():
    parser = argparse.ArgumentParser(
        description="Inserta datos de DESARROLLO en la base de destino a partir de los modelos adaptados.",
        epilog="La URL no está en este archivo: llega por --database-url o por la variable de entorno DATABASE_URL. "
               "Solo escribe si --confirm-target es idéntico al destino. Nunca lo ejecuta el Validador.")
    parser.add_argument("--database-url", help="URL de SQLAlchemy de la base de DESARROLLO (también la variable DATABASE_URL)")
    parser.add_argument("--confirm-target", help="repita aquí la misma URL para confirmar el destino; si no coincide, no se escribe")
    return parser


def load_metadata():
    """Importa el paquete `models` de los modelos adaptados y devuelve `Base.metadata`."""
    models_dir = (Path(__file__).resolve().parent / MODELS_DIR).resolve()
    sys.path.insert(0, str(models_dir))
    import models
    base = getattr(models, "Base", None)
    if base is None:
        from models.base import Base as base
    return base.metadata


def is_unique(table, column):
    if column.unique:
        return True
    names = [column.name]
    for constraint in table.constraints:
        if isinstance(constraint, sa.UniqueConstraint) and [c.name for c in constraint.columns] == names:
            return True
    return any(index.unique and [c.name for c in index.columns] == names for index in table.indexes)


def is_autoincrement(table, column):
    return (len(list(table.primary_key.columns)) == 1 and isinstance(column.type, sa.Integer)
            and column.autoincrement in (True, "auto"))


def decimal_value(kind, number):
    scale = getattr(kind, "scale", None)
    precision = getattr(kind, "precision", None)
    value = Decimal(number)
    if precision is not None and precision - (scale or 0) < 1:
        value = value / Decimal(10)
    if scale is not None:
        value = value.quantize(Decimal(1).scaleb(-scale))
    return value


def text_value(table, column, number):
    """Texto distinto en cada fila que cabe en la longitud de la columna (el sufijo `-n` se conserva)."""
    suffix = "-" + str(number)
    length = getattr(column.type, "length", None)
    base = column.name + "-" + table.name
    if not isinstance(length, int):
        return base + suffix
    if length <= len(suffix):
        return str(number)[:length]
    return base[:length - len(suffix)] + suffix


def sample_value(table, column, index):
    """Valor de ejemplo de una columna sin clave foránea, según el tipo de Python que SQLAlchemy asocia a su tipo."""
    kind = column.type
    number = index + 1
    if isinstance(kind, sa.Enum) and kind.enums:
        return kind.enums[index % len(kind.enums)]
    try:
        python_type = kind.python_type
    except NotImplementedError:
        python_type = str
    if python_type is bool:
        return number % 2 == 1
    if python_type is int:
        return number
    if python_type is float:
        return number * 1.5
    if python_type is Decimal:
        return decimal_value(kind, number)
    if python_type is datetime:
        return datetime(2024, 1, number, 12, 0, 0)
    if python_type is date:
        return date(2024, 1, number)
    if python_type is time:
        return time(8 + index, 0, 0)
    if python_type is timedelta:
        return timedelta(days=number)
    if python_type is bytes:
        return b"dato-" + str(number).encode("ascii")
    if python_type is dict:
        return {"ejemplo": number}
    if python_type is list:
        return [number]
    if python_type is UUID:
        return UUID(int=number)
    return text_value(table, column, number)


def reference_value(table, column, foreign_key, index, inserted):
    """Valor de una clave foránea: la columna referenciada de una fila ya insertada de la tabla padre."""
    where = table.name + "." + column.name
    try:
        target = foreign_key.column
    except Exception:
        if column.nullable:
            return SKIP
        raise SeedError(where + ": no se pudo resolver la tabla que referencia la clave foránea")
    parents = inserted.get(target.table.key) if target.table is not table else None
    if not parents:
        if column.nullable:
            return SKIP
        raise SeedError(where + ": la clave foránea no tiene filas de " + target.table.name + " a las que apuntar")
    return parents[index % len(parents)][target.key]


def column_value(table, column, index, inserted):
    """Valor de una columna, o SKIP si la deja la base (autoincremento, valor por defecto, referencia que queda en NULL)."""
    foreign_keys = list(column.foreign_keys)
    if foreign_keys:
        return reference_value(table, column, foreign_keys[0], index, inserted)
    if column.primary_key and is_autoincrement(table, column) and column.default is None and column.server_default is None:
        return SKIP
    if (column.default is not None or column.server_default is not None) and not is_unique(table, column):
        return SKIP
    return sample_value(table, column, index)


def insert_rows(connection, tables):
    """Inserta las filas tabla por tabla, en el orden de las claves foráneas. Devuelve las filas por tabla."""
    inserted = {}
    for table in tables:
        rows = []
        for index in range(ROWS_PER_TABLE):
            values = {}
            for column in table.columns:
                value = column_value(table, column, index, inserted)
                if value is not SKIP:
                    values[column.key] = value
            statement = table.insert().values(**values) if values else table.insert()
            result = connection.execute(statement)
            row = dict(values)
            for column, key_value in zip(table.primary_key.columns, result.inserted_primary_key or ()):
                row[column.key] = key_value
            rows.append(row)
        inserted[table.key] = rows
    return inserted


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    url = args.database_url or os.environ.get(URL_VARIABLE)
    if not url:
        return refuse("Falta la URL de la base de datos: use --database-url o la variable de entorno DATABASE_URL. "
                      "No se escribió nada.")
    target = mask_url(url)
    if args.confirm_target is None:
        return refuse("Destino: " + target + "\nFalta --confirm-target: repita la URL del destino para confirmar que es una "
                      "base de DESARROLLO. No se abrió la base ni se escribió nada.")
    if args.confirm_target != url:
        return refuse("Destino: " + target + "\nLa opción --confirm-target no coincide con el destino. "
                      "No se abrió la base ni se escribió nada.")
    if sa is None:
        print("Falta SQLAlchemy: instálelo (pip install sqlalchemy) junto con el controlador de su base.", file=sys.stderr)
        return 1
    try:
        tables = list(load_metadata().sorted_tables)
    except Exception as error:
        print("No se pudieron cargar los modelos adaptados de " + MODELS_DIR + ": " + type(error).__name__ + ": "
              + first_line(error), file=sys.stderr)
        return 1
    if not tables:
        print("Los modelos adaptados no definen ninguna tabla.", file=sys.stderr)
        return 1
    print("Destino confirmado: " + target)
    engine = None
    try:
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            filled = [table.name for table in tables if connection.execute(table.select().limit(1)).first() is not None]
            if filled:
                print("No se escribió nada: estas tablas ya tienen filas (" + ", ".join(filled) + "). Use una base de "
                      "desarrollo vacía.", file=sys.stderr)
                return 1
            inserted = insert_rows(connection, tables)
    except SeedError as error:
        print("No se escribió nada: " + str(error), file=sys.stderr)
        return 1
    except Exception as error:
        print("No se escribió nada: " + type(error).__name__ + ": " + scrub(first_line(error), url) + ". Compruebe que la "
              "base es accesible y que las tablas ya existen (migraciones de Alembic).", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    total = sum(len(rows) for rows in inserted.values())
    print("Se insertaron " + str(total) + " filas en " + str(len(inserted)) + " tablas de " + target + ": "
          + ", ".join(name + " (" + str(len(rows)) + ")" for name, rows in sorted(inserted.items())) + ".")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def _model_tables(models_dir: Path, notes: List[str]) -> List[str]:
    """Nombres de tabla (`__tablename__`) que declaran los archivos `.py` de los modelos adaptados, ordenados."""
    names = set()
    for path in sorted(models_dir.glob("*.py")):
        try:
            tree = ast.parse(path.read_bytes().decode("utf-8-sig"))
        except (OSError, ValueError, SyntaxError):
            notes.append("No se pudo leer el modelo `" + path.name + "` de " + MODELS_FOLDER + ": se omitió.")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for statement in node.body:
                if (isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Constant)
                        and isinstance(statement.value.value, str)
                        and any(isinstance(target, ast.Name) and target.id == "__tablename__" for target in statement.targets)):
                    names.add(statement.value.value)
    return sorted(names)


# ---------------------------------------------------------------------------
# env.json (R18.4)
# ---------------------------------------------------------------------------

@dataclass
class _Environment:
    """Variables por función y las plantillas legibles con las funciones que define cada una."""
    variables: Dict[str, Dict[str, str]] = field(default_factory=dict)
    templates: List[Tuple[str, List[str]]] = field(default_factory=list)


def _template_paths(serverless_dir: Path) -> List[str]:
    """Rutas (relativas, con `/`) de las plantillas YAML de la salida, en orden natural; sin `operations/`, `validation/`,
    `observability/` ni carpetas ocultas (`.aws-sam/`)."""
    found = []
    for path in serverless_dir.rglob("*"):
        if path.suffix.lower() not in (".yaml", ".yml") or not path.is_file():
            continue
        parts = path.relative_to(serverless_dir).as_posix().split("/")
        if parts[0] in NON_TEMPLATE_FOLDERS or any(part.startswith(".") for part in parts[:-1]):
            continue
        found.append("/".join(parts))
    return sorted(found, key=_natural_key)


def _variable_text(inventory: TemplateInventory, function: Resource, name: str) -> Optional[str]:
    """Texto del valor de una variable: el de la función o, si no lo declara, el de `Globals.Function` (solo SAM)."""
    own = function.property("Environment", "Variables", name)
    if own is not None:
        return own
    if function.type == "AWS::Serverless::Function" and inventory.globals_text:
        scope = Resource("Globals", function.type, inventory.globals_text).property("Function")
        if scope is not None:
            return Resource("Globals", function.type, scope).property("Environment", "Variables", name)
    return None


def _env_value(inventory: TemplateInventory, name: str, text: Optional[str]) -> str:
    """Valor de una variable en `env.json`: un parámetro con valor por defecto o un literal; si no, un marcador `REEMPLAZAR_`."""
    placeholder = PLACEHOLDER_PREFIX + name
    if text is None:
        return placeholder
    text = text.strip()
    reference = re.fullmatch(r"!Ref\s+([A-Za-z0-9:.]+)", text)
    if reference:
        parameter = inventory.parameters.get(reference.group(1))
        if (parameter is None or parameter.default is None or SECRET_NAME.search(parameter.name)
                or (parameter.type or "").startswith("AWS::SSM::Parameter::Value")):
            return placeholder
        text = parameter.default
    elif text.startswith("!") or re.match(r"(?:Ref|Fn::[A-Za-z]+)\s*:", text):
        return placeholder
    if SECRET_NAME.search(name) or any(number != EXAMPLE_ACCOUNT for number in ACCOUNT_ID.findall(text)):
        return placeholder
    return text


def _read_environment(serverless_dir: Path, notes: List[str]) -> _Environment:
    """Variables de entorno de cada función de las plantillas. Una plantilla ilegible se informa y no detiene nada."""
    result = _Environment()
    variables: Dict[str, Dict[str, str]] = {}
    for relative in _template_paths(serverless_dir):
        try:
            inventory = TemplateInventory.read(serverless_dir / relative)
        except TemplateInventoryError as error:
            notes.append("No se leyó la plantilla `" + relative + "`: " + str(error))
            continue
        functions = inventory.functions()
        result.templates.append((relative, [function.logical_id for function in functions]))
        for function in functions:
            entry = variables.setdefault(function.logical_id, {})
            for name in inventory.function_environment(function):
                entry[name] = _env_value(inventory, name, _variable_text(inventory, function, name))
    result.variables = {function_id: dict(sorted(entry.items())) for function_id, entry in sorted(variables.items())}
    if not result.variables:
        notes.append("No se encontró ninguna plantilla con funciones Lambda en la salida: `env.json` queda vacío y la guía "
                     "usa `-t <plantilla>`.")
    return result


# ---------------------------------------------------------------------------
# LOCAL_DEV.md (R18.4, R28.4, R28.5)
# ---------------------------------------------------------------------------

def _api_template(templates: Sequence[Tuple[str, List[str]]]) -> Optional[str]:
    """Plantilla del API para `sam local start-api`: la de la última fase (orden numérico) o, si no hay fases, la primera
    plantilla con funciones que no sea la de la función prefirmada."""
    phases = []
    for relative, functions in templates:
        found = PHASE_TEMPLATE.search(relative)
        if found and functions:
            phases.append((int(found.group(1)), relative))
    if phases:
        return max(phases)[1]
    for relative, functions in templates:
        if functions and relative != "uploads/" + PRESIGNED_TEMPLATE_FILE:
            return relative
    return None


def _code_block(command: str) -> List[str]:
    return ["```", command, "```", ""]


def _render_guide(endpoints: Sequence[_Endpoint], environment: _Environment, seed_tables: bool, ops_rel: str) -> str:
    """El texto de `LOCAL_DEV.md`. Las rutas de los comandos son relativas a la carpeta de salida de los Skills 02 a 04."""
    modules = list(_by_module(endpoints))
    api = _api_template(environment.templates)
    known = [relative for relative, _ in environment.templates]
    presigned = "uploads/" + PRESIGNED_TEMPLATE_FILE if "uploads/" + PRESIGNED_TEMPLATE_FILE in known else None
    env_file = ops_rel + "/env.json"
    lines = [
        "# Entorno local y pruebas de la operación",
        "",
        "> " + PROFESSIONAL_REVIEW_WARNING + " Esta advertencia también cubre `env.json`, que no admite comentarios (SAM CLI exige "
        "que cada valor de la raíz sea un objeto) y los eventos de `events/`.",
        ">",
        "> " + PROPRIETARY_DEPENDENCY_NOTE,
        "",
        "Esta carpeta la generó el Skill 05 (`--generate operations`). El Skill no ejecuta nada de lo que genera: ni las pruebas, "
        "ni `seed_dev_data.py`, ni `sam local`. Los comandos de esta guía los ejecuta usted, desde la carpeta de salida de los "
        "Skills 02 a 04 (la que contiene `persistence/`, `strangler/` y `uploads/`).",
        "",
        "## Contenido",
        "",
        "- `events/`: " + str(len(endpoints)) + " eventos de API Gateway (uno por endpoint de despliegue directo; el endpoint que "
        "exige una transformación arquitectónica no tiene). Llevan el token marcador `" + TOKEN_PLACEHOLDER + "`.",
        "- `tests/`: una prueba `pytest` por módulo (`test_handlers_<modulo>.py`), las del authorizer (`test_authorizer.py`) y "
        "las de la función prefirmada (`test_presigned_upload.py`).",
        "- `seed_dev_data.py`: datos de desarrollo desde los modelos adaptados." if seed_tables else
        "- `seed_dev_data.py`: no se generó (ver «Datos de desarrollo»).",
        "- `env.json`: variables de entorno de cada función de las plantillas, para `sam local`.",
        "",
        "## Pruebas",
        "",
        "Dependencias: Python 3.9 o posterior, `pytest`, `PyJWT` y `boto3` (las del authorizer y de la función prefirmada) y las "
        "que pida cada handler.",
        "",
    ]
    lines += _code_block("python -m pip install pytest PyJWT boto3")
    lines += [
        "Las pruebas del authorizer y de la función prefirmada usan el código que generaron los Skills 03 y 04, sin red ni AWS: "
        "ponen variables y credenciales ficticias solo mientras importan el código y reemplazan la tabla de DynamoDB por un doble. "
        "Casos de éxito y de error en cada una:",
        "",
    ]
    lines += _code_block("python -m pytest " + ops_rel + "/tests/test_authorizer.py " + ops_rel + "/tests/test_presigned_upload.py -q")
    lines += [
        "La ruta del código es un parámetro: `AUTHORIZER_HANDLER_PATH` (authorizer) y `PRESIGNED_HANDLER_PATH` (función prefirmada). "
        "Las pruebas de handler necesitan la ruta del `handler.py` de cada módulo, que el Skill no genera:",
        "",
    ]
    lines += ["- `HANDLER_PATH_" + key.upper() + "`: handler del módulo `" + key + "`." for key in modules] or ["- (sin módulos)"]
    lines += [
        "",
        "Sin la variable se busca `functions/<modulo>/handler.py` dentro de la carpeta de salida. Si el archivo no existe, cada "
        "prueba se omite con un mensaje que nombra la variable; no cuenta como fallo. `HANDLER_FUNCTION_<MODULO>` cambia el "
        "nombre de la función (por defecto `handler` y `lambda_handler`).",
        "",
    ]
    example = modules[0] if modules else "modulo"
    lines += _code_block("HANDLER_PATH_" + example.upper() + "=<ruta>/handler.py python -m pytest " + ops_rel
                         + "/tests/test_handlers_" + example + ".py -q")
    lines += ["En PowerShell: `$env:HANDLER_PATH_" + example.upper() + " = \"<ruta>\\handler.py\"` antes de `python -m pytest`.", ""]
    lines += ["## Datos de desarrollo", ""]
    if seed_tables:
        lines += [
            "`seed_dev_data.py` inserta unas pocas filas de ejemplo en cada tabla de los modelos adaptados "
            "(`persistence/db-layer/models`). Es solo para datos de desarrollo: el destino debe ser una base de desarrollo, no "
            "una de producción, y el Skill no migra datos de producción. Se niega a escribir si alguna tabla ya tiene filas. No crea "
            "las tablas: aplique antes las migraciones de Alembic. Requiere `sqlalchemy` y el controlador de su base.",
            "",
            "La URL no está en el archivo. Llega por `--database-url` o por la variable `DATABASE_URL`, y el script solo escribe si "
            "`--confirm-target` repite exactamente la misma URL; en caso contrario termina sin abrir la base y muestra el destino "
            "con la contraseña oculta.",
            "",
        ]
        lines += _code_block("python " + ops_rel + "/seed_dev_data.py --database-url <url-de-la-base-de-desarrollo> "
                             "--confirm-target <la-misma-url>")
    else:
        lines += [
            "No se generó `seed_dev_data.py`: faltan los modelos adaptados (`persistence/db-layer/models`) del Skill 02, o no "
            "declaran ninguna tabla. Genere primero la persistencia y vuelva a generar la operación. El script, cuando existe, es "
            "solo para datos de desarrollo y nunca para migrar datos de producción.",
            "",
        ]
    lines += ["## Ejecución local con SAM CLI", ""]
    lines += [
        "El archivo `env.json` trae un objeto por función (`" + "`, `".join(list(environment.variables)[:3]) + "`...) con las variables "
        "de entorno que esa función declara en las plantillas. Los valores con el prefijo `" + PLACEHOLDER_PREFIX + "` son marcadores: "
        "reemplácelos antes de ejecutar. Los secretos, las importaciones entre pilas, los parámetros SSM y cualquier identificador "
        "de cuenta nunca se copian: solo llevan el marcador." if environment.variables else
        "No se encontraron plantillas con funciones Lambda: `env.json` está vacío. Genere antes los Skills 02 a 04.",
        "",
        "API de los módulos (la plantilla de la última fase):",
        "",
    ]
    lines += _code_block("sam local start-api -t " + (api or "<plantilla>") + " --env-vars " + env_file)
    lines += ["Función prefirmada de subida de archivos:", ""]
    lines += _code_block("sam local start-api -t " + (presigned or "<plantilla>") + " --env-vars " + env_file)
    lines += [
        "Límites. Las plantillas de los Skills 03 y 04 usan `CodeUri` con el paquete del código en S3 o con una carpeta que debe "
        "existir. `sam local` puede no resolverlo sin el paquete local del código: el Skill no genera ni empaqueta los handlers y "
        "esta guía no afirma que el comando funcione de punta a punta con su código. Para probar en local, apunte `CodeUri` a la "
        "carpeta local de cada función en una copia de la plantilla. Los eventos de `events/` sirven también para `sam local invoke` "
        "(`--event`).",
        "",
        "Las variables del authorizer (`JWT_SECRET_KEY`, `BLACKLIST_TABLE_NAME`) y el acceso a DynamoDB, a S3 y a la base de datos "
        "de las funciones no se simulan con SAM CLI: configure recursos de desarrollo y no use credenciales ni datos de producción.",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# El generador
# ---------------------------------------------------------------------------

class OperationsBuilder:
    """Genera los archivos de `operations/` desde el Manifiesto y la salida de los Skills 02 a 04 (ver la cabecera del módulo)."""

    def __init__(self, manifest: Dict[str, Any], serverless_dir: Any) -> None:
        if not isinstance(manifest, dict):
            raise OperationsError("el Manifiesto debe ser un diccionario")
        self.manifest = manifest
        self.serverless_dir = Path(serverless_dir)

    def build(self, operations_dir: Any = None) -> OperationsOutput:
        """Los archivos de `operations/` como bytes, sin tocar el disco."""
        destination = Path(operations_dir) if operations_dir is not None else self.serverless_dir / OPERATIONS_FOLDER
        notes: List[str] = []
        endpoints = _endpoints(self.manifest, notes)
        files: Dict[str, bytes] = {}
        files.update(_event_files(endpoints))
        files.update(self._handler_tests(endpoints, destination))
        files["tests/test_authorizer.py"] = self._code_test(_AUTHORIZER_TEST, AUTHORIZER_FILE, "AUTHORIZER_HANDLER_PATH", destination)
        files["tests/test_presigned_upload.py"] = self._code_test(_PRESIGNED_TEST, PRESIGNED_FILE, "PRESIGNED_HANDLER_PATH", destination)
        seed = self._seed(destination, notes)
        if seed is not None:
            files["seed_dev_data.py"] = seed
        environment = _read_environment(self.serverless_dir, notes)
        files["env.json"] = _json_bytes(environment.variables)
        files["LOCAL_DEV.md"] = _text_bytes(_render_guide(endpoints, environment, seed is not None,
                                                          _relative(destination, self.serverless_dir)))
        return OperationsOutput(dict(sorted(files.items())), notes, destination)

    def write(self, operations_dir: Any = None) -> OperationsOutput:
        """Escribe los archivos de `build` (UTF-8 sin BOM, LF); crea las carpetas y no borra nada."""
        output = self.build(operations_dir)
        destination = output.destination
        for name, data in output.files.items():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return output

    def _seed(self, destination: Path, notes: List[str]) -> Optional[bytes]:
        """`seed_dev_data.py`, o None (con una nota que nombra la carpeta) si no hay modelos adaptados con tablas."""
        models_dir = self.serverless_dir / MODELS_FOLDER
        if not models_dir.is_dir():
            notes.append("No se generó `seed_dev_data.py`: falta la carpeta `" + MODELS_FOLDER + "` (modelos adaptados del Skill 02).")
            return None
        tables = _model_tables(models_dir, notes)
        if not tables:
            notes.append("No se generó `seed_dev_data.py`: la carpeta `" + MODELS_FOLDER + "` no declara ninguna tabla (`__tablename__`).")
            return None
        models_path = _relative(self.serverless_dir / DB_LAYER_FOLDER, destination)
        return _text_bytes(_fill(_SEED_SCRIPT, {
            "COMMON_BLOCK": _common_block(),
            "ROWS": str(SEED_ROWS),
            "MODELS_LITERAL": _literal(models_path),
            "TABLES": ", ".join(tables),
        }))

    def _code_test(self, template: str, code_file: str, path_variable: str, destination: Path) -> bytes:
        """Prueba del authorizer o de la función prefirmada: la ruta por defecto es relativa a `operations/tests/`."""
        default_path = _relative(self.serverless_dir / code_file, destination / "tests")
        return _text_bytes(_fill(template, {
            "COMMON_BLOCK": _common_block(),
            "PATH_VARIABLE": path_variable,
            "DEFAULT_PATH": "`" + default_path + "`",
            "DEFAULT_LITERAL": _literal(default_path),
            "ACCOUNT": EXAMPLE_ACCOUNT,
        }))

    def _handler_tests(self, endpoints: Sequence[_Endpoint], destination: Path) -> Dict[str, bytes]:
        files: Dict[str, bytes] = {}
        for key, group in _by_module(endpoints).items():
            default_path = _relative(self.serverless_dir / HANDLER_FOLDER / key / "handler.py", destination / "tests")
            names = sorted({endpoint.module for endpoint in group})
            rows = []
            for endpoint in group:
                event_file = _file_name(endpoint.id) + ".json"
                rows.append("    (" + ", ".join((_literal(endpoint.id), _literal(endpoint.method), _literal(event_file))) + "),")
            files["tests/test_handlers_" + key + ".py"] = _text_bytes(_fill(_HANDLER_TEST, {
                "COMMON_BLOCK": _common_block(),
                "MODULE_TEXT": " / ".join(names),
                "MODULE_LITERAL": _literal(" / ".join(names)),
                "FILE_KEY": key,
                "PATH_VARIABLE": "HANDLER_PATH_" + key.upper(),
                "FUNCTION_VARIABLE": "HANDLER_FUNCTION_" + key.upper(),
                "DEFAULT_PATH": "`" + default_path + "`",
                "DEFAULT_LITERAL": _literal(default_path),
                "ENDPOINT_ROWS": "\n".join(rows),
            }))
        return files


def generate_operations(manifest_path: Any, serverless_dir: Any, operations_dir: Any = None) -> OperationsOutput:
    """Lee el Manifiesto, genera `operations/` y lo escribe. Un Manifiesto ilegible lanza `OperationsError` y no escribe nada."""
    manifest = _read_manifest(manifest_path)
    return OperationsBuilder(manifest, serverless_dir).write(operations_dir)
