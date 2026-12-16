"""
generate_uploads.py — Skill 04: Migrador de Uploads

Genera la infraestructura serverless para migrar uploads de archivos desde filesystem
local a Amazon S3 con presigned URLs:
  - S3 bucket con configuración de seguridad
  - Lambda para generación de presigned URLs
  - Código de la Lambda (Python 3.11)
  - Evaluación de estrategias de almacenamiento (STORAGE_STRATEGY_EVALUATION.md)
  - Guías de migración del cliente (breaking changes)
  - Guía de despliegue completa

Consume el migration-manifest.json del Skill 01 y detecta endpoints con
anti-patrón AP-local-filesystem (archivo.save() en Flask) y, como detección
secundaria, un POST cuya ruta nombra una subida de archivos.

Principios de diseño:
  - Sin dependencias externas: usa exclusivamente módulos de la biblioteca estándar
    de Python 3.9+ (json, os, sys, pathlib, argparse, typing, hashlib, textwrap)
  - Un módulo hermano del propio Skill: strategy_evaluation.py (D-3)
  - Templates CloudFormation como cadenas de texto (no require PyYAML)
  - Salida determinista: mismo input → mismo output. Solo cambia la línea
    "Fecha de generación: AAAA-MM-DD" de las guías y de la evaluación (D-16). Sin
    --bucket-name, el nombre del bucket se deriva de un hash del contenido del manifiesto sin el bloque `metadata`.

Uso:
    python generate_uploads.py --manifest <ruta_manifest>
    python generate_uploads.py --manifest <ruta> --output <dir> --bucket-name <nombre>

Salida (en --output): template-s3.yaml, template-presigned-lambda.yaml,
presigned-function/{lambda_function.py,requirements.txt}, STORAGE_STRATEGY_EVALUATION.md,
MIGRATION_GUIDE.md y DEPLOYMENT_GUIDE.md.

Códigos de salida:
    0 — Generación exitosa; infraestructura lista para desplegar
    1 — El manifest no existe, no tiene la clave "modules" o una opción no es válida
    2 — No hay subida de archivos a disco: el manifest no tiene endpoints con
        AP-local-filesystem ni con una ruta de subida (no se escribe nada)
    3 — Error de escritura del output

Proyecto: Trabajo de Grado — Maestría en Ingeniería de Software
          Pontificia Universidad Javeriana Cali
Autor:    Luis Gerardo Sánchez Ordóñez
Director: Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
"""

import json
import os
import sys
import argparse
import hashlib
import re
import textwrap
from pathlib import Path
from typing import Optional, Dict, List, Any
from datetime import datetime, timezone

# Los Skills imprimen emojis. Con la codificación por defecto de una consola de Windows
# (cp1252) o de una tubería, print() lanzaría UnicodeEncodeError y abortaría la generación.
# errors="replace" garantiza que la salida nunca detenga el Skill.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

# Módulo hermano del propio Skill (C04.1, D-3): se importa desde la carpeta de este script para que el Skill
# funcione copiado solo a .kiro/skills/skill-04-uploads/.
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from strategy_evaluation import EVALUATION_FILENAME, SECONDARY_PATH_KEYWORDS, StrategyEvaluator  # noqa: E402

# ---------------------------------------------------------------------------
# Constantes globales
# ---------------------------------------------------------------------------

SKILL_VERSION = "1.1.0"
DEFAULT_OUTPUT_DIR = "serverless-output/uploads"
DEFAULT_BUCKET_PREFIX = "taller-uploads"
DEFAULT_MAX_FILE_SIZE_MB = 16
DEFAULT_ALLOWED_EXTENSIONS = "pdf,png,jpg,jpeg,docx,xlsx"
# Valor por defecto de --allowed-origins: localhost y un dominio reservado (RFC 2606), nunca un
# dominio que alguien más pueda registrar.
DEFAULT_ALLOWED_ORIGINS = "https://localhost:3000,https://example.com"
# Prefijo de las claves que firma el handler (generate_s3_key): el rol solo puede escribir ahí (R14.4).
UPLOAD_KEY_PREFIX = "uploads/"
PRESIGNED_URL_EXPIRATION = 300  # 5 minutos


def parse_csv(raw: str, lowercase: bool = False, strip_dots: bool = False) -> List[str]:
    """Convierte 'a, b ,,c' en ['a', 'b', 'c']: sin espacios, sin vacíos y sin repetidos."""
    items: List[str] = []
    for item in raw.split(","):
        item = item.strip()
        if strip_dots:
            item = item.lstrip(".")
        if lowercase:
            item = item.lower()
        if item and item not in items:
            items.append(item)
    return items


def yaml_single_quoted(value: str) -> str:
    """Escalar YAML entre comillas simples; las comillas simples del valor se duplican."""
    return "'" + value.replace("'", "''") + "'"


def has_wildcard_origin(origins: List[str]) -> bool:
    """True si algún origen es exactamente el comodín `*` (no `https://*.ejemplo.com`)."""
    return any(origin == "*" for origin in origins)


# Advertencia de R14.3 (origen comodín): la imprime la consola y las dos guías la repiten con el mismo texto.
WILDCARD_ORIGIN_WARNING = (
    "⚠️  ADVERTENCIA: --allowed-origins incluye el comodín '*', de modo que CORS queda abierto a "
    "cualquier origen (el bucket y el API aceptarían peticiones de cualquier sitio web). Indica los "
    "orígenes de tu aplicación en --allowed-origins, o en los parámetros AllowedOrigins y "
    "AllowedOrigin al desplegar, antes de usar en producción."
)

# Advertencia de revisión profesional (R28.4) y nota de dependencia de servicios propietarios (R28.5), D-2 y D-18.
# Es una copia del bloque común que llevan los scripts de los Skills: cada Skill es independiente (no importa código
# de otro Skill ni de las pruebas) y los textos son los de `skills/_test_support/policy.py`. La advertencia va como
# primer comentario de cada plantilla YAML y del handler, y en las guías, que llevan además la nota.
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
# === ManifestLoader ===
# Responsabilidad: cargar y validar el migration-manifest.json
# ---------------------------------------------------------------------------

class ManifestLoader:
    """
    Carga y valida el migration-manifest.json generado por Skill 01.
    """

    def __init__(self, manifest_path: Path) -> None:
        self.manifest_path = manifest_path
        self.warnings: List[str] = []

    def load(self) -> Dict[str, Any]:
        """
        Carga el manifest desde disco y valida que contenga las claves requeridas.
        Retorna el dict del manifest o lanza FileNotFoundError.
        """
        if not self.manifest_path.exists():
            raise FileNotFoundError(
                f"❌ Manifest no encontrado: {self.manifest_path}\n"
                f"   Ejecuta primero: python skills/skill-01-analyzer/scripts/analyze_monolith.py"
            )

        with open(self.manifest_path, "r", encoding="utf-8-sig") as f:
            manifest = json.load(f)

        # Validar estructura básica
        if "modules" not in manifest:
            raise ValueError(f"❌ Manifest inválido: falta clave 'modules'")

        return manifest

    def extract_upload_endpoints(self, manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extrae endpoints que manejan uploads de archivos.

        Detección principal: el anti-patrón AP-local-filesystem del manifiesto. Detección secundaria
        (se conserva): un POST cuya ruta contiene alguna de SECONDARY_PATH_KEYWORDS, la misma lista que
        usa strategy_evaluation.py para declararla en STORAGE_STRATEGY_EVALUATION.md.
        """
        upload_endpoints = []

        for module in manifest.get("modules", []):
            for endpoint in module.get("endpoints", []):
                # Detectar AP-local-filesystem en anti_patterns
                has_filesystem_antipattern = any(
                    ap.get("code") == "AP-local-filesystem"
                    for ap in endpoint.get("anti_patterns", [])
                )

                # También detectar por path + método (heurística)
                path = endpoint.get("path", "")
                method = endpoint.get("method", "")
                has_upload_hint = (
                    method == "POST" and
                    any(keyword in path.lower() for keyword in SECONDARY_PATH_KEYWORDS)
                )

                if has_filesystem_antipattern or has_upload_hint:
                    upload_endpoints.append({
                        "endpoint_id": endpoint.get("id"),
                        "method": method,
                        "path": path,
                        "module": module.get("name"),
                        "has_antipattern": has_filesystem_antipattern
                    })

        return upload_endpoints


# ---------------------------------------------------------------------------
# === S3TemplateGenerator ===
# Responsabilidad: generar template-s3.yaml
# ---------------------------------------------------------------------------

class S3TemplateGenerator:
    """
    Genera CloudFormation template para S3 bucket con:
      - Transform AWS::Serverless-2016-10-31 (R28.1)
      - Versionamiento activado
      - Cifrado AES-256
      - CORS para upload directo: los orígenes llegan por el parámetro AllowedOrigins
        (CommaDelimitedList), cuyo valor por defecto es la lista de --allowed-origins (R14.1, R28.2)
      - Public access bloqueado
      - Lifecycle policy
      - Política de transporte seguro
    """

    def __init__(self, bucket_name: str, allowed_origins: List[str]) -> None:
        self.bucket_name = bucket_name
        self.allowed_origins = allowed_origins

    def warnings(self) -> List[str]:
        """
        Advertencias de la configuración. Hoy solo el origen comodín `*` (R14.3): se acepta, pero avisa.
        """
        if has_wildcard_origin(self.allowed_origins):
            return [WILDCARD_ORIGIN_WARNING]
        return []

    def generate(self) -> str:
        """
        Retorna el template CloudFormation como string YAML.
        """
        # La lista de --allowed-origins es solo el valor por defecto del parámetro AllowedOrigins:
        # las reglas CORS del bucket hacen !Ref al parámetro, así que el origen se cambia al desplegar
        # sin editar la plantilla. Las comillas simples se duplican para que el valor siga siendo un
        # escalar YAML válido.
        origins_default = yaml_single_quoted(",".join(self.allowed_origins))

        template = f"""
# {PROFESSIONAL_REVIEW_WARNING}
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: >
  S3 bucket para uploads del monolito migrado a serverless.
  Generado por Skill 04 — Upload Migrator.

Parameters:
  Environment:
    Type: String
    Default: dev
    AllowedValues: [dev, staging, prod]
    Description: Ambiente de despliegue

  AllowedOrigins:
    Type: CommaDelimitedList
    Default: {origins_default}
    Description: 'Orígenes que el navegador puede usar para subir al bucket (CORS), separados por comas. Por defecto, la lista de --allowed-origins del generador.'

Resources:
  # ====================================================================
  # S3 Bucket — Almacenamiento de archivos subidos por usuarios
  # ====================================================================
  UploadBucket:
    Type: AWS::S3::Bucket
    Properties:
      BucketName: !Sub '{self.bucket_name}-${{Environment}}'
      VersioningConfiguration:
        Status: Enabled
      BucketEncryption:
        ServerSideEncryptionConfiguration:
          - ServerSideEncryptionByDefault:
              SSEAlgorithm: AES256
      PublicAccessBlockConfiguration:
        BlockPublicAcls: true
        BlockPublicPolicy: true
        IgnorePublicAcls: true
        RestrictPublicBuckets: true
      CorsConfiguration:
        CorsRules:
          - AllowedOrigins: !Ref AllowedOrigins
            AllowedMethods:
              - POST
            AllowedHeaders:
              - '*'
            MaxAge: 3600
      LifecycleConfiguration:
        Rules:
          - Id: DeleteOldVersionsAfter90Days
            Status: Enabled
            NoncurrentVersionExpirationInDays: 90
          - Id: AbortIncompleteMultipartUpload
            Status: Enabled
            AbortIncompleteMultipartUpload:
              DaysAfterInitiation: 7

  # ====================================================================
  # Bucket Policy — Denegar acceso público explícitamente
  # ====================================================================
  UploadBucketPolicy:
    Type: AWS::S3::BucketPolicy
    Properties:
      Bucket: !Ref UploadBucket
      PolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: DenyInsecureTransport
            Effect: Deny
            Principal: '*'
            Action: 's3:*'
            Resource:
              - !Sub '${{UploadBucket.Arn}}/*'
              - !GetAtt UploadBucket.Arn
            Condition:
              Bool:
                'aws:SecureTransport': false

Outputs:
  BucketName:
    Description: Nombre del S3 bucket
    Value: !Ref UploadBucket
    Export:
      Name: !Sub '${{AWS::StackName}}-BucketName'

  BucketArn:
    Description: ARN del S3 bucket
    Value: !GetAtt UploadBucket.Arn
    Export:
      Name: !Sub '${{AWS::StackName}}-BucketArn'

  BucketDomainName:
    Description: Domain name del bucket
    Value: !GetAtt UploadBucket.RegionalDomainName
    Export:
      Name: !Sub '${{AWS::StackName}}-BucketDomainName'
"""
        return textwrap.dedent(template).strip()


# ---------------------------------------------------------------------------
# === LambdaTemplateGenerator ===
# Responsabilidad: generar template-presigned-lambda.yaml
# ---------------------------------------------------------------------------

class LambdaTemplateGenerator:
    """
    Genera CloudFormation template para Lambda de presigned URLs:
      - Authorizer por defecto en el API (R14.2): el ARN llega por el parámetro AuthorizerFunctionArn,
        sin valor por defecto y sin importar nada del Skill 03 (R25.2)
      - Tracing: Active en la función y TracingEnabled: true en el API (R14.6)
      - Origen CORS por el parámetro AllowedOrigin (R14.3, R28.2)
      - s3:PutObject solo sobre el prefijo de subida del bucket (R14.4)
    """

    def __init__(
        self,
        bucket_stack_name: str,
        max_file_size_mb: int,
        allowed_extensions: str,
        expiration_seconds: int,
        allowed_origins: Optional[List[str]] = None
    ) -> None:
        self.bucket_stack_name = bucket_stack_name
        self.max_file_size_mb = max_file_size_mb
        self.allowed_extensions = allowed_extensions
        self.expiration_seconds = expiration_seconds
        self.allowed_origins = (
            allowed_origins if allowed_origins is not None else parse_csv(DEFAULT_ALLOWED_ORIGINS)
        )

    def generate(self) -> str:
        """
        Retorna el template CloudFormation como string YAML.
        """
        # Valor por defecto del parámetro AllowedOrigin: la lista de --allowed-origins, separada por comas.
        origins_default = yaml_single_quoted(",".join(self.allowed_origins))

        template = f"""
# {PROFESSIONAL_REVIEW_WARNING}
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: >
  Lambda para generación de presigned POST (S3 uploads).
  Generado por Skill 04 — Upload Migrator.

Parameters:
  Environment:
    Type: String
    Default: dev
    AllowedValues: [dev, staging, prod]
    Description: Ambiente de despliegue

  BucketStackName:
    Type: String
    Default: {self.bucket_stack_name}
    Description: Nombre del stack de S3 (para importar bucket name)

  AuthorizerFunctionArn:
    Type: String
    Description: 'ARN de la Lambda authorizer que protege /upload-url. No tiene valor por defecto: se toma de la salida AuthorizerFunctionArn del stack del authorizer (Skill 03).'

  AllowedOrigin:
    Type: String
    Default: {origins_default}
    Description: 'Origen, o lista de orígenes separados por comas, desde los que un navegador puede llamar a /upload-url (CORS). Por defecto, la lista de --allowed-origins del generador.'

Globals:
  Function:
    Timeout: 10
    MemorySize: 256
    Runtime: python3.11
    Architectures:
      - x86_64
    Environment:
      Variables:
        BUCKET_NAME: !ImportValue
          Fn::Sub: '${{BucketStackName}}-BucketName'
        MAX_FILE_SIZE_MB: '{self.max_file_size_mb}'
        ALLOWED_EXTENSIONS: '{self.allowed_extensions}'
        URL_EXPIRATION_SECONDS: '{self.expiration_seconds}'
        ALLOWED_ORIGIN: !Ref AllowedOrigin

Resources:
  # ====================================================================
  # Lambda — Generación de presigned URLs
  # ====================================================================
  PresignedUrlFunction:
    Type: AWS::Serverless::Function
    Properties:
      FunctionName: !Sub 'upload-presigned-url-${{Environment}}'
      CodeUri: presigned-function/
      Handler: lambda_function.lambda_handler
      Description: Genera presigned URLs para upload directo a S3
      Tracing: Active
      Policies:
        - Version: '2012-10-17'
          Statement:
            - Effect: Allow
              Action:
                - s3:PutObject
              Resource:
                Fn::Sub:
                  - '${{BucketArn}}/{UPLOAD_KEY_PREFIX}*'
                  - BucketArn: !ImportValue
                      Fn::Sub: '${{BucketStackName}}-BucketArn'
      Events:
        GetUploadUrl:
          Type: Api
          Properties:
            Path: /upload-url
            Method: GET
            RestApiId: !Ref PresignedApi

  # ====================================================================
  # API Gateway — /upload-url exige el authorizer (el ARN llega por parámetro)
  # ====================================================================
  PresignedApi:
    Type: AWS::Serverless::Api
    Properties:
      Name: !Sub 'upload-presigned-api-${{Environment}}'
      StageName: !Ref Environment
      TracingEnabled: true
      Auth:
        DefaultAuthorizer: UploadsAuthorizer
        # El navegador no envía Authorization en la petición OPTIONS previa (preflight).
        AddDefaultAuthorizerToCorsPreflight: false
        Authorizers:
          UploadsAuthorizer:
            FunctionArn: !Ref AuthorizerFunctionArn
            FunctionPayloadType: TOKEN
            Identity:
              Header: Authorization
      Cors:
        # La respuesta del preflight lleva un único valor fijo en Access-Control-Allow-Origin
        # (API Gateway no admite varios): con una lista en AllowedOrigin se usa el primer origen.
        AllowOrigin: !Join
          - ''
          - - "'"
            - !Select [0, !Split [',', !Ref AllowedOrigin]]
            - "'"
        AllowHeaders: "'Content-Type,Authorization'"
        AllowMethods: "'GET,OPTIONS'"

Outputs:
  PresignedUrlFunctionArn:
    Description: ARN de la Lambda de presigned URLs
    Value: !GetAtt PresignedUrlFunction.Arn
    Export:
      Name: !Sub '${{AWS::StackName}}-FunctionArn'

  ApiEndpoint:
    Description: URL del API Gateway
    Value: !Sub 'https://${{PresignedApi}}.execute-api.${{AWS::Region}}.amazonaws.com/${{Environment}}/upload-url'
    Export:
      Name: !Sub '${{AWS::StackName}}-ApiEndpoint'
"""
        return textwrap.dedent(template).strip()


# ---------------------------------------------------------------------------
# === LambdaCodeGenerator ===
# Responsabilidad: generar el código Python de la Lambda
# ---------------------------------------------------------------------------

_PRESIGNED_HANDLER_SOURCE = r'''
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
'''


class LambdaCodeGenerator:
    """
    Genera el código Python de la Lambda de URLs firmadas.
    """

    def generate_handler(self) -> str:
        """
        Retorna el código Python del handler de Lambda, con la advertencia de revisión profesional como
        primer comentario (partida en líneas de 96 caracteres como máximo).
        """
        warning = "".join(f"# {line}\n" for line in textwrap.wrap(PROFESSIONAL_REVIEW_WARNING, width=96))
        return warning + "\n" + textwrap.dedent(_PRESIGNED_HANDLER_SOURCE).strip() + "\n"

    def generate_requirements(self) -> str:
        """
        Retorna el contenido de requirements.txt.
        """
        return "boto3>=1.26.0\n"


# ---------------------------------------------------------------------------
# === Guías: texto común ===
# ---------------------------------------------------------------------------
# Las guías son plantillas de cadena sin formato (r"""): los `\` de bash y las llaves de JavaScript se escriben tal
# cual, y los marcadores @NOMBRE@ los sustituye `fill_template` en una sola pasada.
#
# Lenguaje unificado: la subida son «dos pasos» (pedir el POST firmado y subir el archivo a S3) y el registro del
# archivo en el backend se describe aparte. Las guías no llevan cifras de costo: remiten a
# STORAGE_STRATEGY_EVALUATION.md, que cita la fuente y la fecha de cada cifra. Región, cuenta y entorno de otros stacks
# nunca son valores fijos: los comandos usan marcadores `<...>`.

#: Nombres de los stacks que usan las guías y que `LambdaTemplateGenerator` espera (BucketStackName).
DEFAULT_BUCKET_STACK_NAME = "upload-s3-stack"
DEFAULT_LAMBDA_STACK_NAME = "upload-lambda-stack"

_PLACEHOLDER = re.compile(r"@([A-Z][A-Z_0-9]*)@")


def fill_template(template: str, values: Dict[str, str]) -> str:
    """Sustituye cada marcador @NOMBRE@ en una sola pasada: un valor sustituido no se vuelve a analizar."""
    return _PLACEHOLDER.sub(lambda match: values[match.group(1)], template)


def generation_date() -> str:
    """Fecha de generación (UTC, AAAA-MM-DD): la única marca de tiempo de la salida (D-16); sin hora."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def inline_text(value: Any) -> str:
    """Valor del manifiesto en una sola línea y sin acentos graves, de modo que no pueda cerrar un fragmento de código."""
    return " ".join(("" if value is None else str(value)).split()).replace("`", "'")


def warning_paragraphs(warnings: Optional[List[str]]) -> str:
    """Advertencias de la configuración (por ejemplo, el origen `*`) como párrafos propios, o "" si no hay ninguna."""
    return "".join(f"{warning}\n\n" for warning in (warnings or []))


# ---------------------------------------------------------------------------
# === MigrationGuideGenerator ===
# Responsabilidad: generar MIGRATION_GUIDE.md
# ---------------------------------------------------------------------------

_MIGRATION_GUIDE = r"""# Guía de Migración — Uploads a S3

Fecha de generación: @GENERATED_ON@

> @PROFESSIONAL_REVIEW_WARNING@
>
> @PROPRIETARY_DEPENDENCY_NOTE@

@WARNINGS@**⚠️ BREAKING CHANGE:** El flujo de upload de archivos cambia de 1 paso (`multipart/form-data` al backend) a dos pasos: pedir un POST firmado y subir el archivo directo a S3 con `multipart/form-data`. El registro del archivo en el backend se describe aparte (ver «Registro del archivo en el backend»).

Es un cambio de contrato: los clientes actuales dejan de funcionar hasta que se actualicen (ver «Procedimiento para actualizar el cliente»). Qué estrategia se generó y cuáles se descartaron, con sus límites, está en `STORAGE_STRATEGY_EVALUATION.md`.

---

## Endpoints afectados

Los siguientes endpoints del monolito requieren cambios en el cliente:

@ENDPOINTS@

---

## Flujo ANTES (monolito)

```javascript
// Un solo request con FormData
const formData = new FormData();
formData.append('archivo', file);

const response = await fetch('/api/transacciones/123/adjunto', {
  method: 'POST',
  body: formData,
  headers: {
    'Authorization': `Bearer ${token}`
  }
});

const result = await response.json();
console.log('Archivo subido:', result.url);
```

**Características:**
- ✅ Un solo request
- ❌ Consume bandwidth del backend
- ❌ Timeout en archivos grandes
- ❌ No hay progress tracking nativo

---

## Flujo DESPUÉS (serverless)

El endpoint de URLs firmadas es `GET <ApiEndpoint>?filename=...`, donde `ApiEndpoint` es la salida
del stack `@LAMBDA_STACK@` (termina en `/upload-url`). Exige el encabezado `Authorization` con el mismo token del
monolito: lo valida el authorizer del Skill 03, y sin token API Gateway responde 401 sin invocar la función.

```javascript
// Paso 1: Solicitar un POST firmado (con el token del usuario)
const response1 = await fetch(
  `${UPLOAD_API_ENDPOINT}?filename=${encodeURIComponent(file.name)}&content_type=${encodeURIComponent(file.type)}`,
  { headers: { 'Authorization': `Bearer ${token}` } }
);

if (!response1.ok) {
  throw new Error(`No se pudo obtener el POST firmado: ${response1.status}`);
}

const { upload_url, fields, file_key } = await response1.json();

// Paso 2: Upload directo a S3 (multipart/form-data; sin token, la política va firmada)
const formData = new FormData();
for (const [name, value] of Object.entries(fields)) {
  formData.append(name, value);
}
// S3 ignora todo lo que venga después del campo "file": debe ir al final.
formData.append('file', file);

const response2 = await fetch(upload_url, {
  method: 'POST',
  body: formData
});

if (response2.status !== 204) {
  throw new Error('Error al subir archivo a S3');
}
```

**Características:**
- ⚠️ Dos pasos hacia S3 (pedir el POST firmado y subir el archivo), más el registro aparte en el backend
- ✅ NO consume bandwidth del backend
- ✅ Sin timeouts (S3 maneja archivos grandes)
- ✅ S3 rechaza en el servidor los archivos que superan el tamaño máximo (`content-length-range` de la política firmada)
- ✅ Progress tracking con `xhr.upload.onprogress`
- ✅ Más escalable (S3 maneja millones de uploads concurrentes)

**Importante:** el campo `Content-Type` incluido en `fields` debe enviarse tal cual; la política lo fija.

### Registro del archivo en el backend

Subir el archivo a S3 no lo asocia a la transacción. Ese registro es una llamada aparte al backend, que ya no recibe el archivo sino sus datos:

```javascript
const response3 = await fetch('/api/transacciones/123/adjunto', {
  method: 'POST',
  body: JSON.stringify({
    file_key: file_key,
    filename: file.name,
    size: file.size,
    content_type: file.type
  }),
  headers: {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json'
  }
});

const result = await response3.json();
console.log('Archivo registrado en BD:', result);
```

---

## Implementación con Progress Tracking

```javascript
function uploadFileWithProgress(file, uploadUrl, fields, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();

    // Configurar evento de progreso
    xhr.upload.addEventListener('progress', (e) => {
      if (e.lengthComputable) {
        const percentComplete = (e.loaded / e.total) * 100;
        onProgress(percentComplete);
      }
    });

    // S3 responde 204 No Content cuando acepta el archivo
    xhr.addEventListener('load', () => {
      if (xhr.status === 204) {
        resolve();
      } else {
        reject(new Error(`Upload falló: ${xhr.status}`));
      }
    });

    // Configurar evento de error
    xhr.addEventListener('error', () => {
      reject(new Error('Error de red al subir archivo'));
    });

    const formData = new FormData();
    for (const [name, value] of Object.entries(fields)) {
      formData.append(name, value);
    }
    formData.append('file', file);

    // Enviar request
    xhr.open('POST', uploadUrl);
    xhr.send(formData);
  });
}

// Uso:
await uploadFileWithProgress(file, upload_url, fields, (progress) => {
  console.log(`Progreso: ${progress.toFixed(1)}%`);
  updateProgressBar(progress);
});
```

---

## Manejo de Errores

### Error 401 o 403 al pedir el POST firmado

```javascript
if (response1.status === 401 || response1.status === 403) {
  // 401: falta el encabezado Authorization. 403: el authorizer rechazó el token (inválido, vencido o revocado).
  // Autentica de nuevo y repite el Paso 1.
}
```

### Error 403 al subir a S3: política expirada o rechazada

```javascript
const response = await fetch(upload_url, { method: 'POST', body: formData });
if (response.status === 403) {
  // La política expiró (5 minutos) o el archivo no cumple sus condiciones.
  // Solicitar un POST firmado nuevo (volver al Paso 1).
}
```

### Error 400 de S3: archivo fuera de límites

S3 responde 400 (`EntityTooLarge` / `EntityTooSmall`) si el archivo pesa más del máximo o está vacío.

### Error de tamaño de archivo

```javascript
const MAX_FILE_SIZE_MB = @MAX_FILE_SIZE_MB@;

if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
  alert(`Archivo muy grande. Máximo: ${MAX_FILE_SIZE_MB} MB`);
  return;
}
```

### Error de extensión no permitida

```javascript
const ALLOWED_EXTENSIONS = @EXTENSIONS_JS@;
const extension = file.name.split('.').pop().toLowerCase();

if (!ALLOWED_EXTENSIONS.includes(extension)) {
  alert(`Extensión no permitida. Permitidas: ${ALLOWED_EXTENSIONS.join(', ')}`);
  return;
}
```

---

## Orígenes permitidos (CORS)

Un navegador solo puede pedir el POST firmado y subir a S3 desde los orígenes configurados: `--allowed-origins` del generador, que llega a las plantillas como los parámetros `AllowedOrigins` (bucket) y `AllowedOrigin` (función). Comprueba que el origen de tu aplicación está en esa lista antes de probar el cliente nuevo y no uses el comodín `*`. `DEPLOYMENT_GUIDE.md` explica cómo cambiarlos al desplegar, incluida la limitación de la petición previa (preflight) del API.

---

## Procedimiento para actualizar el cliente

1. Despliega la infraestructura según `DEPLOYMENT_GUIDE.md` (primero el bucket y después la función con `AuthorizerFunctionArn`) y guarda la salida `ApiEndpoint` como `UPLOAD_API_ENDPOINT`.
2. Reemplaza el `POST multipart/form-data` al backend por el Paso 1: pide el POST firmado con `GET UPLOAD_API_ENDPOINT?filename=...` y el encabezado `Authorization` con el token del usuario.
3. Sube el archivo directo a S3 (Paso 2): envía todos los campos de `fields` sin modificarlos, `file` al final, y espera HTTP 204.
4. Cambia el endpoint del backend para que reciba el JSON de «Registro del archivo en el backend» (`file_key`, `filename`, `size`, `content_type`) en lugar del archivo.
5. Valida en el cliente la extensión y el tamaño, y maneja los errores 401, 403 y 400 de S3.
6. Prueba con archivos pequeños (<1 MB) y grandes (>5 MB), con la política expirada y con la red caída.
7. Retira el flujo antiguo cuando todos los clientes hayan migrado.

---

## Migración Incremental

Si no puedes cambiar el cliente inmediatamente:

1. **Opción A: Mantener ambos flujos**
   - Nuevo endpoint: `GET <ApiEndpoint>` (POST firmado; ya termina en `/upload-url`)
   - Endpoint legacy: `POST /adjunto` (proxy a S3)
   - Migrar clientes gradualmente

2. **Opción B: Wrapper en el backend**
   - El backend recibe multipart/form-data
   - Internamente sube a S3 (sin filesystem)
   - ⚠️ Consume bandwidth y no aprovecha beneficios de S3

---

## Checklist de Migración

- [ ] Actualizar código del cliente para el flujo de dos pasos (POST firmado a S3) y el registro aparte
- [ ] Enviar el token en el Paso 1
- [ ] Implementar progress tracking (opcional)
- [ ] Añadir validación de extensión en el frontend
- [ ] Añadir validación de tamaño en el frontend
- [ ] Probar uploads con archivos pequeños (<1 MB)
- [ ] Probar uploads con archivos grandes (>5 MB)
- [ ] Probar manejo de errores (URL expirada, red caída)
- [ ] Actualizar documentación del API
- [ ] Notificar a equipos dependientes del cambio
- [ ] Configurar monitoreo de errores en S3 uploads

---

**Autor:** Luis Gerardo Sánchez Ordóñez"""


class MigrationGuideGenerator:
    """
    Genera guía de migración para el cliente (cambio de contrato).
    """

    def __init__(
        self,
        upload_endpoints: List[Dict[str, Any]],
        max_file_size_mb: int = DEFAULT_MAX_FILE_SIZE_MB,
        allowed_extensions: str = DEFAULT_ALLOWED_EXTENSIONS,
        generated_on: Optional[str] = None,
        warnings: Optional[List[str]] = None,
    ) -> None:
        self.upload_endpoints = upload_endpoints
        self.max_file_size_mb = max_file_size_mb
        self.allowed_extensions = parse_csv(allowed_extensions, lowercase=True, strip_dots=True)
        self.generated_on = generated_on or generation_date()
        self.warnings = list(warnings or [])

    def generate(self) -> str:
        """
        Retorna el contenido del MIGRATION_GUIDE.md.
        """
        endpoints_list = "\n".join(
            f"- `[{inline_text(ep['method'])}] {inline_text(ep['path'])}` (módulo: {inline_text(ep['module'])})"
            for ep in self.upload_endpoints
        )
        extensions_js = "[" + ", ".join(f"'{e}'" for e in self.allowed_extensions) + "]"

        return fill_template(_MIGRATION_GUIDE, {
            "GENERATED_ON": self.generated_on,
            "PROFESSIONAL_REVIEW_WARNING": PROFESSIONAL_REVIEW_WARNING,
            "PROPRIETARY_DEPENDENCY_NOTE": PROPRIETARY_DEPENDENCY_NOTE,
            "WARNINGS": warning_paragraphs(self.warnings),
            "ENDPOINTS": endpoints_list,
            "LAMBDA_STACK": DEFAULT_LAMBDA_STACK_NAME,
            "MAX_FILE_SIZE_MB": str(self.max_file_size_mb),
            "EXTENSIONS_JS": extensions_js,
        }).strip()


# ---------------------------------------------------------------------------
# === DeploymentGuideGenerator ===
# Responsabilidad: generar DEPLOYMENT_GUIDE.md
# ---------------------------------------------------------------------------

_DEPLOYMENT_GUIDE = r"""# Guía de Despliegue — Infraestructura de Uploads

Fecha de generación: @GENERATED_ON@

> @PROFESSIONAL_REVIEW_WARNING@
>
> @PROPRIETARY_DEPENDENCY_NOTE@

@WARNINGS@Esta guía detalla cómo desplegar la infraestructura de S3 + Lambda para uploads serverless. El orden importa: primero el bucket de S3 (Paso 1) y después la función de POST prefirmado (Paso 2), que recibe el parámetro `AuthorizerFunctionArn` del Skill 03.

Antes de desplegar, lee `STORAGE_STRATEGY_EVALUATION.md`: compara las estrategias de almacenamiento, indica la que se generó (el POST prefirmado a S3) y cuáles quedaron sin IaC. Esta guía no calcula costos: las cifras, con su fuente y su fecha, están en ese documento.

---

## Prerrequisitos

- AWS CLI configurado con credenciales válidas
- SAM CLI instalado: `pip install aws-sam-cli`
- El stack del authorizer del Skill 03 desplegado (`template-authorizer.yaml`): de él sale el ARN que recibe la función (Paso 2)
- Permisos IAM:
  - `s3:CreateBucket`, `s3:PutBucketPolicy`, `s3:PutBucketCors`
  - `lambda:CreateFunction`, `lambda:UpdateFunctionCode`
  - `apigateway:CreateRestApi`
  - `cloudformation:CreateStack`, `cloudformation:UpdateStack`, `cloudformation:DescribeStacks`

---

## Paso 1 — Desplegar S3 Bucket

```bash
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name @BUCKET_STACK@ \
  --parameter-overrides Environment=dev \
  --capabilities CAPABILITY_IAM
```

**Outputs esperados:**
- `BucketName`: `@BUCKET@-dev`
- `BucketArn`: `arn:aws:s3:::@BUCKET@-dev`

El nombre del bucket debe ser único en todo S3. Si no pasaste `--bucket-name`, el generador lo derivó de un hash del contenido del manifiesto sin el bloque `metadata` (el mismo contenido da el mismo nombre, aunque vuelvas a analizar el monolito); si ya existe, vuelve a generar con `--bucket-name <nombre>`.

**Verificación:**
```bash
# Verificar que el bucket existe
aws s3 ls | grep @BUCKET@

# Verificar CORS configurado
aws s3api get-bucket-cors --bucket @BUCKET@-dev
```

---

## Paso 2 — Desplegar Lambda de Presigned URLs

La función exige un authorizer en `/upload-url`. Su ARN llega por el parámetro `AuthorizerFunctionArn`, que no tiene valor por defecto: se toma de la salida `AuthorizerFunctionArn` del stack del authorizer del Skill 03 (`<ENTORNO>-authorizer`, el que despliega `template-authorizer.yaml`). Sin ese parámetro el despliegue falla.

```bash
# <ENTORNO> es el EnvironmentName que usaste al desplegar el Skill 03
AUTHORIZER_ARN=$(aws cloudformation describe-stacks \
  --stack-name "<ENTORNO>-authorizer" \
  --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \
  --output text)

# Construir y desplegar con SAM
sam build --template-file template-presigned-lambda.yaml
sam deploy \
  --stack-name @LAMBDA_STACK@ \
  --parameter-overrides \
      Environment=dev \
      BucketStackName=@BUCKET_STACK@ \
      AuthorizerFunctionArn=$AUTHORIZER_ARN \
  --capabilities CAPABILITY_IAM \
  --resolve-s3
```

**Outputs esperados:**
- `PresignedUrlFunctionArn`: ARN de la Lambda
- `ApiEndpoint`: URL del API Gateway

**Verificación:**
```bash
# Obtener URL del endpoint
API_URL=$(aws cloudformation describe-stacks \
  --stack-name @LAMBDA_STACK@ \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiEndpoint`].OutputValue' \
  --output text)

echo "API Endpoint: $API_URL"
```

El endpoint exige el encabezado `Authorization` con un token que acepte el authorizer (el JWT que emite el monolito):

```bash
export TOKEN=<TOKEN_JWT_DEL_MONOLITO>

# Sin token: API Gateway responde 401 y no invoca la función
curl -i "$API_URL?filename=test.pdf"

# Con token: devuelve el POST firmado
curl -H "Authorization: Bearer $TOKEN" "$API_URL?filename=test.pdf"
```

---

## Paso 3 — Probar Upload End-to-End

```bash
# 1. Solicitar un POST firmado (con el token)
RESPONSE=$(curl -s -H "Authorization: Bearer $TOKEN" "$API_URL?filename=test.pdf")
UPLOAD_URL=$(echo $RESPONSE | jq -r '.upload_url')
FILE_KEY=$(echo $RESPONSE | jq -r '.file_key')

echo "Upload URL: $UPLOAD_URL"
echo "File Key: $FILE_KEY"

# 2. Subir el archivo directo a S3 (sin token: la política firmada ya lo autoriza).
#    Cada campo de la política va como -F, y "file" va AL FINAL
FIELDS=$(echo $RESPONSE | jq -r '.fields | to_entries[] | "-F \(.key)=\(.value)"')
curl -X POST "$UPLOAD_URL" $FIELDS -F "file=@test.pdf;type=application/pdf"
# Esperado: HTTP 204 (sin cuerpo)

# 3. Verificar que el archivo está en S3
aws s3 ls s3://@BUCKET@-dev/$FILE_KEY

# 4. Comprobar que S3 rechaza un archivo demasiado grande (debe responder 400 EntityTooLarge)
head -c $(( @MAX_FILE_SIZE_MB@ * 1024 * 1024 + 1 )) /dev/zero > grande.pdf
curl -X POST "$UPLOAD_URL" $FIELDS -F "file=@grande.pdf;type=application/pdf"
```

---

## Paso 4 — Configurar CORS (orígenes permitidos) para tu Frontend

Los orígenes no se editan en las plantillas: llegan como parámetros. `AllowedOrigins` (en `template-s3.yaml`) es la lista de orígenes que pueden subir al bucket, separados por comas; `AllowedOrigin` (en `template-presigned-lambda.yaml`) es el origen, o la lista separada por comas, que puede llamar a `/upload-url`. Su valor por defecto es la lista de `--allowed-origins` del generador; sin esa opción son `https://localhost:3000` y `https://example.com` (localhost y un dominio reservado). Reemplázalos por el dominio real de tu aplicación al desplegar:

```bash
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name @BUCKET_STACK@ \
  --parameter-overrides Environment=dev AllowedOrigins=https://<DOMINIO_DE_TU_APP>,https://localhost:3000 \
  --capabilities CAPABILITY_IAM

sam build --template-file template-presigned-lambda.yaml
sam deploy \
  --stack-name @LAMBDA_STACK@ \
  --parameter-overrides \
      Environment=dev \
      BucketStackName=@BUCKET_STACK@ \
      AuthorizerFunctionArn=$AUTHORIZER_ARN \
      AllowedOrigin=https://<DOMINIO_DE_TU_APP>,https://localhost:3000 \
  --capabilities CAPABILITY_IAM \
  --resolve-s3
```

**Limitación del preflight:** API Gateway responde la petición previa (`OPTIONS`) con un único valor fijo en `Access-Control-Allow-Origin`, y SAM no admite una lista en `Cors.AllowOrigin`. `template-presigned-lambda.yaml` usa el primer origen de `AllowedOrigin`: con los valores por defecto, el preflight acepta `https://localhost:3000` y no `https://example.com`. La función, en cambio, valida contra la lista completa: con varios orígenes devuelve el `Origin` de la petición solo si está en la lista (más `Vary: Origin`) y, si no está, no emite `Access-Control-Allow-Origin`. Pon primero el origen real de tu aplicación.

**⚠️ Advertencia:** no uses el comodín `*` en `AllowedOrigins` ni en `AllowedOrigin`. Con `*`, el bucket y el API aceptarían peticiones de cualquier sitio web. El generador lo permite, pero avisa en la consola y en las dos guías cuando `--allowed-origins` lo incluye.

---

## Monitoreo y Logs

### CloudWatch Logs de Lambda

```bash
# Ver logs recientes
sam logs --stack-name @LAMBDA_STACK@ --tail

# Filtrar errores
sam logs --stack-name @LAMBDA_STACK@ --filter "ERROR"
```

### Métricas de S3

```bash
# Número de objetos en el bucket
aws cloudwatch get-metric-statistics \
  --namespace AWS/S3 \
  --metric-name NumberOfObjects \
  --dimensions Name=BucketName,Value=@BUCKET@-dev \
  --start-time 2024-01-01T00:00:00Z \
  --end-time 2024-01-02T00:00:00Z \
  --period 3600 \
  --statistics Sum
```

---

## Costos

Esta guía no suma costos. El modelo de cobro de cada estrategia evaluada y los enlaces oficiales de precios, con la fecha de consulta, están en `STORAGE_STRATEGY_EVALUATION.md`.

---

## Troubleshooting

### Error 401 o 403 al pedir el POST firmado

**Causa:** 401: la petición no lleva el encabezado `Authorization`. 403: el authorizer rechazó el token (inválido, vencido o revocado).

**Solución:** envía `Authorization: Bearer <token>` con un token que acepte el authorizer del Skill 03 (Paso 2).

### Error: "Access Denied" al subir a presigned URL

**Causa:** IAM policy de Lambda no permite `s3:PutObject` (la política firmada se ejecuta con los permisos de la Lambda). El permiso cubre solo el prefijo `uploads/`, que es el de las claves que firma la función.

**Solución:**
```bash
# Verificar policy de Lambda
aws iam get-role-policy \
  --role-name upload-lambda-stack-PresignedUrlFunctionRole-XXX \
  --policy-name S3AccessPolicy
```

### Error: "CORS policy: No 'Access-Control-Allow-Origin' header"

**Causa:** el origen de tu aplicación no está en `AllowedOrigins` (bucket) ni en `AllowedOrigin` (función), o es el segundo de la lista y el preflight del API solo acepta el primero.

**Solución:**
```bash
# Verificar CORS del bucket
aws s3api get-bucket-cors --bucket @BUCKET@-dev
```

Corrige los parámetros y vuelve a desplegar como en el Paso 4.

### Error: "AccessDenied" o "SignatureDoesNotMatch" al subir con el POST firmado

**Causa:** Cliente modificó los campos de la política, cambió el `Content-Type` o envió `file` antes que el resto de campos

**Solución:**
- Enviar TODOS los campos de `fields` sin modificarlos
- Agregar el campo `file` al final del formulario
- La política expira en 5 minutos: pide una nueva si ya pasó el tiempo

---

## Limpieza (Eliminar Recursos)

```bash
# Eliminar Lambda stack
sam delete --stack-name @LAMBDA_STACK@

# Vaciar bucket antes de eliminar
aws s3 rm s3://@BUCKET@-dev --recursive

# Eliminar S3 stack
aws cloudformation delete-stack --stack-name @BUCKET_STACK@
```

---

**Autor:** Luis Gerardo Sánchez Ordóñez"""


class DeploymentGuideGenerator:
    """
    Genera guía de despliegue completa.
    """

    def __init__(
        self,
        bucket_name: str,
        max_file_size_mb: int = DEFAULT_MAX_FILE_SIZE_MB,
        generated_on: Optional[str] = None,
        warnings: Optional[List[str]] = None,
    ) -> None:
        self.bucket_name = bucket_name
        self.max_file_size_mb = max_file_size_mb
        self.generated_on = generated_on or generation_date()
        self.warnings = list(warnings or [])

    def generate(self) -> str:
        """
        Retorna el contenido del DEPLOYMENT_GUIDE.md.
        """
        return fill_template(_DEPLOYMENT_GUIDE, {
            "GENERATED_ON": self.generated_on,
            "PROFESSIONAL_REVIEW_WARNING": PROFESSIONAL_REVIEW_WARNING,
            "PROPRIETARY_DEPENDENCY_NOTE": PROPRIETARY_DEPENDENCY_NOTE,
            "WARNINGS": warning_paragraphs(self.warnings),
            "BUCKET": self.bucket_name,
            "BUCKET_STACK": DEFAULT_BUCKET_STACK_NAME,
            "LAMBDA_STACK": DEFAULT_LAMBDA_STACK_NAME,
            "MAX_FILE_SIZE_MB": str(self.max_file_size_mb),
        }).strip()


# ---------------------------------------------------------------------------
# === OutputWriter ===
# Responsabilidad: escribir archivos generados en disco
# ---------------------------------------------------------------------------

class OutputWriter:
    """
    Escribe los templates y archivos generados en el directorio de salida.

    Todo archivo se escribe en UTF-8 sin BOM y con saltos de línea LF en cualquier sistema operativo
    (`newline="\\n"`), para que la salida sea la misma en Windows y en Linux (D-16, R27.1).
    """

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir

    def write_all(
        self,
        s3_template: str,
        lambda_template: str,
        lambda_handler: str,
        lambda_requirements: str,
        storage_evaluation: str,
        migration_guide: str,
        deployment_guide: str
    ) -> None:
        """
        Escribe todos los archivos generados en output_dir.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Templates CloudFormation
        self._write_file("template-s3.yaml", s3_template)
        self._write_file("template-presigned-lambda.yaml", lambda_template)

        # Código de Lambda
        lambda_dir = self.output_dir / "presigned-function"
        lambda_dir.mkdir(exist_ok=True)
        self._write_file("presigned-function/lambda_function.py", lambda_handler)
        self._write_file("presigned-function/requirements.txt", lambda_requirements)

        # Evaluación de estrategias de almacenamiento (R13)
        self._write_file(EVALUATION_FILENAME, storage_evaluation)

        # Guías de documentación
        self._write_file("MIGRATION_GUIDE.md", migration_guide)
        self._write_file("DEPLOYMENT_GUIDE.md", deployment_guide)

        print(f"\n✅ Archivos generados exitosamente en: {self.output_dir}")

    def _write_file(self, relative_path: str, content: str) -> None:
        """
        Escribe un archivo en output_dir/relative_path (UTF-8 sin BOM, saltos LF).
        """
        file_path = self.output_dir / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)

        with open(file_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)

        print(f"   📄 {relative_path}")


# ---------------------------------------------------------------------------
# === CLI ===
# ---------------------------------------------------------------------------

def default_bucket_name(manifest: Dict[str, Any]) -> str:
    """
    Nombre de bucket por defecto, determinista: `taller-uploads-` y los 8 primeros caracteres hexadecimales del
    SHA-256 del contenido del manifiesto SIN el bloque `metadata` (fecha de análisis, ruta del monolito, versión del
    analizador, etc.), serializado como JSON canónico con las claves ordenadas, así que ni el formato, ni el BOM, ni
    la ruta del archivo, ni el orden de las claves lo cambian. El mismo contenido da siempre el mismo nombre (R27.1):
    volver a analizar el mismo monolito con el Skill 01 (que solo cambia `metadata.analyzed_at`) y volver a desplegar
    actualiza el bucket existente en lugar de crear uno nuevo. No modifica el manifiesto que recibe. Con el sufijo de
    entorno cumple las reglas de nombres de S3: minúsculas, números y guiones, entre 3 y 63 caracteres
    (`taller-uploads-0123abcd-staging` tiene 31). Con `--bucket-name` se usa ese valor tal cual.
    """
    content = {key: value for key, value in manifest.items() if key != "metadata"}
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]
    return f"{DEFAULT_BUCKET_PREFIX}-{digest}"


def parse_args() -> argparse.Namespace:
    """
    Parsea argumentos de línea de comandos.
    """
    parser = argparse.ArgumentParser(
        description="Genera infraestructura serverless para uploads a S3 con presigned URLs.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""
        Ejemplos de uso:
          python generate_uploads.py --manifest migration-manifest.json
          python generate_uploads.py --manifest ../manifest.json --output ./output
          python generate_uploads.py --manifest manifest.json --bucket-name my-uploads
        """)
    )

    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="Ruta al migration-manifest.json (generado por Skill 01)"
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=Path(DEFAULT_OUTPUT_DIR),
        help=f"Directorio de salida (default: {DEFAULT_OUTPUT_DIR})"
    )

    # Sin valor por defecto aquí: main lo deriva del contenido del manifiesto sin `metadata` (default_bucket_name), no de un valor aleatorio.
    parser.add_argument(
        "--bucket-name",
        type=str,
        default=None,
        help=f"Nombre del S3 bucket, sin el sufijo de entorno (default: {DEFAULT_BUCKET_PREFIX}-<hash del manifiesto sin metadata>)"
    )

    parser.add_argument(
        "--max-file-size",
        type=int,
        default=DEFAULT_MAX_FILE_SIZE_MB,
        help=f"Tamaño máximo de archivo en MB (default: {DEFAULT_MAX_FILE_SIZE_MB})"
    )

    parser.add_argument(
        "--allowed-extensions",
        type=str,
        default=DEFAULT_ALLOWED_EXTENSIONS,
        help=f"Extensiones permitidas, separadas por coma (default: {DEFAULT_ALLOWED_EXTENSIONS})"
    )

    parser.add_argument(
        "--allowed-origins",
        type=str,
        default=DEFAULT_ALLOWED_ORIGINS,
        help=f"Orígenes permitidos para CORS, separados por coma (default: {DEFAULT_ALLOWED_ORIGINS})"
    )

    return parser.parse_args()


def main() -> int:
    """
    Punto de entrada principal del generador.
    """
    args = parse_args()

    print("=" * 70)
    print("Skill 04 — Migrador de Uploads")
    print(f"Versión: {SKILL_VERSION}")
    print("=" * 70)

    # Paso 1: Cargar manifest
    print(f"\n📄 Cargando manifest: {args.manifest}")
    try:
        loader = ManifestLoader(args.manifest)
        manifest = loader.load()
        upload_endpoints = loader.extract_upload_endpoints(manifest)
    except FileNotFoundError as e:
        print(f"\n{e}")
        return 1
    except ValueError as e:
        print(f"\n{e}")
        return 1

    if not upload_endpoints:
        print("\nℹ️  No hay subida de archivos a disco: el manifiesto no tiene endpoints con el")
        print("   anti-patrón AP-local-filesystem ni con una ruta de subida de archivos.")
        print("   Este Skill no es necesario para esta migración; no se escribió ningún archivo.")
        return 2

    print(f"\n✅ Detectados {len(upload_endpoints)} endpoint(s) con uploads:")
    for ep in upload_endpoints:
        marker = " [AP-local-filesystem]" if ep['has_antipattern'] else " [detección secundaria por ruta]"
        print(f"   • [{ep['method']}] {ep['path']}{marker}")

    # Paso 2: Validar opciones y generar templates
    print(f"\n🔧 Generando templates CloudFormation...")

    allowed_origins = parse_csv(args.allowed_origins)
    allowed_extensions = ",".join(parse_csv(args.allowed_extensions, lowercase=True, strip_dots=True))
    if not allowed_origins:
        print("\n❌ --allowed-origins no contiene ningún origen.")
        return 1
    if not allowed_extensions:
        print("\n❌ --allowed-extensions no contiene ninguna extensión.")
        return 1
    if args.max_file_size <= 0:
        print("\n❌ --max-file-size debe ser un número entero positivo de MB.")
        return 1
    if args.bucket_name is not None and not args.bucket_name.strip():
        print("\n❌ --bucket-name no puede estar vacío.")
        return 1

    bucket_name = args.bucket_name if args.bucket_name is not None else default_bucket_name(manifest)
    generated_on = generation_date()

    s3_gen = S3TemplateGenerator(bucket_name, allowed_origins)
    s3_template = s3_gen.generate()
    warnings = s3_gen.warnings()
    for warning in warnings:
        print(f"\n{warning}")

    lambda_gen = LambdaTemplateGenerator(
        bucket_stack_name=DEFAULT_BUCKET_STACK_NAME,
        max_file_size_mb=args.max_file_size,
        allowed_extensions=allowed_extensions,
        expiration_seconds=PRESIGNED_URL_EXPIRATION,
        allowed_origins=allowed_origins
    )
    lambda_template = lambda_gen.generate()

    # Paso 3: Generar código Lambda
    print(f"🐍 Generando código Lambda...")
    lambda_code_gen = LambdaCodeGenerator()
    lambda_handler = lambda_code_gen.generate_handler()
    lambda_requirements = lambda_code_gen.generate_requirements()

    # Paso 4: Evaluar las estrategias de almacenamiento (R13)
    print(f"⚖️  Evaluando estrategias de almacenamiento...")
    try:
        evaluator = StrategyEvaluator(upload_endpoints, args.max_file_size, allowed_extensions, manifest)
        storage_evaluation = evaluator.render(generated_on=generated_on)
    except ValueError as e:
        print(f"\n❌ {e}")
        return 1

    # Paso 5: Generar guías
    print(f"📖 Generando guías de migración y despliegue...")
    migration_gen = MigrationGuideGenerator(
        upload_endpoints, args.max_file_size, allowed_extensions, generated_on, warnings
    )
    migration_guide = migration_gen.generate()

    deployment_gen = DeploymentGuideGenerator(bucket_name, args.max_file_size, generated_on, warnings)
    deployment_guide = deployment_gen.generate()

    # Paso 6: Escribir archivos
    print(f"\n💾 Escribiendo archivos en: {args.output}")
    try:
        writer = OutputWriter(args.output)
        writer.write_all(
            s3_template=s3_template,
            lambda_template=lambda_template,
            lambda_handler=lambda_handler,
            lambda_requirements=lambda_requirements,
            storage_evaluation=storage_evaluation,
            migration_guide=migration_guide,
            deployment_guide=deployment_guide
        )
    except Exception as e:
        print(f"\n❌ Error al escribir archivos: {e}")
        return 3

    # Paso 7: Resumen final
    print("\n" + "=" * 70)
    print("✅ Generación completada exitosamente")
    print("=" * 70)
    print(f"\n📦 Infraestructura generada:")
    print(f"   • S3 bucket: {bucket_name}")
    print(f"   • Presigned POST expiration: {PRESIGNED_URL_EXPIRATION}s (5 minutos)")
    print(f"   • Max file size: {args.max_file_size} MB")
    print(f"   • Allowed extensions: {allowed_extensions}")
    print(f"\n⚠️  BREAKING CHANGE:")
    print(f"   El flujo de upload pasa de 1 request al backend (multipart/form-data) a dos pasos:")
    print(f"   pedir un POST firmado y subir el archivo directo a S3. El registro del archivo en el")
    print(f"   backend se describe aparte. Lee MIGRATION_GUIDE.md para detalles.\n")
    print(f"📚 Siguiente paso:")
    print(f"   1. Lee {args.output}/{EVALUATION_FILENAME} (estrategia recomendada y alternativas)")
    print(f"   2. Lee {args.output}/DEPLOYMENT_GUIDE.md y despliega: primero el bucket (S3) y luego")
    print(f"      la función, con el parámetro AuthorizerFunctionArn del Skill 03")
    print(f"   3. Actualiza el cliente según MIGRATION_GUIDE.md")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
