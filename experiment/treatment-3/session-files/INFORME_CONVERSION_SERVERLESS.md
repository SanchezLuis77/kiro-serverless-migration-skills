# Informe de Conversión Monolito → Serverless
## Aplicación Taller Automotriz — AWS Lambda + API Gateway

**Fecha de análisis:** 22 de diciembre de 2026  
**Monolito analizado:** Flask + SQLAlchemy + SQLite (`monolith/`)  
**Destino:** AWS Serverless (Lambda, API Gateway, Aurora PostgreSQL Serverless v2, S3)  
**Skills ejecutados:** Skill 01 (Análisis) · Skill 02 (Persistencia) · Skill 03 (Strangler Fig) · Skill 04 (Uploads) · Skill 05 (Validación)

---

## 1. Resumen Ejecutivo

La conversión automatizada procesó **29 endpoints** distribuidos en 5 módulos Flask. Se generaron **92 archivos de infraestructura** organizados en 5 carpetas (`persistence/`, `strangler/`, `uploads/`, `observability/`, `operations/`). Las 6 plantillas CloudFormation/SAM principales pasan `cfn-lint 1.64.0` sin errores ni advertencias. La migración **no es 100 % automática**: el pipeline generó toda la infraestructura IaC y el código del Lambda Authorizer, pero identificó 14 brechas donde la intervención humana es necesaria antes del despliegue productivo.

| Métrica | Valor |
|---------|-------|
| Endpoints totales | 29 |
| Endpoints → Lambda (directo) | 28 |
| Endpoints → Lambda (transformación arquitectónica) | 1 |
| Endpoints → Fargate | 0 |
| Endpoints → App Runner | 0 |
| Anti-patrones detectados | 25 instancias en 7 categorías |
| Bloqueadores críticos | 1 (upload a filesystem) |
| Plantillas CloudFormation generadas | 6 principales + 20 de fases/rollback |
| Resultado cfn-lint | ✅ PASS — 0 errores en las 6 plantillas principales |

---

## 2. Lo que se Generó (Qué Funcionó)

### 2.1 Skill 01 — Análisis estático del monolito

El analizador AST procesó el código fuente sin ejecutarlo y produjo `migration-manifest.json` con:

- Clasificación de los 29 endpoints por destino de cómputo, complejidad de migración y patrón de diseño recomendado.
- Detección de 7 tipos de anti-patrones en 25 instancias.
- Secuencia de migración Strangler Fig en 5 fases ordenadas por acoplamiento ascendente.
- Recomendación de 3 Lambda Layers compartidas (`db-layer`, `auth-layer`, `utils-layer`).

**Patrón de diseño recomendado por módulo:**

| Módulo | capas_simples | hexagonal |
|--------|:---:|:---:|
| auth | 3 | 2 |
| clientes | 2 | 4 |
| servicios | 1 | 5 |
| transacciones | 0 | 7 |
| reportes | 0 | 5 |

### 2.2 Skill 02 — Infraestructura de persistencia

Generó en `serverless-output/persistence/`:

- **`template-vpc.yaml`** — VPC /16, 2 subredes públicas, 2 privadas, Internet Gateway, NAT Gateway, grupos de seguridad para Lambda y RDS.
- **`template-rds.yaml`** — Aurora PostgreSQL Serverless v2 (`aurora-postgresql` 15.19, instancia `db.serverless`), RDS Proxy, secreto de credenciales generado por Secrets Manager (sin contraseña en código).
- **`template-ssm.yaml`** — 4 parámetros SSM: proxy endpoint, nombre de BD, ARN del secreto y puerto.
- **`db-layer/`** — 5 modelos SQLAlchemy adaptados (sin Flask), módulo de conexión de referencia.
- **`alembic/`** — Entorno Alembic con revisión inicial `0001_initial.py` que crea las 5 tablas respetando claves foráneas.
- **`sql-portability-report.json`** — 1 uso de `func.strftime()` en `reportes/routes.py:149` con 3 formatos resueltos a PostgreSQL.

**Estado cfn-lint:** `template-vpc.yaml` → ✅ PASS | `template-rds.yaml` → ✅ PASS

### 2.3 Skill 03 — Orquestador Strangler Fig

Generó en `serverless-output/strangler/`:

- **`template-api-gateway.yaml`** — Fase 0: API Gateway REST con VPC Link + NLB, todo el tráfico al monolito. 5 endpoints públicos sin authorizer, 24 protegidos con authorizer TOKEN.
- **`phases/`** — 5 plantillas de API (fases 1–5), una por módulo migrado. Cada fase añade la función Lambda del módulo y redirige sus rutas de monolito a Lambda.
- **`rollback/`** — 15 plantillas de rollback (una por cada par fase-módulo), para revertir un módulo migrado al monolito sin afectar los demás.
- **`template-authorizer.yaml`** — Lambda Authorizer HS256 + tabla DynamoDB `token-blacklist` con TTL. Modo de falla configurable (`fail-open` por defecto).
- **`authorizer/lambda_function.py`** — Código Python completo del authorizer: valida firma JWT, algoritmo HS256, expiración, y consulta DynamoDB para tokens revocados.
- **`routing-rules.json`** — Destino de cada endpoint en cada una de las 6 fases.

**Fases de migración generadas:**

| Fase | Módulo migrado | Endpoints al módulo |
|:----:|----------------|:-------------------:|
| 0 | ninguno (baseline) | 0 |
| 1 | auth | 5 |
| 2 | clientes | 6 |
| 3 | servicios | 6 |
| 4 | reportes | 5 |
| 5 | transacciones | 7 |

**Estado cfn-lint:** `template-api-gateway.yaml` → ✅ PASS | `template-authorizer.yaml` → ✅ PASS

### 2.4 Skill 04 — Migrador de uploads

Generó en `serverless-output/uploads/`:

- **`template-s3.yaml`** — Bucket S3 `taller-uploads-becb2832` con acceso público bloqueado, cifrado AES-256, versionado, política HTTPS-only y ciclo de vida (versiones antiguas a 90 días, multipart incompletas a 7 días).
- **`template-presigned-lambda.yaml`** — Función Python 3.11 que genera POST firmados (presigned POST), expuesta en `GET /upload-url` con authorizer TOKEN. Rol IAM limitado a `s3:PutObject` sobre `uploads/*`. X-Ray activo.
- **`presigned-function/lambda_function.py`** — Código completo: firma con `content-length-range`, sanitiza nombre de archivo, valida extensión y `Content-Type`.
- **`STORAGE_STRATEGY_EVALUATION.md`** — Evaluación de 4 estrategias de almacenamiento en 6 dimensiones. Recomendación: POST prefirmado a S3 (límite 5 GB, cambio de contrato necesario).
- **`MIGRATION_GUIDE.md`** y **`DEPLOYMENT_GUIDE.md`**.

**Estado cfn-lint:** `template-s3.yaml` → ✅ PASS | `template-presigned-lambda.yaml` → ✅ PASS

### 2.5 Skill 05 — Validación y artefactos operacionales

Generó en `serverless-output/`:

- **`observability/template-observability.yaml`** — Alarmas CloudWatch y retención de logs.
- **`observability/OBSERVABILITY_GUIDE.md`** — Guía de umbrales y métricas.
- **`operations/`** — 38 archivos: eventos de prueba para cada endpoint (29 JSONs), 7 archivos de tests unitarios por módulo (`test_handlers_*.py`, `test_authorizer.py`, `test_presigned_upload.py`), `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`.

**Validación cfn-lint sobre las 6 plantillas principales:** ✅ 0 errores, 0 advertencias.

---

## 3. Anti-patrones Detectados y su Resolución

| Código | Instancias | Severidad | Resolución automática | Brecha |
|--------|:----------:|:---------:|:---------------------:|--------|
| `AP-cross-blueprint` | 12 | Alta | Parcial — IaC generada con Lambda Layers; el código refactorizado lo escribe el desarrollador | GAP-01 |
| `AP-token-blacklist` | 5 | Alta | Parcial — DynamoDB + authorizer generados; el monolito aún no escribe en la tabla | GAP-03 |
| `AP-in-memory-singleton` | 2 | Media | ❌ No resuelta — cache_service y notificacion_service siguen siendo singletons en memoria | GAP-06/07 |
| `AP-session-flask` | 2 | Media | ❌ No resuelta — `session[...]` de Flask en login/logout; el Skill no modifica el código | — |
| `AP-order-num-ts` | 2 | Media | ❌ No resuelta — `datetime.utcnow()` como ID único; el Skill no reescribe lógica de negocio | GAP-14 |
| `AP-strftime-sqlite` | 1 | Alta | Parcial — `sql-portability-report.json` entrega la expresión PostgreSQL; el desarrollador la aplica | GAP-04 |
| `AP-local-filesystem` | 1 | Crítica | Parcial — IaC S3 + Lambda generadas; el cliente debe actualizarse al nuevo flujo de dos pasos | GAP-02 |

---

## 4. Lo que NO se Generó (Gaps de Automatización)

A continuación se documenta cada elemento que quedó fuera de la generación automática, con su causa raíz.

### 4.1 Código de las funciones Lambda de los módulos
El pipeline **no generó el handler Python de ninguno de los 5 módulos** (auth, clientes, servicios, transacciones, reportes). Las plantillas SAM referencian el código desde S3 (`LambdaCodeBucket` / `<Modulo>CodeKey`) pero ese código lo debe escribir y empaquetar el desarrollador. El Skill detecta anti-patrones y recomienda patrones de diseño (hexagonal para 23 de los 29 endpoints), pero no reescribe la lógica de negocio.

### 4.2 Reescritura de la lógica de negocio
Los anti-patrones `AP-session-flask`, `AP-order-num-ts` y `AP-in-memory-singleton` fueron detectados pero no corregidos. El código fuente del monolito no fue modificado en ningún archivo.

### 4.3 Migración de datos
No se generó ningún script de migración de datos de SQLite a Aurora PostgreSQL. `seed_dev_data.py` es solo para datos de desarrollo. La guía incluye un procedimiento manual (volcado + ETL) como recomendación, no como automatización.

### 4.4 Infraestructura de caché (ElastiCache / Redis)
`cache_service.py` usa un singleton en memoria. El pipeline no generó ningún template de ElastiCache Redis para reemplazarlo. La tabla DynamoDB de tokens revocados resuelve parcialmente el problema para el authorizer, pero el caché de reportes no tiene equivalente serverless generado.

### 4.5 CI/CD Pipeline
No se generó ningún pipeline de CI/CD (CodePipeline, GitHub Actions, etc.) para automatizar el empaquetado y despliegue de las funciones Lambda por fase.

### 4.6 Configuración CORS del API principal
El API Gateway generado no incluye configuración CORS ni respuestas a peticiones `OPTIONS`. Los orígenes CORS del bucket S3 y de la función de uploads sí se parametrizaron, pero el API principal del Strangler Fig los omite.

### 4.7 Endpoint `/health` del monolito
La comprobación de salud del NLB apunta a `/health`, ruta que el monolito de referencia no define. Sin ella, los destinos del NLB quedan en estado no saludable y la fase 0 no funciona.

### 4.8 Registro de ejecución de API Gateway
Las plantillas no activan el logging de ejecución ni de acceso en la etapa del API, porque API Gateway requiere un rol de CloudWatch Logs configurado a nivel de cuenta (`AWS::ApiGateway::Account`), que el Skill no crea.

### 4.9 Rotación de credenciales y réplicas de lectura
La plantilla RDS crea una sola instancia Aurora sin réplica de lectura y el secreto de Secrets Manager no tiene `RotationSchedule` automático.

### 4.10 Implementación del contrato de revocación de tokens
El monolito guarda los tokens revocados en `_tokens_revocados` (set en memoria). El authorizer generado lee de DynamoDB, pero nadie escribe en esa tabla todavía. El Skill define el contrato (`token_jti` + `expires_at`) pero no modifica el monolito para que lo cumpla.

---

## 5. Inventario de Archivos Generados

```
serverless-output/
├── persistence/          (16 archivos)
│   ├── template-vpc.yaml
│   ├── template-rds.yaml
│   ├── template-ssm.yaml
│   ├── DEPLOYMENT_GUIDE.md
│   ├── sql-portability-report.json
│   ├── db-layer/
│   │   ├── models/__init__.py, base.py, cliente.py,
│   │   │         orden_trabajo.py, servicio.py, usuario.py
│   │   └── connection.py
│   └── alembic/
│       ├── alembic.ini, env.py, script.py.mako
│       └── versions/0001_initial.py
├── strangler/            (26 archivos)
│   ├── template-api-gateway.yaml
│   ├── template-authorizer.yaml
│   ├── authorizer/lambda_function.py, requirements.txt
│   ├── phases/template-api-phase-{1..5}.yaml
│   ├── rollback/template-api-phase-{1..5}-without-{modulo}.yaml (15)
│   ├── routing-rules.json
│   └── DEPLOYMENT_GUIDE.md
├── uploads/              (7 archivos)
│   ├── template-s3.yaml
│   ├── template-presigned-lambda.yaml
│   ├── presigned-function/lambda_function.py, requirements.txt
│   ├── STORAGE_STRATEGY_EVALUATION.md
│   ├── MIGRATION_GUIDE.md
│   └── DEPLOYMENT_GUIDE.md
├── observability/        (2 archivos)
│   ├── template-observability.yaml
│   └── OBSERVABILITY_GUIDE.md
└── operations/           (38 archivos)
    ├── events/{29 JSONs de prueba por endpoint}
    ├── tests/{7 archivos de tests unitarios}
    ├── seed_dev_data.py
    ├── env.json
    └── LOCAL_DEV.md

Total: 92 archivos generados (sin contar migration-manifest.json)
```

---

## 6. Validación de Plantillas CloudFormation

| Plantilla | cfn-lint 1.64.0 | sam validate |
|-----------|:---------------:|:------------:|
| `persistence/template-vpc.yaml` | ✅ PASS | No verificado (SAM CLI no instalado) |
| `persistence/template-rds.yaml` | ✅ PASS | No verificado |
| `strangler/template-api-gateway.yaml` | ✅ PASS | No verificado |
| `strangler/template-authorizer.yaml` | ✅ PASS | No verificado |
| `uploads/template-s3.yaml` | ✅ PASS | No verificado |
| `uploads/template-presigned-lambda.yaml` | ✅ PASS | No verificado |

**Nota:** `sam validate --lint` requiere AWS SAM CLI, que no está instalado en este entorno. Las plantillas fueron validadas solo con cfn-lint.

---

## 7. Orden de Despliegue Recomendado

```
1. Skill 02: VPC → RDS → SSM
2. Secreto JWT en SSM Parameter Store (manual)
3. Skill 03: Authorizer → API Gateway fase 0
4. Registrar IP del monolito en el NLB (manual)
5. Agregar ruta /health al monolito (manual)
6. Skill 04: Bucket S3 → Función presigned
7. Avanzar fases 1–5 a medida que el desarrollador entrega el código de cada módulo
```

---

*Generado por el pipeline de Skills 01–05. Revisión profesional obligatoria antes de despliegue en producción.*
