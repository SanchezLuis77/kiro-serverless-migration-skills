# Skill 03 — Orquestador Strangler Fig

**Versión:** 1.1.0  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  

---

## Descripción

El Skill 03 toma el `migration-manifest.json` del Skill 01 y genera la infraestructura de coexistencia entre el monolito Flask y las funciones Lambda de los módulos que se migran, fase por fase, con el patrón Strangler Fig y API Gateway como capa de intercepción: el API de la fase 0 (todo al monolito), una plantilla completa del API por cada fase de migración, una plantilla de rollback por módulo, el Lambda Authorizer que valida el JWT del monolito con su tabla DynamoDB de tokens revocados y, si el manifiesto lo pide, las plantillas de Fargate y App Runner.

El Skill solo escribe archivos. No despliega, no invoca la CLI de AWS, no abre conexiones, no escribe ningún secreto, no genera el código de las funciones de los módulos y no modifica el código del monolito. Usa únicamente módulos de la biblioteca estándar de Python y no necesita credenciales de AWS para generar.

---

## Alcance

**Qué hace:**

- Genera plantillas AWS SAM (`Transform: AWS::Serverless-2016-10-31`) que pasan `cfn-lint`; las del API de las fases 0 a N y las de cómputo pasan además `sam validate --lint` donde hay SAM CLI. Son la fase 0 del API y una plantilla del API por fase (1 a N, con N igual al número de módulos de `migration_sequence`), más el authorizer y las plantillas de rollback y de cómputo.
- Crea en cada plantilla un método de API Gateway por endpoint del manifiesto. Los endpoints públicos (`auth_required = false`, como el login) no pasan por el authorizer y el resto sí; las rutas que el manifiesto no lista van al monolito con authorizer.
- Añade en cada fase la función Lambda de un módulo más (código en S3), su permiso de invocación y las rutas de ese módulo.
- Genera el Lambda Authorizer: valida firma, algoritmo HS256 y `exp`, consulta la tabla de revocación y aplica el modo de falla declarado (`fail-open` por defecto).
- Genera una plantilla de rollback por cada par (fase, módulo migrado en esa fase).
- Si el manifiesto tiene endpoints `fargate` o `app_runner`, genera `compute/template-fargate.yaml` y `compute/template-app-runner.yaml`.
- Escribe `routing-rules.json` (versión 1.1.0) y `DEPLOYMENT_GUIDE.md`.
- Valida `--api-stage`, `--monolith-url` y `--uploads-integration` antes de escribir nada (código de salida `4`).

**Qué no hace** (el detalle está en «Limitaciones»):

- No despliega nada ni verifica un despliegue.
- No genera ni empaqueta el código de las funciones Lambda de los módulos.
- No aloja el monolito (ni en Fargate ni en App Runner) y no genera la definición de un pipeline de CI/CD.
- No escribe en la tabla de revocación: el contrato de escritura lo implementa el desarrollador.
- No trata CORS ni las peticiones `OPTIONS`.

---

## Uso desde Kiro IDE

El Skill se activa por lenguaje natural. Ejemplos de prompts que lo disparan:

```
"Genera el API Gateway para migrar gradualmente mi monolito con Strangler Fig"
"Genera el authorizer JWT y la tabla de tokens revocados"
"Dame la plantilla para devolver el módulo clientes al monolito"
```

El agente ejecuta el script, lee `routing-rules.json` y la guía, y presenta la tabla de fases, el contrato de revocación y el modo de falla, cómo avanzar de fase y cómo revertir un módulo.

---

## Uso desde terminal

`<SKILL_DIR>` es la carpeta donde está instalado el Skill (`.kiro/skills/skill-03-strangler/`, o `skills/skill-03-strangler/` en este repositorio).

### Prerrequisitos

1. El `migration-manifest.json` que genera el **Skill 01**
2. Python 3.9 o superior (no se requieren dependencias adicionales)
3. Para desplegar: SAM CLI, la CLI de AWS con credenciales, los stacks del **Skill 02** (VPC, RDS y SSM) y el monolito accesible desde la VPC

### Caso básico

```bash
python <SKILL_DIR>/scripts/generate_strangler.py --manifest monolith/migration-manifest.json
```

La salida queda en `serverless-output/strangler/`.

### Con opciones personalizadas

```bash
python <SKILL_DIR>/scripts/generate_strangler.py \
  --manifest monolith/migration-manifest.json \
  --api-stage dev --monolith-url http://10.0.5.12:5000 \
  --output ./mi-api
```

El secreto JWT nunca se pasa por línea de comandos ni se escribe en los archivos generados: ver el Paso 2 del despliegue.

| Opción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|
| `--manifest` | sí | | El archivo debe existir, ser JSON y tener las claves `metadata`, `summary`, `modules` y `migration_sequence` |
| `--output` | no | `serverless-output/strangler` | Se crea si no existe |
| `--api-stage` | no | `prod` | `^[A-Za-z0-9_-]{1,128}$` |
| `--monolith-url` | no | `http://internal-monolith-nlb.local` (valor de ejemplo que no existe) | URL `http` o `https` con host, sin comillas ni espacios; puerto opcional, un puerto mayor que 65535 se rechaza |
| `--uploads-integration` | no | `module` | `module` envía el endpoint de subida de archivos de un módulo migrado a la función de su módulo; `uploads`, a la función del Skill 04 (parámetro `UploadsFunctionArn`) |
| `--jwt-secret` | no | | Obsoleta: se ignora y el script avisa por stderr. El secreto no se escribe nunca |

### Códigos de salida

| Código | Condición |
|---|---|
| `0` | Generación completada |
| `1` | El manifiesto no existe |
| `2` | El manifiesto no es JSON válido, le faltan claves requeridas o sus rutas no se pueden expresar como recursos de API Gateway. No se escribe ningún archivo |
| `4` | `--api-stage`, `--monolith-url` o `--uploads-integration` con un valor inválido. No se escribe ningún archivo |

No existe el código `3`.

---

## Output generado

```
serverless-output/strangler/
├── template-api-gateway.yaml      # Fase 0: todo al monolito, con VPC Link y NLB
├── template-authorizer.yaml       # Lambda Authorizer y tabla DynamoDB de revocación
├── authorizer/                    # Código del authorizer
│   ├── lambda_function.py
│   └── requirements.txt
├── phases/
│   └── template-api-phase-<k>.yaml                # Fase k = 1..N
├── rollback/
│   └── template-api-phase-<k>-without-<modulo>.yaml   # Una por cada par (k, módulo migrado en k)
├── routing-rules.json             # Destino de cada endpoint en cada fase (versión 1.1.0)
└── DEPLOYMENT_GUIDE.md            # Guía de despliegue, avance de fase y rollback
```

El Skill crea exactamente estos archivos y ningún otro, salvo la carpeta `compute/`. Para el monolito de referencia son 26: las 6 rutas fijas del árbol (la fase 0 es `template-api-gateway.yaml`), 5 plantillas de fase y 15 de rollback (5 + 4 + 3 + 2 + 1). La carpeta `compute/` solo existe si el manifiesto tiene endpoints con destino `fargate` o `app_runner`: contiene `template-fargate.yaml` si hay endpoints `fargate` y `template-app-runner.yaml` si hay endpoints `app_runner` (con el manifiesto de tres destinos de las pruebas son 28 archivos). Con el monolito de referencia no se crea.

---

## Despliegue

El orden importa: cada plantilla importa exportaciones de la anterior. Define la región y el entorno una sola vez y usa el mismo `EnvironmentName` en los Skills 02 y 03:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
export LAMBDA_CODE_BUCKET=<BUCKET_DEL_CODIGO>
```

### Paso 1: VPC, RDS y SSM del Skill 02

Despliégalos con la guía del Skill 02. El API importa de ellos la VPC y las subredes privadas, y las funciones de los módulos leen de SSM los datos de la base.

### Paso 2: Guardar el secreto JWT en SSM

⚠️ **CRÍTICO:** debe ser el MISMO secreto que usa el monolito Flask. Exporta `JWT_SECRET_KEY` en tu terminal (no lo escribas en archivos) y guárdalo cifrado en SSM:

```bash
aws ssm put-parameter \
  --name "/$ENVIRONMENT/jwt-secret" \
  --value "$JWT_SECRET_KEY" \
  --type SecureString \
  --overwrite \
  --region "$AWS_REGION"
```

### Paso 3: Desplegar el Lambda Authorizer

```bash
cd serverless-output/strangler
(cd authorizer && pip install -r requirements.txt -t .)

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

`sam deploy --resolve-s3` empaqueta el código del authorizer y lo sube a S3; `aws cloudformation deploy` no sube archivos locales.

### Paso 4: Desplegar la fase 0 (API Gateway)

```bash
sam deploy \
  --template-file template-api-gateway.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
  --region "$AWS_REGION"
```

### Paso 5: Registrar el monolito en el NLB y obtener la URL

El grupo de destino `<ENTORNO>-monolith-tg` nace sin destinos: registra la IP privada del monolito con `aws elbv2 register-targets` y comprueba su salud (la comprobación usa la ruta `/health`, ver «Limitaciones»). Después obtén la URL de la etapa:

```bash
aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-api" \
  --query "Stacks[0].Outputs[?OutputKey=='ApiGatewayUrl'].OutputValue" \
  --output text \
  --region "$AWS_REGION"
```

`DEPLOYMENT_GUIDE.md` trae los comandos completos, las pruebas de la fase 0, la limpieza y las advertencias operativas.

---

## Patrón Strangler Fig: migración por fases

Cada fase es una plantilla completa del API. La fase 0 enruta todo al monolito y cada fase siguiente añade un módulo en Lambda. Las fases salen de `migration_sequence`, en el orden que entrega el Skill 01 (acoplamiento ascendente, desempate por nombre de módulo). Para el monolito de referencia (29 endpoints, 5 públicos y 24 protegidos):

| Fase | Plantilla | Módulo que se migra | Endpoints públicos | Endpoints protegidos | Destino de los endpoints del módulo |
|------|-----------|---------------------|--------------------|----------------------|-------------------------------------|
| 0 | `template-api-gateway.yaml` | ninguno (línea base) | 5 | 24 | monolito |
| 1 | `phases/template-api-phase-1.yaml` | `auth` | 2 | 3 | 5 a Lambda del módulo |
| 2 | `phases/template-api-phase-2.yaml` | `clientes` | 0 | 6 | 6 a Lambda del módulo |
| 3 | `phases/template-api-phase-3.yaml` | `servicios` | 3 | 3 | 6 a Lambda del módulo |
| 4 | `phases/template-api-phase-4.yaml` | `reportes` | 0 | 5 | 5 a Lambda del módulo |
| 5 | `phases/template-api-phase-5.yaml` | `transacciones` | 0 | 7 | 7 a Lambda del módulo |

En la fase 5 todos los endpoints del manifiesto de referencia van a Lambda, pero el catch-all `ANY /{proxy+}` sigue enviando al monolito, con authorizer, las rutas que el manifiesto no lista: el monolito no se retira desde estas plantillas.

### Subir el código de los módulos

El código de las funciones lo aporta el desarrollador. Comprime el código de cada módulo y súbelo al bucket; las plantillas de fase lo reciben en `LambdaCodeBucket` y `<Modulo>CodeKey` (el nombre del módulo con la primera letra en mayúscula, por ejemplo `AuthCodeKey`). Los permisos que el manifiesto no revela (por ejemplo SES) los agrega el desarrollador al rol de cada función.

### Avanzar de fase

Despliega la plantilla de la fase siguiente sobre el mismo stack del API (`$ENVIRONMENT-api`). La diferencia entre las fases k y k+1 se limita a la función del módulo que se migra, su permiso y sus rutas:

```bash
sam deploy \
  --template-file phases/template-api-phase-2.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
      LambdaCodeBucket="$LAMBDA_CODE_BUCKET" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
      DBProxyEndpoint="/$ENVIRONMENT/db/proxy-endpoint" \
      DBName="/$ENVIRONMENT/db/name" \
      DBSecretArn="/$ENVIRONMENT/db/secret-arn" \
      AuthCodeKey=auth/auth.zip \
      ClientesCodeKey=clientes/clientes.zip \
  --region "$AWS_REGION"
```

La plantilla de la fase k declara solo los parámetros `<Modulo>CodeKey` de los módulos migrados hasta esa fase. Si un módulo migrado tiene un endpoint de subida de archivos, pide además `AttachmentsBucketName` (y `UploadsFunctionArn` con `--uploads-integration uploads`).

### Revertir un módulo

Despliega `rollback/template-api-phase-<k>-without-<modulo>.yaml` sobre el mismo stack: es la fase k con ese módulo sin migrar. Sus rutas vuelven al monolito, su función y su permiso desaparecen y los demás módulos quedan igual; repetir el mismo rollback no cambia nada más. Por ejemplo, para devolver `clientes` desde la fase 2, el mismo comando de arriba con `--template-file rollback/template-api-phase-2-without-clientes.yaml` y sin `ClientesCodeKey`. Para volver a Lambda, despliega de nuevo la plantilla de la fase.

El rollback elimina la salida exportada `<ENTORNO>-<Modulo>FunctionName`, y CloudFormation no permite quitar una exportación que otro stack importa. Para invocarlo desde un pipeline, agrega `--no-confirm-changeset` y `--no-fail-on-empty-changeset` al mismo comando; el Skill no genera la definición del pipeline.

### Fargate y App Runner

Si el manifiesto tiene endpoints `fargate` o `app_runner`, esos endpoints siguen enrutados al monolito dentro de las plantillas del API (su `deferred_target` queda en `routing-rules.json`) y se enrutan cambiando `MonolithURL`. `compute/template-fargate.yaml` crea un clúster ECS, la definición de tarea, un servicio Fargate, un NLB interno propio con su listener y grupo de destino, un grupo de logs y un grupo de seguridad del servicio; `compute/template-app-runner.yaml` crea el servicio, la observabilidad con X-Ray y un conector de VPC. La imagen (`ImageUri`, `ImageRepositoryArn`) y el puerto (`ContainerPort`) son parámetros sin valor por defecto, y los roles se limitan a lo necesario: extracción de la imagen del repositorio indicado (salvo `ecr:GetAuthorizationToken`, que no admite permisos a nivel de recurso), escritura de logs en Fargate, escritura de trazas de X-Ray en App Runner y lectura de los parámetros de SSM. La integración del API con esos servicios queda diferida.

---

## Autenticación y revocación de tokens

### Authorizer

El authorizer valida el JWT de `Authorization: Bearer <token>` con el `JWT_SECRET_KEY` del monolito (solo HS256), comprueba `exp` y, si el token trae `jti`, consulta la tabla DynamoDB `<ENTORNO>-token-blacklist`. Si el token es válido devuelve `Allow` con `principalId` igual al claim `sub` y el contexto `userId`, `userEmail` (claim `email`) y `userRole` (claim `rol`); si no, `Deny`. La política `Allow` cubre todas las rutas de la etapa (`.../<etapa>/*/*`) y la `Deny` lleva `Resource: '*'`. La política propia del rol del authorizer solo concede `dynamodb:GetItem` sobre la tabla (SAM añade las políticas administradas de ejecución básica y de X-Ray) y la función usa `Tracing: Active`.

### Contrato de escritura de la tabla

El authorizer solo lee la tabla. Quien revoca los tokens es la aplicación, que al cerrar sesión debe escribir el token revocado con exactamente estos atributos:

| Atributo | Tipo | Función | Contenido |
|---|---|---|---|
| `token_jti` | String | clave de partición | claim `jti` del token |
| `expires_at` | Number | atributo TTL | expiración del token, en segundos desde epoch |

### Modo de falla (`fail-open` por defecto)

Si DynamoDB falla al consultar, el authorizer permite el token y registra el error (decisión P-12). **Riesgo:** durante la caída se aceptan tokens revocados con firma y expiración válidas. Para negar el acceso en esa situación, despliega el authorizer con `RevocationFailMode=closed`: el costo es que se rechaza todo el tráfico autenticado mientras DynamoDB no responda. Un valor ausente, vacío o desconocido se comporta como `open`. La firma, el algoritmo y la expiración se validan siempre antes de consultar la tabla. El authorizer usa tiempos de espera cortos con DynamoDB (1 s de conexión, 1 s de lectura y un reintento) y `Timeout: 8`, para que el modo de falla se aplique aunque DynamoDB no responda.

### Retraso de revocación

La caché del authorizer (`AuthorizerResultTtlInSeconds`, 300 por defecto y mayor que 0) hace que un token revocado siga aceptándose hasta que la caché expire: el retraso de revocación es igual al TTL.

### El monolito de referencia

El monolito de referencia guarda los `jti` revocados en un conjunto en memoria y nada lo consulta ni escribe en esta tabla:

```python
# monolith/app/blueprints/auth/routes.py
_tokens_revocados = set()   # en memoria; se pierde al reiniciar

def logout():
    jti = get_jwt()['jti']
    _tokens_revocados.add(jti)
```

Adaptar el logout para que escriba en la tabla es trabajo del desarrollador: el Skill no modifica la lógica de negocio.

---

## Testing

### Pruebas de la fase 0

Con la fase 0 desplegada y el monolito registrado en el NLB (`$API_URL` es la salida `ApiGatewayUrl`):

```bash
# Endpoint público: llega al monolito sin pasar por el authorizer
curl -X POST "$API_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email": "<EMAIL>", "password": "<PASSWORD>"}'

# Endpoint protegido: el authorizer acepta el token
export TOKEN=<TOKEN_DEL_LOGIN>
curl -i "$API_URL/api/auth/me" -H "Authorization: Bearer $TOKEN"
```

Sin el encabezado `Authorization`, API Gateway responde 401; con un token inválido o vencido, el authorizer responde 403. La prueba de logout y token revocado solo aplica si la aplicación implementa el contrato de escritura de la tabla, y el acceso se niega cuando expira la caché del authorizer.

### Pruebas automáticas del Skill

Las pruebas están en `skills/skill-03-strangler/scripts/tests/` (`test_s03_*.py`) y comprueban, entre otras cosas, las plantillas de cada fase, de rollback y de cómputo con `cfn-lint` (las de fase y las de cómputo también con `sam validate --lint`), el destino de cada endpoint frente a `routing-rules.json`, el rollback por módulo, el authorizer con tokens de Flask-JWT-Extended, el contrato de la guía y que las plantillas de `templates/` coinciden con lo que el script genera.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -m skill03
```

Ninguna prueba despliega las plantillas.

---

## Costos

No hay cifras de costo en este documento: los precios dependen de la región y del uso. Los recursos que se facturan son el VPC Link y el NLB (por hora), API Gateway (por petición), las funciones Lambda y el authorizer (por invocación y duración), DynamoDB bajo demanda (por lectura y escritura), X-Ray y CloudWatch, y los de las plantillas de cómputo si las usas (Fargate y App Runner). Consulta la [calculadora de precios de AWS](https://calculator.aws/) antes de desplegar.

---

## Arquitectura generada

```
┌──────────────────────────────────────────────────┐
│              Internet                            │
└────────────────┬─────────────────────────────────┘
                 │
                 ▼
         ┌───────────────┐
         │ API Gateway   │
         │ (Regional)    │
         └───┬───────┬───┘
             │       │
  ┌──────────┘       └──────────┐
  │                             │
  ▼                             ▼
┌─────────────┐          ┌──────────────┐
│ Lambda      │          │  VPC Link    │
│ Authorizer  │          │              │
│             │          └──────┬───────┘
│ ┌─────────┐ │                 │
│ │DynamoDB │ │                 ▼
│ │ tokens  │ │         ┌──────────────┐
│ │revocados│ │         │     NLB      │
│ └─────────┘ │         │  (internal)  │
└─────────────┘         └──────┬───────┘
                               │
                               ▼
                        ┌──────────────┐
                        │  Monolito    │
                        │  Flask       │
                        └──────────────┘
```

Flujo de una petición:

1. Cliente → API Gateway.
2. Si el endpoint es protegido: API Gateway → Lambda Authorizer (valida el JWT y consulta la tabla de revocación). Los endpoints públicos del manifiesto no pasan por el authorizer.
3. Si el endpoint sigue en el monolito: API Gateway → VPC Link → NLB → monolito.
4. Si el endpoint es de un módulo migrado: API Gateway → función Lambda del módulo (fases 1 a N).

---

## Limitaciones

- **No despliega ni verifica un despliegue.** Las plantillas se validan con `cfn-lint` (y las del API de las fases 0 a N y las de cómputo, también con `sam validate --lint`); ninguna prueba las despliega.
- **El código de las funciones lo aporta el desarrollador.** El Skill no lo genera ni lo empaqueta; las plantillas de fase lo reciben desde S3.
- **Los endpoints `fargate` y `app_runner` quedan en el monolito** dentro de las plantillas del API y se enrutan cambiando `MonolithURL`. La integración del API con esos servicios queda diferida. El Skill no aloja el monolito en Fargate ni en App Runner.
- **No genera ningún pipeline de CI/CD.** El rollback es una plantilla que cualquier pipeline puede desplegar.
- **Revocación.** El Skill define el contrato de escritura de la tabla, pero no lo implementa: el monolito de referencia no escribe en ella. El modo por defecto es `fail-open`, y un token revocado se acepta hasta que expire la caché del authorizer. Un token sin `jti` no se puede revocar.
- **Un token sin `exp` se acepta.** El monolito de referencia siempre emite `exp`.
- **CORS y `OPTIONS` no se tratan.** Si el frontend corre en otro origen, hay que añadirlos al API.
- **Sin registro de ejecución ni de acceso en la etapa del API.** API Gateway exige un rol de CloudWatch Logs a nivel de cuenta y el Skill no crea `AWS::ApiGateway::Account`. El trazado X-Ray sí está activo (`TracingEnabled: true` y `Tracing: Active`).
- **La comprobación de salud del NLB usa `/health`.** El monolito de referencia no define esa ruta: añádela al monolito o ajusta la comprobación en la plantilla.
- **Tamaño de las plantillas.** `aws cloudformation deploy` sin bucket de S3 admite plantillas de hasta 51 200 bytes; las de fase crecen con cada módulo migrado. Usa `sam deploy --resolve-s3`.
- **No migra sesiones Flask.** Solo funciona el JWT, no `flask.session`.
- **Requiere el monolito activo y accesible desde la VPC** mientras dure la migración, y agrega la latencia de API Gateway.
- **Brechas.** GAP-01 (routing manual), GAP-03 (revocación, `fail-open`) y GAP-08 (CORS y seguridad de API Gateway, aquí solo el authorizer) tienen estado máximo `parcial`. Esto es la cobertura prevista: el cierre lo mide el Medidor de MET-2.

---

## Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: el Skill consume el manifiesto que el Skill 01 produce a partir de esos monolitos, y el authorizer valida el JWT HS256 que emite Flask-JWT-Extended.
- Solo AWS: las plantillas usan API Gateway, Lambda, DynamoDB, Elastic Load Balancing, ECS Fargate y App Runner, y el Skill no considera otros proveedores. Migrar a otro proveedor exige rediseñar esta arquitectura.
- Sin refactorizar la lógica de negocio: el Skill no modifica el código del monolito ni genera el código de las funciones de los módulos.
- Sin migrar datos de producción: el Skill genera infraestructura y no se conecta a ninguna base de datos ni copia datos.

---

## Scripts y plantillas de referencia

**Script que invoca** (único): `<SKILL_DIR>/scripts/generate_strangler.py`, con la opción `--manifest` (obligatoria) y `--output`, `--api-stage`, `--monolith-url`, `--uploads-integration` y `--jwt-secret` (obsoleta). Usa solo la biblioteca estándar de Python.

**Módulos hermanos** (los importa `generate_strangler.py` desde su propia carpeta; no se invocan por separado):

- `<SKILL_DIR>/scripts/phase_builder.py`: construye la plantilla del API de cada fase, las funciones Lambda de los módulos migrados y las plantillas de rollback.
- `<SKILL_DIR>/scripts/compute_templates.py`: construye las plantillas de Fargate y de App Runner.

**Plantillas de referencia** (`<SKILL_DIR>/templates/`): son la salida del generador con los valores por defecto, validadas con `cfn-lint` en la suite de pruebas del repositorio, que comprueba también que coinciden con lo que el script genera:

- `template-api-gateway.reference.yaml`: la fase 0 del monolito de referencia.
- `template-api-phase.reference.yaml`: la fase 2 del monolito de referencia; ilustra las plantillas de `phases/` y de `rollback/`.
- `template-authorizer.reference.yaml`: el authorizer y la tabla de revocación.
- `template-fargate.reference.yaml` y `template-app-runner.reference.yaml`: las plantillas de cómputo, generadas con un manifiesto que tiene endpoints `fargate` y `app_runner`.

---

## Integración con el pipeline de Skills

### Consume desde el Skill 01

- `migration_sequence`: orden de migración de los módulos
- `modules[*].name`, `modules[*].url_prefix` y `modules[*].endpoints[*]` (`path`, `method`, `auth_required`, `compute_target`, `requires_architectural_transformation` y `anti_patterns`)

### Consume desde el Skill 02

- Exportaciones `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2` y `-LambdaSG`, y parámetros de SSM `/<ENTORNO>/db/proxy-endpoint`, `/db/name` y `/db/secret-arn` (los usan las plantillas al desplegar, no el generador)

### Exporta para otros stacks

- Stack del authorizer: `<ENTORNO>-AuthorizerFunctionArn`, `-TokenBlacklistTableName` y `-TokenBlacklistTableArn`
- Stack del API: `<ENTORNO>-ApiId`, `-ApiGatewayUrl`, `-VpcLinkId`, `-AuthorizerId` y `-<Modulo>FunctionName` por cada función de módulo

Otros stacks (por ejemplo, los de los Skills 04 y 05) pueden importar estas exportaciones. Este Skill no genera las funciones de los módulos: las aporta el desarrollador.

### Brechas de la Matriz de Brechas que aborda

| Brecha | Aporte del Skill | Estado máximo |
|---|---|---|
| GAP-01: routing manual | Un método de API Gateway por endpoint, en cada fase | `parcial` |
| GAP-03: revocación de tokens (`fail-open`) | Tabla con TTL, authorizer que la lee y parámetro `RevocationFailMode` | `parcial` |
| GAP-08: CORS y seguridad de API Gateway | El authorizer y su asociación al API (los orígenes permitidos son del Skill 04) | `parcial` |

---

## Troubleshooting

### El authorizer niega todas las peticiones (403)

El secreto JWT del authorizer es distinto del que usa el monolito para firmar. Guarda en SSM el mismo valor del monolito, despliega de nuevo el stack del authorizer y comprueba que el cliente envía `Authorization: Bearer <token>`. Sin ese encabezado, API Gateway responde 401.

### 504 Gateway Timeout

El VPC Link no alcanza el monolito. Verifica los destinos del NLB y que los grupos de seguridad del monolito admiten el tráfico del NLB:

```bash
aws elbv2 describe-target-health --target-group-arn <ARN_DEL_GRUPO_DE_DESTINO> --region "$AWS_REGION"
```

La comprobación de salud usa `/health`; ver «Limitaciones».

### El despliegue del API falla al crear la etapa

La cuenta no tiene el rol de CloudWatch Logs de API Gateway y se activó el registro de ejecución o de acceso. Las plantillas de este Skill no lo activan: si lo añadiste, configura antes el rol a nivel de cuenta.

### El rollback falla al eliminar una exportación

Otro stack importa `<ENTORNO>-<Modulo>FunctionName`. Haz que ese stack deje de importarla y vuelve a desplegar el rollback.

### DynamoDB limita las lecturas del authorizer

La tabla ya usa capacidad bajo demanda. Comprueba que la caché del authorizer está activa (`AuthorizerResultTtlInSeconds` mayor que 0).

---

## Referencias

- [API Gateway VPC Links](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-private-integration.html)
- [Lambda Authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html)
- [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html)
- [Strangler Fig Pattern](https://martinfowler.com/bliki/StranglerFigApplication.html)

---

## Checklist de validación

Antes de pasar al Skill 04, verifica:

- [ ] El generador terminó con código `0` y revisaste las plantillas (permisos, caché del authorizer y parámetros)
- [ ] Stack `<ENTORNO>-authorizer` desplegado (`CREATE_COMPLETE`)
- [ ] Stack `<ENTORNO>-api` desplegado con la fase 0 y el monolito registrado y sano en el NLB
- [ ] Test de endpoint público y de endpoint protegido exitosos
- [ ] La aplicación escribe los tokens revocados en la tabla con `token_jti` y `expires_at`
- [ ] Código de cada módulo subido a S3 antes de desplegar su fase
- [ ] Plantilla de rollback del módulo probada en un entorno de pruebas

---

**Siguiente Skill:** [Skill 04 — Migrador de Uploads](../skill-04-uploads/)

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa (AWS Solutions Architecture)  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software
