# Requirements Document

## Introduction

El Skill 04 — Migrador de Uploads (`skill-04-uploads`) genera la infraestructura con la que un monolito Flask deja de guardar archivos en el disco del servidor y los recibe en Amazon S3 con un POST prefirmado. A partir del manifiesto de migración del Skill 01, que solo lee, produce siete archivos: la plantilla AWS SAM del bucket S3 (`template-s3.yaml`); la plantilla AWS SAM de la función Lambda que firma el POST y del API que la publica (`template-presigned-lambda.yaml`); el código de esa función y su `requirements.txt` (`presigned-function/`); el documento que compara las estrategias de almacenamiento (`STORAGE_STRATEGY_EVALUATION.md`); la guía con que el desarrollador actualiza el cliente (`MIGRATION_GUIDE.md`); y la guía de despliegue (`DEPLOYMENT_GUIDE.md`).

El Skill reconoce una subida de archivos por el anti-patrón `AP-local-filesystem` del manifiesto y, como detección secundaria, por la ruta de un `POST` que nombra una subida. De las cuatro estrategias que evalúa (decisión P-10), solo genera IaC de una, el POST prefirmado a S3: la carga a través de API Gateway y Lambda, el sistema de archivos EFS y la distribución con CloudFront se evalúan en `STORAGE_STRATEGY_EVALUATION.md` y quedan sin IaC.

El Skill genera archivos y no actúa sobre AWS. No despliega nada, no llama a AWS, no consulta la red, no genera el authorizer que protege `/upload-url` (su ARN llega por el parámetro `AuthorizerFunctionArn`, que el desarrollador toma del stack del Skill 03), no genera el endpoint del backend que registra el archivo ya subido, no migra los archivos que el monolito ya guardó en disco, no crea alarmas, tableros ni filtros de métricas (que genera el Skill 05, decisión P-1) y no refactoriza la lógica de negocio (ALC-X). Quien despliega las plantillas, actualiza el cliente y escribe el registro del archivo en el backend es el desarrollador, siguiendo las guías que el Skill genera.

El Skill se implementa como un paquete instalable en Kiro IDE siguiendo el estándar agentskills.io, con un script de entrada (`scripts/generate_uploads.py`) y un módulo hermano (`scripts/strategy_evaluation.py`) que usan solo la biblioteca estándar de Python 3.9 o superior. El código de la función (`presigned-function/lambda_function.py`) lo ejecuta Lambda con Python 3.11 y usa boto3, que el runtime de Lambda ya incluye y que el Skill lista en el `requirements.txt` que escribe a su lado. Este documento especifica el Skill tal como está implementado, en su versión 1.1.0. Sus dos requisitos tienen origen en los requisitos R13 y R14 de la especificación `skills-anteproyecto-compliance`, reformulados para que este spec se lea sin ella; la tabla «Trazabilidad con skills-anteproyecto-compliance» del final relaciona cada criterio con su origen.

La brecha que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`) asigna a este Skill es GAP-02 («Upload de archivos — cambio de contrato API», causa raíz «cambio de contrato externo», severidad crítica). Usa la numeración de `GAP_ANALYSIS.md` y el catálogo conserva sus 14 brechas (decisión P-7). Su estado máximo es `parcial`: el Skill genera el bucket, la función, el documento de evaluación y la guía del cambio de contrato, y la cobertura es prevista y no un cierre, porque el contrato de la API cambia y solo el desarrollador puede actualizar a los clientes y escribir el registro del archivo en el backend. El Skill también aporta a GAP-08 (CORS y seguridad del API Gateway, cuyo dueño es el Skill 03 y cuyo estado máximo también es `parcial`) los parámetros de orígenes `AllowedOrigins` y `AllowedOrigin`.

---

## Glossary

- **Generador**: El script `generate_uploads.py` y el módulo que importa (`strategy_evaluation.py`), que producen todos los archivos del Skill.
- **Evaluador**: La clase `StrategyEvaluator` de `strategy_evaluation.py`, que compara las estrategias y escribe `STORAGE_STRATEGY_EVALUATION.md`.
- **Manifiesto**: El archivo `migration-manifest.json` que produce el Skill 01 y que el Generador recibe en `--manifest`. El Generador usa `modules` y, por endpoint, `id`, `method`, `path` y `anti_patterns` (con `code` y `location`). Lo lee con o sin BOM UTF-8.
- **Monolito de referencia**: La aplicación Flask *Taller PyME* ubicada en `monolith/` del repositorio: 29 endpoints en 5 módulos, de los cuales uno guarda archivos en disco: `transacciones.subir_adjunto` (`POST /api/transacciones/{orden_id}/adjunto`), que el Manifiesto marca con `AP-local-filesystem`.
- **Endpoint de subida**: Un endpoint del Manifiesto que el Generador detecta, ya sea porque tiene el anti-patrón `AP-local-filesystem` (detección principal) o porque es un `POST` cuya ruta, en minúsculas, contiene `adjunto`, `upload`, `archivo`, `file` o `attach` (detección secundaria por ruta).
- **Estrategia**: Una de las cuatro formas de reemplazar el guardado en disco que fija la decisión P-10: POST prefirmado a S3, carga a través de API Gateway y Lambda, sistema de archivos EFS y distribución con CloudFront.
- **Documento de evaluación**: El archivo `STORAGE_STRATEGY_EVALUATION.md`, con seis secciones numeradas.
- **Veredicto**: La valoración de una estrategia con el valor de `--max-file-size`: `Recomendada`, `Recomendada con reservas`, `Viable`, `Complemento` o `Descartada`.
- **Dos pasos**: El flujo de subida que reemplaza al `multipart/form-data` único hacia el backend: pedir un POST firmado al API (paso 1) y subir el archivo directo a S3 con `multipart/form-data` (paso 2). El registro del archivo en el backend es una llamada aparte que las guías describen por separado y no cuenta como paso.
- **Función prefirmada**: La función Lambda de `presigned-function/lambda_function.py`, publicada en `GET /upload-url`, que devuelve el POST firmado.
- **Authorizer**: La función Lambda de autorización que protege `/upload-url`. La genera el Skill 03 (`template-authorizer.yaml`); el Skill 04 solo recibe su ARN en el parámetro `AuthorizerFunctionArn`.
- **Plantilla SAM**: Una plantilla de CloudFormation con `Transform: AWS::Serverless-2016-10-31`, que acepta `sam validate --lint` y `sam deploy`.
- **Plantilla de referencia**: Un ejemplo de salida versionado en la carpeta `templates/` del Skill, con nombre `<tipo>.reference.yaml`.
- **Suite de pruebas**: El comando `python -m pytest` ejecutado desde la raíz del repositorio con `requirements-dev.txt` instalado.
- **cfn-lint**: El validador de plantillas CloudFormation que se instala desde `requirements-dev.txt`.
- **SAM_CLI**: La herramienta `sam`, cuya validación (`sam validate --lint`) se ejecuta solo donde está instalada.
- **Cláusulas del anteproyecto**: Abreviaturas con las que se cita el anteproyecto *Diseño y Evaluación de Agent Skills para Kiro IDE Orientados a la Migración de Aplicaciones Monolíticas a Arquitecturas Serverless en AWS*. **OG**: objetivo general (sec. 2.1). **OE2**, **OE3** y **OE4**: objetivos específicos (sec. 2.2). **ALC-T**: alcance técnico y funcional (sec. 3). **ALC-X**: limitaciones y exclusiones (sec. 3). **PLA**: planteamiento del problema y capas con brechas (sec. 1.1). **RES**: descripción de los cinco Skills en la ficha resumen (punto 16); **RES-4** es la del Skill 4. **ETI**: riesgos éticos y mitigaciones (sec. 5). **FAS**: fases del trabajo (sec. 6.4).
- **Decisiones P-n**: Las decisiones del investigador que registra la especificación `skills-anteproyecto-compliance`. Este spec cita P-1, P-7 y P-10, con el valor que Luis confirmó.
- **Decisiones de la iteración**: Las decisiones que el investigador aprobó en la sección «Hallazgos sin fila» de `docs/ITERACION_SKILL_04.md`. Este spec las aplica sin citarlas por número: conservar la detección por ruta como detección secundaria, hablar de «dos pasos», no incluir cifras de costo en las guías, derivar el nombre de bucket por defecto de un hash del contenido del Manifiesto sin el bloque `metadata` y usar `https://localhost:3000,https://example.com` como orígenes por defecto.
- **Skill**: Paquete instalable en Kiro IDE que automatiza una etapa del pipeline de migración, siguiendo el estándar agentskills.io.

---

## Requirements

### Requirement 1: Evaluación de estrategias de almacenamiento

**User Story:** Como arquitecto que decide cómo reemplazar el guardado de archivos en disco, quiero que el Generador compare las estrategias de almacenamiento con sus costos y restricciones, para elegir con criterios explícitos y no por defecto.

**Cláusulas del anteproyecto:** RES-4 (Skill 4, «migrador de uploads con evaluación de estrategias de almacenamiento»); PLA (decisiones arquitectónicas con tradeoffs, por ejemplo URL prefirmadas frente a CloudFront); OE3 (lógica de recomendación); OE4 y sec. 1.2 (resultados reproducibles); ETI (advertencia de revisión profesional). **Brecha:** GAP-02, con estado máximo `parcial`. **Decisión P-10** (valor por defecto confirmado por Luis: se evalúan el POST prefirmado a S3, la carga a través de API Gateway y Lambda, EFS y CloudFront, y solo se genera IaC de la estrategia seleccionada).

#### Acceptance Criteria

1. WHEN el Generador detecta al menos un Endpoint de subida, THE Generador SHALL escribir el Documento de evaluación, que compara las cuatro Estrategias de la decisión P-10: POST prefirmado a S3, carga a través de API Gateway y Lambda, sistema de archivos EFS y distribución con CloudFront.

2. THE Documento de evaluación SHALL tener seis secciones numeradas, en este orden: «1. Endpoints detectados y parámetros usados», «2. Comparación de estrategias por dimensión», «3. Estrategia recomendada por endpoint», «4. Estrategia con IaC generado y estrategias sin IaC», «5. Fuentes y fecha de las cifras» y «6. Advertencia de revisión profesional».

3. FOR ALL Estrategias evaluadas, THE tabla de la sección 2 SHALL completar las seis dimensiones: límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa. La prueba comprueba que ninguna celda está vacía.

4. THE cifra o límite que una celda cita SHALL llevar un marcador `[Fn]` que remite a una fila de la sección 5, y THE fila SHALL dar el tema, el dato consultado, la URL de la documentación oficial de AWS y la fecha de consulta; ninguna fuente queda sin citar y ningún marcador queda sin fuente. THE celda de costo SHALL describir el modelo de cobro y SHALL abstenerse de reproducir importes en dólares o tarifas, porque ninguna página de precios se consultó para extraer un importe: las filas de precios solo enlazan la página oficial, donde están las tarifas vigentes.

5. FOR ALL Endpoints de subida detectados, THE sección 3 SHALL indicar la Estrategia recomendada, que es el POST prefirmado a S3 (la única con IaC generado), y justificarla con al menos un dato del Manifiesto (el anti-patrón `AP-local-filesystem` y su ubicación) y con los valores de `--max-file-size` y `--allowed-extensions`. WHEN el endpoint se detectó solo por su ruta, THE justificación SHALL decir que no tiene el anti-patrón y que es una detección secundaria.

6. THE Veredicto de cada Estrategia SHALL depender del valor de `--max-file-size` (en MB): la carga a través de API Gateway y Lambda es `Viable` hasta 6 MB y `Descartada` por encima, porque Lambda admite 6 MB de carga síncrona y API Gateway 10 MB, y rige el menor; EFS es `Viable` hasta 6 MB y `Descartada` por encima, porque el archivo debe llegar a una función que lo escriba; el POST prefirmado a S3 es `Recomendada` hasta 5 GB (5 120 MB) y `Recomendada con reservas` por encima, porque haría falta carga multiparte, que el Skill no genera; y CloudFront es siempre `Complemento`, porque no sustituye a una estrategia de carga. Con el valor por defecto (16 MB), la carga a través de API Gateway y Lambda queda descartada.

7. THE Generador SHALL generar IaC únicamente de la Estrategia seleccionada, el POST prefirmado a S3, y THE sección 4 SHALL nombrar esa Estrategia y listar como estrategias evaluadas que quedan sin IaC la carga a través de API Gateway y Lambda, EFS y CloudFront, con su Veredicto.

8. THE Generador SHALL tratar como Endpoint de subida al endpoint que tiene `AP-local-filesystem`, aunque su ruta no nombre una subida, y al `POST` cuya ruta contiene una de las palabras de la detección secundaria (sin distinguir mayúsculas); un endpoint sin el anti-patrón que no es un `POST`, o cuya ruta no contiene ninguna de esas palabras, no se detecta. THE sección 1 SHALL declarar que existe la detección secundaria y SHALL indicar, para cada endpoint, cuál de las dos detecciones aplicó.

9. IF el Manifiesto no tiene ningún Endpoint de subida (ni `AP-local-filesystem` ni ruta de subida), THEN THE Generador SHALL terminar con código de salida 2, informar que no hay subida de archivos a disco y no escribir ningún archivo. IF el archivo del Manifiesto no existe o el Manifiesto no tiene la clave `modules`, THEN THE Generador SHALL terminar con código de salida 1.

10. IF el Evaluador recibe ningún endpoint, un tamaño máximo que no es un entero positivo o una lista de extensiones vacía, THEN THE Evaluador SHALL rechazar la entrada con un error que lo explica. THE Evaluador SHALL normalizar las extensiones como el Generador: sin espacios ni punto inicial, en minúsculas y sin repetidos.

11. WHEN el Generador se ejecuta dos veces con el mismo Manifiesto y las mismas opciones, THE Documento de evaluación SHALL ser idéntico, con los endpoints ordenados de forma estable aunque cambie el orden de entrada. THE Evaluador SHALL abstenerse de leer el reloj: la única marca de tiempo es la línea que empieza por `Fecha de generación:` (solo la fecha), que escribe el Generador. THE Documento de evaluación SHALL escribirse en UTF-8 sin BOM y con finales de línea LF, y SHALL abstenerse de contener rutas locales, identificadores de cuenta o datos personales.

12. THE Evaluador SHALL usar únicamente la biblioteca estándar y SHALL abstenerse de abrir conexiones de red. THE valores del Manifiesto SHALL mostrarse en una sola línea, dentro de un fragmento de código y con las barras verticales escapadas, de modo que ningún valor rompa una fila de tabla.

13. THE sección 6 del Documento de evaluación SHALL llevar la advertencia de revisión profesional y la nota de dependencia de servicios propietarios, con los textos canónicos de `skills/_test_support/policy.py`.

---

### Requirement 2: Bucket S3 y POST prefirmado seguros, con trazado X-Ray y contrato documentado

**User Story:** Como desarrollador que migra la subida de archivos, quiero un bucket S3 privado y una función de POST prefirmado que exija autenticación, para que la carga directa a S3 no exponga el bucket.

**Cláusulas del anteproyecto:** OE3 (IaC para S3 y Lambda); PLA (cambios de contrato externo: ruptura de la API al migrar uploads); ETI (endpoints sin autenticación, buckets S3 públicos, mínimo privilegio, advertencia de revisión profesional); ALC-T (S3, Lambda, API Gateway y X-Ray); ALC-X (el Skill no refactoriza la lógica de negocio ni migra archivos); OE4 y sec. 1.2 (resultados reproducibles); OE2 (plantillas de referencia). **Brechas:** GAP-02 y, por los parámetros de orígenes, GAP-08, ambas con estado máximo `parcial`. **Decisión P-1** (valor confirmado por Luis: la observabilidad y la operación viven en el Skill 05, de modo que este Skill solo activa el trazado). Convierte en prueba normal una prueba `xfail` estricta del Generador.

#### Acceptance Criteria

1. WHEN el Generador termina con código de salida 0, THE Generador SHALL haber escrito exactamente siete archivos bajo `--output`: `template-s3.yaml`, `template-presigned-lambda.yaml`, `presigned-function/lambda_function.py`, `presigned-function/requirements.txt`, `STORAGE_STRATEGY_EVALUATION.md`, `MIGRATION_GUIDE.md` y `DEPLOYMENT_GUIDE.md`, en UTF-8 sin BOM y con finales de línea LF en cualquier sistema. THE conjunto de rutas que el `SKILL.md` declara como salida SHALL ser igual al conjunto de rutas que el Generador crea.

2. THE plantilla del bucket SHALL bloquear todo acceso público (`BlockPublicAcls`, `BlockPublicPolicy`, `IgnorePublicAcls` y `RestrictPublicBuckets`), cifrar los objetos en reposo (AES-256), activar el versionado, eliminar las versiones no vigentes a los 90 días y las cargas multiparte incompletas a los 7 días, y denegar con una política de bucket todo acceso sin transporte seguro. THE nombre del bucket SHALL ser `<nombre>-<Environment>`, donde `<nombre>` es el valor de `--bucket-name` o, sin él, el nombre determinista del criterio 16.

3. WHEN el Generador publica el endpoint `GET /upload-url`, THE plantilla de la función SHALL asociarle un authorizer: declara el parámetro `AuthorizerFunctionArn` (tipo `String`, sin valor por defecto) y un `Auth` en el API (`AWS::Serverless::Api`) con el authorizer `UploadsAuthorizer` de tipo `TOKEN` (`FunctionArn` igual al parámetro y fuente de identidad `Authorization`) como authorizer por defecto, de modo que una petición sin token no invoque la función. THE authorizer SHALL abstenerse de aplicarse a la petición `OPTIONS` previa (`AddDefaultAuthorizerToCorsPreflight: false`), porque un navegador no envía `Authorization` en ella. THE Generador SHALL recibir el ARN por parámetro y SHALL abstenerse de importar nada del Skill 03.

4. THE plantilla del bucket SHALL recibir los orígenes CORS en el parámetro `AllowedOrigins` (`CommaDelimitedList`) y THE plantilla de la función SHALL recibirlos en el parámetro `AllowedOrigin` (`String`, un origen o una lista separada por comas); el valor por defecto de ambos es la lista de `--allowed-origins`, que por defecto es `https://localhost:3000,https://example.com` (localhost y un dominio reservado). THE regla CORS del bucket SHALL permitir solo el método `POST`, y THE `Cors.AllowOrigin` del API SHALL salir del parámetro `AllowedOrigin` sin comodín `*` literal. Como API Gateway responde la petición previa con un único valor fijo en `Access-Control-Allow-Origin`, `Cors.AllowOrigin` usa el primer origen de la lista.

5. IF `--allowed-origins` incluye el comodín `*`, THEN THE Generador SHALL aceptar la opción, escribir una plantilla válida y emitir una advertencia con el mismo texto en la consola, en `MIGRATION_GUIDE.md` y en `DEPLOYMENT_GUIDE.md`. WHEN los orígenes son los de por defecto, THE Generador SHALL abstenerse de advertir.

6. THE rol de la función SHALL conceder únicamente `s3:PutObject` sobre `<ARN del bucket>/uploads/*`, el prefijo de las claves que firma la función, importado de la salida `BucketArn` del stack del bucket, sin ningún `Resource` igual a `*`. THE prefijo concedido SHALL cubrir toda clave que la función emite.

7. WHEN la función recibe una petición válida, THE Función prefirmada SHALL devolver un POST prefirmado de S3 (`upload_url`, `fields`, `file_key`, `expires_in` y `max_file_size_mb`) cuya política fija el bucket, la clave exacta `uploads/<AAAAMMDD>/<uuid>/<nombre saneado>`, el `Content-Type` y la condición `content-length-range` de 1 byte a `--max-file-size` MB, con vigencia de 300 s (variable de entorno `URL_EXPIRATION_SECONDS`). THE función SHALL sanear el nombre del archivo del cliente (sin rutas, sin caracteres de control ni especiales, con la extensión conservada) y SHALL rechazar con 400 una petición sin `filename`, con una extensión que no está en `--allowed-extensions` (sin distinguir mayúsculas) o con un `content_type` que no sea un tipo MIME completo; un `content_type` que la petición no trae se infiere de la extensión. IF S3 falla, THEN THE función SHALL responder 500 con un mensaje genérico y sin detalles del error.

8. THE Función prefirmada SHALL leer `filename` y `content_type` de la cadena de consulta y, si falta alguno, del cuerpo JSON (con prioridad de la cadena de consulta), que es como llega la petición con `--uploads-integration uploads` del Skill 03. IF el cuerpo no es un objeto JSON válido o sus valores no son texto, THEN THE función SHALL responder 400 y SHALL abstenerse de fallar con 500.

9. THE Función prefirmada SHALL decidir las cabeceras CORS de cada respuesta (200, 400 y 500) a partir de la variable `ALLOWED_ORIGIN`: con un solo origen, ese valor; con varios, el `Origin` de la petición solo si figura en la lista, de modo que la respuesta nunca lleva la lista completa, `*` ni un origen que no está en ella; y con la variable vacía, en blanco o ausente, ninguna cabecera `Access-Control-Allow-Origin`.

10. THE función SHALL declarar `Tracing: Active` y THE etapa del API SHALL declarar `TracingEnabled: true`. THE etapa SHALL abstenerse de activar el registro de ejecución y el registro de acceso, y THE plantillas SHALL abstenerse de declarar `AWS::ApiGateway::Account`: la cuenta de evaluación no tiene configurado el rol de CloudWatch Logs de API Gateway y activar el registro haría fallar la creación de la etapa.

11. FOR ALL plantillas generadas, THE plantilla SHALL declarar `Transform: AWS::Serverless-2016-10-31` y SHALL abstenerse de fijar cuenta, región, CIDR u orígenes literales fuera de los valores por defecto de los parámetros. THE Suite de pruebas SHALL verificar con cfn-lint que su número de hallazgos de nivel Error es cero y, WHERE SAM_CLI está instalado, con `sam validate --lint` que es válida.

12. THE `MIGRATION_GUIDE.md` SHALL anunciar el cambio de contrato de `multipart/form-data` al backend a dos pasos, con el código del cliente de antes y de después, y un procedimiento numerado para actualizar al cliente. THE guía SHALL enviar el token del usuario en el paso 1 (`Authorization: Bearer`), enviar los campos de `fields` sin modificarlos con `file` al final, esperar HTTP 204 de S3, describir el registro del archivo en el backend como una llamada aparte y usar la ruta real `GET <ApiEndpoint>`. THE guía y la consola SHALL abstenerse de describir la subida como «tres pasos».

13. THE `DEPLOYMENT_GUIDE.md` SHALL desplegar primero el bucket y después la función, pasar a esta el parámetro `AuthorizerFunctionArn` y explicar que se toma de la salida `AuthorizerFunctionArn` del stack del authorizer del Skill 03, probar la ruta con y sin token, documentar el uso de los parámetros `AllowedOrigins` y `AllowedOrigin` con su advertencia sobre el comodín `*` y la limitación de la petición previa (un solo origen), y remitir a `STORAGE_STRATEGY_EVALUATION.md` en lugar de calcular costos. THE guías SHALL abstenerse de contener cifras de costo en dólares y de citar el dominio de marcador `tu-app.com`.

14. THE Suite de pruebas SHALL contener la prueba de `/upload-url` autenticado sin marca `xfail` y en verde, junto con las pruebas de que el ARN del authorizer es un parámetro sin valor por defecto y de que el authorizer no se aplica a la petición `OPTIONS` previa.

15. THE plantillas y el código de la función SHALL llevar como primer comentario la advertencia de revisión profesional, y THE guías SHALL llevarla junto con la nota de dependencia de servicios propietarios de AWS. THE Generador SHALL abstenerse de escribir en ningún archivo, o en la consola, el valor de un secreto del entorno (claves de AWS, contraseñas, clave JWT), ni su base64 ni su hexadecimal; la prueba define secretos centinela en el entorno y lo comprueba.

16. WHEN el Generador se ejecuta dos veces con el mismo Manifiesto y las mismas opciones, THE archivos generados SHALL ser idénticos byte a byte, excepto la línea que empieza por `Fecha de generación:` de cada guía y del Documento de evaluación. WHERE no se pasa `--bucket-name`, THE Generador SHALL derivar el nombre del bucket del contenido del Manifiesto sin su bloque `metadata`: `taller-uploads-` y los 8 primeros caracteres hexadecimales del SHA-256 de ese contenido en JSON canónico (claves ordenadas), de modo que el mismo contenido da siempre el mismo nombre (aunque cambien la fecha de análisis, la ruta del monolito o cualquier otro campo de `metadata`, y aunque cambie el orden de las claves), otro contenido da otro, y el nombre con cada sufijo de entorno cumple las reglas de nombres de S3.

17. THE carpeta `templates/` del Skill SHALL contener dos Plantillas de referencia, que son la salida del Generador con las opciones por defecto sobre el Monolito de referencia: `template-s3.reference.yaml` y `template-presigned-lambda.reference.yaml`. THE Suite de pruebas SHALL validarlas con cfn-lint y comprobar que cada una es idéntica, byte a byte, a la plantilla que genera el Generador.

18. THE Skill SHALL declarar sus límites: GAP-02 queda `parcial` (cobertura prevista, nunca «cerrada»), porque el cambio de contrato exige que el desarrollador actualice al cliente y escriba el registro del archivo en el backend; y CloudFront, EFS y la carga a través de API Gateway y Lambda se evalúan en el Documento de evaluación pero no se generan. THE Skill SHALL abstenerse de desplegar, de llamar a AWS y de generar el authorizer.

---

## Trazabilidad con skills-anteproyecto-compliance

Cada criterio de este spec tiene su origen en un requisito de la especificación `skills-anteproyecto-compliance`. Los docstrings de las pruebas del Skill citan los números de esa especificación (por ejemplo, `Validates: Requirements 13.3`); esta tabla los traduce a los de este documento. Los criterios «precisado en la implementación» describen comportamientos que el diseño de esa especificación deja abiertos o que la iteración del Skill completó.

| Criterio de este spec | Origen en skills-anteproyecto-compliance |
|---|---|
| 1.1 | R13.1 |
| 1.2 | R13.1 y estructura de `STORAGE_STRATEGY_EVALUATION.md` del diseño («Skill 04, contrato») |
| 1.3 | R13.2 |
| 1.4 | R13.2 y fuentes de las cifras del diseño; precisado en la implementación (el costo describe el modelo de cobro, sin importes) |
| 1.5 | R13.3 |
| 1.6 | R13.3 (el ejemplo del diseño: con 16 MB la carga por API Gateway y Lambda queda descartada); precisado en la implementación (reglas de cada Veredicto) |
| 1.7 | R13.4 |
| 1.8 | R13.1 y R13.5; precisado en la implementación (la detección por ruta se conserva como secundaria) |
| 1.9 | R13.5; precisado en la implementación (código 2 solo sin ninguna detección) |
| 1.10 | R13.3 (opciones `--max-file-size` y `--allowed-extensions`) |
| 1.11 | R27.1 y D-16 (reproducibilidad) |
| 1.12 | R29.4 (sin red); privacidad (ETI) |
| 1.13 | R28.4 y R28.5 |
| 2.1 | Contrato de salida del diseño («Skill 04, contrato») y R29.1 (salida declarada igual a salida producida) |
| 2.2 | R14.1 y R28.1 |
| 2.3 | R14.2 y R25.2 (sin acoplar el Skill 04 al Skill 03) |
| 2.4 | R14.1, R14.3 y R28.2 |
| 2.5 | R14.3 |
| 2.6 | R14.4 |
| 2.7 | R14.5 |
| 2.8 | R14.5 y decisión D-6 del diseño de compliance (`--uploads-integration uploads` del Skill 03) |
| 2.9 | R14.3 |
| 2.10 | R14.6 y decisión P-1 |
| 2.11 | R28.1 |
| 2.12 | R14.7 |
| 2.13 | R14.7, R14.2 y R28.2 (guía de despliegue) |
| 2.14 | R14.8 y R25.5 |
| 2.15 | R28.4, R28.5 y ETI (sin secretos en la salida) |
| 2.16 | R27.1 y D-16 (reproducibilidad); precisado en la implementación (nombre de bucket por hash) |
| 2.17 | R24.3 (plantillas de referencia) |
| 2.18 | R13.4 y R14.7 (limitaciones declaradas); GAP-02 con tope `parcial` en la Matriz_Brechas |
