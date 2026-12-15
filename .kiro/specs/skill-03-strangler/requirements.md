# Requirements Document

## Introduction

El Skill 03 — Orquestador de Coexistencia Strangler Fig (`skill-03-strangler`) genera la infraestructura con la que un monolito Flask y las funciones Lambda de los módulos que se migran conviven detrás de un mismo API Gateway, fase por fase (patrón Strangler Fig, con API Gateway como capa de intercepción). A partir del manifiesto de migración del Skill 01, que solo lee, produce seis cosas: el Authorizer JWT con su tabla DynamoDB de tokens revocados; una plantilla AWS SAM del API por cada fase, con las funciones Lambda de los módulos migrados hasta esa fase; una plantilla de rollback por cada par de fase y módulo migrado; las plantillas de Fargate y de App Runner cuando el manifiesto tiene endpoints con ese destino; el archivo `routing-rules.json` con el destino de cada endpoint en cada fase; y `DEPLOYMENT_GUIDE.md`, la guía con el orden de despliegue, el avance de fase y el rollback.

El Skill genera archivos y no actúa sobre AWS. No despliega nada, no llama a AWS, no aloja el monolito en Fargate ni en App Runner (decisión P-8), no genera ni empaqueta el código de negocio de las funciones Lambda (ALC-X), no genera la definición de ningún pipeline de CI/CD (decisión P-13) y no crea alarmas, tableros ni filtros de métricas, que genera el Skill 05 (decisión P-1). Quien aplica las plantillas, sube el código de las funciones a S3, escribe en la tabla de revocación y avanza o revierte las fases es el desarrollador, siguiendo la guía que el Skill genera.

El Skill se implementa como un paquete instalable en Kiro IDE siguiendo el estándar agentskills.io, con un script de entrada (`scripts/generate_strangler.py`) y dos módulos hermanos (`phase_builder.py` y `compute_templates.py`) que usan solo la biblioteca estándar de Python 3.9 o superior. El código de la función del Authorizer (`authorizer/lambda_function.py`) lo ejecuta Lambda y usa PyJWT y boto3, que el desarrollador instala con el `requirements.txt` que el Skill escribe a su lado. Este documento especifica el Skill en su versión 1.1.0. Sus cinco requisitos tienen origen en los requisitos R8 a R12 de la especificación `skills-anteproyecto-compliance`, reformulados para que este spec se lea sin ella; la tabla «Trazabilidad con skills-anteproyecto-compliance» del final relaciona cada criterio con su origen.

Las brechas que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`) asigna a este Skill son GAP-01 (enrutamiento manual con `if/elif`), GAP-03 (revocación de tokens) y GAP-08 (seguridad del API). Usan la numeración de `GAP_ANALYSIS.md` y el catálogo conserva sus 14 brechas (decisión P-7), y las tres tienen como estado máximo `parcial`: el Skill genera el artefacto previsto y la cobertura es prevista, no un cierre, porque cada una exige una decisión o un código que aporta el desarrollador (el modo de falla de la revocación, el código de las funciones y los orígenes CORS).

---

## Glossary

- **Generador**: El script `generate_strangler.py` y los módulos que importa (`phase_builder.py` y `compute_templates.py`), que producen todos los archivos del Skill.
- **Manifiesto**: El archivo `migration-manifest.json` que produce el Skill 01 y que el Generador recibe en `--manifest`. El Generador usa `modules`, `migration_sequence` y, por endpoint, `id`, `method`, `path`, `auth_required`, `compute_target`, `requires_architectural_transformation` y `anti_patterns`.
- **Monolito de referencia**: La aplicación Flask *Taller PyME* ubicada en `monolith/` del repositorio: 29 endpoints en 5 módulos (`auth`, `clientes`, `servicios`, `reportes` y `transacciones`), de los cuales 5 son públicos y 24 exigen token. Su `migration_sequence` es `auth`, `clientes`, `servicios`, `reportes` y `transacciones`.
- **Manifiesto de tres destinos**: El archivo `skills/skill-03-strangler/scripts/tests/fixtures/manifest-three-targets.json`, un manifiesto de 26 endpoints con destinos `lambda`, `fargate` y `app_runner` que ejercita las plantillas de cómputo, porque el Monolito de referencia solo tiene endpoints `lambda`.
- **Fase**: Cada estado de enrutamiento de 0 a N. La fase 0 enruta todo al monolito; la fase k enruta a Lambda los k primeros módulos de `migration_sequence` (los módulos migrados).
- **Plantilla de fase**: La plantilla autocontenida del API de una fase: `template-api-gateway.yaml` para la fase 0 y `phases/template-api-phase-<k>.yaml` para la fase k.
- **Plantilla de rollback**: Una plantilla `rollback/template-api-phase-<k>-without-<módulo>.yaml`, que es la plantilla de la fase k con ese módulo devuelto al monolito.
- **Authorizer**: La función Lambda de autorización JWT de tipo TOKEN que genera el Generador (`template-authorizer.yaml` y `authorizer/`).
- **Tabla de revocación**: La tabla DynamoDB `<ENTORNO>-token-blacklist` con los tokens revocados, que el Authorizer solo lee.
- **Modo de falla**: Lo que decide el Authorizer cuando falla la consulta a la Tabla de revocación: `open` permite el token y `closed` lo niega.
- **Plantilla SAM**: Una plantilla de CloudFormation con `Transform: AWS::Serverless-2016-10-31`, que acepta `sam validate --lint` y `sam deploy`.
- **Plantilla de referencia**: Un ejemplo de salida versionado en la carpeta `templates/` del Skill, con nombre `<tipo>.reference.yaml`.
- **Suite de pruebas**: El comando `python -m pytest` ejecutado desde la raíz del repositorio con `requirements-dev.txt` instalado.
- **cfn-lint**: El validador de plantillas CloudFormation que se instala desde `requirements-dev.txt`.
- **SAM_CLI**: La herramienta `sam`, cuya validación (`sam validate --lint`) se ejecuta solo donde está instalada.
- **Cláusulas del anteproyecto**: Abreviaturas con las que se cita el anteproyecto *Diseño y Evaluación de Agent Skills para Kiro IDE Orientados a la Migración de Aplicaciones Monolíticas a Arquitecturas Serverless en AWS*. **OG**: objetivo general (sec. 2.1). **OE2**, **OE3** y **OE4**: objetivos específicos (sec. 2.2). **ALC-T**: alcance técnico y funcional (sec. 3). **ALC-X**: limitaciones y exclusiones (sec. 3). **PLA**: planteamiento del problema y capas con brechas (sec. 1.1). **MAR**: marco teórico, patrones arquitectónicos (sec. 4.1). **RES**: descripción de los cinco Skills en la ficha resumen (punto 16); **RES-3** es la del Skill 3. **ETI**: riesgos éticos y mitigaciones (sec. 5). **FAS**: fases del trabajo (sec. 6.4).
- **Decisiones P-n**: Las decisiones del investigador que registra la especificación `skills-anteproyecto-compliance`. Este spec cita P-1, P-7, P-8, P-12, P-13 y P-14, con el valor que Luis confirmó.
- **Skill**: Paquete instalable en Kiro IDE que automatiza una etapa del pipeline de migración, siguiendo el estándar agentskills.io.

---

## Requirements

### Requirement 1: Autenticación compatible con el JWT del monolito y revocación de tokens

**User Story:** Como desarrollador que opera el monolito y las funciones Lambda en coexistencia, quiero que el Authorizer acepte los tokens que emite el monolito y respete la revocación de tokens, para que un usuario autenticado en el monolito acceda a las rutas migradas sin volver a iniciar sesión.

**Cláusulas del anteproyecto:** OG (capa de autenticación); PLA (los tokens JWT del monolito y de Lambda eran incompatibles durante la coexistencia, y la lista negra en memoria no tenía equivalente serverless); RES-3 (Skill 3, orquestador de coexistencia Strangler Fig); ETI (el secreto JWT no se escribe en ningún archivo, los registros no incluyen el token ni el secreto y el rol del Authorizer tiene permisos mínimos). **Brecha:** GAP-03, con estado máximo `parcial`. **Decisión P-12** (valor confirmado por Luis: fail-open por defecto, declarado con su riesgo y cambiable a fail-closed con el parámetro `RevocationFailMode`).

#### Acceptance Criteria

1. WHEN el Authorizer recibe un token emitido por el mecanismo de emisión del monolito (Flask-JWT-Extended 4.5.3 con la misma clave y el algoritmo HS256), THE Authorizer SHALL devolver una política `Allow` cuyo `principalId` es el identificador de usuario del token (`sub`) y cuyo `context` incluye `userId`, `userEmail` y `userRole` (el claim `rol`); la prueba emite el token con la biblioteca real, que está en `requirements-dev.txt`.

2. IF la cabecera `Authorization` falta o no tiene la forma `Bearer <token>`, o el token está vencido, tiene la firma o la carga alterada, está firmado con otra clave, o usa un algoritmo distinto de HS256 (incluidos `none` y HS512), THEN THE Authorizer SHALL devolver una política `Deny`.

3. THE Authorizer SHALL validar la expiración (`exp`) de un token que la trae y SHALL aceptar un token con firma válida que no trae `exp`; esta limitación se declara en la guía, no afecta al Monolito de referencia (que emite `exp` en todos sus tokens) y una prueba de caracterización la fija.

4. WHEN el `jti` de un token con firma válida figura en la Tabla de revocación, THE Authorizer SHALL devolver una política `Deny` y SHALL abstenerse de negar los demás tokens del mismo usuario.

5. WHERE un token con firma válida no trae `jti`, THE Authorizer SHALL abstenerse de consultar la Tabla de revocación y SHALL decidir solo por la firma, el algoritmo y la expiración, porque un token sin `jti` no se puede revocar.

6. THE Tabla de revocación SHALL llamarse `<ENTORNO>-token-blacklist`, usar `token_jti` (String) como clave de partición y el atributo `expires_at` (segundos desde epoch) como TTL, con facturación por demanda, y THE `DEPLOYMENT_GUIDE.md` SHALL documentar ese contrato de escritura para la aplicación y declarar que, sin él, ningún token revocado se niega.

7. IF la consulta a la Tabla de revocación falla (error de servicio, limitación de capacidad, tiempo de espera agotado o fallo de conexión), THEN THE Authorizer SHALL aplicar el Modo de falla de la variable `REVOCATION_FAIL_MODE` (parámetro `RevocationFailMode`): con `open`, el valor por defecto (decisión P-12), SHALL permitir el token; con `closed`, SHALL negarlo; y un valor ausente, vacío o desconocido SHALL comportarse como `open`. THE `DEPLOYMENT_GUIDE.md` SHALL declarar el modo por defecto, su riesgo (un token revocado se acepta mientras DynamoDB falle) y cómo cambiarlo, y THE pruebas de caracterización SHALL reflejar el modo `open`.

8. THE Authorizer SHALL validar la firma, el algoritmo y la expiración antes de consultar la Tabla de revocación, de modo que un token inválido se niegue en cualquier Modo de falla y sin consultar la tabla.

9. WHEN la consulta a la Tabla de revocación falla, THE Authorizer SHALL registrar el fallo con nivel `ERROR`, con una huella del `jti` (los 8 primeros caracteres hexadecimales de su SHA-256), el tipo del error, el modo y la acción tomada, y SHALL abstenerse de registrar el token y el secreto.

10. THE cliente de DynamoDB del Authorizer SHALL usar `connect_timeout` de 1 s, `read_timeout` de 1 s y un reintento (modo `standard`), y THE `Timeout` de la función SHALL ser de 8 s. El peor caso de una consulta es de 5 s (2 intentos de 1 s para conectar y 1 s para leer, más 1 s de espera antes del reintento) y quedan 3 s de margen para resolver el DNS y devolver la política. Con los valores por defecto de botocore (60 s para conectar y 60 s para leer) y un `Timeout` de 5 s (el de la versión 1.0.0), la función agotaría su tiempo antes de que saltara la excepción y ni `open` ni `closed` se aplicarían ante una caída de DynamoDB; la prueba comprueba esta aritmética.

11. THE rol del Authorizer SHALL conceder una sola acción propia, `dynamodb:GetItem`, sobre el ARN de la Tabla de revocación, y THE función del Authorizer SHALL declarar `Tracing: Active`.

12. THE Generador SHALL abstenerse de escribir el secreto JWT en ningún archivo: `--jwt-secret` está obsoleto y se ignora con una advertencia, el secreto llega al Authorizer por el parámetro `JWTSecretKey` (`NoEcho`, sin valor por defecto) y la guía lo toma de SSM Parameter Store; la prueba define un secreto centinela en el entorno y comprueba que ningún archivo de la salida contiene su valor, ni su base64 ni su hexadecimal.

---

### Requirement 2: Autorización por endpoint conforme al manifiesto y coherente con la caché del authorizer

**User Story:** Como desarrollador que activa la fase 0 del Strangler Fig, quiero que el login sea accesible sin token y que la caché del authorizer no bloquee rutas legítimas, para que la coexistencia funcione desde la primera fase.

**Cláusulas del anteproyecto:** OG (capa de autenticación); PLA (autenticación durante la coexistencia); RES-3 (Skill 3, orquestador de coexistencia Strangler Fig); MAR sec. 4.1 (Strangler Fig con API Gateway como capa de intercepción). **Brecha:** GAP-08, con estado máximo `parcial`.

#### Acceptance Criteria

1. FOR ALL fases de 0 a N, THE plantilla del API SHALL declarar `AuthorizationType: NONE` en el método de cada endpoint del Manifiesto con `auth_required = false` y `AuthorizationType: CUSTOM`, con el authorizer del API, en el método de cada endpoint con `auth_required = true`.

2. WHEN el Generador genera la fase 0, THE plantilla del API SHALL permitir invocar `POST /api/auth/login` sin token y SHALL exigir token en el resto de los endpoints del monolito; para el Monolito de referencia son 5 endpoints públicos (`register`, `login` y los tres `GET` de `servicios`) y 24 protegidos. THE ruta comodín `ANY /{proxy+}`, que envía al monolito las rutas que el Manifiesto no lista, SHALL exigir token.

3. FOR ALL pares de peticiones (método, ruta) presentadas con el mismo token dentro del TTL de la caché del authorizer, THE decisión efectiva de acceso SHALL ser igual a la que se obtendría con la caché desactivada (la prueba simula la caché de API Gateway sobre la política devuelta).

4. THE política `Allow` del Authorizer SHALL cubrir todas las rutas de la etapa, con `Resource` igual a `arn:aws:execute-api:<región>:<cuenta>:<api>/<etapa>/*/*` derivado del `methodArn` de la petición (conserva partición, región, cuenta, API y etapa), y THE política `Deny` SHALL conservar `Resource: '*'`. El motivo es que, con la caché activa, API Gateway reutiliza la política de la primera petición con un token para las demás peticiones con ese token, de modo que una política limitada a esa ruta negaría el resto; el Authorizer decide por token y no por ruta, porque que un endpoint sea público o exija token lo decide la plantilla del API.

5. IF el `methodArn` del evento no tiene la forma `arn:<partición>:execute-api:<región>:<cuenta>:<api>/<etapa>/<método>/<ruta>`, o alguno de sus componentes (partición, región, cuenta, API o etapa) está vacío o lleva comodines, THEN THE Authorizer SHALL devolver una política `Deny`, de modo que un valor inesperado del evento no amplíe el `Allow`.

6. THE plantilla del API SHALL recibir el TTL de la caché en el parámetro `AuthorizerResultTtlInSeconds` (300 por defecto, de 0 a 3600), y THE `DEPLOYMENT_GUIDE.md` SHALL declarar que con un TTL mayor que 0 un token revocado se acepta hasta que la caché expire (el retraso de revocación es igual al TTL) y que con 0 la revocación es inmediata a costa de invocar al Authorizer y a DynamoDB en cada petición.

7. THE Suite de pruebas SHALL contener, en verde y sin marca `xfail`, las pruebas de la fase 0 (el login queda fuera del authorizer) y de la política con caché (el criterio 3).

---

### Requirement 3: Funciones Lambda por módulo y API Gateway por fase

**User Story:** Como desarrollador que migra módulo por módulo, quiero que el Generador produzca la configuración del API y las funciones Lambda de cada fase, para pasar de una fase a la siguiente sin escribir plantillas a mano.

**Cláusulas del anteproyecto:** OE3 (IaC para Lambda y API Gateway); ALC-T (API Gateway, Lambda y X-Ray); RES-3 (Skill 3, orquestador de coexistencia Strangler Fig); MAR sec. 4.1 (Strangler Fig con API Gateway como capa de intercepción); ALC-X (el Skill no genera ni empaqueta el código de negocio de las funciones); ETI (advertencia de revisión profesional, nota de servicios propietarios y mínimo privilegio); OE4 y sec. 1.2 (resultados reproducibles). **Brechas:** GAP-01 y GAP-08, con estado máximo `parcial`. **Decisión P-8** (valor confirmado por Luis: el Skill genera las funciones por módulo, Fargate y App Runner, y no aloja el monolito). **Decisión P-14** (valor confirmado por Luis: la secuencia de migración se ordena por puntuación de acoplamiento y desempata por nombre de módulo). **Decisión P-1** (valor confirmado por Luis: la observabilidad y la operación viven en el Skill 05, de modo que este Skill solo activa el trazado).

#### Acceptance Criteria

1. WHEN el Generador procesa el Manifiesto, THE Generador SHALL escribir, para cada módulo con al menos un endpoint de `compute_target = lambda`, un recurso `AWS::Serverless::Function` en las plantillas de las fases en que el módulo está migrado, con `Tracing: Active`; `Runtime`, `MemorySize`, `Timeout` y `Handler` como parámetros (por defecto `python3.11`, 512 MB, 29 s y `handler.handler`); un rol propio; un `AWS::Lambda::Permission` para que el API la invoque; y la salida exportada `<ENTORNO>-<Modulo>FunctionName`.

2. THE `CodeUri` de cada función SHALL ser un objeto S3 cuyos `Bucket` y `Key` son los parámetros `LambdaCodeBucket` y `<Modulo>CodeKey`, sin valor por defecto. THE variables de entorno SHALL ser `ENVIRONMENT`, `TOKENS_TABLE` (importada del stack del Authorizer), `DB_PROXY_ENDPOINT`, `DB_NAME` y `DB_SECRET_ARN` (parámetros de tipo SSM Parameter Store con las rutas de `template-ssm.yaml` del Skill 02) y `JWT_SECRET_KEY` (parámetro `NoEcho` sin valor por defecto), más `S3_BUCKET_ADJUNTOS` solo en un módulo con un endpoint de transformación arquitectónica. THE Generador SHALL abstenerse de generar o empaquetar el código de las funciones: lo aporta el desarrollador y la guía explica cómo subirlo.

3. THE rol de cada función SHALL conceder únicamente `secretsmanager:GetSecretValue` sobre el ARN del secreto de la base de datos; `dynamodb:GetItem` y `dynamodb:PutItem` sobre el ARN de la Tabla de revocación, solo si algún endpoint del módulo tiene el anti-patrón `AP-token-blacklist`; `s3:PutObject` sobre `<bucket>/*`, solo si el módulo tiene un endpoint de transformación arquitectónica; las políticas administradas de ejecución básica y de escritura de X-Ray; y la de acceso a la VPC con su `VpcConfig`, solo con `AttachToVpc = true` (el valor por defecto). Los permisos que el Manifiesto no revela (por ejemplo SES) los agrega el desarrollador.

4. FOR ALL fases k de 0 a N, THE Generador SHALL escribir la plantilla del API de la fase k como una plantilla autocontenida (API, authorizer importado y funciones de los módulos migrados hasta k). THE Suite de pruebas SHALL verificar con cfn-lint que su número de hallazgos de nivel Error es cero y, WHERE SAM_CLI está instalado, con `sam validate --lint` que es válida. THE módulos migrados hasta la fase k SHALL resolver a su función Lambda y THE demás módulos SHALL resolver al monolito.

5. THE fase k SHALL ser la k-ésima entrada de `migration_sequence` del Manifiesto cuyo módulo existe en él (para el Monolito de referencia: `auth`, `clientes`, `servicios`, `reportes` y `transacciones`). El Skill 01 ordena esa secuencia por puntuación de acoplamiento y desempata por nombre de módulo (decisión P-14), y THE Generador SHALL conservar ese orden sin reordenarlo.

6. FOR ALL endpoints del Manifiesto y FOR ALL fases k de 0 a N, THE Generador SHALL resolver la ruta a exactamente un destino: `lambda:<módulo>` si el módulo está migrado y el endpoint es `lambda`; `lambda:uploads` (la función del Skill 04, parámetro `UploadsFunctionArn`) solo con `--uploads-integration uploads` y un endpoint con `requires_architectural_transformation`; y `monolith` en cualquier otro caso. Con `--uploads-integration module`, el valor por defecto, el endpoint de adjuntos va a la función de su módulo. THE Suite de pruebas SHALL verificarlo con una prueba de propiedades sobre `routing-rules.json` y la plantilla de la fase.

7. THE `routing-rules.json` (versión 1.1.0) SHALL ser aditivo respecto de la versión 1.0.0: conserva `version`, `total_phases`, `current_phase` y `phases` con `phase`, `name`, `description`, `routes` (las rutas por prefijo `<url_prefix>/{proxy+}`) y, desde la fase 1, `prerequisites`; y añade `_warning`, `uploads_integration` y, por fase, `migrated_modules`, `endpoint_routes` (una entrada por endpoint con `endpoint_id`, `module`, `method`, `path`, `target`, `integration_type`, `authorization` y `deferred_target`) y `catch_all`. En `endpoint_routes`, `authorization` es `NONE` si y solo si `auth_required` es falso.

8. WHEN el desarrollador avanza de la fase k a la fase k+1, THE Generador SHALL requerir como único cambio el despliegue de la plantilla de la fase k+1 sobre el mismo stack del API, y THE diferencia entre las plantillas de las fases k y k+1 SHALL limitarse a lo que pertenece al módulo que se migra: su función, su rol, su permiso de invocación, sus parámetros, su salida y las integraciones de sus rutas, más el identificador del despliegue, que cambia con ellas. Un módulo sin endpoints `lambda` no cambia la plantilla.

9. FOR ALL funciones Lambda y etapas del API definidas en las plantillas del Generador, THE plantillas SHALL activar el trazado X-Ray (`Tracing: Active` en las funciones, incluida la del Authorizer, y `TracingEnabled: true` en la etapa) y las métricas de la etapa (`MetricsEnabled: true`). THE Generador SHALL abstenerse de crear alarmas, tableros y filtros de métricas, que genera el Skill 05 (decisión P-1).

10. THE etapa del API SHALL abstenerse de activar el registro de ejecución y el registro de acceso (`LoggingLevel`, `DataTraceEnabled: true` y `AccessLogSetting`), y THE plantillas SHALL abstenerse de declarar `AWS::ApiGateway::Account`. El motivo es que la cuenta de evaluación no tiene configurado el rol de CloudWatch Logs de API Gateway (`aws apigateway get-account` no devuelve `cloudwatchRoleArn`) y activar el registro hace fallar la creación de la etapa con el error «CloudWatch Logs role ARN must be set in account settings»; además, `DataTraceEnabled` escribiría en los registros los cuerpos de las peticiones, incluida la contraseña del login. THE guía SHALL declarar esta limitación.

11. IF el valor de `--api-stage` no cumple `^[A-Za-z0-9_-]{1,128}$` (la regla de API Gateway para el nombre de etapa), si el de `--monolith-url` no es una URL `http` o `https` con host (con puerto opcional de 1 a 65535 y sin comillas, espacios ni caracteres de control) o si el de `--uploads-integration` no es `module` ni `uploads`, THEN THE Generador SHALL terminar con código de salida 4, escribir en la salida de error un motivo que nombra la opción y no escribir ningún archivo. THE Generador SHALL comprobar las opciones antes de leer el Manifiesto.

12. IF el archivo del Manifiesto no existe, THEN THE Generador SHALL terminar con código de salida 1; y IF el Manifiesto no se puede leer o no es válido (JSON inválido, sin alguna de las claves `metadata`, `summary`, `modules` y `migration_sequence`, o con rutas o nombres de módulo que no se pueden expresar como recursos de API Gateway ni como nombre de archivo de rollback), THEN THE Generador SHALL terminar con código de salida 2. En ambos casos SHALL escribir el motivo en la salida de error y no escribir ningún archivo.

13. WHEN el Generador termina, THE conjunto de rutas que el `SKILL.md` declara como salida SHALL ser igual al conjunto de rutas que el Generador crea: toda ruta declarada existe tras la ejecución y toda ruta creada figura en el `SKILL.md` (la prueba compara ambos conjuntos). El conjunto son seis rutas fijas (`template-api-gateway.yaml`, que es la fase 0, `template-authorizer.yaml`, `authorizer/lambda_function.py`, `authorizer/requirements.txt`, `routing-rules.json` y `DEPLOYMENT_GUIDE.md`), más `phases/template-api-phase-<k>.yaml` por cada fase k de 1 a N, más `rollback/template-api-phase-<k>-without-<módulo>.yaml` por cada par de fase y módulo migrado en ella, más `compute/template-fargate.yaml` y `compute/template-app-runner.yaml` solo si el Manifiesto tiene endpoints con ese destino. Para el Monolito de referencia son 26 archivos (6 fijos, 5 fases y 15 plantillas de rollback) y para el Manifiesto de tres destinos son 28.

14. WHEN el Generador se ejecuta dos veces con el mismo Manifiesto y las mismas opciones, THE archivos generados SHALL ser idénticos byte a byte, excepto la línea de la guía que empieza por `Fecha de generación:`, y THE Generador SHALL escribirlos en UTF-8 sin BOM y con finales de línea LF en cualquier sistema.

15. FOR ALL plantillas generadas, THE plantilla SHALL declarar `Transform: AWS::Serverless-2016-10-31`, SHALL recibir el nombre del entorno como parámetro (`EnvironmentName`), SHALL abstenerse de escribir identificadores fijos de cuenta o de región y SHALL llevar como primer comentario la advertencia de revisión profesional. THE `routing-rules.json` SHALL llevar esa advertencia en el campo `_warning`, y THE `DEPLOYMENT_GUIDE.md` SHALL llevarla junto con una nota sobre la dependencia de servicios propietarios de AWS y sus implicaciones.

16. THE `DEPLOYMENT_GUIDE.md` SHALL documentar el orden de despliegue (VPC, RDS y SSM del Skill 02, el secreto JWT en SSM, el Authorizer y la plantilla del API de la fase), el empaquetado del código del desarrollador en S3 (con `sam deploy --resolve-s3`), cómo avanzar de fase y cómo revertir un módulo. THE guía SHALL abstenerse de usar región, cuenta o nombre de entorno fijos (los comandos usan `$AWS_REGION` y `$ENVIRONMENT`) y de citar scripts o archivos que ni el Skill ni la salida contienen.

17. THE `DEPLOYMENT_GUIDE.md` SHALL declarar las limitaciones operativas: el tamaño de la plantilla más grande frente al límite de 51 200 bytes de `aws cloudformation deploy` sin un bucket de S3 (la plantilla de la fase 5 del Monolito de referencia mide 43 794 bytes con saltos de línea LF, crece con cada módulo migrado y la guía usa `sam deploy --resolve-s3`); la comprobación de salud HTTP `/health` del NLB hacia el monolito, que el Monolito de referencia no define; la ausencia de registro de ejecución y de acceso (criterio 10); los tiempos de espera del Authorizer (criterio 1.10); que el Skill no trata CORS ni las peticiones `OPTIONS`; que un token sin `exp` se acepta; y que los endpoints `fargate` y `app_runner` siguen enrutados al monolito.

18. THE carpeta `templates/` del Skill SHALL contener cinco Plantillas de referencia, que son la salida del Generador con las opciones por defecto: `template-api-gateway.reference.yaml` (la fase 0 del Monolito de referencia), `template-api-phase.reference.yaml` (la fase 2), `template-authorizer.reference.yaml`, `template-fargate.reference.yaml` y `template-app-runner.reference.yaml` (las dos últimas, del Manifiesto de tres destinos). THE Suite de pruebas SHALL validarlas con cfn-lint y comprobar que cada una es idéntica, byte a byte, a la plantilla que genera el Generador.

19. THE Suite de pruebas SHALL ejecutar el Generador sobre el Manifiesto versionado del Monolito de referencia sin depender de la salida de otro Skill generada en disco y sin llamar a AWS, y SHALL ejercitar las fases 0 a N con cfn-lint y con la prueba de propiedades del criterio 6. El despliegue real de las fases en AWS no forma parte de la Suite de pruebas.

---

### Requirement 4: Rollback granular por módulo

**User Story:** Como responsable de operar la migración, quiero revertir un módulo migrado al monolito sin afectar a los demás módulos migrados, para limitar el impacto de un fallo en producción.

**Cláusulas del anteproyecto:** PLA (la capa de operación carecía de «mecanismos de rollback granular por módulo en los pipelines de CI/CD»); OG (capa de operación); RES-3 (Skill 3, orquestador de coexistencia Strangler Fig). **Decisión P-13** (valor confirmado por Luis: el rollback por módulo se genera como artefacto y no se genera ninguna definición de pipeline de CI/CD).

#### Acceptance Criteria

1. FOR ALL fases k y FOR ALL módulos m migrados en la fase k, THE Generador SHALL escribir `rollback/template-api-phase-<k>-without-<m>.yaml`, que es la plantilla de la fase k con el módulo m devuelto al monolito (la prueba de propiedades comprueba que es igual a la fase k sin m). Para el Monolito de referencia son 15 plantillas (5 + 4 + 3 + 2 + 1).

2. WHEN se despliega el rollback de un módulo, THE rutas, funciones y permisos de los demás módulos migrados SHALL permanecer sin cambio, y THE rutas del módulo revertido SHALL volver a la integración con el monolito que tienen en la fase 0, sin su función ni su permiso.

3. FOR ALL fases k y módulos m, desplegar el rollback de m dos veces SHALL producir el mismo resultado que desplegarlo una vez (idempotencia), porque la plantilla depende solo del conjunto de módulos migrados y no de la fase ni del historial. THE rollback del último módulo migrado en la fase k SHALL ser igual, sin contar los comentarios del encabezado, a la plantilla de la fase k-1.

4. THE información de fase y de módulo de una plantilla de rollback SHALL ir solo en comentarios YAML, de modo que `Description`, `Metadata` y `Outputs` no dependan de la fase ni del módulo revertido y dos plantillas con el mismo conjunto de módulos migrados sean iguales.

5. THE `DEPLOYMENT_GUIDE.md` SHALL documentar el paso de rollback por módulo (con la tabla de plantillas por fase y un comando de ejemplo) y la forma de invocarlo desde un pipeline de CI/CD (`sam deploy` con `--no-confirm-changeset` y `--no-fail-on-empty-changeset`), y THE Generador SHALL abstenerse de generar la definición de un pipeline de CI/CD (decisión P-13); la prueba comprueba que la salida no contiene ninguna.

6. THE `DEPLOYMENT_GUIDE.md` SHALL advertir que revertir un módulo elimina su función y, con ella, la salida exportada `<ENTORNO>-<Modulo>FunctionName`, y que CloudFormation impide quitar una exportación que otro stack importa (por ejemplo, el de observabilidad del Skill 05), de modo que el rollback falla hasta que ese stack deje de importarla.

7. IF el nombre de un módulo de `migration_sequence` no cumple `[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}`, o dos módulos darían el mismo archivo de rollback en un sistema de archivos que no distingue mayúsculas de minúsculas, THEN THE Generador SHALL terminar con código de salida 2 y no escribir ningún archivo. El Generador no sanea el nombre, porque dos módulos podrían quedar con el mismo archivo.

8. IF `migration_sequence` está vacía o no nombra ningún módulo del Manifiesto, THEN THE Generador SHALL escribir solo la fase 0 (sin `phases/` ni `rollback/`) e informarlo en la consola y en la guía.

---

### Requirement 5: IaC de Fargate y App Runner

**User Story:** Como arquitecto que recibe una recomendación de Fargate o App Runner, quiero que el Skill genere la infraestructura de ese servicio, para que la recomendación del Analizador sea ejecutable.

**Cláusulas del anteproyecto:** OE3 (IaC para Fargate); ALC-T (servicios objetivo: Lambda, Fargate y App Runner); RES (Skill 1, recomendación de servicio objetivo; Skill 3, orquestación de los destinos); ALC-X (el Skill no construye la imagen ni refactoriza el monolito); ETI (mínimo privilegio). **Decisión P-8** (valor confirmado por Luis: el Skill genera Fargate, porque OE3 lo nombra, y App Runner, porque ALC-T lo lista; el monolito no se aloja en ellos y la integración del API con esos servicios queda diferida).

#### Acceptance Criteria

1. WHERE el Manifiesto contiene endpoints con `compute_target = fargate`, THE Generador SHALL escribir `compute/template-fargate.yaml`, una Plantilla SAM con clúster ECS, definición de tarea (Fargate, `awsvpc`), servicio Fargate, grupo de destino, grupo de logs y un NLB interno propio con su listener TCP (ECS rechaza al crear el servicio un grupo de destino que no está asociado a un balanceador). La plantilla SHALL exportar `<ENTORNO>-FargateLoadBalancerDns` y `<ENTORNO>-FargateLoadBalancerArn` para un VPC Link futuro, y SHALL recibir la VPC (`VPCId`), las subredes (`PrivateSubnet1` y `PrivateSubnet2`) y el grupo de seguridad (`LambdaSG`) como parámetros que se llaman como las salidas de `template-vpc.yaml` del Skill 02.

2. WHERE el Manifiesto contiene endpoints con `compute_target = app_runner`, THE Generador SHALL escribir `compute/template-app-runner.yaml`, una Plantilla SAM con un `AWS::AppRunner::Service`, su `AWS::AppRunner::ObservabilityConfiguration` (trazado X-Ray) y un `AWS::AppRunner::VpcConnector` con las subredes y el grupo de seguridad de la VPC del Skill 02, para que el servicio alcance el RDS Proxy.

3. WHEN el Manifiesto no contiene endpoints `fargate` ni `app_runner`, THE Generador SHALL omitir esas plantillas e informar en la consola y en la guía que ningún endpoint las requiere. Con un solo destino presente, THE Generador SHALL escribir solo la plantilla de ese destino.

4. THE imagen (`ImageUri`), el repositorio de ECR (`ImageRepositoryArn`) y el puerto (`ContainerPort`) SHALL ser parámetros sin valor por defecto, y THE Generador SHALL abstenerse de construir la imagen, de escribir secretos como variables de entorno literales y de alojar el monolito en Fargate o en App Runner (decisión P-8). Los endpoints con esos destinos siguen enrutados al monolito en las plantillas del API, con su `deferred_target` en `routing-rules.json`, y se enrutan cambiando `MonolithURL`.

5. FOR ALL plantillas de Fargate y App Runner generadas, THE rol de ejecución (en App Runner, el rol de acceso que extrae la imagen) SHALL conceder únicamente los permisos de extracción de imagen (`ecr:GetAuthorizationToken` con `Resource: '*'`, acción que figura en la lista versionada `skills/_test_support/iam_no_resource_level.json` porque no admite permisos a nivel de recurso, y `ecr:BatchCheckLayerAvailability`, `ecr:BatchGetImage` y `ecr:GetDownloadUrlForLayer` sobre el ARN del repositorio), de escritura de logs (en Fargate, sobre el grupo de logs de la plantilla) y de lectura de los cuatro parámetros SSM que la plantilla entrega al servicio (en App Runner, esta última en el rol de instancia). Ningún rol SHALL adjuntar políticas administradas.

6. THE rol de acceso de App Runner SHALL conceder además `ecr:DescribeImages` sobre el ARN del repositorio, acción de la política administrada `AWSAppRunnerServicePolicyForECRAccess`, y ningún otro rol SHALL recibirla (el rol de ejecución de Fargate no la necesita, porque `AmazonECSTaskExecutionRolePolicy` no la incluye). THE rol de instancia de App Runner SHALL conceder además `xray:PutTraceSegments` y `xray:PutTelemetryRecords` con `Resource: '*'`, que es la única excepción al «únicamente» del criterio 5, porque AWS exige esos permisos en el rol de instancia para que la observabilidad X-Ray funcione.

7. WHEN la Suite de pruebas valida estas plantillas con el Manifiesto de tres destinos, cfn-lint SHALL informar cero hallazgos de nivel Error y ningún hallazgo de nivel Warning salvo `W3697`, que se tolera porque `AWS::AppRunner::*` está en modo de mantenimiento desde el 2026-03-31 y CloudFormation no ofrece otra forma de declarar el servicio; y, WHERE SAM_CLI está instalado, `sam validate --lint` SHALL pasar.

---

## Trazabilidad con skills-anteproyecto-compliance

Cada criterio de este spec tiene su origen en un requisito de la especificación `skills-anteproyecto-compliance`. Los docstrings de las pruebas del Skill citan los números de esa especificación (por ejemplo, `Validates: Requirements 8.5`); esta tabla los traduce a los de este documento. Los criterios «nuevo en 1.1.0» describen comportamientos que el diseño de esa especificación fija o que la iteración 1.1.0 del Skill completó.

| Criterio de este spec | Origen en skills-anteproyecto-compliance |
|---|---|
| 1.1 | R8.1 |
| 1.2 | R8.2 |
| 1.3 | R8.2 (precisa la expiración); nuevo en 1.1.0 |
| 1.4 | R8.3 |
| 1.5 | R8.3 (un token sin `jti` no se puede revocar); nuevo en 1.1.0 |
| 1.6 | R8.4 |
| 1.7 | R8.5 y decisión P-12 |
| 1.8 | R8.5 y Propiedad 17 (el modo de falla se respeta siempre) |
| 1.9 | R8.5 (registro del fallo, sin token ni secreto); nuevo en 1.1.0 |
| 1.10 | R8.5 y decisión P-12 (el modo de falla solo se aplica si la excepción salta antes del `Timeout`); nuevo en 1.1.0 |
| 1.11 | R28.3 (mínimo privilegio) y R10.5 (trazado); nuevo en 1.1.0 |
| 1.12 | R8.6 |
| 2.1 | R9.1 |
| 2.2 | R9.2 |
| 2.3 | R9.3 |
| 2.4 | R9.3 y decisión de diseño D-14; nuevo en 1.1.0 |
| 2.5 | R9.3 y D-14 (el `Allow` no se amplía con un valor inesperado); nuevo en 1.1.0 |
| 2.6 | R9.3 y R8.5 (retraso de revocación con caché); nuevo en 1.1.0 |
| 2.7 | R9.4 |
| 3.1 | R10.1 |
| 3.2 | R10.1 y decisión D-7 (el código de las funciones es del desarrollador) |
| 3.3 | R10.1 y R28.3 |
| 3.4 | R10.2 |
| 3.5 | R10.2 y R1.5 y R1.6 (orden de `migration_sequence`, decisión P-14) |
| 3.6 | R10.3 y decisión D-6 |
| 3.7 | R10.3 (formato 1.1.0 de `routing-rules.json`); nuevo en 1.1.0 |
| 3.8 | R10.4 |
| 3.9 | R10.5 y decisión P-1 |
| 3.10 | R10.5 y ETI (sin registro de ejecución ni de acceso); nuevo en 1.1.0 |
| 3.11 | Contrato de salida del Skill 03 (código de salida 4); nuevo en 1.1.0 |
| 3.12 | Contrato de salida del Skill 03 (códigos de salida 1 y 2) |
| 3.13 | R29.1 (salida declarada igual a salida producida) |
| 3.14 | R27.1 y D-16 (reproducibilidad) |
| 3.15 | R28.1, R28.2, R28.4 y R28.5 |
| 3.16 | R8.4, R8.5, R10.4, R11.4 y R28.2 (guía de despliegue) |
| 3.17 | R10.2 y R12.3 (limitaciones declaradas); nuevo en 1.1.0 |
| 3.18 | R24.3 (plantillas de referencia) |
| 3.19 | R10.6 |
| 4.1 | R11.1 |
| 4.2 | R11.2 |
| 4.3 | R11.3 |
| 4.4 | R11.1 a R11.3 y decisión D-5 (la plantilla depende solo del conjunto de módulos); nuevo en 1.1.0 |
| 4.5 | R11.4 y decisión P-13 |
| 4.6 | R11.4 (limitación del rollback); nuevo en 1.1.0 |
| 4.7 | Contrato de salida del Skill 03 (código de salida 2); nuevo en 1.1.0 |
| 4.8 | R10.2 (una `migration_sequence` vacía); nuevo en 1.1.0 |
| 5.1 | R12.1 |
| 5.2 | R12.2 |
| 5.3 | R12.3 |
| 5.4 | R12.1, R12.2 y decisión P-8 |
| 5.5 | R12.5 |
| 5.6 | R12.5 (excepciones del «únicamente»); nuevo en 1.1.0 |
| 5.7 | R12.4 |
