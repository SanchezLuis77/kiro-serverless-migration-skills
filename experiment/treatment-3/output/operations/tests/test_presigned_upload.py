# BEGIN common:professional-review
# ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes
# de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la
# configuración de CORS, los costos estimados y los mecanismos de autenticación.
# END common:professional-review
"""
Pruebas de la función prefirmada que genera el Skill 04 (generadas por el Skill 05, C05.5; R18.2). Casos de éxito (200 con un
POST firmado: URL, campos y clave del archivo) y de error (400 sin `filename`, con una extensión no permitida, con un
`content_type` inválido y con un cuerpo que no es JSON).

La ruta del handler es un parámetro: la variable de entorno PRESIGNED_HANDLER_PATH (por defecto se busca `../../uploads/presigned-function/lambda_function.py`,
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

PATH_VARIABLE = "PRESIGNED_HANDLER_PATH"
DEFAULT_HANDLER_PATH = "../../uploads/presigned-function/lambda_function.py"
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
