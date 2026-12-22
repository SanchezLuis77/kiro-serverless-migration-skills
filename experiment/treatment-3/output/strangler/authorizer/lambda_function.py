"""
Lambda Authorizer para API Gateway — Validación JWT + Blacklist

Valida tokens JWT Bearer y verifica si están en la blacklist de DynamoDB.
Retorna una IAM policy que permite o niega el acceso al API.

Modo de falla de la revocación (variable REVOCATION_FAIL_MODE, decisión P-12):
  open    (por defecto) si DynamoDB falla, un token con firma válida se permite y el
          fallo se registra. Prioriza la disponibilidad: un token revocado puede
          seguir aceptado mientras dure la falla.
  closed  si DynamoDB falla, el token se niega.
Un valor ausente, vacío o desconocido se trata como 'open'. La firma, el algoritmo
(solo HS256) y la expiración se validan SIEMPRE antes de consultar la tabla: un token
con firma inválida se niega en cualquier modo y no consulta DynamoDB.
"""
import os
import json
import logging
import hashlib
import jwt
import boto3
from botocore.config import Config
from typing import Dict, Any, Optional

# Configuración
JWT_SECRET = os.environ['JWT_SECRET_KEY']
BLACKLIST_TABLE = os.environ['BLACKLIST_TABLE_NAME']
LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')

# Logger
logger = logging.getLogger()
logger.setLevel(LOG_LEVEL)

# Cliente DynamoDB, creado una vez por contenedor (se reutiliza entre invocaciones; crear el
# cliente no abre ninguna conexión).
#
# Tiempos de espera cortos y reintentos acotados (P-12). Por defecto botocore espera hasta 60 s
# para conectar y 60 s para leer, y reintenta varias veces. Ante una caída de DynamoDB la función
# agotaría su Timeout antes de que salte la excepción, API Gateway respondería 500 y no se
# aplicaría REVOCATION_FAIL_MODE (ni `open` ni `closed`).
#
# Peor caso de UNA consulta get_item:
#   intentos * (connect_timeout + read_timeout) + esperas entre intentos
#   intentos = 1 + reintentos = 1 + 1 = 2
#   esperas  = antes del reintento n, hasta 2 ** (n - 1) s (modo 'standard'): n = 1 -> 1 s
#   peor caso = 2 * (1 + 1) + 1 = 5 s
# El Timeout de la función (template-authorizer.yaml) es 8 s: quedan 3 s para la resolución de
# DNS (connect_timeout no la cubre), el resto del handler y devolver la política open o closed.
# Se conserva un reintento para absorber un fallo transitorio (por ejemplo, una conexión reutilizada
# que se cerró mientras la función estaba congelada) sin llegar a aplicar el modo de falla.
# Si cambia algún valor hay que cambiar también el Timeout: la prueba lo comprueba.
DYNAMODB_CONNECT_TIMEOUT_SECONDS = 1
DYNAMODB_READ_TIMEOUT_SECONDS = 1
DYNAMODB_MAX_RETRIES = 1
dynamodb = boto3.resource(
    'dynamodb',
    config=Config(
        connect_timeout=DYNAMODB_CONNECT_TIMEOUT_SECONDS,
        read_timeout=DYNAMODB_READ_TIMEOUT_SECONDS,
        retries={'max_attempts': DYNAMODB_MAX_RETRIES, 'mode': 'standard'},
    ),
)
blacklist_table = dynamodb.Table(BLACKLIST_TABLE)

# Modo de falla de la revocación (P-12): 'open' por defecto. Un valor ausente, vacío o
# desconocido se comporta como 'open'.
FAIL_OPEN = 'open'
FAIL_CLOSED = 'closed'
_fail_mode_value = (os.environ.get('REVOCATION_FAIL_MODE') or '').strip().lower()
REVOCATION_FAIL_MODE = FAIL_CLOSED if _fail_mode_value == FAIL_CLOSED else FAIL_OPEN
if _fail_mode_value not in ('', FAIL_OPEN, FAIL_CLOSED):
    logger.warning('REVOCATION_FAIL_MODE no reconocido: se usa el modo por defecto %s', FAIL_OPEN)


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Handler principal del Authorizer.

    Input:
        {
          "type": "TOKEN",
          "authorizationToken": "Bearer <token>",
          "methodArn": "arn:aws:execute-api:..."
        }

    Output:
        {
          "principalId": "user-123",
          "policyDocument": { ... },
          "context": { "userId": "123", "userRole": "tecnico", ... }
        }
    """
    try:
        # Extraer token
        token = extract_token(event.get('authorizationToken', ''))
        if not token:
            logger.warning('Missing or invalid Authorization header')
            return deny_policy()

        # Decodificar y validar JWT (firma, algoritmo HS256 y expiración). Se hace ANTES de
        # consultar DynamoDB: un token inválido se niega en cualquier modo de falla.
        payload = decode_jwt(token)
        if not payload:
            logger.warning('Invalid JWT token')
            return deny_policy()

        # Recurso del Allow: toda la etapa del API (D-14). Si el methodArn no tiene la
        # forma esperada no se puede derivar y se niega.
        resource = allow_resource(event.get('methodArn'))
        if resource is None:
            logger.warning('methodArn con forma inesperada: se niega el acceso')
            return deny_policy()

        # Verificar blacklist (si DynamoDB falla se aplica REVOCATION_FAIL_MODE)
        jti = payload.get('jti')
        if is_token_revoked(jti):
            logger.info(f'Token jti_sha256={token_fingerprint(jti)} denegado por la lista de revocación')
            return deny_policy()

        # Token válido → Allow
        user_id = str(payload.get('sub', 'unknown'))
        logger.info(f'Token válido para user_id={user_id}')

        return generate_policy(
            principal_id=user_id,
            effect='Allow',
            resource=resource,
            context={
                'userId': user_id,
                'userEmail': payload.get('email', ''),
                'userRole': payload.get('rol', 'tecnico'),
            }
        )

    except Exception as e:
        logger.error(f'Authorizer error: {e}', exc_info=True)
        return deny_policy()


def extract_token(auth_header: str) -> str:
    """
    Extrae el token de 'Authorization: Bearer <token>'.
    """
    if not auth_header or not auth_header.startswith('Bearer '):
        return ''
    return auth_header[7:].strip()


def decode_jwt(token: str) -> Dict[str, Any]:
    """
    Decodifica y valida el JWT token.
    Retorna el payload si es válido, None si no lo es.
    """
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=['HS256'],
            options={'verify_exp': True}
        )
        return payload
    except jwt.ExpiredSignatureError:
        logger.warning('JWT token expired')
        return None
    except jwt.InvalidTokenError as e:
        logger.warning(f'Invalid JWT: {e}')
        return None


def token_fingerprint(jti: Any) -> str:
    """
    Identificador seguro del token para los registros: los 8 primeros caracteres del
    SHA-256 del jti. Nunca se registra el token completo ni el secreto.
    """
    return hashlib.sha256(str(jti).encode('utf-8')).hexdigest()[:8]


def describe_error(exc: Exception) -> str:
    """
    Tipo del error para los registros: la clase de la excepción y, en un error de AWS
    (ClientError), su código. No incluye el mensaje de la excepción.
    """
    name = type(exc).__name__
    response = getattr(exc, 'response', None)
    error = response.get('Error') if isinstance(response, dict) else None
    code = error.get('Code') if isinstance(error, dict) else None
    return f'{name}/{code}' if code else name


def is_token_revoked(jti: str) -> bool:
    """
    Verifica si el token está en la blacklist de DynamoDB.

    Si la consulta falla se aplica REVOCATION_FAIL_MODE (P-12):
      open    (por defecto) retorna False: el token, que ya tiene firma válida, no se
              trata como revocado y se permite. Riesgo: un token revocado sigue
              aceptado mientras DynamoDB falle.
      closed  retorna True: el token se niega.
    En ambos modos el fallo se registra con nivel ERROR (hash del jti y tipo de error).
    Cuenta como fallo cualquier excepción de la consulta, también el tiempo de espera agotado
    de botocore (ReadTimeoutError, ConnectTimeoutError) y EndpointConnectionError.
    """
    if not jti:
        return False

    try:
        response = blacklist_table.get_item(Key={'token_jti': jti})
        return 'Item' in response
    except Exception as exc:
        closed = REVOCATION_FAIL_MODE == FAIL_CLOSED
        logger.error(
            'No se pudo consultar la lista de revocación: jti_sha256=%s error=%s modo=%s acción=%s',
            token_fingerprint(jti), describe_error(exc), REVOCATION_FAIL_MODE,
            'negar' if closed else 'permitir')
        return closed


def allow_resource(method_arn: Optional[str]) -> Optional[str]:
    """
    Recurso de la política Allow: todas las rutas de la etapa del API (D-14).

    Reduce arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/<MÉTODO>/<ruta> a
    arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/*/* (conserva partición, región,
    cuenta, API y etapa; sustituye método y ruta por comodines).

    Motivo: con la caché del authorizer activa (AuthorizerResultTtlInSeconds mayor que 0),
    API Gateway guarda la política de la primera petición con un token y la reutiliza en
    las siguientes peticiones con ese mismo token. Una política limitada a la ruta de la
    primera petición negaría el resto de rutas. El authorizer decide por token y no por
    ruta (que un endpoint sea público o exija token lo decide la plantilla del API), así
    que la política amplia deja la decisión efectiva igual con y sin caché. El Deny
    conserva Resource '*'.

    Retorna None si el ARN no tiene la forma esperada: el llamador responde Deny.
    """
    if not isinstance(method_arn, str):
        return None
    parts = method_arn.split(':', 5)
    if len(parts) != 6 or parts[0] != 'arn' or parts[2] != 'execute-api':
        return None
    partition, region, account, resource = parts[1], parts[3], parts[4], parts[5]
    segments = resource.split('/')
    if len(segments) < 3 or not segments[2]:
        return None
    api_id, stage = segments[0], segments[1]
    # Ningún componente puede estar vacío ni llevar comodines: un valor inesperado del
    # evento no debe ampliar el Allow.
    for part in (partition, region, account, api_id, stage):
        if not part or '*' in part or '?' in part:
            return None
    return f'arn:{partition}:execute-api:{region}:{account}:{api_id}/{stage}/*/*'


def deny_policy() -> Dict[str, Any]:
    """
    Política Deny. Su Resource es siempre '*': no depende del methodArn.
    """
    return generate_policy('unknown', 'Deny', '*')


def generate_policy(principal_id: str, effect: str, resource: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    Genera una IAM policy para API Gateway.
    """
    policy = {
        'principalId': principal_id,
        'policyDocument': {
            'Version': '2012-10-17',
            'Statement': [{
                'Action': 'execute-api:Invoke',
                'Effect': effect,
                'Resource': resource if effect == 'Allow' else '*'
            }]
        }
    }

    if context and effect == 'Allow':
        policy['context'] = context

    return policy
