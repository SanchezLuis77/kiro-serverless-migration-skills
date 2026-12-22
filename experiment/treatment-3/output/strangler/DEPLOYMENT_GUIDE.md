# Deployment Guide — Skill 03: Orquestador Strangler Fig
Fecha de generación: 2026-12-22  
**API Stage:** prod  
**Fases de migración:** 5 (más la fase 0)  
**Endpoints del manifiesto:** 29  
**Skill Version:** 1.1.0

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.
>
> NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.

---

## 📋 Resumen

Esta carpeta contiene la infraestructura de coexistencia entre el monolito Flask y las funciones Lambda de los módulos que se migran, fase por fase (patrón Strangler Fig, con API Gateway como capa de intercepción). Se despliega después de la VPC, RDS y los parámetros SSM del Skill 02 (`template-vpc.yaml`, `template-rds.yaml` y `template-ssm.yaml`, en ese orden) y contiene:

- **Authorizer JWT** (`template-authorizer.yaml` y `authorizer/`): valida los tokens que emite el monolito (la misma clave `JWT_SECRET_KEY`) y consulta una tabla DynamoDB de tokens revocados.
- **Fase 0** (`template-api-gateway.yaml`): API Gateway con VPC Link y NLB hacia el monolito. Todas las rutas van al monolito; los endpoints públicos del manifiesto (por ejemplo el login) no exigen token y el resto pasa por el authorizer.
- **Fases 1 a 5** (`phases/`): el API completo con las funciones Lambda de los módulos migrados hasta cada fase.
- **Rollback por módulo** (`rollback/`): 15 plantillas, una por cada fase y módulo migrado en ella, que devuelven ese módulo al monolito.
- **`routing-rules.json`** (versión 1.1.0): el destino de cada endpoint del manifiesto en cada fase.

El Skill solo genera archivos: no despliega nada, no aloja el monolito y no genera la definición de ningún pipeline. El código de las funciones Lambda de los módulos lo aporta el desarrollador: el Skill no lo genera ni lo empaqueta.

---

## 🚀 Orden de despliegue

El orden importa: cada plantilla importa exportaciones de la anterior. Despliega en este orden y elimina en el inverso (ver «Limpieza»).

| Paso | Plantilla | Stack | Exporta o crea |
|------|-----------|-------|----------------|
| 1 | `template-vpc.yaml` (Skill 02) | `$ENVIRONMENT-vpc` | `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG` |
| 2 | `template-rds.yaml` (Skill 02) | `$ENVIRONMENT-rds` | `<ENTORNO>-DBProxyEndpoint`, `-DBSecretArn`, `-DBName` |
| 3 | `template-ssm.yaml` (Skill 02) | `$ENVIRONMENT-ssm` | parámetros SSM `/<ENTORNO>/db/proxy-endpoint`, `/db/name` y `/db/secret-arn` |
| 4 | `template-authorizer.yaml` | `$ENVIRONMENT-authorizer` | `<ENTORNO>-AuthorizerFunctionArn`, `-TokenBlacklistTableName`, `-TokenBlacklistTableArn` |
| 5 | `template-api-gateway.yaml` (fase 0) o `phases/template-api-phase-<k>.yaml` (fase k) | `$ENVIRONMENT-api` | `<ENTORNO>-ApiId`, `-ApiGatewayUrl` y `-<Modulo>FunctionName` por cada función |

### Antes de empezar

Los comandos usan sintaxis bash. Define estas variables una sola vez y usa el mismo `EnvironmentName` en las plantillas de los Skills 02 y 03:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
export LAMBDA_CODE_BUCKET=<BUCKET_DEL_CODIGO>
```

Necesitas SAM CLI, la AWS CLI con credenciales que permitan crear los recursos de las plantillas (API Gateway, Lambda, IAM, DynamoDB, Elastic Load Balancing, S3 y SSM) y Python con `pip` para instalar las dependencias del authorizer. En PowerShell, reemplaza `\` por el acento grave y `$VAR` por `$env:VAR`.

### Paso 1: VPC, RDS y SSM del Skill 02

Despliégalos con la guía del Skill 02 (el `DEPLOYMENT_GUIDE.md` de su salida), en este orden y con el mismo `EnvironmentName`. El API importa de ellos la VPC y las subredes privadas; las funciones de los módulos leen de SSM el punto de enlace del RDS Proxy, el nombre de la base de datos y el ARN del secreto.

### Paso 2: Guardar el secreto JWT en SSM

⚠️ **CRÍTICO:** el secreto JWT DEBE ser el MISMO que usa el monolito Flask; si difiere, el authorizer niega todos los tokens. El Skill no lo escribe en ningún archivo.

Exporta el secreto del monolito en tu terminal (no lo escribas en archivos ni en el historial de comandos compartido) y guárdalo cifrado en SSM:

```bash
export JWT_SECRET_KEY='<el mismo valor que usa el monolito Flask>'

aws ssm put-parameter \
  --name "/$ENVIRONMENT/jwt-secret" \
  --value "$JWT_SECRET_KEY" \
  --type SecureString \
  --overwrite \
  --description "JWT secret key para el Authorizer" \
  --region "$AWS_REGION"
```

### Paso 3: Desplegar el authorizer (antes del API)

El código del authorizer se instala con sus dependencias en `authorizer/` y `sam deploy` lo empaqueta y lo sube a S3 (`--resolve-s3`); `aws cloudformation deploy` no sube archivos locales a S3.

```bash
cd authorizer
pip install -r requirements.txt -t .
cd ..

sam deploy \
  --template-file template-authorizer.yaml \
  --stack-name "$ENVIRONMENT-authorizer" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
  --region "$AWS_REGION"
```

El authorizer exporta `<ENTORNO>-AuthorizerFunctionArn` y la tabla de revocación (ver «Revocación de tokens»). El valor del secreto queda en los argumentos del proceso mientras corre el comando: en un pipeline, toma el valor del almacén de secretos del pipeline.

### Paso 4: Desplegar la fase 0 (API Gateway)

```bash
sam deploy \
  --template-file template-api-gateway.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
  --region "$AWS_REGION"
```

`MonolithURL` es la URL con la que el API llama al monolito a través del VPC Link y el NLB. La plantilla trae un valor de ejemplo (`http://internal-monolith-nlb.local`) que no existe: sustituye `<URL_DE_TU_MONOLITO>` por la URL real del monolito (o regenera con `--monolith-url`).

### Paso 5: Registrar el monolito en el grupo de destino del NLB

El grupo de destino `<ENTORNO>-monolith-tg` es de tipo IP y nace sin destinos: registra la IP privada del monolito (y comprueba su salud antes de probar el API):

```bash
export MONOLITH_TG_ARN=$(aws elbv2 describe-target-groups \
  --names "$ENVIRONMENT-monolith-tg" \
  --query "TargetGroups[0].TargetGroupArn" \
  --output text \
  --region "$AWS_REGION")

aws elbv2 register-targets \
  --target-group-arn "$MONOLITH_TG_ARN" \
  --targets Id=<IP_PRIVADA_DEL_MONOLITO> \
  --region "$AWS_REGION"

aws elbv2 describe-target-health \
  --target-group-arn "$MONOLITH_TG_ARN" \
  --region "$AWS_REGION"
```

### Paso 6: Obtener la URL del API

```bash
export API_URL=$(aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-api" \
  --query "Stacks[0].Outputs[?OutputKey=='ApiGatewayUrl'].OutputValue" \
  --output text \
  --region "$AWS_REGION")
```

La URL incluye la etapa (`prod`).

---

## 🧪 Pruebas de la fase 0

Con la fase 0 desplegada, el API ya enruta todo al monolito. Estas pruebas usan `$API_URL` (Paso 6).

### Prueba 1: endpoint público (sin token)

```bash
curl -X POST "$API_URL/api/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email": "<EMAIL>", "password": "<PASSWORD>"}'
```

**Esperado:** la petición llega al monolito sin pasar por el authorizer (el endpoint es público en el manifiesto); si las credenciales son válidas, responde con el token JWT. Ajusta el cuerpo a lo que espera tu monolito.

### Prueba 2: endpoint protegido

```bash
export TOKEN=<TOKEN_DEL_LOGIN>

curl -i "$API_URL/api/auth/me" \
  -H "Authorization: Bearer $TOKEN"
```

**Esperado:** el authorizer acepta el token y la petición llega al monolito. Sin el encabezado `Authorization`, API Gateway responde 401; con un token inválido o vencido, el authorizer responde 403.

### Prueba 3: logout y token revocado

Esta prueba solo aplica si tu aplicación implementa el contrato de escritura de la tabla de revocación (ver «Revocación de tokens»): sin él, el logout no escribe en la tabla y el authorizer sigue aceptando el token.

```bash
curl -X POST "$API_URL/api/auth/logout" -H "Authorization: Bearer $TOKEN"

curl -i "$API_URL/api/auth/me" -H "Authorization: Bearer $TOKEN"
```

**Esperado:** tras el logout, el token sigue aceptándose hasta que expire la caché del authorizer (TTL, 300 segundos por defecto); pasado ese retraso, el authorizer niega el acceso con 403. Con DynamoDB caído y el modo `open`, el token revocado se acepta.

---

## 🔄 Migración por fases (Strangler Fig)

Cada fase es una plantilla completa del API: trae el API, el VPC Link, el NLB, el authorizer importado y las funciones Lambda de los módulos migrados hasta esa fase. La fase 0 es `template-api-gateway.yaml` y las fases 1 a 5 están en `phases/`.

| Fase | Plantilla | Módulo que se migra | Endpoints públicos | Endpoints protegidos | Destino de los endpoints del módulo |
|------|-----------|---------------------|--------------------|----------------------|-------------------------------------|
| 0 | `template-api-gateway.yaml` | ninguno (línea base) | 5 | 24 | monolito |
| 1 | `phases/template-api-phase-1.yaml` | `auth` | 2 | 3 | 5 a Lambda del módulo |
| 2 | `phases/template-api-phase-2.yaml` | `clientes` | 0 | 6 | 6 a Lambda del módulo |
| 3 | `phases/template-api-phase-3.yaml` | `servicios` | 3 | 3 | 6 a Lambda del módulo |
| 4 | `phases/template-api-phase-4.yaml` | `reportes` | 0 | 5 | 5 a Lambda del módulo |
| 5 | `phases/template-api-phase-5.yaml` | `transacciones` | 0 | 7 | 7 a Lambda del módulo |

### Subir el código de tus funciones a S3 (antes de la fase 1)

El código de las funciones lo aporta el desarrollador: el Skill no lo genera ni lo empaqueta. Comprime el código de cada módulo y súbelo al bucket; las plantillas de fase lo reciben en los parámetros `LambdaCodeBucket` y `<Modulo>CodeKey` (el nombre del módulo con la primera letra en mayúscula, por ejemplo `AuthCodeKey`). `FunctionHandler` (por defecto `handler.handler`), `FunctionRuntime`, `FunctionMemorySize` y `FunctionTimeout` también son parámetros.

```bash
aws s3 cp auth.zip s3://$LAMBDA_CODE_BUCKET/auth/auth.zip --region "$AWS_REGION"
aws s3 cp clientes.zip s3://$LAMBDA_CODE_BUCKET/clientes/clientes.zip --region "$AWS_REGION"
aws s3 cp servicios.zip s3://$LAMBDA_CODE_BUCKET/servicios/servicios.zip --region "$AWS_REGION"
aws s3 cp reportes.zip s3://$LAMBDA_CODE_BUCKET/reportes/reportes.zip --region "$AWS_REGION"
aws s3 cp transacciones.zip s3://$LAMBDA_CODE_BUCKET/transacciones/transacciones.zip --region "$AWS_REGION"
```

Los permisos que el manifiesto no revela (por ejemplo el envío de correo con SES) los agrega el desarrollador al rol de cada función. Con `AttachToVpc=true` (el valor por defecto) las funciones se conectan a las subredes privadas de la VPC del Skill 02, necesario para alcanzar el RDS Proxy.

### Avanzar a la fase siguiente

Pasar de la fase k a la fase k+1 requiere un solo cambio: desplegar la plantilla de la fase siguiente sobre el mismo stack del API (`$ENVIRONMENT-api`). La diferencia entre las dos plantillas se limita a la función del módulo que se migra, su permiso de invocación y las rutas de ese módulo. Ejemplo, la fase 2:

```bash
sam deploy \
  --template-file phases/template-api-phase-2.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
      LambdaCodeBucket="$LAMBDA_CODE_BUCKET" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
      DBProxyEndpoint="/$ENVIRONMENT/db/proxy-endpoint" \
      DBName="/$ENVIRONMENT/db/name" \
      DBSecretArn="/$ENVIRONMENT/db/secret-arn" \
      AuthCodeKey=auth/auth.zip \
      ClientesCodeKey=clientes/clientes.zip \
  --region "$AWS_REGION"
```

Los parámetros `<Modulo>CodeKey` (uno por cada función de la plantilla), `LambdaCodeBucket` y `JWTSecretKey` no tienen valor por defecto: la plantilla de la fase k solo declara los de los módulos migrados hasta esa fase. `DBProxyEndpoint`, `DBName` y `DBSecretArn` son rutas de SSM de `template-ssm.yaml`. Si algún módulo migrado tiene un endpoint de subida de archivos, la plantilla pide además `AttachmentsBucketName` (la salida `BucketName` de `template-s3.yaml` del Skill 04); con `--uploads-integration uploads` pide `UploadsFunctionArn`.

---

## ↩️ Revertir un módulo (rollback por módulo)

Para devolver un módulo al monolito sin tocar los demás módulos migrados, despliega la plantilla de rollback de ese módulo sobre el mismo stack del API. El resultado es la plantilla de la fase k con ese módulo sin migrar: sus rutas vuelven al monolito, su función y su permiso desaparecen y las rutas y funciones de los demás módulos migrados quedan igual. Desplegar el mismo rollback otra vez no cambia nada más. Hay una plantilla por cada par (fase k, módulo migrado en esa fase):

| Fase | Plantillas de rollback (`rollback/template-api-phase-<k>-without-<módulo>.yaml`) |
|------|------|
| 1 | sin `auth` |
| 2 | sin `auth`, sin `clientes` |
| 3 | sin `auth`, sin `clientes`, sin `servicios` |
| 4 | sin `auth`, sin `clientes`, sin `servicios`, sin `reportes` |
| 5 | sin `auth`, sin `clientes`, sin `servicios`, sin `reportes`, sin `transacciones` |

Ejemplo, el rollback de `clientes` en la fase 2:

```bash
sam deploy \
  --template-file rollback/template-api-phase-2-without-clientes.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
      LambdaCodeBucket="$LAMBDA_CODE_BUCKET" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
      DBProxyEndpoint="/$ENVIRONMENT/db/proxy-endpoint" \
      DBName="/$ENVIRONMENT/db/name" \
      DBSecretArn="/$ENVIRONMENT/db/secret-arn" \
      AuthCodeKey=auth/auth.zip \
  --region "$AWS_REGION"
```

Para que el módulo vuelva a Lambda, despliega de nuevo la plantilla de la fase. El rollback elimina la función del módulo y, con ella, su salida exportada `<ENTORNO>-<Modulo>FunctionName` (ver «Limitaciones»).

### Invocar el rollback desde un pipeline de CI/CD

El Skill no genera la definición de ningún pipeline (ni GitHub Actions ni CodePipeline): solo genera la plantilla de rollback, que es un archivo que cualquier pipeline puede desplegar. Para invocarlo desde tu pipeline, ejecuta este comando como un paso del trabajo, con `sam` instalado y credenciales de AWS del entorno (por ejemplo un rol que asume el pipeline), sustituyendo la fase y el módulo según la tabla de rollbacks:

```bash
sam deploy \
  --template-file rollback/template-api-phase-2-without-clientes.yaml \
  --stack-name "$ENVIRONMENT-api" \
  --capabilities CAPABILITY_IAM \
  --resolve-s3 \
  --no-confirm-changeset \
  --no-fail-on-empty-changeset \
  --parameter-overrides \
      EnvironmentName="$ENVIRONMENT" \
      ApiStageName=prod \
      MonolithURL=<URL_DE_TU_MONOLITO> \
      LambdaCodeBucket="$LAMBDA_CODE_BUCKET" \
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \
        --query Parameter.Value --output text --region "$AWS_REGION") \
      DBProxyEndpoint="/$ENVIRONMENT/db/proxy-endpoint" \
      DBName="/$ENVIRONMENT/db/name" \
      DBSecretArn="/$ENVIRONMENT/db/secret-arn" \
      AuthCodeKey=auth/auth.zip \
  --region "$AWS_REGION"
```

`--no-confirm-changeset` aplica el cambio sin pedir confirmación y `--no-fail-on-empty-changeset` hace que repetirlo (idempotente) no falle.

---

## 🔐 Revocación de tokens

El authorizer valida la firma (solo HS256), la expiración y, si el token trae `jti`, consulta la tabla de revocación en DynamoDB. La plantilla `template-authorizer.yaml` crea esa tabla y el authorizer solo la **lee**.

### Contrato de escritura de la tabla de revocación

La tabla DynamoDB se llama `<ENTORNO>-token-blacklist` (su nombre es la salida `TokenBlacklistTableName` del stack del authorizer). Quien revoca los tokens es la aplicación: al cerrar sesión, la aplicación migrada debe escribir el token revocado en esa tabla con exactamente estos atributos, o el authorizer no lo verá:

| Atributo | Tipo | Función | Contenido |
|---|---|---|---|
| `token_jti` | String | clave de partición | claim `jti` del token |
| `expires_at` | Number | atributo TTL | expiración del token, en segundos desde epoch |

DynamoDB elimina los elementos vencidos a partir de `expires_at` (TTL de DynamoDB, que es distinto del TTL de la caché del authorizer). El monolito guarda sus tokens revocados en un conjunto en memoria (`_tokens_revocados`): por sí solo, ese conjunto no escribe en esta tabla y ningún authorizer puede leerlo, así que sin este contrato el authorizer no negará ningún token revocado.

### Modo de falla de la revocación (fail-open por defecto)

Si DynamoDB falla al consultar la revocación (error, tiempo de espera agotado o tabla inalcanzable), el authorizer aplica por defecto el modo `fail-open`: permite el token y registra el error (decisión P-12). **Riesgo:** durante la caída de DynamoDB se aceptan tokens revocados, siempre que su firma y su expiración sean válidas. Para negar el acceso en esa situación, despliega el authorizer con el parámetro `RevocationFailMode=closed` (variable de entorno `REVOCATION_FAIL_MODE`): el costo es que se rechaza todo el tráfico autenticado mientras DynamoDB no responde. Un valor ausente o desconocido se comporta como `open`. La firma, el algoritmo y la expiración se validan siempre antes de consultar la tabla: un token inválido se niega en cualquier modo.

### Retraso de revocación y caché del authorizer

La plantilla del API guarda en caché la decisión del authorizer durante `AuthorizerResultTtlInSeconds` segundos (300 por defecto, mayor que 0). API Gateway reutiliza esa decisión para el mismo token sin invocar al authorizer, de modo que un token revocado puede seguir aceptándose hasta que expire esa caché: el retraso de revocación es igual al TTL de la caché. Con el valor 0 la revocación es inmediata, pero cada petición invoca al authorizer y a DynamoDB. La política `Allow` del authorizer cubre todas las rutas de la etapa, de modo que la caché no cambia la decisión de acceso de un token entre rutas.

---

## ☁️ Plantillas de Fargate y App Runner

ℹ️ Ningún endpoint del manifiesto requiere Fargate ni App Runner (0 endpoints con compute_target = fargate o app_runner): se omiten compute/template-fargate.yaml y compute/template-app-runner.yaml.

---

## 💰 Costos

Esta guía no estima cifras: depende de tu tráfico y de la región. Los cargos que genera esta infraestructura son:

- **Network Load Balancer** (el del monolito): cargo por hora y por capacidad procesada, aunque no reciba tráfico.
- **API Gateway:** por solicitud recibida.
- **Lambda Authorizer y funciones de los módulos:** por invocación y por duración; la caché del authorizer reduce las invocaciones del authorizer.
- **DynamoDB** (tabla de revocación, bajo demanda): por lectura y por escritura.
- **X-Ray** y **CloudWatch:** por traza registrada y por registro almacenado.
- Los recursos del Skill 02 (NAT Gateway, Aurora Serverless y RDS Proxy) tienen su propio cargo por hora.

Consulta los precios vigentes de cada servicio en [AWS Pricing](https://aws.amazon.com/pricing/) y elimina lo que no uses (ver «Limpieza»).

---

## ⚠️ Limitaciones y advertencias operativas

1. **Tamaño de las plantillas.** `aws cloudformation deploy` sin un bucket de S3 admite plantillas de hasta 51 200 bytes. La plantilla más grande de esta salida (`phases/template-api-phase-5.yaml`) mide 43 794 bytes con saltos de línea LF (44 962 bytes con CRLF, por ejemplo si Git convierte los archivos en Windows) y crece con cada módulo migrado: con muchos módulos puede superar ese límite. Esta guía usa `sam deploy --resolve-s3`, que sube la plantilla a un bucket de S3 (límite de 1 MB); si usas `aws cloudformation deploy`, añade `--s3-bucket`.
2. **Un rollback quita una exportación.** Al devolver un módulo al monolito desaparece su función y, con ella, la salida exportada `<ENTORNO>-<Modulo>FunctionName`. CloudFormation impide quitar una exportación que otro stack importa: si lo importa, por ejemplo, el stack de observabilidad del Skill 05, el rollback falla hasta que ese stack deje de importarla.
3. **Comprobación de salud del NLB.** El grupo de destino del NLB hacia el monolito exige una comprobación de salud: la plantilla usa HTTP, con la ruta `/health`, en el puerto de los destinos (5000). El monolito de referencia no define `/health`: hay que añadir esa ruta al monolito o ajustar la comprobación en la plantilla (por ejemplo a TCP). Es una limitación documentada; el Skill no modifica la lógica de negocio del monolito.
4. **Sin registro de ejecución ni de acceso.** La etapa del API no activa el registro de ejecución ni el de acceso: API Gateway exige un rol de CloudWatch Logs configurado a nivel de cuenta y, sin él, la creación de la etapa falla con el error «CloudWatch Logs role ARN must be set in account settings…». Por eso el Skill no lo crea (`AWS::ApiGateway::Account` cambia la configuración de toda la cuenta). El trazado X-Ray sí está activo: `TracingEnabled: true` en la etapa y `Tracing: Active` en las funciones.
5. **Tiempos de espera del authorizer.** El authorizer usa tiempos de espera cortos con DynamoDB (1 s de conexión, 1 s de lectura y un reintento) y `Timeout: 8` en la función, de modo que el modo de falla (`open` o `closed`) se aplica aunque DynamoDB no responda, en lugar de agotar el tiempo de la función.
6. **Fargate y App Runner.** Si el manifiesto tiene endpoints `fargate` o `app_runner`, el Skill genera plantillas en `compute/`, que necesitan antes la VPC y SSM del Skill 02 y reciben, sin valor por defecto, `ImageUri`, `ImageRepositoryArn`, `ContainerPort` y, en Fargate, `VPCId`; las subredes y el grupo de seguridad toman los valores de las salidas de la VPC. Su ejecución en producción requiere además un rol de tarea o de instancia con los permisos que la aplicación necesite (por ejemplo leer el secreto de la base de datos), que aporta el desarrollador. La integración del API con Fargate o App Runner queda diferida (P-8): los endpoints con ese destino siguen enrutados al monolito y se enrutan cambiando `MonolithURL`. El Skill no aloja el monolito en esos servicios.
7. **CORS y `OPTIONS`.** Este Skill no trata CORS ni las peticiones `OPTIONS` (no genera encabezados CORS ni métodos `OPTIONS` en el API). Si tu frontend corre en otro origen, hay que añadirlos; los orígenes permitidos de las subidas de archivos son del Skill 04.
8. **Tokens sin `exp`.** El authorizer valida la firma y acepta los tokens que no traen `exp`. El monolito de referencia siempre emite `exp`.
9. **Rutas que el manifiesto no lista.** El catch-all `ANY /{proxy+}` envía al monolito, con authorizer, las rutas que el manifiesto no lista.

---

## 🛠️ Solución de problemas

### El authorizer niega todas las peticiones (403)

**Causa:** el secreto JWT del authorizer es distinto del que usa el monolito para firmar.

**Solución:** guarda en SSM el mismo valor del monolito (Paso 2) y vuelve a desplegar el stack del authorizer (Paso 3). Sin el encabezado `Authorization`, API Gateway responde 401 sin invocar al authorizer.

### API Gateway responde 504 (Gateway Timeout)

**Causa:** el VPC Link no alcanza el monolito a través del NLB (Network Load Balancer).

**Solución:**
1. Verifica que el grupo de destino tiene destinos registrados y sanos (Paso 5). La comprobación de salud usa `/health`; ver «Limitaciones».
2. Verifica los grupos de seguridad del monolito: deben admitir el tráfico del NLB en el puerto del monolito.

### El despliegue del API falla al crear la etapa

**Causa probable:** la cuenta no tiene configurado el rol de CloudWatch Logs de API Gateway y alguna plantilla activó el registro. Las plantillas de este Skill no lo activan; si lo añadiste, configura antes el rol a nivel de cuenta (ver «Limitaciones»).

### DynamoDB limita las lecturas del authorizer

**Causa:** demasiadas lecturas concurrentes.

**Solución:** la tabla ya usa capacidad bajo demanda y escala sola. Si persiste, comprueba que la caché del authorizer está activa (`AuthorizerResultTtlInSeconds` mayor que 0).

---

## 🧹 Limpieza

Elimina los stacks en el orden inverso al de despliegue (el API importa del authorizer, y el authorizer de la VPC del Skill 02):

```bash
aws cloudformation delete-stack --stack-name "$ENVIRONMENT-api" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-api" --region "$AWS_REGION"
aws cloudformation delete-stack --stack-name "$ENVIRONMENT-authorizer" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-authorizer" --region "$AWS_REGION"
```

Después elimina los stacks del Skill 02 siguiendo su guía.

---

## 📚 Referencias

- [API Gateway VPC Links](https://docs.aws.amazon.com/apigateway/latest/developerguide/set-up-private-integration.html)
- [Lambda Authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-use-lambda-authorizer.html)
- [Strangler Fig Pattern](https://martinfowler.com/bliki/StranglerFigApplication.html)

---

**Generado por:** Skill 03 — Orquestador Strangler Fig  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali
