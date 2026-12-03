# Guía de Migración — Uploads a S3

**⚠️ BREAKING CHANGE:** El flujo de upload de archivos cambia de 1 paso (multipart/form-data al backend) a 3 pasos (pedir un POST firmado, subir directo a S3 con `multipart/form-data` y registrar el archivo).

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
del stack `upload-lambda-stack` (termina en `/upload-url`).

```javascript
// Paso 1: Solicitar un POST firmado
const response1 = await fetch(
  `${UPLOAD_API_ENDPOINT}?filename=${encodeURIComponent(file.name)}&content_type=${encodeURIComponent(file.type)}`
);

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

// Paso 3: Notificar al backend que el upload completó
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

**Características:**
- ⚠️ Tres requests (más complejo)
- ✅ NO consume bandwidth del backend
- ✅ Sin timeouts (S3 maneja archivos grandes)
- ✅ S3 rechaza en el servidor los archivos que superan el tamaño máximo (`content-length-range` de la política firmada)
- ✅ Progress tracking con `xhr.upload.onprogress`
- ✅ Más escalable (S3 maneja millones de uploads concurrentes)

**Importante:** el campo `Content-Type` incluido en `fields` debe enviarse tal cual; la política lo fija.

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

### Error 403: política expirada o rechazada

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

## Migración Incremental

Si no puedes cambiar el cliente inmediatamente:

1. **Opción A: Mantener ambos flujos**
   - Nuevo endpoint: `GET <ApiEndpoint>/upload-url` (POST firmado)
   - Endpoint legacy: `POST /adjunto` (proxy a S3)
   - Migrar clientes gradualmente

2. **Opción B: Wrapper en el backend**
   - El backend recibe multipart/form-data
   - Internamente sube a S3 (sin filesystem)
   - ⚠️ Consume bandwidth y no aprovecha beneficios de S3

---

## Checklist de Migración

- [ ] Actualizar código del cliente para el flujo de 3 pasos (POST firmado a S3)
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
**Fecha:** 2026-12-03