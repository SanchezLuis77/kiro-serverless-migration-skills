"""
Comportamiento de la Lambda de presigned URLs generada.

El handler se ejecuta con boto3 real (sin red). La política que S3 recibiría se decodifica
y se comprueba: es lo que realmente impone el tamaño máximo y el tipo de contenido.

Las secciones del final cubren dos contratos del handler (R14.3 y R14.5): la lectura de
`filename` y `content_type` desde la cadena de consulta o, si faltan, desde el cuerpo JSON (el
caso `--uploads-integration uploads` del Skill 03), y el encabezado CORS, que sale de la
variable de entorno `ALLOWED_ORIGIN` y nunca es el comodín `*`.
"""
import base64
import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from s04_support import BUCKET

pytest.importorskip("boto3")


def invoke(presigner, **query):
    module = presigner.module
    event = {"queryStringParameters": query or None}
    response = module.lambda_handler(event, None)
    body = json.loads(response["body"])
    return response, body


def policy_of(body):
    return json.loads(base64.b64decode(body["fields"]["policy"]))


def conditions(policy):
    return policy["conditions"]


# ---------------------------------------------------------------------------
# Camino feliz: la firma debe ser aceptable para S3
# ---------------------------------------------------------------------------

def test_valid_request_returns_a_signed_post_for_the_bucket(presigner):
    response, body = invoke(presigner, filename="informe.pdf")
    assert response["statusCode"] == 200, body
    assert set(body) >= {"upload_url", "fields", "file_key", "expires_in", "max_file_size_mb"}
    assert BUCKET in body["upload_url"]
    assert body["fields"]["key"] == body["file_key"]
    assert {"policy", "x-amz-signature"} <= set(body["fields"])


def test_policy_enforces_the_maximum_file_size_in_s3(presigner):
    """content-length-range es lo único que hace que S3 rechace un archivo demasiado grande."""
    _, body = invoke(presigner, filename="informe.pdf")
    ranges = [c for c in conditions(policy_of(body)) if isinstance(c, list) and c[0] == "content-length-range"]
    assert ranges == [["content-length-range", 1, 16 * 1024 * 1024]]


def test_policy_is_bound_to_the_bucket_and_the_exact_key(presigner):
    _, body = invoke(presigner, filename="informe.pdf")
    conds = conditions(policy_of(body))
    assert {"bucket": BUCKET} in conds
    assert {"key": body["file_key"]} in conds


def test_policy_pins_the_content_type(presigner):
    _, body = invoke(presigner, filename="informe.pdf")
    assert {"Content-Type": "application/pdf"} in conditions(policy_of(body))
    assert body["fields"]["Content-Type"] == "application/pdf"


def test_policy_expires_after_the_configured_time(presigner):
    _, body = invoke(presigner, filename="informe.pdf")
    expires = datetime.strptime(policy_of(body)["expiration"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    remaining = expires - datetime.now(timezone.utc)
    assert timedelta(seconds=240) < remaining <= timedelta(seconds=305)
    assert body["expires_in"] == 300


def test_size_limit_follows_the_configured_value(presigner):
    presigner.reload_with(MAX_FILE_SIZE_MB="5")
    _, body = invoke(presigner, filename="foto.png")
    assert ["content-length-range", 1, 5 * 1024 * 1024] in conditions(policy_of(body))
    assert body["max_file_size_mb"] == 5


def test_each_request_gets_a_distinct_key(presigner):
    keys = {invoke(presigner, filename="informe.pdf")[1]["file_key"] for _ in range(5)}
    assert len(keys) == 5


# ---------------------------------------------------------------------------
# Tipo de contenido
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("filename,expected", [
    ("a.pdf", "application/pdf"),
    ("a.png", "image/png"),
    ("a.jpg", "image/jpeg"),
    ("a.jpeg", "image/jpeg"),
    ("a.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ("a.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
])
def test_content_type_is_inferred_from_the_extension(presigner, filename, expected):
    _, body = invoke(presigner, filename=filename)
    assert body["fields"]["Content-Type"] == expected


def test_explicit_content_type_is_honoured(presigner):
    _, body = invoke(presigner, filename="a.pdf", content_type="application/x-custom")
    assert {"Content-Type": "application/x-custom"} in conditions(policy_of(body))


# ---------------------------------------------------------------------------
# Validación de la entrada
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    {},
    {"filename": ""},
    {"filename": "README"},
    {"filename": "instalador.exe"},
    {"filename": "reporte.pdf.exe"},
    {"filename": "script.sh"},
])
def test_invalid_filename_is_rejected_with_400(presigner, query):
    response, body = invoke(presigner, **query)
    assert response["statusCode"] == 400
    assert "error" in body


def test_no_query_string_at_all_is_a_400_not_a_crash(presigner):
    response = presigner.module.lambda_handler({"queryStringParameters": None}, None)
    assert response["statusCode"] == 400


def test_extension_check_ignores_case(presigner):
    response, body = invoke(presigner, filename="FOTO.PNG")
    assert response["statusCode"] == 200
    assert body["file_key"].lower().endswith(".png")


def test_allowed_extensions_setting_tolerates_spaces_and_case(presigner):
    presigner.reload_with(ALLOWED_EXTENSIONS="pdf, PNG ,")
    assert invoke(presigner, filename="a.png")[0]["statusCode"] == 200
    assert invoke(presigner, filename="a.pdf")[0]["statusCode"] == 200
    assert invoke(presigner, filename="a.jpg")[0]["statusCode"] == 400


# ---------------------------------------------------------------------------
# Clave del objeto en S3
# ---------------------------------------------------------------------------

KEY_RE = re.compile(r"^uploads/\d{8}/[0-9a-f-]{36}/[A-Za-z0-9._-]+$")


@pytest.mark.parametrize("filename", [
    "informe.pdf",
    "Informe Final (v2).pdf",
    "../../etc/passwd.pdf",
    "C:\\Users\\ana\\foto.png",
    "carpeta/sub/archivo.docx",
    "ñandú café.pdf",
    "con\nsalto.pdf",
    ".pdf",
])
def test_object_key_is_always_safe(presigner, filename):
    response, body = invoke(presigner, filename=filename)
    assert response["statusCode"] == 200, body
    key = body["file_key"]
    assert KEY_RE.match(key), key
    assert ".." not in key.split("/")


def test_sanitized_name_keeps_the_extension(presigner):
    _, body = invoke(presigner, filename="Informe Final (v2).PDF")
    assert body["file_key"].endswith(".pdf")


# ---------------------------------------------------------------------------
# Errores internos
# ---------------------------------------------------------------------------

def test_s3_failure_returns_500_without_leaking_details(presigner):
    class Boom:
        def generate_presigned_post(self, *a, **k):
            raise RuntimeError("detalle-interno-secreto: arn:aws:iam::123456789012:role/x")

    presigner.module.s3_client = Boom()
    response, body = invoke(presigner, filename="a.pdf")
    assert response["statusCode"] == 500
    assert "detalle-interno-secreto" not in response["body"]


def test_every_response_is_json_with_cors_headers(presigner):
    # Con ALLOWED_ORIGIN vacío o ausente el handler no emite la cabecera (ver la sección CORS
    # del final), así que esta prueba configura un origen para seguir comprobando que existe.
    presigner.reload_with(ALLOWED_ORIGIN="https://app.example.com")
    for query in ({"filename": "a.pdf"}, {"filename": "a.exe"}, {}):
        response, _ = invoke(presigner, **query)
        assert response["headers"]["Content-Type"] == "application/json"
        assert "Access-Control-Allow-Origin" in response["headers"]


# ---------------------------------------------------------------------------
# Entrada por la cadena de consulta o por el cuerpo JSON (R14.5)
#
# Con `--uploads-integration uploads` (Skill 03) el endpoint recibe `filename` y `content_type`
# en el cuerpo JSON y `queryStringParameters` llega en None. El POST prefirmado debe ser el
# mismo (rango de tamaño, clave exacta, Content-Type y nombre saneado) con cualquiera de los dos
# canales. La cadena de consulta tiene prioridad cuando trae el dato.
# ---------------------------------------------------------------------------

CHANNELS = ["query", "body"]
NO_BODY = object()


def call(presigner, query=None, body=NO_BODY, headers=None):
    """
    Invoca el handler con un evento completo de API Gateway (proxy).

    `body` puede ser un dict (se serializa a JSON) o el texto crudo del cuerpo (también None).
    """
    event = {"queryStringParameters": query, "headers": headers, "isBase64Encoded": False}
    if body is not NO_BODY:
        event["body"] = json.dumps(body) if isinstance(body, dict) else body
    response = presigner.module.lambda_handler(event, None)
    return response, json.loads(response["body"])


def request_via(presigner, channel, **fields):
    """Envía `fields` por la cadena de consulta o por el cuerpo JSON, según `channel`."""
    if channel == "query":
        return call(presigner, query=fields)
    return call(presigner, body=fields)


@pytest.mark.parametrize("channel", CHANNELS)
def test_signed_post_has_range_exact_key_and_content_type_from_either_channel(presigner, channel):
    response, body = request_via(presigner, channel, filename="informe.pdf")
    assert response["statusCode"] == 200, body
    conds = conditions(policy_of(body))
    ranges = [c for c in conds if isinstance(c, list) and c[0] == "content-length-range"]
    assert ranges == [["content-length-range", 1, 16 * 1024 * 1024]]
    assert {"bucket": BUCKET} in conds
    assert {"key": body["file_key"]} in conds
    assert {"Content-Type": "application/pdf"} in conds
    assert body["fields"]["key"] == body["file_key"]
    assert body["fields"]["Content-Type"] == "application/pdf"
    # "Exacta" quiere decir igualdad, no un prefijo.
    assert not [c for c in conds if isinstance(c, list) and c[0] == "starts-with"]


@pytest.mark.parametrize("channel", CHANNELS)
def test_explicit_content_type_is_pinned_from_either_channel(presigner, channel):
    response, body = request_via(presigner, channel, filename="a.pdf", content_type="application/x-custom")
    assert response["statusCode"] == 200, body
    assert {"Content-Type": "application/x-custom"} in conditions(policy_of(body))
    assert body["fields"]["Content-Type"] == "application/x-custom"


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("filename,extension", [
    ("../../etc/passwd.pdf", "pdf"),
    ("D:\\datos\\ana\\foto.png", "png"),
    ("con\nsalto.pdf", "pdf"),
])
def test_filename_is_sanitized_whatever_the_channel(presigner, channel, filename, extension):
    response, body = request_via(presigner, channel, filename=filename)
    assert response["statusCode"] == 200, body
    key = body["file_key"]
    assert KEY_RE.match(key), key
    assert ".." not in key.split("/")
    assert key.endswith("." + extension)
    assert {"key": key} in conditions(policy_of(body))


def test_query_string_has_priority_over_the_json_body(presigner):
    response, body = call(presigner, query={"filename": "de-consulta.pdf"}, body={"filename": "del-cuerpo.png"})
    assert response["statusCode"] == 200, body
    assert body["file_key"].endswith("/de-consulta.pdf")
    assert body["fields"]["Content-Type"] == "application/pdf"


def test_json_body_is_used_when_the_query_string_is_empty(presigner):
    """Una invocación directa de Lambda puede traer `{}` en lugar de None."""
    response, body = call(presigner, query={}, body={"filename": "del-cuerpo.png"})
    assert response["statusCode"] == 200, body
    assert body["file_key"].endswith("/del-cuerpo.png")
    assert body["fields"]["Content-Type"] == "image/png"


@pytest.mark.parametrize("fields", [
    {"filename": ""},
    {"filename": "README"},
    {"filename": "instalador.exe"},
    {"filename": "a.pdf", "content_type": "esto no es un mime"},
])
def test_invalid_input_in_the_json_body_is_rejected_with_400(presigner, fields):
    """La validación del nombre y del Content-Type no se omite cuando el dato viene en el cuerpo."""
    response, body = call(presigner, body=fields)
    assert response["statusCode"] == 400
    assert "error" in body


@pytest.mark.parametrize("raw_body", [
    None,
    "",
    "esto no es json",
    "[1, 2]",
    "null",
    '{"filename": 123}',
    '{"filename": ["a.pdf"]}',
    '{"filename": "a.pdf", "content_type": 5}',
], ids=["none", "empty", "not-json", "list", "null", "number-filename", "list-filename", "number-content-type"])
def test_malformed_json_body_is_a_400_not_a_crash(presigner, raw_body):
    response, body = call(presigner, body=raw_body)
    assert response["statusCode"] == 400, body
    assert "error" in body


# ---------------------------------------------------------------------------
# CORS: el origen sale de ALLOWED_ORIGIN, nunca es "*" (R14.3)
#
# Decisión para un valor vacío o ausente: no se emite la cabecera Access-Control-Allow-Origin
# (es lo más restrictivo: ni comodín ni un origen inventado). Con varios orígenes separados por
# comas, la cabecera nunca es "*", ni la lista completa, ni un origen que no esté configurado.
# ---------------------------------------------------------------------------

CORS_HEADER = "access-control-allow-origin"
CONFIGURED_ORIGIN = "https://app.example.com"
SEVERAL_ORIGINS = ["https://localhost:3000", "https://example.com"]


class FailingS3:
    def generate_presigned_post(self, *args, **kwargs):
        raise RuntimeError("fallo simulado de S3")


def cors_values(response):
    """Valores de Access-Control-Allow-Origin de la respuesta (el nombre no distingue mayúsculas)."""
    return [value for name, value in response["headers"].items() if name.lower() == CORS_HEADER]


def responses_of_every_kind(presigner, headers=None):
    """Respuesta de éxito (200), de petición inválida (400) y de fallo de S3 (500)."""
    responses = {
        200: call(presigner, query={"filename": "a.pdf"}, headers=headers)[0],
        400: call(presigner, query={"filename": "a.exe"}, headers=headers)[0],
    }
    presigner.module.s3_client = FailingS3()
    responses[500] = call(presigner, query={"filename": "a.pdf"}, headers=headers)[0]
    return responses


@pytest.mark.parametrize("request_origin", [None, CONFIGURED_ORIGIN], ids=["no-origin", "same-origin"])
def test_cors_header_is_the_configured_origin_in_every_response(presigner, request_origin):
    presigner.reload_with(ALLOWED_ORIGIN=CONFIGURED_ORIGIN)
    headers = {"Origin": request_origin} if request_origin else None
    for status, response in responses_of_every_kind(presigner, headers).items():
        assert response["statusCode"] == status
        assert cors_values(response) == [CONFIGURED_ORIGIN], status


@pytest.mark.parametrize("configured", [None, "", "   "], ids=["absent", "empty", "blank"])
def test_cors_header_is_omitted_when_allowed_origin_is_empty_or_absent(presigner, monkeypatch, configured):
    monkeypatch.delenv("ALLOWED_ORIGIN", raising=False)
    if configured is None:
        presigner.reload_with()
    else:
        presigner.reload_with(ALLOWED_ORIGIN=configured)
    for status, response in responses_of_every_kind(presigner).items():
        assert response["statusCode"] == status
        assert cors_values(response) == [], status


@pytest.mark.parametrize("request_origin", [None, *SEVERAL_ORIGINS, "https://evil.example.net"],
                         ids=["no-origin", "listed-1", "listed-2", "unlisted"])
def test_cors_with_several_origins_never_returns_a_wildcard_a_list_or_an_unlisted_origin(presigner, request_origin):
    presigner.reload_with(ALLOWED_ORIGIN=",".join(SEVERAL_ORIGINS))
    headers = {"Origin": request_origin} if request_origin else None
    for status, response in responses_of_every_kind(presigner, headers).items():
        values = cors_values(response)
        assert len(values) <= 1, status
        assert all(value in SEVERAL_ORIGINS for value in values), (status, values)


# ---------------------------------------------------------------------------
# Content-Type: se valida la cadena completa (extra aprobado, asignado a la tarea 13.4)
#
# `CONTENT_TYPE_RE` termina en `$`, que en Python también coincide antes de un salto de línea final:
# `application/pdf\n` pasaba la validación y el salto llegaba a la política firmada y al campo
# `Content-Type` del formulario. La corrección (`fullmatch`) se hace en la tarea 13.11. Los demás
# casos (espacio, nulo o salto previo) ya se rechazan hoy y quedan como control de la corrección.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("content_type", [
    "application/pdf\n",
    "application/pdf ",
    "application/pdf\x00",
    "application/pdf\r\n",
    "application/pdf\n\n",
    "\napplication/pdf",
], ids=["trailing-newline", "trailing-space", "trailing-nul", "trailing-crlf", "two-trailing-newlines",
        "leading-newline"])
def test_content_type_with_surrounding_whitespace_or_control_characters_is_rejected_with_400(presigner, content_type):
    response, body = invoke(presigner, filename="a.pdf", content_type=content_type)
    assert response["statusCode"] == 400, (
        f"content_type={content_type!r} se aceptó (código {response['statusCode']}) y se firmó: "
        f"{body.get('fields', {}).get('Content-Type')!r}")
    assert "content_type" in body["error"]
