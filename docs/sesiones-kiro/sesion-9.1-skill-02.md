# Sesión 9.1: Skill 02 en Kiro IDE

Registro de la sesión de prueba del Skill 02 (FAS-3, R25.4). La ejecutó el usuario en el mismo equipo y el mismo proyecto de la sesión 6.1, sin los Skills ni el repositorio de desarrollo. Este archivo conserva lo que mostró Kiro. Las rutas locales se sustituyeron por `<proyecto>` (carpeta del proyecto) y `~` (carpeta del usuario); el eco repetido del terminal se omitió, y los saltos de línea del bloque de comandos de despliegue, que el documento de Word había perdido, se restauraron.

## Datos de la sesión

| Campo | Valor |
|-------|-------|
| Fecha | 2026-12-21 |
| Versión de Kiro | 1.7.61 (user setup), Kiro Agent 0.66.172; el usuario confirmó que son las mismas que en la sesión 6.1 (datos completos en `docs/sesiones-kiro/sesion-6.1-skill-01.md`) |
| Prompt | `Genera la infraestructura de persistencia con el Skill 02` |
| Activación | automática: Kiro cargó el Skill (`Loaded skill: skill-02-persistence`) sin que el usuario escribiera `/skill-02-persistence` |
| Proyecto | el de la sesión 6.1, con `monolith/migration-manifest.json` generado en esa sesión |
| Importación del Skill | por la URL del repositorio en GitHub: `https://github.com/SanchezLuis77/kiro-serverless-migration-skills/tree/main/skills/skill-02-persistence` |
| Ubicación del Skill | carpeta global `~\.kiro\skills\skill-02-persistence\` (la ruta que usó el comando) |
| Versión de los Skills | rama `main`; el último commit del repositorio al momento de la sesión era `55c79d3` |
| Archivos producidos | 16 archivos bajo `serverless-output/persistence/`: `template-vpc.yaml`, `template-rds.yaml`, `template-ssm.yaml`, `DEPLOYMENT_GUIDE.md`, `sql-portability-report.json`, `alembic/alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/0001_initial.py`, `db-layer/connection.py` y `db-layer/models/` con `__init__.py`, `base.py`, `cliente.py`, `orden_trabajo.py`, `servicio.py` y `usuario.py`. Se listaron los archivos modificados después del manifiesto de la sesión 6.1 y no apareció ningún otro |
| Créditos y tiempo | 0.55 créditos y 1 minuto, según el propio Kiro al final de la respuesta |

## Verificación frente a la tarea 9.1

| Criterio | Resultado |
|----------|-----------|
| El Skill se activa | Sí, por activación automática. Antes de ejecutar, Kiro comprobó que existían `migration-manifest.json` y la carpeta de modelos |
| Plantillas, modelos adaptados y entorno Alembic | Sí: los 16 archivos coinciden con los de la salida de referencia |
| Tabla de funciones SQLite | Sí: `func.strftime` en `app/blueprints/reportes/routes.py`, línea 149, con tres formatos y la nota sobre `%W` |
| La salida coincide con lo declarado | Sí: 29 endpoints, 5 modelos y 1 patrón SQLite en la consola, igual que la referencia |
| No se despliega | Correcto: los comandos `aws cloudformation deploy` se presentaron como instrucciones y no se ejecutaron |

El agente de desarrollo regeneró la salida del Skill 02 sobre el mismo monolito y la comparó con el resumen de Kiro: coinciden los 5 modelos (`orden_trabajo.py` contiene `OrdenTrabajo` y `DetalleOrden`), las 0 advertencias de adaptación, las tres expresiones PostgreSQL de `strftime`, los cuatro nombres de parámetros SSM y `EngineVersion '15.19'`.

## Observaciones

1. **Capacidad del RDS Proxy.** Kiro escribió «capacidad mínima/máxima de ACU del RDS Proxy». Esa capacidad se configura en Aurora Serverless v2, no en el proxy, que se factura según los ACU de la base. La imprecisión es de Kiro y no viene del Skill.
2. **Validación citada, no ejecutada.** Kiro dijo que las plantillas «pasan cfn-lint y `sam validate --lint`». Es cierto según las pruebas del repositorio y lo dice la documentación del Skill, pero en la sesión no lo ejecutó.
3. **Precios de la guía.** La guía generada trae precios de lista aproximados (NAT Gateway, Aurora y almacenamiento). Ya está registrado como limitación conocida en `docs/ITERACION_SKILL_02.md` (tarifas sin fuente comprobada), así que no es un hallazgo nuevo.
4. **Eco del terminal.** El terminal repitió cada comando carácter a carácter mientras se escribía. Es un efecto del terminal y no del Skill.

## Transcripción

**Usuario:** Genera la infraestructura de persistencia con el Skill 02

**Kiro:** (1 tool call) Loaded skill: skill-02-persistence

**Kiro:** Skill cargado. Ahora verifico los prerrequisitos antes de ejecutar el generador.

**Kiro:** (2 tool calls)

Listar el contenido de la raíz del espacio de trabajo:

```text
Get-ChildItem -Path "<proyecto>" -Force | Select-Object Name, PSIsContainer

Name     PSIsContainer
----     -------------
monolith          True
```

Listar el contenido de `monolith`:

```text
Get-ChildItem -Path "<proyecto>\monolith" -Force | Select-Object Name, PSIsContainer

Name                    PSIsContainer
----                    -------------
app                              True
seeds                            True
tests                            True
.env.example                    False
.gitignore                      False
curl_examples.sh                False
endpoints.md                    False
LICENSE                         False
migration-manifest.json         False
README.md                       False
requirements.txt                False
run.py                          False
```

**Kiro:** El migration-manifest.json está en monolith/. Ahora verifico que el directorio de modelos también existe:

**Kiro:** (1 tool call) Comprobar que existe el directorio de modelos y listar sus archivos:

```text
Test-Path "<proyecto>\monolith\app\models" ; Get-ChildItem "<proyecto>\monolith\app\models" -Force | Select-Object Name

True
Name
----
cliente.py
orden_trabajo.py
servicio.py
usuario.py
__init__.py
```

**Kiro:** Ambos prerrequisitos están presentes. Ejecuto el generador:

**Kiro:** (1 tool call) Ejecutar el generador de infraestructura de persistencia:

```text
cd "<proyecto>" ; python "~\.kiro\skills\skill-02-persistence\scripts\generate_persistence.py" --manifest "monolith/migration-manifest.json" --monolith "monolith" --output "serverless-output/persistence" ; Write-Host "Exit code: $LASTEXITCODE"

📖 Cargando manifest desde: monolith\migration-manifest.json
✅ Manifest cargado exitosamente
   Total endpoints: 29
🔍 Analizando modelos en: monolith\app\models
✅ Modelos encontrados: 5
⚠  Patrones SQLite detectados: 1
   - app/blueprints/reportes/routes.py:149: strftime() → to_char()
📁 Directorio de salida: <proyecto>\serverless-output\persistence
🏗  Generando templates de infraestructura...
   ✅ template-vpc.yaml
   ✅ template-rds.yaml
   ✅ template-ssm.yaml
   ✅ DEPLOYMENT_GUIDE.md
   ✅ db-layer/ (7 archivos)
   ✅ alembic/ (4 archivos)
   ✅ sql-portability-report.json
✨ Generación completada exitosamente!
📦 Archivos generados:
   - template-vpc.yaml    (VPC + networking)
   - template-rds.yaml    (Aurora Serverless v2 + RDS Proxy)
   - template-ssm.yaml    (parámetros de SSM con la conexión)
   - DEPLOYMENT_GUIDE.md  (guía de despliegue)
   - db-layer/            (modelos adaptados y conexión)
   - alembic/             (entorno Alembic con la revisión inicial)
   - sql-portability-report.json
🚀 Siguiente paso:
   cd serverless-output\persistence
   # Revisar templates y seguir DEPLOYMENT_GUIDE.md
Exit code: 0
```

**Kiro:** El generador terminó con código 0. Leo el informe de portabilidad para preparar el resumen completo:

**Kiro:** (1 tool call) Read File: sql-portability-report.json

**Kiro:** Todo limpio. Generación exitosa con código de salida 0. Aquí está el resumen estructurado de lo que se produjo en serverless-output/persistence/:

### ✅ Infraestructura de persistencia generada

29 endpoints detectados · 5 modelos adaptados · 0 advertencias de adaptación · 1 patrón SQLite resuelto

#### 🌐 Red — template-vpc.yaml

| Recurso | Detalle |
|---------|---------|
| VPC | CIDR 10.0.0.0/16 (parámetro VpcCidr) |
| Subredes | 2 públicas + 2 privadas en las primeras dos AZ de la región |
| Conectividad | Internet Gateway + NAT Gateway en una subred pública |
| LambdaSG | Grupo de seguridad para las Lambdas: tráfico saliente abierto |
| RDSSG | Grupo de seguridad para la base: puerto 5432 desde LambdaSG y desde sí mismo |

#### 🗄️ Base de datos — template-rds.yaml

- Aurora PostgreSQL Serverless v2 (Engine: aurora-postgresql, instancia db.serverless, ServerlessV2ScalingConfiguration).
- RDS Proxy para gestionar conexiones desde Lambda.
- EngineVersion: '15.19' — AWS retira versiones menores; comprueba que sigue vigente antes de desplegar con aws rds describe-db-engine-versions --engine aurora-postgresql.
- El secreto de credenciales lo genera la propia plantilla en Secrets Manager (GenerateSecretString). No hay parámetros de usuario ni contraseña en ningún archivo.
- Parámetros: EnvironmentName y DBName (valor por defecto: taller_db).

#### 🔧 Parámetros SSM — template-ssm.yaml

Cuatro parámetros de referencia (nunca la contraseña):

- /<ENTORNO>/db/proxy-endpoint
- /db/name
- /db/secret-arn
- /db/port

#### 🐍 Modelos adaptados — db-layer/

- 5 modelos detectados y convertidos a SQLAlchemy puro (sin Flask): cliente, servicio, usuario, orden_trabajo y detalle_orden (los dos últimos en un solo archivo).
- 0 advertencias de adaptación — todos los modelos se tradujeron sin elementos que requieran revisión manual.
- db-layer/ es un paquete Python con los modelos y un connection.py de referencia. No es una capa de Lambda: el desarrollador decide cómo empaquetarlo y aporta las dependencias (SQLAlchemy, psycopg2-binary, boto3).

#### 🔄 Entorno Alembic — alembic/

Revisión estática 0001_initial generada sin autogenerate y sin conexión a ninguna base:

- upgrade(): crea las 5 tablas en el orden correcto respecto a las claves foráneas.
- downgrade(): las elimina en el orden inverso.

#### ⚠️ Funciones SQLite no portables

Un único uso en routes.py, línea 149 (func.strftime), con tres formatos — todos resueltos:

| Formato SQLite | Expresión PostgreSQL |
|----------------|----------------------|
| %Y-%m | to_char({col}, 'YYYY-MM') |
| %Y-%m-%d | to_char({col}, 'YYYY-MM-DD') |
| %Y-%W | to_char({col}, 'YYYY') \|\| '-' \|\| lpad((((extract(doy from {col})::int - 1) + 7 - ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0') |

Nota sobre %W: SQLite numera semanas desde el primer lunes del año. La expresión anterior replica esa regla; no uses 'WW' ni 'IW' de PostgreSQL porque no coinciden en enero. En la consulta, sustituye {col} por la columna de fecha que uses.

El Skill solo reporta; no modifica el código del monolito. El reemplazo lo aplica el desarrollador en sus consultas.

#### 🚀 Orden de despliegue

Cada plantilla importa exportaciones de la anterior: VPC → RDS → SSM → Alembic.

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>

# 1. Red
aws cloudformation deploy \
  --template-file serverless-output/persistence/template-vpc.yaml \
  --stack-name "$ENVIRONMENT-vpc" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" VpcCidr=10.0.0.0/16 \
  --region "$AWS_REGION"

# 2. Base de datos
aws cloudformation deploy \
  --template-file serverless-output/persistence/template-rds.yaml \
  --stack-name "$ENVIRONMENT-rds" \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" DBName=taller_db \
  --region "$AWS_REGION"

# 3. Parámetros de conexión
aws cloudformation deploy \
  --template-file serverless-output/persistence/template-ssm.yaml \
  --stack-name "$ENVIRONMENT-ssm" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" \
  --region "$AWS_REGION"

# 4. Crear el esquema (desde un equipo con acceso a la VPC)
pip install alembic psycopg2-binary "SQLAlchemy>=2.0"
alembic -c serverless-output/persistence/alembic/alembic.ini upgrade head
```

Para revertir el esquema: alembic downgrade -1 (destruye los datos, haz copia primero).

Los comandos completos, la política de IAM para las Lambdas, el bloque VpcConfig, cómo leer la contraseña de Secrets Manager sin escribirla en el terminal y el procedimiento de migración de datos están en DEPLOYMENT_GUIDE.md.

⚠️ Revisión profesional requerida. Las plantillas pasan cfn-lint y sam validate --lint pero no han sido desplegadas. Antes de aplicarlas en producción, un profesional debe revisar permisos de IAM, reglas de seguridad, capacidad mínima/máxima de ACU del RDS Proxy, retención de backups, cifrado y costos (el NAT Gateway y el RDS Proxy se facturan por hora aunque no haya tráfico).

Est. Credits Used: 0.55
Elapsed time: 1m