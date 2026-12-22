# Sesión 15.1: Skill 04 en Kiro IDE

Registro de la sesión de prueba del Skill 04 (FAS-3, R25.4). La ejecutó el usuario en el mismo equipo y el mismo proyecto de las sesiones 6.1, 9.1 y 12.1, sin los Skills ni el repositorio de desarrollo. Este archivo conserva lo que mostró Kiro. Las rutas locales se sustituyeron por `<proyecto>` (carpeta del proyecto) y `~` (carpeta del usuario), el eco repetido del terminal se omitió, y el formato (tablas y bloques de comandos) que el documento de Word había perdido se restauró.

## Datos de la sesión

| Campo | Valor |
|-------|-------|
| Fecha | 2026-12-22 (la carpeta `serverless-output/uploads` figura modificada el 22/12/2026 a las 00:13 en el listado de la sesión 18.1) |
| Versión de Kiro | 1.7.61 (user setup), Kiro Agent 0.66.172; el usuario confirmó que es la misma versión que en las sesiones anteriores (datos completos en `docs/sesiones-kiro/sesion-6.1-skill-01.md`) |
| Prompt | `Genera la migración de uploads con el Skill 04` |
| Activación | automática: Kiro cargó el Skill (`Loaded skill: skill-04-uploads`) sin que el usuario escribiera `/skill-04-uploads` |
| Proyecto | el de las sesiones 6.1, 9.1 y 12.1, con `monolith/migration-manifest.json` generado en la 6.1 |
| Ubicación del Skill | carpeta global `~\.kiro\skills\skill-04-uploads\` (la ruta que usó el comando), igual que los Skills de las sesiones anteriores |
| Versión de los Skills | rama `main`; el último commit del repositorio al momento de la sesión era `55c79d3` |
| Archivos producidos | 7 archivos bajo `serverless-output/uploads/`: `template-s3.yaml`, `template-presigned-lambda.yaml`, `presigned-function/lambda_function.py`, `presigned-function/requirements.txt`, `STORAGE_STRATEGY_EVALUATION.md`, `MIGRATION_GUIDE.md` y `DEPLOYMENT_GUIDE.md`. Se listaron los archivos modificados después del manifiesto de la sesión 6.1: aparecieron estos 7, los 26 de la sesión 12.1 y los 16 de la 9.1 (49 en total), y ningún otro |
| Créditos y tiempo | 0.58 créditos y 52 s, según el propio Kiro al final de la respuesta |

## Verificación frente a la tarea 15.1

| Criterio | Resultado |
|----------|-----------|
| El Skill se activa | Sí, por activación automática. Antes de ejecutar, Kiro comprobó el contenido del espacio de trabajo (`persistence` y `strangler` de las sesiones anteriores) y que existía el manifiesto |
| Tabla de estrategias con la recomendación | Sí: cuatro estrategias con su veredicto (POST prefirmado a S3 recomendada, API Gateway y Lambda y EFS descartadas, CloudFront como complemento) |
| Bucket privado y función con `AuthorizerFunctionArn` | Sí: el bucket bloquea el acceso público y la función exige `AuthorizerFunctionArn`, que no tiene valor por defecto |
| Explicación del cambio de contrato para el cliente | Sí: aviso de cambio incompatible, flujo anterior y flujo nuevo en dos pasos, y un ejemplo para el cliente |
| No se despliega | Correcto: los comandos `sam deploy` se presentaron como instrucciones y no se ejecutaron |

Las cifras de la consola coinciden con las de la salida de referencia: 1 endpoint con uploads (`POST /api/transacciones/{orden_id}/adjunto`, `AP-local-filesystem`), bucket `taller-uploads-becb2832` (el mismo nombre que genera el Skill sobre el manifiesto versionado, porque el hash excluye el bloque `metadata`, que en este equipo lleva otra ruta), POST firmado de 300 s, máximo de 16 MB y extensiones `pdf,png,jpg,jpeg,docx,xlsx`.

El agente de desarrollo regeneró la salida del Skill 04 sobre el mismo monolito y comparó el resumen de Kiro con ella. Coinciden las cuatro estrategias con sus límites (5 GB, 6 MB, 47,9 TiB y 64 GB) y veredictos, el bucket (versionado, AES-256, acceso público bloqueado, ciclo de vida de 90 días para versiones antiguas y de 7 días para cargas multiparte incompletas, CORS con `AllowedOrigins`), la función (Python 3.11, 256 MB, 10 s, X-Ray activo, `s3:PutObject` sobre `uploads/*`), el authorizer de tipo TOKEN con `AuthorizerFunctionArn` obligatorio, los parámetros `filename` y `content_type` de la petición y los campos `upload_url`, `fields` y `file_key` de la respuesta, y los nombres de pila y parámetros del orden de despliegue (`upload-s3-stack`, `upload-lambda-stack`, `BucketStackName`).

## Observaciones

1. **Qué leyó Kiro.** Kiro solo leyó `STORAGE_STRATEGY_EVALUATION.md`. El resto del resumen (bucket, función, contrato, orden de despliegue y ejemplo del cliente) lo tomó de la documentación del Skill y de la consola; todo coincide con las plantillas y las guías generadas.
2. **Tabla resumida.** La tabla de estrategias de Kiro muestra cuatro columnas (límite de tamaño, cambio para el cliente, IaC generado y veredicto). La evaluación generada compara seis dimensiones (límite, costo, latencia, cambio de contrato, seguridad y complejidad operativa), y Kiro omitió costo, latencia, seguridad y complejidad operativa y añadió la columna «IaC generado», que es cierta: solo la estrategia recomendada genera IaC.
3. **Ejemplos resumidos.** El orden de despliegue y el ejemplo en JavaScript para el cliente son un resumen de Kiro de las guías; no se cotejaron línea por línea.
4. **Aviso de servicios propietarios.** Kiro incluyó la advertencia de revisión profesional y la nota de que los archivos usan servicios propietarios de AWS, como exige R28.5.
5. **Eco del terminal.** El terminal repitió cada comando carácter a carácter mientras se escribía. Es un efecto del terminal y no del Skill.

## Transcripción

**Usuario:** Genera la migración de uploads con el Skill 04

**Kiro:** (1 tool call) Loaded skill: skill-04-uploads

**Kiro:** Skill cargado. Ahora verifico los prerrequisitos del workspace.

**Kiro:** (3 tool calls)

Listar los archivos del workspace:

```text
Get-ChildItem "<proyecto>" -Name

monolith
serverless-output
```

Listar el contenido de `serverless-output`:

```text
Get-ChildItem "<proyecto>\serverless-output" -Name

persistence
strangler
```

Buscar `migration-manifest.json`:

```text
Get-ChildItem "<proyecto>" -Recurse -Filter "migration-manifest.json" | Select-Object FullName

FullName
--------
<proyecto>\monolith\migration-ma...
```

**Kiro:** Manifiesto encontrado. Ejecuto el generador de uploads.

**Kiro:** (1 tool call) Generar la infraestructura de uploads desde el manifiesto:

```text
python "~\.kiro\skills\skill-04-uploads\scripts\generate_uploads.py" --manifest "<proyecto>\monolith\migration-manifest.json" --output "<proyecto>\serverless-output\uploads"

======================================================================
Skill 04 — Migrador de Uploads
Versión: 1.1.0
======================================================================
📄 Cargando manifest: <proyecto>\monolith\migration-manifest.json
✅ Detectados 1 endpoint(s) con uploads:
   • [POST] /api/transacciones/{orden_id}/adjunto [AP-local-filesystem]
🔧 Generando templates CloudFormation...
🐍 Generando código Lambda...
⚖  Evaluando estrategias de almacenamiento...
📖 Generando guías de migración y despliegue...
💾 Escribiendo archivos en: <proyecto>\serverless-output\uploads
   📄 template-s3.yaml
   📄 template-presigned-lambda.yaml
   📄 presigned-function/lambda_function.py
   📄 presigned-function/requirements.txt
   📄 STORAGE_STRATEGY_EVALUATION.md
   📄 MIGRATION_GUIDE.md
   📄 DEPLOYMENT_GUIDE.md
✅ Archivos generados exitosamente en: <proyecto>\serverless-output\uploads
======================================================================
✅ Generación completada exitosamente
======================================================================
📦 Infraestructura generada:
   • S3 bucket: taller-uploads-becb2832
   • Presigned POST expiration: 300s (5 minutos)
   • Max file size: 16 MB
   • Allowed extensions: pdf,png,jpg,jpeg,docx,xlsx
⚠  BREAKING CHANGE:
   El flujo de upload pasa de 1 request al backend (multipart/form-data) a dos pasos:
   pedir un POST firmado y subir el archivo directo a S3. El registro del archivo en el
   backend se describe aparte. Lee MIGRATION_GUIDE.md para detalles.
📚 Siguiente paso:
   1. Lee <proyecto>\serverless-output\uploads/STORAGE_STRATEGY_EVALUATION.md (estrategia recomendada y alternativas)
   2. Lee <proyecto>\serverless-output\uploads/DEPLOYMENT_GUIDE.md y despliega: primero el bucket (S3) y luego
      la función, con el parámetro AuthorizerFunctionArn del Skill 03
   3. Actualiza el cliente según MIGRATION_GUIDE.md
```

**Kiro:** Generación exitosa. Leo STORAGE_STRATEGY_EVALUATION.md para armar el resumen.

**Kiro:** (1 tool call) Read File: STORAGE_STRATEGY_EVALUATION.md

**Kiro:**

### ✅ Skill 04 — Migración de Uploads completada

Los 7 archivos se generaron en serverless-output/uploads/. Aquí está el resumen completo:

#### 1. Endpoints afectados

| Método | Ruta | Módulo | Detección |
|--------|------|--------|-----------|
| POST | /api/transacciones/{orden_id}/adjunto | transacciones | AP-local-filesystem |

#### 2. Estrategias evaluadas y recomendación

| Estrategia | Límite de tamaño | Cambio para el cliente | IaC generado | Veredicto (16 MB) |
|------------|------------------|------------------------|--------------|-------------------|
| POST prefirmado a S3 | Hasta 5 GB por solicitud | Sí: dos pasos | ✅ Sí | Recomendada |
| Carga por API Gateway + Lambda | 6 MB (Lambda síncrona) | Mínimo | ❌ No | Descartada |
| EFS | 47,9 TiB (pero llega por Lambda: 6 MB) | Mínimo | ❌ No | Descartada |
| CloudFront | 64 GB (no almacena archivos) | No cambia la carga | ❌ No | Complemento |

Por qué se descarta API Gateway + Lambda y EFS: con --max-file-size 16 MB, ambas quedan fuera porque Lambda síncrona tiene un tope de 6 MB y el POST prefirmado a S3 admite hasta 5 GB por solicitud, con límite fijado por la política firmada (content-length-range).

#### 3. Infraestructura generada

- Bucket S3 taller-uploads-becb2832-<Environment>: versionado, AES-256, acceso público bloqueado, CORS restringido a AllowedOrigins, ciclo de vida de 90 días para versiones antiguas y 7 días para cargas multiparte incompletas.
- Función presigned POST: Python 3.11, 256 MB, 10 s de timeout, X-Ray activo. La política firmada caduca en 5 minutos. El rol concede solo s3:PutObject sobre uploads/*.
- API Gateway: GET /upload-url protegido por un authorizer de tipo TOKEN (ARN por parámetro AuthorizerFunctionArn, obligatorio).

#### 4. Orígenes CORS

Los valores por defecto son https://localhost:3000,https://example.com. El preflight (OPTIONS) del API acepta solo el primer origen de la lista (limitación de SAM). La función valida contra la lista completa. Cuando despliegues, pon el dominio real de tu aplicación primero:

```bash
sam deploy ... --parameter-overrides AllowedOrigins="https://tuapp.com,https://localhost:3000"
```

#### 5. Cambio de contrato ⚠️

BREAKING CHANGE: el flujo de upload cambia de un solo POST multipart/form-data al backend a dos pasos:

Antes (monolito):

```text
POST /api/transacciones/{id}/adjunto
Content-Type: multipart/form-data
archivo=@documento.pdf
```

Después (serverless):

```text
# Paso 1 — pedir el POST firmado (token del usuario)
GET <ApiEndpoint>?filename=documento.pdf&content_type=application/pdf
Authorization: Bearer <token>
# → { "upload_url": "https://s3...", "fields": {...}, "file_key": "uploads/..." }

# Paso 2 — subir directo a S3 (sin token, con los campos de "fields")
POST <upload_url>   ← multipart/form-data, campo "file" AL FINAL

# Registro en el backend (ahora recibe JSON, no el archivo)
POST /api/transacciones/{id}/adjunto
{ "file_key": "...", "filename": "...", "size": ..., "content_type": "..." }
```

#### 6. Orden de despliegue

El orden importa: la función importa las exportaciones del bucket y requiere el ARN del authorizer del Skill 03.

```bash
# 1. Bucket S3
sam build --template-file serverless-output/uploads/template-s3.yaml
sam deploy --stack-name upload-s3-stack --capabilities CAPABILITY_IAM --resolve-s3

# 2. Obtener ARN del authorizer (Skill 03)
AUTHORIZER_ARN=$(aws cloudformation describe-stacks \
  --stack-name "<ENTORNO>-authorizer" \
  --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \
  --output text)

# 3. Función presigned
sam build --template-file serverless-output/uploads/template-presigned-lambda.yaml
sam deploy --stack-name upload-lambda-stack --capabilities CAPABILITY_IAM --resolve-s3 \
  --parameter-overrides Environment=dev BucketStackName=upload-s3-stack \
  AuthorizerFunctionArn=$AUTHORIZER_ARN
```

#### 7. Migración del cliente

```javascript
// Paso 1: pedir el POST firmado
const r1 = await fetch(
  `${UPLOAD_API_ENDPOINT}?filename=${encodeURIComponent(file.name)}&content_type=${encodeURIComponent(file.type)}`,
  { headers: { 'Authorization': `Bearer ${token}` } }
);
const { upload_url, fields, file_key } = await r1.json();

// Paso 2: subir directo a S3 (sin token)
const form = new FormData();
for (const [k, v] of Object.entries(fields)) form.append(k, v);
form.append('file', file);  // debe ir al final
await fetch(upload_url, { method: 'POST', body: form });  // S3 responde 204

// Registro en el backend (ahora JSON, no el archivo)
await fetch(`/api/transacciones/${id}/adjunto`, {
  method: 'POST',
  body: JSON.stringify({ file_key, filename: file.name, size: file.size, content_type: file.type }),
  headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' }
});
```

⚠️ Revisión profesional requerida: antes de desplegar en producción, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación. Los archivos generados usan servicios propietarios de AWS; migrar a otro proveedor exige rediseñar la arquitectura.

Los detalles completos están en DEPLOYMENT_GUIDE.md y MIGRATION_GUIDE.md.

Est. Credits Used: 0.58
Elapsed time: 52s