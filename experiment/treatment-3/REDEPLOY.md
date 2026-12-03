# Guía de despliegue de T3 (corregida)

Esta guía reemplaza a la anterior. El procedimiento de noviembre creaba los stacks pero las Lambdas no
podían arrancar y el authorizer no estaba conectado. Qué se corrigió y por qué: sección 5.

## 1. Qué se despliega y qué no

| Se despliega | Origen |
|---|---|
| VPC (opcional) | Skill 02 (`output/persistence/template-vpc.yaml`) |
| Bucket de adjuntos | Skill 04 (`output/uploads/template-s3.yaml`) |
| Authorizer JWT + tabla de revocación | Skill 03 (código de `output/strangler/authorizer/`) + `deploy/template-authorizer-cf.yaml` |
| API Gateway con el authorizer conectado + 5 Lambdas de negocio | `deploy/template-api-complete.yaml` (generada por `build_api_template.py` desde el manifiesto) |

**No se despliega RDS/Aurora ni Redis (decisión de costo).** Los handlers de negocio (`monolith/serverless_taller`,
el código base de Kiro **sin** Skills) necesitan PostgreSQL (`DATABASE_URL`) y Redis (`REDIS_URL`). Sin ellos,
los endpoints que consultan datos responden con error. Esta demo permite comprobar la **autenticación y el
enrutamiento**, no el negocio.

## 2. Antes de empezar

```powershell
python -m pip install -r requirements-dev.txt
$env:JWT_SECRET_KEY = '<el mismo secreto que firma los tokens, 32+ caracteres>'
```

El secreto **no se escribe en ningún archivo**: viaja como parámetro `NoEcho` de CloudFormation. Los valores de
ejemplo (`jwt-secret-cambiar-en-produccion`, `...change-in-production`) se rechazan.

## 3. Pasos

```powershell
cd experiment\treatment-3

# 1) Sin tocar AWS: valida plantillas con cfn-lint y construye los 6 paquetes
.\redeploy_all.ps1 -DryRun

# 2) Despliega (pide confirmación de credenciales AWS configuradas)
.\redeploy_all.ps1            # añade -SkipVpc para no pagar el NAT Gateway (las Lambdas no usan la VPC)

# 3) Comprueba que el authorizer está de verdad conectado
python verify_deployment.py --api-url <ApiUrl del paso anterior>

# 4) Elimina TODO al terminar
.\cleanup_infrastructure.ps1 -Force
```

`verify_deployment.py` hace 6 peticiones: sin token (esperado 401), token manipulado, firmado con otro secreto y
vencido (esperado 403), token válido y ruta pública (esperado: ni 401 ni 403). Los códigos 401/403 siguen el
comportamiento documentado de API Gateway; **esta guía no los ha podido confirmar en una cuenta real**, para eso
existe el script.

## 4. Costo (estimación, no medición)

Lo único con costo fijo por hora es el **NAT Gateway** de la VPC (~$0,045/hora, ~$1,1/día). Lambda, API Gateway,
DynamoDB bajo demanda y S3 cobran por uso y en una demo son centavos. Con `-SkipVpc` el costo fijo es ~$0.
Elimina todo al terminar: `cleanup_infrastructure.ps1` borra los stacks en orden (el API antes que el authorizer,
porque importa sus exports) y el bucket de código.

## 5. Qué se corrigió respecto al despliegue de noviembre

| Defecto | Efecto | Corrección |
|---|---|---|
| `shared/` se copiaba suelto a la raíz del zip; los handlers hacen `from shared.db import ...` | `ModuleNotFoundError` en las 5 Lambdas | `package_lambdas.py` conserva `shared/` como paquete |
| No se instalaban dependencias (bcrypt, marshmallow, sqlalchemy, PyJWT, redis) | `ModuleNotFoundError` | Se instalan para Linux/Python 3.11 con `pip --platform` |
| El authorizer se empaquetaba sin PyJWT | `import jwt` fallaba al arrancar | PyJWT dentro de `authorizer.zip` |
| `shared/db.py` del código base no compila (`finally:` mal indentado) | `SyntaxError` | Se corrige **solo en el paquete**; el código base queda intacto |
| API con `AuthorizationType: NONE` | El authorizer se desplegaba pero no se usaba | `CUSTOM` en rutas protegidas; las 5 públicas salen de `auth_required: false` del manifiesto |
| Secreto JWT por defecto de texto plano en la plantilla | Authorizer firmado con un valor conocido | Parámetro obligatorio, 32+ caracteres, `NoEcho` |
| Lambdas sin `JWT_SECRET_KEY`, `TOKENS_TABLE`, `S3_BUCKET_ADJUNTOS` | Los handlers leen valores por defecto | Se pasan desde la plantilla |
| Rol con `dynamodb:*` sobre `*`; parámetros de VPC sin usar | Permisos excesivos | `GetItem`/`PutItem` sobre la tabla de revocación |
| La limpieza no incluía el stack `api-complete` ni el bucket de código | El API seguía facturando; el authorizer no se podía borrar | Orden y lista corregidos (ver `tests/test_stack_order.py`) |

## 6. Lo que sigue sin funcionar (documentado, no escondido)

- **Sin base de datos, los endpoints de negocio fallan.** Es una decisión de costo, no un defecto del despliegue.
- **El logout del código base no revoca nada en la tabla del Skill 03.** El baseline escribe `jti`/`expira_en`; la
  tabla del Skill usa `token_jti`/`expires_at` (contrato en `output/strangler/DEPLOYMENT_GUIDE.md`). Adaptar
  `revocar_token()` es esfuerzo del desarrollador y **no se aplicó**; `tests/test_blacklist_contract.py` lo demuestra.
- **Login detrás del authorizer en la Fase 0 del Skill 03** y **caché del authorizer**: ver
  `docs/CORRECCIONES_POST_VALIDACION.md`. Aquí el login y las otras 4 rutas públicas quedan sin authorizer, y la
  caché del authorizer está desactivada (`AuthorizerResultTtl = 0`).
- **El binario de `bcrypt` para Linux** se valida en el CI (Ubuntu); en Windows esa comprobación se omite porque
  el binario no carga en ese sistema.
