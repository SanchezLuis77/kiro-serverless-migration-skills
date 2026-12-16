# Documento de Diseño Técnico — Skill 04: Migrador de Uploads

**Feature:** `skill-04-uploads`  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, Amazon Web Services Colombia  

---

## Overview

El Skill 04 genera la infraestructura con la que un monolito Flask deja de guardar archivos en el disco del servidor y los recibe en Amazon S3 con un POST prefirmado. Lee el `migration-manifest.json` del Skill 01, que solo lee, y escribe siete archivos: la plantilla del bucket (`template-s3.yaml`); la plantilla de la función Lambda que firma el POST y del API que la publica (`template-presigned-lambda.yaml`); el código de la función con su `requirements.txt` (`presigned-function/`); `STORAGE_STRATEGY_EVALUATION.md`, que compara cuatro estrategias de almacenamiento y recomienda una por endpoint; `MIGRATION_GUIDE.md`, con el cambio de contrato y el procedimiento para actualizar el cliente; y `DEPLOYMENT_GUIDE.md`.

El Skill genera archivos y no actúa sobre AWS. No despliega, no llama a AWS, no consulta la red, no genera el authorizer que protege `/upload-url` (su ARN llega por el parámetro `AuthorizerFunctionArn`, que el desarrollador toma de la salida del stack del Skill 03), no genera el endpoint del backend que registra el archivo ya subido, no migra los archivos que el monolito ya guardó en disco, no crea alarmas, tableros ni filtros de métricas (son del Skill 05, decisión P-1) y no refactoriza la lógica de negocio (ALC-X). De las cuatro estrategias que evalúa (decisión P-10) solo genera IaC de una, el POST prefirmado a S3: la carga a través de API Gateway y Lambda, el sistema de archivos EFS y la distribución con CloudFront se evalúan y quedan sin IaC. Quien despliega, actualiza el cliente y escribe el registro del archivo en el backend es el desarrollador, con las guías que el Skill genera.

Se distribuye como paquete instalable en Kiro IDE siguiendo el estándar agentskills.io. Su script de entrada es `scripts/generate_uploads.py`, que importa por la ruta de su propia carpeta un módulo hermano, `strategy_evaluation.py`, de modo que el Skill funciona copiado solo a `.kiro/skills/skill-04-uploads/` sin importar código de otro Skill. El Generador usa únicamente la biblioteca estándar de Python 3.9 o superior y escribe las plantillas como texto, de modo que no necesita PyYAML. El código de la función (`presigned-function/lambda_function.py`) lo ejecuta Lambda con Python 3.11 y usa boto3, que el runtime de Lambda ya incluye y que el `requirements.txt` generado lista como `boto3>=1.26.0`. cfn-lint, Hypothesis y las demás bibliotecas solo las usan las pruebas (`requirements-dev.txt`).

Este documento describe el Skill tal como está implementado en `skills/skill-04-uploads/`, en la versión 1.1.0 que declara `metadata.version` de su `SKILL.md` (la misma que declaran `SKILL_VERSION` del script y el `README.md`). Sus requisitos están en `requirements.md` de esta carpeta. Donde el diseño de la especificación `skills-anteproyecto-compliance` (sección «Skill 04 — Migrador de uploads», decisiones y propiedades) difiere del código, este documento registra lo que el código hace; la sección «Hechos de la implementación» enumera esas diferencias.

Los resultados concretos sobre el monolito de referencia *Taller PyME* (verificados ejecutando el Generador con las opciones por defecto en una carpeta temporal) son:

- **1 endpoint de subida**: `transacciones.subir_adjunto` (`POST /api/transacciones/{orden_id}/adjunto`), detectado por `AP-local-filesystem`.
- **7 archivos** generados, con código de salida 0.
- **Veredictos con `--max-file-size 16`**: POST prefirmado a S3, `Recomendada`; carga a través de API Gateway y Lambda, `Descartada` (Lambda admite 6 MB de carga síncrona y API Gateway 10 MB); EFS, `Descartada`; CloudFront, `Complemento`.
- **15 fuentes** (F1 a F15) en la sección «Fuentes y fecha de las cifras», consultadas en la documentación oficial de AWS el 2026-12-15, y ningún importe en dólares.
- **Nombre de bucket** sin `--bucket-name`: `taller-uploads-` y 8 caracteres hexadecimales derivados del manifiesto.

La brecha que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`) asigna a este Skill es GAP-02 («Upload de archivos — cambio de contrato API», causa raíz «cambio de contrato externo», severidad crítica), con estado máximo `parcial`. Usa la numeración de `GAP_ANALYSIS.md` y el catálogo conserva sus 14 brechas (decisión P-7). El tope significa que la cobertura es prevista y no un cierre: el Skill genera el bucket, la función, la evaluación y la guía del cambio de contrato, pero el contrato de la API cambia y solo el desarrollador puede actualizar a los clientes y escribir el registro del archivo en el backend. Los parámetros `AllowedOrigins` y `AllowedOrigin` de las plantillas son lo que la matriz exige del Skill 04 para GAP-08 (CORS y seguridad del API, cuyo dueño es el Skill 03, también con tope `parcial`).

### Hechos de la implementación

Estos hechos se comprobaron contra el código de `skills/skill-04-uploads/scripts/` y ejecutando el Generador sobre el monolito de referencia y sobre manifiestos de prueba en carpetas temporales fuera del repositorio. Sustituyen lo que el diseño de `skills-anteproyecto-compliance` diga en contra.

| # | Hecho | Dónde está | Relación con el diseño de skills-anteproyecto-compliance |
|---|---|---|---|
| H-1 | El Generador reconoce un endpoint de subida por el anti-patrón `AP-local-filesystem` (detección principal) o, como detección secundaria, porque es un `POST` cuya ruta, en minúsculas, contiene `adjunto`, `upload`, `archivo`, `file` o `attach`. La lista de palabras es `SECONDARY_PATH_KEYWORDS` de `strategy_evaluation.py`, y `ManifestLoader.extract_upload_endpoints` la reutiliza, de modo que el documento y el detector no pueden discrepar. Un endpoint hallado solo por la ruta se marca «[detección secundaria por ruta]» en la consola y «Ruta de un POST (detección secundaria)» en la columna «Detección» del documento. | `ManifestLoader.extract_upload_endpoints`, `SECONDARY_PATH_KEYWORDS` | Precisa R13.5: el diseño dice que sin endpoints con `AP-local-filesystem` el código es 2. El código 2 se da solo cuando no hay ninguna detección, ni el anti-patrón ni la ruta. |
| H-2 | Códigos de salida: `0` éxito; `1` manifiesto inexistente, JSON inválido o sin la clave `modules`, o una opción inválida; `2` ninguna detección (sin escribir nada); `3` error al escribir la salida. Las comprobaciones ocurren en este orden: manifiesto (1), detección (2), opciones (1), construcción del documento (1) y escritura (3). Una opción inválida no se detecta si antes no hay ninguna detección: el código es 2. `argparse` también termina con código 2 si falta `--manifest` o si `--max-file-size` no es un entero, con un mensaje de uso distinto. | `main` | Amplía los códigos 0, 1 y 2 del diseño con el 3 y con el código 1 de las opciones inválidas. Ninguna prueba ejercita el código 3 ni las opciones inválidas de `main`: ver «Cobertura pendiente». |
| H-3 | El documento de evaluación no reproduce importes: la celda «Costo» describe el modelo de cobro de cada servicio y las filas de precios (F10 a F15) solo enlazan la página oficial, con la fecha de consulta. Ninguna página de precios se consultó para extraer una tarifa. Las guías no llevan cifras de costo y remiten al documento. | `STRATEGIES`, `SOURCES` de `strategy_evaluation.py`; `_DEPLOYMENT_GUIDE` (sección «Costos») | Precisa R13.2: el diseño pedía «la fuente de cada cifra»; la implementación no incluye cifras de costo que citar. |
| H-4 | La estrategia recomendada de todo endpoint es el POST prefirmado a S3, la única con IaC. El veredicto de cada estrategia depende de `--max-file-size` y la justificación de cada endpoint tiene cinco puntos: el dato del manifiesto (anti-patrón y ubicación, o la detección por ruta), el efecto del tamaño sobre la carga por API Gateway y Lambda, el estado del POST prefirmado, `--allowed-extensions` y los criterios. Si el tamaño cabe en 6 MB, el último punto añade que la carga por API Gateway y Lambda cambiaría menos el contrato del cliente. | `StrategyEvaluator.verdicts`, `recommend` | Concreta R13.3: el diseño daba solo el ejemplo del tamaño por defecto. |
| H-5 | La plantilla de la función declara el parámetro `AuthorizerFunctionArn` sin valor por defecto y un `Auth` en `PresignedApi`: el authorizer `UploadsAuthorizer` (`FunctionArn: !Ref AuthorizerFunctionArn`, `FunctionPayloadType: TOKEN`, `Identity.Header: Authorization`) es el `DefaultAuthorizer`, con `AddDefaultAuthorizerToCorsPreflight: false`. El evento `GetUploadUrl` no declara `Auth` propio y hereda el authorizer. Es el mismo tipo y la misma cabecera que el authorizer del Skill 03. La prueba fija la asociación del authorizer, el parámetro sin valor por defecto y el preflight sin authorizer; el tipo `TOKEN` lo fijan el generador y la Plantilla de referencia, que la prueba de sincronía compara byte a byte. | `LambdaTemplateGenerator.generate` | Concreta R14.2: el diseño dejaba «el mecanismo concreto de asociación» al diseño. |
| H-6 | Los orígenes son parámetros. `template-s3.yaml` declara `AllowedOrigins` (`CommaDelimitedList`) y las reglas CORS del bucket hacen `!Ref` a él. `template-presigned-lambda.yaml` declara `AllowedOrigin` (`String`, un origen o una lista separada por comas): de él salen la variable `ALLOWED_ORIGIN` de la función y el `Cors.AllowOrigin` del API. El valor por defecto de ambos es la lista de `--allowed-origins`. Como API Gateway responde la petición previa (`OPTIONS`) con un único valor fijo en `Access-Control-Allow-Origin` y SAM no admite una lista en `Cors.AllowOrigin`, el API usa el primer origen de la lista: **limitación del preflight de un solo origen**, que la guía declara. | `S3TemplateGenerator.generate`, `LambdaTemplateGenerator.generate`, `_DEPLOYMENT_GUIDE` (Paso 4) | Precisa R14.1 y R14.3: el diseño decía «`Cors.AllowOrigin` desde el parámetro `AllowedOrigin`» sin tratar la lista. |
| H-7 | El handler decide las cabeceras CORS de cada respuesta (200, 400 y 500) con `cors_headers`, a partir de `ALLOWED_ORIGIN` (lista separada por comas). Sin origen configurado (vacío, en blanco o ausente), ninguna cabecera. Con un solo origen, ese valor. Con varios, el `Origin` de la petición si está en la lista, y siempre `Vary: Origin`; si el `Origin` no está en la lista o falta, la respuesta lleva `Vary: Origin` y ninguna cabecera `Access-Control-Allow-Origin`. Nunca devuelve la lista completa. Un `*` dentro de una lista de varios admite cualquier `Origin` de la petición, que se devuelve tal cual. Un `*` como único valor no se prohíbe: se advierte (H-8). | `_PRESIGNED_HANDLER_SOURCE`: `parse_origins`, `request_origin`, `cors_headers` | Concreta R14.3: el diseño decía que la cabecera toma el valor de `ALLOWED_ORIGIN` en vez de `*`. Las pruebas fijan lo que sale con uno, con varios y sin origen configurado; ninguna comprueba `Vary: Origin` ni el `*` dentro de una lista: ver «Cobertura pendiente». |
| H-8 | Con `--allowed-origins` que incluye `*`, el Generador no rechaza la opción: escribe una plantilla válida y emite la advertencia `WILDCARD_ORIGIN_WARNING` en la consola, en `MIGRATION_GUIDE.md` y en `DEPLOYMENT_GUIDE.md`, con el mismo texto. Con los orígenes por defecto no advierte. El valor por defecto de `--allowed-origins` es `https://localhost:3000,https://example.com`: localhost y un dominio reservado, nunca un dominio que alguien más pueda registrar. | `has_wildcard_origin`, `S3TemplateGenerator.warnings`, `warning_paragraphs` | Concreta R14.3. |
| H-9 | El rol de la función concede solo `s3:PutObject` sobre `${BucketArn}/uploads/*`, donde `BucketArn` se importa de `${BucketStackName}-BucketArn`. El prefijo `uploads/` aparece en dos sitios, la constante `UPLOAD_KEY_PREFIX` del script (el rol) y `generate_s3_key` del handler (las claves), y una prueba comprueba que toda clave que el handler firma queda cubierta por el permiso. | `UPLOAD_KEY_PREFIX`, `LambdaTemplateGenerator.generate`, `generate_s3_key` | Concreta R14.4. |
| H-10 | El POST prefirmado lleva `Conditions` con el `Content-Type` y `content-length-range` de 1 byte a `--max-file-size` MB, el campo `Content-Type` y la clave exacta `uploads/<AAAAMMDD>/<uuid>/<nombre saneado>`, con vigencia de 300 s (`URL_EXPIRATION_SECONDS`). El `content_type` se valida con `fullmatch`: con `$` y `match`, Python aceptaría un salto de línea final (`application/pdf` más un salto) y este llegaría a la política firmada. El cliente S3 usa firma SigV4 y el endpoint regional. | `_PRESIGNED_HANDLER_SOURCE`: `lambda_handler`, `CONTENT_TYPE_RE`, `s3_client` | Concreta R14.5: el diseño conservaba las condiciones; la validación completa del `Content-Type` es nueva. |
| H-11 | El handler lee `filename` y `content_type` de la cadena de consulta y, si falta alguno, del cuerpo JSON (la cadena de consulta tiene prioridad). El cuerpo puede llegar como texto, en base64 (`isBase64Encoded`) o ya decodificado como objeto; un cuerpo que no es un objeto JSON válido, o con valores que no son texto, es una petición inválida (400), nunca un fallo interno (500). | `read_request`, `read_json_body` | Concreta R14.5 y la decisión D-6: es lo que permite `--uploads-integration uploads` del Skill 03. |
| H-12 | La etapa del API activa `TracingEnabled: true` y la función `Tracing: Active`. Ninguna plantilla activa el registro de ejecución ni el de acceso, ni declara `AWS::ApiGateway::Account`: la cuenta no tiene el rol de CloudWatch Logs de API Gateway configurado y activar el registro haría fallar la creación de la etapa. | `LambdaTemplateGenerator.generate` | Concreta R14.6. |
| H-13 | Sin `--bucket-name`, el nombre del bucket es `taller-uploads-` y los 8 primeros caracteres hexadecimales del SHA-256 del contenido del manifiesto sin el bloque `metadata` en JSON canónico (claves ordenadas, separadores compactos, ASCII), de modo que ni el formato, ni el BOM, ni la ruta del archivo, ni el orden de las claves, ni ningún campo de `metadata` (como `analyzed_at`) lo cambian: volver a analizar el mismo monolito da el mismo nombre. Con cada sufijo de entorno (`dev`, `staging`, `prod`) cumple las reglas de nombres de S3. Un nombre global compartido por todo el que use el mismo contenido del manifiesto puede estar ocupado: la guía indica volver a generar con `--bucket-name`. | `default_bucket_name`, `_DEPLOYMENT_GUIDE` (Paso 1) | Nuevo: el diseño no trata el nombre por defecto y R27.1 exige reproducibilidad. Precisado en el checkpoint 14: el hash excluye `metadata`. |
| H-14 | La subida es de «dos pasos»: pedir el POST firmado (con el token del usuario) y subir el archivo a S3 con `multipart/form-data`, con los campos de `fields` sin modificar y `file` al final. El registro del archivo en el backend es una llamada aparte que las guías describen por separado. Ni las guías ni la consola hablan de «tres pasos». | `_MIGRATION_GUIDE`, `main` | Precisa R14.7. |
| H-15 | Todo archivo se escribe en UTF-8 sin BOM y con finales de línea LF (`newline="\n"`). La única marca de tiempo de la salida es la línea que empieza por `Fecha de generación:` (fecha UTC, sin hora) de las dos guías y del documento de evaluación; ninguna plantilla ni el handler la llevan. La consola reconfigura `stdout` y `stderr` con `errors="replace"` para que los emojis no aborten la generación. | `OutputWriter._write_file`, `generation_date` | Nuevo: D-16 y R27.1. |
| H-16 | Los nombres de stack que usan las guías y el valor por defecto de `BucketStackName` son `upload-s3-stack` y `upload-lambda-stack` (`DEFAULT_BUCKET_STACK_NAME` y `DEFAULT_LAMBDA_STACK_NAME`). Una prueba comprueba que la guía despliega el bucket con el nombre que la plantilla de la función espera. | `generate_uploads.py` | Nuevo. |
| H-17 | La Matriz_Brechas fija `max_status: parcial` para GAP-02: la cobertura es prevista, nunca «cerrada». | `docs/MATRIZ_BRECHAS.json` | Coincide con el diseño de compliance. |
| H-18 | Contrato de pruebas: las pruebas del Skill están en `skills/skill-04-uploads/scripts/tests/` (archivos `test_s04_*.py`, con `s04_support.py` y `conftest.py`). Las propiedades 23 a 25 de la especificación de cumplimiento se ejercitan allí con ejemplos, y los exports entre plantillas los verifica `skills/_test_support/test_cross_skill_contracts.py`. | Sección «Testing Strategy» | Amplía la tabla «Estrategia de pruebas y puerta de salida (Skill 04)» con `test_s04_strategy_module.py` y `test_s04_reference_templates_in_sync.py`. |

### Decisiones de diseño

Cada decisión indica la alternativa descartada y la cláusula que la motiva. Los números D-n, P-n y los R<n> de la columna Cláusula son los de `skills-anteproyecto-compliance`; los DI-n son las decisiones aprobadas por el investigador en la sección «Hallazgos sin fila» de `docs/ITERACION_SKILL_04.md` (el número es el del hallazgo); R25.2 es el requisito de independencia entre Skills de esa misma especificación.

| # | Decisión | Alternativas descartadas | Motivo | Cláusula |
|---|---|---|---|---|
| P-10 | Se evalúan cuatro estrategias: POST prefirmado a S3, carga a través de API Gateway y Lambda, EFS y CloudFront, y solo se genera IaC de la seleccionada, el POST prefirmado. | Otro conjunto de estrategias; generar IaC de más de una | Un conjunto distinto habría cambiado las filas de la tabla `STRATEGIES` y las pruebas de celdas completas; el IaC seguiría siendo solo el de la estrategia seleccionada. | RES-4, PLA, OE3, R13.1, R13.4 |
| D-3 | Un solo script de entrada, `generate_uploads.py`, y un módulo hermano, `strategy_evaluation.py`, que se importa por la ruta de la propia carpeta del script. | Un solo archivo; importar código de otro Skill | El Skill instalado solo en `.kiro/skills/skill-04-uploads/` debe funcionar sin código de otro Skill. | OE2, R25.2 |
| D-6 | El handler lee `filename` y `content_type` también del cuerpo JSON. | Aceptar solo la cadena de consulta | Es lo que llega cuando el Skill 03 enruta el endpoint de adjuntos a esta función con `--uploads-integration uploads`. La decisión lleva la marca «revisión sugerida»: Luis puede cambiarla sin afectar los requisitos. | R14.5 |
| D-16 | Los timestamps de generación aparecen solo en líneas que empiezan por `Fecha de generación:`, con la fecha UTC y sin hora, en las guías y en el documento de evaluación. La prueba de determinismo las normaliza antes de comparar. | Eliminar las fechas; fechar también las plantillas | Mantiene la trazabilidad y hace comprobable la reproducibilidad con una sola expresión regular; las plantillas sin marca de tiempo permiten compararlas byte a byte con las referencias. | OE4, R27.1 |
| D-18 | La advertencia de revisión profesional y la nota de servicios propietarios se escriben con el bloque común `# BEGIN common:professional-review` ... `# END common:professional-review`, copiado en `generate_uploads.py` y en `strategy_evaluation.py`. Van como primer comentario de cada plantilla y del handler, en las guías y en la sección 6 del documento de evaluación. | Importar el bloque desde una biblioteca común | Cada Skill es independiente y no puede importar código de otro. | ETI, R28.4, R28.5 |
| DI-1 | La detección por ruta se conserva como detección secundaria y el código 2 solo se da sin ninguna detección. | Retirar la heurística y adaptar su prueba | Conserva el comportamiento existente y su prueba, y el documento declara la detección secundaria. | R13.5 |
| DI-2 | El lenguaje unificado es «dos pasos» (pedir el POST firmado y subir a S3); el registro del archivo en el backend se describe aparte. | Hablar de «tres pasos» | El flujo es el mismo y cambia solo el conteo; la redacción coincide con R14.7. | R14.7 |
| DI-4 | Sin `--bucket-name`, el nombre del bucket se deriva de un hash del contenido del manifiesto sin el bloque `metadata`. | Hacer obligatorio `--bucket-name`; declarar la limitación; hash de todo el manifiesto | Reproducibilidad con mismo manifiesto y mismas opciones, sin pedir una opción más. Se excluye `metadata` (fecha de análisis, ruta del monolito, versión del analizador) para que volver a analizar el mismo monolito no cree un bucket nuevo. | OE4, R27.1 |
| DI-5 | Las guías no llevan cifras de costo y remiten a `STORAGE_STRATEGY_EVALUATION.md`, que cita fuente y fecha de cada dato. | Citar en la guía las mismas cifras con su fuente | Una sola fuente de las cifras, con su fecha, y ningún importe sin una página de precios consultada. | ETI, R13.2 |
| DI-7 | Los orígenes por defecto son `https://localhost:3000,https://example.com`. | Conservar un marcador con forma de dominio real; exigir la opción | `example.com` es un dominio reservado (RFC 2606) y R14.1 pide restringir CORS a los orígenes indicados. | R14.1 |
| R25.2 | El ARN del authorizer llega por el parámetro `AuthorizerFunctionArn`, sin valor por defecto. | Importarlo con `Fn::ImportValue` del Skill 03 | El Skill 04 no se acopla al Skill 03; el desarrollador toma el valor de la salida del stack del Skill 03. | OE2, R14.2, R25.2 |

---

## Architecture

El script `generate_uploads.py` carga el manifiesto, detecta los endpoints de subida, valida las opciones, construye en memoria todos los archivos y solo entonces los escribe.

```mermaid
flowchart TD
    CLI["main()\nargparse: falta --manifest o --max-file-size no es entero: código 2 de uso"]
    ML["ManifestLoader.load\nmanifiesto inexistente, JSON inválido o sin modules: código 1"]
    DET["ManifestLoader.extract_upload_endpoints\nAP-local-filesystem y detección secundaria por ruta\nsin ninguna detección: código 2, sin escribir nada"]
    VAL["Validación de opciones\norígenes, extensiones, --max-file-size, --bucket-name: código 1"]
    S3["C04.2 S3TemplateGenerator\ntemplate-s3.yaml"]
    LT["C04.2 LambdaTemplateGenerator y LambdaCodeGenerator\ntemplate-presigned-lambda.yaml, presigned-function/"]
    EV["C04.1 StrategyEvaluator\nSTORAGE_STRATEGY_EVALUATION.md"]
    GD["C04.3 MigrationGuideGenerator y DeploymentGuideGenerator\nMIGRATION_GUIDE.md y DEPLOYMENT_GUIDE.md"]
    WR["OutputWriter\nUTF-8 sin BOM, LF\nerror de escritura: código 3"]
    OUT["Directorio de salida\n7 archivos"]

    CLI --> ML
    ML --> DET
    DET --> VAL
    VAL --> S3
    VAL --> LT
    VAL --> EV
    S3 --> GD
    EV --> GD
    S3 --> WR
    LT --> WR
    EV --> WR
    GD --> WR
    WR --> OUT
```

### Principios arquitectónicos del script

1. **Sin dependencias externas:** el Generador usa exclusivamente la biblioteca estándar de Python 3.9+. El handler que escribe usa boto3, que provee el runtime de Lambda.
2. **Solo lectura del manifiesto:** el Generador no abre conexiones de red ni de base de datos, no llama a AWS y no lee el monolito. Solo lee el manifiesto y escribe bajo `--output`.
3. **Nada se escribe antes de validar:** el manifiesto, la detección, las opciones y el documento de evaluación se resuelven en memoria antes de crear el directorio de salida. Un error de escritura (código 3) sí puede dejar archivos a medias, porque los archivos se escriben uno tras otro.
4. **Una sola lista de palabras de detección:** `SECONDARY_PATH_KEYWORDS` alimenta al detector y al documento.
5. **Salida determinista:** mismo manifiesto y mismas opciones dan los mismos archivos, salvo la línea `Fecha de generación:` de las guías y del documento (D-16). El nombre de bucket por defecto sale de un hash del contenido del manifiesto sin el bloque `metadata`, no del azar. Los archivos se escriben en UTF-8 sin BOM y con LF.
6. **Skill independiente:** el módulo hermano se importa por la ruta de la propia carpeta del script (D-3) y los bloques comunes se copian (D-18) en lugar de compartirse.

---

## Components and Interfaces

El diseño de `skills-anteproyecto-compliance` nombra los componentes C04.1 a C04.3. `main`, `ManifestLoader` y `OutputWriter` forman parte de C04.2 y C04.3, y no tienen identificador propio.

### C04.1 — Evaluador de estrategias (`strategy_evaluation.py`, `StrategyEvaluator`)

**Responsabilidad:** comparar las estrategias de la decisión P-10, recomendar una por endpoint con una justificación basada en datos del manifiesto y de las opciones, indicar qué estrategias quedan sin IaC y escribir `STORAGE_STRATEGY_EVALUATION.md`. No consulta la red: las cifras salen de la tabla `SOURCES`, consultada a mano en la fecha que consta en cada fuente; para actualizarlas se edita la tabla y se vuelve a consultar cada URL.

**Interfaz.** `StrategyEvaluator(endpoints, max_file_size_mb, allowed_extensions, manifest=None)`, con `endpoints` en el formato de `ManifestLoader.extract_upload_endpoints` (`endpoint_id`, `method`, `path`, `module`, `has_antipattern`):

| Método | Qué devuelve |
|---|---|
| `verdicts()` | El veredicto de cada estrategia con el `--max-file-size` configurado |
| `recommend()` | La estrategia recomendada y la justificación de cada endpoint, ordenados por id |
| `strategies_without_iac()` | Las estrategias evaluadas que quedan sin IaC |
| `render(generated_on=None)` | El texto del documento, terminado en un salto de línea; la línea `Fecha de generación:` solo se escribe si se pasa `generated_on` |
| `write(directory, generated_on=None)` | Escribe el documento en UTF-8 sin BOM y con LF |

El constructor lanza `ValueError` si no hay endpoints, si el tamaño no es un entero positivo (un booleano tampoco vale) o si la lista de extensiones queda vacía. Las extensiones se normalizan como en el Generador (sin espacios ni punto inicial, en minúsculas, sin repetidos) y los endpoints se ordenan por id, método, ruta y módulo, de modo que el orden de entrada no cambia el texto. El constructor también ejecuta `_validate_data`, que comprueba que ninguna celda de `STRATEGIES` está vacía y que los marcadores `[Fn]` y las filas de `SOURCES` coinciden en ambos sentidos.

**Tabla de estrategias (decisión P-10).** Cada estrategia tiene una celda de texto no vacía en las seis dimensiones (límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa); la tabla completa, con sus marcadores `[Fn]`, es la sección 2 del documento. Resumen:

| Estrategia | Límite de tamaño que cita el documento | Cambio de contrato para el cliente | IaC generado | Veredicto con `--max-file-size 16` |
|---|---|---|---|---|
| POST prefirmado a S3 | 5 GB en una sola solicitud [F3]; `content-length-range` fija el máximo [F5] | Sí: dos pasos y el cliente debe actualizarse | Sí | `Recomendada` |
| Carga a través de API Gateway y Lambda | 6 MB de carga síncrona de Lambda [F1] y 10 MB de API Gateway [F2]; rige el menor | Mínimo: el cliente sigue enviando el archivo al backend | No | `Descartada` |
| Sistema de archivos EFS | 47,9 TiB por archivo [F7], pero el archivo llega por API Gateway y Lambda | Mínimo | No | `Descartada` |
| Distribución con CloudFront | 64 GB de cuerpo de solicitud [F9]; el límite efectivo es el del origen | Ninguno por sí sola: es una capa delante del origen | No | `Complemento` |

**Reglas del veredicto (R13.3).** El umbral depende de `--max-file-size`, en MB:

| Estrategia | Condición | Veredicto |
|---|---|---|
| POST prefirmado a S3 | hasta 5 120 MB (5 GB) | `Recomendada` |
| POST prefirmado a S3 | más de 5 120 MB | `Recomendada con reservas`: haría falta carga multiparte, que el Skill no genera |
| Carga a través de API Gateway y Lambda | hasta 6 MB | `Viable` |
| Carga a través de API Gateway y Lambda | más de 6 MB y hasta 10 MB | `Descartada`: API Gateway admitiría hasta 10 MB, pero rige el menor de los dos límites |
| Carga a través de API Gateway y Lambda | más de 10 MB | `Descartada`: supera ambos límites |
| Sistema de archivos EFS | hasta 6 MB | `Viable`, con recursos de red que el POST prefirmado no necesita |
| Sistema de archivos EFS | más de 6 MB | `Descartada`: EFS no es un canal de carga y el archivo llega por API Gateway y Lambda |
| Distribución con CloudFront | cualquiera | `Complemento`: no sustituye a una estrategia de carga y no guarda en caché las respuestas a POST ni a PUT [F9] |

**Fuentes.** `SOURCES` tiene 15 filas con tema, dato consultado, URL oficial de AWS y fecha de consulta (2026-12-15): F1 cuotas de Lambda, F2 cuotas de API Gateway, F3 carga de objetos de S3, F4 POST Object, F5 política de POST, F6 cargas desde el navegador con POST, F7 cuotas de EFS, F8 Lambda con EFS, F9 cuotas de CloudFront, F10 a F14 precios de S3, Lambda, API Gateway, EFS y CloudFront (solo el modelo de cobro) y F15 cálculo de cargos de CloudFront. Cada fuente se cita en alguna celda y cada marcador tiene su fuente.

**Estructura de `STORAGE_STRATEGY_EVALUATION.md`.** Seis secciones numeradas, en este orden, precedidas por el título `# Evaluación de estrategias de almacenamiento`, la línea `Fecha de generación:` (la escribe `main`) y un párrafo que explica el origen del documento y los marcadores:

| Sección | Encabezado | Contenido |
|---|---|---|
| 1 | Endpoints detectados y parámetros usados | Un párrafo que declara la detección principal (`AP-local-filesystem`) y la secundaria por ruta, con sus cinco palabras; una tabla `Endpoint`, `Método`, `Ruta`, `Módulo` y `Detección`; y la lista de parámetros usados (`--max-file-size` y `--allowed-extensions`) |
| 2 | Comparación de estrategias por dimensión | La tabla de las cuatro estrategias por las seis dimensiones, sin celdas vacías y sin importes, con los marcadores `[Fn]` |
| 3 | Estrategia recomendada por endpoint | La tabla `Estrategia`, `Veredicto` y `Razón` con las cuatro estrategias, y por cada endpoint la estrategia recomendada con los cinco puntos de justificación (H-4) |
| 4 | Estrategia con IaC generado y estrategias sin IaC | El POST prefirmado a S3 con los archivos que genera (`template-s3.yaml`, `template-presigned-lambda.yaml` y `presigned-function/`), las otras tres estrategias con su veredicto y la advertencia de que su IaC debe escribirse aparte |
| 5 | Fuentes y fecha de las cifras | La tabla `Id`, `Tema`, `Dato consultado`, `Fuente` y `Fecha de consulta` con F1 a F15; aclara que las cifras pueden cambiar y que ninguna cifra de costo se reproduce |
| 6 | Advertencia de revisión profesional | La advertencia de revisión profesional y la nota de dependencia de servicios propietarios, en una cita |

Los valores del manifiesto (id, método, ruta, módulo y ubicación del anti-patrón) se muestran siempre en una sola línea, dentro de un fragmento de código y con las barras verticales escapadas, de modo que ningún valor rompe una fila de tabla.

---

### C04.2 — Plantillas de uploads (`generate_uploads.py`)

**Responsabilidad:** generar el bucket S3 privado, la función Lambda que firma el POST y el API que la publica con un authorizer, con trazado y permisos mínimos.

**Salida:** `template-s3.yaml`, `template-presigned-lambda.yaml`, `presigned-function/lambda_function.py` y `presigned-function/requirements.txt` (`boto3>=1.26.0`). Cada plantilla lleva la advertencia de revisión profesional como primer comentario y `Transform: AWS::Serverless-2016-10-31`.

**`S3TemplateGenerator.generate()`** escribe `template-s3.yaml`:

| Elemento | Qué define |
|---|---|
| Parámetros | `Environment` (`dev`, `staging` o `prod`; por defecto `dev`) y `AllowedOrigins` (`CommaDelimitedList`, valor por defecto igual a `--allowed-origins`) |
| `UploadBucket` | `BucketName` igual a `<nombre>-${Environment}`; versionado `Enabled`; cifrado `AES256`; los cuatro indicadores de `PublicAccessBlockConfiguration` en `true`; una regla CORS con `AllowedOrigins: !Ref AllowedOrigins`, método `POST`, encabezados `*` y `MaxAge: 3600`; ciclo de vida `DeleteOldVersionsAfter90Days` (`NoncurrentVersionExpirationInDays: 90`) y `AbortIncompleteMultipartUpload` (`DaysAfterInitiation: 7`) |
| `UploadBucketPolicy` | La sentencia `DenyInsecureTransport`: `Deny` de `s3:*` sobre el bucket y sus objetos cuando `aws:SecureTransport` es `false` |
| Salidas | `BucketName`, `BucketArn` y `BucketDomainName`, exportadas como `${AWS::StackName}-<salida>` |

**`LambdaTemplateGenerator.generate()`** escribe `template-presigned-lambda.yaml`:

| Elemento | Qué define |
|---|---|
| Parámetros | `Environment`, `BucketStackName` (por defecto `upload-s3-stack`), `AuthorizerFunctionArn` (sin valor por defecto) y `AllowedOrigin` (valor por defecto igual a `--allowed-origins`) |
| `Globals.Function` | `python3.11`, `Timeout: 10`, `MemorySize: 256`, `x86_64` y las variables `BUCKET_NAME` (importada de `${BucketStackName}-BucketName`), `MAX_FILE_SIZE_MB`, `ALLOWED_EXTENSIONS`, `URL_EXPIRATION_SECONDS` (300) y `ALLOWED_ORIGIN` (`!Ref AllowedOrigin`) |
| `PresignedUrlFunction` | Nombre `upload-presigned-url-${Environment}`, `CodeUri: presigned-function/`, `Handler: lambda_function.lambda_handler`, `Tracing: Active`, una política con `s3:PutObject` sobre `${BucketArn}/uploads/*` y el evento `GetUploadUrl` (`GET /upload-url`) |
| `PresignedApi` | `AWS::Serverless::Api` con nombre `upload-presigned-api-${Environment}`, `StageName: !Ref Environment`, `TracingEnabled: true`, el `Auth` de H-5 y `Cors` con `AllowOrigin` igual al primer origen de `AllowedOrigin`, `AllowHeaders` `'Content-Type,Authorization'` y `AllowMethods` `'GET,OPTIONS'` |
| Salidas | `PresignedUrlFunctionArn` (export `${AWS::StackName}-FunctionArn`) y `ApiEndpoint` (export `${AWS::StackName}-ApiEndpoint`) |

**`LambdaCodeGenerator.generate_handler()`** escribe `lambda_function.py` con la advertencia de revisión profesional como primer comentario. La función `lambda_handler` sigue estos pasos:

1. `cors_headers` decide las cabeceras CORS de la petición (H-7).
2. `read_request` toma `filename` y `content_type` de la cadena de consulta o, si faltan, del cuerpo JSON (H-11).
3. Sin `filename`, o con uno que no es texto, responde 400.
4. `get_extension` toma la extensión en minúsculas y la compara con `ALLOWED_EXTENSIONS` (normalizada: sin espacios ni punto, en minúsculas); una extensión ausente o no permitida da 400.
5. El `content_type` es el pedido o el inferido de la extensión (`application/octet-stream` si la extensión no está en la tabla); si no cumple `CONTENT_TYPE_RE` con `fullmatch`, 400.
6. `generate_s3_key` arma `uploads/<AAAAMMDD>/<uuid>/<nombre saneado>`: `safe_filename` conserva solo el último segmento de la ruta (con separadores de Unix o de Windows), sustituye por `_` todo carácter fuera de `A-Za-z0-9._-`, quita los puntos iniciales, trunca a 100 caracteres y conserva la extensión.
7. `generate_presigned_post` firma el POST con el bucket, la clave exacta, el campo y la condición `Content-Type` y `content-length-range` de 1 byte a `MAX_FILE_SIZE_MB` MB, con vigencia `URL_EXPIRATION_SECONDS`.
8. Responde 200 con `upload_url`, `fields`, `file_key`, `expires_in` y `max_file_size_mb`. Cualquier excepción no prevista responde 500 con «Error interno del servidor», sin detalles, y registra el error.

| Situación | Respuesta |
|---|---|
| Petición válida | 200 con el POST firmado |
| Sin `filename`, o `filename` que no es texto | 400 |
| Extensión ausente o fuera de `ALLOWED_EXTENSIONS` (sin distinguir mayúsculas) | 400 |
| `content_type` que no es un tipo MIME completo (incluidos los que llevan espacios, caracteres de control o un salto de línea final) | 400 |
| Cuerpo que no es un objeto JSON válido, o en base64 inválido | 400 |
| S3 falla al firmar | 500 con «Error interno del servidor» |

**Exports entre plantillas.** Las plantillas se acoplan solo por nombres de export, y `skills/_test_support/test_cross_skill_contracts.py` los verifica.

| Export | Lo produce | Lo consume |
|---|---|---|
| `${AWS::StackName}-BucketName` y `-BucketArn` | `template-s3.yaml` | `template-presigned-lambda.yaml`, que los importa como `${BucketStackName}-BucketName` y `${BucketStackName}-BucketArn`; la guía despliega el bucket con el nombre de stack que `BucketStackName` espera |
| `${AWS::StackName}-BucketDomainName`, `-FunctionArn` y `-ApiEndpoint` | Las dos plantillas | Salidas de consulta; ninguna plantilla las importa |
| `AuthorizerFunctionArn` (salida del stack del authorizer del Skill 03; export `${EnvironmentName}-AuthorizerFunctionArn`) | Skill 03 | Llega como parámetro `AuthorizerFunctionArn`, no por `Fn::ImportValue`: el Skill 04 no importa nada de otro Skill |

---

### C04.3 — Guía del cambio de contrato (`generate_uploads.py`, `MigrationGuideGenerator`, `DeploymentGuideGenerator`)

**Responsabilidad:** documentar el cambio de contrato (de un `multipart/form-data` al backend a dos pasos) con el procedimiento para actualizar el cliente, y el orden de despliegue que exige el authorizer. Las guías son textos con marcadores `@NOMBRE@` que `fill_template` sustituye en una sola pasada; llevan la advertencia de revisión profesional y la nota de dependencia de servicios propietarios en una cita al principio, y las advertencias de configuración (hoy, el origen `*`) como párrafos propios.

| Guía | Secciones |
|---|---|
| `MIGRATION_GUIDE.md` | Aviso de cambio de contrato (de `multipart/form-data` al backend a dos pasos); «Endpoints afectados»; «Flujo ANTES (monolito)»; «Flujo DESPUÉS (serverless)», con el paso 1 con `Authorization`, el paso 2 con los campos de `fields` y `file` al final, HTTP 204 y el registro del archivo en el backend; «Implementación con Progress Tracking»; «Manejo de Errores» (401 o 403 al pedir el POST, 403 y 400 de S3, tamaño y extensión); «Orígenes permitidos (CORS)»; «Procedimiento para actualizar el cliente», con siete pasos; «Migración Incremental»; y «Checklist de Migración» |
| `DEPLOYMENT_GUIDE.md` | «Prerrequisitos»; «Paso 1 — Desplegar S3 Bucket» (nombre de bucket por defecto y qué hacer si ya existe); «Paso 2 — Desplegar Lambda de Presigned URLs» (`AuthorizerFunctionArn` tomado de la salida del stack del authorizer del Skill 03 y prueba con y sin token); «Paso 3 — Probar Upload End-to-End»; «Paso 4 — Configurar CORS (orígenes permitidos) para tu Frontend», con la limitación del preflight de un solo origen y la advertencia sobre `*`; «Monitoreo y Logs»; «Costos» (no suma costos y remite a `STORAGE_STRATEGY_EVALUATION.md`); «Troubleshooting» y «Limpieza (Eliminar Recursos)» |

Las guías no usan cuenta ni región fijas, no citan el dominio de marcador `tu-app.com` y no incluyen cifras de costo. Los comandos usan marcadores como `<ENTORNO>` y `<DOMINIO_DE_TU_APP>`.

---

### Contrato de salida del Skill 04

**Interfaz de línea de comandos:**

```
python generate_uploads.py --manifest <ruta> [--output <dir>] [--bucket-name <nombre>] [--max-file-size <MB>] [--allowed-extensions <lista>] [--allowed-origins <lista>]
```

| Opción | Descripción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|---|
| `--manifest` | Ruta al `migration-manifest.json` del Skill 01 (con o sin BOM UTF-8) | Sí | | Debe existir y ser JSON con la clave `modules` (código 1) |
| `--output` | Directorio de salida | No | `serverless-output/uploads` | |
| `--bucket-name` | Nombre del bucket, sin el sufijo de entorno | No | `taller-uploads-<8 hexadecimales del hash del manifiesto sin metadata>` | No puede estar vacío (código 1); se usa tal cual, sin validar las reglas de nombres de S3 |
| `--max-file-size` | Tamaño máximo de archivo en MB | No | `16` | Entero positivo (código 1; un valor que no es entero lo rechaza `argparse` con el código 2 de uso) |
| `--allowed-extensions` | Extensiones permitidas, separadas por comas | No | `pdf,png,jpg,jpeg,docx,xlsx` | Se normalizan (sin espacios ni punto, en minúsculas, sin repetidos) y debe quedar al menos una (código 1) |
| `--allowed-origins` | Orígenes CORS, separados por comas | No | `https://localhost:3000,https://example.com` | Debe quedar al menos uno (código 1); con `*` advierte |

**Códigos de salida:**

| Código | Condición |
|---|---|
| `0` | Generación exitosa; los siete archivos escritos |
| `1` | El manifiesto no existe, no es un JSON válido o no tiene la clave `modules`; o una opción es inválida |
| `2` | No hay subida de archivos a disco: el manifiesto no tiene ninguna detección (ni `AP-local-filesystem` ni ruta de subida). No se escribe nada. `argparse` usa el mismo código para un error de uso |
| `3` | Error al escribir la salida (por ejemplo, `--output` apunta a un archivo); puede dejar archivos a medias |

Con los códigos 1 y 2 de `main` no se escribe ningún archivo. Las comprobaciones ocurren en este orden y el primer fallo termina el proceso: manifiesto (1), detección (2), opciones (1), construcción del documento (1) y escritura (3). El mensaje de error va a la consola.

**Archivos creados.** Siete rutas fijas, siempre las mismas:

| Ruta bajo `--output` | Componente | Contenido |
|---|---|---|
| `template-s3.yaml` | C04.2 | Bucket privado, cifrado, versionado y con CORS por parámetro |
| `template-presigned-lambda.yaml` | C04.2 | Función de POST prefirmado y API con authorizer, trazado y permiso mínimo |
| `presigned-function/lambda_function.py` | C04.2 | Código de la función |
| `presigned-function/requirements.txt` | C04.2 | `boto3>=1.26.0` |
| `STORAGE_STRATEGY_EVALUATION.md` | C04.1 | Comparación de estrategias y recomendación por endpoint |
| `MIGRATION_GUIDE.md` | C04.3 | Cambio de contrato y procedimiento para actualizar el cliente |
| `DEPLOYMENT_GUIDE.md` | C04.3 | Orden de despliegue, authorizer, orígenes y pruebas |

**Plantillas de referencia.** `templates/` contiene `template-s3.reference.yaml` y `template-presigned-lambda.reference.yaml`, la salida del Generador con las opciones por defecto sobre el monolito de referencia. Cada una es idéntica, byte a byte, a la plantilla que genera el Generador (`test_s04_reference_templates_in_sync.py`), de modo que cambian si cambia el generador o el manifiesto versionado, que determina el nombre del bucket.

---

## Data Models

### Endpoint de subida detectado

`ManifestLoader.extract_upload_endpoints` devuelve una lista de diccionarios, en el orden del manifiesto, que alimenta al Evaluador y a las guías:

| Campo | Contenido |
|---|---|
| `endpoint_id` | El `id` del endpoint en el manifiesto (por ejemplo, `transacciones.subir_adjunto`) |
| `method` | El método HTTP |
| `path` | La ruta |
| `module` | El nombre del módulo |
| `has_antipattern` | `true` si el endpoint tiene `AP-local-filesystem` (detección principal); `false` si se detectó solo por la ruta |

### Estructuras del Evaluador

| Estructura | Campos |
|---|---|
| `Source` | `id` (`F1` a `F15`), `subject`, `value`, `url` y `consulted_on` |
| `Strategy` | `key`, `name`, `has_iac` y `cells` (una celda de texto por dimensión: `size_limit`, `cost`, `latency`, `contract`, `security` y `operations`) |
| `Verdict` | `strategy`, `status` (`Recomendada`, `Recomendada con reservas`, `Viable`, `Complemento` o `Descartada`) y `reason` |
| `Recommendation` | `endpoint_id`, `method`, `path`, `module`, `strategy` y `justification` (cinco textos) |

### Respuesta de la función prefirmada

Ejemplo de una respuesta 200 (los valores de `fields` son los que firma boto3 y se abrevian):

```json
{
  "upload_url": "<URL regional del bucket>",
  "fields": {
    "Content-Type": "application/pdf",
    "key": "uploads/<AAAAMMDD>/<uuid>/informe.pdf",
    "policy": "...",
    "x-amz-signature": "..."
  },
  "file_key": "uploads/<AAAAMMDD>/<uuid>/informe.pdf",
  "expires_in": 300,
  "max_file_size_mb": 16
}
```

Una respuesta de error lleva el cuerpo `{"error": "<motivo>"}`. Toda respuesta lleva `Content-Type: application/json` y las cabeceras CORS que decide `cors_headers` (H-7).

### Variables de entorno de la función

La plantilla define las cinco variables; el código lee `BUCKET_NAME` sin valor por defecto y las demás con el valor de la columna.

| Variable | Origen en la plantilla | Valor por defecto del código |
|---|---|---|
| `BUCKET_NAME` | Importada de `${BucketStackName}-BucketName` | Ninguno: la función no arranca sin ella |
| `MAX_FILE_SIZE_MB` | `--max-file-size` | `16` |
| `ALLOWED_EXTENSIONS` | `--allowed-extensions`, normalizada | `pdf,png,jpg,jpeg,docx` |
| `URL_EXPIRATION_SECONDS` | 300 (constante del script) | `300` |
| `ALLOWED_ORIGIN` | `!Ref AllowedOrigin` | Vacío: sin cabecera CORS |

---

## Correctness Properties

*Una propiedad es una característica o comportamiento que debe ser verdadera en todas las ejecuciones válidas de un sistema. Las propiedades actúan como puente entre especificaciones legibles por humanos y garantías de corrección verificables por máquina.*

La numeración es la de la especificación `skills-anteproyecto-compliance`, que es la que usan los docstrings de las pruebas. Las referencias «Validates» usan los números de criterio de `requirements.md` de esta carpeta. Las tres propiedades se comprueban hoy con ejemplos y no con Hypothesis (ver «Cobertura pendiente»).

---

### Property 23: La evaluación de estrategias de almacenamiento no deja celdas vacías y justifica con datos

*Para cualquier* combinación de opciones de subida y endpoints detectados, ninguna celda de dimensión de la tabla de evaluación está vacía, y la estrategia recomendada para cada endpoint se justifica con al menos un dato tomado del manifiesto o de las opciones de línea de comandos.

**Validates: Requirements 1.3, 1.5**

---

### Property 24: La seguridad del bucket de subidas se mantiene para cualquier configuración, y el comodín se advierte

*Para cualquier* lista de orígenes permitidos pasada al generador, el bucket resultante bloquea el acceso público, cifra los objetos en reposo y restringe CORS exactamente a los orígenes configurados; y siempre que esa lista contiene `*`, se emite una advertencia.

**Validates: Requirements 2.2, 2.4, 2.5**

---

### Property 25: Las subidas prefirmadas son seguras para cualquier nombre de archivo

*Para cualquier* nombre de archivo (incluidos los que tienen separadores de ruta, caracteres de control o extensiones no permitidas), la política de POST prefirmado restringe `content-length-range` y `Content-Type`, y la clave de S3 se deriva de una versión saneada del nombre, sin segmentos de recorrido de ruta.

**Validates: Requirements 2.7**

---

## Error Handling

### Errores fatales (terminan el proceso)

| Condición | Código de salida | Mensaje |
|---|---|---|
| El manifiesto no existe | `1` | `Manifest no encontrado`, con la indicación de ejecutar primero el Skill 01 |
| El manifiesto no es un JSON válido o no tiene la clave `modules` | `1` | El motivo (por ejemplo, `Manifest inválido: falta clave 'modules'`) |
| El manifiesto no tiene ninguna detección (ni `AP-local-filesystem` ni ruta de subida) | `2` | «No hay subida de archivos a disco…»; no se escribe ningún archivo |
| `--allowed-origins` o `--allowed-extensions` sin ningún valor, `--max-file-size` menor o igual que 0, o `--bucket-name` vacío | `1` | El mensaje nombra la opción; no se escribe ningún archivo |
| El Evaluador rechaza su entrada (`ValueError`) | `1` | El motivo |
| Falla la escritura de un archivo | `3` | «Error al escribir archivos», con el motivo; puede dejar archivos a medias |

### Errores no fatales (la generación continúa)

| Condición | Comportamiento | Dónde se informa |
|---|---|---|
| `--allowed-origins` incluye `*` | Se acepta y la plantilla sigue válida | Advertencia en la consola y en las dos guías |
| Un endpoint se detectó solo por su ruta | Se incluye con la marca «detección secundaria por ruta» | Consola y sección 1 del documento |
| `--bucket-name` con un valor propio | Se usa tal cual, sin validar las reglas de nombres de S3 | |

### Errores de la función en ejecución

| Condición | Comportamiento |
|---|---|
| `filename` ausente, que no es texto, o con una extensión no permitida | 400 con el motivo |
| `content_type` inválido | 400 |
| Cuerpo JSON inválido o en base64 inválido | 400 |
| Falla `generate_presigned_post` o cualquier excepción no prevista | 500 con «Error interno del servidor» y el error registrado en la consola de la función |
| Petición sin token | La rechaza API Gateway con el authorizer, sin invocar la función |

### Cobertura pendiente

- Las propiedades 23, 24 y 25 no tienen prueba con Hypothesis (son las tareas opcionales 13.3, 13.5 y 13.7 de la especificación de cumplimiento): se comprueban con ejemplos de los archivos de prueba del Skill.
- Ninguna prueba ejercita el código de salida 3, ni el código 1 de las opciones inválidas de `main` (`--max-file-size` menor o igual que 0, listas vacías, `--bucket-name` vacío), ni el JSON roto; se verificaron ejecutando el Generador en una carpeta temporal. Un manifiesto cuya clave `modules` no es una lista termina con una excepción no capturada de Python (código 1), que ninguna prueba fija ni el Generador trata.
- Ninguna prueba comprueba `Vary: Origin` ni el `*` dentro de una lista de varios orígenes del handler (H-7).
- Las cifras de la sección 5 del documento de evaluación se consultaron a mano el 2026-12-15; ninguna prueba las contrasta con la documentación de AWS, porque el Generador y las pruebas no usan la red.

---

## Testing Strategy

Las pruebas del Skill están en `skills/skill-04-uploads/scripts/tests/` y se ejecutan solas con `python -m pytest -m skill04`. Ejecutan el Generador como subproceso sobre el manifiesto versionado de `monolith/migration-manifest.json` y sobre manifiestos sintéticos, sin depender de la salida de otro Skill y sin llamar a AWS. El handler se carga con boto3 real y sin red. Las bibliotecas de pruebas (cfn-lint, boto3, Hypothesis y las demás) solo están en `requirements-dev.txt`.

| Archivo de pruebas | Qué fija | Requisitos |
|---|---|---|
| `test_s04_strategy_evaluation.py` | Con el Generador como subproceso: el documento se genera para el monolito de referencia; nombra las cuatro estrategias; la tabla tiene las seis dimensiones y ninguna celda vacía; las cifras citan fuente y fecha; cada endpoint tiene estrategia recomendada y una justificación con un dato del manifiesto o de las opciones; con 16 MB la carga por API Gateway y Lambda queda descartada (6 MB y 10 MB); el documento nombra la estrategia con IaC y las que quedan sin IaC; sin ninguna detección el código es 2, no se escribe nada y el mensaje dice que no hay subida de archivos a disco | 1.1, 1.3 a 1.7, 1.9 |
| `test_s04_strategy_module.py` | El módulo `StrategyEvaluator` importado directamente: las cuatro estrategias de P-10, celdas completas, fuentes citadas con URL y fecha, costo sin importes, veredictos por tamaño (5, 6, 7, 10 y 16 MB, y más de 5 GB), endpoint detectado solo por ruta, orden estable, solo el POST prefirmado con IaC, seis secciones en orden, textos canónicos de advertencia, valores hostiles del manifiesto, determinismo, UTF-8 sin BOM y LF, sin rutas locales ni datos personales, solo biblioteca estándar y entradas inválidas | 1.2 a 1.8, 1.10 a 1.13 |
| `test_s04_detection_cli_guides.py` | Detección por el anti-patrón y por la ruta (método y palabras), código 1 sin manifiesto y sin `modules`, código 2 sin endpoints y sin escribir nada, los siete archivos, generación repetida idéntica, `requirements.txt` solo con boto3; las guías: POST a S3 con campos de formulario y `file` al final, ruta real de `/upload-url`, límites configurados, endpoints detectados, una sola línea `Fecha de generación:`, UTF-8 sin BOM y LF, cambio de contrato y procedimiento para actualizar el cliente, sin «tres pasos», token en el paso 1, bucket primero y función después con `AuthorizerFunctionArn` de la salida del Skill 03, orígenes por defecto, advertencia del comodín en la consola y en las guías, advertencia de revisión profesional, nota de servicios propietarios, sin cifras de costo y remisión a `STORAGE_STRATEGY_EVALUATION.md` | 1.8, 1.9, 2.1, 2.5, 2.12, 2.13, 2.15, 2.16 |
| `test_s04_templates.py` | cfn-lint de las dos plantillas; bucket sin acceso público, cifrado, versionado, ciclo de vida, transporte seguro y CORS solo `POST` con los orígenes del parámetro; nombre del bucket; rol con solo `s3:PutObject` sobre `uploads/*`, que cubre las claves del handler; variables de entorno que el código lee; imports iguales a los exports del bucket; ruta `GET /upload-url`; la prueba de `/upload-url` autenticado, sin `xfail`; `AuthorizerFunctionArn` sin valor por defecto y authorizer sin aplicar al preflight; `Tracing: Active` y `TracingEnabled: true`; sin registro de ejecución ni de acceso y sin `AWS::ApiGateway::Account`; parámetros de orígenes y sus valores por defecto; origen `*` aceptado y advertido; `Transform` SAM y `sam validate --lint` si hay SAM_CLI; ningún secreto del entorno en la salida; nombre de bucket por defecto determinista, sin depender del bloque `metadata` ni del orden de las claves, distinto con otro contenido de `modules` y válido para S3 | 2.2 a 2.6, 2.10, 2.11, 2.14 a 2.16 |
| `test_s04_presigned_handler.py` | El handler generado, con boto3 real y sin red: POST firmado para el bucket, tamaño máximo, clave exacta y `Content-Type` fijados, vigencia, tipo inferido o explícito, entradas inválidas con 400, extensión sin distinguir mayúsculas, clave siempre segura y nombre saneado con extensión, fallo de S3 con 500 sin detalles, `filename` y `content_type` de la consulta o del cuerpo JSON con prioridad de la consulta, cuerpos mal formados con 400, `Content-Type` con espacios, caracteres de control o salto de línea final rechazado, y la cabecera CORS con un origen, sin origen configurado y con varios orígenes | 2.7 a 2.9 |
| `test_s04_reference_templates_in_sync.py` | Cada una de las dos Plantillas de referencia de `templates/` es idéntica, byte a byte, a la plantilla que genera el Generador con las opciones por defecto, y ninguna lleva la línea `Fecha de generación:` | 2.17 |

Pruebas transversales de `skills/_test_support/` que también ejecutan este Skill: independencia entre Skills (`test_independence.py`), determinismo (`test_determinism.py`), salida declarada igual a salida creada (`test_docs_match_outputs.py`), política de salida de plantillas, guías e informes (`test_generated_output_policy.py`), plantillas de referencia (`test_reference_templates.py`), ausencia de red y de AWS durante la generación (`test_no_network_no_aws.py`), ausencia de `xfail` huérfanos (`test_no_stale_xfail.py`), contratos de exports entre plantillas (`test_cross_skill_contracts.py`), formato del `SKILL.md` (`test_skill_format.py`) y esta especificación (`test_spec_per_skill.py`).

---

## Relación con Kiro

Esta sección cierra para el Skill 04 la tabla T2 de `design.md` de la especificación `skills-anteproyecto-compliance` (R24.5; OE2, FAS-2). Los archivos citados existen en `.kiro/steering/` y en `.kiro/hooks/`. No modifica el diseño descrito arriba.

| Elemento | Qué acompaña al Skill 04 | Motivo |
|---|---|---|
| Steering | `.kiro/steering/skills-development.md`, `.kiro/steering/project-context.md` y `.kiro/steering/monolith-reference.md` | Fijan las reglas que el agente sigue al editar el Skill 04, las restricciones de alcance del proyecto y el monolito de referencia, cuyo módulo `transacciones` guarda archivos en disco. |
| Hooks | `validate-sam-templates.json` y `validate-skill-md.json`, además de `python-script-lint.json` y `gap-coverage-check.json` | Automatizan durante el desarrollo la validación de las plantillas SAM, el formato del `SKILL.md`, la calidad de los scripts y la cobertura de brechas. |
| Powers | No se empaqueta como Power. | Un Power agrupa Skills, servidores MCP y steering. El Skill 04 no usa ningún servidor MCP porque solo lee el manifiesto y escribe archivos locales, sin red, sin base de datos y sin servicios de AWS. |

### Steering

- `.kiro/steering/skills-development.md`: formato obligatorio del `SKILL.md` (frontmatter, secciones «Cuándo activar este Skill» e «Instrucciones para el agente», uso de `<SKILL_DIR>` en los comandos), estructura de carpetas de un Skill (`scripts/`, `templates/` y `README.md`) y las responsabilidades del Skill 04 (sección «Skill 4: Migrador de Uploads»).
- `.kiro/steering/project-context.md`: objetivo del proyecto, el Skill 04 en la tabla de Skills (migrador de uploads con S3 y URL prefirmadas, capa operacional), IaC con AWS SAM exclusivamente y las restricciones de alcance (solo monolitos Python con Flask y SQLAlchemy, solo AWS, los Skills no refactorizan la lógica de negocio).
- `.kiro/steering/monolith-reference.md`: el monolito de referencia *Taller PyME*, con el upload a filesystem local del módulo `transacciones` y GAP-02 entre sus brechas críticas, que es el caso canónico de prueba del Skill.
- **Ajuste pendiente.** La sección «Skill 4» de `skills-development.md` describe una versión anterior del Skill: lista GAP-02 entre las brechas que cierra (la Matriz_Brechas fija su tope en `parcial`), da como entrada «endpoints con `multipart/form-data` detectados por Skill 1» (el Skill detecta el anti-patrón `AP-local-filesystem` del manifiesto y, como detección secundaria, la ruta de un `POST`), incluye una «Lambda de confirmación post-upload (paso 2)» (el Skill no la genera: el registro del archivo en el backend lo escribe el desarrollador) y dice que evalúa «presigned URL vs CloudFront vs Transfer Acceleration» (evalúa las cuatro estrategias de P-10, entre las que no está Transfer Acceleration). Este spec prevalece. Ese archivo de steering se actualiza en la tarea 19 de la especificación de cumplimiento, no en esta.

### Hooks

| Hook | Evento | Qué pide al agente |
|---|---|---|
| `validate-sam-templates.json` | `fileEdited` sobre `skills/**/*.yaml` y `skills/**/*.yml` (incluye las dos plantillas de referencia de `templates/`; las plantillas que el Generador escribe en `--output` quedan fuera de `skills/` y el hook no las ve) | Comprobar que la plantilla declara `Transform: AWS::Serverless-2016-10-31`, que cada recurso tiene `Type` y `Properties` correctos, que los parámetros están referenciados, que los roles IAM usan mínimo privilegio y que no hay cuenta ni región fijas. Es el hook principal del Skill 04, que genera la plantilla del bucket y la de la función. |
| `validate-skill-md.json` | `fileEdited` sobre `skills/**/SKILL.md` | Comprobar el estándar agentskills.io del `SKILL.md` del Skill 04 (campos del frontmatter, secciones obligatorias, comandos con `<SKILL_DIR>` y menos de 500 líneas) con `python -m pytest skills/_test_support/test_skill_format.py`. |
| `python-script-lint.json` | `fileEdited` sobre `skills/**/scripts/*.py` (incluye `generate_uploads.py` y `strategy_evaluation.py`; no las pruebas de `scripts/tests/`) | Comprobar que el script no llama a servicios externos, que maneja los errores, que tiene docstring y que es compatible con Python 3.9+; los puntos del hook sobre análisis AST y salida JSON son de los Skills de análisis y no aplican a este Generador. El `lambda_function.py` que el Skill escribe llama a S3 cuando Lambda lo ejecuta; el Generador no lo ejecuta ni lo importa. |
| `gap-coverage-check.json` | `postTaskExecution` | Comprobar que el resultado cubre las brechas del Skill (GAP-02) y documentar las pendientes en el `README.md` del Skill. Hoy lee `monolith/serverless_taller/GAP_ANALYSIS.md`; que lea también `docs/MATRIZ_BRECHAS.json` corresponde a la tarea 19.8 de `skills-anteproyecto-compliance` y esta especificación no lo realiza. |

### Powers

El Skill 04 no se empaqueta como Power. El motivo es que un Power agrupa Skills, servidores MCP y steering, y este Skill no usa ningún servidor MCP: el Generador solo lee el manifiesto con la biblioteca estándar y escribe archivos locales, sin conexiones de red, de base de datos ni de AWS. Se entrega como Skill instalable, copiando `skills/skill-04-uploads/` a `.kiro/skills/` o importándolo desde el repositorio de GitHub (RES-6). Si el usuario quiere un Power, puede copiar esa carpeta sin cambios dentro de él.
