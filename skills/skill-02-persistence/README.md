# Skill 02 — Migrador de Persistencia

**Versión:** 1.1.0  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  

---

## Descripción

El Skill 02 toma el `migration-manifest.json` del Skill 01 y el código de un monolito Flask con SQLAlchemy y genera la capa de persistencia serverless en AWS: tres plantillas AWS SAM (VPC, Aurora PostgreSQL Serverless v2 con RDS Proxy y parámetros de SSM Parameter Store), copias de los modelos adaptadas a SQLAlchemy puro (sin Flask), un entorno Alembic con la revisión inicial del esquema y un informe de las funciones SQLite que no existen en PostgreSQL.

El Skill solo escribe archivos. No se conecta a ninguna base de datos, no ejecuta Alembic, no despliega, no invoca la CLI de AWS, no migra datos y no modifica el código del monolito. Usa únicamente módulos de la biblioteca estándar de Python y no necesita credenciales de AWS para generar.

---

## Instalación

### En Kiro IDE (nivel de workspace)

Copia el directorio del Skill al directorio de Skills del workspace:

```bash
# Desde la raíz del workspace
cp -r skills/skill-02-persistence .kiro/skills/
```

O bien, si el directorio ya está en `skills/skill-02-persistence/` dentro del workspace, Kiro lo detecta automáticamente al leer `SKILL.md`.

### Verificar instalación

Abre Kiro IDE y escribe en el chat: "migrar persistencia". Kiro debe reconocer el trigger y activar el Skill.

---

## Uso desde Kiro IDE

El Skill se activa por lenguaje natural. Ejemplos de prompts que lo disparan:

```
"Migra la persistencia del monolito a Aurora PostgreSQL"
"Genera la VPC, el RDS y el RDS Proxy para mi aplicación Flask"
"Genera las migraciones de Alembic del esquema"
"Qué funciones de SQLite no funcionan en PostgreSQL en mi monolito"
```

El agente ejecuta el script, lee `sql-portability-report.json` y presenta un resumen con la red, la base de datos, los modelos adaptados y la tabla de funciones SQLite con su expresión PostgreSQL por formato.

---

## Uso desde terminal

### Prerrequisitos

1. El `migration-manifest.json` que genera el **Skill 01**
2. El monolito Flask con sus modelos en `app/models/`
3. Python 3.9 o superior (no se requieren dependencias adicionales)

### Caso básico

```bash
python skills/skill-02-persistence/scripts/generate_persistence.py \
  --manifest monolith/migration-manifest.json \
  --monolith monolith/
```

La salida queda en `serverless-output/persistence/`.

### Con opciones personalizadas

```bash
python skills/skill-02-persistence/scripts/generate_persistence.py \
  --manifest monolith/migration-manifest.json \
  --monolith monolith/ \
  --output ./mi-infra \
  --db-name mi_database \
  --vpc-cidr 10.1.0.0/16
```

| Opción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|
| `--manifest` | sí | | El archivo debe existir, ser JSON y tener las claves `metadata`, `summary`, `modules` y `lambda_layers` |
| `--monolith` | sí | | El directorio debe existir |
| `--output` | no | `serverless-output/persistence` | Se crea si no existe |
| `--db-name` | no | `taller_db` | `^[A-Za-z][A-Za-z0-9_]{0,62}$` |
| `--vpc-cidr` | no | `10.0.0.0/16` | CIDR IPv4 /16; las cuatro subredes se derivan de él |

### Códigos de salida

| Código | Condición |
|---|---|
| `0` | Generación completada |
| `1` | El manifiesto no existe, no es JSON válido o le faltan claves requeridas |
| `2` | El directorio del monolito no existe |
| `3` | Las claves foráneas de los modelos forman un ciclo entre dos o más tablas. No se escribe ningún archivo y el mensaje nombra las tablas del ciclo. Una tabla que se referencia a sí misma no es un ciclo |
| `4` | `--db-name` o `--vpc-cidr` con un valor inválido. No se escribe ningún archivo |

Si el monolito no tiene `app/models/`, el script no se detiene: avisa `Models directory not found` y genera la infraestructura con 0 modelos y una revisión inicial sin tablas.

---

## Output generado

```
serverless-output/persistence/
├── template-vpc.yaml              # VPC, subredes y grupos de seguridad
├── template-rds.yaml              # Aurora Serverless v2, RDS Proxy y secreto generado
├── template-ssm.yaml              # Parámetros de SSM con la conexión
├── DEPLOYMENT_GUIDE.md            # Guía de despliegue
├── sql-portability-report.json    # Funciones SQLite no portables
├── db-layer/                      # Modelos adaptados y módulo de conexión
│   ├── models/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── <modulo>.py            # Uno por cada archivo de modelos del monolito
│   └── connection.py
└── alembic/                       # Entorno Alembic
    ├── alembic.ini
    ├── env.py
    ├── script.py.mako
    └── versions/
        └── 0001_initial.py
```

El Skill crea exactamente estos archivos y ningún otro. Para el monolito de referencia son 16: las 12 rutas fijas del árbol y 4 módulos de modelos (`cliente`, `orden_trabajo`, `servicio` y `usuario`; `orden_trabajo.py` contiene dos clases, `OrdenTrabajo` y `DetalleOrden`). `db-layer/` es un paquete de Python con los modelos y el módulo de conexión; no es una capa de Lambda.

---

## Qué declaran las plantillas

Las tres plantillas son AWS SAM (`Transform: AWS::Serverless-2016-10-31`). El entorno, el CIDR y el nombre de la base son parámetros; no hay cuenta ni región fijas, y ningún valor secreto se escribe en los archivos.

| Plantilla | Recursos | Parámetros (todos con valor por defecto) |
|---|---|---|
| `template-vpc.yaml` | VPC, 2 subredes públicas y 2 privadas, Internet Gateway, un NAT Gateway, tablas de rutas y grupos de seguridad para las Lambdas y para la base | `EnvironmentName`, `VpcCidr` |
| `template-rds.yaml` | Aurora PostgreSQL Serverless v2 (clúster e instancia `db.serverless`), RDS Proxy con su rol, y el secreto de credenciales que genera la propia plantilla en Secrets Manager | `EnvironmentName`, `DBName` |
| `template-ssm.yaml` | Cuatro parámetros de SSM: `/<ENTORNO>/db/proxy-endpoint`, `/db/name`, `/db/secret-arn` y `/db/port` (solo referencias) | `EnvironmentName` |

- **Subredes.** Se derivan del parámetro `VpcCidr` con `!Cidr`. Con el valor por defecto (`10.0.0.0/16`) son `10.0.1.0/24` y `10.0.2.0/24` (públicas) y `10.0.11.0/24` y `10.0.12.0/24` (privadas), en las dos primeras zonas de disponibilidad de la región de despliegue.
- **Credenciales.** No hay parámetros de usuario ni de contraseña. La plantilla de RDS genera el secreto (usuario `dbadmin` y una contraseña aleatoria de 32 caracteres) y el RDS Proxy y el clúster lo leen de Secrets Manager.
- **Versión del motor.** `template-rds.yaml` fija `EngineVersion: '15.19'`. AWS retira versiones menores con el tiempo: comprueba que sigue vigente antes de cada despliegue (la guía trae el comando).
- **Exportaciones.** La VPC exporta `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG` y `-RDSSG`; el stack de RDS exporta `<ENTORNO>-DBClusterEndpoint`, `-DBProxyEndpoint`, `-DBSecretArn` y `-DBName`.

Las pruebas comprueban la estructura de las plantillas (tipos de recurso, parámetros, `Transform`, `cfn-lint` y `sam validate --lint`), no el valor de cada propiedad. Antes de desplegar, revisa el NAT Gateway, las reglas de los grupos de seguridad, la capacidad mínima y máxima de ACU, la retención de copias de seguridad y el cifrado.

---

## Informe de portabilidad SQL

El Skill detecta por AST los usos de funciones SQLite que no existen en PostgreSQL (`strftime`, `datetime`, `julianday` y SQL crudo) y los escribe en `sql-portability-report.json` con archivo, línea, función y, para `func.strftime`, la expresión PostgreSQL de cada formato. `{col}` marca la columna de la consulta, que el desarrollador sustituye.

Para el monolito de referencia hay un único uso, `func.strftime` en `app/blueprints/reportes/routes.py`, línea 149, con tres formatos:

| Formato SQLite | Expresión PostgreSQL |
|---|---|
| `%Y-%m` | `to_char({col}, 'YYYY-MM')` |
| `%Y-%m-%d` | `to_char({col}, 'YYYY-MM-DD')` |
| `%Y-%W` | `to_char({col}, 'YYYY') \|\| '-' \|\| lpad((((extract(doy from {col})::int - 1) + 7 - ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0')` |

- `%W` de SQLite numera las semanas desde el primer lunes del año. La expresión calcula esa regla de forma explícita; `to_char(..., 'WW')` e `'IW'` no coinciden con SQLite en enero.
- Un uso que el Skill no resuelve (formato no constante, código de formato no soportado, `datetime`, `julianday` o SQL crudo) queda con `resolved: false` y `manual_review: true`, con el motivo en `manual_review_reason`.
- `adaptation_warnings` lista lo que el adaptador de modelos no pudo traducir, con archivo y línea.
- El Skill solo recomienda: no reescribe las consultas del monolito. El desarrollador aplica el reemplazo, y por eso GAP-04 queda `parcial`.

---

## Esquema de la base de datos (Alembic)

`alembic/versions/0001_initial.py` crea una tabla por modelo (5 para el monolito de referencia) con sus claves primarias y foráneas, en un orden que respeta las claves foráneas, y su `downgrade` las elimina en el orden inverso. Se genera de forma estática: sin `autogenerate` y sin conectarse a ninguna base.

Alembic lo ejecuta el desarrollador, en línea, desde un equipo con acceso a la VPC de la base de datos (un bastión EC2 en la VPC, una VPN o Direct Connect, o Session Manager con reenvío de puertos), porque el RDS Proxy y el clúster están en subredes privadas. `DATABASE_URL` apunta al punto de enlace del RDS Proxy o al del clúster; la contraseña se lee del secreto de Secrets Manager (la guía muestra cómo). Desde el directorio de salida:

```bash
pip install alembic psycopg2-binary "SQLAlchemy>=2.0"

alembic -c alembic/alembic.ini upgrade head
alembic -c alembic/alembic.ini downgrade -1
```

- `upgrade head` aplica la revisión inicial y crea las tablas.
- `downgrade -1` revierte la última revisión: elimina las tablas que creó y los datos que contengan, así que haz una copia antes.
- Sin conexión, `--sql` imprime el SQL sin leer `DATABASE_URL`: `alembic -c alembic/alembic.ini upgrade head --sql` y `alembic -c alembic/alembic.ini downgrade head:base --sql`. En ese modo `downgrade -1` no funciona: Alembic exige un rango como `head:base`.

---

## Despliegue

Cada plantilla importa exportaciones de la anterior: despliega en el orden VPC, RDS, SSM y después aplica Alembic. Usa el mismo `EnvironmentName` en las tres plantillas.

### Opción 1: AWS CLI (recomendada)

```bash
cd serverless-output/persistence

export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>

# 1. VPC
aws cloudformation deploy \
  --template-file template-vpc.yaml \
  --stack-name "$ENVIRONMENT-vpc" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" VpcCidr=<CIDR_16> \
  --region "$AWS_REGION"

# 2. Aurora y RDS Proxy
aws cloudformation deploy \
  --template-file template-rds.yaml \
  --stack-name "$ENVIRONMENT-rds" \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" DBName=<NOMBRE_BD> \
  --region "$AWS_REGION"

# 3. Parámetros de SSM
aws cloudformation deploy \
  --template-file template-ssm.yaml \
  --stack-name "$ENVIRONMENT-ssm" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" \
  --region "$AWS_REGION"
```

### Opción 2: consola de AWS

1. CloudFormation → Create stack → sube `template-vpc.yaml` y espera `CREATE_COMPLETE`.
2. Sube `template-rds.yaml` con el mismo `EnvironmentName` (no pide ninguna contraseña: el stack genera el secreto) y espera `CREATE_COMPLETE`.
3. Sube `template-ssm.yaml` con el mismo `EnvironmentName`.

`DEPLOYMENT_GUIDE.md` trae los comandos completos, la validación de cada paso, el procedimiento de limpieza (los recursos generan costos mientras existen) y la comprobación de la versión del motor.

---

## Configuración de las Lambdas

Cada Lambda que use la base de datos debe tener estas variables de entorno (`db-layer/connection.py` las lee). Los valores salen de las exportaciones del stack de RDS o de los parámetros de SSM:

```yaml
Environment:
  Variables:
    DB_PROXY_ENDPOINT:
      Fn::ImportValue: !Sub '${EnvironmentName}-DBProxyEndpoint'
    DB_NAME:
      Fn::ImportValue: !Sub '${EnvironmentName}-DBName'
    DB_SECRET_ARN:
      Fn::ImportValue: !Sub '${EnvironmentName}-DBSecretArn'
    DB_PORT: '5432'
```

Las Lambdas deben desplegarse en las subredes privadas con el grupo de seguridad de las Lambdas:

```yaml
VpcConfig:
  SecurityGroupIds:
    - Fn::ImportValue: !Sub '${EnvironmentName}-LambdaSG'
  SubnetIds:
    - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
    - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
```

El RDS Proxy se crea con `IAMAuth: DISABLED`: las credenciales llegan por Secrets Manager y la política de IAM no concede `rds-db:connect`. El permiso de lectura se limita al ARN del secreto; las acciones de interfaces de red no admiten permisos a nivel de recurso y conservan `Resource: '*'`:

```yaml
Policies:
  - Statement:
      - Effect: Allow
        Action:
          - secretsmanager:GetSecretValue
        Resource:
          Fn::ImportValue: !Sub '${EnvironmentName}-DBSecretArn'
      - Effect: Allow
        Action:
          - ec2:CreateNetworkInterface
          - ec2:DescribeNetworkInterfaces
          - ec2:DeleteNetworkInterface
        Resource: '*'
```

`db-layer/` no incluye sus dependencias (`SQLAlchemy`, `psycopg2-binary` y `boto3`): el desarrollador decide cómo empaquetarlo y las aporta.

---

## Costos

No hay cifras de costo en este documento: los precios dependen de la región y del uso. Los recursos que más pesan son:

- **RDS Proxy:** se factura por ACU-hora, con un mínimo de 10 minutos. Según fuentes secundarias equivale a un mínimo de 8 ACU; confirma el dato en la [página oficial de precios de RDS Proxy](https://aws.amazon.com/rds/proxy/pricing/).
- **NAT Gateway:** se factura por hora y por GB procesado.
- **Aurora Serverless v2:** se factura por ACU-hora según la capacidad que use la instancia.
- **Almacenamiento y copias de seguridad:** por GB-mes.

Consulta también las páginas oficiales de precios de [Aurora](https://aws.amazon.com/rds/aurora/pricing/) y de [NAT Gateway](https://aws.amazon.com/vpc/pricing/), y la calculadora de precios de AWS, antes de desplegar.

---

## Testing

Las pruebas del Skill están en `skills/skill-02-persistence/scripts/tests/` (`test_s02_*.py` y `test_sqlite_detection.py`) y comprueban, entre otras cosas, las plantillas con `cfn-lint` y `sam validate --lint`, la importación de los modelos adaptados sin Flask, la revisión inicial de Alembic y el informe de portabilidad.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -m skill02
```

Las pruebas marcadas `postgres` ejecutan la revisión de Alembic, la ida y vuelta de filas y las expresiones de `strftime` contra una base PostgreSQL real: usan un contenedor Docker desechable con una imagen de versión fija o un servicio PostgreSQL de la integración continua. Sin un motor de Docker en ejecución ni ese servicio, se omiten con el motivo explícito. El generador nunca se conecta a esa base.

`db-layer/connection.py` es una referencia: ninguna prueba lo ejecuta contra una base ni contra Secrets Manager.

---

## Limitaciones

- **No se conecta a ninguna base de datos ni ejecuta Alembic.** La generación solo escribe archivos. `alembic upgrade head` y `alembic downgrade -1` los ejecuta el desarrollador, en línea, desde un equipo con acceso a la VPC.
- **No migra datos.** Genera el esquema y recomienda el procedimiento manual de datos de la guía (volcado de SQLite y ETL); no lee la base SQLite ni copia filas.
- **No genera Redis ni ElastiCache.** El estado en memoria del monolito no tiene equivalente generado. GAP-06 (VPC y cold start de ElastiCache) y GAP-07 (infraestructura stateful: RDS y Redis) quedan `parcial`.
- **No reescribe las consultas del monolito.** Solo informa del reemplazo; GAP-04 (SQL `strftime` de SQLite a PostgreSQL) queda `parcial`.
- **La revisión inicial no cubre todo el esquema posible.** No incluye `__table_args__` (restricciones o índices compuestos), columnas heredadas de clases mixin ni las opciones `ondelete` y `onupdate` de `ForeignKey`. Tampoco trata los tipos `Enum` nativos de PostgreSQL: una columna `db.Enum(...)` se emite como `sa.Enum(...)`, que en PostgreSQL crea un tipo propio, y `downgrade()` solo elimina tablas, de modo que el tipo puede quedar en la base al revertir. Revisa la revisión generada antes de aplicarla.
- **La adaptación de modelos no traduce todo.** Lo que no pudo traducir se deja tal cual y se lista en `adaptation_warnings`.
- **Solo analiza `app/models/`.** Los modelos fuera de ese directorio no se detectan, y el Skill no gestiona varias bases de datos.
- **Una sola instancia de Aurora, sin rotación de credenciales.** La plantilla crea una instancia, sin réplica de lectura, y el secreto no tiene `RotationSchedule`. El pool de conexiones del RDS Proxy usa los valores por defecto del servicio. La alta disponibilidad de la instancia, la rotación y el ajuste del pool los agrega el desarrollador. GAP-12 (gestión de secretos) queda `parcial`.
- **No hay un despliegue verificado.** Las plantillas se validan con `cfn-lint` y `sam validate --lint`; este Skill no las despliega.

---

## Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: los modelos se leen de `app/models/` como clases `db.Model` de Flask-SQLAlchemy.
- Solo AWS: las plantillas usan Aurora PostgreSQL, RDS Proxy, Secrets Manager y SSM, y el Skill no considera otros proveedores. Migrar a otro proveedor exige rediseñar esta arquitectura.
- Sin refactorizar la lógica de negocio: el Skill recomienda el reemplazo de las funciones SQLite y no modifica ni reescribe el código del monolito (la copia adaptada de los modelos se escribe en la salida, no en el monolito).
- Sin migrar datos de producción: el Skill genera el esquema, no se conecta a ninguna base de datos y no copia filas.

---

## Integración con el pipeline de Skills

### Consume desde el Skill 01

- `migration-manifest.json`: el script valida que tenga las claves `metadata`, `summary`, `modules` y `lambda_layers` y muestra `metadata.total_endpoints`. Los modelos y las funciones SQLite se leen del código del monolito, no del manifiesto.

### Exporta para los demás Skills y para el desarrollador

- Exportaciones de CloudFormation de los stacks de VPC y de RDS (ver «Qué declaran las plantillas»).
- Parámetros de SSM `/<ENTORNO>/db/proxy-endpoint`, `/db/name`, `/db/secret-arn` y `/db/port`.

Este Skill no genera funciones Lambda ni API Gateway: eso corresponde al Skill 03.

### Brechas de la Matriz de Brechas que aborda

| Brecha | Aporte del Skill | Estado máximo |
|---|---|---|
| GAP-04: SQL `strftime` de SQLite a PostgreSQL | Informe de portabilidad con la expresión por formato | `parcial` |
| GAP-05: migraciones de base de datos | Entorno Alembic con la revisión inicial | `cerrada` |
| GAP-06: VPC y cold start de ElastiCache | Plantilla de la VPC (no genera ElastiCache) | `parcial` |
| GAP-07: infraestructura stateful (RDS, Redis) | Aurora y RDS Proxy (no genera Redis) | `parcial` |
| GAP-12: gestión de secretos | Secreto generado por la plantilla y parámetros de SSM con referencias | `parcial` |

---

## Troubleshooting

### El generador termina con código 3 o 4

**Código 3:** las claves foráneas de los modelos forman un ciclo; rómpelo en los modelos (por ejemplo, agrega una de las claves foráneas en una migración posterior). **Código 4:** `--db-name` o `--vpc-cidr` no cumplen el formato (ver la tabla de opciones).

### Error al crear el clúster: la versión del motor no existe

AWS retiró la versión menor de `EngineVersion`. Lista las versiones vigentes con `aws rds describe-db-engine-versions --engine aurora-postgresql --region "$AWS_REGION"`, elige una 15.x y cámbiala en `template-rds.yaml`.

### Conflicto de CIDR

El CIDR de la VPC colisiona con otra VPC. Vuelve a generar con otro rango /16 (por ejemplo `--vpc-cidr 10.1.0.0/16`) o cambia el parámetro `VpcCidr` al desplegar.

### Lambda timeout al conectar a RDS

La Lambda no está en las subredes privadas de la VPC, su grupo de seguridad no permite el tráfico saliente al puerto 5432 o el de la base no permite el entrante desde el de las Lambdas. Verifica `VpcConfig.SubnetIds`, `LambdaSG` y `RDSSG`.

### Alembic no conecta (timeout)

El equipo desde el que ejecutas Alembic no tiene acceso a la VPC de la base, o el grupo de seguridad de la base no admite su tráfico en el puerto 5432. Ejecútalo desde un bastión, una VPN o una sesión de Session Manager dentro de la VPC.

### "too many connections"

Las Lambdas abren conexiones sin cerrarlas. Conéctate por el RDS Proxy (`DBProxyEndpoint`), cierra las conexiones en bloques `finally` y no abras conexiones fuera del handler sin necesidad.

---

## Referencias

- [AWS RDS Aurora Serverless v2](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-serverless-v2.html)
- [AWS RDS Proxy](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy.html)
- [Lambda VPC Configuration](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc.html)
- [Alembic](https://alembic.sqlalchemy.org/en/latest/)
- [PostgreSQL vs SQLite](https://www.postgresql.org/docs/current/index.html)

---

## Checklist de validación

Antes de pasar al Skill 03, verifica:

- [ ] El generador terminó con código `0` y `adaptation_warnings` está revisado
- [ ] Los usos de `sql-portability-report.json` están aplicados o marcados para revisión manual en tus consultas
- [ ] `EngineVersion` sigue vigente y las plantillas están revisadas (NAT Gateway, ACU, copias de seguridad, cifrado)
- [ ] Stacks `<ENTORNO>-vpc`, `<ENTORNO>-rds` y `<ENTORNO>-ssm` desplegados (`CREATE_COMPLETE`)
- [ ] `alembic upgrade head` aplicado desde un equipo con acceso a la VPC
- [ ] Conexión comprobada desde una Lambda o desde un equipo con acceso a la VPC

---

**Siguiente Skill:** [Skill 03 — Orquestador Strangler Fig](../skill-03-strangler/)

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa (AWS Solutions Architecture)  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software
