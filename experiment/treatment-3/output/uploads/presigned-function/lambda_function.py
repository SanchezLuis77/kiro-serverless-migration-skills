import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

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


ALLOWED_EXTENSIONS = parse_extensions(os.environ.get('ALLOWED_EXTENSIONS', 'pdf,png,jpg,jpeg,docx'))

CONTENT_TYPE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*$')

# Firma SigV4 y endpoint regional: con el endpoint global, S3 responde 307 para buckets
# fuera de us-east-1 y el navegador no repite un POST multipart.
s3_client = boto3.client(
    's3',
    region_name=os.environ.get('AWS_REGION') or os.environ.get('AWS_DEFAULT_REGION'),
    config=Config(signature_version='s3v4'),
)


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Handler principal de Lambda.

    Query params esperados:
      - filename: nombre del archivo (requerido)
      - content_type: MIME type (opcional, inferido de la extensión)

    Devuelve un POST firmado para subir directo a S3. S3 valida en el servidor, con la
    política firmada: el bucket, la clave exacta, el Content-Type y el tamaño del archivo
    (content-length-range).
    """
    try:
        params = event.get('queryStringParameters') or {}
        filename = params.get('filename')
        if not filename:
            return error_response(400, "Falta parámetro 'filename'")

        extension = get_extension(filename)
        if not extension or extension not in ALLOWED_EXTENSIONS:
            return error_response(
                400,
                f"Extensión no permitida. Permitidas: {', '.join(ALLOWED_EXTENSIONS)}"
            )

        content_type = params.get('content_type') or infer_content_type(extension)
        if not CONTENT_TYPE_RE.match(content_type):
            return error_response(400, "content_type inválido")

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

        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'upload_url': presigned['url'],
                'fields': presigned['fields'],
                'file_key': file_key,
                'expires_in': URL_EXPIRATION_SECONDS,
                'max_file_size_mb': MAX_FILE_SIZE_MB
            })
        }

    except Exception as e:
        print(f"ERROR: {str(e)}")
        return error_response(500, "Error interno del servidor")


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


def error_response(status_code: int, message: str) -> Dict[str, Any]:
    """
    Retorna una respuesta de error estandarizada.
    """
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'error': message
        })
    }
