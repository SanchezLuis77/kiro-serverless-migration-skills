"""
Comportamiento de la Lambda de presigned URLs generada.

El handler se ejecuta con boto3 real (sin red). La política que S3 recibiría se decodifica
y se comprueba: es lo que realmente impone el tamaño máximo y el tipo de contenido.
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
    for query in ({"filename": "a.pdf"}, {"filename": "a.exe"}, {}):
        response, _ = invoke(presigner, **query)
        assert response["headers"]["Content-Type"] == "application/json"
        assert "Access-Control-Allow-Origin" in response["headers"]
