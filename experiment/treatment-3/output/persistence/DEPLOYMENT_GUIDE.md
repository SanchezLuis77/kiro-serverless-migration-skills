# Deployment Guide — Skill 02: Migrador de Persistencia

Fecha de generación: 2026-12-22T15:11:06+00:00  
**Base de datos:** taller_db  
**VPC CIDR:** 10.0.0.0/16  
**Skill Version:** 1.1.0

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.
>
> NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.

---

## 📋 Resumen

Este directorio contiene la infraestructura de persistencia serverless para tu aplicación Flask migrada:

- **VPC** (`template-vpc.yaml`): subnets públicas y privadas, NAT Gateway y security groups
- **Aurora Serverless v2** (PostgreSQL 15) y **RDS Proxy** (`template-rds.yaml`): connection pooling desde Lambdas
- **Secrets Manager**: el stack de RDS genera el secreto con las credenciales; ninguna contraseña se escribe en archivos ni se pasa como parámetro
- **Parámetros de SSM Parameter Store** (`template-ssm.yaml`): punto de enlace del RDS Proxy, nombre de la base, ARN del secreto y puerto (solo referencias)
- **Entorno Alembic** (`alembic/`): revisión inicial que crea las tablas de los modelos
- **Modelos adaptados** (`db-layer/`): copias de los modelos en SQLAlchemy puro (sin Flask) y `connection.py`
- **Informe de portabilidad SQL** (`sql-portability-report.json`)

**Modelos migrados:** 5  
**Patrones SQLite detectados:** 1

El Skill solo genera archivos: no abre conexiones, no ejecuta Alembic, no despliega nada y no mueve datos.

---

## 🚀 Pasos de Despliegue

El orden importa: cada plantilla importa exportaciones de la anterior. Despliega en este orden y elimina en el inverso (ver «Limpieza»).

| Paso | Plantilla | Parámetros (todos con valor por defecto) | Exporta o crea |
|------|-----------|------------------------------------------|----------------|
| 1 | `template-vpc.yaml` | `EnvironmentName`, `VpcCidr` | `<ENTORNO>-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG`, `-RDSSG` |
| 2 | `template-rds.yaml` | `EnvironmentName`, `DBName` | `<ENTORNO>-DBClusterEndpoint`, `-DBProxyEndpoint`, `-DBSecretArn`, `-DBName` |
| 3 | `template-ssm.yaml` | `EnvironmentName` | parámetros `/<ENTORNO>/db/proxy-endpoint`, `/db/name`, `/db/secret-arn` y `/db/port` |
| 4 | `alembic/` | `DATABASE_URL` (variable de entorno) | tablas de los modelos (ver «Esquema de la base de datos») |

### Antes de empezar

Los comandos usan sintaxis bash. Define la región y el nombre del entorno una sola vez; usa el mismo `EnvironmentName` en las tres plantillas y en las de los demás Skills:

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
```

Necesitas credenciales de AWS con permiso para crear los recursos de las tres plantillas (EC2 y VPC, RDS, Secrets Manager, IAM y SSM). En PowerShell, reemplaza `\` por el acento grave y `$VAR` por `$env:VAR`.

### Paso 1: Desplegar la VPC (primero)

```bash
aws cloudformation deploy \
  --template-file template-vpc.yaml \
  --stack-name "$ENVIRONMENT-vpc" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" VpcCidr=10.0.0.0/16 \
  --region "$AWS_REGION"
```

`VpcCidr` debe ser un CIDR /16: las cuatro subnets se derivan de él.

**Tiempo estimado:** 3-5 minutos

**Validar:** el stack debe quedar en `CREATE_COMPLETE`:
```bash
aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-vpc" \
  --query "Stacks[0].StackStatus" \
  --output text \
  --region "$AWS_REGION"
```

### Paso 2: Desplegar Aurora y el RDS Proxy (después de la VPC)

El stack **genera** el secreto de credenciales en Secrets Manager (usuario `dbadmin` y una contraseña aleatoria de 32 caracteres). No hay parámetros de usuario ni de contraseña: no escribas ninguna contraseña en la línea de comandos.

```bash
aws cloudformation deploy \
  --template-file template-rds.yaml \
  --stack-name "$ENVIRONMENT-rds" \
  --capabilities CAPABILITY_IAM \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" DBName=taller_db \
  --region "$AWS_REGION"
```

**Tiempo estimado:** 10-15 minutos

**Versión del motor:** `template-rds.yaml` fija `EngineVersion: '15.19'` (Aurora PostgreSQL 15). AWS retira versiones menores con el tiempo: antes de desplegar, comprueba que sigue vigente. Si el comando no devuelve nada, elige una versión 15.x de la lista y cámbiala en la plantilla:
```bash
aws rds describe-db-engine-versions \
  --engine aurora-postgresql \
  --engine-version 15.19 \
  --query "DBEngineVersions[].EngineVersion" \
  --region "$AWS_REGION"

aws rds describe-db-engine-versions \
  --engine aurora-postgresql \
  --query "DBEngineVersions[?starts_with(EngineVersion, '15.')].EngineVersion" \
  --region "$AWS_REGION"
```

**Validar:** el stack debe quedar en `CREATE_COMPLETE`:
```bash
aws cloudformation describe-stacks \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].StackStatus" \
  --output text \
  --region "$AWS_REGION"
```

### Paso 3: Desplegar los parámetros de SSM (después de RDS)

`template-ssm.yaml` importa las exportaciones del stack de RDS y crea cuatro parámetros: solo referencias (punto de enlace, nombre de la base, ARN del secreto y puerto), nunca la contraseña.

```bash
aws cloudformation deploy \
  --template-file template-ssm.yaml \
  --stack-name "$ENVIRONMENT-ssm" \
  --parameter-overrides EnvironmentName="$ENVIRONMENT" \
  --region "$AWS_REGION"
```

**Validar:** los cuatro parámetros existen:
```bash
aws ssm get-parameters-by-path \
  --path "/$ENVIRONMENT/db" \
  --query "Parameters[].Name" \
  --output text \
  --region "$AWS_REGION"
```

### Paso 4: Obtener los puntos de enlace

```bash
# RDS Proxy Endpoint (USAR ESTE en Lambdas)
export DB_PROXY_ENDPOINT=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].Outputs[?OutputKey=='DBProxyEndpoint'].OutputValue" \
  --output text)

# ARN del secreto con las credenciales
export DB_SECRET_ARN=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].Outputs[?OutputKey=='DBSecretArn'].OutputValue" \
  --output text)

# Aurora Cluster Endpoint (conexión directa, no recomendada desde Lambda)
export DB_CLUSTER_ENDPOINT=$(aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name "$ENVIRONMENT-rds" \
  --query "Stacks[0].Outputs[?OutputKey=='DBClusterEndpoint'].OutputValue" \
  --output text)
```

El siguiente paso del orden de despliegue, crear las tablas con Alembic, se describe en el capítulo «Esquema de la base de datos».

---

## 🗄️ Esquema de la base de datos (Alembic)

El directorio `alembic/` contiene la revisión inicial (`versions/0001_initial.py`), que crea las tablas de los modelos con sus claves primarias y foráneas, y su reversión. Solo crea y elimina tablas: no copia datos.

**Desde dónde se ejecuta.** El RDS Proxy y el clúster están en subnets privadas de la VPC y no son accesibles desde Internet. Ejecuta Alembic desde un equipo con acceso a la VPC de la base de datos: una instancia EC2 en la VPC (bastión), una conexión VPN o Direct Connect, o una sesión de AWS Systems Manager Session Manager con reenvío de puertos. El Skill no crea el bastión ni la VPN. Ese equipo debe poder llegar al puerto 5432: el security group de la base (`<ENTORNO>-RDSSG`) solo admite el tráfico del security group de las Lambdas (`<ENTORNO>-LambdaSG`), de modo que asigna ese grupo al bastión o añade una regla de entrada propia.

En ese equipo, instala las dependencias y define `DATABASE_URL`, que apunta al punto de enlace del RDS Proxy (o al del clúster, `$DB_CLUSTER_ENDPOINT`). La contraseña la genera el stack de RDS: léela de Secrets Manager (requiere `jq` y el permiso `secretsmanager:GetSecretValue` sobre el secreto) y no la escribas en el historial del terminal:

```bash
pip install alembic psycopg2-binary "SQLAlchemy>=2.0"

DB_SECRET=$(aws secretsmanager get-secret-value \
  --region "$AWS_REGION" \
  --secret-id "$DB_SECRET_ARN" \
  --query SecretString \
  --output text)
export DATABASE_URL="postgresql://$(echo "$DB_SECRET" | jq -r .username):$(echo "$DB_SECRET" | jq -r .password)@$DB_PROXY_ENDPOINT:5432/taller_db?sslmode=require"
```

Si abres una terminal nueva, repite el Paso 4 para recuperar `$DB_PROXY_ENDPOINT` y `$DB_SECRET_ARN`. El RDS Proxy exige TLS (`sslmode=require`).

**Aplicar la revisión inicial** (desde el directorio de esta guía):

```bash
alembic -c alembic/alembic.ini upgrade head
```

**Revertir la última revisión**, en línea (elimina las tablas que creó y los datos que contengan: haz una copia antes):

```bash
alembic -c alembic/alembic.ini downgrade -1
```

**Vista previa del SQL, sin conexión.** Con `--sql` Alembic imprime el SQL sin conectarse a ninguna base y sin leer `DATABASE_URL`, así que se puede ejecutar en cualquier equipo. En este modo `downgrade` exige un rango (`head:base`); `-1` solo funciona en línea.

Vista previa del SQL de la creación del esquema (sin conexión):

```bash
alembic -c alembic/alembic.ini upgrade head --sql
```

Vista previa del SQL de la reversión completa (sin conexión):

```bash
alembic -c alembic/alembic.ini downgrade head:base --sql
```

---

## 🔧 Configuración de Lambdas

### Variables de entorno requeridas

Cada Lambda que acceda a la base de datos debe tener estas variables (`db-layer/connection.py` las lee). Los valores salen de las exportaciones del stack de RDS; los mismos valores están en los parámetros de SSM del Paso 3:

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

### VPC Configuration

Las Lambdas DEBEN desplegarse en las subnets privadas de la VPC:

```yaml
VpcConfig:
  SecurityGroupIds:
    - Fn::ImportValue: !Sub '${EnvironmentName}-LambdaSG'
  SubnetIds:
    - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
    - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
```

### IAM Policy requerida

El RDS Proxy se crea con `IAMAuth: DISABLED`: las credenciales llegan por Secrets Manager y la política no concede `rds-db:connect`. El permiso de lectura se limita al ARN del secreto; las acciones de interfaces de red no admiten permisos a nivel de recurso, por eso conservan `Resource: '*'`.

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

---

## 💾 Migración de Datos

**El Skill no mueve datos de producción.** Genera el esquema (Alembic) y el informe de portabilidad, pero no lee tu base SQLite ni copia filas a Aurora. Los procedimientos siguientes son una recomendación manual para el desarrollador: los ejecutas tú, con tus propias herramientas y bajo tu responsabilidad.

### Opción A: Export/Import manual (recomendada para datos de desarrollo)

1. **Exportar datos de SQLite:**
```bash
sqlite3 <RUTA_A_TU_BASE_SQLITE> .dump > dump.sql
```

2. **Editar dump.sql:** reemplazar la sintaxis SQLite por PostgreSQL. Crea primero las tablas con Alembic (capítulo anterior) y deja en `dump.sql` solo los `INSERT`.

3. **Importar a Aurora**, desde un equipo con acceso a la VPC y con `DATABASE_URL` definida como en el capítulo anterior:
```bash
psql "$DATABASE_URL" -f dump.sql
```

### Opción B: ETL programático (recomendada para producción)

Crear un script Python que:
1. Lee de SQLite con SQLAlchemy
2. Escribe en PostgreSQL con SQLAlchemy (puedes usar los modelos de `db-layer/models/`)
3. Maneja conversiones de tipos y funciones

---

## 🧪 Testing de Conexión

### Test desde un equipo con acceso a la VPC

```python
import json
import boto3
import psycopg2

def get_db_credentials():
    secrets_client = boto3.client('secretsmanager')
    secret_arn = "<DBSecretArn>"
    response = secrets_client.get_secret_value(SecretId=secret_arn)
    return json.loads(response['SecretString'])

def test_connection():
    creds = get_db_credentials()
    conn = psycopg2.connect(
        host="<DBProxyEndpoint>",
        port=5432,
        database="taller_db",
        user=creds['username'],
        password=creds['password'],
        sslmode="require"
    )
    cur = conn.cursor()
    cur.execute("SELECT version();")
    print(cur.fetchone())
    conn.close()

if __name__ == "__main__":
    test_connection()
```

---

## 💰 Estimación de Costos

Precios de lista aproximados, en dólares de EE. UU. Varían por región: verifica los de la tuya antes de desplegar.

### Costos fijos mensuales
- **NAT Gateway:** ~$0.045/hora × 730 horas = **~$33/mes**
- **NAT Gateway data:** ~$0.045/GB procesado

### Costos variables (pago por uso)
- **RDS Proxy:** sobre Aurora Serverless v2 se factura por ACU-hora consumida por la base, en incrementos de 1 segundo y con un mínimo de facturación de 10 minutos tras crear, iniciar o modificar el proxy. Según fuentes secundarias, el proxy se factura como mínimo por 8 ACU. No se da una cifra mensual: confirma la tarifa y ese mínimo en la [página oficial de precios de RDS Proxy](https://aws.amazon.com/rds/proxy/pricing/) y en la calculadora de precios de AWS antes de desplegar. Como esta guía crea un entorno de prueba, elimina la infraestructura al terminar (capítulo «Limpieza»).
- **Aurora Serverless v2:** ~$0.12/ACU-hora (0.5-2 ACU configurados)
  - Mínimo (~0.5 ACU 24/7): ~$44/mes
  - Promedio (~1 ACU): ~$88/mes
  - Pico (~2 ACU): ~$175/mes
- **Storage:** $0.10/GB-mes
- **Backup storage:** $0.021/GB-mes

**Total estimado:** no se da una cifra. Depende de la región, del consumo de ACU de la base y de la facturación del RDS Proxy descrita arriba; calcúlalo con la calculadora de precios de AWS.

---

## 🧹 Limpieza

Los recursos de esta guía generan costos mientras existen (NAT Gateway, Aurora, RDS Proxy). Para eliminarlos, borra los stacks en el orden inverso al de despliegue; cada stack debe terminar antes de borrar el siguiente. El stack de RDS elimina también el secreto de credenciales. Si Secrets Manager lo deja programado para eliminación (ventana de recuperación) y vuelves a desplegar con el mismo `EnvironmentName`, la creación puede fallar porque el nombre `<ENTORNO>-rds-secret` sigue reservado: elimina el secreto de inmediato con `aws secretsmanager delete-secret --secret-id "$ENVIRONMENT-rds-secret" --force-delete-without-recovery --region "$AWS_REGION"` o usa otro `EnvironmentName`.

```bash
aws cloudformation delete-stack --stack-name "$ENVIRONMENT-ssm" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-ssm" --region "$AWS_REGION"

aws cloudformation delete-stack --stack-name "$ENVIRONMENT-rds" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-rds" --region "$AWS_REGION"

aws cloudformation delete-stack --stack-name "$ENVIRONMENT-vpc" --region "$AWS_REGION"
aws cloudformation wait stack-delete-complete --stack-name "$ENVIRONMENT-vpc" --region "$AWS_REGION"
```

---

## 🛠️ Troubleshooting

### Lambda no puede conectar a RDS

**Síntomas:** `Timeout` o `Connection refused`

**Causas comunes:**
1. Lambda no está en subnets privadas de la VPC
2. Security group de Lambda no tiene egress en puerto 5432
3. Security group de RDS no permite ingress desde SG de Lambda

**Solución:**
```bash
# Verificar configuración VPC de Lambda
aws lambda get-function-configuration --function-name <nombre> --query VpcConfig

# Verificar security groups
aws ec2 describe-security-groups --group-ids <LambdaSG>
aws ec2 describe-security-groups --group-ids <RDSSG>
```

### Alembic no conecta (timeout)

**Causa:** el equipo desde el que ejecutas Alembic no tiene acceso a la VPC de la base de datos, o el security group de la base no admite su tráfico en el puerto 5432.

**Solución:** ejecuta Alembic desde un bastión, una VPN o una sesión de Session Manager dentro de la VPC (capítulo «Esquema de la base de datos») y comprueba la regla de entrada del security group de la base.

### Error "too many connections"

**Causa:** Lambdas están abriendo conexiones sin cerrarlas

**Solución:**
- Usa RDS Proxy (ya configurado)
- Asegúrate de cerrar conexiones en finally blocks
- Configura `max_overflow=0` en SQLAlchemy Engine

### Cold start alto (>3 segundos)

**Causa:** Lambda cargando dependencias + estableciendo conexión DB

**Solución:**
- Usa Provisioned Concurrency (costo adicional)
- Mantén conexiones DB warm con keepalive queries
- Considera connection pooling en la Lambda (no en el handler)

---

## ⚠️ Patrones SQLite Detectados


Los siguientes usos de funciones SQLite NO son compatibles con PostgreSQL:

| Archivo | Línea | Función SQLite | Reemplazo PostgreSQL |
|---------|-------|----------------|----------------------|
| `app/blueprints/reportes/routes.py` | 149 | `strftime()` | `to_char()` |

**Nota:** los códigos de formato también cambian. `strftime('%Y-%m', col)` equivale a `to_char(col, 'YYYY-MM')`.

**Acción requerida:** reescribe estas consultas antes de conectar la aplicación a Aurora PostgreSQL. El Skill solo las reporta; no modifica el código de la aplicación.


---

## 📚 Referencias

- [Aurora Serverless v2 Pricing](https://aws.amazon.com/rds/aurora/pricing/)
- [RDS Proxy Best Practices](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-planning.html)
- [Lambda VPC Configuration](https://docs.aws.amazon.com/lambda/latest/dg/configuration-vpc.html)
- [PostgreSQL vs SQLite Functions](https://www.postgresql.org/docs/current/functions.html)

---

**Generado por:** Skill 02 — Migrador de Persistencia  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali
