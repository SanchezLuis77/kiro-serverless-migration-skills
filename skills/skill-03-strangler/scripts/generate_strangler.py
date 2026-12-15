"""
generate_strangler.py — Skill 03: Orquestador Strangler Fig

Genera la infraestructura de coexistencia entre el monolito Flask y las funciones Lambda de los módulos
que se migran, fase por fase (patrón Strangler Fig con API Gateway como capa de intercepción). Salida
(todas las rutas bajo --output):
  - template-api-gateway.yaml   API Gateway de la fase 0: todo al monolito; los endpoints públicos del
                                manifiesto no exigen token y el resto pasa por el authorizer
  - phases/template-api-phase-<k>.yaml
                                API de la fase k (k = 1..N, N = módulos de migration_sequence), con las
                                funciones Lambda de los k primeros módulos migrados
  - rollback/template-api-phase-<k>-without-<modulo>.yaml
                                la fase k con ese módulo devuelto al monolito (uno por cada par fase y
                                módulo migrado en ella)
  - compute/template-fargate.yaml, compute/template-app-runner.yaml
                                solo si el manifiesto tiene endpoints con ese destino de cómputo
  - template-authorizer.yaml    Lambda Authorizer JWT y tabla DynamoDB de revocación de tokens
  - authorizer/                 código del authorizer (lambda_function.py y requirements.txt)
  - routing-rules.json          destino de cada endpoint en cada fase (versión 1.1.0)
  - DEPLOYMENT_GUIDE.md         guía de despliegue, de avance de fase y de rollback
Consume el migration-manifest.json del Skill 01 y se despliega después de las plantillas del Skill 02.

Principios de diseño:
  - Sin dependencias externas: usa exclusivamente módulos de la biblioteca estándar de Python 3.9+
    (json, sys, pathlib, argparse, typing, textwrap, dataclasses, datetime)
  - La lógica por fase vive en módulos hermanos del propio Skill (D-3): phase_builder.py (API por fase y
    rollback) y compute_templates.py (Fargate y App Runner); este script los importa por su propia ruta
  - Plantillas AWS SAM (Transform: AWS::Serverless-2016-10-31) como cadenas de texto (no requiere PyYAML)
  - Salida determinista: mismo manifiesto y mismas opciones dan los mismos archivos, salvo la línea de la
    guía que empieza por "Fecha de generación:" (D-16). Los archivos se escriben en UTF-8 sin BOM y con
    saltos de línea LF en cualquier sistema operativo
  - Ningún secreto se escribe en los archivos: --jwt-secret está obsoleto y se ignora; la clave JWT llega
    por SSM Parameter Store (ver DEPLOYMENT_GUIDE.md)
  - No abre conexiones ni llama a AWS: solo lee el manifiesto y escribe archivos

Uso:
    python generate_strangler.py --manifest <ruta_manifest>
    python generate_strangler.py --manifest <ruta> --output <dir> --api-stage dev --monolith-url http://10.0.5.12:5000
    python generate_strangler.py --manifest <ruta> --uploads-integration uploads

Opciones validadas antes de leer o escribir nada:
    --api-stage            debe cumplir ^[A-Za-z0-9_-]{1,128}$ (regla de API Gateway para el nombre de etapa)
    --monolith-url         URL http o https con host, puerto opcional (1 a 65535) y ruta opcional, sin
                           comillas, espacios ni caracteres de control
    --uploads-integration  module (por defecto: el endpoint de adjuntos va a la función de su módulo) o
                           uploads (va a la función del Skill 04, parámetro UploadsFunctionArn)

Códigos de salida:
    0 — Generación exitosa; infraestructura lista para revisar y desplegar
    1 — El archivo manifest no existe
    2 — El manifest no se puede leer o no es válido (JSON inválido, faltan claves o sus rutas no se pueden expresar como recursos de API Gateway)
    4 — Valor inválido de --api-stage, --monolith-url o --uploads-integration (no se escribe ningún archivo)

Proyecto: Trabajo de Grado — Maestría en Ingeniería de Software
          Pontificia Universidad Javeriana Cali
Autor:    Luis Gerardo Sánchez Ordóñez
Director: Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
"""

import json
import re
import sys
import argparse
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Any, Optional, Sequence, Tuple
from datetime import datetime, timezone

# Módulos hermanos del propio Skill (C03.2 a C03.5): se importan desde la carpeta de este script para que el
# Skill funcione copiado solo a .kiro/skills/skill-03-strangler/.
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from phase_builder import (  # noqa: E402
    CATCH_ALL_ROUTE, DEFAULT_API_STAGE, DEFAULT_MONOLITH_URL, ROLLBACK_DIR, UPLOADS_FUNCTION, UPLOADS_MODULE,
    PhaseApiBuilder, PhaseApiOptions, RollbackBuilder, endpoint_routes, migration_order, phase_module_sets,
)
from compute_templates import COMPUTE_TEMPLATE_FILES, ComputeTemplateBuilder  # noqa: E402

# Los Skills imprimen emojis. Con la codificación por defecto de una consola de Windows
# (cp1252) o de una tubería, print() lanzaría UnicodeEncodeError y abortaría la generación.
# errors="replace" garantiza que la salida nunca detenga el Skill.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

# ---------------------------------------------------------------------------
# Constantes globales
# ---------------------------------------------------------------------------

SKILL_VERSION = "1.1.0"
DEFAULT_OUTPUT_DIR = "serverless-output/strangler"

# Advertencia de revisión profesional (R28.4) y nota de dependencia de servicios propietarios
# (R28.5), D-2 y D-18. Es una copia del bloque común que llevan los scripts de los Skills: cada
# Skill es independiente (no importa código de otro Skill ni de las pruebas) y los textos son
# los de `skills/_test_support/policy.py`. La advertencia va como primer comentario de cada
# plantilla YAML, en el campo `_warning` de routing-rules.json y en la guía, que lleva además la nota.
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

#: Versión del formato de routing-rules.json: 1.1.0 es aditiva respecto de 1.0.0 (conserva todos sus campos).
ROUTING_RULES_VERSION = "1.1.0"

#: Encabezado de template-authorizer.yaml: la advertencia de revisión profesional va como primer comentario (R28.4).
_AUTHORIZER_TEMPLATE_HEADER = (
    f"# {PROFESSIONAL_REVIEW_WARNING}\n"
    "#\n"
    "# Skill 03 (Strangler Fig): Lambda Authorizer JWT y tabla DynamoDB de revocación de tokens. Se despliega antes que las\n"
    "# plantillas del API, que importan su ARN. El código de la función está en ./authorizer/ (ver DEPLOYMENT_GUIDE.md).\n"
)

# ---------------------------------------------------------------------------
# === ManifestLoader ===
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
        """
        if not self.manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found: {self.manifest_path}")

        try:
            with open(self.manifest_path, 'r', encoding='utf-8-sig') as f:
                manifest = json.load(f)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in manifest: {exc}")

        # Validar estructura mínima
        required_keys = ["metadata", "summary", "modules", "migration_sequence"]
        missing = [k for k in required_keys if k not in manifest]
        if missing:
            raise ValueError(f"Manifest missing required keys: {missing}")

        return manifest


# ---------------------------------------------------------------------------
# === RoutingRulesGenerator ===
# ---------------------------------------------------------------------------

class RoutingRulesGenerator:
    """
    Genera routing-rules.json (versión 1.1.0) con todas las fases de migración.

    1.1.0 es ADITIVA respecto de 1.0.0: conserva todos los campos que ya existían (`version`, `total_phases`,
    `current_phase`, `phases` y, por fase, `phase`, `name`, `description`, `prerequisites` y `routes`) y añade
    `_warning` (advertencia de revisión profesional) y `uploads_integration` en la raíz y, por fase,
    `migrated_modules`, `endpoint_routes` y `catch_all`:

      - `routes` sigue siendo la lista por prefijo de 1.0.0 (`<url_prefix>/{proxy+}` hacia `lambda:<modulo>` por
        cada módulo migrado que tenga al menos un endpoint `lambda`, y el catch-all al monolito al final).
        Es una vista gruesa: no distingue los endpoints de un módulo migrado que siguen en el monolito.
      - `endpoint_routes` es la tabla de destinos y la que manda: una entrada por endpoint del manifiesto en cada
        fase, con `endpoint_id`, `module`, `method`, `path`, `target` (`monolith`, `lambda:<modulo>` o
        `lambda:uploads`), `integration_type`, `authorization` (`NONE` si y solo si `auth_required` es falso) y
        `deferred_target` (`null`, `fargate` o `app_runner`). La plantilla de la fase se construye con la misma
        tabla (`phase_builder.endpoint_routes`), de modo que el archivo y la plantilla no pueden discrepar (R10.3).
      - `catch_all` es la ruta `ANY /{proxy+}` hacia el monolito con authorizer para lo que el manifiesto no lista.

    La fase k es la k-ésima entrada de `migration_sequence` cuyo módulo existe en el manifiesto, igual que
    `phase_builder.migration_order`: la numeración de las fases coincide con la de las plantillas de `phases/`.
    """

    def __init__(self, manifest: Dict[str, Any], uploads_integration: str = UPLOADS_MODULE) -> None:
        self.manifest = manifest
        self.uploads_integration = uploads_integration
        self.modules = {m["name"]: m for m in manifest.get("modules", [])}
        self.migration_sequence = [
            step for step in manifest.get("migration_sequence", []) if step.get("module") in self.modules
        ]

    def _lambda_prefix_routes(self, migrated: List[str]) -> List[Dict[str, Any]]:
        """Rutas por prefijo de los módulos migrados que tienen función (al menos un endpoint `lambda`)."""
        routes = []
        for name in migrated:
            module = self.modules[name]
            if any(endpoint.get("compute_target", "lambda") == "lambda" for endpoint in module.get("endpoints", [])):
                url_prefix = module.get("url_prefix", f"/api/{name}")
                routes.append({
                    "path": f"{url_prefix}/{{proxy+}}",
                    "method": "ANY",
                    "target": f"lambda:{name}",
                    "integration_type": "AWS_PROXY"
                })
        return routes

    def generate(self) -> Dict[str, Any]:
        """
        Genera el archivo routing-rules.json con todas las fases de migración.
        """
        phases = []

        # Fase 0: Baseline — todo al monolito
        phases.append({
            "phase": 0,
            "name": "baseline",
            "description": "Todo al monolito — sin migración aún",
            "routes": [
                {
                    "path": "/{proxy+}",
                    "method": "ANY",
                    "target": "monolith",
                    "integration_type": "HTTP_PROXY"
                }
            ],
            "migrated_modules": [],
            "endpoint_routes": endpoint_routes(self.manifest, [], self.uploads_integration),
            "catch_all": dict(CATCH_ALL_ROUTE),
        })

        # Fases 1-N: Migración incremental por módulo
        migrated_modules: List[str] = []
        for i, phase_info in enumerate(self.migration_sequence, start=1):
            module_name = phase_info["module"]
            migrated_modules.append(module_name)

            # Rutas para módulos YA migrados (Lambdas) y catch-all para el resto (monolito)
            routes = self._lambda_prefix_routes(migrated_modules)
            routes.append({
                "path": "/{proxy+}",
                "method": "ANY",
                "target": "monolith",
                "integration_type": "HTTP_PROXY"
            })

            phases.append({
                "phase": i,
                "name": module_name,
                "description": phase_info.get("justification", f"Migrar módulo {module_name} a Lambda"),
                "prerequisites": phase_info.get("prerequisites", []),
                "routes": routes,
                "migrated_modules": list(migrated_modules),
                "endpoint_routes": endpoint_routes(self.manifest, migrated_modules, self.uploads_integration),
                "catch_all": dict(CATCH_ALL_ROUTE),
            })

        return {
            "_warning": PROFESSIONAL_REVIEW_WARNING,
            "version": ROUTING_RULES_VERSION,
            "total_phases": len(phases),
            "current_phase": 0,
            "uploads_integration": self.uploads_integration,
            "phases": phases
        }


# ---------------------------------------------------------------------------
# === AuthorizerTemplateGenerator ===
# ---------------------------------------------------------------------------

class AuthorizerTemplateGenerator:
    """
    Genera el template CloudFormation para Lambda Authorizer.
    """

    @staticmethod
    def generate() -> str:
        """
        Genera el template YAML para Lambda Authorizer.
        """
        return _AUTHORIZER_TEMPLATE_HEADER + textwrap.dedent("""\
        AWSTemplateFormatVersion: '2010-09-09'
        Transform: AWS::Serverless-2016-10-31
        Description: 'Lambda Authorizer para validación JWT - Skill 03'
        
        Parameters:
          EnvironmentName:
            Type: String
            Default: 'taller'
            Description: 'Nombre del ambiente'
          
          JWTSecretKey:
            Type: String
            NoEcho: true
            Description: 'JWT secret key (mismo que el monolito Flask)'

          RevocationFailMode:
            Type: String
            Default: 'open'
            AllowedValues:
              - 'open'
              - 'closed'
            Description: 'Modo de falla de la consulta de revocación en DynamoDB. open (por defecto): si DynamoDB falla, un token con firma válida se permite y el fallo se registra (prioriza la disponibilidad: un token revocado sigue aceptado mientras dure la falla). closed: si DynamoDB falla, el token se niega.'

          LogRetentionDays:
            Type: Number
            Default: 7
            AllowedValues: [1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653]
            Description: 'Días de retención de los registros del authorizer en CloudWatch Logs'
        
        Globals:
          Function:
            Runtime: python3.11
            # 8 s = peor caso de una consulta a DynamoDB (5 s) + 3 s de margen. La aritmética está en el
            # comentario «Cliente DynamoDB» de authorizer/lambda_function.py y la comprueba una prueba.
            Timeout: 8
            MemorySize: 256
            Architectures:
              - x86_64
        
        Resources:
          # Lambda Authorizer Function
          AuthorizerFunction:
            Type: AWS::Serverless::Function
            Properties:
              FunctionName: !Sub '${EnvironmentName}-jwt-authorizer'
              Description: 'Valida tokens JWT y verifica blacklist en DynamoDB'
              CodeUri: ./authorizer/
              Handler: lambda_function.lambda_handler
              Tracing: Active
              Environment:
                Variables:
                  JWT_SECRET_KEY: !Ref JWTSecretKey
                  BLACKLIST_TABLE_NAME: !Ref TokenBlacklistTable
                  REVOCATION_FAIL_MODE: !Ref RevocationFailMode
                  LOG_LEVEL: INFO
              # Mínimo privilegio (R28.3): el handler solo llama a GetItem sobre esta tabla.
              # SAM añade por su cuenta la política administrada de ejecución básica de Lambda
              # (escritura de registros) y, con Tracing: Active, la de escritura de X-Ray.
              Policies:
                - Version: '2012-10-17'
                  Statement:
                    - Sid: ReadRevocationTable
                      Effect: Allow
                      Action:
                        - dynamodb:GetItem
                      Resource: !GetAtt TokenBlacklistTable.Arn
              Tags:
                ManagedBy: 'Skill-03-Strangler'
          
          # DynamoDB Table para token blacklist
          TokenBlacklistTable:
            Type: AWS::DynamoDB::Table
            Properties:
              TableName: !Sub '${EnvironmentName}-token-blacklist'
              BillingMode: PAY_PER_REQUEST
              AttributeDefinitions:
                - AttributeName: token_jti
                  AttributeType: S
              KeySchema:
                - AttributeName: token_jti
                  KeyType: HASH
              TimeToLiveSpecification:
                AttributeName: expires_at
                Enabled: true
              Tags:
                - Key: Name
                  Value: !Sub '${EnvironmentName}-token-blacklist'
                - Key: ManagedBy
                  Value: 'Skill-03-Strangler'
          
          # CloudWatch Logs
          AuthorizerLogGroup:
            Type: AWS::Logs::LogGroup
            Properties:
              LogGroupName: !Sub '/aws/lambda/${AuthorizerFunction}'
              RetentionInDays: !Ref LogRetentionDays
        
        Outputs:
          AuthorizerFunctionArn:
            Description: 'ARN de la Lambda Authorizer'
            Value: !GetAtt AuthorizerFunction.Arn
            Export:
              Name: !Sub '${EnvironmentName}-AuthorizerFunctionArn'
          
          TokenBlacklistTableName:
            Description: 'Nombre de la tabla DynamoDB para blacklist'
            Value: !Ref TokenBlacklistTable
            Export:
              Name: !Sub '${EnvironmentName}-TokenBlacklistTableName'
          
          TokenBlacklistTableArn:
            Description: 'ARN de la tabla DynamoDB'
            Value: !GetAtt TokenBlacklistTable.Arn
            Export:
              Name: !Sub '${EnvironmentName}-TokenBlacklistTableArn'
        """)


# ---------------------------------------------------------------------------
# === AuthorizerCodeGenerator ===
# ---------------------------------------------------------------------------

class AuthorizerCodeGenerator:
    """
    Genera el código Python de la Lambda Authorizer.
    """

    @staticmethod
    def generate_handler() -> str:
        """
        Genera lambda_function.py — handler principal.
        """
        return textwrap.dedent("""\
        \"\"\"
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
        \"\"\"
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
            \"\"\"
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
            \"\"\"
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
            \"\"\"
            Extrae el token de 'Authorization: Bearer <token>'.
            \"\"\"
            if not auth_header or not auth_header.startswith('Bearer '):
                return ''
            return auth_header[7:].strip()


        def decode_jwt(token: str) -> Dict[str, Any]:
            \"\"\"
            Decodifica y valida el JWT token.
            Retorna el payload si es válido, None si no lo es.
            \"\"\"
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
            \"\"\"
            Identificador seguro del token para los registros: los 8 primeros caracteres del
            SHA-256 del jti. Nunca se registra el token completo ni el secreto.
            \"\"\"
            return hashlib.sha256(str(jti).encode('utf-8')).hexdigest()[:8]


        def describe_error(exc: Exception) -> str:
            \"\"\"
            Tipo del error para los registros: la clase de la excepción y, en un error de AWS
            (ClientError), su código. No incluye el mensaje de la excepción.
            \"\"\"
            name = type(exc).__name__
            response = getattr(exc, 'response', None)
            error = response.get('Error') if isinstance(response, dict) else None
            code = error.get('Code') if isinstance(error, dict) else None
            return f'{name}/{code}' if code else name


        def is_token_revoked(jti: str) -> bool:
            \"\"\"
            Verifica si el token está en la blacklist de DynamoDB.

            Si la consulta falla se aplica REVOCATION_FAIL_MODE (P-12):
              open    (por defecto) retorna False: el token, que ya tiene firma válida, no se
                      trata como revocado y se permite. Riesgo: un token revocado sigue
                      aceptado mientras DynamoDB falle.
              closed  retorna True: el token se niega.
            En ambos modos el fallo se registra con nivel ERROR (hash del jti y tipo de error).
            Cuenta como fallo cualquier excepción de la consulta, también el tiempo de espera agotado
            de botocore (ReadTimeoutError, ConnectTimeoutError) y EndpointConnectionError.
            \"\"\"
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
            \"\"\"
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
            \"\"\"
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
            \"\"\"
            Política Deny. Su Resource es siempre '*': no depende del methodArn.
            \"\"\"
            return generate_policy('unknown', 'Deny', '*')


        def generate_policy(principal_id: str, effect: str, resource: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
            \"\"\"
            Genera una IAM policy para API Gateway.
            \"\"\"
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
        """)

    @staticmethod
    def generate_requirements() -> str:
        """
        Genera requirements.txt para la Lambda.
        """
        return textwrap.dedent("""\
        PyJWT==2.8.0
        boto3==1.34.0
        """)


# ---------------------------------------------------------------------------
# === Plan de generación ===
# ---------------------------------------------------------------------------

#: Salida del Skill: carpetas que `main` crea solo si tienen archivos.
PHASES_DIR = "phases"


@dataclass
class GenerationPlan:
    """
    Todo lo que `main` escribe, construido en memoria antes de crear ninguna carpeta: un manifiesto que el
    Skill no puede convertir en plantillas se rechaza (código 2) sin dejar archivos a medias.
    """
    files: Dict[str, str]                                   # ruta relativa (con `/`) -> contenido, en orden de escritura
    routing_rules: Dict[str, Any]
    phase_files: List[str] = field(default_factory=list)    # phases/template-api-phase-<k>.yaml
    rollback_files: List[str] = field(default_factory=list)
    compute_files: List[str] = field(default_factory=list)
    omitted_notice: str = ""                                # R12.3: aviso si no hay endpoints fargate ni app_runner


_CONTROL_CHARS = "".join(chr(code) for code in list(range(0, 32)) + [127])


def _comment_line(text: Any) -> str:
    """Texto de una sola línea apto para un comentario YAML (los valores del manifiesto son datos)."""
    return "".join(" " if char in _CONTROL_CHARS else char for char in str(text))


def _phase_comment(k: int, total: int, order: Sequence[str]) -> Tuple[str, ...]:
    """Líneas de comentario del encabezado de la plantilla de la fase k: la fase solo puede viajar en comentarios (D-5)."""
    if k == 0:
        return (
            f"Fase 0 de {total}: todas las rutas van al monolito; los endpoints públicos del manifiesto (por ejemplo el login)",
            "no exigen token y el resto pasa por el authorizer.",
        )
    return (
        f"Fase {k} de {total}: migra el módulo {_comment_line(order[k - 1])} a Lambda (viene de la fase {k - 1}).",
        "Se despliega sobre el mismo stack que la fase anterior.",
    )


def build_plan(manifest: Dict[str, Any], options: PhaseApiOptions) -> GenerationPlan:
    """
    Construye en memoria todos los archivos de la salida. Lanza `ValueError`, `KeyError` o `TypeError` si el manifiesto no
    se puede expresar como plantillas (una ruta con un segmento que API Gateway no admite, el nombre de un módulo que
    no sirve como parte del nombre de archivo de rollback, un endpoint sin sus campos).
    """
    builder = PhaseApiBuilder(manifest, options)
    rollbacks = RollbackBuilder(manifest, options)
    sets = phase_module_sets(manifest)
    order = migration_order(manifest)
    total = len(order)

    files: Dict[str, str] = {}
    plan = GenerationPlan(files=files, routing_rules={})

    # 1. API de la fase 0 (la plantilla de siempre) y authorizer
    files["template-api-gateway.yaml"] = builder.render(sets[0], _phase_comment(0, total, order))
    files["template-authorizer.yaml"] = AuthorizerTemplateGenerator.generate()
    files["authorizer/lambda_function.py"] = AuthorizerCodeGenerator.generate_handler()
    files["authorizer/requirements.txt"] = AuthorizerCodeGenerator.generate_requirements()

    # 2. Fases 1 a N: el API completo con las funciones de los módulos migrados hasta la fase k
    for k in range(1, total + 1):
        name = f"{PHASES_DIR}/template-api-phase-{k}.yaml"
        files[name] = builder.render(sets[k], _phase_comment(k, total, order))
        plan.phase_files.append(name)

    # 3. Rollback por módulo: la fase k con ese módulo devuelto al monolito
    for k, module in rollbacks.pairs():
        name = rollbacks.file_name(k, module)
        files[name] = rollbacks.render(k, module, rollbacks.header_lines(k, module))
        plan.rollback_files.append(name)

    # 4. Cómputo: solo los destinos que el manifiesto necesita (R12.1 a R12.3)
    targets = ComputeTemplateBuilder.targets(manifest)
    if "fargate" in targets:
        files[COMPUTE_TEMPLATE_FILES["fargate"]] = ComputeTemplateBuilder.fargate(manifest)
        plan.compute_files.append(COMPUTE_TEMPLATE_FILES["fargate"])
    if "app_runner" in targets:
        files[COMPUTE_TEMPLATE_FILES["app_runner"]] = ComputeTemplateBuilder.app_runner(manifest)
        plan.compute_files.append(COMPUTE_TEMPLATE_FILES["app_runner"])
    plan.omitted_notice = ComputeTemplateBuilder.omitted_notice(manifest)

    # 5. routing-rules.json y la guía
    plan.routing_rules = RoutingRulesGenerator(manifest, options.uploads_integration).generate()
    files["routing-rules.json"] = json.dumps(plan.routing_rules, indent=2, ensure_ascii=False) + "\n"

    sizes = [(name, len(text.encode("utf-8")), len(text.encode("utf-8")) + text.count("\n"))
             for name, text in files.items() if name.endswith(".yaml")]
    largest = max(sizes, key=lambda item: (item[1], item[0]))
    files["DEPLOYMENT_GUIDE.md"] = generate_deployment_guide(
        manifest, plan.routing_rules, options, builder, rollbacks, largest, targets, plan.omitted_notice)
    return plan


def _write_text(path: Path, text: str) -> None:
    """Escribe UTF-8 sin BOM y con finales de línea LF en cualquier sistema (determinismo entre sistemas, D-16)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


# ---------------------------------------------------------------------------
# === Main Orchestrator ===
# ---------------------------------------------------------------------------

def main():
    """
    Punto de entrada principal del script.
    """
    parser = argparse.ArgumentParser(
        description="Skill 03: Genera infraestructura Strangler Fig (API Gateway por fase, rollback, Authorizer)"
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
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directorio de salida (default: {DEFAULT_OUTPUT_DIR})"
    )
    parser.add_argument(
        "--jwt-secret",
        type=str,
        help=(
            "OBSOLETO: se ignora. El secreto nunca se escribe en archivos generados; "
            "debe ser el mismo JWT_SECRET_KEY del monolito y se entrega a través de SSM "
            "(ver DEPLOYMENT_GUIDE.md)."
        )
    )
    parser.add_argument(
        "--api-stage",
        type=str,
        default=DEFAULT_API_STAGE,
        help=(
            f"Nombre del stage de API Gateway (default: {DEFAULT_API_STAGE}); letras, números, "
            "guion y guion bajo, hasta 128 caracteres"
        )
    )
    parser.add_argument(
        "--monolith-url",
        type=str,
        default=DEFAULT_MONOLITH_URL,
        help=(
            f"URL del monolito Flask detrás del NLB (default: {DEFAULT_MONOLITH_URL}); http o https con host, "
            "puerto y ruta opcionales"
        )
    )
    parser.add_argument(
        "--uploads-integration",
        type=str,
        metavar="{" + UPLOADS_MODULE + "," + UPLOADS_FUNCTION + "}",
        default=UPLOADS_MODULE,
        help=(
            f"Destino del endpoint de subida de archivos de un módulo migrado (default: {UPLOADS_MODULE}): "
            f"{UPLOADS_MODULE} lo envía a la función de su módulo; {UPLOADS_FUNCTION} lo envía a la función del "
            "Skill 04 (parámetro UploadsFunctionArn)"
        )
    )

    args = parser.parse_args()

    # Validar las opciones que se escriben en las plantillas antes de leer o escribir nada: un valor
    # inválido no se ignora ni deja un YAML roto con código 0, termina con código 4.
    try:
        options = PhaseApiOptions(
            api_stage=args.api_stage, monolith_url=args.monolith_url, uploads_integration=args.uploads_integration)
    except ValueError as exc:
        print(f"❌ Error: {exc}", file=sys.stderr)
        sys.exit(4)

    # Validar que manifest existe
    if not args.manifest.exists():
        print(f"❌ Error: Manifest not found: {args.manifest}", file=sys.stderr)
        print(f"   Ejecuta primero el Skill 01 (Analizador de Monolito)", file=sys.stderr)
        sys.exit(1)

    # Cargar manifest
    print(f"📖 Cargando manifest desde: {args.manifest}")
    loader = ManifestLoader(args.manifest)
    try:
        manifest = loader.load()
        print(f"✅ Manifest cargado exitosamente")
        print(f"   Total endpoints: {manifest['metadata']['total_endpoints']}")
        print(f"   Fases de migración: {len(manifest.get('migration_sequence', []))}")
    except Exception as exc:
        print(f"❌ Error cargando manifest: {exc}", file=sys.stderr)
        sys.exit(2)

    # El JWT secret NO se genera ni se escribe: un valor aleatorio jamás coincidiría con el del
    # monolito (el authorizer rechazaría todos sus tokens) y dejarlo en la guía lo filtraría.
    if args.jwt_secret:
        print("⚠️  --jwt-secret está obsoleto y se ignora; el secreto no se escribe en ningún archivo.",
              file=sys.stderr)

    # Construir todos los archivos en memoria: si el manifiesto no se puede expresar como plantillas,
    # termina con código 2 sin crear ninguna carpeta.
    try:
        plan = build_plan(manifest, options)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else f"{type(exc).__name__}: {exc}"
        print(f"❌ Error: el manifest no se puede convertir en plantillas: {detail}", file=sys.stderr)
        sys.exit(2)

    # Crear directorio de salida
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n📁 Directorio de salida: {output_dir.resolve()}")

    # Los archivos generados se escriben en UTF-8 sin BOM y con finales de línea LF.
    print(f"\n🏗️  Generando templates de infraestructura...")
    for relative, text in plan.files.items():
        _write_text(output_dir / relative, text)
    total_phases = len(plan.phase_files)
    print(f"   ✅ template-api-gateway.yaml (fase 0: todo al monolito)")
    if plan.phase_files:
        print(f"   ✅ {PHASES_DIR}/ ({total_phases} plantillas de API, fases 1 a {total_phases})")
        print(f"   ✅ {ROLLBACK_DIR}/ ({len(plan.rollback_files)} plantillas de rollback, una por fase y módulo migrado)")
    else:
        print("   ℹ️  El manifest no tiene fases de migración (migration_sequence vacía): solo se genera la fase 0")
    print(f"   ✅ template-authorizer.yaml")
    print(f"   ✅ authorizer/ (Lambda code)")
    for name in plan.compute_files:
        print(f"   ✅ {name}")
    if plan.omitted_notice:
        print(f"   ℹ️  {plan.omitted_notice}")
    print(f"   ✅ routing-rules.json ({plan.routing_rules['total_phases']} fases, versión {plan.routing_rules['version']})")
    print(f"   ✅ DEPLOYMENT_GUIDE.md")

    # Summary
    print(f"\n✨ Generación completada exitosamente!")
    print(f"\n📦 Archivos generados:")
    print(f"   - template-api-gateway.yaml    (API Gateway de la fase 0 + VPC Link + NLB)")
    print(f"   - template-authorizer.yaml     (Lambda Authorizer + DynamoDB)")
    if plan.phase_files:
        print(f"   - {PHASES_DIR + '/':<30} ({total_phases} plantillas de API, fases 1 a {total_phases})")
        print(f"   - {ROLLBACK_DIR + '/':<30} ({len(plan.rollback_files)} plantillas de rollback por módulo)")
    if plan.compute_files:
        print(f"   - {'compute/':<30} ({', '.join(Path(name).name for name in plan.compute_files)})")
    print(f"   - routing-rules.json           ({plan.routing_rules['total_phases']} fases de migración)")
    print(f"   - authorizer/                  (Código Lambda Authorizer)")
    print(f"   - DEPLOYMENT_GUIDE.md          (guía de despliegue)")
    print(f"\n🔐 IMPORTANTE:")
    print(f"   El JWT secret debe ser el MISMO del monolito (JWT_SECRET_KEY). La guía explica")
    print(f"   cómo guardarlo en SSM Parameter Store; este Skill no lo escribe en ningún archivo.")
    print(f"   El código de las funciones Lambda de los módulos lo aporta el desarrollador (el Skill no lo genera).")
    print(f"\n🚀 Siguiente paso:")
    print(f"   cd {output_dir}")
    print(f"   # Revisar templates y seguir DEPLOYMENT_GUIDE.md")

    sys.exit(0)


# ---------------------------------------------------------------------------
# === Guía de despliegue ===
# ---------------------------------------------------------------------------
# Cadenas sin formato (r"""): los `\` de las continuaciones de línea de bash no son secuencias de escape. Los
# marcadores @NOMBRE@ los sustituye `generate_deployment_guide`.
#
# Región, entorno y cuenta nunca son valores fijos (R28.2): los comandos usan `$AWS_REGION`, `$ENVIRONMENT` y
# marcadores `<...>`. El secreto JWT no se escribe: la guía lo toma del entorno y de SSM (R8.6). La guía no menciona
# cifras de costos ni cuentas. Cada archivo o script que cita un comando existe en la salida o en el Skill.

_GUIDE_HEAD = r"""# Deployment Guide — Skill 03: Orquestador Strangler Fig
Fecha de generación: @GENERATED_AT@  
**API Stage:** @API_STAGE@  
**Fases de migración:** @TOTAL_PHASES@ (más la fase 0)  
**Endpoints del manifiesto:** @TOTAL_ENDPOINTS@  
**Skill Version:** @SKILL_VERSION@

> @PROFESSIONAL_REVIEW_WARNING@
>
> @PROPRIETARY_DEPENDENCY_NOTE@

---

## 📋 Resumen

Esta carpeta contiene la infraestructura de coexistencia entre el monolito Flask y las funciones Lambda de los módulos que se migran, fase por fase (patrón Strangler Fig, con API Gateway como capa de intercepción). Se despliega después de la VPC, RDS y los parámetros SSM del Skill 02 (`template-vpc.yaml`, `template-rds.yaml` y `template-ssm.yaml`, en ese orden) y contiene:

- **Authorizer JWT** (`template-authorizer.yaml` y `authorizer/`): valida los tokens que emite el monolito (la misma clave `JWT_SECRET_KEY`) y consulta una tabla DynamoDB de tokens revocados.
- **Fase 0** (`template-api-gateway.yaml`): API Gateway con VPC Link y NLB hacia el monolito. Todas las rutas van al monolito; los endpoints públicos del manifiesto (por ejemplo el login) no exigen token y el resto pasa por el authorizer.
@PHASES_SUMMARY@
- **`routing-rules.json`** (versión @ROUTING_VERSION@): el destino de cada endpoint del manifiesto en cada fase.

El Skill solo genera archivos: no despliega nada, no aloja el monolito y no genera la definición de ningún pipeline. El código de las funciones Lambda de los módulos lo aporta el desarrollador: el Skill no lo genera ni lo empaqueta.

---

## 🚀 Orden de despliegue

El orden importa: cada plantilla importa exportaciones de la anterior. Despliega en este orden y elimina en el inverso (ver «Limpieza»).

| Paso | Plantilla | Stack | Exporta o crea |
|------|-----------|-------|----------------|
| 1 | `template-vpc.yaml` (Skill 02) | `$ENVIRONMENT-vpc` | `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG` |
| 2 | `template-rds.yaml` (Skill 02) | `$ENVIRONMENT-rds` | `<ENTORNO>-DBProxyEndpoint`, `-DBSecretArn`, `-DBName` |
| 3 | `template-ssm.yaml` (Skill 02) | `$ENVIRONMENT-ssm` | parámetros SSM `/<ENTORNO>/db/proxy-endpoint`, `/db/name` y `/db/secret-arn` |
| 4 | `template-authorizer.yaml` | `$ENVIRONMENT-authorizer` | `<ENTORNO>-AuthorizerFunctionArn`, `-TokenBlacklistTableName`, `-TokenBlacklistTableArn` |
| 5 | @API_TEMPLATE_ROW@ | `$ENVIRONMENT-api` | `<ENTORNO>-ApiId`, `-ApiGatewayUrl` y `-<Modulo>FunctionName` por cada función |

### Antes de empezar

Los comandos usan sintaxis bash. Define estas variables una sola vez y usa el mismo `EnvironmentName` en las plantillas de los Skills 02 y 03:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
export LAMBDA_CODE_BUCKET=<BUCKET_DEL_CODIGO>
```

Necesitas SAM CLI, la AWS CLI con credenciales que permitan crear los recursos de las plantillas (API Gateway, Lambda, IAM, DynamoDB, Elastic Load Balancing, S3 y SSM) y Python con `pip` para instalar las dependencias del authorizer. En PowerShell, reemplaza `\` por el acento grave y `$VAR` por `$env:VAR`.

### Paso 1: VPC, RDS y SSM del Skill 02

Despliégalos con la guía del Skill 02 (el `DEPLOYMENT_GUIDE.md` de su salida), en este orden y con el mismo `EnvironmentName`. El API importa de ellos la VPC y las subredes privadas; las funciones de los módulos leen de SSM el punto de enlace del RDS Proxy, el nombre de la base de datos y el ARN del secreto.

### Paso 2: Guardar el secreto JWT en SSM

⚠️ **CRÍTICO:** el secreto JWT DEBE ser el MISMO que usa el monolito Flask; si difiere, el authorizer niega todos los tokens. El Skill no lo escribe en ningún archivo.

Exporta el secreto del monolito en tu terminal (no lo escribas en archivos ni en el historial de comandos compartido) y guárdalo cifrado en SSM:

```bash
export JWT_SECRET_KEY='<el mismo valor que usa el monolito Flask>'

aws ssm put-parameter \
  --name "/$ENVIRONMENT/jwt-secret" \
  --value "$JWT_SECRET_KEY" \
  --type SecureString \
  --overwrite \
  --description "JWT secret key para el Authorizer" \
  --region "$AWS_REGION"
```

### Paso 3: Desplegar el authorizer (antes del API)

El código del authorizer se instala con sus dependencias en `authorizer/` y `sam deploy` lo empaqueta y lo sube a S3 (`--resolve-s3`); `aws cloudformation deploy` no sube archivos locales a S3.

```bash
cd authorizer
pip install -r requirements.txt -t .
cd ..

sam deploy \
  --template-file template-authorizer.yaml \
  --stack-name "$ENVIRONMENT-authorizer" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
  --region "$AWS_REGION"
```

El authorizer exporta `<ENTORNO>-AuthorizerFunctionArn` y la tabla de revocación (ver «Revocación de tokens»). El valor del secreto queda en los argumentos del proceso mientras corre el comando: en un pipeline, toma el valor del almacén de secretos del pipeline.

### Paso 4: Desplegar la fase 0 (API Gateway)

@PHASE_ZERO_COMMAND@

`MonolithURL` es la URL con la que el API llama al monolito a través del VPC Link y el NLB. @MONOLITH_URL_NOTE@

### Paso 5: Registrar el monolito en el grupo de destino del NLB

El grupo de destino `<ENTORNO>-monolith-tg` es de tipo IP y nace sin destinos: registra la IP privada del monolito (y comprueba su salud antes de probar el API):

```bash
export MONOLITH_TG_ARN=$(aws elbv2 describe-target-groups \
  --names "$ENVIRONMENT-monolith-tg" \
  --query "TargetGroups[0].TargetGroupArn" \
  --output text \
  --region "$AWS_REGION")

aws elbv2 register-targets \
  --target-group-arn "$MONOLITH_TG_ARN" \
  --targets Id=<IP_PRIVADA_DEL_MONOLITO> \
  --region "$AWS_REGION"

aws elbv2 describe-target-health \
  --target-group-arn "$MONOLITH_TG_ARN" \
  --region "$AWS_REGION"
```

### Paso 6: Obtener la URL del API

```bash
export API_URL=$(aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-api" \
  --query "Stacks[0].Outputs[?OutputKey=='ApiGatewayUrl'].OutputValue" \
  --output text \
  --region "$AWS_REGION")
```

La URL incluye la etapa (`@API_STAGE@`).

---

## 🧪 Pruebas de la fase 0

@TESTS@
"""

_GUIDE_PHASES = r"""---

## 🔄 Migración por fases (Strangler Fig)

Cada fase es una plantilla completa del API: trae el API, el VPC Link, el NLB, el authorizer importado y las funciones Lambda de los módulos migrados hasta esa fase. La fase 0 es `template-api-gateway.yaml` y las fases 1 a @TOTAL_PHASES@ están en `phases/`.

@PHASE_TABLE@

### Subir el código de tus funciones a S3 (antes de la fase 1)

El código de las funciones lo aporta el desarrollador: el Skill no lo genera ni lo empaqueta. Comprime el código de cada módulo y súbelo al bucket; las plantillas de fase lo reciben en los parámetros `LambdaCodeBucket` y `<Modulo>CodeKey` (el nombre del módulo con la primera letra en mayúscula, por ejemplo `AuthCodeKey`). `FunctionHandler` (por defecto `handler.handler`), `FunctionRuntime`, `FunctionMemorySize` y `FunctionTimeout` también son parámetros.

@UPLOAD_BLOCK@

Los permisos que el manifiesto no revela (por ejemplo el envío de correo con SES) los agrega el desarrollador al rol de cada función. Con `AttachToVpc=true` (el valor por defecto) las funciones se conectan a las subredes privadas de la VPC del Skill 02, necesario para alcanzar el RDS Proxy.

### Avanzar a la fase siguiente

Pasar de la fase k a la fase k+1 requiere un solo cambio: desplegar la plantilla de la fase siguiente sobre el mismo stack del API (`$ENVIRONMENT-api`). La diferencia entre las dos plantillas se limita a la función del módulo que se migra, su permiso de invocación y las rutas de ese módulo. Ejemplo, la fase @EXAMPLE_PHASE@:

@ADVANCE_COMMAND@

@ADVANCE_PARAMETERS@
"""

_GUIDE_ROLLBACK = r"""---

## ↩️ Revertir un módulo (rollback por módulo)

Para devolver un módulo al monolito sin tocar los demás módulos migrados, despliega la plantilla de rollback de ese módulo sobre el mismo stack del API. El resultado es la plantilla de la fase k con ese módulo sin migrar: sus rutas vuelven al monolito, su función y su permiso desaparecen y las rutas y funciones de los demás módulos migrados quedan igual. Desplegar el mismo rollback otra vez no cambia nada más. Hay una plantilla por cada par (fase k, módulo migrado en esa fase):

@ROLLBACK_TABLE@

Ejemplo, el rollback de `@ROLLBACK_MODULE@` en la fase @ROLLBACK_PHASE@:

@ROLLBACK_COMMAND@

Para que el módulo vuelva a Lambda, despliega de nuevo la plantilla de la fase. El rollback elimina la función del módulo y, con ella, su salida exportada `<ENTORNO>-<Modulo>FunctionName` (ver «Limitaciones»).

### Invocar el rollback desde un pipeline de CI/CD

El Skill no genera la definición de ningún pipeline (ni GitHub Actions ni CodePipeline): solo genera la plantilla de rollback, que es un archivo que cualquier pipeline puede desplegar. Para invocarlo desde tu pipeline, ejecuta este comando como un paso del trabajo, con `sam` instalado y credenciales de AWS del entorno (por ejemplo un rol que asume el pipeline), sustituyendo la fase y el módulo según la tabla de rollbacks:

@PIPELINE_COMMAND@

`--no-confirm-changeset` aplica el cambio sin pedir confirmación y `--no-fail-on-empty-changeset` hace que repetirlo (idempotente) no falle.
"""

_GUIDE_REVOCATION = r"""---

## 🔐 Revocación de tokens

El authorizer valida la firma (solo HS256), la expiración y, si el token trae `jti`, consulta la tabla de revocación en DynamoDB. La plantilla `template-authorizer.yaml` crea esa tabla y el authorizer solo la **lee**.

### Contrato de escritura de la tabla de revocación

La tabla DynamoDB se llama `<ENTORNO>-token-blacklist` (su nombre es la salida `TokenBlacklistTableName` del stack del authorizer). Quien revoca los tokens es la aplicación: al cerrar sesión, la aplicación migrada debe escribir el token revocado en esa tabla con exactamente estos atributos, o el authorizer no lo verá:

| Atributo | Tipo | Función | Contenido |
|---|---|---|---|
| `token_jti` | String | clave de partición | claim `jti` del token |
| `expires_at` | Number | atributo TTL | expiración del token, en segundos desde epoch |

DynamoDB elimina los elementos vencidos a partir de `expires_at` (TTL de DynamoDB, que es distinto del TTL de la caché del authorizer). @IN_MEMORY_SET@

### Modo de falla de la revocación (fail-open por defecto)

Si DynamoDB falla al consultar la revocación (error, tiempo de espera agotado o tabla inalcanzable), el authorizer aplica por defecto el modo `fail-open`: permite el token y registra el error (decisión P-12). **Riesgo:** durante la caída de DynamoDB se aceptan tokens revocados, siempre que su firma y su expiración sean válidas. Para negar el acceso en esa situación, despliega el authorizer con el parámetro `RevocationFailMode=closed` (variable de entorno `REVOCATION_FAIL_MODE`): el costo es que se rechaza todo el tráfico autenticado mientras DynamoDB no responde. Un valor ausente o desconocido se comporta como `open`. La firma, el algoritmo y la expiración se validan siempre antes de consultar la tabla: un token inválido se niega en cualquier modo.

### Retraso de revocación y caché del authorizer

La plantilla del API guarda en caché la decisión del authorizer durante `AuthorizerResultTtlInSeconds` segundos (300 por defecto, mayor que 0). API Gateway reutiliza esa decisión para el mismo token sin invocar al authorizer, de modo que un token revocado puede seguir aceptándose hasta que expire esa caché: el retraso de revocación es igual al TTL de la caché. Con el valor 0 la revocación es inmediata, pero cada petición invoca al authorizer y a DynamoDB. La política `Allow` del authorizer cubre todas las rutas de la etapa, de modo que la caché no cambia la decisión de acceso de un token entre rutas.
"""

_GUIDE_COSTS = r"""---

## 💰 Costos

Esta guía no estima cifras: depende de tu tráfico y de la región. Los cargos que genera esta infraestructura son:

- **Network Load Balancer** (el del monolito@COST_FARGATE_NLB@): cargo por hora y por capacidad procesada, aunque no reciba tráfico.
- **API Gateway:** por solicitud recibida.
- **Lambda Authorizer y funciones de los módulos:** por invocación y por duración; la caché del authorizer reduce las invocaciones del authorizer.
- **DynamoDB** (tabla de revocación, bajo demanda): por lectura y por escritura.
- **X-Ray** y **CloudWatch:** por traza registrada y por registro almacenado.
- Los recursos del Skill 02 (NAT Gateway, Aurora Serverless y RDS Proxy) tienen su propio cargo por hora.@COST_COMPUTE@

Consulta los precios vigentes de cada servicio en [AWS Pricing](https://aws.amazon.com/pricing/) y elimina lo que no uses (ver «Limpieza»).
"""

_GUIDE_LIMITATIONS = r"""---

## ⚠️ Limitaciones y advertencias operativas

1. **Tamaño de las plantillas.** `aws cloudformation deploy` sin un bucket de S3 admite plantillas de hasta 51 200 bytes. La plantilla más grande de esta salida (`@LARGEST_NAME@`) mide @LARGEST_LF@ bytes con saltos de línea LF (@LARGEST_CRLF@ bytes con CRLF, por ejemplo si Git convierte los archivos en Windows) y crece con cada módulo migrado: con muchos módulos puede superar ese límite. Esta guía usa `sam deploy --resolve-s3`, que sube la plantilla a un bucket de S3 (límite de 1 MB); si usas `aws cloudformation deploy`, añade `--s3-bucket`.
2. **Un rollback quita una exportación.** Al devolver un módulo al monolito desaparece su función y, con ella, la salida exportada `<ENTORNO>-<Modulo>FunctionName`. CloudFormation impide quitar una exportación que otro stack importa: si lo importa, por ejemplo, el stack de observabilidad del Skill 05, el rollback falla hasta que ese stack deje de importarla.
3. **Comprobación de salud del NLB.** El grupo de destino del NLB hacia el monolito exige una comprobación de salud: la plantilla usa HTTP, con la ruta `/health`, en el puerto de los destinos (5000). El monolito de referencia no define `/health`: hay que añadir esa ruta al monolito o ajustar la comprobación en la plantilla (por ejemplo a TCP). Es una limitación documentada; el Skill no modifica la lógica de negocio del monolito.
4. **Sin registro de ejecución ni de acceso.** La etapa del API no activa el registro de ejecución ni el de acceso: API Gateway exige un rol de CloudWatch Logs configurado a nivel de cuenta y, sin él, la creación de la etapa falla con el error «CloudWatch Logs role ARN must be set in account settings…». Por eso el Skill no lo crea (`AWS::ApiGateway::Account` cambia la configuración de toda la cuenta). El trazado X-Ray sí está activo: `TracingEnabled: true` en la etapa y `Tracing: Active` en las funciones.
5. **Tiempos de espera del authorizer.** El authorizer usa tiempos de espera cortos con DynamoDB (1 s de conexión, 1 s de lectura y un reintento) y `Timeout: 8` en la función, de modo que el modo de falla (`open` o `closed`) se aplica aunque DynamoDB no responda, en lugar de agotar el tiempo de la función.
6. **Fargate y App Runner.** Si el manifiesto tiene endpoints `fargate` o `app_runner`, el Skill genera plantillas en `compute/`, que necesitan antes la VPC y SSM del Skill 02 y reciben, sin valor por defecto, `ImageUri`, `ImageRepositoryArn`, `ContainerPort` y, en Fargate, `VPCId`; las subredes y el grupo de seguridad toman los valores de las salidas de la VPC. Su ejecución en producción requiere además un rol de tarea o de instancia con los permisos que la aplicación necesite (por ejemplo leer el secreto de la base de datos), que aporta el desarrollador. La integración del API con Fargate o App Runner queda diferida (P-8): los endpoints con ese destino siguen enrutados al monolito y se enrutan cambiando `MonolithURL`. El Skill no aloja el monolito en esos servicios.
7. **CORS y `OPTIONS`.** Este Skill no trata CORS ni las peticiones `OPTIONS` (no genera encabezados CORS ni métodos `OPTIONS` en el API). Si tu frontend corre en otro origen, hay que añadirlos; los orígenes permitidos de las subidas de archivos son del Skill 04.
8. **Tokens sin `exp`.** El authorizer valida la firma y acepta los tokens que no traen `exp`. El monolito de referencia siempre emite `exp`.
9. **Rutas que el manifiesto no lista.** El catch-all `ANY /{proxy+}` envía al monolito, con authorizer, las rutas que el manifiesto no lista.
"""

_GUIDE_TROUBLESHOOTING = r"""---

## 🛠️ Solución de problemas

### El authorizer niega todas las peticiones (403)

**Causa:** el secreto JWT del authorizer es distinto del que usa el monolito para firmar.

**Solución:** guarda en SSM el mismo valor del monolito (Paso 2) y vuelve a desplegar el stack del authorizer (Paso 3). Sin el encabezado `Authorization`, API Gateway responde 401 sin invocar al authorizer.

### API Gateway responde 504 (Gateway Timeout)

**Causa:** el VPC Link no alcanza el monolito a través del NLB (Network Load Balancer).

**Solución:**
1. Verifica que el grupo de destino tiene destinos registrados y sanos (Paso 5). La comprobación de salud usa `/health`; ver «Limitaciones».
2. Verifica los grupos de seguridad del monolito: deben admitir el tráfico del NLB en el puerto del monolito.

### El despliegue del API falla al crear la etapa

**Causa probable:** la cuenta no tiene configurado el rol de CloudWatch Logs de API Gateway y alguna plantilla activó el registro. Las plantillas de este Skill no lo activan; si lo añadiste, configura antes el rol a nivel de cuenta (ver «Limitaciones»).

### DynamoDB limita las lecturas del authorizer

**Causa:** demasiadas lecturas concurrentes.

**Solución:** la tabla ya usa capacidad bajo demanda y escala sola. Si persiste, comprueba que la caché del authorizer está activa (`AuthorizerResultTtlInSeconds` mayor que 0).
"""

_GUIDE_CLEANUP = r"""---

## 🧹 Limpieza

Elimina los stacks en el orden inverso al de despliegue (el API importa del authorizer, y el authorizer de la VPC del Skill 02):

```bash
aws cloudformation delete-stack --stack-name "$ENVIRONMENT-api" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-api" --region "$AWS_REGION"
aws cloudformation delete-stack --stack-name "$ENVIRONMENT-authorizer" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-authorizer" --region "$AWS_REGION"
```

@CLEANUP_COMPUTE@Después elimina los stacks del Skill 02 siguiendo su guía.

---

## 📚 Referencias

- [API Gateway VPC Links](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-private-integration.html)
- [Lambda Authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html)
- [Strangler Fig Pattern](https://martinfowler.com/bliki/StranglerFigApplication.html)

---

**Generado por:** Skill 03 — Orquestador Strangler Fig  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali
"""

_JWT_SECRET_OVERRIDE = (
    'JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \\\n'
    '        --query Parameter.Value --output text --region "$AWS_REGION")'
)


def _md_cell(text: Any) -> str:
    """Texto de una celda de tabla Markdown: una línea y sin `|`."""
    return _comment_line(text).replace("|", "\\|")


def _module_endpoints(manifest: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    return {module["name"]: list(module.get("endpoints", [])) for module in manifest.get("modules", [])}


def _sam_deploy(template: str, overrides: Sequence[str], stack: str = "$ENVIRONMENT-api",
                extra_options: Sequence[str] = ()) -> str:
    """Comando `sam deploy` de una plantilla con sus parámetros: empaqueta y sube con `--resolve-s3`."""
    lines = [
        "sam deploy \\",
        f"  --template-file {template} \\",
        f'  --stack-name "{stack}" \\',
        "  --capabilities CAPABILITY_IAM \\",
        "  --resolve-s3 \\",
    ]
    lines += [f"  {option} \\" for option in extra_options]
    lines.append("  --parameter-overrides \\")
    lines += [f"      {item} \\" for item in overrides]
    lines.append('  --region "$AWS_REGION"')
    return "\n".join(lines)


def _code_block(text: str) -> str:
    return "```bash\n" + text + "\n```"


def _first_endpoint(manifest: Dict[str, Any], predicate) -> Optional[Dict[str, Any]]:
    for module in manifest.get("modules", []):
        for endpoint in module.get("endpoints", []):
            if predicate(endpoint):
                return endpoint
    return None


def _plain_path(endpoint: Optional[Dict[str, Any]]) -> bool:
    return endpoint is not None and "{" not in str(endpoint.get("path", ""))


def _in_memory_revocation_variables(manifest: Dict[str, Any]) -> List[str]:
    """Nombres de las variables en memoria con tokens revocados que el análisis del manifiesto detectó (AP-token-blacklist)."""
    names: List[str] = []
    for module in manifest.get("modules", []):
        for endpoint in module.get("endpoints", []):
            for pattern in endpoint.get("anti_patterns", []):
                if pattern.get("code") != "AP-token-blacklist":
                    continue
                found = re.search(r"variable '([A-Za-z_][A-Za-z0-9_]*)'", str(pattern.get("location", "")))
                if found and found.group(1) not in names:
                    names.append(found.group(1))
    return sorted(names)


def _test_sections(manifest: Dict[str, Any]) -> str:
    """Pruebas de la fase 0: endpoint público, endpoint protegido y logout con token revocado."""
    login = _first_endpoint(manifest, lambda e: not e.get("auth_required", True) and "login" in str(e.get("path", "")).lower()
                            and str(e.get("method", "")).upper() == "POST" and _plain_path(e))
    public = login or _first_endpoint(manifest, lambda e: not e.get("auth_required", True) and _plain_path(e))
    protected = _first_endpoint(manifest, lambda e: e.get("auth_required", True) and str(e.get("method", "")).upper() == "GET"
                                and _plain_path(e))
    logout = _first_endpoint(manifest, lambda e: e.get("auth_required", True) and str(e.get("method", "")).upper() == "POST"
                             and "logout" in str(e.get("path", "")).lower() and _plain_path(e))

    parts = ["Con la fase 0 desplegada, el API ya enruta todo al monolito. Estas pruebas usan `$API_URL` (Paso 6).", ""]
    parts.append("### Prueba 1: endpoint público (sin token)")
    parts.append("")
    if login is not None:
        parts.append(_code_block(
            f'curl -X POST "$API_URL{login["path"]}" \\\n'
            '  -H "Content-Type: application/json" \\\n'
            '  -d \'{"email": "<EMAIL>", "password": "<PASSWORD>"}\''))
        parts.append("")
        parts.append("**Esperado:** la petición llega al monolito sin pasar por el authorizer (el endpoint es público en el "
                     "manifiesto); si las credenciales son válidas, responde con el token JWT. Ajusta el cuerpo a lo que "
                     "espera tu monolito.")
    elif public is not None:
        parts.append(_code_block(f'curl -i -X {str(public["method"]).upper()} "$API_URL{public["path"]}"'))
        parts.append("")
        parts.append("**Esperado:** la petición llega al monolito sin pasar por el authorizer (el endpoint es público en el manifiesto).")
    else:
        parts.append("El manifiesto no tiene endpoints públicos: todos los endpoints pasan por el authorizer.")
    parts.append("")
    parts.append("### Prueba 2: endpoint protegido")
    parts.append("")
    if protected is not None:
        parts.append(_code_block(
            "export TOKEN=<TOKEN_DEL_LOGIN>\n\n"
            f'curl -i "$API_URL{protected["path"]}" \\\n'
            '  -H "Authorization: Bearer $TOKEN"'))
        parts.append("")
        parts.append("**Esperado:** el authorizer acepta el token y la petición llega al monolito. Sin el encabezado "
                     "`Authorization`, API Gateway responde 401; con un token inválido o vencido, el authorizer responde 403.")
    else:
        parts.append("El manifiesto no tiene un endpoint protegido de tipo GET sin parámetros de ruta: prueba con uno de tus "
                     "endpoints protegidos y el encabezado `Authorization: Bearer <TOKEN>`.")
    parts.append("")
    parts.append("### Prueba 3: logout y token revocado")
    parts.append("")
    if logout is not None and protected is not None:
        parts.append(
            "Esta prueba solo aplica si tu aplicación implementa el contrato de escritura de la tabla de revocación "
            "(ver «Revocación de tokens»): sin él, el logout no escribe en la tabla y el authorizer sigue aceptando el token.")
        parts.append("")
        parts.append(_code_block(
            f'curl -X POST "$API_URL{logout["path"]}" -H "Authorization: Bearer $TOKEN"\n\n'
            f'curl -i "$API_URL{protected["path"]}" -H "Authorization: Bearer $TOKEN"'))
        parts.append("")
        parts.append(
            "**Esperado:** tras el logout, el token sigue aceptándose hasta que expire la caché del authorizer (TTL, 300 "
            "segundos por defecto); pasado ese retraso, el authorizer niega el acceso con 403. Con DynamoDB caído y el "
            "modo `open`, el token revocado se acepta.")
    else:
        parts.append(
            "Esta prueba solo aplica si tu aplicación implementa el contrato de escritura de la tabla de revocación "
            "(ver «Revocación de tokens»). El manifiesto no tiene un endpoint de logout que probar con esta guía: revoca un "
            "token con tu aplicación y repite la Prueba 2 con ese token; el authorizer lo niega con 403 cuando expire la "
            "caché (TTL).")
    return "\n".join(parts)


def _compute_section(manifest: Dict[str, Any], targets: Sequence[str], omitted_notice: str) -> str:
    """Plantillas de Fargate y App Runner (R12.3: si ningún endpoint las requiere, lo dice)."""
    parts = ["---", "", "## ☁️ Plantillas de Fargate y App Runner", ""]
    if not targets:
        parts.append(f"ℹ️ {omitted_notice}")
        parts.append("")
        return "\n".join(parts)
    endpoints = [e for m in manifest.get("modules", []) for e in m.get("endpoints", [])]
    counts = {target: sum(1 for e in endpoints if e.get("compute_target") == target) for target in ("fargate", "app_runner")}
    parts.append("El Skill genera estas plantillas porque el manifiesto tiene endpoints con ese destino de cómputo: "
                 + ", ".join(f"{counts[t]} endpoints con compute_target = {t}" for t in targets) + ". "
                 "Despliégalas después de la VPC y SSM del Skill 02 (Paso 1); la imagen del contenedor es tuya y las plantillas no "
                 "tienen valor por defecto para la imagen, el repositorio ni el puerto. Los valores de red son las salidas de "
                 "`template-vpc.yaml`. Los endpoints con esos destinos siguen enrutados al monolito en las plantillas del API.")
    parts.append("")
    network = [
        'EnvironmentName="$ENVIRONMENT"',
        "ImageUri=<URI_DE_LA_IMAGEN>",
        "ImageRepositoryArn=<ARN_DEL_REPOSITORIO_ECR>",
        "ContainerPort=<PUERTO_DEL_CONTENEDOR>",
    ]
    if "fargate" in targets:
        parts.append("### Fargate")
        parts.append("")
        parts.append(_code_block(_sam_deploy(
            COMPUTE_TEMPLATE_FILES["fargate"],
            network + ["VPCId=<SALIDA_VPCId>", "PrivateSubnet1=<SALIDA_PrivateSubnet1>",
                       "PrivateSubnet2=<SALIDA_PrivateSubnet2>", "LambdaSG=<SALIDA_LambdaSG>"],
            stack="$ENVIRONMENT-fargate")))
        parts.append("")
        parts.append("Si cambiaste `VpcCidr` en el Skill 02, pasa el mismo valor en `VpcCidr`: solo ese rango puede llegar al contenedor.")
        parts.append("")
    else:
        parts.append("Ningún endpoint del manifiesto requiere Fargate: se omite " + COMPUTE_TEMPLATE_FILES["fargate"] + ".")
        parts.append("")
    if "app_runner" in targets:
        parts.append("### App Runner")
        parts.append("")
        parts.append(_code_block(_sam_deploy(
            COMPUTE_TEMPLATE_FILES["app_runner"],
            network + ["PrivateSubnet1=<SALIDA_PrivateSubnet1>", "PrivateSubnet2=<SALIDA_PrivateSubnet2>",
                       "LambdaSG=<SALIDA_LambdaSG>"],
            stack="$ENVIRONMENT-app-runner")))
        parts.append("")
    else:
        parts.append("Ningún endpoint del manifiesto requiere App Runner: se omite " + COMPUTE_TEMPLATE_FILES["app_runner"] + ".")
        parts.append("")
    return "\n".join(parts)


def generate_deployment_guide(manifest: Dict[str, Any], routing_rules: Dict[str, Any], options: PhaseApiOptions,
                              builder: PhaseApiBuilder, rollbacks: RollbackBuilder,
                              largest_template: Tuple[str, int, int], compute_targets: Sequence[str],
                              omitted_notice: str) -> str:
    """
    Genera la guía de despliegue en Markdown (R8.4, R8.5, R10.4, R11.4, R12.3, R28.2, R28.4, R28.5).

    La única línea que depende del reloj es la que empieza por `Fecha de generación:` (D-16): dos ejecuciones con
    las mismas opciones dan la misma guía salvo esa línea. Lleva solo la fecha (UTC) y no la hora, de modo que dos
    ejecuciones seguidas coinciden aunque cambie el segundo.
    """
    order = migration_order(manifest)
    sets = phase_module_sets(manifest)
    total = len(order)
    endpoints_by_module = _module_endpoints(manifest)
    manifest_order = [module["name"] for module in manifest.get("modules", [])]
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    custom_url = options.monolith_url != DEFAULT_MONOLITH_URL and "`" not in options.monolith_url
    monolith_value = f"'{options.monolith_url}'" if custom_url else "<URL_DE_TU_MONOLITO>"
    base_overrides = ['EnvironmentName="$ENVIRONMENT"', f"ApiStageName={options.api_stage}", f"MonolithURL={monolith_value}"]

    def overrides_for(migrated) -> List[str]:
        """Parámetros que declara la plantilla del API con ese conjunto de módulos migrados (las funciones los añaden)."""
        items = list(base_overrides)
        functions = [name for name in manifest_order if name in migrated and builder.functions.has_function(name)]
        if functions:
            items += ['LambdaCodeBucket="$LAMBDA_CODE_BUCKET"', _JWT_SECRET_OVERRIDE,
                      'DBProxyEndpoint="/$ENVIRONMENT/db/proxy-endpoint"', 'DBName="/$ENVIRONMENT/db/name"',
                      'DBSecretArn="/$ENVIRONMENT/db/secret-arn"']
            if any(builder.functions.needs_attachments_bucket(name) for name in functions):
                items.append("AttachmentsBucketName=<BUCKET_DE_ADJUNTOS>")
            items += [f"{builder.functions.code_key_parameter(name)}={name}/{name}.zip" for name in functions]
        if any(route["target"] == "lambda:uploads" for route in builder.routes(migrated)):
            items.append("UploadsFunctionArn=<ARN_DE_LA_FUNCION_DE_SUBIDA>")
        return items

    # --- Resumen: qué carpetas hay -----------------------------------------------------------------------
    summary = []
    if total:
        summary.append(f"- **Fases 1 a {total}** (`{PHASES_DIR}/`): el API completo con las funciones Lambda de los módulos "
                       "migrados hasta cada fase.")
        summary.append(f"- **Rollback por módulo** (`{ROLLBACK_DIR}/`): {len(rollbacks.pairs())} plantillas, una por cada fase y "
                       "módulo migrado en ella, que devuelven ese módulo al monolito.")
    else:
        summary.append("- El manifiesto no tiene fases de migración (`migration_sequence` vacía): solo se genera la fase 0.")
    if compute_targets:
        summary.append("- **Cómputo** (`compute/`): " + " y ".join(f"`{COMPUTE_TEMPLATE_FILES[t]}`" for t in compute_targets)
                       + ", porque el manifiesto tiene endpoints con ese destino.")

    # --- Tabla de fases ----------------------------------------------------------------------------------
    all_endpoints = [e for module in manifest.get("modules", []) for e in module.get("endpoints", [])]
    public_all = sum(1 for e in all_endpoints if not e.get("auth_required", True))
    table = ["| Fase | Plantilla | Módulo que se migra | Endpoints públicos | Endpoints protegidos | Destino de los endpoints del módulo |",
             "|------|-----------|---------------------|--------------------|----------------------|-------------------------------------|",
             f"| 0 | `template-api-gateway.yaml` | ninguno (línea base) | {public_all} | {len(all_endpoints) - public_all} | monolito |"]
    for k, name in enumerate(order, start=1):
        module_endpoints = endpoints_by_module[name]
        public = sum(1 for e in module_endpoints if not e.get("auth_required", True))
        routes = [r for r in routing_rules["phases"][k]["endpoint_routes"] if r["module"] == name]
        by_target: Dict[str, int] = {}
        for route in routes:
            label = {"monolith": "monolito", f"lambda:{name}": "Lambda del módulo",
                     "lambda:uploads": "la función del Skill 04"}.get(route["target"], route["target"])
            if route["deferred_target"]:
                label += f" (destino diferido: {route['deferred_target']})"
            by_target[label] = by_target.get(label, 0) + 1
        destination = "; ".join(f"{count} a {label}" for label, count in by_target.items())
        table.append(f"| {k} | `{PHASES_DIR}/template-api-phase-{k}.yaml` | `{_md_cell(name)}` | {public} | "
                     f"{len(module_endpoints) - public} | {_md_cell(destination)} |")

    # --- Código de las funciones y avance de fase --------------------------------------------------------
    upload_lines = [f'aws s3 cp {name}.zip s3://$LAMBDA_CODE_BUCKET/{name}/{name}.zip --region "$AWS_REGION"'
                    for name in order if builder.functions.has_function(name)]
    upload_block = _code_block("\n".join(upload_lines)) if upload_lines else (
        "Ningún módulo de la secuencia tiene endpoints con destino Lambda: no hay código de funciones que subir.")
    example_k = min(2, total)
    advance_command = _code_block(_sam_deploy(f"{PHASES_DIR}/template-api-phase-{example_k}.yaml", overrides_for(sets[example_k]))) \
        if total else ""
    advance_parameters = (
        "Los parámetros `<Modulo>CodeKey` (uno por cada función de la plantilla), `LambdaCodeBucket` y `JWTSecretKey` no tienen "
        "valor por defecto: la plantilla de la fase k solo declara los de los módulos migrados hasta esa fase. "
        "`DBProxyEndpoint`, `DBName` y `DBSecretArn` son rutas de SSM de `template-ssm.yaml`. "
        "Si algún módulo migrado tiene un endpoint de subida de archivos, la plantilla pide además `AttachmentsBucketName` "
        "(la salida `BucketName` de `template-s3.yaml` del Skill 04); con `--uploads-integration uploads` pide `UploadsFunctionArn`."
    ) if total else ""

    # --- Rollback ----------------------------------------------------------------------------------------
    rollback_table = ["| Fase | Plantillas de rollback (`rollback/template-api-phase-<k>-without-<módulo>.yaml`) |", "|------|------|"]
    for k in range(1, total + 1):
        modules_in_phase = list(dict.fromkeys(order[:k]))
        rollback_table.append(f"| {k} | " + ", ".join(f"sin `{_md_cell(module)}`" for module in modules_in_phase) + " |")
    if total:
        rollback_phase = example_k
        rollback_module = order[rollback_phase - 1]
        rollback_template = rollbacks.file_name(rollback_phase, rollback_module)
        rollback_overrides = overrides_for(sets[rollback_phase] - {rollback_module})
        rollback_command = _code_block(_sam_deploy(rollback_template, rollback_overrides))
        pipeline_command = _code_block(_sam_deploy(
            rollback_template, rollback_overrides,
            extra_options=("--no-confirm-changeset", "--no-fail-on-empty-changeset")))
    else:
        rollback_phase, rollback_module, rollback_command, pipeline_command = 0, "", "", ""

    # --- Ensamblado --------------------------------------------------------------------------------------
    in_memory = _in_memory_revocation_variables(manifest)
    in_memory_text = (
        "El monolito guarda sus tokens revocados en un conjunto en memoria ("
        + ", ".join(f"`{name}`" for name in in_memory)
        + "): por sí solo, ese conjunto no escribe en esta tabla y ningún authorizer puede leerlo, así que sin este contrato el "
          "authorizer no negará ningún token revocado."
    ) if in_memory else (
        "Si el monolito guarda los tokens revocados en memoria, ese conjunto por sí solo no escribe en esta tabla: el "
        "authorizer no negará ningún token revocado sin este contrato."
    )
    phase_zero_command = _code_block(_sam_deploy("template-api-gateway.yaml", base_overrides))
    if custom_url:
        monolith_note = "Pasaste `--monolith-url`: ese valor es el `Default` del parámetro `MonolithURL` de las plantillas."
    else:
        monolith_note = (
            f"La plantilla trae un valor de ejemplo (`{DEFAULT_MONOLITH_URL}`) que no existe: sustituye `<URL_DE_TU_MONOLITO>` por la "
            "URL real del monolito (o regenera con `--monolith-url`).")
    api_template_row = (
        f"`template-api-gateway.yaml` (fase 0) o `{PHASES_DIR}/template-api-phase-<k>.yaml` (fase k)" if total
        else "`template-api-gateway.yaml` (fase 0)")
    compute_stacks = {"fargate": "$ENVIRONMENT-fargate", "app_runner": "$ENVIRONMENT-app-runner"}

    parts = [_GUIDE_HEAD]
    if total:
        parts += [_GUIDE_PHASES, _GUIDE_ROLLBACK]
    parts += [_GUIDE_REVOCATION, _compute_section(manifest, compute_targets, omitted_notice), _GUIDE_COSTS,
              _GUIDE_LIMITATIONS, _GUIDE_TROUBLESHOOTING, _GUIDE_CLEANUP]
    text = "\n".join(parts)

    replacements = {
        "@GENERATED_AT@": generated_at,
        "@API_STAGE@": options.api_stage,
        "@TOTAL_PHASES@": str(total),
        "@TOTAL_ENDPOINTS@": str(len(all_endpoints)),
        "@SKILL_VERSION@": SKILL_VERSION,
        "@ROUTING_VERSION@": routing_rules["version"],
        "@PHASES_SUMMARY@": "\n".join(summary),
        "@API_TEMPLATE_ROW@": api_template_row,
        "@PHASE_ZERO_COMMAND@": phase_zero_command,
        "@MONOLITH_URL_NOTE@": monolith_note,
        "@TESTS@": _test_sections(manifest),
        "@PHASE_TABLE@": "\n".join(table),
        "@UPLOAD_BLOCK@": upload_block,
        "@EXAMPLE_PHASE@": str(example_k),
        "@ADVANCE_COMMAND@": advance_command,
        "@ADVANCE_PARAMETERS@": advance_parameters,
        "@ROLLBACK_TABLE@": "\n".join(rollback_table),
        "@ROLLBACK_MODULE@": str(rollback_module),
        "@ROLLBACK_PHASE@": str(rollback_phase),
        "@ROLLBACK_COMMAND@": rollback_command,
        "@PIPELINE_COMMAND@": pipeline_command,
        "@IN_MEMORY_SET@": in_memory_text,
        "@COST_FARGATE_NLB@": ", y el de `compute/template-fargate.yaml`" if "fargate" in compute_targets else "",
        "@COST_COMPUTE@": ("\n- **Fargate o App Runner** (las plantillas de `compute/`): por vCPU y memoria mientras el servicio "
                           "esté en ejecución.") if compute_targets else "",
        "@CLEANUP_COMPUTE@": ("Si desplegaste las plantillas de `compute/`, elimina antes sus stacks ("
                              + ", ".join(f"`{compute_stacks[target]}`" for target in compute_targets) + "). ")
                             if compute_targets else "",
        "@LARGEST_NAME@": largest_template[0],
        "@LARGEST_LF@": f"{largest_template[1]:,}".replace(",", " "),
        "@LARGEST_CRLF@": f"{largest_template[2]:,}".replace(",", " "),
        "@PROFESSIONAL_REVIEW_WARNING@": PROFESSIONAL_REVIEW_WARNING,
        "@PROPRIETARY_DEPENDENCY_NOTE@": PROPRIETARY_DEPENDENCY_NOTE,
    }
    # Un solo recorrido: el valor de un marcador (por ejemplo la URL del monolito) no se vuelve a sustituir.
    pattern = re.compile("|".join(re.escape(marker) for marker in replacements))
    return pattern.sub(lambda found: replacements[found.group(0)], text)


if __name__ == "__main__":
    main()
