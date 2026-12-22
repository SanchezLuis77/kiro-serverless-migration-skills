# ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes
# de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la
# configuración de CORS, los costos estimados y los mecanismos de autenticación.

import base64
import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import boto3
from botocore.config import Config

# Configuración desde variables de entorno
BUCKET_NAME = os.environ['BUCKET_NAME']
MAX_FILE_SIZE_MB = int(os.environ.get('MAX_FILE_SIZE_MB', '16'))
URL_EXPIRATION_SECONDS = int(os.environ.get('URL_EXPIRATION_SECONDS', '300'))


def parse_extensions(raw: str) -> List[str]:
    """Normaliza 'pdf, .PNG ,' a ['pdf', 'png']."""
    cleaned = (item.strip().lstrip('.').lower() for item in raw.split(','))
    return [item for item in cleaned if item]


def parse_origins(raw: str) -> List[str]:
    """Normaliza 'https://a.com, https://b.com ,' a ['https://a.com', 'https://b.com']."""
    cleaned = (item.strip() for item in raw.split(','))
    return [item for item in cleaned if item]


ALLOWED_EXTENSIONS = parse_extensions(os.environ.get('ALLOWED_EXTENSIONS', 'pdf,png,jpg,jpeg,docx'))

# Orígenes que un navegador puede usar para llamar a este endpoint (parámetro AllowedOrigin de la plantilla).
ALLOWED_ORIGINS = parse_origins(os.environ.get('ALLOWED_ORIGIN', ''))

# Se aplica con fullmatch: con `$` y match, Python aceptaría un salto de línea final ('application/pdf\n').
CONTENT_TYPE_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*')

# Firma SigV4 y endpoint regional: con el endpoint global, S3 responde 307 para buckets
# fuera de us-east-1 y el navegador no repite un POST multipart.
s3_client = boto3.client(
    's3',
    region_name=os.environ.get('AWS_REGION') or os.environ.get('AWS_DEFAULT_REGION'),
    config=Config(signature_version='s3v4'),
)


class BadRequest(Exception):
    """Petición inválida: se responde 400 con el mensaje de la excepción."""


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Handler principal de Lambda.

    Datos esperados (la cadena de consulta tiene prioridad; si falta un dato, se lee del cuerpo
    JSON, que es como llega la petición con `--uploads-integration uploads` del Skill 03):
      - filename: nombre del archivo (requerido)
      - content_type: MIME type (opcional, inferido de la extensión)

    Devuelve un POST firmado para subir directo a S3. S3 valida en el servidor, con la
    política firmada: el bucket, la clave exacta, el Content-Type y el tamaño del archivo
    (content-length-range).
    """
    event = event if isinstance(event, dict) else {}
    cors = cors_headers(event)
    try:
        filename, requested_type = read_request(event)
        if not filename:
            raise BadRequest("Falta parámetro 'filename'")
        if not isinstance(filename, str):
            raise BadRequest("'filename' debe ser texto")

        extension = get_extension(filename)
        if not extension or extension not in ALLOWED_EXTENSIONS:
            raise BadRequest(f"Extensión no permitida. Permitidas: {', '.join(ALLOWED_EXTENSIONS)}")

        if requested_type is not None and not isinstance(requested_type, str):
            raise BadRequest("content_type inválido")
        content_type = requested_type or infer_content_type(extension)
        if not CONTENT_TYPE_RE.fullmatch(content_type):
            raise BadRequest("content_type inválido")

        file_key = generate_s3_key(filename, extension)
        max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024

        presigned = s3_client.generate_presigned_post(
            Bucket=BUCKET_NAME,
            Key=file_key,
            Fields={'Content-Type': content_type},
            Conditions=[
                {'Content-Type': content_type},
                ['content-length-range', 1, max_bytes],
            ],
            ExpiresIn=URL_EXPIRATION_SECONDS,
        )

        return json_response(200, {
            'upload_url': presigned['url'],
            'fields': presigned['fields'],
            'file_key': file_key,
            'expires_in': URL_EXPIRATION_SECONDS,
            'max_file_size_mb': MAX_FILE_SIZE_MB
        }, cors)

    except BadRequest as error:
        return error_response(400, str(error), cors)
    except Exception as e:
        print(f"ERROR: {str(e)}")
        return error_response(500, "Error interno del servidor", cors)


def read_request(event: Dict[str, Any]) -> Tuple[Any, Any]:
    """
    `filename` y `content_type` de la cadena de consulta o, si faltan, del cuerpo JSON.

    La cadena de consulta tiene prioridad. El cuerpo solo se lee cuando falta algún dato, y un cuerpo
    que no es un objeto JSON válido es una petición inválida (400), nunca un fallo interno (500).
    """
    params = event.get('queryStringParameters')
    params = params if isinstance(params, dict) else {}
    filename = params.get('filename')
    content_type = params.get('content_type')
    if not filename or not content_type:
        body = read_json_body(event)
        filename = filename or body.get('filename')
        content_type = content_type or body.get('content_type')
    return filename, content_type


def read_json_body(event: Dict[str, Any]) -> Dict[str, Any]:
    """Cuerpo de la petición como objeto JSON; {} si no hay cuerpo. Un cuerpo inválido lanza BadRequest."""
    raw = event.get('body')
    if raw is None:
        return {}
    if isinstance(raw, dict):  # invocación directa de Lambda con el cuerpo ya decodificado
        return raw
    if not isinstance(raw, str):
        raise BadRequest("Cuerpo inválido: se esperaba un objeto JSON")
    if event.get('isBase64Encoded'):
        try:
            raw = base64.b64decode(raw, validate=True).decode('utf-8')
        except ValueError:
            raise BadRequest("Cuerpo inválido: no es base64 con texto UTF-8")
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise BadRequest("Cuerpo inválido: no es JSON")
    if not isinstance(data, dict):
        raise BadRequest("Cuerpo inválido: se esperaba un objeto JSON")
    return data


def request_origin(event: Dict[str, Any]) -> Optional[str]:
    """Valor del encabezado Origin de la petición (el nombre no distingue mayúsculas), o None."""
    headers = event.get('headers')
    if not isinstance(headers, dict):
        return None
    for name, value in headers.items():
        if isinstance(name, str) and name.lower() == 'origin' and isinstance(value, str):
            return value.strip() or None
    return None


def cors_headers(event: Dict[str, Any]) -> Dict[str, str]:
    """
    Cabeceras CORS de la respuesta a partir de ALLOWED_ORIGIN (lista separada por comas):
      - vacío, en blanco o ausente: ninguna (no se emite Access-Control-Allow-Origin);
      - un solo origen: ese valor, en las respuestas 200, 400 y 500;
      - varios orígenes: el Origin de la petición solo si está en la lista (más Vary: Origin);
        si no está, no se emite Access-Control-Allow-Origin. Nunca se devuelve la lista completa
        ni `*` (un `*` dentro de una lista de varios admite cualquier Origin de la petición).
    """
    if not ALLOWED_ORIGINS:
        return {}
    if len(ALLOWED_ORIGINS) == 1:
        return {'Access-Control-Allow-Origin': ALLOWED_ORIGINS[0]}
    headers = {'Vary': 'Origin'}
    origin = request_origin(event)
    if origin is not None and ('*' in ALLOWED_ORIGINS or origin in ALLOWED_ORIGINS):
        headers['Access-Control-Allow-Origin'] = origin
    return headers


def base_name(filename: str) -> str:
    """Último segmento de una ruta, con separadores de Unix o Windows."""
    return re.split(r'[\\/]', filename)[-1]


def get_extension(filename: str) -> Optional[str]:
    """Extensión en minúsculas, o None si el nombre no tiene."""
    base = base_name(filename)
    if '.' not in base:
        return None
    return base.rsplit('.', 1)[-1].strip().lower() or None


def safe_filename(filename: str, extension: str) -> str:
    """Nombre apto para una clave de S3: sin rutas, sin caracteres de control ni especiales."""
    base = base_name(filename)
    stem = base.rsplit('.', 1)[0] if '.' in base else base
    stem = re.sub(r'[^A-Za-z0-9._-]', '_', stem).lstrip('.')[:100] or 'archivo'
    return f"{stem}.{extension}"


def generate_s3_key(filename: str, extension: str) -> str:
    """
    Genera una key única en S3 para evitar colisiones.
    Formato: uploads/{YYYYMMDD}/{uuid}/{nombre-seguro}
    """
    unique_id = str(uuid.uuid4())
    day = datetime.now(timezone.utc).strftime('%Y%m%d')
    return f"uploads/{day}/{unique_id}/{safe_filename(filename, extension)}"


def infer_content_type(extension: str) -> str:
    """
    Infiere el Content-Type basado en la extensión.
    """
    content_types = {
        'pdf': 'application/pdf',
        'png': 'image/png',
        'jpg': 'image/jpeg',
        'jpeg': 'image/jpeg',
        'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'txt': 'text/plain',
        'csv': 'text/csv'
    }
    return content_types.get(extension, 'application/octet-stream')


def json_response(status_code: int, payload: Dict[str, Any], cors: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Respuesta JSON con las cabeceras CORS que corresponden a la petición.
    """
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            **(cors or {})
        },
        'body': json.dumps(payload)
    }


def error_response(status_code: int, message: str, cors: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Retorna una respuesta de error estandarizada.
    """
    return json_response(status_code, {'error': message}, cors)
