# Skill 04 — Migrador de Uploads

**Versión:** 1.1.0  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  

---

## Descripción

El Skill 04 toma el `migration-manifest.json` del Skill 01, detecta los endpoints que guardan archivos en el disco del servidor Flask (anti-patrón **AP-local-filesystem**, GAP-02), compara cuatro estrategias de almacenamiento, recomienda una por endpoint y genera la infraestructura de la estrategia seleccionada: la subida directa del cliente a Amazon S3 con un POST firmado (presigned POST). Genera el bucket, la función que firma el POST detrás de un authorizer, la evaluación de estrategias y las guías para actualizar el cliente.

El Skill solo escribe archivos. No despliega, no invoca la CLI de AWS, no abre conexiones, no modifica el monolito ni el cliente y no migra los archivos que ya están en disco. Usa únicamente módulos de la biblioteca estándar de Python y no necesita credenciales de AWS para generar.

---

## Alcance

**Qué hace:**

- Detecta los endpoints de subida del manifiesto: el anti-patrón `AP-local-filesystem` (detección principal) y un `POST` cuya ruta contiene `adjunto`, `upload`, `archivo`, `file` o `attach` (detección secundaria, marcada «[detección secundaria por ruta]»).
- Evalúa cuatro estrategias en seis dimensiones, recomienda una por endpoint con un dato del manifiesto o de las opciones y cita la fuente y la fecha de cada cifra en `STORAGE_STRATEGY_EVALUATION.md`. No consulta la red.
- Genera IaC solo del POST prefirmado a S3, como plantillas AWS SAM (`Transform: AWS::Serverless-2016-10-31`) que pasan `cfn-lint` y, donde hay SAM CLI, `sam validate --lint`.
- Bucket privado: bloqueo de todo acceso público, cifrado AES-256 en reposo, versionado, ciclo de vida (versiones antiguas a 90 días, cargas multiparte incompletas a 7 días), política que deniega el tráfico sin HTTPS y CORS por el parámetro `AllowedOrigins`.
- Función de POST prefirmado: `GET /upload-url` detrás de un authorizer de tipo TOKEN (cabecera `Authorization`) cuyo ARN llega por el parámetro `AuthorizerFunctionArn`, `Tracing: Active` y `TracingEnabled: true`, rol con `s3:PutObject` solo sobre `uploads/*` y origen CORS por el parámetro `AllowedOrigin`.
- Handler Python 3.11: firma un POST con `content-length-range`, la clave exacta del objeto y el `Content-Type`, sanea el nombre del archivo y lee `filename` y `content_type` de la cadena de consulta o, si faltan, del cuerpo JSON.
- Escribe `MIGRATION_GUIDE.md` (cambio de contrato y procedimiento para actualizar el cliente) y `DEPLOYMENT_GUIDE.md` (orden de despliegue, parámetros y orígenes), con la advertencia de revisión profesional y la nota de servicios propietarios.
- Deriva el nombre del bucket de un hash del contenido del manifiesto sin el bloque `metadata` si no se indica `--bucket-name`: el mismo contenido da el mismo nombre, aunque se vuelva a analizar el monolito.
- Valida las opciones antes de escribir y advierte, en la consola y en las dos guías, si `--allowed-origins` incluye el comodín `*`.

**Qué no hace** (el detalle está en «Limitaciones»):

- No despliega nada ni verifica un despliegue.
- No genera IaC de la carga por API Gateway y Lambda, de EFS ni de CloudFront: los evalúa y los deja sin IaC.
- No genera el authorizer: usa el del Skill 03 (u otro de tipo TOKEN) por su ARN.
- No modifica el monolito ni el cliente: el cambio de contrato lo aplica el desarrollador.
- No activa el registro de ejecución ni de acceso de la etapa del API.

---

## Uso desde Kiro IDE

El Skill se activa por lenguaje natural. Ejemplos de prompts que lo disparan:

```
"Quiero migrar los uploads de archivos a S3"
"Compara las estrategias de almacenamiento para los adjuntos y recomienda una"
"Genera la infraestructura de POST prefirmado para subir archivos"
```

El agente ejecuta el script, lee `STORAGE_STRATEGY_EVALUATION.md` y presenta los endpoints detectados, la tabla de estrategias con la recomendación, la infraestructura generada, los orígenes CORS, el cambio de contrato, el orden de despliegue y los pasos para actualizar el cliente.

---

## Uso desde terminal

`<SKILL_DIR>` es la carpeta donde está instalado el Skill (`.kiro/skills/skill-04-uploads/`, o `skills/skill-04-uploads/` en este repositorio).

### Prerrequisitos

1. El `migration-manifest.json` que genera el **Skill 01**
2. Python 3.9 o superior (no se requieren dependencias adicionales)
3. Para desplegar: SAM CLI, la CLI de AWS con credenciales y el stack del authorizer del **Skill 03**

### Caso básico

```bash
python <SKILL_DIR>/scripts/generate_uploads.py --manifest monolith/migration-manifest.json
```

La salida queda en `serverless-output/uploads/`.

### Con opciones personalizadas

```bash
python <SKILL_DIR>/scripts/generate_uploads.py \
  --manifest monolith/migration-manifest.json \
  --output ./output/uploads \
  --bucket-name my-company-uploads \
  --max-file-size 32 \
  --allowed-extensions "pdf,png,jpg,docx,xlsx" \
  --allowed-origins "https://app.my-company.example,https://localhost:3000"
```

| Opción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|
| `--manifest` | sí | | El archivo debe existir, ser JSON y tener la clave `modules` |
| `--output` | no | `serverless-output/uploads` | Se crea si no existe |
| `--bucket-name` | no | `taller-uploads-<hash del manifiesto sin metadata>` | Nombre sin el sufijo de entorno (la plantilla añade `-<Environment>`). Solo se rechaza el valor vacío: no se valida contra las reglas de nombres de S3 |
| `--max-file-size` | no | `16` | MB; entero positivo |
| `--allowed-extensions` | no | `pdf,png,jpg,jpeg,docx,xlsx` | Se normalizan: minúsculas, sin punto inicial, sin repetidos; debe quedar al menos una |
| `--allowed-origins` | no | `https://localhost:3000,https://example.com` | Debe quedar al menos un origen. Con `*` el script avisa. Es el valor por defecto de los parámetros `AllowedOrigins` y `AllowedOrigin` |

### Códigos de salida

| Código | Condición |
|---|---|
| `0` | Generación completada (siete archivos) |
| `1` | El manifiesto no existe, no es JSON válido o no tiene la clave `modules`, o una opción no es válida (`--max-file-size` menor o igual que 0, `--allowed-extensions` o `--allowed-origins` sin ningún valor, `--bucket-name` vacío). No se escribe ningún archivo |
| `2` | El manifiesto no tiene ninguna detección de subida a disco (ni `AP-local-filesystem` ni una ruta de subida): el mensaje dice «No hay subida de archivos a disco…» y no se escribe nada. `argparse` también devuelve `2` ante un argumento mal formado, por ejemplo un `--max-file-size` que no es un entero |
| `3` | Error al escribir la salida |

---

## Output generado

```
serverless-output/uploads/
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

## Estrategias de almacenamiento evaluadas

`STORAGE_STRATEGY_EVALUATION.md` compara cuatro estrategias en seis dimensiones (límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa; ninguna celda queda vacía). Para el monolito de referencia y las opciones por defecto (`--max-file-size 16`):

| Estrategia | Límite de tamaño de carga | Cambio para el cliente | IaC generado | Veredicto con 16 MB |
|---|---|---|---|---|
| POST prefirmado a S3 | Hasta 5 GB por solicitud; el máximo lo fija la política firmada | Sí: dos pasos | Sí | Recomendada |
| Carga a través de API Gateway y Lambda | 6 MB (Lambda síncrona), con 10 MB en API Gateway: rige 6 MB | Mínimo: el cliente sigue enviando el archivo al endpoint | No | Descartada |
| Sistema de archivos EFS | 47,9 TiB por archivo, pero el archivo llega por Lambda y API Gateway (6 MB) | Mínimo | No | Descartada |
| Distribución con CloudFront | 64 GB de cuerpo de solicitud; no almacena archivos ni guarda en caché las respuestas a POST o PUT | La carga no cambia por sí sola | No | Complemento |

El veredicto depende de las opciones: con más de 6 MB, la carga por API Gateway y Lambda y EFS quedan «Descartada»; con 6 MB o menos quedan «Viable»; con más de 5 GB (5120 MB), el POST prefirmado queda «Recomendada con reservas». CloudFront es siempre un complemento. Cada endpoint recibe su recomendación con una justificación basada en un dato del manifiesto (su `id` y la ubicación del anti-patrón) o de las opciones (`--max-file-size` y `--allowed-extensions`).

El costo de cada estrategia describe su modelo de cobro y enlaza la página oficial de precios con la fecha de consulta; el documento no reproduce importes. Las cifras de límites llevan un marcador `[Fn]` que remite a la tabla de fuentes del documento.

---

## Anti-patrón resuelto

### AP-local-filesystem (GAP-02)

**Problema:**  
El monolito Flask usa `archivo.save('/uploads/file.jpg')` para guardar archivos en disco local. En Lambda, el filesystem es efímero (solo `/tmp`, 512 MB por defecto) y no persiste entre invocaciones.

**Solución aplicada:**

| Monolito (antes) | Serverless (después) |
|------------------|----------------------|
| `archivo.save('/uploads/file.jpg')` | El cliente sube directamente a S3 con un POST firmado |
| Filesystem local, efímero en Lambda | Bucket S3 privado, cifrado y versionado |
| Tamaño limitado por el disco | Máximo `--max-file-size`, que S3 impone con `content-length-range` |

**Arquitectura:**

```
┌────────────┐  Paso 1: GET /upload-url   ┌─────────────┐  valida el   ┌──────────────────────┐
│  Cliente   │  Authorization: Bearer ... │ API Gateway │  token       │ Authorizer (Skill 03) │
│  (Browser) │ ─────────────────────────> │  (X-Ray)    │ ───────────> │ tipo TOKEN            │
│            │                            └──────┬──────┘              └──────────────────────┘
│            │                                   │ token válido
│            │  upload_url + fields       ┌──────▼──────────┐
│            │ <───────────────────────── │ Lambda Presigned │
└─────┬──────┘                            │ POST Generator   │
      │                                   └─────────────────┘
      │ Paso 2: POST <upload_url> (multipart/form-data
      │         con los campos firmados + file)
      ▼
┌─────────────────┐
│   S3 Bucket     │
│ (privado,       │
│  versionado,    │
│  cifrado)       │
└─────────────────┘
```

Son dos pasos hacia S3: pedir el POST firmado y subir el archivo. El registro del archivo en el backend es una llamada aparte (ver «Cambio de contrato»).

---

## Cambio de contrato (Breaking Changes)

⚠️ **IMPORTANTE:** el flujo de upload cambia de un request `multipart/form-data` al backend a dos pasos (pedir el POST firmado y subir el archivo a S3). El cliente debe actualizarse, y el registro del archivo en el backend se hace aparte.

### ANTES (monolito):

```javascript
// Un solo request con FormData
const formData = new FormData();
formData.append('archivo', file);

await fetch('/api/transacciones/123/adjunto', {
  method: 'POST',
  body: formData,
  headers: { 'Authorization': `Bearer ${token}` }
});
```

### DESPUÉS (serverless):

```javascript
// Paso 1: pedir un POST firmado (UPLOAD_API_ENDPOINT = salida ApiEndpoint del stack de la función)
const { upload_url, fields, file_key } = await fetch(
  `${UPLOAD_API_ENDPOINT}?filename=foto.jpg&content_type=image/jpeg`,
  { headers: { 'Authorization': `Bearer ${token}` } }
).then(r => r.json());

// Paso 2: subir directo a S3 (multipart/form-data; la política va firmada, sin token)
const formData = new FormData();
for (const [name, value] of Object.entries(fields)) formData.append(name, value);
formData.append('file', file);   // debe ir al final: S3 ignora lo que venga después de "file"
await fetch(upload_url, { method: 'POST', body: formData });   // 204 si S3 lo acepta

// Registro aparte en el backend: el endpoint ahora recibe JSON, no el archivo
await fetch('/api/transacciones/123/adjunto', {
  method: 'POST',
  body: JSON.stringify({ file_key, filename: file.name, size: file.size, content_type: file.type }),
  headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' }
});
```

`MIGRATION_GUIDE.md` trae el procedimiento completo para actualizar el cliente, el seguimiento de progreso con `XMLHttpRequest` y el manejo de errores. Cambiar el endpoint del monolito para que reciba el JSON de registro es trabajo del desarrollador.

**Ventajas del nuevo flujo:** el archivo no pasa por el backend (no consume su ancho de banda ni sufre sus tiempos de espera), S3 rechaza en el servidor los archivos fuera del rango de tamaño y el cliente puede seguir el progreso de la subida.

---

## Despliegue

El orden importa: la función importa las exportaciones del bucket y exige el authorizer. **Primero el bucket (S3) y después la función, con el parámetro `AuthorizerFunctionArn`.**

### Paso 1: Authorizer del Skill 03

Despliega `template-authorizer.yaml` del Skill 03 si aún no existe. De su stack `<ENTORNO>-authorizer` sale el ARN que recibe la función.

### Paso 2: Bucket S3

```bash
cd serverless-output/uploads
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name upload-s3-stack \
  --parameter-overrides Environment=dev \
  --capabilities CAPABILITY_IAM
```

El stack exporta `BucketName` y `BucketArn`. El nombre del bucket (`<nombre>-<Environment>`) debe ser único en todo S3: si el derivado del manifiesto ya existe, regenera con `--bucket-name`.

### Paso 3: Función de POST prefirmado

```bash
AUTHORIZER_ARN=$(aws cloudformation describe-stacks \
  --stack-name "<ENTORNO>-authorizer" \
  --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \
  --output text)

sam build --template-file template-presigned-lambda.yaml
sam deploy \
  --stack-name upload-lambda-stack \
  --parameter-overrides \
      Environment=dev \
      BucketStackName=upload-s3-stack \
      AuthorizerFunctionArn=$AUTHORIZER_ARN \
  --capabilities CAPABILITY_IAM \
  --resolve-s3
```

`AuthorizerFunctionArn` no tiene valor por defecto: sin él, el despliegue falla. La salida `ApiEndpoint` es la URL que usa el cliente (termina en `/upload-url`).

### Paso 4: Orígenes permitidos

Los orígenes no se editan en las plantillas: llegan como parámetros. `AllowedOrigins` (en `template-s3.yaml`) es la lista de orígenes que pueden subir al bucket y `AllowedOrigin` (en `template-presigned-lambda.yaml`) es el origen, o la lista, que puede llamar a `/upload-url`. Reemplaza los valores por defecto por el dominio real de la aplicación, con ese origen primero, y vuelve a desplegar cada stack con `--parameter-overrides ... AllowedOrigins=<lista>` y `AllowedOrigin=<lista>`.

`DEPLOYMENT_GUIDE.md` trae los comandos completos, la prueba de extremo a extremo con `curl` (sin token, API Gateway responde 401 sin invocar la función), el monitoreo y la limpieza.

---

## Autenticación y orígenes (CORS)

- **Authorizer.** `PresignedApi` declara `UploadsAuthorizer` como authorizer por defecto: función `AuthorizerFunctionArn`, tipo `TOKEN` y cabecera `Authorization`. El Skill no lo genera: el del Skill 03 valida el JWT del monolito. `AddDefaultAuthorizerToCorsPreflight` es `false`, porque el navegador no envía `Authorization` en la petición `OPTIONS` previa.
- **Preflight de un solo origen.** API Gateway responde el preflight con un único valor fijo en `Access-Control-Allow-Origin`, y SAM no admite una lista en `Cors.AllowOrigin`: la plantilla usa el primer origen de `AllowedOrigin`. Con los valores por defecto, el preflight acepta `https://localhost:3000` y no `https://example.com`.
- **El handler valida contra la lista completa.** Con un solo origen devuelve ese valor; con varios, devuelve el `Origin` de la petición solo si está en la lista (más `Vary: Origin`) y, si no está, no emite `Access-Control-Allow-Origin`.
- **Comodín `*`.** El script lo acepta pero avisa en la consola y en las dos guías. Un `*` como único origen devuelve `*`; un `*` dentro de una lista de varios admite cualquier `Origin`, que se devuelve tal cual.

---

## Integración con otros Skills

### Consume desde el Skill 01

- `modules[*].name` y `modules[*].endpoints[*]` (`id`, `method`, `path` y `anti_patterns`): detecta los endpoints con `AP-local-filesystem`

### Consume desde el Skill 03

- La salida `AuthorizerFunctionArn` del stack del authorizer, como parámetro de despliegue. El script no lee nada del Skill 03 ni importa sus exportaciones. Con `--uploads-integration uploads`, el Skill 03 puede enrutar el endpoint de subida de un módulo migrado a esta función (su parámetro `UploadsFunctionArn`); para ese caso el handler también lee `filename` y `content_type` del cuerpo JSON.

### Exporta para otros stacks

- Stack del bucket: `<stack>-BucketName`, `<stack>-BucketArn` y `<stack>-BucketDomainName`
- Stack de la función: `<stack>-FunctionArn` y `<stack>-ApiEndpoint`

La función importa `BucketName` y `BucketArn` del stack del bucket (parámetro `BucketStackName`, por defecto `upload-s3-stack`).

### Brechas de la Matriz de Brechas que aborda

| Brecha | Aporte del Skill | Estado máximo |
|---|---|---|
| GAP-02: upload de archivos, cambio de contrato de la API | POST prefirmado, guía de migración y evaluación de estrategias; el cliente lo actualiza el desarrollador | `parcial` |
| GAP-08: CORS y seguridad de API Gateway | Authorizer en `/upload-url` y orígenes como parámetros del bucket y del API de uploads (el authorizer y el resto del API son del Skill 03) | `parcial` |

Es la cobertura prevista: el cierre lo mide el Medidor de MET-2, no esta documentación.

---

## Costos

No hay cifras de costo en este documento: los precios dependen de la región y del uso. Los recursos que se facturan son el almacenamiento, las solicitudes y la transferencia de S3, las invocaciones de la función y del authorizer, las llamadas del API, X-Ray y CloudWatch. `STORAGE_STRATEGY_EVALUATION.md` describe el modelo de cobro de cada estrategia y enlaza las páginas oficiales de precios con su fecha de consulta; consulta también la [calculadora de precios de AWS](https://calculator.aws/) antes de desplegar.

---

## Testing

Las pruebas están en `skills/skill-04-uploads/scripts/tests/` (`test_s04_*.py`) y comprueban, entre otras cosas, las plantillas con `cfn-lint` y `sam validate --lint`, el authorizer, el rastreo, los permisos y los orígenes como parámetros, el handler cargado con boto3 sin red (política firmada, saneo del nombre, CORS), la evaluación de estrategias, las guías y los códigos de salida, y que las plantillas de `templates/` coinciden con lo que el script genera.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -m skill04
```

Ninguna prueba despliega las plantillas.

---

## Limitaciones

- **La carga por API Gateway y Lambda, EFS y CloudFront se evalúan pero no se generan.** El documento de evaluación las lista como estrategias sin IaC: si adoptas una, escribe su IaC aparte. CloudFront no sustituye a una estrategia de carga: solo sirve de complemento para leer los archivos ya cargados.
- **El cambio de contrato exige actualizar al cliente.** El cliente deja de enviar `multipart/form-data` al backend y pasa a dos pasos, y el endpoint del monolito debe cambiar para recibir el JSON de registro. No hay forma de mantener la compatibilidad con el flujo antiguo sin un proxy. GAP-02 tiene como estado máximo `parcial`: lo anterior es la cobertura prevista, no un cierre.
- **El preflight del API usa un solo origen** (el primero de `AllowedOrigin`); la función valida contra la lista completa.
- **El comodín `*` se advierte pero no se prohíbe.** Un `*` dentro de una lista de varios orígenes se trata en el handler como cualquier `Origin`. El generador solo conoce `--allowed-origins`: no revisa los parámetros que se pasen al desplegar.
- **`--bucket-name` no se valida contra las reglas de nombres de S3**; solo se rechaza el valor vacío. Un nombre inválido se detecta al desplegar el stack del bucket.
- **El nombre de bucket derivado es el mismo para el mismo contenido del manifiesto (sin el bloque `metadata`)**, y los nombres de S3 son globales: si ya existe, usa `--bucket-name`.
- **Sin registro de ejecución ni de acceso en la etapa del API.** API Gateway exige un rol de CloudWatch Logs a nivel de cuenta, que la cuenta no tiene, y el Skill no crea `AWS::ApiGateway::Account`. El trazado X-Ray sí está activo (`TracingEnabled: true` y `Tracing: Active`).
- **Una sola solicitud a S3 admite hasta 5 GB.** Más de 5 GB exige carga multiparte, que el Skill no genera.
- **S3 no valida el contenido del archivo** (virus, malware): considera un escaneo posterior a la subida.
- **No despliega ni verifica un despliegue.** Las plantillas se validan con `cfn-lint` y `sam validate --lint`; ninguna prueba las despliega.
- **La detección secundaria por ruta puede incluir endpoints que no suben archivos.** La consola y el documento la marcan para que la confirmes.
- **No migra los archivos que ya están en disco** ni genera el código del cliente ni el endpoint de registro del archivo en el backend.

---

## Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: el Skill consume el manifiesto que el Skill 01 produce a partir de esos monolitos, y reconoce el guardado con `archivo.save()` de Flask.
- Solo AWS: las plantillas usan S3, Lambda y API Gateway, y el Skill no considera otros proveedores. Migrar a otro proveedor exige rediseñar esta arquitectura.
- Sin refactorizar la lógica de negocio: el Skill no modifica el código del monolito ni genera el endpoint de registro del archivo ni el código del cliente.
- Sin migrar datos de producción: el Skill genera infraestructura y no copia a S3 los archivos que ya están en el disco del servidor.

---

## Scripts y plantillas de referencia

**Script que invoca** (único): `<SKILL_DIR>/scripts/generate_uploads.py`, con la opción `--manifest` (obligatoria) y `--output`, `--bucket-name`, `--max-file-size`, `--allowed-extensions` y `--allowed-origins`. Usa solo la biblioteca estándar de Python.

**Módulo hermano** (lo importa `generate_uploads.py` desde su propia carpeta; no se invoca por separado): `<SKILL_DIR>/scripts/strategy_evaluation.py`, con la tabla de estrategias, la recomendación por endpoint y el texto de `STORAGE_STRATEGY_EVALUATION.md`.

**Plantillas de referencia** (`<SKILL_DIR>/templates/`): son la salida del generador con el monolito de referencia y las opciones por defecto, validadas con `cfn-lint` en la suite de pruebas del repositorio, que comprueba también que coinciden con lo que el script genera:

- `template-s3.reference.yaml`: el bucket y su política.
- `template-presigned-lambda.reference.yaml`: la función de POST prefirmado y el API con authorizer.

---

## Troubleshooting

### Error 401 o 403 al pedir el POST firmado

401: la petición no lleva el encabezado `Authorization`. 403: el authorizer rechazó el token (inválido, vencido o revocado). Envía `Authorization: Bearer <token>` con un token que acepte el authorizer del Skill 03.

### Error 403 al subir a S3

La política firmada expiró (5 minutos), el archivo no cumple sus condiciones (tamaño, `Content-Type`) o falta el campo `file` al final del formulario. Pide un POST firmado nuevo y envía todos los campos de `fields` sin modificarlos, con `file` al final.

### Error de CORS en el navegador

El origen de la aplicación no está en `AllowedOrigins` (bucket) ni en `AllowedOrigin` (función), o es el segundo de la lista y el preflight del API solo acepta el primero:

```bash
aws s3api get-bucket-cors --bucket <bucket-name>
```

Corrige los parámetros y vuelve a desplegar con el origen real primero.

### La función responde "AccessDenied" de S3

El rol de la función solo permite `s3:PutObject` sobre `uploads/*`. Comprueba que `BucketStackName` es el stack que exporta `BucketName` y `BucketArn`.

### El stack del bucket falla porque el nombre ya existe

Los nombres de S3 son globales. Regenera con `--bucket-name <nombre-propio>` y vuelve a desplegar.

---

## Referencias

- [S3 Presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/PresignedUrlUploadObject.html)
- [S3 CORS Configuration](https://docs.aws.amazon.com/AmazonS3/latest/userguide/cors.html)
- [S3 Security Best Practices](https://docs.aws.amazon.com/AmazonS3/latest/userguide/security-best-practices.html)
- [Lambda Authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html)

---

## Checklist de validación

Antes de pasar al Skill 05, verifica:

- [ ] El generador terminó con código `0` y revisaste `STORAGE_STRATEGY_EVALUATION.md`, los permisos y los orígenes
- [ ] Stack del authorizer del Skill 03 desplegado y su `AuthorizerFunctionArn` a mano
- [ ] Stack `upload-s3-stack` desplegado (`CREATE_COMPLETE`)
- [ ] Stack `upload-lambda-stack` desplegado con `AuthorizerFunctionArn`
- [ ] Sin token, el endpoint responde 401; con token, devuelve el POST firmado
- [ ] El cliente usa el flujo de dos pasos y el backend recibe el JSON de registro
- [ ] Los orígenes reales de la aplicación están en `AllowedOrigins` y `AllowedOrigin`, el real primero

---

**Siguiente Skill:** [Skill 05 — Validador](../skill-05-validator/)

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa (AWS Solutions Architecture)  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software
