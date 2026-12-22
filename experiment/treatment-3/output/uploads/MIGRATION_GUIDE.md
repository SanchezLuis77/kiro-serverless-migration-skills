# Guía de Migración — Uploads a S3

Fecha de generación: 2026-12-22

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.
>
> NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.

**⚠️ BREAKING CHANGE:** El flujo de upload de archivos cambia de 1 paso (`multipart/form-data` al backend) a dos pasos: pedir un POST firmado y subir el archivo directo a S3 con `multipart/form-data`. El registro del archivo en el backend se describe aparte (ver «Registro del archivo en el backend»).

Es un cambio de contrato: los clientes actuales dejan de funcionar hasta que se actualicen (ver «Procedimiento para actualizar el cliente»). Qué estrategia se generó y cuáles se descartaron, con sus límites, está en `STORAGE_STRATEGY_EVALUATION.md`.

---

## Endpoints afectados

Los siguientes endpoints del monolito requieren cambios en el cliente:

- `[POST] /api/transacciones/{orden_id}/adjunto` (módulo: transacciones)

---

## Flujo ANTES (monolito)

```javascript
// Un solo request con FormData
const formData = new FormData();
formData.append('archivo', file);

const response = await fetch('/api/transacciones/123/adjunto', {
  method: 'POST',
  body: formData,
  headers: {
    'Authorization': `Bearer ${token}`
  }
});

const result = await response.json();
console.log('Archivo subido:', result.url);
```

**Características:**
- ✅ Un solo request
- ❌ Consume bandwidth del backend
- ❌ Timeout en archivos grandes
- ❌ No hay progress tracking nativo

---

## Flujo DESPUÉS (serverless)

El endpoint de URLs firmadas es `GET <ApiEndpoint>?filename=...`, donde `ApiEndpoint` es la salida
del stack `upload-lambda-stack` (termina en `/upload-url`). Exige el encabezado `Authorization` con el mismo token del
monolito: lo valida el authorizer del Skill 03, y sin token API Gateway responde 401 sin invocar la función.

```javascript
// Paso 1: Solicitar un POST firmado (con el token del usuario)
const response1 = await fetch(
  `${UPLOAD_API_ENDPOINT}?filename=${encodeURIComponent(file.name)}&content_type=${encodeURIComponent(file.type)}`,
  { headers: { 'Authorization': `Bearer ${token}` } }
);

if (!response1.ok) {
  throw new Error(`No se pudo obtener el POST firmado: ${response1.status}`);
}

const { upload_url, fields, file_key } = await response1.json();

// Paso 2: Upload directo a S3 (multipart/form-data; sin token, la política va firmada)
const formData = new FormData();
for (const [name, value] of Object.entries(fields)) {
  formData.append(name, value);
}
// S3 ignora todo lo que venga después del campo "file": debe ir al final.
formData.append('file', file);

const response2 = await fetch(upload_url, {
  method: 'POST',
  body: formData
});

if (response2.status !== 204) {
  throw new Error('Error al subir archivo a S3');
}
```

**Características:**
- ⚠️ Dos pasos hacia S3 (pedir el POST firmado y subir el archivo), más el registro aparte en el backend
- ✅ NO consume bandwidth del backend
- ✅ Sin timeouts (S3 maneja archivos grandes)
- ✅ S3 rechaza en el servidor los archivos que superan el tamaño máximo (`content-length-range` de la política firmada)
- ✅ Progress tracking con `xhr.upload.onprogress`
- ✅ Más escalable (S3 maneja millones de uploads concurrentes)

**Importante:** el campo `Content-Type` incluido en `fields` debe enviarse tal cual; la política lo fija.

### Registro del archivo en el backend

Subir el archivo a S3 no lo asocia a la transacción. Ese registro es una llamada aparte al backend, que ya no recibe el archivo sino sus datos:

```javascript
const response3 = await fetch('/api/transacciones/123/adjunto', {
  method: 'POST',
  body: JSON.stringify({
    file_key: file_key,
    filename: file.name,
    size: file.size,
    content_type: file.type
  }),
  headers: {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json'
  }
});

const result = await response3.json();
console.log('Archivo registrado en BD:', result);
```

---

## Implementación con Progress Tracking

```javascript
function uploadFileWithProgress(file, uploadUrl, fields, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();

    // Configurar evento de progreso
    xhr.upload.addEventListener('progress', (e) => {
      if (e.lengthComputable) {
        const percentComplete = (e.loaded / e.total) * 100;
        onProgress(percentComplete);
      }
    });

    // S3 responde 204 No Content cuando acepta el archivo
    xhr.addEventListener('load', () => {
      if (xhr.status === 204) {
        resolve();
      } else {
        reject(new Error(`Upload falló: ${xhr.status}`));
      }
    });

    // Configurar evento de error
    xhr.addEventListener('error', () => {
      reject(new Error('Error de red al subir archivo'));
    });

    const formData = new FormData();
    for (const [name, value] of Object.entries(fields)) {
      formData.append(name, value);
    }
    formData.append('file', file);

    // Enviar request
    xhr.open('POST', uploadUrl);
    xhr.send(formData);
  });
}

// Uso:
await uploadFileWithProgress(file, upload_url, fields, (progress) => {
  console.log(`Progreso: ${progress.toFixed(1)}%`);
  updateProgressBar(progress);
});
```

---

## Manejo de Errores

### Error 401 o 403 al pedir el POST firmado

```javascript
if (response1.status === 401 || response1.status === 403) {
  // 401: falta el encabezado Authorization. 403: el authorizer rechazó el token (inválido, vencido o revocado).
  // Autentica de nuevo y repite el Paso 1.
}
```

### Error 403 al subir a S3: política expirada o rechazada

```javascript
const response = await fetch(upload_url, { method: 'POST', body: formData });
if (response.status === 403) {
  // La política expiró (5 minutos) o el archivo no cumple sus condiciones.
  // Solicitar un POST firmado nuevo (volver al Paso 1).
}
```

### Error 400 de S3: archivo fuera de límites

S3 responde 400 (`EntityTooLarge` / `EntityTooSmall`) si el archivo pesa más del máximo o está vacío.

### Error de tamaño de archivo

```javascript
const MAX_FILE_SIZE_MB = 16;

if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
  alert(`Archivo muy grande. Máximo: ${MAX_FILE_SIZE_MB} MB`);
  return;
}
```

### Error de extensión no permitida

```javascript
const ALLOWED_EXTENSIONS = ['pdf', 'png', 'jpg', 'jpeg', 'docx', 'xlsx'];
const extension = file.name.split('.').pop().toLowerCase();

if (!ALLOWED_EXTENSIONS.includes(extension)) {
  alert(`Extensión no permitida. Permitidas: ${ALLOWED_EXTENSIONS.join(', ')}`);
  return;
}
```

---

## Orígenes permitidos (CORS)

Un navegador solo puede pedir el POST firmado y subir a S3 desde los orígenes configurados: `--allowed-origins` del generador, que llega a las plantillas como los parámetros `AllowedOrigins` (bucket) y `AllowedOrigin` (función). Comprueba que el origen de tu aplicación está en esa lista antes de probar el cliente nuevo y no uses el comodín `*`. `DEPLOYMENT_GUIDE.md` explica cómo cambiarlos al desplegar, incluida la limitación de la petición previa (preflight) del API.

---

## Procedimiento para actualizar el cliente

1. Despliega la infraestructura según `DEPLOYMENT_GUIDE.md` (primero el bucket y después la función con `AuthorizerFunctionArn`) y guarda la salida `ApiEndpoint` como `UPLOAD_API_ENDPOINT`.
2. Reemplaza el `POST multipart/form-data` al backend por el Paso 1: pide el POST firmado con `GET UPLOAD_API_ENDPOINT?filename=...` y el encabezado `Authorization` con el token del usuario.
3. Sube el archivo directo a S3 (Paso 2): envía todos los campos de `fields` sin modificarlos, `file` al final, y espera HTTP 204.
4. Cambia el endpoint del backend para que reciba el JSON de «Registro del archivo en el backend» (`file_key`, `filename`, `size`, `content_type`) en lugar del archivo.
5. Valida en el cliente la extensión y el tamaño, y maneja los errores 401, 403 y 400 de S3.
6. Prueba con archivos pequeños (<1 MB) y grandes (>5 MB), con la política expirada y con la red caída.
7. Retira el flujo antiguo cuando todos los clientes hayan migrado.

---

## Migración Incremental

Si no puedes cambiar el cliente inmediatamente:

1. **Opción A: Mantener ambos flujos**
   - Nuevo endpoint: `GET <ApiEndpoint>` (POST firmado; ya termina en `/upload-url`)
   - Endpoint legacy: `POST /adjunto` (proxy a S3)
   - Migrar clientes gradualmente

2. **Opción B: Wrapper en el backend**
   - El backend recibe multipart/form-data
   - Internamente sube a S3 (sin filesystem)
   - ⚠️ Consume bandwidth y no aprovecha beneficios de S3

---

## Checklist de Migración

- [ ] Actualizar código del cliente para el flujo de dos pasos (POST firmado a S3) y el registro aparte
- [ ] Enviar el token en el Paso 1
- [ ] Implementar progress tracking (opcional)
- [ ] Añadir validación de extensión en el frontend
- [ ] Añadir validación de tamaño en el frontend
- [ ] Probar uploads con archivos pequeños (<1 MB)
- [ ] Probar uploads con archivos grandes (>5 MB)
- [ ] Probar manejo de errores (URL expirada, red caída)
- [ ] Actualizar documentación del API
- [ ] Notificar a equipos dependientes del cambio
- [ ] Configurar monitoreo de errores en S3 uploads

---

**Autor:** Luis Gerardo Sánchez Ordóñez