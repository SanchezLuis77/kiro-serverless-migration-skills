# Reproducir la evaluación (MET-1, MET-2 y MET-3)

Este documento dice qué debe estar listo antes de medir y reserva una sección para los comandos exactos de cada métrica. Las precondiciones valen para las tres métricas. Los comandos de cada métrica se escriben cuando existe su medidor: la sección de MET-1 está completa y las de MET-2 y MET-3 siguen vacías hasta su tarea (ver "Comandos exactos de cada métrica").

Cláusula del anteproyecto: OE4 (evaluación reproducible) y sec. 1.2 (resultados reproducibles). Requisitos del spec `skills-anteproyecto-compliance`: R20.19, R22.3 y R27.2.

Todos los comandos se ejecutan desde la raíz del repositorio clonado, en PowerShell 5 (Windows).

## Estado de referencia (2026-12-13)

Versiones con las que se comprobaron estos pasos. Si usas otras, anótalas junto al resultado de la medición.

| Herramienta | Versión de referencia | Comprobación |
|-------------|-----------------------|--------------|
| Python | 3.11.9 | `python --version` |
| Docker (CLI) | 29.1.3 | `docker --version` |
| SAM CLI | 1.175.0 | `sam --version` |
| AWS CLI | 2.43.7 (versión 2) | `aws --version` |

## Precondiciones comunes

### 1. Python 3.11 y dependencias de desarrollo

```powershell
python --version
python -m pip install -r requirements-dev.txt
```

`python --version` debe mostrar 3.11. `requirements-dev.txt` instala `pytest`, `hypothesis`, `cfn-lint`, `SQLAlchemy`, `psycopg2-binary` y las demás bibliotecas que usan las pruebas. Los scripts de los Skills no necesitan nada de eso: usan solo la biblioteca estándar.

### 2. PowerShell 5: borrar las variables de codificación

```powershell
Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue
```

Ejecútalo en cada ventana nueva de PowerShell antes de lanzar `pytest` o cualquier script de medición. La suite debe correr sin definir `PYTHONIOENCODING`, `PYTHONUTF8` ni `JWT_SECRET_KEY` (R26.1); si tienes definida `JWT_SECRET_KEY`, bórrala también.

### 3. Docker Desktop (precondición de MET-1, R20.19, y de MET-3, R22.3)

Precondición: iniciar Docker Desktop y comprobar `docker ps` sin error.

```powershell
docker ps
docker version --format "{{.Server.Version}}"
```

Tener instalado el CLI de Docker no basta. El CLI 29.1.3 estaba instalado en el equipo de desarrollo, pero el motor no estaba corriendo el 2026-12-03 ni el 2026-12-11, y `docker ps` fallaba con este mensaje:

```text
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine
```

Si `docker ps` falla de ese modo, abre Docker Desktop, espera a que indique que el motor está en ejecución y repite `docker ps`.

Qué pasa si no se cumple:

- Las pruebas marcadas `postgres` se omiten con un motivo que nombra la causa y la acción, y el resumen de `pytest` cuenta cuántas se omitieron.
- MET-1 se informa como "no medido". No se estima.
- Con `CI_REQUIRE_POSTGRES=1`, la falta de PostgreSQL es un fallo y no una omisión.

Las pruebas con PostgreSQL usan la imagen fijada `postgres:15.4` (constante `POSTGRES_IMAGE` en `skills/_test_support/postgres.py`). La primera ejecución la descarga y tarda más.

### 4. SAM CLI (precondición de MET-3, R22.3)

Instala SAM CLI con el instalador oficial de AWS para Windows y comprueba la versión:

```powershell
sam --version
```

El instalador deja el ejecutable en `C:\Program Files\Amazon\AWSSAMCLI\bin\`. Si `sam` no aparece en el `PATH` tras instalarlo, Kiro sigue usando el `PATH` con el que arrancó:

1. Cierra Kiro por completo, no solo la ventana.
2. Confirma que no queden procesos: `Get-Process Kiro -ErrorAction SilentlyContinue` no debe listar nada.
3. Vuelve a abrir Kiro y repite `sam --version`.

Sin SAM CLI, `sam validate --lint` queda "no ejecutado" y MET-3 no puede medirse.

### 5. AWS CLI v2 y cuenta activa (precondición de MET-3, R22.3)

```powershell
aws --version
aws sts get-caller-identity
aws configure list
```

- `aws --version` debe empezar por `aws-cli/2`.
- El campo `Account` de `aws sts get-caller-identity` debe ser la cuenta registrada en `experiment/DEPLOY_AUTHORIZATION.md`, y la región efectiva que muestra `aws configure list` debe ser `us-east-1`, la que ese documento registra. Si difieren, no sigas: el Medidor termina sin crear ningún recurso (R22.5).
- `experiment/DEPLOY_AUTHORIZATION.md` se crea en la tarea 25.1. Mientras no exista una autorización vigente, MET-3 se informa como "no medida" y no se crea ni se modifica nada en AWS (R22.2).
- Este documento no registra el identificador de la cuenta ni el nombre del usuario IAM. No copies la salida de `aws sts get-caller-identity` a archivos del repositorio: el campo `Arn` incluye el nombre del usuario IAM.

## Comandos exactos de cada métrica

Cada sección se completa en la tarea indicada, con comandos ejecutables desde un clon limpio (R27.2); las que aún dicen "Vacío" esperan a su medidor.

### MET-1: cobertura funcional

Precondiciones: las 1 a 3 de arriba (Python con `requirements-dev.txt`, PowerShell sin variables de codificación y Docker Desktop iniciado, con `docker ps` sin error). MET-1 no usa recursos de AWS ni credenciales (R20.8). PostgreSQL_Prueba es la imagen fijada `postgres:15.4`; el Medidor levanta un contenedor desechable (o usa `POSTGRES_TEST_URL` si está definida) y lo elimina al terminar.

```powershell
docker ps
python -m pytest experiment/scripts/tests -q -rs
python experiment/scripts/measure_functional_coverage.py --treatment baseline --t3-output experiment/treatment-3/output
python experiment/scripts/measure_functional_coverage.py --treatment t3 --handlers-root monolith/serverless_taller --t3-output experiment/treatment-3/output --provenance experiment/treatment-3/provenance.json
python experiment/scripts/functional_figures.py
python -m pytest experiment/scripts/tests/test_met1_rule_frozen.py -q
```

- `--t3-output` es la carpeta de la salida de T3 (`experiment/treatment-3/output`), que contiene la carpeta `alembic/` del Skill 02 (`alembic.ini`, `env.py` y `versions/0001_initial.py`). Debe haber exactamente una; el Medidor la copia sin editarla y aplica `upgrade head` en cada base con esquema. El Baseline usa la misma revisión en su Entorno_Común (control).
- `--handlers-root` es la carpeta con `functions/` y `shared/` de cada tratamiento. La sesión de T3 no produjo ningún handler (lo declara el informe de Kiro y lo confirma `provenance.json`), así que T3 se mide con los handlers del Baseline (`monolith/serverless_taller/`), los mismos que el propio Baseline: los dos tratamientos se diferencian solo por el esquema y los datos de cada Entorno.
- Cada tratamiento se mide en dos Entornos (`entregado` y `comun`) y dos Variantes (`as_delivered` y `with_declared_corrections`): cuatro ejecuciones en `experiment/results/functional-coverage-<tratamiento>.json`. `functional_figures.py` escribe `functional-coverage-summary.json` con las ocho cifras y no hace mediciones nuevas. Cada tratamiento tarda unos dos minutos; la primera vez, más, por la descarga de la imagen.
- Los casos (`experiment/functional-cases/cases.json`), los datos de partida (`functional-seed.json`) y el resultado esperado (`expected.json`) están versionados. `expected.json` sale de ejecutar el Monolito_Referencia con `python experiment/scripts/derive_expected_cases.py`; la prueba `test_functional_cases.py` comprueba que volver a derivarlo da el mismo archivo.
- Si el motor de Docker no responde, el Medidor escribe `no medido` en las cuatro ejecuciones, con el motivo, y no estima nada. Inicia Docker Desktop y repite.
- La regla de medición está fijada en `experiment/EXPERIMENT_DESIGN.md` (sección "Regla de medición de MET-1 fijada antes de medir"). No se editan handlers, esquema ni casos para mejorar una cifra (R20.15): el número que sale se informa tal cual, incluso un Baseline en 0.

### MET-2: esfuerzo residual

Precondiciones: las 1 y 2 de arriba. MET-2 no usa AWS. Las pruebas verificadoras marcadas `postgres` necesitan Docker Desktop iniciado (precondición 3); con el motor apagado se omiten y el Medidor no confirma las brechas `cerrada` que dependen de ellas.

```powershell
$tests = (python -c "import json; d=json.load(open('experiment/treatment-3/output/validation/gap-coverage.json', encoding='utf-8')); print(' '.join(sorted({t for g in d['gaps'] for t in g['verifying_tests']})))") -split ' '
python -m pytest $tests -q --junitxml=experiment/results/t3-verifying-tests.xml
python experiment/scripts/measure_residual_effort.py
python -m pytest experiment/scripts/tests/test_measure_residual_effort.py experiment/scripts/tests/test_rubric_frozen.py -q
```

- `experiment/treatment-3/output/validation/gap-coverage.json` es la salida del Skill 05 en la sesión de T3. `build_provenance.py` comprueba que coincide con la que produce el Skill 05 sobre el mismo manifiesto (`experiment/treatment-3/provenance.json`). Para regenerarla sin tocar la salida archivada, ejecuta el Skill 05 sobre una copia: `python skills/skill-05-validator/scripts/validate_infrastructure.py --manifest <copia>/migration-manifest.json --generate all`.
- El Medidor confirma `cerrada` solo si todas las pruebas verificadoras de la brecha pasaron (ninguna con fallo, error u omisión) y el artefacto no es código reutilizado del Baseline; si no, la baja a `parcial` y cita la prueba. Escribe `experiment/results/residual-effort.json` con la Cifra_Principal, las dos Cotas, la reducción de cada una y el hash y el commit de la Rúbrica (`experiment/rubric.json`, fijada en el commit B, sin cambios desde entonces).
- El umbral (reducción de al menos 60 %, es decir, 14,7 días-persona o menos) se evalúa solo sobre la Cifra_Principal. Si solo la Cota optimista lo alcanza, el resultado lo declara y no lo marca cumplido. No se edita la Rúbrica ni los estados para mejorar la cifra.

### MET-3: desplegabilidad con `sam deploy`

Precondiciones: las 1 a 5 de arriba (Python y dependencias, PowerShell 5, Docker Desktop, SAM CLI y AWS CLI v2). `requirements-dev.txt` incluye `cfn-lint` y `aws-sam-translator`: el Medidor cuenta offline, sin llamar a AWS, los recursos lógicos que ve CloudFormation tras la transformación SAM, y esa cuenta es el denominador de la tasa.

#### Comandos

Todos se ejecutan desde la raíz del repositorio, con el entorno virtual activo y con las variables `PYTHONIOENCODING` y `PYTHONUTF8` borradas (precondición 2).

```powershell
# 1. Simulacro de T3: no llama a AWS ni escribe la medición. Imprime los recursos con costo y la estimación.
python experiment/scripts/measure_deployability.py --dry-run
python experiment/scripts/measure_deployability.py --dry-run --output experiment/results/deployability-dryrun.json   # anota la estimación (no es la medición)

# 2. Simulacro del intento sobre el Baseline (si no hay plantilla empaquetada, imprime `no aplicable` y su motivo).
python experiment/scripts/measure_deployability.py --treatment baseline --dry-run

# 3. Simulacro de la plantilla maestra de T3 (no crea nada en AWS).
powershell -NoProfile -ExecutionPolicy Bypass -File experiment/treatment-3/redeploy_all.ps1 -DryRun

# 4. Medición de T3: crea recursos con costo en AWS. Solo con la orden explícita de Luis.
python experiment/scripts/measure_deployability.py --deploy
python experiment/scripts/measure_deployability.py --deploy --confirm-over-cap   # solo si la estimación supera 10 USD y Luis lo confirma

# 5. Intento sobre el Baseline (solo si `package_baseline.py` produjo una plantilla; ver más abajo).
python experiment/scripts/measure_deployability.py --treatment baseline --deploy
```

- `--deploy` hace una sola pasada en el orden de `experiment/treatment-3/deploy-plan.json` con `sam deploy` y sin editar ningún archivo generado. Si `experiment/results/deployability.json` ya tiene una medición de T3 (o del Baseline), el Medidor no la repite y termina con código 2: MET-3 es el primer intento. Para variar el secreto JWT de la sesión, define `MET3_JWT_SECRET` antes de ejecutar; si no existe, el Medidor genera uno y no lo registra.
- El despliegue y el borrado ocurren el mismo día. No empieces después de media tarde ni un día antes de un feriado.
- Sin autorización vigente, con SAM CLI ausente, con una plantilla que no pasa `sam validate --lint`, o con cuenta o región distintas de las autorizadas, el Medidor termina sin crear nada y MET-3 queda "no medido" con el motivo.

#### Cuenta, región y autorización

`experiment/DEPLOY_AUTHORIZATION.md` registra la cuenta, la región (`us-east-1`), la vigencia (hasta 2027-01-05, inclusive) y el tope de 10 USD, compartido entre T3 y el intento sobre el Baseline. Comprueba la identidad activa solo con lecturas y compara con ese archivo (sin copiar la salida al repositorio):

```powershell
aws sts get-caller-identity --query Account --output text
aws configure get region
```

#### Permisos IAM

El principal que ejecuta el Medidor necesita crear, describir y borrar lo que declaran las plantillas del plan (tipos de recurso que cuenta el simulacro) y lo que borra la limpieza:

| Servicio | Para qué |
|---|---|
| CloudFormation | Crear, describir (stacks y eventos) y borrar stacks; listar stacks |
| IAM | Crear y borrar roles y políticas de las funciones; `iam:PassRole` |
| EC2 y VPC | VPC, subredes, tablas de rutas, Internet Gateway, NAT Gateway, IP elástica y grupos de seguridad |
| RDS | Clúster y instancia Aurora Serverless v2, RDS Proxy, grupos de subredes, y borrar el snapshot final del clúster |
| Secrets Manager y SSM | Crear y borrar el secreto y los parámetros |
| Lambda | Crear, actualizar el código y borrar funciones y permisos |
| API Gateway | APIs REST, recursos, métodos, etapas, autorizador y VPC Link |
| Elastic Load Balancing v2 | Balanceador de red, grupo de destino y listener |
| S3 | Crear, vaciar y borrar el bucket de código `kiro-lambda-code-*` y el bucket del plan |
| CloudWatch, Logs, SNS y DynamoDB | Alarmas, tableros, grupos de registros y filtros de métricas, tema y suscripción, y la tabla que declaran las plantillas |

Luis decide qué principal usar (por ejemplo, un usuario temporal con una política que cubra esa tabla). Las credenciales no se escriben en ningún archivo del repositorio.

#### Estimación de costo

`experiment/cost-rates.json` guarda cada tarifa con su fuente y la fecha de consulta. Las tarifas verificadas salen de la lista de precios oficial de AWS (`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<Servicio>/current/us-east-1/index.json`), consultada el 2026-12-22.

| Recurso con costo | Tarifa | Estado |
|---|---|---|
| NAT Gateway | 0,045 USD por hora | verificada |
| IPv4 público (IP elástica) | 0,005 USD por hora | verificada |
| Aurora Serverless v2 (PostgreSQL), 2 ACU como máximo | 0,12 USD por ACU-hora | verificada |
| RDS Proxy, 8 ACU supuestas | 0,015 USD por ACU-hora | verificada; el mínimo de 8 ACU no se pudo confirmar en una fuente oficial |
| Balanceador de red, con 1 LCU | 0,0225 USD por hora más 0,006 USD por LCU-hora | verificada |
| Secrets Manager | 0,40 USD por secreto y mes | verificada |
| Alarmas de CloudWatch (25) | 0,10 USD por alarma y mes | verificada |
| Tableros de CloudWatch (6) | 3,00 USD por tablero y mes | no verificada (cota conservadora) |

El simulacro del 2026-12-23 sobre el plan real cuenta 169 recursos lógicos en 8 stacks y estima 0,4671 USD por hora, es decir, 2,80 USD para una sesión de 6 horas (tope: 10 USD). No se estiman los servicios que cobran por uso (solicitudes, transferencia, registros). Hasta 10 USD el Medidor despliega sin pedir una autorización nueva; por encima de 10 USD espera la confirmación (`--confirm-over-cap`). Para el Baseline, su estimación se suma a la de T3 bajo el mismo tope.

#### Limpieza

El Medidor ejecuta la limpieza el mismo día aunque falle el despliegue, y después verifica que no quedan stacks `kiro-migration*` ni buckets `kiro-lambda-code-*`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File experiment/treatment-3/cleanup_infrastructure.ps1 -Force -Region us-east-1
```

El script vacía los buckets, borra los stacks en orden inverso, borra el bucket de código y el snapshot final del clúster Aurora (`kiro-migration*`) y verifica el resultado. Para comprobarlo a mano:

```powershell
aws cloudformation list-stacks --region us-east-1 --query "StackSummaries[?starts_with(StackName,'kiro-migration') && StackStatus!='DELETE_COMPLETE'].StackName"
aws s3api list-buckets --query "Buckets[?starts_with(Name,'kiro-lambda-code-')].Name"
aws rds describe-db-cluster-snapshots --region us-east-1 --snapshot-type manual --query "DBClusterSnapshots[?starts_with(DBClusterSnapshotIdentifier,'kiro-migration')].DBClusterSnapshotIdentifier"
```

Las tres consultas deben devolver listas vacías. Si no, ejecuta de nuevo la limpieza y revisa la consola de AWS antes de terminar el día.

#### Intento sobre el Baseline

El Baseline entrega un `serverless.yml` del Serverless Framework 3, no una plantilla SAM. Para medirlo con el mismo protocolo, `package_baseline.py` copia `monolith/serverless_taller/` a `experiment/results/baseline-work/` (fuera del control de versiones), comprueba por hash que el original no cambia y ejecuta `serverless package`, con un tope de 4 horas de trabajo.

```powershell
# CLI compatible con `frameworkVersion: '3'`, en una carpeta temporal y sin instalación global.
# Otras versiones pueden exigir cuenta o licencia (la versión 4 exige iniciar sesión): en ese caso el resultado es `no aplicable`.
npm install --prefix "$env:TEMP\serverless-v3" serverless@3 --no-audit --no-fund
$env:PATH = "$env:TEMP\serverless-v3\node_modules\.bin;" + $env:PATH   # solo para este proceso
python experiment/scripts/package_baseline.py                           # --time-box-hours 4 por defecto
python experiment/scripts/measure_deployability.py --treatment baseline --dry-run
```

`experiment/results/baseline-packaging.json` registra el resultado: `empaquetado` (con la ruta de la plantilla), o `no aplicable` con el motivo exacto y la evidencia (comando, código de salida, salida y fecha). `no aplicable` significa que el intento no fue factible sin modificar el Baseline; el informe lo muestra con su motivo y nunca como 0 %, y no hay mejora relativa. El umbral de 80 % se evalúa solo sobre la tasa de T3.

Resultado del intento del 2026-12-23: `serverless package` (Framework 3.40.0) falló con `Serverless plugin "serverless-python-requirements" not found`, porque el Baseline declara ese plugin en `serverless.yml` y no trae `package.json`. No se editó ningún archivo del Baseline: el hash del árbol es el mismo antes y después (`2c6077aaf063b95cc6a45e98d92e9e98d470fcfc868f7551bafa634079840d19`) y el resultado quedó como `no aplicable`. El mismo `serverless.yml` declara cuatro variables `${ssm:/taller/${stage}/...}` (`database_url`, `jwt_secret`, `redis_url` y `ses_sender`); se observan en el archivo, pero el empaquetado no llegó a resolverlas.
