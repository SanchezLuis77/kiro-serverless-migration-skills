# BEGIN common:professional-review
# ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes
# de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la
# configuración de CORS, los costos estimados y los mecanismos de autenticación.
# END common:professional-review
"""
Pruebas de los handlers del módulo transacciones (generadas por el Skill 05, C05.5; R18.1). Una prueba por endpoint de
despliegue directo: invoca el handler con el evento de `../events/<id>.json` y comprueba el código de estado y el formato de
la respuesta (`body` en texto JSON y `headers` como diccionario si existe).

La ruta del handler es un parámetro. La variable de entorno HANDLER_PATH_TRANSACCIONES da la ruta del archivo del handler; sin ella
se busca `../../functions/transacciones/handler.py` (relativa a esta carpeta). Si el archivo no existe, cada prueba se omite con un mensaje que
nombra la variable. HANDLER_FUNCTION_TRANSACCIONES cambia el nombre de la función (por defecto `handler` y `lambda_handler`).

El handler se importa tal como está: sus variables de entorno (las de `env.json`) y sus dependencias las pone quien ejecuta.
Uso:
    HANDLER_PATH_TRANSACCIONES=<ruta>/handler.py python -m pytest operations/tests/test_handlers_transacciones.py -q
"""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

MODULE_NAME = "transacciones"
MODULE_KEY = "transacciones"
PATH_VARIABLE = "HANDLER_PATH_TRANSACCIONES"
FUNCTION_VARIABLE = "HANDLER_FUNCTION_TRANSACCIONES"
DEFAULT_HANDLER_PATH = "../../functions/transacciones/handler.py"
FUNCTION_NAMES = ("handler", "lambda_handler")
EVENTS_DIR = Path(__file__).resolve().parent.parent / "events"

# Códigos de estado de éxito por método. Ajuste la tabla si el handler responde otros códigos.
EXPECTED_STATUS = {"GET": (200,), "PUT": (200,), "PATCH": (200,), "POST": (200, 201), "DELETE": (200, 204)}

# (id del endpoint, método, archivo del evento)
ENDPOINTS = [
    ("transacciones.actualizar_orden", "PUT", "transacciones.actualizar_orden.json"),
    ("transacciones.cambiar_estado_orden", "PATCH", "transacciones.cambiar_estado_orden.json"),
    ("transacciones.cancelar_orden", "DELETE", "transacciones.cancelar_orden.json"),
    ("transacciones.crear_orden", "POST", "transacciones.crear_orden.json"),
    ("transacciones.listar_ordenes", "GET", "transacciones.listar_ordenes.json"),
    ("transacciones.obtener_orden", "GET", "transacciones.obtener_orden.json"),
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
