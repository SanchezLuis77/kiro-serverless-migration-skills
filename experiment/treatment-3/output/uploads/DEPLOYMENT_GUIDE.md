# Guía de Despliegue — Infraestructura de Uploads

Fecha de generación: 2026-12-22

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.
>
> NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.

Esta guía detalla cómo desplegar la infraestructura de S3 + Lambda para uploads serverless. El orden importa: primero el bucket de S3 (Paso 1) y después la función de POST prefirmado (Paso 2), que recibe el parámetro `AuthorizerFunctionArn` del Skill 03.

Antes de desplegar, lee `STORAGE_STRATEGY_EVALUATION.md`: compara las estrategias de almacenamiento, indica la que se generó (el POST prefirmado a S3) y cuáles quedaron sin IaC. Esta guía no calcula costos: las cifras, con su fuente y su fecha, están en ese documento.

---

## Prerrequisitos

- AWS CLI configurado con credenciales válidas
- SAM CLI instalado: `pip install aws-sam-cli`
- El stack del authorizer del Skill 03 desplegado (`template-authorizer.yaml`): de él sale el ARN que recibe la función (Paso 2)
- Permisos IAM:
  - `s3:CreateBucket`, `s3:PutBucketPolicy`, `s3:PutBucketCors`
  - `lambda:CreateFunction`, `lambda:UpdateFunctionCode`
  - `apigateway:CreateRestApi`
  - `cloudformation:CreateStack`, `cloudformation:UpdateStack`, `cloudformation:DescribeStacks`

---

## Paso 1 — Desplegar S3 Bucket

```bash
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name upload-s3-stack \
  --parameter-overrides Environment=dev \
  --capabilities CAPABILITY_IAM
```

**Outputs esperados:**
- `BucketName`: `taller-uploads-becb2832-dev`
- `BucketArn`: `arn:aws:s3:::taller-uploads-becb2832-dev`

El nombre del bucket debe ser único en todo S3. Si no pasaste `--bucket-name`, el generador lo derivó de un hash del contenido del manifiesto sin el bloque `metadata` (el mismo contenido da el mismo nombre, aunque vuelvas a analizar el monolito); si ya existe, vuelve a generar con `--bucket-name <nombre>`.

**Verificación:**
```bash
# Verificar que el bucket existe
aws s3 ls | grep taller-uploads-becb2832

# Verificar CORS configurado
aws s3api get-bucket-cors --bucket taller-uploads-becb2832-dev
```

---

## Paso 2 — Desplegar Lambda de Presigned URLs

La función exige un authorizer en `/upload-url`. Su ARN llega por el parámetro `AuthorizerFunctionArn`, que no tiene valor por defecto: se toma de la salida `AuthorizerFunctionArn` del stack del authorizer del Skill 03 (`<ENTORNO>-authorizer`, el que despliega `template-authorizer.yaml`). Sin ese parámetro el despliegue falla.

```bash
# <ENTORNO> es el EnvironmentName que usaste al desplegar el Skill 03
AUTHORIZER_ARN=$(aws cloudformation describe-stacks \
  --stack-name "<ENTORNO>-authorizer" \
  --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \
  --output text)

# Construir y desplegar con SAM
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

**Outputs esperados:**
- `PresignedUrlFunctionArn`: ARN de la Lambda
- `ApiEndpoint`: URL del API Gateway

**Verificación:**
```bash
# Obtener URL del endpoint
API_URL=$(aws cloudformation describe-stacks \
  --stack-name upload-lambda-stack \
  --query 'Stacks[0].Outputs[?OutputKey==`ApiEndpoint`].OutputValue' \
  --output text)

echo "API Endpoint: $API_URL"
```

El endpoint exige el encabezado `Authorization` con un token que acepte el authorizer (el JWT que emite el monolito):

```bash
export TOKEN=<TOKEN_JWT_DEL_MONOLITO>

# Sin token: API Gateway responde 401 y no invoca la función
curl -i "$API_URL?filename=test.pdf"

# Con token: devuelve el POST firmado
curl -H "Authorization: Bearer $TOKEN" "$API_URL?filename=test.pdf"
```

---

## Paso 3 — Probar Upload End-to-End

```bash
# 1. Solicitar un POST firmado (con el token)
RESPONSE=$(curl -s -H "Authorization: Bearer $TOKEN" "$API_URL?filename=test.pdf")
UPLOAD_URL=$(echo $RESPONSE | jq -r '.upload_url')
FILE_KEY=$(echo $RESPONSE | jq -r '.file_key')

echo "Upload URL: $UPLOAD_URL"
echo "File Key: $FILE_KEY"

# 2. Subir el archivo directo a S3 (sin token: la política firmada ya lo autoriza).
#    Cada campo de la política va como -F, y "file" va AL FINAL
FIELDS=$(echo $RESPONSE | jq -r '.fields | to_entries[] | "-F \(.key)=\(.value)"')
curl -X POST "$UPLOAD_URL" $FIELDS -F "file=@test.pdf;type=application/pdf"
# Esperado: HTTP 204 (sin cuerpo)

# 3. Verificar que el archivo está en S3
aws s3 ls s3://taller-uploads-becb2832-dev/$FILE_KEY

# 4. Comprobar que S3 rechaza un archivo demasiado grande (debe responder 400 EntityTooLarge)
head -c $(( 16 * 1024 * 1024 + 1 )) /dev/zero > grande.pdf
curl -X POST "$UPLOAD_URL" $FIELDS -F "file=@grande.pdf;type=application/pdf"
```

---

## Paso 4 — Configurar CORS (orígenes permitidos) para tu Frontend

Los orígenes no se editan en las plantillas: llegan como parámetros. `AllowedOrigins` (en `template-s3.yaml`) es la lista de orígenes que pueden subir al bucket, separados por comas; `AllowedOrigin` (en `template-presigned-lambda.yaml`) es el origen, o la lista separada por comas, que puede llamar a `/upload-url`. Su valor por defecto es la lista de `--allowed-origins` del generador; sin esa opción son `https://localhost:3000` y `https://example.com` (localhost y un dominio reservado). Reemplázalos por el dominio real de tu aplicación al desplegar:

```bash
aws cloudformation deploy \
  --template-file template-s3.yaml \
  --stack-name upload-s3-stack \
  --parameter-overrides Environment=dev AllowedOrigins=https://<DOMINIO_DE_TU_APP>,https://localhost:3000 \
  --capabilities CAPABILITY_IAM

sam build --template-file template-presigned-lambda.yaml
sam deploy \
  --stack-name upload-lambda-stack \
  --parameter-overrides \
      Environment=dev \
      BucketStackName=upload-s3-stack \
      AuthorizerFunctionArn=$AUTHORIZER_ARN \
      AllowedOrigin=https://<DOMINIO_DE_TU_APP>,https://localhost:3000 \
  --capabilities CAPABILITY_IAM \
  --resolve-s3
```

**Limitación del preflight:** API Gateway responde la petición previa (`OPTIONS`) con un único valor fijo en `Access-Control-Allow-Origin`, y SAM no admite una lista en `Cors.AllowOrigin`. `template-presigned-lambda.yaml` usa el primer origen de `AllowedOrigin`: con los valores por defecto, el preflight acepta `https://localhost:3000` y no `https://example.com`. La función, en cambio, valida contra la lista completa: con varios orígenes devuelve el `Origin` de la petición solo si está en la lista (más `Vary: Origin`) y, si no está, no emite `Access-Control-Allow-Origin`. Pon primero el origen real de tu aplicación.

**⚠️ Advertencia:** no uses el comodín `*` en `AllowedOrigins` ni en `AllowedOrigin`. Con `*`, el bucket y el API aceptarían peticiones de cualquier sitio web. El generador lo permite, pero avisa en la consola y en las dos guías cuando `--allowed-origins` lo incluye.

---

## Monitoreo y Logs

### CloudWatch Logs de Lambda

```bash
# Ver logs recientes
sam logs --stack-name upload-lambda-stack --tail

# Filtrar errores
sam logs --stack-name upload-lambda-stack --filter "ERROR"
```

### Métricas de S3

```bash
# Número de objetos en el bucket
aws cloudwatch get-metric-statistics \
  --namespace AWS/S3 \
  --metric-name NumberOfObjects \
  --dimensions Name=BucketName,Value=taller-uploads-becb2832-dev \
  --start-time 2024-01-01T00:00:00Z \
  --end-time 2024-01-02T00:00:00Z \
  --period 3600 \
  --statistics Sum
```

---

## Costos

Esta guía no suma costos. El modelo de cobro de cada estrategia evaluada y los enlaces oficiales de precios, con la fecha de consulta, están en `STORAGE_STRATEGY_EVALUATION.md`.

---

## Troubleshooting

### Error 401 o 403 al pedir el POST firmado

**Causa:** 401: la petición no lleva el encabezado `Authorization`. 403: el authorizer rechazó el token (inválido, vencido o revocado).

**Solución:** envía `Authorization: Bearer <token>` con un token que acepte el authorizer del Skill 03 (Paso 2).

### Error: "Access Denied" al subir a presigned URL

**Causa:** IAM policy de Lambda no permite `s3:PutObject` (la política firmada se ejecuta con los permisos de la Lambda). El permiso cubre solo el prefijo `uploads/`, que es el de las claves que firma la función.

**Solución:**
```bash
# Verificar policy de Lambda
aws iam get-role-policy \
  --role-name upload-lambda-stack-PresignedUrlFunctionRole-XXX \
  --policy-name S3AccessPolicy
```

### Error: "CORS policy: No 'Access-Control-Allow-Origin' header"

**Causa:** el origen de tu aplicación no está en `AllowedOrigins` (bucket) ni en `AllowedOrigin` (función), o es el segundo de la lista y el preflight del API solo acepta el primero.

**Solución:**
```bash
# Verificar CORS del bucket
aws s3api get-bucket-cors --bucket taller-uploads-becb2832-dev
```

Corrige los parámetros y vuelve a desplegar como en el Paso 4.

### Error: "AccessDenied" o "SignatureDoesNotMatch" al subir con el POST firmado

**Causa:** Cliente modificó los campos de la política, cambió el `Content-Type` o envió `file` antes que el resto de campos

**Solución:**
- Enviar TODOS los campos de `fields` sin modificarlos
- Agregar el campo `file` al final del formulario
- La política expira en 5 minutos: pide una nueva si ya pasó el tiempo

---

## Limpieza (Eliminar Recursos)

```bash
# Eliminar Lambda stack
sam delete --stack-name upload-lambda-stack

# Vaciar bucket antes de eliminar
aws s3 rm s3://taller-uploads-becb2832-dev --recursive

# Eliminar S3 stack
aws cloudformation delete-stack --stack-name upload-s3-stack
```

---

**Autor:** Luis Gerardo Sánchez Ordóñez