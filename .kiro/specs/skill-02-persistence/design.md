# Documento de Diseño Técnico — Skill 02: Migrador de Persistencia

**Feature:** `skill-02-persistence`  
**Versión:** 1.1.0  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, Amazon Web Services Colombia  

---

## Overview

El Skill 02 genera la capa de persistencia de un monolito Flask que migra a AWS. Lee el `migration-manifest.json` del Skill 01 y el código del monolito, que solo lee, y escribe cuatro grupos de archivos: tres plantillas AWS SAM (`template-vpc.yaml`, `template-rds.yaml` y `template-ssm.yaml`) con la VPC, el clúster Aurora PostgreSQL Serverless v2, el RDS Proxy y los parámetros de SSM Parameter Store; copias de los modelos SQLAlchemy en SQLAlchemy puro (`db-layer/`); un informe de las funciones SQL de SQLite que PostgreSQL no tiene (`sql-portability-report.json`); y un entorno Alembic con la revisión inicial del esquema (`alembic/`). Además escribe `DEPLOYMENT_GUIDE.md`, la guía con el orden de despliegue y los comandos que ejecuta el desarrollador.

El Skill recomienda y no refactoriza. No se conecta a ninguna base de datos ni a AWS, no ejecuta Alembic, no despliega, no reescribe consultas ni lógica de negocio (ALC-X) y no migra datos de producción. Los procedimientos de datos de la guía son una recomendación manual para el desarrollador.

Se distribuye como paquete instalable en Kiro IDE siguiendo el estándar agentskills.io. Su script de entrada es `scripts/generate_persistence.py`, que importa tres módulos hermanos por la ruta de su propia carpeta (`model_adapter.py`, `sql_portability.py` y `alembic_scaffold.py`), de modo que el Skill funciona copiado solo a `.kiro/skills/skill-02-persistence/` sin importar código de otro Skill. Todo el código usa únicamente la biblioteca estándar de Python 3.9 o superior (`ast`, `json`, `re`, `ipaddress`, `argparse`, `pathlib`, `heapq`, `hashlib`, `dataclasses`). Las bibliotecas SQLAlchemy, Alembic y psycopg2 solo las usan las pruebas (`requirements-dev.txt`).

Este documento describe el Skill tal como está en la versión 1.1.0, la que declara `metadata.version` de su `SKILL.md`. Sus requisitos están en `requirements.md` de esta carpeta. Donde el diseño de la especificación `skills-anteproyecto-compliance` (sección «Skill 02 — Migrador de persistencia», decisiones D-n y propiedades) difiere del código, este documento registra lo que el código hace; la sección «Hechos de la versión 1.1.0» enumera esas diferencias.

Los resultados concretos sobre el monolito de referencia *Taller PyME* (verificados ejecutando el Generador con las opciones por defecto) son:

- **5 modelos** en 4 archivos de `app/models/`, que dan **5 tablas**. La revisión inicial las crea en este orden: `clientes`, `servicios`, `usuarios`, `ordenes_trabajo` y `detalles_orden`.
- **1 uso de `func.strftime`** (`app/blueprints/reportes/routes.py`, línea 149) con **3 formatos** resueltos: `%Y-%m`, `%Y-%W` y `%Y-%m-%d`.
- **16 archivos** generados: las 12 rutas fijas del contrato de salida y 4 módulos de modelos (`cliente.py`, `orden_trabajo.py`, `servicio.py` y `usuario.py`).
- **0 avisos** en `adaptation_warnings`: los modelos del monolito de referencia solo usan valores `default=` del lado Python y ningún `db.` dentro de un método, de modo que las reglas A5 y A6 no se activan.

Brechas que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`) asigna a este Skill, con el estado máximo que puede alcanzar cada una: GAP-04 (SQL `strftime`, `parcial`, porque el Skill recomienda y no reescribe el código del monolito), GAP-05 (migraciones de base de datos, `cerrada`), GAP-06 (VPC y cold start, `parcial`), GAP-07 (infraestructura stateful, `parcial`) y GAP-12 (gestión de secretos, `parcial`).

### Hechos de la versión 1.1.0

Estos hechos se comprobaron contra el código de `skills/skill-02-persistence/scripts/` y ejecutando el Generador sobre el monolito de referencia en una carpeta temporal. Sustituyen lo que el diseño de `skills-anteproyecto-compliance` diga en contra.

| # | Hecho | Dónde está | Relación con el diseño de skills-anteproyecto-compliance |
|---|---|---|---|
| H-1 | La versión del motor es `EngineVersion: '15.19'`. AWS ya no ofrece la 15.4 en `us-east-1` (comprobado con `aws rds describe-db-engine-versions`) y cfn-lint no da la advertencia W3690 de la 15.10 a la 15.19. PostgreSQL_Prueba sigue siendo `postgres:15.4` y comparte con Aurora la versión **mayor** (15). La versión menor de Aurora debe revisarse antes de cada despliegue, porque AWS retira versiones; la guía imprime el comando de revisión. | `AURORA_ENGINE_VERSION` en `generate_persistence.py` | Sustituye «se conserva `EngineVersion: '15.4'`» (fila `RDSTemplateGenerator`). |
| H-2 | El secreto de la base lo genera la plantilla: `GenerateSecretString`, referencias dinámicas `{{resolve:secretsmanager:...}}` para el usuario y la contraseña del clúster, y `AWS::SecretsManager::SecretTargetAttachment`. No hay parámetros `DBUsername` ni `DBPassword`. El usuario es `dbadmin`, porque `admin` es palabra reservada de Aurora PostgreSQL. El rol del RDS Proxy solo concede `secretsmanager:GetSecretValue` sobre ese secreto. | `_RDS_TEMPLATE` | Precisa «referencia al secreto de credenciales» (R5.4): el secreto nace en la plantilla y ninguna contraseña viaja por parámetros ni archivos. |
| H-3 | Las entradas se validan antes de leer o escribir nada. `--db-name` debe cumplir `^[A-Za-z][A-Za-z0-9_]{0,62}$` y `--vpc-cidr` debe ser un CIDR IPv4 /16 en su forma canónica (por ejemplo `10.0.0.0/16`, no `10.0.1.0/16`). Un valor inválido termina con código 4 sin escribir archivos. | `validate_db_name`, `validate_vpc_cidr`, `main` | Amplía los códigos de salida 0 a 3 con el 4. |
| H-4 | Una tabla autorreferenciada no es un ciclo: su clave foránea propia va dentro de su propio `op.create_table` y no condiciona el orden. Un ciclo entre dos o más tablas detiene la generación con código 3, antes de escribir ningún archivo, y el mensaje nombra solo las tablas del ciclo. | `AlembicScaffolder.dependencies`, `ForeignKeyCycleError` | Sustituye «un ciclo detiene la generación» (una autorreferencia ya no cuenta como ciclo). |
| H-5 | El informe de portabilidad marca con `manual_review: true`, acompañado de `manual_review_reason`, todo uso que no pudo resolver; `resolved` queda en `false`. El campo `_warning` es la primera clave del informe. | `SqlPortabilityReporter` | Sustituye «marca `resolved: false` y exige revisión manual» y el ejemplo del informe, que no tenía `_warning`. |
| H-6 | `alembic downgrade -1` solo funciona en línea. En modo `--sql`, Alembic no tiene una base donde leer la revisión actual, de modo que `downgrade` exige un rango (`head:base`). | Guía, capítulo «Esquema de la base de datos (Alembic)» | Precisa «`downgrade -1` desde un equipo con acceso a la VPC» (fila `generate_deployment_guide`). |
| H-7 | Determinismo (D-16): las únicas líneas variables de los archivos generados empiezan por `Fecha de generación:`, y solo `DEPLOYMENT_GUIDE.md` la tiene. Dos ejecuciones con las mismas opciones dan archivos idénticos byte a byte salvo esa línea. Los archivos se escriben en UTF-8 sin BOM y con finales de línea LF. | `generate_deployment_guide`, `_write_text` | Confirma D-16. |
| H-8 | El RDS Proxy y el clúster comparten el grupo de seguridad `RDSSecurityGroup` (exportado como `<ENTORNO>-RDSSG`). `template-vpc.yaml` incluye una regla de entrada del grupo hacia sí mismo, TCP 5432, como recurso `RDSSecurityGroupSelfIngress` (`AWS::EC2::SecurityGroupIngress`). La regla fue añadida en la iteración 1.1.0. Va en un recurso aparte porque, escrita dentro del grupo, el grupo dependería de sí mismo. | `_VPC_TEMPLATE` | Nuevo: el diseño original solo describía la regla desde `LambdaSecurityGroup`. |
| H-9 | Costos: este spec no escribe cifras de dólares. El RDS Proxy sobre Aurora Serverless v2 se factura por ACU-hora, con un mínimo de facturación de 10 minutos tras un cambio de estado facturable. El mínimo de 8 ACU proviene de fuentes secundarias y no aparece en el texto que se pudo consultar de la [página oficial de precios del RDS Proxy](https://aws.amazon.com/rds/proxy/pricing/) (consultada el 2026-12-14; las tarifas por región no figuran en ese texto), de modo que sigue por confirmar. | Esta sección | Nuevo. Contenido parafraseado de esa página por restricciones de licencia. |
| H-10 | Contrato de pruebas: las pruebas del Skill están en `skills/skill-02-persistence/scripts/tests/` (`test_sqlite_detection.py`, heredada, y los archivos `test_s02_*.py`); las propiedades 7, 10, 12, 13 y 14 de la especificación de cumplimiento se ejercitan allí; las pruebas con PostgreSQL real usan un contenedor `postgres:15.4` (Docker) y se omiten con motivo explícito si no hay motor. | Sección «Testing Strategy» | Amplía la tabla «Estrategia de pruebas y puerta de salida (Skill 02)». |

### Decisiones de diseño

Cada decisión indica la alternativa descartada y la cláusula que la motiva. Los números D-n y los R<n> de la columna Cláusula son los de `skills-anteproyecto-compliance`; la tabla «Trazabilidad con skills-anteproyecto-compliance» de `requirements.md` los traduce a los criterios de este spec.

| # | Decisión | Alternativas descartadas | Motivo | Cláusula |
|---|---|---|---|---|
| D-10 | PostgreSQL_Prueba es un contenedor desechable `postgres:15.4` que administra el fixture `skills/_test_support/postgres.py`, o el servicio PostgreSQL de la integración continua con la misma imagen. La imagen se define en una sola constante y una prueba exige que el flujo `.github/workflows/validate.yml` y la plantilla de Aurora usen la misma versión **mayor**. | `testcontainers` u otra dependencia; la imagen `latest`; igualar la versión menor de Aurora con la de la imagen; tratar «CLI instalado» como «Docker disponible». | La versión menor 15.4 ya no existe en Aurora (H-1) y AWS retira las versiones menores con el tiempo; la compatibilidad que importa para las pruebas es la mayor. Evita una dependencia nueva. Un CLI instalado sin motor falla con un error de conexión poco claro, y nombrar la causa hace que la omisión se corrija iniciando Docker. | R6.6, R7.8, R7.10 |
| D-12 | La traducción de `strftime` a PostgreSQL es una tabla por código de formato, no una sustitución de nombre: `%Y-%m` pasa a `to_char(c, 'YYYY-MM')`, `%Y-%m-%d` a `to_char(c, 'YYYY-MM-DD')` y `%Y-%W` a la expresión explícita de la semana de SQLite `(doy - 1 + 7 - ((dow + 6) % 7)) / 7`, con relleno a dos dígitos. Nunca se usa `WW` ni `IW`. La prueba contra PostgreSQL real, con fechas de enero, es la que la valida. | `to_char(c, 'YYYY-WW')`; `to_char(c, 'IYYY-IW')`. | `%W` de SQLite cuenta las semanas desde el primer lunes del año (semana 00 antes de él). `WW` de PostgreSQL cuenta bloques de 7 días desde el 1 de enero e `IW` usa la semana ISO. Ninguno coincide con SQLite en enero, y cada año difiere según el día de la semana del 1 de enero. Una prueba de contraste confirma que la sustitución ingenua no coincide para las fechas de la prueba. | PLA, R6.5, R6.7 |
| D-15 | Los modelos adaptados se obtienen por transformación AST de las clases `db.Model` a SQLAlchemy puro (`declarative_base()`), sin importar Flask ni ejecutar el monolito. La transformación edita el texto fuente por posiciones del AST, de modo que los comentarios, los docstrings y los métodos se conservan sin cambios. La revisión inicial de Alembic se genera de forma estática con `op.create_table` a partir del mismo AST, no con `autogenerate`. | Importar los modelos para introspeccionar su metadata; `autogenerate` de Alembic. | Los scripts usan solo la biblioteca estándar y no pueden importar SQLAlchemy ni Flask; el AST es la técnica de análisis del anteproyecto. Alembic lo ejecutan las pruebas y el desarrollador final, nunca el Generador (no hay conexión ni base de datos al generar). | OE3, R6, R7 |
| D-16 | Los timestamps de generación aparecen solo en líneas que empiezan por `Fecha de generación:`. La prueba de determinismo las elimina antes de comparar. | Eliminar todas las fechas de los archivos. | Mantiene la trazabilidad de la guía y hace comprobable la reproducibilidad con una sola expresión regular. | OE4, R27.1 |
| D-18 | La advertencia de revisión profesional y la nota de dependencia de servicios propietarios se escriben mediante el bloque común `# BEGIN common:professional-review` ... `# END common:professional-review`, copiado en los scripts que escriben esos archivos. Van en cada plantilla (comentario inicial), en la guía (advertencia y nota) y en el informe de portabilidad (campo `_warning`). La prueba de política de salida busca en cada archivo la frase estable de cada texto. | Una sola advertencia en la guía; importar el bloque desde una biblioteca común. | La advertencia debe estar en cada archivo que sea plantilla, guía o informe, y un Skill instalado solo no puede importar código de otro. | ETI, R28.4, R28.5 |

---

## Architecture

El script `generate_persistence.py` valida las entradas, analiza el monolito y escribe los archivos en una cadena lineal. Todo lo que puede fallar (opciones, manifiesto, monolito y ciclo de claves foráneas) se comprueba antes de crear el directorio de salida, de modo que un error no deja archivos a medias.

```mermaid
flowchart TD
    CLI["main()\nargparse\nvalida --db-name y --vpc-cidr (código 4)\ncomprueba que existen el manifiesto (código 1)\ny el monolito (código 2)"]
    ML["ManifestLoader\ncarga el manifiesto y valida sus claves (código 1)"]
    MA["ModelAnalyzer\nmodelos y usos de funciones SQLite"]
    AD["C02.1 ModelAdapter\nModelSpecExtractor + reglas A1 a A6"]
    AL["C02.3 AlembicScaffolder\norden topológico\nciclo: código 3"]
    TP["C02.4 Plantillas\nVPC, RDS y SSM"]
    GD["C02.4 generate_deployment_guide"]
    WR["Escritura: db-layer/ y alembic/"]
    SP["C02.2 SqlPortabilityReporter\ntranslate_format"]
    OUT["Directorio de salida\n(16 archivos para el monolito de referencia)"]

    CLI --> ML
    ML --> MA
    MA --> AD
    AD --> AL
    AL --> TP
    TP --> GD
    GD --> WR
    WR --> SP
    SP --> OUT
```

### Principios arquitectónicos del script

1. **Sin dependencias externas:** todos los módulos usan exclusivamente la biblioteca estándar de Python 3.9+.
2. **Solo lectura del monolito:** los archivos del monolito se leen como texto y se analizan con `ast.parse`; nunca se importan ni se ejecutan. El hash de cada archivo del monolito es el mismo antes y después de la generación.
3. **Sin efectos secundarios fuera de la salida:** el Generador no abre conexiones de red ni de base de datos, no invoca la CLI de AWS, no ejecuta Alembic y no lee `DATABASE_URL`. Solo escribe bajo `--output`.
4. **Nada se escribe antes de validar:** las opciones, el manifiesto, el monolito y el orden de las tablas se resuelven antes de crear el directorio de salida.
5. **Tolerancia a fallos por archivo:** un archivo de modelos que no se puede adaptar queda fuera de `db-layer/models/` y su motivo figura en `adaptation_warnings`; no detiene la generación.
6. **Salida determinista:** mismo manifiesto, mismo monolito y mismas opciones dan los mismos archivos, salvo la línea `Fecha de generación:` de la guía (H-7).
7. **Skill independiente:** los módulos hermanos se importan por la ruta de la propia carpeta del script, y los bloques comunes se copian (D-18) en lugar de compartirse.

---

## Components and Interfaces

El diseño de `skills-anteproyecto-compliance` nombra los componentes C02.1 a C02.4 y C02.6. El identificador C02.5 no existe: la guía de despliegue forma parte de C02.4.

### C02.1 — Extractor y adaptador de modelos (`model_adapter.py`)

**Responsabilidad:** describir por AST cada modelo `db.Model` del monolito y reescribirlo como SQLAlchemy puro, para que una función Lambda lo importe sin Flask (D-15).

**Entrada:** el directorio `app/models/` del monolito (todos los `.py` salvo `__init__.py`, en orden alfabético de ruta relativa).

**Salida:** la lista de `ModelSpec` (para C02.3), las copias adaptadas y la lista `adaptation_warnings`.

**`ModelSpecExtractor`** cuenta como modelo toda clase cuya base es `Model` o `<x>.Model`, la misma regla que usa `ModelAnalyzer`. Por cada clase extrae el nombre de tabla (`__tablename__`; si falta, el que Flask-SQLAlchemy derivaba del nombre de la clase), las columnas con su tipo, `nullable` efectivo (sin `nullable=` explícito es `not primary_key`), `primary_key`, `unique`, `index`, `server_default` y las claves foráneas (`ForeignKey('tabla.col')`), y las relaciones. No importa Flask ni SQLAlchemy.

```python
class ModelSpecExtractor:
    def __init__(self, models_dir: Path, project_root: Optional[Path] = None) -> None: ...
    def extract(self) -> list[ModelSpec]: ...
    # ModelSpec: class_name, table, explicit_table, abstract, columns, relationships, file, line
    # ColumnSpec: attribute, name, type, nullable, primary_key, unique, index,
    #             server_default, foreign_keys, line
```

**`ModelAdapter`** aplica las reglas A1 a A6 a cada archivo de modelos y escribe el paquete `db-layer/`:

```
db-layer/
├── connection.py
└── models/
    ├── __init__.py     importa cada módulo con modelos (registra todo en Base.metadata) y define __all__
    ├── base.py         Base = declarative_base()
    └── <módulo>.py     una copia adaptada por cada archivo de modelos del monolito
```

Un archivo del monolito llamado `base.py` se escribe como `base_models.py` para no pisar `base.py`, y las subcarpetas de modelos reciben su propio `__init__.py`. `connection.py` es una referencia de conexión: lee `DB_PROXY_ENDPOINT`, `DB_NAME`, `DB_SECRET_ARN` y, opcional, `DB_PORT` (5432 por defecto); resuelve el usuario y la contraseña con Secrets Manager (`boto3`, importado dentro de la función para poder importar el módulo sin AWS) y crea el engine con `pool_pre_ping` y `sslmode=require`. Importar el módulo no abre conexiones.

```python
class ModelAdapter:
    def __init__(self, models_dir: Path, project_root: Optional[Path] = None) -> None: ...
    def adapt(self) -> list[AdaptedModule]: ...            # una sola vez; llena specs y adaptation_warnings
    def write_package(self, output_dir: Path) -> list[str]: ...   # rutas escritas, relativas a output_dir
```

**Reglas de adaptación de modelos (comprobables).** La transformación conserva los comentarios, los docstrings, los métodos y los valores `default=` del lado Python.

| Regla | Entrada del monolito | Salida adaptada |
|---|---|---|
| A1 | `from app.extensions import db` | `from sqlalchemy import ...` (solo los nombres que la copia usa) y `from .base import Base`; los imports entre archivos de modelos (`from app.models.x import Y`) pasan a relativos (`from .x import Y`). Un import de Flask o del paquete `app` que no es de modelos se deja y se avisa. |
| A2 | `class X(db.Model)` | `class X(Base)`. Una clase sin `__tablename__` se avisa: SQLAlchemy puro lo exige. |
| A3 | `db.Column(db.String(100), ...)` | `Column(String(100), ...)`; `db.relationship` pasa a `relationship` (de `sqlalchemy.orm`). Un `db.<nombre>` sin equivalente conocido se deja y se avisa. |
| A4 | `db.ForeignKey('clientes.id')` | `ForeignKey('clientes.id')` |
| A5 | `server_default=text("(datetime('now'))")` o `CURRENT_TIMESTAMP` | `server_default=func.now()`; `'1'` y `'0'` en una columna `Boolean` pasan a `true()` y `false()`. Una función de SQLite sin traducción se deja y se avisa. |
| A6 | `db.session` o `db.Query` dentro de un método | Sin cambios, listado en `adaptation_warnings` con archivo y línea. |

**`adaptation_warnings`.** Cada aviso es un objeto con `file` y `line` (del monolito), `adapted_file` y `adapted_line` (de la copia; ausentes si el archivo no se adaptó), `rule` (`A1`, `A2`, `A3`, `A5`, `A6`, `syntax` o `error`) y `message`. Un archivo con error de sintaxis no se adapta: queda fuera del paquete y figura con la regla `syntax`. La lista se escribe en `sql-portability-report.json` y se imprime en la consola.

---

### C02.2 — Informe de portabilidad SQL (`sql_portability.py`)

**Responsabilidad:** convertir los usos de funciones SQLite no portables en el informe `sql-portability-report.json`, con la expresión PostgreSQL que el desarrollador debe aplicar. Recomienda y no reescribe el código del monolito (ALC-X).

**Detección.** La hace `ModelAnalyzer._detect_sqlite_functions`, en `generate_persistence.py`, por AST sobre `app/` del monolito: llamadas SQLAlchemy `func.<nombre>(...)` y `db.func.<nombre>(...)` (no marca `fecha.strftime(...)` de la biblioteca estándar) y SQL crudo dentro de `text(...)`, `execute(...)` y `exec_driver_sql(...)`. Las funciones que reconoce son `strftime`, `datetime` y `julianday`. Omite `__pycache__`, `tests`, `test`, `.venv`, `venv`, `env`, `node_modules` y `serverless_taller`.

**`StrftimeFormatResolver`** resuelve el primer argumento de `func.strftime`. Si es una constante de texto, la usa. Si es un nombre, reúne las asignaciones de constantes a ese nombre dentro de la misma función; en `reportes/routes.py` obtiene `%Y-%m`, `%Y-%W` y `%Y-%m-%d` de las tres ramas del `if`. Un nombre que además es un parámetro de la función, o que recibe algún valor que no es una constante, no se resuelve.

**`translate_format(fmt, column)` y `STRFTIME_TO_POSTGRES`** implementan D-12. Soportan los códigos `%Y %m %d %H %M %S %j %W %%`; un código no soportado (por ejemplo `%f`, `%J`, `%s` o `%w`) o un formato vacío devuelve `None` y el uso queda para revisión manual.

| Código de `strftime` | Traducción |
|---|---|
| `%Y`, `%m`, `%d`, `%H`, `%M`, `%S`, `%j` | patrón de `to_char`: `YYYY`, `MM`, `DD`, `HH24`, `MI`, `SS`, `DDD` |
| `%W` | expresión explícita de la semana de SQLite (abajo) |
| `%%` | el carácter `%` como texto fijo |

Los códigos con patrón de `to_char` consecutivos se agrupan en una sola llamada (`%Y-%m` da `to_char(c, 'YYYY-MM')`). `%W` corta el formato: lo anterior y lo posterior van en llamadas de `to_char` o como literales SQL, unidos con `||`. La expresión de `%W` es:

```sql
lpad((((extract(doy from {col})::int - 1) + 7 - ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0')
```

`{col}` es el marcador de la columna: el desarrollador lo sustituye por la columna de su consulta. En PostgreSQL, `extract(dow ...)` da 0 para el domingo; `(dow + 6) % 7` da 0 para el lunes, que es el primer día de la semana de SQLite.

**`SqlPortabilityReporter`**

```python
class SqlPortabilityReporter:
    def __init__(self, project_root: Path) -> None: ...
    def build_report(self, models_detected: int, patterns: Sequence[Mapping],
                     adaptation_warnings: Sequence) -> dict: ...
    def write_report(self, output_dir: Path, report: Mapping) -> Path: ...   # UTF-8 sin BOM, LF
```

El informe usa el campo `manual_review: true`, con `manual_review_reason`, para lo que no pudo resolver (H-5); el campo no aparece en los usos resueltos. Hay tres casos de revisión manual, cada uno con `resolved: false`:

| Caso | `formats` | `manual_review_reason` |
|---|---|---|
| El formato de `func.strftime` no es una constante resoluble | vacío | `formato no constante` |
| El formato resuelto tiene un código no soportado | el formato, con `postgres: null` | `formato <fmt> no soportado` |
| Otra función SQLite (`datetime`, `julianday`) o SQL crudo | vacío | `función <nombre> sin traducción automática` o `SQL crudo: el formato de strftime no se resuelve automáticamente` |

---

### C02.3 — Entorno Alembic estático (`alembic_scaffold.py`)

**Responsabilidad:** escribir en `alembic/` un entorno de Alembic listo para que el desarrollador cree y revierta el esquema de los modelos en Aurora PostgreSQL, a partir de las `ModelSpec` de C02.1 (D-15). El Generador no ejecuta Alembic ni importa SQLAlchemy.

| Archivo | Contenido |
|---|---|
| `alembic/alembic.ini` | `script_location = %(here)s`, de modo que funciona con `alembic -c alembic/alembic.ini`. La URL no va en este archivo. Solo ASCII, porque Alembic lo lee con la codificación local del equipo. |
| `alembic/env.py` | Lee la URL de la variable de entorno `DATABASE_URL`, solo cuando se conecta (sin ella lanza un `CommandError` con instrucciones). En modo `--sql` usa `postgresql://`, no se conecta y no lee `DATABASE_URL`. Usa `NullPool` y `target_metadata = None` (la revisión inicial es estática); para `--autogenerate` futuro el desarrollador asigna la metadata de `db-layer/models`. |
| `alembic/script.py.mako` | Plantilla de las revisiones que el desarrollador cree después. Solo ASCII. |
| `alembic/versions/0001_initial.py` | Revisión `0001_initial`: un `op.create_table` por modelo y, en `downgrade()`, un `op.drop_table` por tabla en el orden inverso. |

**Contenido de cada tabla.** Columnas con su tipo de SQLAlchemy (`sa.Integer()`, `sa.String(100)`, `sa.Numeric(10, 2)`...) y `nullable`; el `server_default` traducido con la regla A5 (`now()`, `true`, `false`); clave primaria, claves foráneas y restricciones únicas con los nombres que PostgreSQL asigna por defecto (`<tabla>_pkey`, `<tabla>_<columna>_fkey` y `<tabla>_<columna>_key`); y un índice por cada `index=True` (`ix_<tabla>_<columna>`, único si la columna también es `unique=True`). Un identificador de más de 63 bytes se recorta y recibe una huella estable de 8 caracteres. Los `default=` del lado Python no viven en el esquema.

**Orden de creación.** Es el orden topológico por claves foráneas: la tabla referenciada se crea antes que quien la referencia y, entre las tablas listas para crearse, gana la de menor nombre, de modo que el orden de los archivos de modelos no cambia el resultado. Una tabla que se referencia a sí misma no es un ciclo (H-4): PostgreSQL acepta esa clave foránea dentro de su propio `CREATE TABLE`, así que se ignora para el orden. Un ciclo entre dos o más tablas lanza `ForeignKeyCycleError` antes de producir ningún texto; el generador lo traduce en el código de salida 3 y el mensaje nombra las tablas del ciclo (no las que solo dependen de él) con un recorrido concreto (`aa -> bb -> aa`).

```python
class AlembicScaffolder:
    def __init__(self, specs: Iterable[ModelSpec]) -> None: ...
    def ordered_models(self) -> list[ModelSpec]: ...           # lanza ForeignKeyCycleError
    def render_initial_revision(self) -> str: ...
    def render(self) -> dict[str, str]: ...                    # cuatro archivos; ruta relativa -> texto
    def write(self, output_dir: Path, files: Optional[dict] = None) -> list[str]: ...
```

**Avisos.** `AlembicScaffolder.warnings` tiene la misma forma que `adaptation_warnings` (`file`, `line`, `rule`, `message`) y lista lo que la revisión no puede garantizar: M1, un tipo de columna sin equivalente conocido de SQLAlchemy; M2, una clave foránea hacia una tabla que no es un modelo; y M3, una tabla definida dos veces. Ninguno detiene la generación.

**No cubierto.** El extractor tampoco describe `__table_args__` (restricciones o índices compuestos), las columnas heredadas de clases mixin ni las opciones `ondelete` y `onupdate` de `ForeignKey`. Quien tenga esas construcciones debe revisar la revisión generada.

**Uso en la evaluación.** El experimento del proyecto aplica esta revisión sin editarla para crear el esquema de la base de pruebas (decisión P-15 de `skills-anteproyecto-compliance`, confirmada por Luis), de modo que debe ser autosuficiente y aplicable tal cual.

---

### C02.4 — Plantillas SAM, plantilla SSM, guía y `main` (`generate_persistence.py`)

**Responsabilidad:** generar `template-vpc.yaml`, `template-rds.yaml`, `template-ssm.yaml` y `DEPLOYMENT_GUIDE.md`, validar las opciones y orquestar la escritura de todos los archivos. Las tres plantillas declaran `Transform: AWS::Serverless-2016-10-31`, llevan como primera línea la advertencia de revisión profesional (D-18) y se escriben en UTF-8 sin BOM con finales de línea LF.

**`VPCTemplateGenerator`** (`template-vpc.yaml`). Parámetros `EnvironmentName` (`taller` por defecto) y `VpcCidr` (el valor de `--vpc-cidr` es su `Default`; `AllowedPattern` exige un /16). Las cuatro subredes /24 se derivan de `VpcCidr` con `!Select [n, !Cidr [!Ref VpcCidr, 16, 8]]`: `n` vale 1 y 2 para las públicas y 11 y 12 para las privadas, que con el CIDR por defecto dan `10.0.1.0/24`, `10.0.2.0/24`, `10.0.11.0/24` y `10.0.12.0/24`. Recursos: VPC, Internet Gateway, dos subredes públicas, dos privadas, NAT Gateway con su IP elástica, tablas de rutas, `LambdaSecurityGroup` y `RDSSecurityGroup`. Las zonas de disponibilidad salen de `!GetAZs ''`; la plantilla no escribe cuenta ni región. El grupo de la base admite TCP 5432 desde `LambdaSecurityGroup` y, como el RDS Proxy y el clúster lo comparten, desde sí mismo mediante `RDSSecurityGroupSelfIngress` (H-8; *añadida en la iteración 1.1.0*). Exportaciones: `<ENTORNO>-VPCId`, `<ENTORNO>-PrivateSubnet1`, `<ENTORNO>-PrivateSubnet2`, `<ENTORNO>-LambdaSG` y `<ENTORNO>-RDSSG`.

**`RDSTemplateGenerator`** (`template-rds.yaml`). Parámetros `EnvironmentName` y `DBName` (el valor de `--db-name` es su `Default`; `AllowedPattern` repite la expresión de H-3). No hay parámetros de usuario ni de contraseña (H-2).

| Recurso | Qué define |
|---|---|
| `DBSecret` | Secreto de Secrets Manager con `GenerateSecretString`: usuario `dbadmin` y contraseña de 32 caracteres sin signos de puntuación, que sirve tal cual en una URL de conexión. |
| `DBSubnetGroup` | Las dos subredes privadas, importadas de los exports de la VPC. |
| `DBCluster` | `aurora-postgresql`, `EngineMode: provisioned`, `EngineVersion: '15.19'` (H-1), `ServerlessV2ScalingConfiguration` de 0,5 a 2 ACU, cifrado en reposo, retención de copias de 7 días y credenciales por `{{resolve:secretsmanager:...}}`. |
| `DBSecretAttachment` | `AWS::SecretsManager::SecretTargetAttachment`: enlaza el secreto con el clúster (agrega host, puerto y motor al JSON del secreto). |
| `DBInstance1` | Instancia `db.serverless`, no accesible públicamente. |
| `DBProxy` | `EngineFamily: POSTGRESQL`, autenticación por secreto con `IAMAuth: DISABLED`, `RequireTLS: true`, `IdleClientTimeout: 1800`. |
| `DBProxyTargetGroup` | Registra el clúster como destino cuando ya tiene su instancia de escritura (`DependsOn: DBInstance1`). |
| `DBProxyRole` | Rol del proxy con una sola acción, `secretsmanager:GetSecretValue`, sobre el ARN del secreto. |

Exportaciones: `<ENTORNO>-DBClusterEndpoint`, `<ENTORNO>-DBProxyEndpoint`, `<ENTORNO>-DBSecretArn` y `<ENTORNO>-DBName`.

**`SSMTemplateGenerator`** (`template-ssm.yaml`). Parámetro `EnvironmentName` y cuatro recursos `AWS::SSM::Parameter`: `/${EnvironmentName}/db/proxy-endpoint`, `/db/name` y `/db/secret-arn`, con valores importados de las exportaciones del stack de RDS, y `/db/port` con `'5432'`. Solo referencias: ningún valor secreto.

**`generate_deployment_guide`.** Escribe la guía con la advertencia de revisión profesional y la nota de dependencia de servicios propietarios en el encabezado, y la línea `Fecha de generación:` como única línea variable. Capítulos: resumen; pasos de despliegue (VPC, RDS, SSM y punteros de enlace, con la tabla del orden y las exportaciones de cada plantilla); esquema de la base de datos con Alembic; configuración de las funciones Lambda; migración de datos (recomendación manual); prueba de conexión; estimación de costos; limpieza; solución de problemas; patrones SQLite detectados; y referencias. Puntos que fija el diseño:

- Región y entorno son variables de los comandos (`$AWS_REGION`, `$ENVIRONMENT`), nunca valores fijos.
- La guía no pide contraseñas: el secreto lo genera el stack de RDS.
- La política IAM de las funciones Lambda concede `secretsmanager:GetSecretValue` sobre el ARN del secreto y las acciones de interfaces de red de EC2 sobre `Resource: '*'`, que no admiten permisos a nivel de recurso. No concede `rds-db:connect`, porque el proxy se crea con `IAMAuth: DISABLED`.
- El capítulo de Alembic explica que debe ejecutarse desde un equipo con acceso a la VPC (bastión, VPN o Session Manager), cómo definir `DATABASE_URL` leyendo el secreto, y los comandos `alembic -c alembic/alembic.ini upgrade head` y `downgrade -1` (en línea), más la vista previa `upgrade head --sql` y `downgrade head:base --sql` (H-6).
- Antes de desplegar, el desarrollador revisa que la versión menor de Aurora sigue vigente (H-1).
- Costos (H-9): la sección de costos describe la facturación del RDS Proxy por ACU-hora (con el mínimo de facturación de 10 minutos y el mínimo de 8 ACU de fuentes secundarias, por confirmar), no da una cifra mensual del proxy ni un total, y remite a la página oficial de precios y a la calculadora de precios de AWS. Este spec no fija cifras de dólares.

**`main`.** Las comprobaciones ocurren en este orden, y el primer fallo termina el proceso sin escribir nada: opciones (código 4), existencia del manifiesto (1), existencia del monolito (2), carga y validación del manifiesto (1), orden de las tablas (3). Luego crea el directorio de salida y escribe, en este orden, `template-vpc.yaml`, `template-rds.yaml`, `template-ssm.yaml`, `DEPLOYMENT_GUIDE.md`, `db-layer/`, `alembic/` y `sql-portability-report.json`.

### Contrato de salida del Skill 02

**Interfaz de línea de comandos:**

```
python generate_persistence.py --manifest <ruta> --monolith <ruta> [--output <dir>] [--db-name <nombre>] [--vpc-cidr <cidr>]
```

| Opción | Descripción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|---|
| `--manifest` | Ruta al `migration-manifest.json` del Skill 01 (con o sin BOM UTF-8) | Sí | | Debe existir y ser JSON con las claves `metadata`, `summary`, `modules` y `lambda_layers` (código 1) |
| `--monolith` | Directorio raíz del monolito Flask | Sí | | Debe existir (código 2) |
| `--output` | Directorio de salida | No | `serverless-output/persistence` | |
| `--db-name` | Nombre de la base de datos | No | `taller_db` | `^[A-Za-z][A-Za-z0-9_]{0,62}$` (código 4) |
| `--vpc-cidr` | CIDR /16 de la VPC | No | `10.0.0.0/16` | CIDR IPv4 /16 en forma canónica (código 4) |

**Códigos de salida:**

| Código | Condición |
|---|---|
| `0` | Generación exitosa; todos los archivos escritos |
| `1` | El manifiesto no existe o no es válido |
| `2` | El directorio del monolito no existe |
| `3` | Las claves foráneas de los modelos forman un ciclo entre dos o más tablas |
| `4` | Valor inválido de `--db-name` o de `--vpc-cidr` |

En todos los códigos distintos de 0 no se escribe ningún archivo. El mensaje de error va a la salida de error estándar.

**Archivos creados.** Las doce rutas fijas más un módulo por archivo de modelos del monolito:

| Ruta bajo `--output` | Componente | Contenido |
|---|---|---|
| `template-vpc.yaml` | C02.4 | VPC, subredes, NAT Gateway y grupos de seguridad, incluida la regla de entrada del grupo de la base hacia sí mismo (TCP 5432), *añadida en la iteración 1.1.0* |
| `template-rds.yaml` | C02.4 | Secreto generado, clúster Aurora Serverless v2, instancia, RDS Proxy y su rol |
| `template-ssm.yaml` | C02.4 | Cuatro parámetros de SSM Parameter Store con la conexión |
| `DEPLOYMENT_GUIDE.md` | C02.4 | Guía de despliegue |
| `sql-portability-report.json` | C02.2 | Informe de funciones SQL no portables y `adaptation_warnings` |
| `db-layer/models/__init__.py` | C02.1 | Registro de los modelos en `Base.metadata` |
| `db-layer/models/base.py` | C02.1 | `Base = declarative_base()` |
| `db-layer/models/<módulo>.py` | C02.1 | Copia adaptada de cada archivo de modelos (4 para el monolito de referencia) |
| `db-layer/connection.py` | C02.1 | Referencia de conexión por RDS Proxy y Secrets Manager |
| `alembic/alembic.ini` | C02.3 | Configuración de Alembic |
| `alembic/env.py` | C02.3 | Entorno de Alembic (`DATABASE_URL` y modo `--sql`) |
| `alembic/script.py.mako` | C02.3 | Plantilla de revisiones nuevas |
| `alembic/versions/0001_initial.py` | C02.3 | Revisión inicial del esquema |

---

### C02.6 — Fixture de PostgreSQL de prueba (`skills/_test_support/postgres.py`)

**Responsabilidad:** dar a las pruebas una base PostgreSQL real (PostgreSQL_Prueba) para ejercitar la capa de persistencia. No forma parte del Skill instalado: vive en el soporte de pruebas del repositorio y ningún script del Skill la importa ni se conecta a ella.

- **Imagen.** Una sola constante, `POSTGRES_IMAGE = "postgres:15.4"` (D-10). El servicio de la integración continua declara la misma imagen y `test_ci_postgres_image_matches.py` compara la imagen del flujo con la constante y la versión mayor con la de `EngineVersion`.
- **Obtención de la base.** Si existe la variable `POSTGRES_TEST_URL` (servicio de la integración continua), se usa esa base. Si no, el fixture crea un contenedor Docker desechable con contraseña generada y puerto aleatorio en `127.0.0.1`, y siempre lo elimina al terminar, aunque las pruebas fallen. Usa el CLI de Docker por `subprocess`, sin dependencias nuevas.
- **Precondición de Docker.** Antes de crear el contenedor ejecuta `docker ps` y distingue tres estados: CLI ausente, CLI presente con el motor sin iniciar y motor en ejecución. En los dos primeros las pruebas marcadas `postgres` se omiten con un motivo que nombra la causa y la acción (por ejemplo, iniciar Docker Desktop y comprobar `docker ps`).
- **Política de omisión.** Con `CI_REQUIRE_POSTGRES=1`, la falta de PostgreSQL es un fallo y no una omisión. El trabajo de Linux de la integración continua lo fija; el de Windows no define `POSTGRES_TEST_URL` ni esa variable, porque los ejecutores de Windows no admiten servicios de contenedores de Linux, e informa cuántas pruebas se omitieron y por qué.
- **Fixtures.** `postgres_server` (el servidor) y `pg_database` (una base nueva por prueba, que se elimina al terminar), registrados desde el `conftest.py` de la raíz. El resumen final de pytest cuenta las pruebas `postgres` omitidas y su motivo.

---

## Data Models

### `sql-portability-report.json`

Para el monolito de referencia, con los tres formatos resueltos (el campo `_warning` va primero y su texto completo es el de la advertencia de revisión profesional):

```json
{
  "_warning": "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. ...",
  "models_detected": 5,
  "patterns": [
    {
      "file": "app/blueprints/reportes/routes.py",
      "line": 149,
      "function": "strftime",
      "kind": "func",
      "resolved": true,
      "formats": [
        { "format": "%Y-%m", "postgres": "to_char({col}, 'YYYY-MM')" },
        { "format": "%Y-%W", "postgres": "to_char({col}, 'YYYY') || '-' || lpad((((extract(doy from {col})::int - 1) + 7 - ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0')" },
        { "format": "%Y-%m-%d", "postgres": "to_char({col}, 'YYYY-MM-DD')" }
      ]
    }
  ],
  "adaptation_warnings": []
}
```

Un uso que el Generador no pudo resolver lleva `resolved: false`, `formats` vacío (o con `postgres: null` en el formato no soportado), `manual_review: true` y `manual_review_reason`, como en la tabla del componente C02.2. El campo `kind` vale `func` para `func.<nombre>(...)` y `raw_sql` para SQL crudo.

### Orden de creación del esquema del monolito de referencia

| Orden | Tabla | Claves foráneas |
|---|---|---|
| 1 | `clientes` | |
| 2 | `servicios` | |
| 3 | `usuarios` | |
| 4 | `ordenes_trabajo` | `cliente_id` hacia `clientes.id`; `tecnico_id` hacia `usuarios.id` |
| 5 | `detalles_orden` | `orden_id` hacia `ordenes_trabajo.id`; `servicio_id` hacia `servicios.id` |

`downgrade` elimina las tablas en el orden inverso: `detalles_orden`, `ordenes_trabajo`, `usuarios`, `servicios` y `clientes`.

---

## Correctness Properties

*Una propiedad es una característica o comportamiento que debe ser verdadera en todas las ejecuciones válidas de un sistema. Las propiedades actúan como puente entre especificaciones legibles por humanos y garantías de corrección verificables por máquina.*

La numeración es la de la especificación `skills-anteproyecto-compliance`, que es la que usan los docstrings de las pruebas del Skill (`Property 7`, `Property 10`...). Las referencias «Validates» usan los números de criterio de `requirements.md` de esta carpeta.

---

### Property 7: Las plantillas generadas son desplegables de verdad

*Para cualquier* opción `--db-name` y `--vpc-cidr` válida y cualquier manifiesto de prueba, cada plantilla que genera el Skill declara `Transform: AWS::Serverless-2016-10-31`, cfn-lint informa cero hallazgos de nivel Error y, si SAM_CLI está instalado, `sam validate --lint` pasa.

**Validates: Requirements 1.2, 1.7**

---

### Property 10: La adaptación de modelos preserva la forma y no depende de Flask

*Para cualquier* monolito sintético con modelos SQLAlchemy, el Skill escribe un módulo adaptado por archivo de modelos que se importa con éxito sin Flask ni Flask-SQLAlchemy disponibles, y el número de sentencias CREATE TABLE a las que compilan los modelos adaptados bajo el dialecto PostgreSQL es igual al número de modelos detectados.

**Validates: Requirements 2.1, 2.2, 2.3**

---

### Property 12: Ida y vuelta de filas en los modelos adaptados (requiere PostgreSQL_Prueba)

*Para cualquier* conjunto de filas válidas de los modelos adaptados, insertarlas en PostgreSQL_Prueba (creada con la revisión inicial), confirmarlas y leerlas con una sesión nueva produce, en cada columna, un valor igual y del mismo tipo que el insertado. Hypothesis acota los ejemplos (25) por el costo de la base real.

**Validates: Requirements 2.6**

---

### Property 13: El reemplazo de `strftime` es equivalente a SQLite (requiere PostgreSQL_Prueba)

*Para cualquier* conjunto de filas de `ordenes_trabajo` con fechas de finalización que incluyan los primeros días de enero, la expresión PostgreSQL que el informe da para cada uno de los tres formatos (`%Y-%m`, `%Y-%W` y `%Y-%m-%d`) devuelve los mismos períodos, conteos y sumas que la consulta con `func.strftime` ejecutada en SQLite en memoria sobre las mismas filas. Hypothesis acota los ejemplos (40) y un ejemplo fijo reúne las seis fechas de la tarea (`2023-01-01`, `2024-01-01`, `2024-01-07`, `2024-01-08`, `2024-12-31` y una de mitad de año).

**Validates: Requirements 2.7, 2.10**

---

### Property 14: La migración de esquema respeta las claves foráneas y es su propia inversa

*Para cualquier* conjunto de modelos, incluidos los grafos de claves foráneas sintéticos, la revisión inicial crea una tabla por modelo en un orden que respeta las dependencias (verificado en modo `--sql` y contra PostgreSQL_Prueba), `downgrade` las elimina en el orden inverso y la secuencia `upgrade`, `downgrade`, `upgrade` produce un esquema idéntico al del primer `upgrade`. La parte `--sql` usa 15 ejemplos y la parte PostgreSQL, 20 (de 1 a 3 ciclos, con `downgrade -1` o `downgrade base`).

**Validates: Requirements 3.1, 3.2, 3.3, 3.6, 3.7**

---

## Error Handling

### Errores fatales (terminan el proceso sin escribir archivos)

| Condición | Código de salida | Salida de error |
|---|---|---|
| `--db-name` o `--vpc-cidr` inválido | `4` | Mensaje que nombra la opción, el valor y la forma válida |
| El manifiesto no existe o no es válido (JSON roto o sin `metadata`, `summary`, `modules` o `lambda_layers`) | `1` | `Manifest not found` o `Error cargando manifest`, con el motivo |
| El directorio del monolito no existe | `2` | `Monolith directory not found` |
| Las claves foráneas forman un ciclo entre dos o más tablas | `3` | Mensaje que nombra las tablas del ciclo y un recorrido (`aa -> bb -> aa`), con la sugerencia de romper el ciclo en los modelos |

### Errores no fatales (la generación continúa)

| Condición | Comportamiento | Dónde se informa |
|---|---|---|
| Un archivo de modelos tiene un error de sintaxis | Queda fuera de `db-layer/models/`; los demás se adaptan | `adaptation_warnings` (regla `syntax`) |
| Un `db.` no se puede traducir, un import de Flask o de `app` no es de modelos, una clase no define `__tablename__` o un `server_default` de SQLite no tiene traducción | Se deja sin cambios en la copia | `adaptation_warnings` (reglas A1, A2, A3, A5 y A6) |
| El formato de `func.strftime` no es constante o no está soportado | Se informa sin expresión PostgreSQL para ese formato | Informe de portabilidad: `resolved: false`, `manual_review: true` y `manual_review_reason` |
| Una columna sin tipo, una clave foránea hacia una tabla que no es modelo o una tabla repetida | La revisión se escribe y se avisa (M1, M2 y M3) | Consola; `AlembicScaffolder.warnings` |
| Un archivo de la carpeta analizada tiene un error de sintaxis | El análisis de funciones SQLite lo omite | Advertencia en la consola |

### Diseño de tolerancia a fallos

`main()` no envuelve la ejecución en un `try/except` de último recurso: los errores previsibles (entradas, manifiesto, monolito y ciclo de claves foráneas) tienen su código de salida, y los errores de un archivo de modelos quedan contenidos en la adaptación de ese archivo. El Generador nunca escribe en el monolito.

---

## Testing Strategy

Las pruebas del Skill están en `skills/skill-02-persistence/scripts/tests/` y se ejecutan solas con `python -m pytest -m skill02`. Ejecutan el Generador como subproceso sobre el manifiesto versionado de `monolith/migration-manifest.json`, sin depender de la salida de otro Skill. Las bibliotecas SQLAlchemy, Alembic, psycopg2, Flask y las de pruebas solo están en `requirements-dev.txt`.

| Archivo de pruebas | Qué fija | Requisitos |
|---|---|---|
| `test_sqlite_detection.py` (heredada) | La detección AST de funciones SQLite (`func.strftime`, `db.func.strftime`, SQL crudo), lo que no marca (`strftime` de la biblioteca estándar), los directorios excluidos, el error de sintaxis como advertencia y el monolito de referencia (5 modelos, un uso en `reportes/routes.py`). No se debilitó. | 2.4, 2.5 |
| `test_s02_templates.py` | La ejecución sobre el manifiesto versionado sin depender de otro Skill; la creación de las tres plantillas con sus recursos (subredes y grupos de seguridad, Aurora Serverless v2 y RDS Proxy, parámetros de SSM importados de las exportaciones de RDS); ningún valor secreto del entorno llega a un archivo generado; cfn-lint sin errores con las opciones por defecto y con otras válidas; `Transform`; `sam validate --lint` donde hay SAM_CLI; el entorno como parámetro, sin cuenta ni región fijas; `--vpc-cidr` y `--db-name` como `Default` de sus parámetros; subredes derivadas con `!Cidr`; **Property 7**. | 1.1, 1.2, 1.4, 1.5, 1.7 |
| `test_s02_security_groups.py` | La regla de entrada del grupo de la base hacia sí mismo (TCP 5432, recurso aparte), la regla desde las Lambdas, ningún CIDR en las reglas de entrada de la base y `template-vpc.yaml` sin hallazgos de cfn-lint. | 1.1, 1.2 |
| `test_s02_reference_templates_in_sync.py` | Cada plantilla de referencia de `templates/` es idéntica, byte a byte, a la que genera el Generador con las opciones por defecto. | 1.14 |
| `test_s02_cli_inputs.py` | La validación de `--db-name` y `--vpc-cidr`, el código 4 sin archivos, los valores límite válidos y la ida y vuelta de todo nombre y CIDR válido hasta la plantilla (Hypothesis); la plantilla de RDS sin parámetros de credenciales, con el secreto generado y leído por referencia dinámica; las tres plantillas sin hallazgos de cfn-lint de ningún nivel; y la versión del motor, una 15.x que no es la retirada 15.4. | 1.2, 1.6, 1.8, 1.9 |
| `test_s02_deployment_guide.py` | La guía: ninguna sentencia IAM concede `rds-db:connect`; `secretsmanager:GetSecretValue` sobre el ARN concreto del secreto; sin `Resource: '*'` fuera de la lista versionada; `alembic upgrade head` y `downgrade -1` (el comando en línea) desde un equipo con acceso a la VPC, con `DATABASE_URL` hacia el RDS Proxy o el clúster; el procedimiento de datos como recomendación manual y la declaración de que el Skill no mueve datos; la advertencia de revisión y la nota de servicios propietarios; sin región, cuenta ni entorno fijos en los comandos; dos ejecuciones iguales salvo `Fecha de generación:`. | 1.7, 1.11, 1.12, 1.13, 3.4, 3.5 |
| `test_s02_models.py` | Importación de `db-layer/models` con `flask` y `flask_sqlalchemy` bloqueados; CREATE TABLE compilado con el dialecto PostgreSQL sin servidor, con 5 tablas para el monolito de referencia; hashes del monolito sin cambios; reglas A1 a A6 con modelos sintéticos; `adaptation_warnings` vacía para el monolito de referencia; **Property 10**. | 2.1 a 2.5, 2.9 |
| `test_s02_portability_report.py` | La estructura del informe, el uso de la línea 149 resuelto con tres formatos y 5 modelos, la tabla de D-12 en `translate_format`, `%W` sin `WW` ni `IW`, los formatos no soportados y no constantes con `manual_review`. | 2.4, 2.5, 2.10, 2.11 |
| `test_s02_alembic_scaffold.py` | Pruebas unitarias de `AlembicScaffolder`: `server_default` (A5), claves primarias, foráneas, únicas e índices, tipo deducido de la clave foránea, identificadores largos, ciclos, avisos M1 a M3, UTF-8 sin BOM con LF y solo biblioteca estándar. | 3.1, 3.2, 3.4, 3.12 |
| `test_s02_alembic_selfref.py` | La tabla autorreferenciada: no es ciclo, su clave foránea va dentro de su `op.create_table`, `downgrade` en orden inverso, orden determinista, y `upgrade` y `downgrade` con PostgreSQL_Prueba. | 3.2, 3.3, 3.11 |
| `test_s02_alembic.py` | Con Alembic real en modo `--sql` y sin `DATABASE_URL`: el entorno de los cuatro archivos, `upgrade head` con un CREATE TABLE por modelo en un orden que respeta las claves foráneas y con las claves primarias y foráneas de los modelos, y `downgrade head:base` en el orden inverso; el ciclo de claves foráneas termina con código 3 y un mensaje que nombra las tablas; la generación con la red bloqueada no abre conexiones ni ejecuta Alembic; **Property 14** (parte `--sql`, grafos generados con Hypothesis). | 3.1 a 3.4, 3.12 |
| `test_s02_postgres.py` (marcador `postgres`) | Contra PostgreSQL_Prueba: `upgrade` crea 5 tablas con claves primarias y foráneas iguales a las de los modelos adaptados; `downgrade` no deja tablas; ciclo `upgrade`, `downgrade`, `upgrade` con esquema igual (**Property 14**, parte PostgreSQL); ida y vuelta de filas (**Property 12**); equivalencia de los tres formatos de `strftime` frente a SQLite con fechas de enero (**Property 13**) y su prueba de contraste con `to_char(c, 'YYYY-WW')`. | 2.6, 2.7, 3.6, 3.7 |

Pruebas transversales de `skills/_test_support/` que también ejecutan este Skill: independencia entre Skills (`test_independence.py`), determinismo (`test_determinism.py`), salida declarada igual a salida creada (`test_docs_match_outputs.py`), política de salida de plantillas, guías e informes (`test_generated_output_policy.py`), plantillas de referencia (`test_reference_templates.py`), ausencia de red y de AWS durante la generación (`test_no_network_no_aws.py`), esta especificación (`test_spec_per_skill.py`), la imagen de PostgreSQL de la integración continua (`test_ci_postgres_image_matches.py`) y la precondición de Docker del fixture (`test_docker_precondition.py`).

**Cobertura pendiente.** Los códigos de salida 1 y 2 (criterio 1.10 de `requirements.md`) se comprobaron ejecutando el Generador con un manifiesto inexistente, con un manifiesto sin las claves requeridas y con un monolito inexistente, y en los tres casos no se escribió ningún archivo. La suite todavía no tiene una prueba automatizada propia de esos dos códigos; los códigos 3 y 4 sí la tienen (`test_s02_alembic.py` y `test_s02_cli_inputs.py`).

### Pruebas basadas en propiedades con `hypothesis`

Las propiedades usan `hypothesis` con un número de ejemplos acotado por el costo de cada ejemplo, que ejecuta el Generador, cfn-lint, Alembic o una base real: la Property 7 usa 15 ejemplos, la 10 usa 15, la 12 usa 25, la 13 usa 40 y la 14 usa 15 en modo `--sql` y 20 contra PostgreSQL_Prueba. Los ejemplos fijos (`@example`) se ejecutan además de los generados. Cada archivo de pruebas incluye controles que no dependen del Skill (generadores que llegan a los límites, comparadores que detectan una diferencia a mano) para que las pruebas sobre la salida real no pasen en vacío.

### Pruebas con PostgreSQL real

Las pruebas marcadas `postgres` usan PostgreSQL_Prueba (C02.6). Sin motor de Docker ni `POSTGRES_TEST_URL` se omiten con un motivo explícito, no se cuentan como aprobadas y el resumen de pytest informa cuántas se omitieron. En la integración continua de Linux, `CI_REQUIRE_POSTGRES=1` convierte la omisión en fallo. Que se ejecuten de verdad (0 omitidas) es parte de la puerta de salida del Skill.

---

## Relación con Kiro

Esta sección cierra para el Skill 02 la tabla T2 de `design.md` de la especificación `skills-anteproyecto-compliance` (R24.5; OE2, FAS-2). Los archivos citados existen en `.kiro/steering/` y en `.kiro/hooks/`. No modifica el diseño descrito arriba.

| Elemento | Qué acompaña al Skill 02 | Motivo |
|---|---|---|
| Steering | `.kiro/steering/skills-development.md`, `.kiro/steering/project-context.md` y `.kiro/steering/monolith-reference.md` | Fijan las reglas que el agente sigue al editar el Skill 02, las restricciones de alcance del proyecto y el monolito de referencia sobre el que se prueba. |
| Hooks | `validate-sam-templates.json` y `python-script-lint.json`, además de `validate-skill-md.json` y `gap-coverage-check.json` | Automatizan durante el desarrollo la validación de las plantillas SAM, la calidad y la privacidad de los scripts, el formato del `SKILL.md` y la cobertura de brechas. |
| Powers | No se empaqueta como Power. | Un Power agrupa Skills, servidores MCP y steering. El Skill 02 no usa ningún servidor MCP porque solo lee el monolito y escribe archivos locales, sin red, sin base de datos y sin servicios de AWS. |

### Steering

- `.kiro/steering/skills-development.md`: formato obligatorio del `SKILL.md` (frontmatter, secciones «Cuándo activar este Skill» e «Instrucciones para el agente», uso de `<SKILL_DIR>` en los comandos), estructura de carpetas de un Skill (`scripts/`, `templates/` y `README.md`) y las responsabilidades del Skill 02 (sección «Skill 2: Migrador de Persistencia»).
- `.kiro/steering/project-context.md`: objetivo del proyecto, las brechas de la capa de persistencia que el Skill cierra, los servicios AWS objetivo (Aurora Serverless v2, RDS Proxy y SSM Parameter Store), IaC con AWS SAM exclusivamente y las restricciones de alcance (solo monolitos Python con Flask y SQLAlchemy, solo AWS, los Skills no refactorizan la lógica de negocio).
- `.kiro/steering/monolith-reference.md`: el monolito de referencia *Taller PyME* y sus modelos de datos, que son el caso canónico de prueba del Skill.
- **Ajuste pendiente.** La sección «Skill 2» de `skills-development.md` describe una versión anterior del Skill: nombra `templates/rds-infrastructure.yaml`, una «Lambda de inicialización de BD» y la adaptación `strftime` a `func.to_char()`, que el Skill no produce. Este spec prevalece: el Skill genera `template-vpc.yaml`, `template-rds.yaml` y `template-ssm.yaml`, no genera ninguna función Lambda y recomienda el reemplazo de `strftime` en un informe sin reescribir el código. Corregir ese archivo de steering no forma parte de esta especificación.

### Hooks

| Hook | Evento | Qué pide al agente |
|---|---|---|
| `validate-sam-templates.json` | `fileEdited` sobre `skills/**/*.yaml` y `skills/**/*.yml` (incluye las plantillas de referencia de `templates/`) | Comprobar que la plantilla declara `Transform: AWS::Serverless-2016-10-31`, que cada recurso tiene `Type` y `Properties` correctos, que los parámetros están referenciados, que los roles IAM usan mínimo privilegio y que no hay cuenta ni región fijas. Es el hook principal del Skill 02, que genera tres plantillas. |
| `python-script-lint.json` | `fileEdited` sobre `skills/**/scripts/*.py` (incluye `generate_persistence.py`, `model_adapter.py`, `sql_portability.py` y `alembic_scaffold.py`) | Comprobar que el script no llama a servicios externos, que maneja los errores de parseo del AST, que su salida es serializable, que tiene docstring y que es compatible con Python 3.9+. El `connection.py` que el Skill escribe llama a Secrets Manager cuando una función Lambda lo ejecuta; el Generador no lo ejecuta ni lo importa. |
| `validate-skill-md.json` | `fileEdited` sobre `skills/**/SKILL.md` | Comprobar el estándar agentskills.io del `SKILL.md` del Skill 02 con `python -m pytest skills/_test_support/test_skill_format.py`. |
| `gap-coverage-check.json` | `postTaskExecution` | Comprobar que el resultado cubre las brechas del Skill (GAP-04, GAP-05, GAP-06, GAP-07 y GAP-12) y documentar las pendientes en el `README.md` del Skill. Hoy lee `monolith/serverless_taller/GAP_ANALYSIS.md`; que lea también `docs/MATRIZ_BRECHAS.json` corresponde a la tarea 19.8 de `skills-anteproyecto-compliance` y esta especificación no lo realiza. |

### Powers

El Skill 02 no se empaqueta como Power. El motivo es que un Power agrupa Skills, servidores MCP y steering, y este Skill no usa ningún servidor MCP: el Generador solo lee archivos del monolito con `ast` y la biblioteca estándar y escribe archivos locales, sin conexiones de red, de base de datos ni de AWS. Se entrega como Skill instalable, copiando `skills/skill-02-persistence/` a `.kiro/skills/` o importándolo desde el repositorio de GitHub (RES-6). Si el usuario quiere un Power, puede copiar esa carpeta sin cambios dentro de él.

---

## Cambios de la versión 1.1.0

Esta sección registra lo que cambia entre la versión 1.0.0 del Skill y la versión 1.1.0, que es la que describe este documento y la que declara `metadata.version` del `SKILL.md`. La versión 1.0.0 escribía solo `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md`, y su `SKILL.md` declaraba salidas que el script no creaba.

| Cambio | Antes (1.0.0) | Ahora (1.1.0) |
|---|---|---|
| Modelos adaptados (`db-layer/`) | Solo se detectaban los nombres de las clases `db.Model`; no se escribía ninguna copia. | `db-layer/models/` con una copia adaptada por archivo de modelos, `base.py`, `__init__.py` y `connection.py` (C02.1; reglas A1 a A6; D-15). |
| Informe de portabilidad | El hallazgo se imprimía en la consola y en una tabla de la guía, con `to_char()` sin mirar el formato. | `sql-portability-report.json` con el uso, los formatos resueltos y la expresión PostgreSQL de cada uno; `_warning` como primera clave y `manual_review` para lo no resuelto (C02.2; D-12). |
| Entorno Alembic | El `SKILL.md` lo declaraba y el script no lo creaba. | `alembic/` con `alembic.ini`, `env.py`, `script.py.mako` y la revisión inicial estática, con orden topológico y código 3 ante un ciclo (C02.3; D-15). |
| Plantilla SSM | El `SKILL.md` declaraba `config-ssm.yaml`, que no existía. | `template-ssm.yaml` con cuatro parámetros de SSM Parameter Store, solo referencias. |
| `Transform` SAM | Ninguna plantilla lo declaraba. | Las tres plantillas declaran `Transform: AWS::Serverless-2016-10-31`. |
| `VpcCidr` parametrizado con `!Cidr` | El CIDR de la VPC se escribía con el valor de `--vpc-cidr` y las cuatro subredes tenían CIDR fijos: con un CIDR distinto del por defecto, cfn-lint daba errores y el despliegue habría fallado. | Parámetro `VpcCidr` (con `--vpc-cidr` como `Default`) y subredes derivadas con `!Cidr`. |
| Secreto generado | La plantilla recibía `DBUsername` y `DBPassword` como parámetros, y la guía sugería `DBUsername=admin`, palabra reservada de Aurora PostgreSQL. | El stack genera el secreto (`GenerateSecretString`, referencias dinámicas y `SecretTargetAttachment`); el usuario es `dbadmin`; no hay parámetros de credenciales. |
| Rol del RDS Proxy | Usaba la política administrada `AmazonRDSProxyExecutionRole`, que no existe en AWS. | Una política propia que concede solo `secretsmanager:GetSecretValue` sobre el secreto. |
| Versión del motor | `EngineVersion: '15.4'`, que AWS ya no ofrece en `us-east-1`. | `EngineVersion: '15.19'` (H-1); la guía explica cómo revisarla antes de cada despliegue. |
| Regla del grupo de seguridad | El grupo de la base solo admitía tráfico desde las Lambdas, aunque el RDS Proxy y el clúster lo comparten. | Regla de entrada del grupo hacia sí mismo (TCP 5432), recurso `RDSSecurityGroupSelfIngress` (H-8). |
| Validación de entradas y código 4 | `--db-name` y `--vpc-cidr` se escribían en las plantillas sin validar. | Validación antes de escribir nada; un valor inválido termina con código 4. El código 3, que el docstring documentaba como «error de escritura» sin que nada lo produjera, pasa a ser el ciclo de claves foráneas. |
| Guía sin `rds-db:connect` | La política de la guía concedía `rds-db:connect` sobre `Resource: '*'`, que además no sirve con `IAMAuth: DISABLED`. | `secretsmanager:GetSecretValue` sobre el ARN del secreto; la guía documenta el orden de despliegue, Alembic desde un equipo con acceso a la VPC y el comando de revisión de la versión del motor. |
| Determinismo | La guía escribía la fecha en una línea `**Generado:** <fecha>`, que no empieza por el prefijo que la prueba de determinismo ignora. | Las únicas líneas variables empiezan por `Fecha de generación:` (D-16); archivos en UTF-8 sin BOM con LF. |
| Bloque común `common:professional-review` | Sin advertencia de revisión profesional ni nota de servicios propietarios. | Bloque común copiado entre los marcadores `# BEGIN common:professional-review` y `# END common:professional-review` (D-18): advertencia en cada plantilla, en la guía y en el informe, y nota de dependencia en la guía. |
| Plantillas de referencia | La carpeta `templates/` no existía en el repositorio. | `templates/template-vpc.reference.yaml`, `template-rds.reference.yaml` y `template-ssm.reference.yaml`, generadas con el script, validadas con cfn-lint y comparadas byte a byte con su salida. |

Lo que no cambia: la detección de funciones SQLite por AST (`ModelAnalyzer`, con su firma y sus claves de resultado) y su prueba heredada `test_sqlite_detection.py`; la lectura del manifiesto tolerante a BOM; y el alcance del Skill (no se conecta a ninguna base, no ejecuta Alembic, no migra datos ni reescribe consultas).
