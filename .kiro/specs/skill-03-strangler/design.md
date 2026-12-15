# Documento de Diseño Técnico — Skill 03: Orquestador de Coexistencia Strangler Fig

**Feature:** `skill-03-strangler`  
**Versión:** 1.1.0  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, Amazon Web Services Colombia  

---

## Overview

El Skill 03 genera la infraestructura con la que un monolito Flask y las funciones Lambda de los módulos que se migran conviven detrás de un mismo API Gateway, fase por fase. Lee el `migration-manifest.json` del Skill 01, que solo lee, y escribe seis grupos de archivos: el Authorizer JWT con su tabla DynamoDB de revocación (`template-authorizer.yaml` y `authorizer/`); la plantilla del API de la fase 0 (`template-api-gateway.yaml`, todo al monolito); una plantilla del API por cada fase de 1 a N (`phases/`), con las funciones Lambda de los módulos migrados hasta esa fase; una plantilla de rollback por cada par de fase y módulo migrado (`rollback/`); las plantillas de Fargate y de App Runner (`compute/`), solo si el manifiesto tiene endpoints con ese destino; y `routing-rules.json` y `DEPLOYMENT_GUIDE.md`.

El Skill genera archivos y no actúa sobre AWS. No despliega, no llama a AWS, no aloja el monolito en Fargate ni en App Runner (decisión P-8), no genera ni empaqueta el código de negocio de las funciones (ALC-X), no genera la definición de ningún pipeline de CI/CD (decisión P-13) y no crea alarmas, tableros ni filtros de métricas, que son del Skill 05 (decisión P-1). Quien despliega las plantillas, sube el código de las funciones a S3, escribe en la tabla de revocación y avanza o revierte las fases es el desarrollador, con la guía que el Skill genera.

Se distribuye como paquete instalable en Kiro IDE siguiendo el estándar agentskills.io. Su script de entrada es `scripts/generate_strangler.py`, que importa por la ruta de su propia carpeta dos módulos hermanos (`phase_builder.py`, con las funciones por módulo, el API por fase y el rollback, y `compute_templates.py`, con Fargate y App Runner), de modo que el Skill funciona copiado solo a `.kiro/skills/skill-03-strangler/` sin importar código de otro Skill. El Generador usa únicamente la biblioteca estándar de Python 3.9 o superior (`json`, `re`, `sys`, `argparse`, `pathlib`, `dataclasses`, `textwrap`, `hashlib`, `datetime`, `urllib.parse` y `unicodedata`) y escribe las plantillas como texto: `phase_builder.py` trae un serializador YAML mínimo, de modo que no necesita PyYAML. El código del Authorizer (`authorizer/lambda_function.py`) lo ejecuta Lambda y usa PyJWT 2.8.0 y boto3 1.34.0, que el desarrollador instala con el `requirements.txt` generado. Flask-JWT-Extended, cfn-lint, Hypothesis y las demás bibliotecas solo las usan las pruebas (`requirements-dev.txt`).

Este documento describe el Skill tal como está en la versión 1.1.0, la que declara `metadata.version` de su `SKILL.md`. Sus requisitos están en `requirements.md` de esta carpeta. Donde el diseño de la especificación `skills-anteproyecto-compliance` (sección «Skill 03 — Orquestador de coexistencia Strangler Fig», decisiones D-n y propiedades) difiere del código, este documento registra lo que el código hace; la sección «Hechos de la versión 1.1.0» enumera esas diferencias.

Los resultados concretos sobre el monolito de referencia *Taller PyME* (verificados ejecutando el Generador con las opciones por defecto en una carpeta temporal) son:

- **5 fases** de migración (N = 5), más la fase 0, en el orden `auth`, `clientes`, `servicios`, `reportes` y `transacciones`. La fase k tiene k funciones Lambda, porque los 29 endpoints son `lambda`.
- **15 plantillas de rollback**: 5 + 4 + 3 + 2 + 1, una por cada fase y módulo migrado en ella.
- **26 archivos** generados: 6 fijos, 5 plantillas de fase y 15 de rollback. No hay plantillas de Fargate ni de App Runner. Con el manifiesto de tres destinos (`fixtures/manifest-three-targets.json`: 26 endpoints, de ellos 21 `lambda`, 2 `fargate` y 3 `app_runner`) son **28**.
- **29 destinos por fase** en `routing-rules.json`: 5 endpoints públicos (`register`, `login` y los tres `GET` de `servicios`) y 24 protegidos.
- La plantilla de la fase 0 tiene 63 recursos (30 `Method`: 29 endpoints y la ruta comodín) y la de la fase 2 tiene 69, porque añade dos funciones, dos roles y dos permisos. La de la fase 5 mide **43 794 bytes** (UTF-8, saltos LF).

Brechas que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`) asigna a este Skill, con el estado máximo que puede alcanzar cada una: GAP-01 (enrutamiento manual con `if/elif`, `parcial`), GAP-03 (revocación de tokens, `parcial`) y GAP-08 (CORS y seguridad del API, `parcial`). Usan la numeración de `GAP_ANALYSIS.md` y el catálogo conserva sus 14 brechas (decisión P-7). Los tres topes significan que la cobertura es prevista y no un cierre: el Skill genera el API con un método por endpoint, pero el código de los handlers es del desarrollador (GAP-01); el Skill solo lee la tabla de revocación, y quien escribe en ella y decide entre fail-open y fail-closed es la aplicación (GAP-03); y el Skill no trata CORS, WAF ni límites de uso, y los orígenes de las subidas dependen del Skill 04 (GAP-08).

### Hechos de la versión 1.1.0

Estos hechos se comprobaron contra el código de `skills/skill-03-strangler/scripts/` y ejecutando el Generador sobre el monolito de referencia y sobre el manifiesto de tres destinos en carpetas temporales fuera del repositorio. Sustituyen lo que el diseño de `skills-anteproyecto-compliance` diga en contra.

| # | Hecho | Dónde está | Relación con el diseño de skills-anteproyecto-compliance |
|---|---|---|---|
| H-1 | El Authorizer valida la firma, que el algoritmo sea HS256 y la expiración (`exp`). Un token sin `exp` se acepta, porque PyJWT solo exige `exp` si se pide con `options={'require': [...]}`: es una limitación declarada en la guía y no afecta al monolito de referencia, que siempre emite `exp`. La tabla de revocación `<ENTORNO>-token-blacklist` usa `token_jti` (String, clave HASH) y TTL en `expires_at`. El `Allow` cubre toda la etapa, `<api>/<etapa>/*/*` (D-14), porque la caché del Authorizer reutiliza la política de la primera petición con un token; el `Deny` conserva `Resource: '*'`. | `AuthorizerCodeGenerator.generate_handler` (`decode_jwt`, `allow_resource`, `deny_policy`) y `AuthorizerTemplateGenerator.generate` | Precisa «se mantiene la verificación de `exp`»: la verificación existe, pero `exp` no es obligatorio. La Propiedad 16 se formula sobre tokens que traen `exp`, los que emite el monolito. |
| H-2 | El modo de falla de la revocación es `REVOCATION_FAIL_MODE`: `open` por defecto (P-12) y `closed` opcional. Un valor ausente, vacío o desconocido se comporta como `open` (el desconocido registra además un `WARNING` al cargar la función). El fallo se registra con nivel `ERROR`: huella SHA-256 de 8 caracteres hexadecimales del `jti`, tipo del error (clase y código de AWS), modo y acción; nunca el token ni el secreto. | `is_token_revoked`, `token_fingerprint`, `describe_error` en el código del Authorizer | Precisa R8.5: el diseño fijaba el modo y no el contenido del registro. |
| H-3 | El cliente de DynamoDB usa `connect_timeout=1`, `read_timeout=1` y un reintento en modo `standard`. Peor caso de una consulta: 2 intentos × (1 s + 1 s) + 1 s de espera = 5 s. El `Timeout` de la función es de 8 s, con 3 s de margen para resolver el DNS (que `connect_timeout` no cubre) y devolver la política. Motivo: los valores por defecto de botocore son 60 s para conectar y 60 s para leer, y con `Timeout: 5` ni `open` ni `closed` se aplicarían ante una caída, porque la función agotaría su tiempo antes de que saltara la excepción. | Constantes `DYNAMODB_*` del código del Authorizer y `Globals.Function.Timeout` de la plantilla | Nuevo: el diseño no fijaba los tiempos y la versión 1.0.0 usaba los valores por defecto de botocore con `Timeout: 5`. |
| H-4 | El rol del Authorizer tiene una sola política propia, `ReadRevocationTable`, con `dynamodb:GetItem` sobre el ARN de la tabla. La función declara `Tracing: Active`; SAM agrega por su cuenta la política administrada de ejecución básica (registros) y la de escritura de X-Ray. | `AuthorizerTemplateGenerator.generate` (recurso `AuthorizerFunction`) | Concreta «rol con permisos mínimos» y `Tracing: Active` (R10.5, R28.3). La versión 1.0.0 usaba la plantilla de política `DynamoDBReadPolicy` de SAM, que concede varias acciones de lectura. |
| H-5 | La etapa del API activa `TracingEnabled: true` y las métricas (`MetricsEnabled: true`). No activa registro de ejecución ni de acceso, y ninguna plantilla declara `AWS::ApiGateway::Account`: la cuenta del usuario no tiene el rol de CloudWatch de API Gateway configurado (`aws apigateway get-account` no devuelve `cloudwatchRoleArn`) y activar el registro falla con «CloudWatch Logs role ARN must be set in account settings». `DataTraceEnabled` registraría además los cuerpos de las peticiones, con las contraseñas del login. | `PhaseApiBuilder.render` (recurso `ApiStage`) | Nuevo: el diseño solo pedía `TracingEnabled: true`. La plantilla de 1.0.0 activaba `LoggingLevel: INFO`, `DataTraceEnabled: true` y un registro de acceso. |
| H-6 | `routing-rules.json` 1.1.0 es aditivo: conserva el formato 1.0.0 y añade `_warning`, `uploads_integration` y, por fase, `migrated_modules`, `endpoint_routes` y `catch_all`. `routes` sigue siendo la vista gruesa por prefijo de módulo; la tabla de destinos por endpoint es `endpoint_routes`, y la plantilla de la fase se construye con esa misma tabla. | `RoutingRulesGenerator.generate` y `phase_builder.endpoint_routes` | Sustituye el ejemplo de la sección «`routing-rules.json` (Skill 03)» del diseño de compliance, donde `routes` listaba un endpoint por entrada y no había `endpoint_routes`. |
| H-7 | Los nombres de etapa cumplen `^[A-Za-z0-9_-]{1,128}$` (la regla oficial de API Gateway) y `--monolith-url` es una URL `http` o `https` con host. Un valor inválido de `--api-stage`, `--monolith-url` o `--uploads-integration` termina con código 4 sin escribir archivos, antes de leer el manifiesto. | `PhaseApiOptions.__post_init__` y `main` | Amplía los códigos 0, 1 y 2 del diseño con el 4. El código 3, que el docstring de 1.0.0 documentaba como «error de escritura» sin que ninguna ruta lo emitiera, se retiró. |
| H-8 | `fargate` y `app_runner` quedan diferidos (P-8): sus plantillas se generan, pero los endpoints con esos destinos siguen en el monolito dentro del API. La de Fargate incluye un NLB interno propio con su listener (sin él, ECS rechaza el servicio) y un grupo de seguridad de servicio que admite solo el puerto del contenedor desde el CIDR de la VPC; la de App Runner incluye un conector de VPC. Permisos mínimos: las acciones de ECR sobre el ARN del repositorio, salvo `ecr:GetAuthorizationToken` (en `iam_no_resource_level.json`, verificado con `AmazonECSTaskExecutionRolePolicy`); `ecr:DescribeImages` solo en el rol de acceso de App Runner (verificado con `AWSAppRunnerServicePolicyForECRAccess`); y X-Ray en el rol de instancia de App Runner, la única salida del «únicamente» de R12.5. cfn-lint da `W3697` en `AWS::AppRunner::*` y se tolera. | `compute_templates.py` | Amplía C03.4: el diseño listaba un grupo de destino sin balanceador y no preveía el conector de VPC ni los permisos de X-Ray y de `ecr:DescribeImages`. |
| H-9 | La plantilla de la fase 5 del monolito de referencia mide 43 794 bytes con LF (44 962 con CRLF). `aws cloudformation deploy` sin bucket de S3 admite hasta 51 200 bytes; la guía usa `sam deploy --resolve-s3` y declara el límite, porque la plantilla crece con cada módulo migrado. | `generate_deployment_guide` (limitación 1) | Nuevo. |
| H-10 | Contrato de pruebas: las pruebas del Skill están en `skills/skill-03-strangler/scripts/tests/` (archivos `test_s03_*.py`, con `s03_support.py`, `conftest.py` y `fixtures/manifest-three-targets.json`). Las propiedades 16 a 20 de la especificación de cumplimiento se ejercitan allí, la simulación de la caché de API Gateway está en `skills/_test_support/apigw.py` y los exports entre plantillas los verifica `skills/_test_support/test_cross_skill_contracts.py`. | Sección «Testing Strategy» | Amplía la tabla «Estrategia de pruebas y puerta de salida (Skill 03)» con `test_s03_cli_inputs.py`, `test_s03_reference_templates_in_sync.py` y `test_s03_versions.py`. |
| H-11 | La Matriz_Brechas fija `max_status: parcial` para GAP-01, GAP-03 y GAP-08: la cobertura es prevista, no un cierre. | `docs/MATRIZ_BRECHAS.json` | Amplía la regla del diseño de compliance, que fijaba el tope `parcial` solo para GAP-03 y GAP-14 porque exigen una decisión humana (R16.7): la matriz lo fija también para GAP-01 y GAP-08. |
| H-12 | El balanceador hacia el monolito es un NLB interno (`Type: network`), con un grupo de destino de tipo IP en el puerto 5000 y comprobación de salud HTTP en `/health`. El monolito de referencia no define esa ruta y la guía lo declara como limitación (hay que añadirla o ajustar la comprobación). El valor por defecto de `--monolith-url` es `http://internal-monolith-nlb.local`, que no existe: la guía manda sustituirlo. | `PhaseApiBuilder._api_resources`, `DEFAULT_MONOLITH_URL` | Nuevo: la versión 1.0.0 lo llamaba ALB. |
| H-13 | La versión que declara el código es 1.1.0 (`SKILL_VERSION`, que la guía imprime como «Skill Version»), y `test_s03_versions.py` la compara con `metadata.version` de `SKILL.md`. `ROUTING_RULES_VERSION` (1.1.0) es la versión del formato de `routing-rules.json` y evoluciona por separado. | `generate_strangler.py` | Nuevo. |

### Decisiones de diseño

Cada decisión indica la alternativa descartada y la cláusula que la motiva. Los números D-n y los R<n> de la columna Cláusula son los de `skills-anteproyecto-compliance`; la tabla «Trazabilidad con skills-anteproyecto-compliance» de `requirements.md` los traduce a los criterios de este spec.

| # | Decisión | Alternativas descartadas | Motivo | Cláusula |
|---|---|---|---|---|
| D-4 | El API se genera con recursos nativos `AWS::ApiGateway::*`, `Transform: AWS::Serverless-2016-10-31` y funciones `AWS::Serverless::Function`. El despliegue usa el id lógico `ApiDeployment<hash8>`, donde `hash8` son los 8 primeros caracteres hexadecimales del SHA-256 del conjunto ordenado de método, ruta, autorización y destino de cada endpoint (y del comodín), y depende de todos los `Method`. Así cada fase fuerza un despliegue nuevo de la etapa de forma determinista, y dos fases con el mismo conjunto de rutas comparten el id. | `AWS::Serverless::Api` con OpenAPI incrustado | La estructura nativa ya se desplegó en el experimento previo del proyecto (`experiment/treatment-3/DEPLOYMENT_SUCCESS_REPORT.md`) y cfn-lint valida cada recurso; un OpenAPI incrustado solo falla al desplegar y pone en riesgo la tasa de desplegabilidad al primer intento. | OE3, OE4, R10 |
| D-5 | La plantilla de la fase k es autocontenida: API, authorizer importado y funciones de los módulos migrados hasta k. Pasar de k a k+1 es desplegar la plantilla k+1 sobre el mismo stack. El rollback del módulo m es `render(S_k \ {m})`, la fase k con m sin migrar, y su resultado depende solo del conjunto de módulos, de modo que es idempotente. La información de fase y de módulo viaja solo en comentarios YAML. | Un stack por módulo; el rollback como parche de la plantilla | Cumple «el único cambio es desplegar la plantilla siguiente» (R10.4) y convierte R11.1 a R11.3 en propiedades de una función pura, verificables con Hypothesis. | PLA, R10.4, R11 |
| D-6 | El destino del endpoint con `requires_architectural_transformation` en un módulo migrado es, por defecto, la función del módulo. La opción `--uploads-integration uploads` lo envía a la función del Skill 04 mediante el parámetro `UploadsFunctionArn`. | Fijar siempre el destino a la función del Skill 04 | R10.3 admite tres destinos; el valor por defecto deja el handler del adjunto en el módulo y no acopla el Skill 03 con el Skill 04. | R10.3 |
| D-7 | El código de las funciones por módulo se referencia con `CodeUri` en forma de objeto S3 (`Bucket`, `Key`) cuyos valores son los parámetros `LambdaCodeBucket` y `<Modulo>CodeKey`, sin valor por defecto; `Handler` también es parámetro. El Skill no genera ni empaqueta handlers. | Generar un esqueleto de handler; empaquetar el código | ALC-X prohíbe refactorizar la lógica de negocio. Los handlers los aporta y empaqueta el desarrollador (en el experimento previo, `experiment/treatment-3/package_lambdas.py`, que es una herramienta del experimento y no un Skill). | ALC-X, R10.1 |
| D-13 | Las plantillas marcan como públicos (`AuthorizationType: NONE`) exactamente los endpoints con `auth_required = false`. El resto lleva el authorizer (`CUSTOM`), también la ruta comodín. | Poner el authorizer en `{proxy+}` y dejar el login detrás de él (comportamiento de 1.0.0) | Corrige la prueba que estaba marcada `xfail` y convierte R9.1 en una propiedad del manifiesto. | OG, R9 |
| D-14 | La política `Allow` del Authorizer cubre todas las rutas de la etapa (`arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/*/*`) y el `Deny` conserva `Resource: '*'`. | Política limitada al `methodArn` de la petición (comportamiento de 1.0.0) | Con la caché del authorizer activa, una política de una sola ruta niega al mismo token en las demás rutas. El Authorizer decide por token y no por ruta, así que la política amplia mantiene la decisión efectiva igual con y sin caché. | OG, R9.3 |
| D-16 | Los timestamps de generación aparecen solo en líneas que empiezan por `Fecha de generación:`, y solo `DEPLOYMENT_GUIDE.md` la tiene; lleva la fecha (UTC) y no la hora. La prueba de determinismo las elimina antes de comparar. | Eliminar todas las fechas de los archivos | Mantiene la trazabilidad de la guía y hace comprobable la reproducibilidad con una sola expresión regular. | OE4, R27.1 |
| D-18 | La advertencia de revisión profesional y la nota de dependencia de servicios propietarios se escriben con el bloque común `# BEGIN common:professional-review` ... `# END common:professional-review`, copiado en los tres scripts. Van en cada plantilla (primer comentario), en la guía (advertencia y nota) y en `routing-rules.json` (campo `_warning`). | Una sola advertencia en la guía; importar el bloque desde una biblioteca común | La advertencia debe estar en cada archivo que sea plantilla, guía o informe, y un Skill instalado solo no puede importar código de otro. | ETI, R28.4, R28.5 |

---

## Architecture

El script `generate_strangler.py` valida las opciones, carga el manifiesto, construye en memoria todos los archivos y solo entonces los escribe. Todo lo que puede fallar (opciones, manifiesto y plantillas) se comprueba antes de crear el directorio de salida, de modo que un error no deja archivos a medias.

```mermaid
flowchart TD
    CLI["main()\nargparse\nvalida --api-stage, --monolith-url y --uploads-integration (código 4)\ncomprueba que existe el manifiesto (código 1)"]
    ML["ManifestLoader\ncarga el manifiesto y valida sus claves (código 2)"]
    BP["build_plan\nconstruye en memoria todos los archivos\nun manifiesto que no se puede expresar como plantillas: código 2"]
    AZ["C03.1 Authorizer\nplantilla y código"]
    PH["C03.3 PhaseApiBuilder\nfase 0 y fases 1 a N\nC03.2 ModuleFunctionBuilder"]
    RB["C03.5 RollbackBuilder\nuna plantilla por fase y módulo migrado"]
    CT["C03.4 ComputeTemplateBuilder\nFargate y App Runner si el manifiesto los requiere"]
    RR["RoutingRulesGenerator\nrouting-rules.json 1.1.0"]
    GD["generate_deployment_guide"]
    WR["Escritura\nUTF-8 sin BOM, LF"]
    OUT["Directorio de salida\n26 archivos para el monolito de referencia"]

    CLI --> ML
    ML --> BP
    BP --> AZ
    BP --> PH
    PH --> RB
    BP --> CT
    BP --> RR
    RR --> GD
    AZ --> WR
    RB --> WR
    CT --> WR
    GD --> WR
    WR --> OUT
```

### Principios arquitectónicos del script

1. **Sin dependencias externas:** el Generador usa exclusivamente la biblioteca estándar de Python 3.9+.
2. **Solo lectura del manifiesto:** el Generador no abre conexiones de red ni de base de datos, no llama a AWS y no lee el monolito. Solo lee el manifiesto y escribe bajo `--output`.
3. **Nada se escribe antes de validar:** las opciones, el manifiesto y las plantillas se resuelven en memoria (`build_plan`) antes de crear el directorio de salida.
4. **Funciones puras por conjunto de módulos:** `PhaseApiBuilder.render(migrated)` depende solo del conjunto de módulos migrados. El mismo conjunto da el mismo texto, byte a byte, sin fechas ni números de fase (D-5).
5. **Una sola tabla de destinos:** `endpoint_routes` alimenta tanto a `routing-rules.json` como a las plantillas, de modo que el archivo y la plantilla no pueden discrepar.
6. **Salida determinista:** mismo manifiesto y mismas opciones dan los mismos archivos, salvo la línea `Fecha de generación:` de la guía (D-16). Los archivos se escriben en UTF-8 sin BOM y con finales de línea LF.
7. **Skill independiente:** los módulos hermanos se importan por la ruta de la propia carpeta del script (un script de entrada por Skill y la lógica nueva en módulos hermanos, D-3), y los bloques comunes se copian (D-18) en lugar de compartirse.

---

## Components and Interfaces

El diseño de `skills-anteproyecto-compliance` nombra los componentes C03.1 a C03.5. La guía de despliegue y `main` forman parte de C03.1 y C03.3, y no tienen identificador propio.

### C03.1 — Authorizer (`generate_strangler.py`)

**Responsabilidad:** generar la función Lambda de autorización JWT y su tabla DynamoDB de revocación, de modo que un token que emite el monolito sirva en las rutas migradas y un token revocado se niegue.

**Salida:** `template-authorizer.yaml`, `authorizer/lambda_function.py` y `authorizer/requirements.txt` (`PyJWT==2.8.0` y `boto3==1.34.0`).

**`AuthorizerTemplateGenerator.generate()`** escribe una Plantilla SAM con la advertencia de revisión profesional como primer comentario:

| Elemento | Qué define |
|---|---|
| Parámetros | `EnvironmentName` (`taller`), `JWTSecretKey` (`NoEcho`, sin valor por defecto), `RevocationFailMode` (`open` o `closed`, por defecto `open`) y `LogRetentionDays` (7 por defecto) |
| `Globals.Function` | `python3.11`, `Timeout: 8`, `MemorySize: 256`, `x86_64` |
| `AuthorizerFunction` | Nombre `${EnvironmentName}-jwt-authorizer`, `CodeUri: ./authorizer/`, `Handler: lambda_function.lambda_handler`, `Tracing: Active`; variables `JWT_SECRET_KEY`, `BLACKLIST_TABLE_NAME`, `REVOCATION_FAIL_MODE` y `LOG_LEVEL` (`INFO`); la política `ReadRevocationTable` (H-4) |
| `TokenBlacklistTable` | `${EnvironmentName}-token-blacklist`, `PAY_PER_REQUEST`, clave `token_jti` (String, HASH) y TTL en `expires_at` |
| `AuthorizerLogGroup` | `/aws/lambda/<función>` con retención `LogRetentionDays` |
| Salidas | `AuthorizerFunctionArn`, `TokenBlacklistTableName` y `TokenBlacklistTableArn`, exportadas como `${EnvironmentName}-<salida>` |

**`AuthorizerCodeGenerator.generate_handler()`** escribe `lambda_function.py`. La función `lambda_handler` sigue estos pasos y cualquier paso que falla devuelve `Deny`:

1. `extract_token` toma el token de `Authorization: Bearer <token>`; sin él, `Deny`.
2. `decode_jwt` llama a `jwt.decode(token, JWT_SECRET, algorithms=['HS256'], options={'verify_exp': True})`: rechaza la firma alterada, otro algoritmo (incluido `none`) y el token vencido. No exige `exp` (H-1).
3. `allow_resource(methodArn)` reduce el ARN del método a `arn:<partición>:execute-api:<región>:<cuenta>:<api>/<etapa>/*/*` (D-14). Devuelve `None`, y el handler `Deny`, si el ARN no tiene la forma esperada o si algún componente está vacío o lleva comodines.
4. `is_token_revoked(jti)` consulta la tabla con `get_item(Key={'token_jti': jti})`. Sin `jti` devuelve `False` sin consultar. Si la consulta falla, registra el fallo (H-2) y devuelve `True` con `closed` y `False` con `open`.
5. `generate_policy` devuelve `Allow` con `principalId` igual a `sub` y `context` con `userId`, `userEmail` y `userRole` (el claim `rol`, `tecnico` si falta). El `Deny` lleva siempre `Resource: '*'`.
6. Una excepción no prevista devuelve `Deny` y se registra con nivel `ERROR`.

| Situación | Decisión |
|---|---|
| Sin cabecera `Authorization` o sin la forma `Bearer <token>` | `Deny` |
| Firma alterada, otra clave, algoritmo distinto de HS256 o token vencido | `Deny` (sin consultar la tabla, en cualquier modo) |
| `methodArn` con forma inesperada | `Deny` |
| `jti` en la tabla de revocación | `Deny` |
| La consulta a la tabla falla, modo `open` (por defecto) | `Allow`, con el fallo registrado |
| La consulta a la tabla falla, modo `closed` | `Deny`, con el fallo registrado |
| Token válido, sin `jti` o con `jti` que no está en la tabla | `Allow` |

**Tiempos de la consulta (H-3).** El cliente se crea una vez por contenedor, con `connect_timeout=1`, `read_timeout=1` y `retries={'max_attempts': 1, 'mode': 'standard'}`. El peor caso es `intentos × (conexión + lectura) + espera = 2 × (1 + 1) + 1 = 5 s`, y el `Timeout` de la función es de 8 s. Si cambia algún valor hay que cambiar el otro: una prueba lo comprueba.

**Guía.** La guía documenta el contrato de escritura de la tabla (`token_jti`, `expires_at`), el modo de falla por defecto con su riesgo y cómo cambiarlo (`RevocationFailMode=closed`), el retraso de revocación igual al TTL de la caché y que el monolito de referencia guarda sus tokens revocados en un conjunto en memoria que ningún Authorizer puede leer: sin que la aplicación escriba en la tabla, ningún token revocado se niega.

---

### C03.2 — Funciones por módulo (`phase_builder.py`, `ModuleFunctionBuilder`)

**Responsabilidad:** producir, para cada módulo con al menos un endpoint `lambda`, el rol, la función y el permiso de invocación que la plantilla de fase incluye cuando el módulo está migrado (D-7). No genera ni empaqueta el código de la función.

| Elemento | Qué define |
|---|---|
| Identificadores | A partir del nombre del módulo, `<Modulo>Function`, `<Modulo>FunctionRole`, `<Modulo>FunctionInvokePermission`, `<Modulo>CodeKey` y `<Modulo>FunctionName` (por ejemplo `AuthFunction` y `AuthCodeKey`). Si chocan con otro identificador, se les añaden 4 caracteres del hash del módulo. |
| Parámetros comunes | `FunctionRuntime` (`python3.11`), `FunctionMemorySize` (512, de 128 a 10240), `FunctionTimeout` (29, de 1 a 900; 29 s es el límite de integración de API Gateway), `FunctionHandler` (`handler.handler`), `LambdaCodeBucket`, `JWTSecretKey` (`NoEcho`), `DBProxyEndpoint`, `DBName` y `DBSecretArn` (tipo `AWS::SSM::Parameter::Value<String>`, con las rutas `/<entorno>/db/...` de `template-ssm.yaml`), `AttachToVpc` (`true` por defecto) y, solo con un módulo de transformación, `AttachmentsBucketName`. Un parámetro por módulo, `<Modulo>CodeKey`, sin valor por defecto. |
| `Function` | `AWS::Serverless::Function` con `Runtime`, `Handler`, `MemorySize` y `Timeout` desde parámetros, `CodeUri` con `Bucket: LambdaCodeBucket` y `Key: <Modulo>CodeKey`, `Role`, `Tracing: Active`, `Tags` y `VpcConfig` condicionado |
| Variables de entorno | `ENVIRONMENT`, `TOKENS_TABLE` (`Fn::ImportValue` de `${EnvironmentName}-TokenBlacklistTableName`), `DB_PROXY_ENDPOINT`, `DB_NAME`, `DB_SECRET_ARN`, `JWT_SECRET_KEY` y, solo en un módulo con un endpoint de transformación, `S3_BUCKET_ADJUNTOS` |
| Rol | Políticas administradas `AWSLambdaBasicExecutionRole` y `AWSXRayDaemonWriteAccess`, más `AWSLambdaVPCAccessExecutionRole` solo con `AttachToVpc = true`. Política propia: `secretsmanager:GetSecretValue` sobre el ARN de `DBSecretArn`; `dynamodb:GetItem` y `dynamodb:PutItem` sobre `${EnvironmentName}-TokenBlacklistTableArn` solo si algún endpoint del módulo tiene `AP-token-blacklist`; `s3:PutObject` sobre `<bucket>/*` solo con un endpoint de transformación |
| `VpcConfig` | Con `AttachToVpc = true`: `${EnvironmentName}-LambdaSG` y las subredes `${EnvironmentName}-PrivateSubnet1` y `-PrivateSubnet2`, importados de las salidas de `template-vpc.yaml` del Skill 02 |
| Permiso y salida | `AWS::Lambda::Permission` con `Principal: apigateway.amazonaws.com` y `SourceArn` del API; salida `<Modulo>FunctionName` exportada como `${EnvironmentName}-<Modulo>FunctionName` |

Los parámetros comunes y la condición `AttachToVpcCondition` solo existen en las plantillas que tienen al menos una función, porque un parámetro sin uso es un hallazgo de cfn-lint y así la diferencia entre fases se limita a lo que usa la función del módulo. Los permisos que el manifiesto no revela (por ejemplo SES) los agrega el desarrollador, y la guía lo dice.

---

### C03.3 — API por fase (`phase_builder.py`, `PhaseApiBuilder`, `routing-rules.json` 1.1.0)

**Responsabilidad:** producir la plantilla del API de una fase a partir del conjunto de módulos migrados (D-4, D-5, D-13) y la tabla de destinos que comparten la plantilla y `routing-rules.json`.

**Funciones de módulo.** `migration_order(manifest)` devuelve los módulos de `migration_sequence` en el orden del Skill 01 (puntuación de acoplamiento, desempate por nombre, decisión P-14), ignorando los pasos que nombran un módulo que el manifiesto no tiene. `phase_module_sets(manifest)` devuelve `[S_0, ..., S_N]`, donde `S_k` son los k primeros módulos y `S_0` es vacío.

**Regla de destino de un endpoint (`endpoint_routes`).**

| Condición | `target` | `integration_type` | `authorization` |
|---|---|---|---|
| El módulo no está migrado, o el endpoint es `fargate` o `app_runner` | `monolith` | `HTTP_PROXY` | `NONE` si `auth_required` es falso, `CUSTOM` en otro caso |
| El módulo está migrado y el endpoint es `lambda` | `lambda:<módulo>` | `AWS_PROXY` | igual |
| El módulo está migrado, el endpoint es `lambda`, tiene `requires_architectural_transformation` y se pasó `--uploads-integration uploads` | `lambda:uploads` | `AWS_PROXY` | igual |

`deferred_target` vale `fargate` o `app_runner` en un endpoint con ese destino de cómputo, y `null` en los demás.

**`PhaseApiBuilder(manifest, options).render(migrated, comment_lines)`** devuelve el texto de la plantilla del API:

| Elemento | Qué define |
|---|---|
| Parámetros | `EnvironmentName`, `ApiStageName` (el valor de `--api-stage` es su `Default`), `MonolithURL` (el valor de `--monolith-url` es su `Default`), `AuthorizerResultTtlInSeconds` (300, de 0 a 3600), los de C03.2 si hay funciones y `UploadsFunctionArn` solo si algún destino es `lambda:uploads` |
| API y authorizer | `AWS::ApiGateway::RestApi` regional, `Authorizer` de tipo `TOKEN` con `IdentitySource: method.request.header.Authorization` y el TTL de la caché como parámetro, que invoca la función importada de `${EnvironmentName}-AuthorizerFunctionArn`, y su permiso de invocación |
| Acceso al monolito | `VpcLink`, NLB interno `${EnvironmentName}-monolith-nlb` en las subredes privadas importadas, grupo de destino de tipo IP en el puerto 5000 con comprobación de salud HTTP en `/health` (H-12) y listener TCP |
| Rutas | Un `AWS::ApiGateway::Resource` por segmento de ruta del manifiesto y un `AWS::ApiGateway::Method` por cada par distinto de método y ruta, con `AuthorizationType` según D-13 e integración `HTTP_PROXY` hacia `${MonolithURL}<ruta>` por el `VpcLink`, o `AWS_PROXY` hacia la función del módulo (o hacia `UploadsFunctionArn`). Los parámetros de ruta pasan a la integración con el monolito. |
| Ruta comodín | `ANY /{proxy+}` con `CUSTOM` hacia el monolito, para las rutas que el manifiesto no lista |
| Despliegue y etapa | `ApiDeployment<hash8>` (D-4) y una etapa con `TracingEnabled: true` y `MetricsEnabled: true`, sin registro de ejecución ni de acceso (H-5) |
| Funciones | Las de los módulos migrados que tienen función (C03.2) |
| Salidas | `ApiId`, `ApiGatewayUrl`, `VpcLinkId` y `AuthorizerId`, más `<Modulo>FunctionName` por cada función, exportadas como `${EnvironmentName}-<salida>` |

La fase 0 se escribe como `template-api-gateway.yaml` y la fase k como `phases/template-api-phase-<k>.yaml`. El encabezado de cada plantilla lleva la advertencia de revisión profesional, el conjunto de módulos en Lambda y en el monolito, y comentarios con la fase (la información de fase solo puede viajar ahí, D-5).

**Restricciones del manifiesto.** El constructor lanza `ValueError`, que `main` traduce en el código de salida 2, si un segmento de ruta no se puede expresar como recurso de API Gateway (solo letras, números y `. _ ~ : -`, o un parámetro `{nombre}`) o si dos endpoints usan parámetros de ruta con nombres distintos en el mismo nivel, porque API Gateway admite uno solo por nivel. Dos endpoints con el mismo método y la misma ruta comparten el `Method`; manda el primero del manifiesto.

**`RoutingRulesGenerator.generate()`** escribe `routing-rules.json` (formato en *Data Models*). La fase 0 se llama `baseline`; la fase k lleva el nombre del k-ésimo módulo. Usa la misma `endpoint_routes` que `PhaseApiBuilder`, de modo que el archivo y la plantilla coinciden.

**`generate_deployment_guide`.** Escribe la guía con la advertencia de revisión profesional y la nota de dependencia de servicios propietarios, y la línea `Fecha de generación:` como única línea variable. Capítulos: resumen; orden de despliegue (VPC, RDS y SSM del Skill 02, secreto JWT en SSM, Authorizer, API de la fase 0, registro de la IP del monolito en el NLB y URL del API); pruebas de la fase 0; migración por fases (tabla de fases, subida del código a S3 y avance de fase); rollback por módulo; revocación de tokens; plantillas de Fargate y App Runner; costos; limitaciones y advertencias operativas; solución de problemas; limpieza y referencias. Puntos que fija el diseño:

- Región y entorno son variables de los comandos (`$AWS_REGION` y `$ENVIRONMENT`), nunca valores fijos, y la guía no cita archivos ni scripts que no existan.
- El Authorizer y las funciones se despliegan con `sam deploy --resolve-s3`, porque `aws cloudformation deploy` no sube a S3 el código local de `CodeUri`.
- La guía no estima cifras de costos: nombra los cargos y remite a la página de precios de AWS.
- La sección de limitaciones declara el tamaño de las plantillas (H-9), la pérdida de la exportación `<ENTORNO>-<Modulo>FunctionName` al revertir un módulo, la comprobación de salud `/health`, la ausencia de registro de ejecución y de acceso, los tiempos de espera del Authorizer, el diferimiento de Fargate y App Runner, que el Skill no trata CORS ni `OPTIONS`, que un token sin `exp` se acepta y que la ruta comodín envía al monolito lo que el manifiesto no lista.

---

### C03.4 — IaC de Fargate y App Runner (`compute_templates.py`)

**Responsabilidad:** generar la infraestructura de los destinos `fargate` y `app_runner` cuando el manifiesto tiene endpoints con ese destino, de modo que la recomendación del Skill 01 sea ejecutable. No construye la imagen, no escribe secretos, no aloja el monolito (P-8) y no integra el API con estos servicios: esa integración queda diferida.

```python
class ComputeTemplateBuilder:
    @staticmethod
    def targets(manifest) -> list[str]: ...        # destinos presentes: 'fargate' y 'app_runner', en ese orden
    @staticmethod
    def fargate(manifest) -> str: ...              # texto de compute/template-fargate.yaml
    @staticmethod
    def app_runner(manifest) -> str: ...           # texto de compute/template-app-runner.yaml
    @staticmethod
    def omitted_notice(manifest) -> str: ...       # aviso de omisión, o '' si hay algún destino
```

Los métodos son funciones puras. Cada plantilla lleva la advertencia de revisión profesional, un encabezado con los pasos de despliegue y la lista de los endpoints del manifiesto con ese destino, y es una Plantilla SAM.

**`compute/template-fargate.yaml`.**

| Recurso | Qué define |
|---|---|
| Parámetros | `EnvironmentName`, `ImageUri`, `ImageRepositoryArn` y `ContainerPort`, sin valor por defecto; `DesiredCount`, `TaskCpu`, `TaskMemory` y `LogRetentionInDays`; `VPCId`, `VpcCidr` (por defecto `10.0.0.0/16`), `PrivateSubnet1`, `PrivateSubnet2` y `LambdaSG`, con los nombres de las salidas de `template-vpc.yaml` del Skill 02 |
| `Cluster`, `LogGroup` | Clúster ECS `${EnvironmentName}-fargate` y grupo de logs `/ecs/${EnvironmentName}-fargate` |
| `TaskExecutionRole` | Rol de ejecución sin políticas administradas (ver la tabla de permisos) |
| `TaskDefinition` | Fargate, `awsvpc`, imagen y puerto desde parámetros, `Secrets` con los cuatro parámetros SSM de `template-ssm.yaml` y `LogConfiguration` hacia el grupo de logs |
| `ServiceSecurityGroup` | Admite solo TCP al puerto del contenedor desde `VpcCidr`; `LambdaSG` no admite entrada y se conserva para alcanzar el RDS Proxy |
| `LoadBalancer`, `TargetGroup`, `Listener` | NLB interno propio, grupo de destino de tipo IP y listener TCP en el puerto del contenedor |
| `Service` | Servicio Fargate detrás del balanceador (`DependsOn: Listener`), sin IP pública, con interruptor de circuito y retroceso |
| Salidas | `FargateLoadBalancerDns` y `FargateLoadBalancerArn`, exportadas como `${EnvironmentName}-<salida>`, para un VPC Link futuro |

**`compute/template-app-runner.yaml`.**

| Recurso | Qué define |
|---|---|
| Parámetros | `EnvironmentName`, `ImageUri`, `ImageRepositoryArn` y `ContainerPort`, sin valor por defecto; `PrivateSubnet1`, `PrivateSubnet2` y `LambdaSG` |
| `AccessRole` | Rol de acceso (`build.apprunner.amazonaws.com`) que extrae la imagen del ECR privado |
| `InstanceRole` | Rol de instancia (`tasks.apprunner.amazonaws.com`) que lee los parámetros SSM y escribe en X-Ray |
| `Observability` | `AWS::AppRunner::ObservabilityConfiguration` con `Vendor: AWSXRAY` |
| `VpcConnector` | Conector de VPC con las dos subredes privadas y `LambdaSG`, para que el servicio alcance el RDS Proxy |
| `Service` | `AWS::AppRunner::Service` con imagen de ECR, `RuntimeEnvironmentSecrets` con los cuatro parámetros SSM, salida por el conector de VPC y observabilidad activa |
| Salidas | `AppRunnerServiceUrl` y `AppRunnerServiceArn` |

**Permisos (R12.5).** Ninguna plantilla adjunta políticas administradas.

| Rol | Sentencias |
|---|---|
| Fargate, `TaskExecutionRole` | `ecr:GetAuthorizationToken` con `Resource: '*'`; `ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage` y `ecr:GetDownloadUrlForLayer` sobre `ImageRepositoryArn`; `logs:CreateLogStream` y `logs:PutLogEvents` sobre el grupo de logs; `ssm:GetParameters` sobre los cuatro parámetros SSM |
| App Runner, `AccessRole` | `ecr:GetAuthorizationToken` con `Resource: '*'`; `ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage`, `ecr:DescribeImages` y `ecr:GetDownloadUrlForLayer` sobre `ImageRepositoryArn` |
| App Runner, `InstanceRole` | `ssm:GetParameters` sobre los cuatro parámetros SSM; `xray:PutTraceSegments` y `xray:PutTelemetryRecords` con `Resource: '*'` |

`ecr:GetAuthorizationToken`, `xray:PutTraceSegments` y `xray:PutTelemetryRecords` están en la lista versionada `skills/_test_support/iam_no_resource_level.json`, porque no admiten permisos a nivel de recurso. `ecr:DescribeImages` solo está en el rol de acceso de App Runner: es la quinta acción de `AWSAppRunnerServicePolicyForECRAccess`, y `AmazonECSTaskExecutionRolePolicy` no la incluye. X-Ray en el rol de instancia es la única salida del «únicamente» de R12.5, porque AWS lo exige para que la observabilidad funcione. Los permisos que la aplicación necesite en ejecución (por ejemplo leer el secreto de la base de datos) los agrega el desarrollador.

**Omisión.** Sin endpoints `fargate` ni `app_runner`, `omitted_notice` da el aviso que `main` imprime y la guía repite, y no se escribe ninguna plantilla de cómputo. Con uno solo de los destinos se escribe solo su plantilla.

---

### C03.5 — Rollback por módulo (`phase_builder.py`, `RollbackBuilder`)

**Responsabilidad:** producir, para un módulo migrado en la fase k, la plantilla de la fase k con ese módulo devuelto al monolito (D-5). No genera pipeline de CI/CD ni script de despliegue (P-13): el archivo se despliega sobre el mismo stack y la guía explica cómo invocarlo desde un pipeline.

```python
class RollbackBuilder:
    def __init__(self, manifest, options=None) -> None: ...
    @property
    def phase_count(self) -> int: ...                      # N
    def pairs(self) -> list[tuple[int, str]]: ...          # cada par (k, módulo migrado en k)
    def file_name(self, k: int, module: str) -> str: ...   # rollback/template-api-phase-<k>-without-<módulo>.yaml
    def header_lines(self, k: int, module: str) -> tuple: ...
    def render(self, k: int, module: str, comment_lines=()) -> str: ...   # PhaseApiBuilder.render(S_k - {module})
```

- **Un archivo por par.** `pairs()` recorre las fases de 1 a N y, dentro de cada una, los módulos en el orden en que se migran: 5 + 4 + 3 + 2 + 1 = 15 en el monolito de referencia, en general N(N+1)/2.
- **Función pura.** `render(k, m)` es `PhaseApiBuilder.render(S_k \ {m})`. Solo depende del conjunto de módulos, de modo que aplicarlo dos veces da el mismo texto, las rutas de los demás módulos no cambian, las de `m` vuelven a la integración del monolito de la fase 0 y el rollback del último módulo migrado de la fase k es, salvo los comentarios del encabezado, la plantilla de la fase k-1.
- **Comentarios.** La información de fase y de módulo solo va en comentarios YAML (`header_lines`), nunca en `Description`, `Metadata` ni `Outputs`.
- **Nombres de archivo.** El archivo lleva el nombre del módulo tal como está en el manifiesto. El constructor lanza `ValueError`, y `main` termina con código 2, si un nombre no cumple `[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}` (separadores de ruta, espacios, signos reservados de Windows, caracteres de control o fuera de ASCII) o si dos módulos darían el mismo archivo en un sistema de archivos que no distingue mayúsculas de minúsculas. El Generador no sanea el nombre, porque dos módulos podrían quedar con el mismo archivo.
- **Pares inexistentes.** `file_name` y `render` lanzan `ValueError` si `k` no está entre 1 y N o si el módulo no está migrado en la fase k.

---

### Máquina de estados de las fases

El estado del API es el conjunto de módulos migrados que describe la última plantilla desplegada sobre el stack `$ENVIRONMENT-api`. Sea `o` la secuencia de migración `(o_1, ..., o_N)` y `S_k = {o_1, ..., o_k}`, con `S_0` vacío. La fase 0 es el estado `S_0` y la fase k es el estado `S_k`. Como cada plantilla es autocontenida (D-5), el estado depende solo de la última plantilla desplegada y no del historial.

```mermaid
stateDiagram-v2
    [*] --> Fase0
    Fase0: Fase 0, todo al monolito
    Fase1: Fase 1, primer módulo en Lambda
    FaseK: Fase k, k módulos en Lambda
    FaseN: Fase N, todos los módulos en Lambda
    SinM: Fase k sin el módulo m
    Fase0 --> Fase1: desplegar phases/template-api-phase-1
    Fase1 --> FaseK: desplegar las plantillas de las fases 2 a k
    FaseK --> FaseN: desplegar las plantillas de las fases k a N
    FaseK --> SinM: revertir m, desplegar rollback/template-api-phase-k-without-m
    SinM --> FaseK: volver a migrar m, desplegar phases/template-api-phase-k
    SinM --> SinM: repetir el rollback, sin cambios
    FaseK --> FaseK: repetir el despliegue, sin cambios
    FaseK --> Fase0: desplegar template-api-gateway
```

| Estado de origen | Acción | Plantilla que se despliega | Estado de destino |
|---|---|---|---|
| `S_k` (fase k) | Avanzar | `phases/template-api-phase-<k+1>.yaml` (con k = 0, `phases/template-api-phase-1.yaml`) | `S_{k+1}` |
| `S_k` | Revertir el módulo m de `S_k` | `rollback/template-api-phase-<k>-without-<m>.yaml` | `S_k \ {m}` |
| `S_k \ {m}` | Volver a migrar m | `phases/template-api-phase-<k>.yaml` | `S_k` |
| `S_k` | Volver a la fase 0 | `template-api-gateway.yaml` | `S_0` |
| Cualquier estado | Repetir el despliegue | la misma plantilla | el mismo estado (changeset vacío, con `--no-fail-on-empty-changeset`) |

Invariantes de la máquina, que verifican las pruebas:

- **Un solo cambio por transición.** Entre `S_k` y `S_{k+1}` solo cambian la función, el rol, el permiso de invocación, los parámetros, la salida y las integraciones de las rutas del módulo `o_{k+1}`, más el identificador del despliegue (Propiedad 20). Un módulo sin endpoints `lambda` no cambia la plantilla.
- **Los demás módulos no se tocan.** Revertir m deja sin cambio las rutas, funciones y permisos de los demás módulos migrados (Propiedad 20).
- **Idempotencia.** Desplegar el mismo rollback dos veces es desplegarlo una vez, porque la plantilla es una función del conjunto de módulos.
- **Revertir el último módulo es retroceder una fase.** El cuerpo de `rollback/template-api-phase-<k>-without-<o_k>.yaml` es igual al de `phases/template-api-phase-<k-1>.yaml`.
- **Número de plantillas.** Hay N plantillas de fase, una de fase 0 y N(N+1)/2 de rollback.
- **Cada estado alcanzable tiene plantilla.** Los estados son `S_k` y `S_k \ {m}`, y cada uno tiene su archivo; un conjunto de módulos distinto no tiene plantilla generada.

---

### Contrato de salida del Skill 03

**Interfaz de línea de comandos:**

```
python generate_strangler.py --manifest <ruta> [--output <dir>] [--api-stage <etapa>] [--monolith-url <url>] [--uploads-integration {module,uploads}]
```

| Opción | Descripción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|---|
| `--manifest` | Ruta al `migration-manifest.json` del Skill 01 (con o sin BOM UTF-8) | Sí | | Debe existir (código 1) y ser JSON con las claves `metadata`, `summary`, `modules` y `migration_sequence` (código 2) |
| `--output` | Directorio de salida | No | `serverless-output/strangler` | |
| `--api-stage` | Nombre de la etapa del API | No | `prod` | `^[A-Za-z0-9_-]{1,128}$` (código 4) |
| `--monolith-url` | URL del monolito detrás del NLB | No | `http://internal-monolith-nlb.local` | URL `http` o `https` con host, puerto opcional de 1 a 65535, sin comillas, espacios ni caracteres de control (código 4) |
| `--uploads-integration` | Destino del endpoint de subida de archivos de un módulo migrado | No | `module` | `module` o `uploads` (código 4) |
| `--jwt-secret` | Obsoleto: se ignora con una advertencia y el secreto nunca se escribe | No | | |

**Códigos de salida:**

| Código | Condición |
|---|---|
| `0` | Generación exitosa; todos los archivos escritos |
| `1` | El manifiesto no existe |
| `2` | El manifiesto no se puede leer o no es válido (JSON inválido, faltan claves, o sus rutas y nombres de módulo no se pueden expresar como plantillas) |
| `4` | Valor inválido de `--api-stage`, `--monolith-url` o `--uploads-integration` |

En todos los códigos distintos de 0 no se escribe ningún archivo. Las comprobaciones ocurren en este orden y el primer fallo termina el proceso: opciones (código 4), existencia del manifiesto (1), carga y validación del manifiesto (2) y construcción de las plantillas en memoria (2). El mensaje de error va a la salida de error estándar y el código 3 no existe.

**Archivos creados.** Seis rutas fijas más las plantillas de fase, de rollback y de cómputo que el manifiesto exige:

| Ruta bajo `--output` | Componente | Contenido |
|---|---|---|
| `template-api-gateway.yaml` | C03.3 | API de la fase 0: todo al monolito, con el login público |
| `template-authorizer.yaml` | C03.1 | Authorizer, tabla de revocación y grupo de logs |
| `authorizer/lambda_function.py` | C03.1 | Código del Authorizer |
| `authorizer/requirements.txt` | C03.1 | `PyJWT==2.8.0` y `boto3==1.34.0` |
| `routing-rules.json` | C03.3 | Destino de cada endpoint en cada fase (versión 1.1.0) |
| `DEPLOYMENT_GUIDE.md` | C03.1 y C03.3 | Guía de despliegue, avance de fase y rollback |
| `phases/template-api-phase-<k>.yaml` | C03.3 y C03.2 | API de la fase k, para k de 1 a N (5 para el monolito de referencia) |
| `rollback/template-api-phase-<k>-without-<módulo>.yaml` | C03.5 | Fase k con ese módulo devuelto al monolito (15 para el monolito de referencia) |
| `compute/template-fargate.yaml` | C03.4 | Solo si el manifiesto tiene endpoints `fargate` |
| `compute/template-app-runner.yaml` | C03.4 | Solo si el manifiesto tiene endpoints `app_runner` |

Son 26 archivos para el monolito de referencia y 28 para el manifiesto de tres destinos. Sin fases (`migration_sequence` vacía) se escriben solo las seis rutas fijas.

**Exports entre plantillas.** Las plantillas se acoplan solo por nombres de export, y `skills/_test_support/test_cross_skill_contracts.py` los verifica contra la tabla «Contrato de exports entre plantillas» del diseño de `skills-anteproyecto-compliance`.

| Export | Lo produce | Lo consume |
|---|---|---|
| `${EnvironmentName}-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2` y `-LambdaSG` | `template-vpc.yaml` (Skill 02) | Las plantillas de fase (NLB y funciones en la VPC); las de cómputo reciben esos valores por parámetro |
| `${EnvironmentName}-AuthorizerFunctionArn`, `-TokenBlacklistTableName` y `-TokenBlacklistTableArn` | `template-authorizer.yaml` | Las plantillas de fase; el ARN del Authorizer llega al Skill 04 como parámetro |
| `${EnvironmentName}-ApiId`, `-ApiGatewayUrl`, `-VpcLinkId`, `-AuthorizerId` y `-<Modulo>FunctionName` | Plantillas de fase y de rollback | Salidas de consulta; el diseño de compliance prevé que el Skill 05 (observabilidad) importe `-ApiId` y `-<Modulo>FunctionName` |
| `${EnvironmentName}-FargateLoadBalancerDns` y `-FargateLoadBalancerArn` | `compute/template-fargate.yaml` | Un VPC Link futuro |

---

## Data Models

### `routing-rules.json` (versión 1.1.0)

Ejemplo real de la fase 2 del monolito de referencia, abreviado (la clave `_warning` va primero en la raíz y su texto es la advertencia de revisión profesional; la lista `endpoint_routes` trae las 29 entradas del manifiesto):

```json
{
  "_warning": "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. ...",
  "version": "1.1.0",
  "total_phases": 6,
  "current_phase": 0,
  "uploads_integration": "module",
  "phases": [
    {
      "phase": 2,
      "name": "clientes",
      "description": "Complejidad alta por anti-patrones detectados.",
      "prerequisites": ["Completar Fase 1"],
      "routes": [
        { "path": "/api/auth/{proxy+}", "method": "ANY", "target": "lambda:auth", "integration_type": "AWS_PROXY" },
        { "path": "/api/clientes/{proxy+}", "method": "ANY", "target": "lambda:clientes", "integration_type": "AWS_PROXY" },
        { "path": "/{proxy+}", "method": "ANY", "target": "monolith", "integration_type": "HTTP_PROXY" }
      ],
      "migrated_modules": ["auth", "clientes"],
      "endpoint_routes": [
        {
          "endpoint_id": "auth.login",
          "module": "auth",
          "method": "POST",
          "path": "/api/auth/login",
          "target": "lambda:auth",
          "integration_type": "AWS_PROXY",
          "authorization": "NONE",
          "deferred_target": null
        },
        {
          "endpoint_id": "servicios.listar_servicios",
          "module": "servicios",
          "method": "GET",
          "path": "/api/servicios/",
          "target": "monolith",
          "integration_type": "HTTP_PROXY",
          "authorization": "NONE",
          "deferred_target": null
        }
      ],
      "catch_all": { "path": "/{proxy+}", "method": "ANY", "target": "monolith", "authorization": "CUSTOM" }
    }
  ]
}
```

Dominios: `target` en `monolith`, `lambda:<módulo>` y `lambda:uploads`; `integration_type` en `HTTP_PROXY` y `AWS_PROXY`; `authorization` en `NONE` y `CUSTOM`; `deferred_target` en `null`, `fargate` y `app_runner`. La fase 0 (`baseline`) no tiene `prerequisites` y su única entrada de `routes` es `/{proxy+}` hacia el monolito. Reglas: cada endpoint del manifiesto aparece exactamente una vez por fase en `endpoint_routes`, y `authorization` es `NONE` si y solo si `auth_required` es falso. El formato 1.1.0 conserva todos los campos del 1.0.0 (`version`, `total_phases`, `current_phase`, y por fase `phase`, `name`, `description`, `prerequisites` y `routes`).

### Tabla de revocación

| Atributo | Tipo | Función | Contenido |
|---|---|---|---|
| `token_jti` | String | Clave de partición (HASH) | Claim `jti` del token |
| `expires_at` | Number | Atributo TTL | Expiración del token, en segundos desde epoch |

La tabla se llama `${EnvironmentName}-token-blacklist` y es de facturación por demanda. El Authorizer solo la lee (`dynamodb:GetItem`); quien escribe es la aplicación migrada, y el rol de una función de módulo con `AP-token-blacklist` recibe `dynamodb:GetItem` y `dynamodb:PutItem` para hacerlo.

### Fases y rollbacks del monolito de referencia

| Fase | Plantilla | Módulo que se migra | Endpoints públicos | Endpoints protegidos | Plantillas de rollback de la fase |
|---|---|---|---|---|---|
| 0 | `template-api-gateway.yaml` | ninguno | 5 | 24 | |
| 1 | `phases/template-api-phase-1.yaml` | `auth` | 2 | 3 | 1 |
| 2 | `phases/template-api-phase-2.yaml` | `clientes` | 0 | 6 | 2 |
| 3 | `phases/template-api-phase-3.yaml` | `servicios` | 3 | 3 | 3 |
| 4 | `phases/template-api-phase-4.yaml` | `reportes` | 0 | 5 | 4 |
| 5 | `phases/template-api-phase-5.yaml` | `transacciones` | 0 | 7 | 5 |

Las columnas de endpoints son las del módulo que se migra en esa fase; la fase 0 cuenta los 29 endpoints del manifiesto. La suma de la última columna es 15.

---

## Correctness Properties

*Una propiedad es una característica o comportamiento que debe ser verdadera en todas las ejecuciones válidas de un sistema. Las propiedades actúan como puente entre especificaciones legibles por humanos y garantías de corrección verificables por máquina.*

La numeración es la de la especificación `skills-anteproyecto-compliance`, que es la que usan los docstrings de las pruebas del Skill (`Property 16`, `Property 18`...). Las referencias «Validates» usan los números de criterio de `requirements.md` de esta carpeta.

---

### Property 16: La decisión del authorizer es una función pura de la validez del token y de su revocación

*Para cualquier* token JWT con `exp` y cualquier estado de la tabla de revocación, el authorizer devuelve `Allow`, con el identificador de usuario y el rol del token, si y solo si la firma es válida con la clave configurada, el algoritmo es HS256, el token no está vencido y su `jti` no figura en la tabla; en cualquier otro caso devuelve `Deny`. La prueba compara con un oráculo que no comparte código con el handler, usa tokens emitidos con Flask-JWT-Extended de siete tipos: el válido y seis alterados (vencido, firma alterada, carga alterada, `none`, otra clave y HS512).

**Validates: Requirements 1.1, 1.2, 1.4**

---

### Property 17: El modo de falla de la revocación se respeta siempre

*Para cualquier* fallo simulado de la consulta de revocación y cualquier token válido, la decisión del authorizer coincide exactamente con el modo configurado: `open` permite el token y `closed` lo niega; un token inválido se niega en ambos modos sin consultar la tabla.

**Validates: Requirements 1.7, 1.8**

---

### Property 18: El enrutamiento y la autorización son consistentes con el manifiesto en cada fase

*Para cualquier* endpoint y cualquier fase de 0 a N, el endpoint resuelve a exactamente un destino (el monolito, la función Lambda de su módulo o la función de subidas), y su tipo de autorización es `NONE` si y solo si `auth_required` es falso en el manifiesto.

**Validates: Requirements 2.1, 3.6**

---

### Property 19: La caché del authorizer no cambia la decisión efectiva de acceso

*Para cualquier* par de peticiones que presentan el mismo token dentro del TTL de la caché, la decisión de acceso que resulta de simular la caché de API Gateway (la política de la primera petición aplicada a la segunda con la regla de comodines de IAM) es igual a la decisión que se obtiene invocando el authorizer en cada petición.

**Validates: Requirements 2.3**

---

### Property 20: Avanzar o revertir una fase solo cambia ese módulo

*Para cualquier* fase k, la plantilla de la fase k+1 difiere de la de la fase k únicamente en los recursos, el permiso y las rutas del módulo migrado; y *para cualquier* fase k y módulo m migrado en k, la plantilla de rollback de m es igual a la fase k con las rutas de m devueltas al monolito y las rutas de los demás módulos migrados sin cambio, y aplicar ese rollback dos veces produce el mismo resultado que aplicarlo una vez.

**Validates: Requirements 3.8, 4.1, 4.2, 4.3**

---

## Error Handling

### Errores fatales (terminan el proceso sin escribir archivos)

| Condición | Código de salida | Salida de error |
|---|---|---|
| `--api-stage`, `--monolith-url` o `--uploads-integration` inválido | `4` | Mensaje que nombra la opción y el valor, con la regla que incumple |
| El manifiesto no existe | `1` | `Manifest not found`, con la indicación de ejecutar primero el Skill 01 |
| El manifiesto no se puede leer o no es válido (JSON roto o sin `metadata`, `summary`, `modules` o `migration_sequence`) | `2` | `Error cargando manifest`, con el motivo |
| El manifiesto no se puede convertir en plantillas: un segmento de ruta que API Gateway no admite, dos parámetros de ruta con nombres distintos en el mismo nivel, un nombre de módulo que no sirve para el archivo de rollback o dos módulos con el mismo archivo, o un endpoint sin sus campos | `2` | `el manifest no se puede convertir en plantillas`, con el detalle |

### Errores no fatales (la generación continúa)

| Condición | Comportamiento | Dónde se informa |
|---|---|---|
| Se pasa `--jwt-secret` | Se ignora y el secreto no se escribe en ningún archivo | Advertencia en la salida de error |
| `migration_sequence` vacía o sin módulos del manifiesto | Solo se escriben las seis rutas fijas (la fase 0 y el Authorizer) | Consola y guía |
| El manifiesto no tiene endpoints `fargate` ni `app_runner` | No se escriben las plantillas de `compute/` | Consola y guía |
| Dos endpoints con el mismo método y la misma ruta | Comparten el `Method`; manda el primero del manifiesto | |
| Un endpoint `fargate` o `app_runner` | Se enruta al monolito y su `deferred_target` queda en `routing-rules.json` | `routing-rules.json` y guía |

### Errores del Authorizer en ejecución

| Condición | Comportamiento |
|---|---|
| Token ausente, mal formado, inválido o vencido | `Deny` |
| La consulta de revocación falla | Se aplica el modo de falla (`open` permite, `closed` niega) y se registra el fallo con nivel `ERROR` |
| `REVOCATION_FAIL_MODE` con un valor desconocido | Se trata como `open` y se registra un `WARNING` al cargar la función |
| `methodArn` con forma inesperada | `Deny` |
| Una excepción no prevista en el handler | `Deny`, registrada con nivel `ERROR` |

### Diseño de tolerancia a fallos

`main()` no envuelve la ejecución en un `try/except` de último recurso: los errores previsibles tienen su código de salida, y `build_plan` captura `ValueError`, `KeyError`, `TypeError` y `AttributeError` de un manifiesto que no se puede expresar como plantillas y termina con código 2 antes de crear el directorio de salida. El Generador nunca escribe fuera de `--output`.

---

## Testing Strategy

Las pruebas del Skill están en `skills/skill-03-strangler/scripts/tests/` y se ejecutan solas con `python -m pytest -m skill03`. Ejecutan el Generador como subproceso sobre el manifiesto versionado de `monolith/migration-manifest.json` y, para Fargate y App Runner, sobre `fixtures/manifest-three-targets.json`, sin depender de la salida de otro Skill y sin llamar a AWS. DynamoDB se simula en memoria. Las bibliotecas de pruebas (Flask-JWT-Extended, PyJWT, cfn-lint, Hypothesis y las demás) solo están en `requirements-dev.txt`.

| Archivo de pruebas | Qué fija | Requisitos |
|---|---|---|
| `test_s03_authorizer_handler.py` | Token emitido con Flask-JWT-Extended 4.5.3 y la misma clave: `Allow` con `principalId` y rol; vencido, firma alterada, otra clave, HS512 y `none`: `Deny`; token sin `exp` aceptado (caracterización); `jti` revocado: `Deny`; sin `jti`: `Allow`; modos `open` y `closed` ante cada tipo de fallo de DynamoDB, valor ausente o desconocido como `open`, firma validada antes de consultar la tabla y registro con huella del `jti` y tipo de error, sin el token ni el secreto; parámetro `RevocationFailMode` en la plantilla; cliente de DynamoDB con tiempos de espera cortos cuyo peor caso cabe en el `Timeout`; `Allow` de toda la etapa, `Deny` con `Resource: '*'` y `methodArn` inesperado; **Property 16** (30 ejemplos generados más uno explícito por tipo de token) y **Property 19** (35 ejemplos más explícitos, con la caché simulada por `apigw.py`). | 1.1 a 1.5, 1.7 a 1.11, 2.3 a 2.5 |
| `test_s03_templates.py` | La prueba de login detrás del authorizer pasa de `xfail` a normal; método `NONE` solo en endpoints públicos y `CUSTOM` en el resto, en la fase 0 y en las demás plantillas de API; cfn-lint de todas las plantillas con las opciones por defecto y con otras; imports que alguna plantilla exporta; tabla de revocación en la plantilla del Authorizer, que solo necesita lectura; variables de entorno que el código lee; ningún valor del secreto centinela, ni su base64 ni su hexadecimal, en los archivos. | 1.6, 1.11, 1.12, 2.1, 2.2, 2.7, 3.4, 3.15 |
| `test_s03_phases.py` | Una plantilla por fase, sin errores de cfn-lint y válida con `sam validate --lint` si hay SAM_CLI; autocontenida; solo las funciones de los módulos migrados; destino de cada endpoint igual al del manifiesto y al de `routing-rules.json`; parámetros, variables y permisos de las funciones; trazado en funciones y etapas; etapa sin registro de cuerpos ni de ejecución y sin `AWS::ApiGateway::Account`; despliegue con identificador por hash que depende de todos los métodos; `--uploads-integration`; contrato aditivo de `routing-rules.json`; **Property 18** (12 ejemplos sobre manifiestos generados). | 2.1, 3.1 a 3.4, 3.6, 3.7, 3.9, 3.10 |
| `test_s03_rollback.py` | 5 fases y 15 pares de rollback para el monolito de referencia; el avance de fase solo cambia la función, el permiso y las rutas del módulo; el rollback devuelve el módulo al monolito y conserva los demás; el rollback del último módulo es la fase anterior; idempotencia y generación repetida idéntica; un módulo sin endpoints `lambda` no cambia la plantilla; **Property 20** (12 ejemplos sobre manifiestos de hasta tres módulos). | 3.8, 4.1 a 4.4 |
| `test_s03_compute_templates.py` | Con `fixtures/manifest-three-targets.json` (que valida contra el esquema del Skill 01): Fargate y App Runner generados con sus recursos, parámetros de red iguales a las salidas de `template-vpc.reference.yaml`, cfn-lint sin errores y sin advertencias salvo `W3697`, `sam validate --lint` si hay SAM_CLI, imagen y puerto como parámetros, sin cuentas ni regiones, permisos mínimos de cada rol, `Resource: '*'` solo con acciones de la lista versionada, omisión con aviso en consola y guía, y una plantilla por destino presente. | 5.1 a 5.7 |
| `test_s03_routing_rules.py` | Heredada: una fase 0 más una fase por módulo, la fase 0 al monolito, un módulo más por fase y la ruta comodín al final. | 3.5, 3.7 |
| `test_s03_cli_and_guide.py` | Códigos de salida 1 y 2; archivos escritos; el secreto no se escribe ni se anuncia; la guía toma el secreto del entorno y de SSM; contrato de escritura de la tabla de revocación; orden de despliegue; empaquetado del código con `sam deploy`; avance de fase; modo de falla, su riesgo y el retraso de revocación; rollback e invocación desde un pipeline sin generarlo; sin archivos citados que no existan; sin región, cuenta ni entorno fijos; advertencia y nota; línea `Fecha de generación:` y determinismo. | 1.6, 1.7, 1.12, 2.6, 3.12, 3.14, 3.15, 3.16, 4.5, 5.3 |
| `test_s03_cli_inputs.py` | Entradas inválidas de `--api-stage` y `--monolith-url`: código 4, nombre de la opción y ningún archivo; valores límite válidos; docstring con los códigos 0, 1, 2 y 4 y ninguno que no se emita; dos propiedades sobre combinaciones de etapa y URL (con 30 y 150 ejemplos). | 3.11 |
| `test_s03_reference_templates_in_sync.py` | Cada una de las cinco Plantillas de referencia de `templates/` es idéntica, byte a byte, a la plantilla que genera el Generador con las opciones por defecto. | 3.18 |
| `test_s03_versions.py` | La versión del script, la de `SKILL.md` y la de la guía coinciden (1.1.0). | Ninguno propio (hecho H-13) |

Pruebas transversales de `skills/_test_support/` que también ejecutan este Skill: independencia entre Skills (`test_independence.py`), determinismo (`test_determinism.py`), salida declarada igual a salida creada (`test_docs_match_outputs.py`), política de salida de plantillas, guías e informes (`test_generated_output_policy.py`), plantillas de referencia (`test_reference_templates.py`), ausencia de red y de AWS durante la generación (`test_no_network_no_aws.py`), ausencia de `xfail` huérfanos (`test_no_stale_xfail.py`), contratos de exports entre plantillas (`test_cross_skill_contracts.py`), la simulación de la caché del authorizer (`apigw.py` y `test_apigw.py`) y esta especificación (`test_spec_per_skill.py`).

**Cobertura pendiente.** La Propiedad 17 no tiene todavía una prueba con Hypothesis (es la tarea opcional 10.4 de la especificación de cumplimiento): el requisito 1.7 se comprueba con pruebas parametrizadas sobre cuatro tipos de fallo de DynamoDB (limitación de capacidad, tiempo de espera de lectura, error de conexión y tiempo de espera del sistema) en ambos modos. La sección de limitaciones de la guía (criterio 3.17) la escribe el Generador y la revisan el `SKILL.md` y el `README.md`, pero ninguna prueba compara sus cifras, por ejemplo el tamaño de la plantilla más grande, con la salida real.

### Pruebas basadas en propiedades con `hypothesis`

Las propiedades usan `hypothesis` con un número de ejemplos acotado por el costo de cada ejemplo, que emite un token real, ejecuta el Generador o lee hasta diez plantillas: la Property 16 usa 30 ejemplos, la 18 y la 20 usan 12, la 19 usa 35 y las de entradas del CLI usan 30 y 150. Los ejemplos fijos (`@example`) se ejecutan además de los generados: uno por tipo de token, uno con el `jti` revocado y otro con `jti` ajenos en la tabla. Cada archivo de pruebas incluye controles que no dependen del Skill (salidas sintéticas que cumplen el diseño y variantes rotas que deben rechazarse) para que las pruebas sobre la salida real no pasen en vacío.

---

## Relación con Kiro

Esta sección cierra para el Skill 03 la tabla T2 de `design.md` de la especificación `skills-anteproyecto-compliance` (R24.5; OE2, FAS-2). Los archivos citados existen en `.kiro/steering/` y en `.kiro/hooks/`. No modifica el diseño descrito arriba.

| Elemento | Qué acompaña al Skill 03 | Motivo |
|---|---|---|
| Steering | `.kiro/steering/skills-development.md`, `.kiro/steering/project-context.md` y `.kiro/steering/monolith-reference.md` | Fijan las reglas que el agente sigue al editar el Skill 03, las restricciones de alcance del proyecto y el monolito de referencia sobre el que se prueba. |
| Hooks | `validate-sam-templates.json` y `validate-skill-md.json`, además de `python-script-lint.json` y `gap-coverage-check.json` | Automatizan durante el desarrollo la validación de las plantillas SAM, el formato del `SKILL.md`, la calidad y la privacidad de los scripts y la cobertura de brechas. |
| Powers | No se empaqueta como Power. | Un Power agrupa Skills, servidores MCP y steering. El Skill 03 no usa ningún servidor MCP porque solo lee el manifiesto y escribe archivos locales, sin red, sin base de datos y sin servicios de AWS. |

### Steering

- `.kiro/steering/skills-development.md`: formato obligatorio del `SKILL.md` (frontmatter, secciones «Cuándo activar este Skill» e «Instrucciones para el agente», uso de `<SKILL_DIR>` en los comandos), estructura de carpetas de un Skill (`scripts/`, `templates/` y `README.md`) y las responsabilidades del Skill 03 (sección «Skill 3: Orquestador Strangler Fig»).
- `.kiro/steering/project-context.md`: objetivo del proyecto, el Skill 03 en la tabla de Skills (capa de autenticación y coexistencia), IaC con AWS SAM exclusivamente y las restricciones de alcance (solo monolitos Python con Flask y SQLAlchemy, solo AWS, los Skills no refactorizan la lógica de negocio).
- `.kiro/steering/monolith-reference.md`: el monolito de referencia *Taller PyME*, con sus 29 endpoints en cinco módulos y la lista negra de tokens en memoria del módulo `auth`, que es el caso canónico de prueba del Skill.
- **Ajuste pendiente.** La sección «Skill 3» de `skills-development.md` describe una versión anterior del Skill: lista GAP-06 entre las brechas que cierra (la Matriz_Brechas lo asigna al Skill 02), dice que la lista negra de DynamoDB es fail-closed (el modo por defecto es `open`, decisión P-12), incluye «Configuración CORS parametrizable» (el Skill 03 no trata CORS), propone `aws-lambda-powertools Router` (el Skill no genera código de funciones) y da como entrada «configuración JWT del monolito» (el Skill no recibe el secreto: no lo escribe nunca). Este spec prevalece. Corregir ese archivo de steering no forma parte de esta especificación.

### Hooks

| Hook | Evento | Qué pide al agente |
|---|---|---|
| `validate-sam-templates.json` | `fileEdited` sobre `skills/**/*.yaml` y `skills/**/*.yml` (incluye las cinco plantillas de referencia de `templates/`) | Comprobar que la plantilla declara `Transform: AWS::Serverless-2016-10-31`, que cada recurso tiene `Type` y `Properties` correctos, que los parámetros están referenciados, que los roles IAM usan mínimo privilegio y que no hay cuenta ni región fijas. Es el hook principal del Skill 03, que genera plantillas del API, del Authorizer y de cómputo. |
| `validate-skill-md.json` | `fileEdited` sobre `skills/**/SKILL.md` | Comprobar el estándar agentskills.io del `SKILL.md` del Skill 03 con `python -m pytest skills/_test_support/test_skill_format.py`. |
| `python-script-lint.json` | `fileEdited` sobre `skills/**/scripts/*.py` (incluye `generate_strangler.py`, `phase_builder.py` y `compute_templates.py`) | Comprobar que el script no llama a servicios externos, que maneja los errores, que tiene docstring y que es compatible con Python 3.9+. El `lambda_function.py` que el Skill escribe llama a DynamoDB cuando Lambda lo ejecuta; el Generador no lo ejecuta ni lo importa. |
| `gap-coverage-check.json` | `postTaskExecution` | Comprobar que el resultado cubre las brechas del Skill (GAP-01, GAP-03 y GAP-08) y documentar las pendientes en el `README.md` del Skill. Hoy lee `monolith/serverless_taller/GAP_ANALYSIS.md`; que lea también `docs/MATRIZ_BRECHAS.json` corresponde a la tarea 19.8 de `skills-anteproyecto-compliance` y esta especificación no lo realiza. |

### Powers

El Skill 03 no se empaqueta como Power. El motivo es que un Power agrupa Skills, servidores MCP y steering, y este Skill no usa ningún servidor MCP: el Generador solo lee el manifiesto con la biblioteca estándar y escribe archivos locales, sin conexiones de red, de base de datos ni de AWS. Se entrega como Skill instalable, copiando `skills/skill-03-strangler/` a `.kiro/skills/` o importándolo desde el repositorio de GitHub (RES-6). Si el usuario quiere un Power, puede copiar esa carpeta sin cambios dentro de él.

---

## Cambios de la versión 1.1.0

Esta sección registra lo que cambia entre la versión 1.0.0 del Skill y la versión 1.1.0, que es la que describe este documento y la que declara `metadata.version` del `SKILL.md`. La versión 1.0.0 escribía solo la fase 0 del API, el Authorizer, `routing-rules.json` y la guía, con las fases 1 a N como datos sin plantilla, y su `SKILL.md` declaraba salidas que el script no creaba.

| Cambio | Antes (1.0.0) | Ahora (1.1.0) |
|---|---|---|
| Authorizer: política `Allow` | El `Allow` nombraba la ruta de la petición y el API guardaba la decisión 300 s: con la caché, un token válido se negaba en las demás rutas. | `Allow` sobre `<api>/<etapa>/*/*` (D-14); `Deny` con `Resource: '*'`; un `methodArn` inesperado da `Deny` (C03.1). |
| Authorizer: modo de falla | Ante cualquier error de DynamoDB devolvía `False` (fail-open) sin que el modo fuera configurable ni se declarara en la guía, y registraba el mensaje completo de la excepción. | `REVOCATION_FAIL_MODE` y parámetro `RevocationFailMode`, `open` por defecto (P-12); la guía declara el modo y su riesgo; el fallo se registra con la huella del `jti` y el tipo de error, sin el mensaje de la excepción. |
| Authorizer: tiempos de espera | Valores por defecto de botocore y `Timeout: 5`: ante una caída de DynamoDB la función agotaba su tiempo y no se aplicaba ningún modo. | `connect_timeout=1`, `read_timeout=1`, un reintento y `Timeout: 8` (peor caso de 5 s). |
| Authorizer: rol mínimo y trazado | La política `DynamoDBReadPolicy` de SAM y ningún `Tracing` en la función. | Una sola acción, `dynamodb:GetItem`, sobre la tabla, y `Tracing: Active`; retención de logs como parámetro (`LogRetentionDays`). |
| Funciones por módulo | La única función era la del Authorizer; el script ignoraba `compute_target` y `routing-rules.json` enviaba rutas a funciones que ninguna plantilla definía. | Una `AWS::Serverless::Function` por módulo con endpoints `lambda`, con rol mínimo, `Tracing: Active`, `CodeUri` en S3 y variables de entorno desde SSM (C03.2, D-7). |
| API por fase con `Transform` SAM | Una sola plantilla (la fase 0), sin `Transform`, con un `ProxyMethod` `CUSTOM` sobre `{proxy+}` que dejaba el login detrás del authorizer y un `ApiDeployment` de identificador fijo. | Una plantilla autocontenida por fase (`template-api-gateway.yaml` y `phases/`), con `Transform`, un `Method` por endpoint (`NONE` o `CUSTOM` según `auth_required`) y `ApiDeployment<hash8>` (C03.3, D-4, D-5, D-13). |
| Etapa del API | Activaba `LoggingLevel: INFO`, `DataTraceEnabled: true` y un registro de acceso: la creación de la etapa fallaba sin el rol de CloudWatch de la cuenta y el registro habría guardado las contraseñas del login. | `TracingEnabled: true` y métricas, sin registro de ejecución ni de acceso y sin `AWS::ApiGateway::Account` (H-5). |
| Rollback por módulo | La guía decía «cambiar routing de vuelta a la Fase 0», que revierte todo y no un módulo. | `rollback/template-api-phase-<k>-without-<módulo>.yaml`, una por fase y módulo migrado (15 en el monolito de referencia), idempotentes, y la guía documenta cómo invocarlas desde un pipeline sin generarlo (C03.5, P-13). |
| IaC de Fargate y App Runner | Ningún recurso `AWS::ECS::*` ni `AWS::AppRunner::*`; el generador ignoraba el destino de cómputo. | `compute/template-fargate.yaml` (con NLB interno propio y listener) y `compute/template-app-runner.yaml` (con conector de VPC y X-Ray), de permisos mínimos y con los endpoints diferidos en el monolito (C03.4, P-8). |
| `routing-rules.json` 1.1.0 | Versión 1.0.0, con rutas por prefijo de módulo, sin destino por endpoint. | Formato 1.1.0, aditivo: `_warning`, `uploads_integration`, y por fase `migrated_modules`, `endpoint_routes` y `catch_all` (H-6). |
| Validación de entradas y código 4 | `--api-stage` y `--monolith-url` se escribían en las plantillas sin validar: un valor con comilla simple daba código 0 y un YAML inválido. El docstring documentaba un código 3 que nada emitía. | Validación antes de leer el manifiesto: valor inválido, código 4 sin archivos. Códigos de salida 0, 1, 2 y 4. Opción nueva `--uploads-integration {module,uploads}`. |
| Guía | Mandaba ejecutar `update_routing.py` y citaba un «Skill 04» que genera las funciones, desplegaba el Authorizer con `aws cloudformation deploy` sin empaquetar el código, escribía `us-east-1` y `taller` fijos y prometía un 403 inmediato tras el logout. El script `update_routing.py` no existe en el Skill. | Orden de despliegue completo con `sam deploy --resolve-s3`, subida del código a S3, avance de fase, rollback por módulo, revocación con su retraso, limitaciones, y comandos con `$AWS_REGION` y `$ENVIRONMENT`; sin referencias a archivos que no existan. |
| Determinismo (D-16) | La guía escribía la marca de tiempo en una línea `**Generado:** <marca>`, que no empieza por el prefijo que la prueba de determinismo ignora. | La única línea variable empieza por `Fecha de generación:` y solo está en la guía; archivos en UTF-8 sin BOM con LF. |
| Bloque común `common:professional-review` | Ningún archivo llevaba la advertencia de revisión profesional ni la nota de servicios propietarios. | Bloque común copiado entre los marcadores `# BEGIN common:professional-review` y `# END common:professional-review` (D-18): advertencia en cada plantilla y en `routing-rules.json`, y advertencia más nota en la guía. |
| Plantillas de referencia | El Skill no tenía ninguna: la carpeta `templates/` estaba vacía y git no la rastreaba. | `templates/template-api-gateway.reference.yaml`, `template-api-phase.reference.yaml`, `template-authorizer.reference.yaml`, `template-fargate.reference.yaml` y `template-app-runner.reference.yaml`, generadas con el script, validadas con cfn-lint y comparadas byte a byte con su salida. |
| Versión | `SKILL_VERSION = "1.0.0"` en el script, el `SKILL.md` y el `README.md`. | 1.1.0 en los tres, con una prueba de coincidencia (`test_s03_versions.py`). |

Lo que no cambia: el formato de las rutas por prefijo de `routing-rules.json` (conservado dentro de 1.1.0), el contrato de escritura de la tabla de revocación (`token_jti` y `expires_at`), la lectura del manifiesto tolerante a BOM, el secreto JWT que nunca se escribe y el alcance del Skill (no despliega, no llama a AWS, no aloja el monolito, no refactoriza la lógica de negocio ni genera pipelines).
