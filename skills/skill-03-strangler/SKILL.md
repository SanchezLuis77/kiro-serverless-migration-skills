---
name: skill-03-strangler
description: "Genera la infraestructura de orquestación Strangler Fig (API Gateway + Lambda Authorizer + DynamoDB token blacklist) para gestionar la coexistencia entre el monolito Flask y las funciones Lambda migradas, consumiendo el migration-manifest.json del Skill 01. Úsalo cuando el usuario pida: \"generar api gateway\", \"orquestador strangler fig\", \"migrar gradualmente\", \"coexistencia monolito lambda\", \"generate api gateway\", \"strangler fig pattern\"."
metadata:
  version: "1.1.0"
  author: "Luis Gerardo Sánchez Ordóñez"
  tags: "aws, serverless, api-gateway, strangler-fig, lambda-authorizer, jwt, dynamodb"
---

# Skill 03 — Orquestador Strangler Fig

## Cuándo activar este Skill

Activa este Skill cuando el desarrollador necesite alguna de las siguientes acciones:

- Generar la infraestructura de coexistencia monolito-serverless: el API Gateway de la fase 0 (todo al monolito) y una plantilla del API por cada fase de migración
- Crear el API Gateway con enrutamiento por endpoint, fase por fase, según el patrón Strangler Fig
- Generar el Lambda Authorizer que valida el JWT del monolito y consulta la tabla DynamoDB de tokens revocados
- Obtener la plantilla de rollback para devolver un módulo migrado al monolito
- Obtener el IaC de Fargate y de App Runner cuando el manifiesto tiene endpoints con ese destino de cómputo
- Abordar el anti-patrón **AP-token-blacklist** (GAP-03): el Skill crea la tabla y el authorizer que la lee; escribir en ella los tokens revocados lo implementa el desarrollador (cobertura `parcial`)
- Configurar el VPC Link y el NLB para el acceso privado al monolito desde API Gateway

**Palabras clave que activan este Skill:** "api gateway", "strangler fig", "coexistencia", "routing", "authorizer", "jwt", "token blacklist", "rollback por módulo", "migración gradual", "api orchestration"

---

## Alcance del Skill

**Qué hace:**

- Genera plantillas AWS SAM (`Transform: AWS::Serverless-2016-10-31`) que pasan `cfn-lint`; las del API de las fases 0 a N y las de cómputo pasan además `sam validate --lint` donde hay SAM CLI. Son la fase 0 del API (`template-api-gateway.yaml`, todo al monolito por VPC Link y NLB) y una plantilla completa del API por cada fase de migración (`phases/`, de la fase 1 a la N, con N igual al número de módulos de `migration_sequence`), más el authorizer y las plantillas de rollback y de cómputo.
- En cada plantilla del API crea un método de API Gateway por endpoint del manifiesto: los endpoints públicos (`auth_required = false`, por ejemplo el login) no llevan authorizer y el resto sí; las rutas que el manifiesto no lista van al monolito con authorizer. Cada fase añade la función Lambda de un módulo más (`AWS::Serverless::Function` con el código en S3), su permiso de invocación y las rutas de ese módulo.
- Genera el Lambda Authorizer (`template-authorizer.yaml` y `authorizer/`): valida la firma, el algoritmo HS256 y `exp` del JWT que emite el monolito, y consulta la tabla DynamoDB de revocación. Declara el modo de falla de esa consulta (`fail-open` por defecto) y el contrato de escritura de la tabla.
- Genera una plantilla de rollback por cada par (fase k, módulo migrado en k) en `rollback/`: la fase k sin ese módulo, que se despliega sobre el mismo stack del API.
- Si el manifiesto tiene endpoints con destino `fargate` o `app_runner`, genera además `template-fargate.yaml` y `template-app-runner.yaml` en `compute/`, con imagen y puerto como parámetros y un rol de mínimo privilegio.
- Escribe `routing-rules.json` (versión 1.1.0): el destino de cada endpoint en cada fase.
- Genera `DEPLOYMENT_GUIDE.md`: orden de despliegue, avance de fase, rollback (y cómo invocarlo desde un pipeline), contrato de revocación, modo de falla, retraso de revocación y limitaciones.
- Valida `--api-stage`, `--monolith-url` y `--uploads-integration` antes de escribir nada (código de salida `4` si no cumplen).

**Qué no hace** (el detalle está en «Limitaciones»):

- No despliega, no invoca la CLI de AWS y no abre conexiones: solo lee el manifiesto y escribe archivos.
- No genera el código de las funciones Lambda de los módulos: lo aporta el desarrollador y las plantillas lo reciben desde S3.
- No aloja el monolito (ni en Fargate ni en App Runner) y no genera la definición de ningún pipeline de CI/CD.
- No escribe en la tabla de revocación ni modifica el código del monolito.
- No trata CORS ni las peticiones `OPTIONS`.
- No escribe ningún secreto en los archivos generados.

---

## Instrucciones para el agente

> **Rutas:** `<SKILL_DIR>` es la carpeta donde está instalado este Skill (`.kiro/skills/skill-03-strangler/` en el workspace, o `~/.kiro/skills/skill-03-strangler/` si es global). Los comandos se ejecutan desde la raíz del proyecto del usuario.

Sigue estos pasos en orden cuando se active el Skill:

### Paso 1 — Validar prerrequisitos

Verifica que existen:

1. **`migration-manifest.json`**, generado por el Skill 01. El script exige que tenga las claves `metadata`, `summary`, `modules` y `migration_sequence`. Si el archivo no existe termina con código `1`; si no es JSON válido o le faltan claves, con código `2`.
2. **Para desplegar** (el generador no los lee): las exportaciones y los parámetros del Skill 02. Las exportaciones de `template-vpc.yaml` son `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2` y `-LambdaSG`; los parámetros de SSM de `template-ssm.yaml` son `/<ENTORNO>/db/proxy-endpoint`, `/db/name` y `/db/secret-arn`.

Si faltan, informa al usuario:

```
⚠️ Prerrequisito faltante: <output>
Este Skill requiere que ejecutes primero:
  - Skill 01 (Analizador de Monolito)
  - Skill 02 (Migrador de Persistencia)
```

### Paso 2 — Ejecutar el generador de orquestación

Ejecuta el script desde la raíz del proyecto:

```bash
python <SKILL_DIR>/scripts/generate_strangler.py --manifest <ruta_manifest>
```

Opciones:

- `--output <directorio>`: directorio de salida (por defecto `serverless-output/strangler`).
- `--api-stage <etapa>`: nombre de la etapa de API Gateway (por defecto `prod`). Debe cumplir `^[A-Za-z0-9_-]{1,128}$`.
- `--monolith-url <url>`: URL del monolito detrás del NLB (por defecto `http://internal-monolith-nlb.local`, un valor de ejemplo que no existe). Debe ser una URL `http` o `https` con host, sin comillas ni espacios; un puerto mayor que 65535 se rechaza.
- `--uploads-integration {module,uploads}`: destino del endpoint de subida de archivos (`requires_architectural_transformation`) de un módulo migrado (por defecto `module`). Con `module` va a la función de su módulo; con `uploads`, a la función del Skill 04 (parámetro `UploadsFunctionArn`).
- `--jwt-secret <valor>`: **OBSOLETO, se ignora** (avisa por stderr). El secreto debe ser el mismo `JWT_SECRET_KEY` del monolito y nunca se escribe en archivos generados; la guía lo entrega por SSM Parameter Store.

Verifica que el proceso termina con código de salida `0`. Interpreta los demás códigos así:

- `1`: el manifiesto no existe. Pide al usuario que ejecute antes el Skill 01.
- `2`: el manifiesto no es JSON válido, le faltan claves requeridas o sus rutas no se pueden expresar como recursos de API Gateway. No se escribe ningún archivo.
- `4`: `--api-stage`, `--monolith-url` o `--uploads-integration` tienen un valor inválido. No se escribe ningún archivo.

No existe el código `3`.

### Paso 3 — Presentar el resumen al desarrollador

Lee `routing-rules.json` y la guía generada, y presenta de forma estructurada:

1. **Fases de migración.** Las fases salen de `migration_sequence`, en el orden que entrega el Skill 01 (acoplamiento ascendente, desempate por nombre de módulo); el Skill no lo reordena. La fase 0 es la línea base y la fase k añade el módulo k. Para el Monolito_Referencia (29 endpoints, 5 públicos y 24 protegidos) la tabla es:

   | Fase | Plantilla | Módulo que se migra | Endpoints públicos | Endpoints protegidos | Destino de los endpoints del módulo |
   |------|-----------|---------------------|--------------------|----------------------|-------------------------------------|
   | 0 | `template-api-gateway.yaml` | ninguno (línea base) | 5 | 24 | monolito |
   | 1 | `phases/template-api-phase-1.yaml` | `auth` | 2 | 3 | 5 a Lambda del módulo |
   | 2 | `phases/template-api-phase-2.yaml` | `clientes` | 0 | 6 | 6 a Lambda del módulo |
   | 3 | `phases/template-api-phase-3.yaml` | `servicios` | 3 | 3 | 6 a Lambda del módulo |
   | 4 | `phases/template-api-phase-4.yaml` | `reportes` | 0 | 5 | 5 a Lambda del módulo |
   | 5 | `phases/template-api-phase-5.yaml` | `transacciones` | 0 | 7 | 7 a Lambda del módulo |

   Para otro manifiesto, copia la tabla de la sección «Migración por fases» de `DEPLOYMENT_GUIDE.md`, que el script calcula con los módulos y los endpoints de ese manifiesto. Los endpoints con destino `fargate` o `app_runner` siguen en el monolito en todas las fases (ver «Limitaciones»).

2. **Authorizer y contrato de revocación.** El authorizer lee la tabla DynamoDB `<ENTORNO>-token-blacklist` y no escribe en ella: quien revoca los tokens es la aplicación, que debe escribir el token revocado con exactamente estos atributos o el authorizer no lo verá:

   | Atributo | Tipo | Función | Contenido |
   |---|---|---|---|
   | `token_jti` | String | clave de partición | claim `jti` del token |
   | `expires_at` | Number | atributo TTL | expiración del token, en segundos desde epoch |

   El monolito de referencia no cumple este contrato: guarda sus `jti` revocados en un conjunto en memoria (`_tokens_revocados`) que nada consulta ni escribe en esta tabla. Adaptarlo es trabajo del desarrollador, porque el Skill no modifica la lógica de negocio (GAP-03 queda `parcial`).

3. **Modo de falla de la revocación.** Si DynamoDB falla al consultar, el authorizer aplica por defecto `fail-open` (decisión P-12): permite el token y registra el error. **Riesgo:** durante la caída se aceptan tokens revocados con firma y expiración válidas. Si el usuario prefiere negar el acceso, basta el parámetro `RevocationFailMode=closed` al desplegar `template-authorizer.yaml`; el costo es que se rechaza todo el tráfico autenticado mientras DynamoDB no responda. Un valor ausente, vacío o desconocido se comporta como `open`. La firma, el algoritmo y la expiración se validan siempre antes de consultar la tabla. El authorizer usa tiempos de espera cortos con DynamoDB (1 s de conexión, 1 s de lectura y un reintento) y `Timeout: 8`, de modo que el modo de falla se aplica aunque DynamoDB no responda.

4. **Caché del authorizer y retraso de revocación.** `AuthorizerResultTtlInSeconds` (300 por defecto, mayor que 0) fija cuánto guarda API Gateway la decisión por token: un token revocado sigue aceptándose hasta que expire la caché, así que el retraso de revocación es igual al TTL. La política `Allow` cubre todas las rutas de la etapa (`.../<etapa>/*/*`) para que la caché no niegue otras rutas con el mismo token; la política `Deny` lleva `Resource: '*'`. La política propia del rol del authorizer solo concede `dynamodb:GetItem` sobre la tabla (SAM añade las políticas administradas de ejecución básica y de X-Ray) y la función usa `Tracing: Active`.

5. **Avanzar de fase.** Despliega la plantilla de la fase siguiente sobre el mismo stack del API (`$ENVIRONMENT-api`). La diferencia entre la fase k y la k+1 se limita a la función del módulo, su permiso de invocación y sus rutas. Antes, el desarrollador sube el código de cada módulo a S3 y pasa `LambdaCodeBucket` y `<Modulo>CodeKey` (el nombre del módulo con la primera letra en mayúscula, por ejemplo `AuthCodeKey`):

   ```bash
   sam deploy \
     --template-file phases/template-api-phase-<k>.yaml \
     --stack-name "$ENVIRONMENT-api" \
     --capabilities CAPABILITY_IAM \
     --resolve-s3 \
     --parameter-overrides <PARAMETROS_DE_LA_FASE> \
     --region "$AWS_REGION"
   ```

   La guía trae la lista completa de `<PARAMETROS_DE_LA_FASE>`: `EnvironmentName`, `ApiStageName`, `MonolithURL`, `LambdaCodeBucket`, `JWTSecretKey`, las rutas de SSM `DBProxyEndpoint`, `DBName` y `DBSecretArn`, y un `<Modulo>CodeKey` por cada función. Si un módulo migrado tiene un endpoint de subida de archivos, la plantilla pide también `AttachmentsBucketName` (con `--uploads-integration uploads`, `UploadsFunctionArn`).

6. **Revertir un módulo.** Despliega `rollback/template-api-phase-<k>-without-<modulo>.yaml` sobre el mismo stack: es la fase k con ese módulo sin migrar (sus rutas vuelven al monolito, su función y su permiso desaparecen y los demás módulos quedan igual). Repetir el mismo rollback no cambia nada más; para volver a Lambda, despliega de nuevo la plantilla de la fase. El rollback elimina la salida exportada `<ENTORNO>-<Modulo>FunctionName`, y CloudFormation no permite quitar una exportación que otro stack importa. Para invocarlo desde un pipeline, la guía agrega `--no-confirm-changeset` y `--no-fail-on-empty-changeset` al mismo comando (el Skill no genera el pipeline).

7. **Etapa y trazado.** La etapa tiene `TracingEnabled: true` (X-Ray) y métricas, y las funciones `Tracing: Active`. No activa el registro de ejecución ni el de acceso: API Gateway exige un rol de CloudWatch Logs a nivel de cuenta y el Skill no crea `AWS::ApiGateway::Account`.

8. **Fargate y App Runner** (solo si existen `compute/template-fargate.yaml` o `compute/template-app-runner.yaml`): Fargate crea un clúster ECS, la definición de tarea, un servicio Fargate, un NLB interno propio con su listener y grupo de destino, un grupo de logs y un grupo de seguridad del servicio; App Runner crea el servicio, la observabilidad con X-Ray y un conector de VPC. La imagen (`ImageUri`, `ImageRepositoryArn`) y el puerto (`ContainerPort`) son parámetros sin valor por defecto. Si ningún endpoint requiere esos destinos, el script lo avisa y no escribe esas plantillas.

9. **Costos:** no cites cifras en dólares; dependen de la región y del uso. El NLB, el VPC Link y las funciones se facturan; la guía remite a la calculadora de precios de AWS.

Transmite también la advertencia de revisión profesional que llevan las plantillas y la guía: un profesional debe revisar permisos, costos y autenticación antes de aplicar la salida en un entorno productivo.

### Paso 4 — Guiar el despliegue por fases

Los comandos completos están en `DEPLOYMENT_GUIDE.md`. Define la región y el entorno una sola vez y usa el mismo `EnvironmentName` en los Skills 02 y 03:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
export LAMBDA_CODE_BUCKET=<BUCKET_DEL_CODIGO>
```

El orden importa, porque cada plantilla importa exportaciones de la anterior: **VPC, RDS y SSM (Skill 02) → secreto JWT en SSM → authorizer → fase 0 → fases 1 a N**.

1. Despliega los stacks del Skill 02 con su guía.
2. Guarda el secreto JWT cifrado en SSM. Debe ser el mismo del monolito; exporta `JWT_SECRET_KEY` en tu terminal y no lo escribas en archivos:

   ```bash
   aws ssm put-parameter --name "/$ENVIRONMENT/jwt-secret" --value "$JWT_SECRET_KEY" \
     --type SecureString --overwrite --region "$AWS_REGION"
   ```

3. Instala las dependencias en `authorizer/` y despliega `template-authorizer.yaml` (stack `$ENVIRONMENT-authorizer`) con `sam deploy --resolve-s3`, que empaqueta el código y lo sube a S3. El parámetro `JWTSecretKey` se lee de SSM con `aws ssm get-parameter --with-decryption`.
4. Despliega la fase 0, `template-api-gateway.yaml` (stack `$ENVIRONMENT-api`), con `MonolithURL=<URL_DE_TU_MONOLITO>`.
5. Registra la IP privada del monolito en el grupo de destino `<ENTORNO>-monolith-tg` del NLB (`aws elbv2 register-targets`) y comprueba su salud. La comprobación usa la ruta `/health` (ver «Limitaciones»).
6. Prueba la fase 0 con los `curl` de la guía (endpoint público, endpoint protegido y logout con token revocado). Cuando el desarrollador tenga el código de un módulo en S3, avanza de fase como se explicó en el Paso 3.

---

## Limitaciones

- **No despliega ni verifica un despliegue.** Las plantillas se validan con `cfn-lint` (y las del API de las fases 0 a N y las de cómputo, también con `sam validate --lint`); ninguna prueba las despliega.
- **El código de las funciones lo aporta el desarrollador.** Las plantillas de fase reciben el código desde S3 (`LambdaCodeBucket` y `<Modulo>CodeKey`); el Skill no lo genera ni lo empaqueta. Los permisos que el manifiesto no revela (por ejemplo, SES) los agrega el desarrollador al rol de cada función.
- **Los endpoints `fargate` y `app_runner` quedan en el monolito** dentro de las plantillas del API (su `deferred_target` se registra en `routing-rules.json`) y se enrutan cambiando `MonolithURL`. La integración del API con esos servicios queda diferida (P-8). El Skill no aloja el monolito en Fargate ni en App Runner.
- **No genera ningún pipeline de CI/CD** (P-13). El rollback es una plantilla que cualquier pipeline puede desplegar; la guía explica cómo invocarla.
- **Revocación de tokens.** El Skill define el contrato de escritura de la tabla, pero no lo implementa: el monolito de referencia no escribe en ella (ver Paso 3). El modo de falla por defecto es `fail-open` (P-12), con el riesgo descrito, y un token revocado se acepta hasta que expire la caché del authorizer. Un token sin `jti` no se puede revocar.
- **Un token sin `exp` se acepta.** El authorizer exige firma, algoritmo HS256 y expiración válida cuando el token trae `exp`, pero no exige que lo traiga. El monolito de referencia siempre emite `exp`. El authorizer asume los claims que emite el monolito (`sub`, `rol`, `email` y `jti`).
- **CORS y `OPTIONS` no se tratan.** Si el frontend corre en otro origen, hay que añadirlos al API; los orígenes permitidos de las subidas de archivos son del Skill 04. Por eso GAP-08 queda `parcial`.
- **Sin registro de ejecución ni de acceso** en la etapa del API (ver Paso 3, punto 7). El trazado X-Ray sí está activo.
- **La comprobación de salud del NLB usa `/health`.** El monolito de referencia no define esa ruta: añádela al monolito o ajusta la comprobación en la plantilla, o los destinos quedarán no saludables.
- **Tamaño de las plantillas.** `aws cloudformation deploy` sin bucket de S3 admite plantillas de hasta 51 200 bytes; las plantillas de fase crecen con cada módulo migrado. La guía usa `sam deploy --resolve-s3`.
- **El nombre de la etapa y la URL del monolito están validados**, pero la URL por defecto es un valor de ejemplo que no existe.
- **No incluye cifras de costo.** Los precios dependen de la región y del uso: consulta la calculadora de precios de AWS.

**Brechas de la Matriz de Brechas que aborda.** GAP-01 (routing manual: un método por endpoint en el API), GAP-03 (revocación de tokens, `fail-open`) y GAP-08 (CORS y seguridad de API Gateway: aquí solo el authorizer). Los tres tienen estado máximo `parcial`: lo anterior es la cobertura prevista, y el cierre lo mide el Medidor de MET-2, no esta documentación.

Las capacidades de «Qué hace» tienen pruebas en `scripts/tests/` (`test_s03_*.py` en el repositorio de desarrollo). Las pruebas de las plantillas comprueban su estructura (`cfn-lint`, `sam validate --lint`, recursos, parámetros y destinos de cada endpoint), no el comportamiento desplegado: antes de desplegar, revisa en las plantillas los permisos de IAM, la caché del authorizer, las comprobaciones de salud y los parámetros de cada función.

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

- `template-api-gateway.reference.yaml`: la fase 0 del Monolito_Referencia.
- `template-api-phase.reference.yaml`: la fase 2 del Monolito_Referencia; ilustra las plantillas de `phases/` y de `rollback/`.
- `template-authorizer.reference.yaml`: el authorizer y la tabla de revocación.
- `template-fargate.reference.yaml` y `template-app-runner.reference.yaml`: las plantillas de cómputo, generadas con un manifiesto que tiene endpoints `fargate` y `app_runner`.

---

## Prerrequisitos

- Python 3.9 o superior instalado en el sistema
- `migration-manifest.json` generado por el Skill 01
- El generador no requiere dependencias externas (solo biblioteca estándar) ni credenciales de AWS
- Para desplegar, el desarrollador necesita SAM CLI, la CLI de AWS con credenciales, los stacks del Skill 02 y el monolito accesible desde la VPC (por ejemplo en EC2 o ECS) para registrarlo en el NLB

---

## Integración con otros Skills

### Consume desde el Skill 01
- `migration_sequence`: orden de migración de los módulos
- `modules[*].name`, `modules[*].url_prefix` y `modules[*].endpoints[*]` (`path`, `method`, `auth_required`, `compute_target`, `requires_architectural_transformation` y `anti_patterns`)

### Consume desde el Skill 02
- Exportaciones `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2` y `-LambdaSG`, y parámetros de SSM `/<ENTORNO>/db/proxy-endpoint`, `/db/name` y `/db/secret-arn` (los usan las plantillas de despliegue, no el generador)

### Exporta para otros stacks
- Stack del authorizer: `<ENTORNO>-AuthorizerFunctionArn`, `-TokenBlacklistTableName` y `-TokenBlacklistTableArn`.
- Stack del API: `<ENTORNO>-ApiId`, `-ApiGatewayUrl`, `-VpcLinkId`, `-AuthorizerId` y `-<Modulo>FunctionName` por cada función de módulo.

Otros stacks (por ejemplo, los de los Skills 04 y 05) pueden importar estas exportaciones. Este Skill no genera las funciones de los módulos: las aporta el desarrollador. La función de subida de archivos que usa `--uploads-integration uploads` es la del Skill 04, cuyo ARN se pasa en `UploadsFunctionArn`.

---

## Troubleshooting

### El authorizer niega todas las peticiones (403)

**Causa:** el secreto JWT del authorizer es distinto del que usa el monolito para firmar.

**Solución:** guarda en SSM el mismo valor del monolito, despliega de nuevo el stack del authorizer y comprueba que el cliente envía `Authorization: Bearer <token>`. Sin ese encabezado, API Gateway responde 401 sin invocar al authorizer.

### Los endpoints al monolito devuelven 504

**Causa:** el VPC Link no alcanza el monolito a través del NLB.

**Solución:** verifica con `aws elbv2 describe-target-health` que el grupo de destino `<ENTORNO>-monolith-tg` tiene destinos registrados y sanos (la comprobación usa `/health`) y que los grupos de seguridad del monolito admiten el tráfico del NLB.

### El despliegue del API falla al crear la etapa

**Causa probable:** la cuenta no tiene el rol de CloudWatch Logs de API Gateway y se activó el registro de ejecución o de acceso. Las plantillas de este Skill no lo activan: si lo añadiste, configura antes el rol a nivel de cuenta.

### El rollback falla al eliminar una exportación

**Causa:** otro stack importa `<ENTORNO>-<Modulo>FunctionName`.

**Solución:** haz que ese stack deje de importar la exportación y vuelve a desplegar el rollback.

### DynamoDB limita las lecturas del authorizer

**Causa:** demasiadas lecturas concurrentes.

**Solución:** la tabla ya usa capacidad bajo demanda. Comprueba que la caché del authorizer está activa (`AuthorizerResultTtlInSeconds` mayor que 0).

---

## Referencias

- [AWS API Gateway VPC Links](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-private-integration.html)
- [Lambda Authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html)
- [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html)
- [Strangler Fig Pattern](https://martinfowler.com/bliki/StranglerFigApplication.html)
- [PyJWT Documentation](https://pyjwt.readthedocs.io/)

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia

---

## Output generado

```
<output_dir>/
├── template-api-gateway.yaml      # Fase 0: todo al monolito, con VPC Link y NLB
├── template-authorizer.yaml       # Lambda Authorizer y tabla DynamoDB de revocación
├── authorizer/                    # Código del authorizer
│   ├── lambda_function.py
│   └── requirements.txt
├── phases/
│   └── template-api-phase-<k>.yaml                # Fase k = 1..N (N = módulos de migration_sequence)
├── rollback/
│   └── template-api-phase-<k>-without-<modulo>.yaml   # Una por cada par (k, módulo migrado en k)
├── routing-rules.json             # Destino de cada endpoint en cada fase (versión 1.1.0)
└── DEPLOYMENT_GUIDE.md            # Guía de despliegue, avance de fase y rollback
```

El Skill crea exactamente estos archivos y ningún otro, salvo la carpeta `compute/`. Para el Monolito_Referencia son 26: las 6 rutas fijas del árbol (la fase 0 es `template-api-gateway.yaml`), 5 plantillas de fase y 15 de rollback (5 + 4 + 3 + 2 + 1, con los módulos `auth`, `clientes`, `servicios`, `reportes` y `transacciones`). La carpeta `compute/` solo existe si el manifiesto tiene endpoints con destino `fargate` o `app_runner`: contiene `template-fargate.yaml` si hay endpoints `fargate` y `template-app-runner.yaml` si hay endpoints `app_runner` (con el manifiesto de tres destinos de las pruebas son 28 archivos). Con el Monolito_Referencia no se crea. No modifica ningún archivo del monolito.
