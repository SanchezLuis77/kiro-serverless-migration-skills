---
name: skill-02-persistence
description: "Genera la infraestructura de persistencia serverless en AWS (VPC, Aurora PostgreSQL Serverless v2, RDS Proxy y parámetros SSM), copias adaptadas de los modelos SQLAlchemy sin Flask, un entorno Alembic con la revisión inicial del esquema y un informe de funciones SQL no portables, a partir del migration-manifest.json del Skill 01. Úsalo cuando el usuario pida: \"migrar persistencia\", \"generar base de datos\", \"crear RDS\", \"migrar a PostgreSQL\", \"configurar VPC\", \"generar migraciones Alembic\", \"migrate persistence\", \"generate database\"."
metadata:
  version: "1.1.0"
  author: "Luis Gerardo Sánchez Ordóñez"
  tags: "aws, serverless, rds, aurora, postgresql, vpc, rds-proxy, alembic, persistence"
---

# Skill 02 — Migrador de Persistencia

## Cuándo activar este Skill

Activa este Skill cuando el desarrollador necesite alguna de las siguientes acciones:

- Generar la infraestructura de base de datos serverless (Aurora PostgreSQL Serverless v2) para el monolito migrado
- Crear la configuración de red (VPC, subredes públicas y privadas, NAT Gateway, grupos de seguridad)
- Configurar RDS Proxy para gestionar las conexiones desde Lambda
- Obtener copias de los modelos SQLAlchemy adaptadas a PostgreSQL y utilizables sin Flask
- Obtener el entorno Alembic con la revisión inicial del esquema (crear y revertir las tablas)
- Saber qué funciones SQLite no portables usa el monolito (anti-patrón **AP-strftime-sqlite**) y qué expresión de PostgreSQL las reemplaza
- Guardar la configuración de conexión en SSM Parameter Store

**Palabras clave que activan este Skill:** "persistencia", "base de datos", "RDS", "Aurora", "PostgreSQL", "VPC", "RDS Proxy", "migración de esquema", "Alembic", "SQLAlchemy", "database migration"

---

## Alcance del Skill

**Qué hace:**

- Genera tres plantillas AWS SAM (`Transform: AWS::Serverless-2016-10-31`) que pasan `cfn-lint` y `sam validate --lint`: la VPC, Aurora PostgreSQL Serverless v2 con RDS Proxy y cuatro parámetros de SSM Parameter Store. El CIDR de la VPC, el nombre del entorno y el nombre de la base son parámetros de las plantillas; no hay cuenta ni región fijas, y ningún valor secreto se escribe en los archivos.
- Escribe copias adaptadas de los modelos Flask-SQLAlchemy como SQLAlchemy puro (`db-layer/models/`), que se importan sin Flask y compilan un `CREATE TABLE` de PostgreSQL por modelo, y un módulo de conexión de referencia (`db-layer/connection.py`, ver «Limitaciones»).
- Genera un entorno Alembic con la revisión inicial `0001_initial.py`, que crea todas las tablas de los modelos con sus claves primarias y foráneas en un orden que respeta las claves foráneas, y su `downgrade`, que las elimina en el orden inverso.
- Informa de cada uso de funciones SQLite no portables (archivo, línea, formatos y expresión PostgreSQL por formato) en `sql-portability-report.json`, sin modificar el código del monolito.
- Genera `DEPLOYMENT_GUIDE.md`, que explica cómo aplicar y revertir la revisión inicial desde un equipo con acceso a la VPC, con la región y el entorno como parámetros, la política de IAM de las Lambdas (sin `rds-db:connect`) y el procedimiento manual de datos como recomendación.
- Valida `--db-name` y `--vpc-cidr` antes de escribir nada (código de salida `4` si no cumplen).

**Qué no hace** (el detalle está en «Limitaciones»):

- No se conecta a ninguna base de datos, no ejecuta Alembic, no despliega y no invoca la CLI de AWS: solo escribe archivos.
- No migra datos ni reescribe las consultas del monolito.
- No genera Redis ni ElastiCache, ni funciones Lambda, ni la capa de Lambda con las dependencias.

---

## Instrucciones para el agente

> **Rutas:** `<SKILL_DIR>` es la carpeta donde está instalado este Skill (`.kiro/skills/skill-02-persistence/` en el workspace, o `~/.kiro/skills/skill-02-persistence/` si es global). Los comandos se ejecutan desde la raíz del proyecto del usuario.

Sigue estos pasos en orden cuando se active el Skill:

### Paso 1 — Validar prerrequisitos

Verifica que existen:

1. **`migration-manifest.json`**, generado por el Skill 01. El script exige que tenga las claves `metadata`, `summary`, `modules` y `lambda_layers`; si falta, no es JSON válido o le faltan claves, termina con código `1`.
2. **`app/models/`** dentro del monolito, con los modelos SQLAlchemy. Si no existe, el script no se detiene: avisa `Models directory not found` y genera la infraestructura con 0 modelos y una revisión inicial sin tablas. Si ocurre, informa al usuario antes de seguir.

Si falta el manifiesto, informa al usuario:

```
⚠️ Prerrequisito faltante: migration-manifest.json
Este Skill requiere que ejecutes primero el Skill 01 (Analizador de Monolito).
```

### Paso 2 — Ejecutar el generador

Ejecuta el script desde la raíz del proyecto:

```bash
python <SKILL_DIR>/scripts/generate_persistence.py --manifest <ruta_manifiesto> --monolith <ruta_monolito>
```

Opciones:

- `--output <directorio>`: directorio de salida (por defecto `serverless-output/persistence`, relativo al directorio actual).
- `--db-name <nombre>`: nombre de la base de datos (por defecto `taller_db`). Debe cumplir `^[A-Za-z][A-Za-z0-9_]{0,62}$`.
- `--vpc-cidr <cidr>`: CIDR de la VPC (por defecto `10.0.0.0/16`). Debe ser un CIDR IPv4 /16: las cuatro subredes se derivan de él con `!Cidr`.

Verifica que el proceso termina con código de salida `0`. Interpreta los demás códigos así:

- `1`: el manifiesto no existe, no es JSON válido o le faltan claves requeridas.
- `2`: el directorio del monolito no existe.
- `3`: las claves foráneas de los modelos forman un ciclo entre dos o más tablas y no hay un orden válido para crearlas. No se escribe ningún archivo y el mensaje nombra las tablas del ciclo. Pide al desarrollador que rompa el ciclo en los modelos (por ejemplo, con una clave foránea que se agregue en una migración posterior) y vuelve a ejecutar. Una tabla que se referencia a sí misma no es un ciclo.
- `4`: `--db-name` o `--vpc-cidr` tienen un valor inválido. No se escribe ningún archivo.

### Paso 3 — Presentar el resumen al desarrollador

Lee `sql-portability-report.json` y los archivos generados, y presenta de forma estructurada:

1. **Red** (`template-vpc.yaml`):
   - VPC con el CIDR del parámetro `VpcCidr` (por defecto, el de `--vpc-cidr`)
   - 2 subredes públicas y 2 privadas, en las dos primeras zonas de disponibilidad de la región en la que se despliegue
   - Internet Gateway y un NAT Gateway en una subred pública
   - Grupo de seguridad para las Lambdas (tráfico saliente permitido) y para la base (puerto 5432 desde el grupo de las Lambdas y desde sí mismo, para que el RDS Proxy llegue al clúster)

2. **Base de datos** (`template-rds.yaml`):
   - Aurora PostgreSQL Serverless v2 (`Engine: aurora-postgresql`, instancia `db.serverless`, con `ServerlessV2ScalingConfiguration`) y RDS Proxy
   - `EngineVersion: '15.19'`: AWS retira las versiones menores con el tiempo, así que pide al desarrollador que la compruebe antes de desplegar (la guía trae el comando)
   - El secreto con las credenciales lo **genera la plantilla** en Secrets Manager (`GenerateSecretString`). No hay parámetros de usuario ni de contraseña: no pidas ninguna contraseña y no la escribas en ningún archivo
   - Parámetros: `EnvironmentName` y `DBName`, ambos con valor por defecto

3. **Parámetros SSM** (`template-ssm.yaml`): `/<ENTORNO>/db/proxy-endpoint`, `/db/name`, `/db/secret-arn` y `/db/port`. Solo guardan referencias (el punto de enlace del RDS Proxy, el nombre de la base, el ARN del secreto y el puerto), nunca la contraseña.

4. **Modelos adaptados** (`db-layer/`):
   - Total de modelos: `models_detected` del informe
   - Avisos de adaptación: `adaptation_warnings` lista lo que el adaptador no pudo traducir (un `db.session` dentro de un método, un `server_default` sin traducción, un archivo con errores de sintaxis), con archivo y línea. Si la lista no está vacía, preséntala: el desarrollador debe revisar esos puntos a mano
   - `db-layer/` es un paquete de Python con los modelos y el módulo de conexión, **no es una capa de Lambda**: el desarrollador decide cómo empaquetarlo y aporta sus dependencias (`SQLAlchemy`, `psycopg2-binary` y `boto3`)

5. **Entorno Alembic** (`alembic/`): la revisión `0001_initial` crea una tabla por modelo (5 para el Monolito_Referencia) y su `downgrade` las elimina en el orden inverso. Se genera de forma estática: sin `autogenerate` y sin conectarse a ninguna base.

6. **Funciones SQLite no portables**: presenta una tabla con una fila por cada formato de cada uso del informe: Archivo | Línea | Formato SQLite | Expresión PostgreSQL. La expresión se copia del informe, donde `{col}` es la columna de la consulta que el desarrollador sustituye. Para el Monolito_Referencia hay un único uso, `func.strftime` en `app/blueprints/reportes/routes.py`, línea 149, con tres formatos:

   | Formato SQLite | Expresión PostgreSQL |
   |---|---|
   | `%Y-%m` | `to_char({col}, 'YYYY-MM')` |
   | `%Y-%m-%d` | `to_char({col}, 'YYYY-MM-DD')` |
   | `%Y-%W` | `to_char({col}, 'YYYY') \|\| '-' \|\| lpad((((extract(doy from {col})::int - 1) + 7 - ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0')` |

   - `%W` de SQLite numera las semanas desde el primer lunes del año. La expresión del informe calcula esa misma regla de forma explícita. No sugieras `to_char(..., 'WW')` ni `'IW'`: no coinciden con SQLite en enero.
   - Un uso que el Skill no pudo resolver (formato no constante, código de formato no soportado, `datetime`, `julianday` o SQL crudo) aparece con `resolved: false` y `manual_review: true`, con el motivo en `manual_review_reason`. Preséntalo como «requiere revisión manual».
   - El Skill solo recomienda: no modifica el código del monolito. El desarrollador aplica el reemplazo en sus consultas. Por eso GAP-04 queda `parcial`.

7. **Costos**: no cites cifras mensuales; dependen de la región y del uso. El NAT Gateway se factura por hora y por GB procesado. El RDS Proxy se factura por ACU-hora, con un mínimo de 10 minutos; según fuentes secundarias equivale a un mínimo de 8 ACU, dato que el desarrollador debe confirmar en la página oficial de precios.

Transmite también la advertencia de revisión profesional que llevan la guía y las plantillas: un profesional debe revisar permisos, costos y autenticación antes de aplicar la salida en un entorno productivo.

### Paso 4 — Guiar el despliegue

Los comandos completos están en `DEPLOYMENT_GUIDE.md`. Resume al usuario el orden, porque cada plantilla importa las exportaciones de la anterior: **VPC → RDS → SSM → Alembic**. Define la región y el entorno una sola vez y usa el mismo `EnvironmentName` en las tres plantillas:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>

aws cloudformation deploy \
  --template-file template-vpc.yaml \
  --stack-name "$ENVIRONMENT-vpc" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" VpcCidr=<CIDR_16> \
  --region "$AWS_REGION"

aws cloudformation deploy \
  --template-file template-rds.yaml \
  --stack-name "$ENVIRONMENT-rds" \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" DBName=<NOMBRE_BD> \
  --region "$AWS_REGION"

aws cloudformation deploy \
  --template-file template-ssm.yaml \
  --stack-name "$ENVIRONMENT-ssm" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" \
  --region "$AWS_REGION"
```

**Crear y revertir el esquema con Alembic.** El Skill no ejecuta Alembic ni se conecta a la base: lo ejecuta el desarrollador, en línea, desde un equipo con acceso a la VPC de la base de datos. El RDS Proxy y el clúster están en subredes privadas, así que ese equipo puede ser una instancia EC2 dentro de la VPC (bastión), una VPN o Direct Connect, o una sesión de AWS Systems Manager Session Manager con reenvío de puertos. El grupo de seguridad de la base admite el tráfico del grupo de las Lambdas y el suyo propio: asigna el grupo de las Lambdas al equipo o añade una regla de entrada propia.

En ese equipo, `DATABASE_URL` debe apuntar al punto de enlace del RDS Proxy (`DBProxyEndpoint`) o al del clúster (`DBClusterEndpoint`), con `sslmode=require`. La contraseña la genera el stack de RDS: se lee del secreto `DBSecretArn` en Secrets Manager (la guía muestra cómo, sin escribirla en el historial del terminal). Desde el directorio de salida:

```bash
pip install alembic psycopg2-binary "SQLAlchemy>=2.0"

alembic -c alembic/alembic.ini upgrade head
alembic -c alembic/alembic.ini downgrade -1
```

- `alembic upgrade head` aplica la revisión inicial y crea las tablas.
- `alembic downgrade -1` revierte la última revisión: elimina las tablas que creó y los datos que contengan, así que haz una copia antes.
- Sin conexión, `--sql` imprime el SQL sin leer `DATABASE_URL`: `alembic -c alembic/alembic.ini upgrade head --sql` y `alembic -c alembic/alembic.ini downgrade head:base --sql`. En ese modo `downgrade -1` **no funciona** (exige un rango como `head:base`); `-1` es solo para el modo en línea.

**Configuración de las Lambdas.** `db-layer/connection.py` (una referencia, ver «Limitaciones») lee las variables de entorno `DB_PROXY_ENDPOINT`, `DB_NAME`, `DB_SECRET_ARN` y, opcionalmente, `DB_PORT` (5432 por defecto), y obtiene las credenciales de Secrets Manager. Sus valores salen de las exportaciones del stack de RDS o de los parámetros de SSM. Las Lambdas deben desplegarse en las subredes privadas con el grupo de seguridad de las Lambdas; la guía incluye el bloque `VpcConfig` y la política de IAM (`secretsmanager:GetSecretValue` sobre el ARN del secreto).

**Datos.** El Skill no mueve datos. La guía conserva un procedimiento manual (volcado de SQLite y ETL) como recomendación; el desarrollador lo ejecuta bajo su responsabilidad.

---

## Limitaciones

- **No se conecta a ninguna base de datos ni ejecuta Alembic.** La generación solo escribe archivos y no usa `DATABASE_URL`. `alembic upgrade head` y `alembic downgrade -1` los ejecuta el desarrollador, en línea, desde un equipo con acceso a la VPC.
- **No migra datos.** Genera el esquema (Alembic) y recomienda el procedimiento manual de datos; no lee la base SQLite ni copia filas.
- **No genera Redis ni ElastiCache.** El estado en memoria del monolito (por ejemplo, un servicio de caché) no tiene equivalente generado. Por eso GAP-06 (VPC y cold start de ElastiCache) y GAP-07 (infraestructura stateful: RDS y Redis) quedan `parcial`.
- **No reescribe las consultas del monolito.** Solo informa del reemplazo en `sql-portability-report.json`; GAP-04 (SQL `strftime` de SQLite a PostgreSQL) queda `parcial`. Los usos que no resuelve quedan con `resolved: false` y `manual_review: true`.
- **La revisión inicial no cubre todo el esquema posible.** No incluye `__table_args__` (restricciones o índices compuestos), columnas heredadas de clases mixin ni las opciones `ondelete` y `onupdate` de `ForeignKey`. Tampoco trata los tipos `Enum` nativos de PostgreSQL: una columna `db.Enum(...)` se emite como `sa.Enum(...)`, que en PostgreSQL crea un tipo propio, y `downgrade()` solo elimina tablas (no hay `DROP TYPE`), de modo que el tipo puede quedar en la base al revertir. Quien use esas construcciones debe revisar la revisión generada antes de aplicarla.
- **`db-layer/connection.py` es una referencia.** Ninguna prueba lo ejecuta contra una base ni contra Secrets Manager: revísalo antes de usarlo.
- **La adaptación de modelos no traduce todo.** Lo que no pudo traducir se deja tal cual y se lista en `adaptation_warnings`.
- **Solo analiza `app/models/`.** Los modelos que estén fuera de ese directorio no se detectan ni se adaptan, y el Skill no gestiona varias bases de datos.
- **Una sola instancia de Aurora, sin rotación de credenciales.** La plantilla crea una instancia (`DBInstance1`), sin réplica de lectura, y el secreto no tiene `RotationSchedule`. El pool de conexiones del RDS Proxy usa los valores por defecto del servicio. La alta disponibilidad de la instancia, la rotación y el ajuste del pool los agrega el desarrollador. GAP-12 (gestión de secretos) queda `parcial`.
- **Versión del motor.** `EngineVersion` está fija en `'15.19'` y AWS retira versiones menores: comprueba que sigue vigente antes de cada despliegue.
- **No incluye cifras de costo.** Los precios dependen de la región y del uso: consulta las páginas oficiales de precios.
- **No hay un despliegue verificado.** Las plantillas se validan con `cfn-lint` y `sam validate --lint`; este Skill no las despliega y esas pruebas no prueban un despliegue.

Las capacidades de «Qué hace» tienen pruebas en `scripts/tests/` (`test_s02_*.py` en el repositorio de desarrollo). Las pruebas de las plantillas comprueban su estructura (tipos de recurso, parámetros, `Transform`, `cfn-lint` y `sam validate --lint`), no el valor de cada propiedad: antes de desplegar, revisa en las plantillas el NAT Gateway, las reglas de los grupos de seguridad, la capacidad mínima y máxima de ACU, la retención de copias de seguridad y el cifrado. Las pruebas que usan PostgreSQL real necesitan Docker o un servicio PostgreSQL de integración continua; el generador nunca se conecta a ellas.

---

## Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: los modelos se leen de `app/models/` como clases `db.Model` de Flask-SQLAlchemy.
- Solo AWS: las plantillas usan Aurora PostgreSQL, RDS Proxy, Secrets Manager y SSM, y el Skill no considera otros proveedores. Migrar a otro proveedor exige rediseñar esta arquitectura.
- Sin refactorizar la lógica de negocio: el Skill recomienda el reemplazo de las funciones SQLite y no modifica ni reescribe el código del monolito (la copia adaptada de los modelos se escribe en la salida, no en el monolito).
- Sin migrar datos de producción: el Skill genera el esquema, no se conecta a ninguna base de datos y no copia filas.

---

## Scripts y plantillas de referencia

**Script que invoca** (único): `<SKILL_DIR>/scripts/generate_persistence.py`, con las opciones `--manifest` y `--monolith` (obligatorias), `--output`, `--db-name` y `--vpc-cidr`. Usa solo la biblioteca estándar de Python.

**Módulos hermanos** (los carga `generate_persistence.py` desde su propia carpeta; no se invocan por separado):

- `<SKILL_DIR>/scripts/model_adapter.py`: extrae por AST la descripción de cada modelo y escribe `db-layer/` (modelos adaptados y `connection.py`).
- `<SKILL_DIR>/scripts/sql_portability.py`: resuelve los formatos de `func.strftime`, los traduce a PostgreSQL y escribe `sql-portability-report.json`.
- `<SKILL_DIR>/scripts/alembic_scaffold.py`: escribe el entorno Alembic y la revisión inicial estática, y detecta los ciclos de claves foráneas.

**Plantillas de referencia** (`<SKILL_DIR>/templates/`): son la salida del generador sobre el Monolito_Referencia con los valores por defecto, validadas con `cfn-lint` en la suite de pruebas del repositorio:

- `template-vpc.reference.yaml`: plantilla de la VPC.
- `template-rds.reference.yaml`: plantilla de Aurora Serverless v2 y RDS Proxy.
- `template-ssm.reference.yaml`: plantilla de los parámetros de SSM.

---

## Prerrequisitos

- Python 3.9 o superior instalado en el sistema
- El monolito Flask accesible en el sistema de archivos local, con sus modelos en `app/models/`
- `migration-manifest.json` generado por el Skill 01
- El generador no requiere dependencias externas (solo biblioteca estándar) ni credenciales de AWS
- Para desplegar y aplicar el esquema, el desarrollador necesita la CLI de AWS con credenciales, y `alembic`, `psycopg2-binary` y `SQLAlchemy` en el equipo desde el que ejecuta Alembic

---

## Integración con otros Skills

### Consume desde el Skill 01

- `migration-manifest.json`: el script valida que tenga las claves `metadata`, `summary`, `modules` y `lambda_layers` y muestra `metadata.total_endpoints`. Los modelos y las funciones SQLite se leen del código del monolito, no del manifiesto.

### Exporta para los demás Skills y para el desarrollador

- Stack de VPC (exportaciones `<ENTORNO>-...`): `VPCId`, `PrivateSubnet1`, `PrivateSubnet2`, `LambdaSG` y `RDSSG`.
- Stack de RDS: `DBClusterEndpoint`, `DBProxyEndpoint`, `DBSecretArn` y `DBName`.
- Parámetros de SSM: `/<ENTORNO>/db/proxy-endpoint`, `/db/name`, `/db/secret-arn` y `/db/port`.

Este Skill no genera funciones Lambda ni API Gateway: eso corresponde al Skill 03.

---

## Troubleshooting

### El generador termina con código 3
**Causa:** las claves foráneas de los modelos forman un ciclo entre tablas.
**Solución:** rompe el ciclo en los modelos (por ejemplo, agrega una de las claves foráneas en una migración posterior) y vuelve a ejecutar.

### El generador termina con código 4
**Causa:** `--db-name` o `--vpc-cidr` no cumplen el formato.
**Solución:** usa un nombre que empiece por una letra y tenga solo letras, números y guion bajo (hasta 63 caracteres), y un CIDR IPv4 /16 como `10.1.0.0/16`.

### Error al crear el clúster: la versión del motor no existe
**Causa:** AWS retiró la versión menor de `EngineVersion`.
**Solución:** lista las versiones vigentes con `aws rds describe-db-engine-versions --engine aurora-postgresql --region "$AWS_REGION"`, elige una 15.x y cámbiala en `template-rds.yaml`.

### Error: "Subnet CIDR overlaps" o conflicto de CIDR
**Causa:** el CIDR de la VPC colisiona con otra VPC existente.
**Solución:** vuelve a generar con `--vpc-cidr` con otro rango /16 (por ejemplo `10.1.0.0/16`) o cambia el parámetro `VpcCidr` al desplegar.

### Alembic no conecta (timeout)
**Causa:** el equipo no tiene acceso a la VPC de la base, o el grupo de seguridad de la base no admite su tráfico en el puerto 5432.
**Solución:** ejecuta Alembic desde un bastión, una VPN o una sesión de Session Manager dentro de la VPC y revisa la regla de entrada del grupo de seguridad de la base.

### La Lambda no alcanza el RDS Proxy
**Causa:** la Lambda no está en las subredes privadas o los grupos de seguridad no coinciden.
**Solución:** verifica que la Lambda usa las subredes privadas y `LambdaSG`, que `LambdaSG` permite tráfico saliente al puerto 5432 y que `RDSSG` permite el entrante desde `LambdaSG`.

---

## Referencias

- [AWS RDS Aurora Serverless v2 Documentation](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-serverless-v2.html)
- [AWS RDS Proxy Documentation](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy.html)
- [SQLAlchemy PostgreSQL Dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html)
- [Alembic Migrations](https://alembic.sqlalchemy.org/en/latest/)

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia

---

## Output generado

```
<output_dir>/
├── template-vpc.yaml              # CloudFormation SAM: VPC, subredes y grupos de seguridad
├── template-rds.yaml              # CloudFormation SAM: Aurora Serverless v2, RDS Proxy y secreto generado
├── template-ssm.yaml              # CloudFormation SAM: parámetros de SSM con la conexión
├── DEPLOYMENT_GUIDE.md            # Guía de despliegue paso a paso
├── sql-portability-report.json    # Funciones SQLite no portables y su expresión PostgreSQL
├── db-layer/                      # Modelos adaptados y módulo de conexión
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── <modulo>.py            # uno por cada archivo de modelos del monolito
│   └── connection.py
└── alembic/                       # Entorno Alembic con la revisión inicial
    ├── alembic.ini
    ├── env.py
    ├── script.py.mako
    └── versions/
        └── 0001_initial.py
```

El Skill crea exactamente estos archivos y ningún otro. Para el Monolito_Referencia son 16: las 12 rutas fijas del árbol y 4 módulos de modelos (`cliente`, `orden_trabajo`, `servicio` y `usuario`; `orden_trabajo.py` contiene dos clases, `OrdenTrabajo` y `DetalleOrden`). No modifica ningún archivo del monolito.
