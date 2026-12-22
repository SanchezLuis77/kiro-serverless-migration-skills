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

_Vacío: lo completa la tarea 25.7 (comandos de `measure_deployability.py`, cuenta, permisos IAM, región, costo y limpieza)._
