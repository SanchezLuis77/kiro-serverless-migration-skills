---
name: skill-04-uploads
description: "Genera la infraestructura para migrar uploads de filesystem local a S3 con presigned URLs, resolviendo el anti-patrón AP-local-filesystem (GAP-02). Incluye Lambda para generación de URLs firmadas y guía de migración del cliente. Úsalo cuando el usuario pida: \"migrar uploads\", \"generar s3\", \"presigned url\", \"subir archivos\", \"migrate uploads\", \"file uploads\"."
metadata:
  version: "1.1.0"
  author: "Luis Gerardo Sánchez Ordóñez"
  tags: "aws, serverless, s3, uploads, presigned-url, migration"
---

# Skill 04 — Migrador de Uploads

## Cuándo activar este Skill

Activa este Skill cuando el desarrollador necesite alguna de las siguientes acciones:

- Migrar uploads de archivos del filesystem local a Amazon S3
- Comparar las estrategias de almacenamiento que reemplazan el guardado en disco (POST prefirmado a S3, carga a través de API Gateway y Lambda, EFS y CloudFront) y obtener una recomendación por endpoint
- Generar la infraestructura de la subida directa del cliente a S3 con un POST firmado
- Resolver el anti-patrón **AP-local-filesystem** (GAP-02)
- Crear la Lambda que genera los POST firmados, protegida por el authorizer del Skill 03
- Documentar el cambio de contrato del API: de un `POST multipart/form-data` al backend a dos pasos (pedir el POST firmado y subir el archivo a S3)

**Palabras clave que activan este Skill:** "uploads", "archivos", "s3", "presigned url", "filesystem", "adjuntos", "file upload", "storage migration", "estrategia de almacenamiento"

---

## Alcance del Skill

**Qué hace:**

- Detecta los endpoints de subida del manifiesto. La detección principal es el anti-patrón `AP-local-filesystem`; la secundaria es un `POST` cuya ruta contiene `adjunto`, `upload`, `archivo`, `file` o `attach`, que la consola y el documento de evaluación marcan «[detección secundaria por ruta]».
- Evalúa cuatro estrategias de almacenamiento en seis dimensiones (límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa) y recomienda una por endpoint con un dato del manifiesto o de las opciones. Lo escribe en `STORAGE_STRATEGY_EVALUATION.md`, con la fuente y la fecha de cada cifra. No consulta la red y no da importes en dólares.
- Genera IaC solo de la estrategia seleccionada, el POST prefirmado a S3: plantillas AWS SAM (`Transform: AWS::Serverless-2016-10-31`) que pasan `cfn-lint` y, donde hay SAM CLI, `sam validate --lint`.
- El bucket (`template-s3.yaml`) bloquea todo acceso público, cifra en reposo (AES-256), tiene versionado, un ciclo de vida (versiones antiguas a 90 días y cargas multiparte incompletas a 7) y una política que deniega el tráfico sin HTTPS. Los orígenes CORS llegan por el parámetro `AllowedOrigins`.
- La función (`template-presigned-lambda.yaml`) expone `GET /upload-url` detrás de un authorizer de tipo TOKEN (cabecera `Authorization`) cuyo ARN llega por el parámetro `AuthorizerFunctionArn`, sin valor por defecto. Declara `Tracing: Active` y `TracingEnabled: true`, y su rol concede solo `s3:PutObject` sobre `uploads/*`. El origen CORS llega por el parámetro `AllowedOrigin`.
- Genera el handler Python de la función: firma un POST con `content-length-range`, la clave exacta del objeto y el `Content-Type`, sanea el nombre del archivo y lee `filename` y `content_type` de la cadena de consulta o, si faltan, del cuerpo JSON.
- Genera `MIGRATION_GUIDE.md` (cambio de contrato y procedimiento para actualizar el cliente) y `DEPLOYMENT_GUIDE.md` (orden de despliegue, parámetros, orígenes). Las plantillas, el handler, las guías y la evaluación llevan la advertencia de revisión profesional, y las guías y la evaluación llevan además la nota de servicios propietarios.
- Deriva el nombre del bucket de un hash del contenido del manifiesto sin el bloque `metadata` cuando no se indica `--bucket-name`: el mismo contenido da el mismo nombre, aunque se vuelva a analizar el monolito.
- Valida las opciones antes de escribir y advierte en la consola y en las dos guías si `--allowed-origins` incluye el comodín `*`.

**Qué no hace** (el detalle está en «Limitaciones»):

- No despliega, no invoca la CLI de AWS y no abre conexiones: solo lee el manifiesto y escribe archivos.
- No genera IaC de la carga por API Gateway y Lambda, de EFS ni de CloudFront: los evalúa y los deja sin IaC.
- No genera el authorizer: usa el del Skill 03 (u otro de tipo TOKEN) por su ARN.
- No modifica el monolito ni el cliente: el cambio de contrato lo aplica el desarrollador (cobertura prevista de GAP-02: `parcial`).
- No migra los archivos que ya están en el disco del servidor.
- No activa el registro de ejecución ni de acceso de la etapa del API.

---

## Instrucciones para el agente

> **Rutas:** `<SKILL_DIR>` es la carpeta donde está instalado este Skill (`.kiro/skills/skill-04-uploads/` en el workspace, o `~/.kiro/skills/skill-04-uploads/` si es global). Los comandos se ejecutan desde la raíz del proyecto del usuario.

Sigue estos pasos en orden cuando se active el Skill:

### Paso 1 — Validar prerrequisitos

Verifica que existen los siguientes archivos:

1. **migration-manifest.json** — Generado por el Skill 01
2. **Endpoints de subida detectados** — Con `AP-local-filesystem` o, como detección secundaria, con una ruta de subida

Si el manifiesto no tiene ninguna detección, el script termina con código `2`, no escribe ningún archivo e imprime este aviso. Informa al usuario que este Skill no es necesario para esta migración:

```
ℹ️  No hay subida de archivos a disco: el manifiesto no tiene endpoints con el
   anti-patrón AP-local-filesystem ni con una ruta de subida de archivos.
   Este Skill no es necesario para esta migración; no se escribió ningún archivo.
```

### Paso 2 — Ejecutar el generador de uploads

Ejecuta el script desde la raíz del workspace:

```bash
python <SKILL_DIR>/scripts/generate_uploads.py --manifest <ruta_manifest>
```

Opciones:

- `--output <directorio>`: directorio de salida (por defecto `serverless-output/uploads`).
- `--bucket-name <nombre>`: nombre del bucket sin el sufijo de entorno (por defecto `taller-uploads-<hash del manifiesto sin metadata>`, un hash del contenido del manifiesto sin el bloque `metadata` (fecha de análisis, ruta del monolito, versión del analizador): volver a analizar el mismo monolito no lo cambia; la plantilla le añade `-<Environment>`, por ejemplo `-dev`). Solo se rechaza el valor vacío: no se valida contra las reglas de nombres de S3.
- `--max-file-size <MB>`: tamaño máximo en MB, entero positivo (por defecto `16`).
- `--allowed-extensions <ext,ext>`: extensiones permitidas, sin distinguir mayúsculas ni el punto inicial (por defecto `pdf,png,jpg,jpeg,docx,xlsx`).
- `--allowed-origins <origen,origen>`: orígenes CORS (por defecto `https://localhost:3000,https://example.com`). Son el valor por defecto de los parámetros `AllowedOrigins` y `AllowedOrigin` de las plantillas; reemplázalos por el dominio real de la aplicación.

Verifica el código de salida:

- `0`: generación completada (siete archivos, ver «Output generado»).
- `1`: el manifiesto no existe, no es JSON válido o no tiene la clave `modules`, o una opción no es válida (`--max-file-size` menor o igual que 0, `--allowed-extensions` o `--allowed-origins` sin ningún valor, `--bucket-name` vacío). No se escribe ningún archivo.
- `2`: el manifiesto no tiene ninguna detección de subida a disco (ver el Paso 1). `argparse` también devuelve `2` ante un argumento mal formado, por ejemplo un `--max-file-size` que no es un entero.
- `3`: error al escribir la salida.

Si `--allowed-origins` incluye el comodín `*`, el script termina con código `0` pero imprime una advertencia, y las dos guías la repiten. Transmítela al usuario.

### Paso 3 — Presentar el resumen al desarrollador

Lee `STORAGE_STRATEGY_EVALUATION.md` y presenta de forma estructurada:

1. **Endpoints afectados:**
   - Total de endpoints con uploads: `<N>`
   - Lista de endpoints que requieren migración, con su detección:
     - [POST] /api/transacciones/{orden_id}/adjunto (`AP-local-filesystem`)
     - [... otros endpoints]

2. **Estrategias evaluadas y recomendación.** Presenta la tabla comparativa del documento (sus seis dimensiones están completas) y la estrategia recomendada de cada endpoint con su justificación. Para el Monolito_Referencia y las opciones por defecto (`--max-file-size 16`):

   | Estrategia | Límite de tamaño de carga | Cambio para el cliente | IaC generado | Veredicto con 16 MB |
   |------------|---------------------------|------------------------|--------------|---------------------|
   | POST prefirmado a S3 | Hasta 5 GB por solicitud; el máximo lo fija la política firmada | Sí: dos pasos | Sí | Recomendada |
   | Carga a través de API Gateway y Lambda | 6 MB (Lambda síncrona), con 10 MB en API Gateway: rige 6 MB | Mínimo: el cliente sigue enviando el archivo al endpoint | No | Descartada |
   | Sistema de archivos EFS | 47,9 TiB por archivo, pero el archivo llega por Lambda y API Gateway (6 MB) | Mínimo | No | Descartada |
   | Distribución con CloudFront | 64 GB de cuerpo de solicitud; no almacena archivos ni guarda en caché las respuestas a POST o PUT | La carga no cambia por sí sola | No | Complemento |

   El veredicto depende de las opciones: con más de 6 MB la carga por API Gateway y Lambda y EFS quedan «Descartada», con 6 MB o menos quedan «Viable», y con más de 5 GB (5120 MB) el POST prefirmado queda «Recomendada con reservas». CloudFront es siempre un complemento. Costo, latencia, seguridad y complejidad operativa están en el documento: el costo describe el modelo de cobro y enlaza los precios oficiales con su fecha de consulta, así que no cites importes en dólares.

3. **Infraestructura generada:**
   - Bucket S3 `<bucket_name>-<Environment>`: versionado, cifrado AES-256, acceso público bloqueado, CORS restringido a `AllowedOrigins` y ciclo de vida de 90 días para versiones antiguas
   - Función de POST prefirmado: Python 3.11, 256 MB, 10 segundos, X-Ray activo; la política firmada vale 5 minutos
   - API: `GET /upload-url` con authorizer; el rol de la función solo escribe en `uploads/*`

4. **Orígenes CORS.** El valor por defecto de `AllowedOrigins` (bucket) y de `AllowedOrigin` (función) es la lista de `--allowed-origins`. El preflight (`OPTIONS`) del API usa solo el primer origen de la lista, porque API Gateway y SAM admiten un único valor fijo; la función valida contra la lista completa. Pide al usuario que ponga primero el origen real de su aplicación.

5. **Cambio de contrato:**
   ⚠️ **IMPORTANTE:** el flujo de upload cambia de un request `multipart/form-data` al backend a dos pasos, y el cliente debe actualizarse:

   **ANTES (monolito):**
   ```bash
   # Un solo request multipart/form-data al backend
   POST /api/transacciones/{id}/adjunto
   Content-Type: multipart/form-data

   archivo=@foto.jpg
   ```

   **DESPUÉS (serverless):**
   ```bash
   # Paso 1: pedir un POST firmado (con el token del usuario)
   GET <ApiEndpoint>?filename=foto.jpg
   Authorization: Bearer <token>
   Response: {"upload_url": "https://s3...", "fields": {...}, "file_key": "uploads/..."}

   # Paso 2: el cliente sube directamente a S3 (multipart/form-data)
   POST <upload_url>
   Body: cada campo de "fields" + el campo "file" AL FINAL
   ```

   El registro del archivo en el backend es una llamada aparte (`file_key`, `filename`, `size` y `content_type` en JSON a `POST /api/transacciones/{id}/adjunto`) que el desarrollador implementa en el monolito: el Skill no lo modifica.

6. **Costos:** no cites cifras en dólares. Remite al usuario a `STORAGE_STRATEGY_EVALUATION.md` y a la calculadora de precios de AWS.

Transmite también la advertencia de revisión profesional que llevan las plantillas y las guías: un profesional debe revisar permisos de IAM, CORS, costos y autenticación antes de aplicar la salida en un entorno productivo.

### Paso 4 — Guiar el despliegue

Los comandos completos están en `DEPLOYMENT_GUIDE.md`. El orden importa, porque la función importa las exportaciones del bucket y exige el authorizer: **primero el bucket (S3) y después la función, con el parámetro `AuthorizerFunctionArn`**.

1. Despliega el stack del authorizer del Skill 03 (`template-authorizer.yaml`), si aún no existe.
2. Despliega `template-s3.yaml` con el stack `upload-s3-stack`. Exporta `BucketName` y `BucketArn`. Si el nombre del bucket ya existe en S3 (los nombres son globales), regenera con `--bucket-name`.
3. Toma el ARN del authorizer de la salida `AuthorizerFunctionArn` del stack `<ENTORNO>-authorizer` (el `EnvironmentName` del Skill 03) y despliega la función. Sin ese parámetro el despliegue falla:

   ```bash
   AUTHORIZER_ARN=$(aws cloudformation describe-stacks \
     --stack-name "<ENTORNO>-authorizer" \
     --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \
     --output text)

   sam build --template-file template-presigned-lambda.yaml
   sam deploy --stack-name upload-lambda-stack --capabilities CAPABILITY_IAM --resolve-s3 \
     --parameter-overrides Environment=dev BucketStackName=upload-s3-stack \
     AuthorizerFunctionArn=$AUTHORIZER_ARN
   ```

4. Cambia los orígenes al desplegar con `AllowedOrigins=<lista>` (bucket) y `AllowedOrigin=<lista>` (función), con el origen real de la aplicación primero.
5. Prueba con los `curl` de la guía: sin el encabezado `Authorization`, API Gateway responde 401 sin invocar la función; con un token que acepte el authorizer, devuelve el POST firmado. Ninguna prueba del Skill despliega las plantillas.

### Paso 5 — Guiar la migración del cliente

Informa al usuario sobre los cambios necesarios (`MIGRATION_GUIDE.md` trae el procedimiento, el seguimiento de progreso y el manejo de errores):

```javascript
// Paso 1: pedir un POST firmado (UPLOAD_API_ENDPOINT = salida ApiEndpoint del stack de la función)
const response1 = await fetch(
  `${UPLOAD_API_ENDPOINT}?filename=${encodeURIComponent(file.name)}&content_type=${encodeURIComponent(file.type)}`,
  { headers: { 'Authorization': `Bearer ${token}` } }
);
const { upload_url, fields, file_key } = await response1.json();

// Paso 2: subir directo a S3 (multipart/form-data; la política va firmada, sin token)
const formData = new FormData();
for (const [name, value] of Object.entries(fields)) formData.append(name, value);
formData.append('file', file);   // debe ir al final
await fetch(upload_url, { method: 'POST', body: formData });   // S3 responde 204

// Registro aparte en el backend (el endpoint ahora recibe JSON, no el archivo)
await fetch(`/api/transacciones/${id}/adjunto`, {
  method: 'POST',
  body: JSON.stringify({ file_key, filename: file.name, size: file.size, content_type: file.type }),
  headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' }
});
```

**Ventajas del nuevo flujo:** el archivo no pasa por el backend (no consume su ancho de banda ni sufre sus tiempos de espera), S3 rechaza en el servidor los archivos fuera del rango de tamaño y el cliente puede seguir el progreso de la subida.

---

## Prerrequisitos

- Python 3.9 o superior instalado en el sistema
- **migration-manifest.json** generado por el Skill 01
- El generador no requiere dependencias externas (solo biblioteca estándar) ni credenciales de AWS
- Para desplegar: SAM CLI, la CLI de AWS con credenciales y el stack del authorizer del Skill 03

---

## Output generado

### Estructura de directorios

```
<output_dir>/
├── template-s3.yaml                   # Bucket S3 con su política
├── template-presigned-lambda.yaml     # Función de POST prefirmado y API con authorizer
├── presigned-function/                # Código de la función
│   ├── lambda_function.py            # Handler principal
│   └── requirements.txt              # boto3
├── STORAGE_STRATEGY_EVALUATION.md     # Evaluación de estrategias de almacenamiento
├── MIGRATION_GUIDE.md                 # Guía para migrar el cliente
└── DEPLOYMENT_GUIDE.md                # Guía de despliegue
```

El Skill crea exactamente estos siete archivos y ningún otro (UTF-8 sin BOM y saltos de línea LF), y no modifica ningún archivo del monolito. Las guías y la evaluación llevan una línea `Fecha de generación: AAAA-MM-DD`, que es la única parte de la salida que cambia entre ejecuciones con el mismo manifiesto y las mismas opciones.

---

## Características técnicas

### Resolución de anti-patrones

#### AP-local-filesystem
**Problema:** archivos guardados en el disco local del servidor Flask con `archivo.save(ruta_local)`. En Lambda, el filesystem es efímero (solo `/tmp`, 512 MB por defecto) y no persiste entre invocaciones.

**Solución aplicada:**

| Monolito (antes) | Serverless (después) |
|------------------|----------------------|
| `archivo.save('/uploads/file.jpg')` | El cliente sube directamente a S3 con un POST firmado |
| Filesystem local, efímero en Lambda | Bucket S3 privado, cifrado y versionado |
| Tamaño limitado por el disco | Máximo `--max-file-size`, que S3 impone con `content-length-range` |

**Flujo de POST firmado (presigned POST):**
```python
# La función genera una política firmada
s3_client = boto3.client('s3', config=Config(signature_version='s3v4'))
presigned = s3_client.generate_presigned_post(
    Bucket=bucket_name,
    Key=f'uploads/{fecha}/{uuid4()}/{nombre_seguro}',
    Fields={'Content-Type': content_type},
    Conditions=[
        {'Content-Type': content_type},
        ['content-length-range', 1, max_bytes],   # S3 rechaza archivos fuera de rango
    ],
    ExpiresIn=300  # 5 minutos
)

# Cliente: POST multipart a presigned['url'] con presigned['fields'] + el archivo
```

**Seguridad:**
- ✅ La política firmada vale solo 5 minutos
- ✅ S3 valida bucket, clave exacta, `Content-Type` y tamaño máximo con la política firmada
- ✅ El nombre del archivo se sanea: la clave nunca contiene rutas ni caracteres de control
- ✅ El cliente no necesita credenciales de AWS
- ✅ El bucket no es público y `/upload-url` exige el authorizer

### Configuración del bucket

```yaml
PublicAccessBlockConfiguration:
  BlockPublicAcls: true
  BlockPublicPolicy: true
  IgnorePublicAcls: true
  RestrictPublicBuckets: true
CorsConfiguration:
  CorsRules:
    - AllowedOrigins: !Ref AllowedOrigins   # parámetro CommaDelimitedList
      AllowedMethods: [POST]
      AllowedHeaders: ['*']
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
```

### Función de POST prefirmado

**Entrada** (`filename` y `content_type` también pueden venir en un cuerpo JSON; la cadena de consulta tiene prioridad, y sin `content_type` se infiere de la extensión):
```json
{
  "queryStringParameters": {
    "filename": "foto equipo.jpg",
    "content_type": "image/jpeg"
  },
  "headers": { "Origin": "https://localhost:3000" }
}
```

**Salida** (cuerpo de la respuesta 200; la clave sanea el nombre y los campos de `fields` son los de la política firmada):
```json
{
  "upload_url": "https://<bucket>.s3.amazonaws.com/",
  "fields": {
    "Content-Type": "image/jpeg",
    "key": "uploads/20261215/<uuid>/foto_equipo.jpg",
    "x-amz-algorithm": "AWS4-HMAC-SHA256",
    "x-amz-credential": "...", "x-amz-date": "...", "policy": "...", "x-amz-signature": "..."
  },
  "file_key": "uploads/20261215/<uuid>/foto_equipo.jpg",
  "expires_in": 300,
  "max_file_size_mb": 16
}
```

Un `filename` ausente, una extensión no permitida o un `content_type` inválido dan 400 con `{"error": "..."}`; un fallo interno da 500 sin detalles. La cabecera `Access-Control-Allow-Origin` sale de `ALLOWED_ORIGIN`: con un solo origen, ese valor; con varios, el `Origin` de la petición solo si está en la lista (más `Vary: Origin`), y si no está, ninguna cabecera. La función no lee `requestContext`: la autenticación la aplica el authorizer antes de invocarla.

---

## Integración con otros Skills

### ⬅️ Consume desde el Skill 01:
- `modules[*].name` y `modules[*].endpoints[*]` (`id`, `method`, `path` y `anti_patterns`): detecta los endpoints con `AP-local-filesystem`

### ⬅️ Consume desde el Skill 03:
- La salida `AuthorizerFunctionArn` del stack del authorizer, como parámetro de despliegue (`AuthorizerFunctionArn`). El script no lee nada del Skill 03 ni importa sus exportaciones. Con `--uploads-integration uploads`, el Skill 03 puede enrutar el endpoint de subida de un módulo migrado a esta función (su parámetro `UploadsFunctionArn`); para ese caso el handler también lee `filename` y `content_type` del cuerpo JSON.

### ➡️ Exporta para otros stacks:
- Stack del bucket: `<stack>-BucketName`, `<stack>-BucketArn` y `<stack>-BucketDomainName`
- Stack de la función: `<stack>-FunctionArn` y `<stack>-ApiEndpoint`

La función importa `BucketName` y `BucketArn` del stack del bucket (parámetro `BucketStackName`, por defecto `upload-s3-stack`).

---

## Limitaciones

1. **La carga por API Gateway y Lambda, EFS y CloudFront se evalúan pero no se generan.** `STORAGE_STRATEGY_EVALUATION.md` las compara y las marca como estrategias sin IaC: si el desarrollador adopta una, debe escribir su IaC aparte. CloudFront no sustituye a una estrategia de carga y solo sirve de complemento para leer los archivos ya cargados.

2. **El cambio de contrato exige actualizar al cliente.** El cliente deja de enviar `multipart/form-data` al backend y pasa a dos pasos, y el endpoint del monolito que recibía el archivo debe cambiar para recibir el JSON de registro. No hay forma de mantener la compatibilidad con el flujo antiguo sin un proxy. El Skill no modifica el cliente ni el monolito, de modo que GAP-02 (cambio de contrato de la API) tiene como estado máximo `parcial`: lo anterior es la cobertura prevista, y el cierre lo mide el Medidor de MET-2, no esta documentación.

3. **El preflight del API usa un solo origen.** API Gateway responde la petición `OPTIONS` con un único valor fijo en `Access-Control-Allow-Origin`, y SAM no admite una lista en `Cors.AllowOrigin`: la plantilla usa el primer origen de `AllowedOrigin`. Con los valores por defecto, el preflight acepta `https://localhost:3000` y no `https://example.com`. La función sí valida contra la lista completa.

4. **El comodín `*` se advierte pero no se prohíbe.** El script y las guías lo avisan, y el handler lo trata así: un `*` como único origen devuelve `*`, y un `*` dentro de una lista de varios admite cualquier `Origin`, que se devuelve tal cual. El generador solo conoce `--allowed-origins`: no revisa los parámetros que se pasen al desplegar.

5. **`--bucket-name` no se valida contra las reglas de nombres de S3.** Solo se rechaza el valor vacío; el nombre se escribe tal cual en la plantilla, así que uno que no cumpla las reglas de S3 (por ejemplo con mayúsculas o guiones bajos) se detecta al desplegar el stack del bucket, no al generar.

6. **El nombre derivado es el mismo para el mismo contenido del manifiesto (sin el bloque `metadata`), y los nombres de S3 son globales.** Quien use el mismo contenido obtiene el mismo nombre de bucket; si ya existe, regenera con `--bucket-name`.

7. **Sin registro de ejecución ni de acceso en la etapa del API.** API Gateway exige un rol de CloudWatch Logs a nivel de cuenta, que la cuenta no tiene, y el Skill no crea `AWS::ApiGateway::Account`. El trazado X-Ray sí está activo (`TracingEnabled: true` y `Tracing: Active`).

8. **Una sola solicitud a S3 admite hasta 5 GB.** Con un `--max-file-size` mayor, la evaluación recomienda el POST prefirmado «con reservas»: más de 5 GB exige carga multiparte, que el Skill no genera.

9. **S3 no valida el contenido del archivo** (virus, malware). Considera un escaneo posterior a la subida; el Skill no lo genera.

10. **No despliega ni verifica un despliegue.** Las plantillas se validan con `cfn-lint` y `sam validate --lint`; ninguna prueba las despliega. Sin el authorizer del Skill 03 u otro equivalente de tipo TOKEN, el despliegue de la función falla.

11. **La detección secundaria por ruta puede incluir endpoints que no suben archivos** (una ruta con `file` o `upload` en un `POST`). La consola y el documento la marcan para que el desarrollador la confirme.

12. **No incluye cifras de costo.** Los precios dependen de la región y del uso: consulta la calculadora de precios de AWS y las fuentes de `STORAGE_STRATEGY_EVALUATION.md`.

**Brechas de la Matriz de Brechas que aborda.** GAP-02 (upload de archivos, cambio de contrato de la API) y, en lo que le toca, GAP-08 (CORS y seguridad de API Gateway: aquí solo el authorizer de `/upload-url` y los orígenes como parámetros del bucket y del API de uploads; el authorizer y el resto del API son del Skill 03). Las dos tienen estado máximo `parcial`.

Las capacidades de «Qué hace» tienen pruebas en `scripts/tests/` (`test_s04_*.py` en el repositorio de desarrollo). Las pruebas de las plantillas comprueban su estructura (`cfn-lint`, `sam validate --lint`, recursos, parámetros y permisos) y las del handler lo cargan con boto3 sin red, pero ninguna comprueba el comportamiento desplegado: antes de desplegar, revisa en las plantillas los permisos de IAM, los orígenes CORS y el authorizer.

---

## Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: el Skill consume el manifiesto que el Skill 01 produce a partir de esos monolitos, y reconoce el guardado con `archivo.save()` de Flask.
- Solo AWS: las plantillas usan S3, Lambda y API Gateway, y el Skill no considera otros proveedores. Migrar a otro proveedor exige rediseñar esta arquitectura.
- Sin refactorizar la lógica de negocio: el Skill no modifica el código del monolito ni genera el endpoint de registro del archivo ni el código del cliente.
- Sin migrar datos de producción: el Skill genera infraestructura y no copia a S3 los archivos que ya están en el disco del servidor.

---

## Scripts y plantillas de referencia

**Script que invoca** (único): `<SKILL_DIR>/scripts/generate_uploads.py`, con la opción `--manifest` (obligatoria) y `--output`, `--bucket-name`, `--max-file-size`, `--allowed-extensions` y `--allowed-origins`. Usa solo la biblioteca estándar de Python.

**Módulo hermano** (lo importa `generate_uploads.py` desde su propia carpeta; no se invoca por separado): `<SKILL_DIR>/scripts/strategy_evaluation.py`, que contiene la tabla de estrategias, la recomendación por endpoint y el texto de `STORAGE_STRATEGY_EVALUATION.md`.

**Plantillas de referencia** (`<SKILL_DIR>/templates/`): son la salida del generador con el Monolito_Referencia y las opciones por defecto, validadas con `cfn-lint` en la suite de pruebas del repositorio, que comprueba también que coinciden con lo que el script genera:

- `template-s3.reference.yaml`: el bucket y su política.
- `template-presigned-lambda.reference.yaml`: la función de POST prefirmado y el API con authorizer.

---

## Troubleshooting

### Error 401 o 403 al pedir el POST firmado

**Causa:** 401: la petición no lleva el encabezado `Authorization`. 403: el authorizer rechazó el token (inválido, vencido o revocado).

**Solución:** envía `Authorization: Bearer <token>` con un token que acepte el authorizer del Skill 03.

### Error 403 al subir a S3

**Causa:** la política firmada expiró (5 minutos), el archivo no cumple sus condiciones (tamaño, `Content-Type`) o falta el campo `file` al final del formulario.

**Solución:** pide un POST firmado nuevo y envía todos los campos de `fields` sin modificarlos, con `file` al final.

### Error de CORS en el navegador

**Causa:** el origen de la aplicación no está en `AllowedOrigins` (bucket) ni en `AllowedOrigin` (función), o es el segundo de la lista y el preflight del API solo acepta el primero.

**Solución:**
```bash
# Verificar CORS del bucket
aws s3api get-bucket-cors --bucket <bucket-name>
```
Corrige los parámetros y vuelve a desplegar con el origen real primero.

### La función responde "AccessDenied" de S3

**Causa:** el rol de la función solo permite `s3:PutObject` sobre `uploads/*` y la clave quedó fuera de ese prefijo, o el parámetro `BucketStackName` apunta a otro stack.

**Solución:** comprueba que `BucketStackName` es el stack que exporta `BucketName` y `BucketArn`; el handler solo firma claves `uploads/AAAAMMDD/<uuid>/<nombre>`.

### El stack del bucket falla porque el nombre ya existe

**Causa:** los nombres de S3 son globales y el nombre derivado del manifiesto lo usa otra cuenta o stack.

**Solución:** regenera con `--bucket-name <nombre-propio>` y vuelve a desplegar.

---

## Referencias

- [S3 Presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html)
- [S3 CORS Configuration](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cors.html)
- [S3 Security Best Practices](https://docs.aws.amazon.com/AmazonS3/latest/userguide/security-best-practices.html)
- [Lambda Authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html)

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
