---
name: skill-01-analyzer
description: "Analiza estáticamente un monolito Flask mediante AST y genera migration-manifest.json con la recomendación de destino AWS por endpoint, anti-patrones detectados y secuencia de migración Strangler Fig. Úsalo cuando el usuario pida: \"analizar monolito\", \"migrar a serverless\", \"analizar flask\", \"generar manifiesto de migración\", \"detectar anti-patrones\", \"analyze monolith\", \"serverless migration\"."
metadata:
  version: "1.1.0"
  author: "Luis Gerardo Sánchez Ordóñez"
  tags: "aws, serverless, migration, flask, analyzer, ast"
---

# Skill 01 — Analizador de Monolito Flask

## Cuándo activar este Skill

Activa este Skill cuando el desarrollador necesite alguna de las siguientes acciones:

- Analizar un monolito Flask para planificar su migración a serverless en AWS
- Generar el `migration-manifest.json` que será consumido por los Skills 02 al 05
- Detectar anti-patrones de migración serverless en el código fuente Flask (blacklist en memoria, uploads a filesystem, `strftime` SQLite, etc.)
- Obtener la recomendación de destino de cómputo AWS (Lambda / Fargate / App Runner) para cada endpoint
- Obtener el patrón de diseño recomendado (capas simples o arquitectura hexagonal) para cada endpoint
- Iniciar el pipeline completo de migración con los 5 Skills
- Conocer la secuencia óptima de migración siguiendo el patrón Strangler Fig

**Palabras clave que activan este Skill:** "analizar", "migrar", "monolito", "serverless", "lambda", "manifiesto", "anti-patrones", "Strangler Fig", "analyze", "migration manifest", "flask migration"

---

## Alcance del Skill

**Qué hace:**

- Analiza estáticamente, mediante el árbol de sintaxis abstracta (AST), el código Python de un monolito Flask con SQLAlchemy y escribe `migration-manifest.json`.
- Recomienda por endpoint el destino de cómputo AWS (Lambda, Fargate o App Runner) y registra la regla que produjo cada destino.
- Recomienda por endpoint el patrón de diseño (capas simples o hexagonal) según su complejidad de migración.
- Detecta siete anti-patrones de migración serverless y los enlaza con su brecha cuando la tienen.
- Propone la secuencia de migración Strangler Fig y las Lambda Layers.

**Qué no hace:**

- No ejecuta ni importa el código analizado, no abre conexiones de red y no transmite el código a ningún servicio.
- No modifica ningún archivo del monolito: el único archivo que escribe es el manifiesto.
- No genera infraestructura como código, no despliega y no invoca la CLI de AWS. Eso lo hacen los Skills 02 al 05 a partir del manifiesto.
- No refactoriza la lógica de negocio y no migra datos.

---

## Instrucciones para el agente

> **Rutas:** `<SKILL_DIR>` es la carpeta donde está instalado este Skill (`.kiro/skills/skill-01-analyzer/` en el workspace, o `~/.kiro/skills/skill-01-analyzer/` si es global). Los comandos se ejecutan desde la raíz del proyecto del usuario.


Sigue estos pasos en orden cuando se active el Skill:

### Paso 1 — Localizar el directorio del monolito

Determina la ruta del directorio raíz del monolito Flask:

1. Si el usuario especificó una ruta explícita, usa esa ruta.
2. Si no, busca el directorio `monolith/` en la raíz del workspace actual.
3. Si no existe `monolith/`, pregunta al usuario: "¿Cuál es la ruta al directorio raíz de tu aplicación Flask?"

### Paso 2 — Ejecutar el Analizador

Ejecuta el script desde la raíz del workspace:

```bash
python <SKILL_DIR>/scripts/analyze_monolith.py --path <ruta_al_monolito>
```

Si el usuario desea un destino personalizado para el manifiesto:

```bash
python <SKILL_DIR>/scripts/analyze_monolith.py --path <ruta_al_monolito> --output <ruta_manifiesto.json>
```

Si el usuario necesita que dos ejecuciones sobre el mismo monolito produzcan archivos idénticos, fija la marca de tiempo `metadata.analyzed_at` con `--analyzed-at` (fecha ISO 8601, por ejemplo `2026-01-01T00:00:00+00:00`) o con la variable de entorno `SOURCE_DATE_EPOCH` (segundos Unix). La opción tiene prioridad sobre la variable:

```bash
python <SKILL_DIR>/scripts/analyze_monolith.py --path <ruta_al_monolito> --analyzed-at <fecha_ISO_8601>
```

Verifica que el proceso termina con código de salida `0`. Interpreta los demás códigos así:

- `1`: el directorio indicado en `--path` no existe o no es un directorio.
- `2`: no se escribió ningún manifiesto, porque el directorio no tiene blueprints Flask (`NO_BLUEPRINTS_FOUND`) o porque los blueprints no definen ningún endpoint (`NO_ENDPOINTS_FOUND`). El mensaje del JSON de error por `stderr` y su lista `warnings` nombran la restricción «solo monolitos Python con Flask y SQLAlchemy». Informa al usuario de que este Skill no cubre ese proyecto.
- `3`: no se pudo escribir el manifiesto, ni en la ruta indicada ni en el directorio de trabajo.
- `4`: el valor de `--analyzed-at` o de `SOURCE_DATE_EPOCH` no es una fecha válida (`INVALID_ANALYZED_AT` por `stderr`). No se analiza nada ni se escribe el manifiesto.

### Paso 3 — Leer el manifiesto generado

Lee el archivo `migration-manifest.json` producido (ubicado por defecto en el directorio raíz del monolito) usando las herramientas de lectura de archivos disponibles.

El primer campo del objeto raíz es `_warning`: la advertencia de que un profesional debe revisar el contenido antes de aplicarlo en un entorno productivo. Transmítesela al desarrollador junto con el resumen.

### Paso 4 — Presentar el resumen al desarrollador

Presenta la siguiente información de forma estructurada y legible:

1. **Total de endpoints descubiertos** — número entero de `summary.total_endpoints`

2. **Distribución por módulo** — tabla con columnas: Módulo | Endpoints | Cohesión | Aislamiento, usando los datos de `modules[*].{name, endpoints.length, cohesion, isolation}`

3. **Anti-patrones detectados** — lista de anti-patrones encontrados con su código, descripción breve y GAP IDs asociados, extrayendo de `modules[*].anti_patterns`. La lista `gap_ids` puede ser vacía: `AP-session-flask` no tiene brecha asociada en la Matriz de Brechas.

4. **Distribución de destino de cómputo** — tabla con: Lambda (directos) | Lambda (requieren transformación) | Fargate | App Runner, usando `summary.{lambda_candidates, requires_transformation, fargate_candidates, app_runner_candidates}`. Para cada endpoint con destino distinto de `lambda`, indica la regla que lo motivó (`compute_target_rule`).

5. **Patrón de diseño recomendado por módulo** — presenta una tabla con columnas: Módulo | `capas_simples` | `hexagonal`, con el número de endpoints de cada patrón tomado de `modules[*].pattern_summary` (el total de todo el monolito está en `summary.pattern_summary`). `capas_simples` corresponde a los endpoints de complejidad `low` y `hexagonal` (puertos y adaptadores) a los de complejidad `medium`, `high` y `very_high`; el patrón de cada endpoint está en `recommended_pattern`. El script imprime esta misma tabla en el resumen final por `stderr`.

6. **Secuencia de migración sugerida** — lista numerada de las fases de `migration_sequence[*].{phase, module, justification}`, ordenadas por acoplamiento ascendente (ver «Criterio de la secuencia de migración»)

7. **Bloqueadores críticos** — si `summary.critical_blockers > 0`, listar los endpoints con `requires_architectural_transformation: true` indicando que requieren transformación arquitectónica antes del despliegue (GAP-02: migración de uploads a S3 presigned URL)

### Paso 5 — Indicar disponibilidad del manifiesto

Informa al desarrollador que el archivo `migration-manifest.json` ha sido generado y está listo para ser consumido por los Skills 02 al 05:

- **Skill 02** (Migrador de Persistencia): usa el manifiesto + modelos SQLAlchemy para generar templates SAM con RDS Aurora Serverless v2
- **Skill 03** (Orquestador Strangler Fig): usa el manifiesto + configuración JWT para generar API Gateway + Lambda Authorizer
- **Skill 04** (Migrador de Uploads): usa los endpoints con `requires_architectural_transformation: true` para generar el flujo de presigned URLs con S3
- **Skill 05** (Validador Post-Generación): usa el manifiesto para validar la completitud del output generado

---

## Criterio de la secuencia de migración

`migration_sequence` ordena los módulos por **puntuación de acoplamiento ascendente**: la fase 1 es el módulo menos acoplado y la última fase es el más acoplado. La puntuación de un módulo es la suma de:

- 10 puntos por cada importación directa desde otro blueprint (`cross_blueprint_imports`).
- 20 puntos si su aislamiento (`isolation`) es `low` y 10 puntos si es `medium`.
- 30 puntos por cada anti-patrón de severidad `critical` en el módulo o en sus endpoints.

**Desempate:** si dos módulos tienen la misma puntuación, se ordenan alfabéticamente por nombre de módulo. Por eso, sobre la misma entrada, la secuencia es siempre la misma y no depende del orden en que se descubrieron los blueprints ni del orden del sistema de archivos (decisión P-14, confirmada por el autor).

**Relación con «de menor a mayor complejidad» (FAS-3):** el anteproyecto pide migrar los módulos «de menor a mayor complejidad». Este Skill lee esa complejidad como complejidad de acoplamiento entre módulos. Qué se ordena por qué:

- Los módulos, es decir las fases de `migration_sequence`, se ordenan por la puntuación de acoplamiento del módulo.
- `migration_complexity` (`low`, `medium`, `high`, `very_high`) es una medida distinta, calculada por endpoint. No interviene en el orden de las fases: su única consecuencia es el patrón de diseño recomendado. Un módulo con endpoints de complejidad alta puede quedar antes que otro con endpoints de complejidad baja si está menos acoplado.

---

## Heurísticas y limitaciones conocidas

El Analizador es heurístico: decide por la forma del AST y por nombres de funciones y objetos, y nunca ejecuta el código. Sus recomendaciones son orientativas; un profesional debe revisarlas antes de aplicarlas.

### Destino de cómputo de cada endpoint

`compute_target` toma exactamente uno de los valores `lambda`, `fargate` o `app_runner`. Las reglas se evalúan en este orden y decide la primera que se cumple; el campo `compute_target_rule` del endpoint guarda su nombre.

| Prioridad | `compute_target_rule` | `compute_target` | Condición |
|---|---|---|---|
| 1 | `unbounded-loop` | `fargate` | El endpoint tiene un `for` cuyo iterable es `<consulta>.all()` sin `limit` en la expresión, por ejemplo `for x in Modelo.query.all()`. Recorre una colección completa de tamaño indeterminado. |
| 2 | `temp-filesystem-state` | `fargate` | El endpoint crea directorios (`makedirs`, `mkdtemp`, `mkdir`) o abre un archivo para escribir (`open(ruta, 'w')`, `'a'`, `'wb'` o `'ab'`, con el modo como segundo argumento) y no tiene `AP-local-filesystem`. Necesita disco entre invocaciones. Abrir un archivo para leer no cuenta. |
| 3 | `readonly-public-module` | `app_runner` | TODOS los endpoints del módulo son GET públicos y ninguno tiene efectos secundarios (ver L2). |
| 4 | `default` | `lambda` | Cualquier otro caso. |

- `compute_target_rule` es `default` si y solo si el destino es `lambda`.
- Un endpoint `lambda` con `AP-local-filesystem` (subida de archivos) lleva `requires_architectural_transformation: true`: se transforma a S3 con URL prefirmada (Skill 04) y se cuenta en `summary.requires_transformation`, no en `summary.lambda_candidates`. Así se cumple el invariante I-2: `lambda_candidates + fargate_candidates + app_runner_candidates + requires_transformation = total_endpoints`.

### Patrón de diseño recomendado

`recommended_pattern` depende solo de `migration_complexity` del endpoint:

| `migration_complexity` | `recommended_pattern` |
|---|---|
| `low` | `capas_simples` |
| `medium`, `high`, `very_high` | `hexagonal` |

`migration_complexity` la calcula el Analizador con reglas por precedencia: `very_high` si hay `AP-local-filesystem`; `high` si hay `AP-strftime-sqlite` o `AP-cross-blueprint`, una llamada a `notificacion_service` o un diccionario de transiciones de estados; `medium` si el endpoint usa `cache_service`, importa modelos de varios dominios o llama a `get_jwt_identity()` con lógica no trivial; `low` en los demás casos. `summary.pattern_summary` y el `pattern_summary` de cada módulo siempre llevan las dos claves (`capas_simples` y `hexagonal`) y suman, respectivamente, `total_endpoints` y el número de endpoints del módulo (invariantes I-3 e I-4).

### Cohesión y aislamiento de cada módulo

- `isolation` es `high` si `cross_blueprint_imports` del módulo está vacío, `medium` si tiene una o dos importaciones y `low` si tiene tres o más.
- `cohesion` es `low` si `cross_blueprint_imports` no está vacío. Si lo está, se cuentan los «verbos» distintos de sus funciones de ruta (el primer segmento del nombre, por ejemplo `crear` en `crear_cliente`): hasta dos da `high`, tres o cuatro da `medium` y cinco o más da `low`.

### Limitaciones conocidas

- **L1**: el bucle sin paginar solo se reconoce en la forma `for x in <consulta>.all()`. No se reconoce en una lista ya materializada (`ordenes = Orden.query.all()` y luego `for o in ordenes`), en un `while`, en una comprensión ni en una expresión generadora (`sum(o.total for o in Orden.query.all())`), ni en la iteración directa de la consulta (`for o in Orden.query.filter_by(...)`). Los recorridos acotados con `.paginate()` o con `.limit(...).all()` tampoco se marcan, a propósito. Un endpoint con una de esas formas queda en `lambda` aunque recorra una colección grande: revísalo a mano.
- **L2**: App Runner exige que TODO el módulo sea GET público sin efectos secundarios. Un solo endpoint con POST, con `jwt_required` o con efectos secundarios descalifica al módulo entero, también a sus GET públicos de solo lectura: ninguno de sus endpoints va a App Runner y quedan en `lambda`, salvo que cumplan una regla de Fargate. `_has_side_effects` decide por nombres, sin ejecutar nada. Detecta `commit` y `flush` con cualquier receptor; `add`, `merge` y `delete` sobre un receptor cuyo nombre termina en `session` (`db.session`, `session`, `db_session`); y `set`, `delete` y `clear` sobre un receptor cuyo nombre contiene `cache` (`cache_service`, `cache`). No detecta alias (`s = db.session` y luego `s.add(...)`), `Model.query.delete()` ni `.update()`, `db.session.execute(insert(...))`, otros métodos de caché como `invalidar_patron`, ni la escritura de archivos.

Cada limitación tiene al menos una prueba `test_limitation_L<n>_...` (`scripts/tests/test_s01_limitations.py` en el repositorio de desarrollo).

---

## Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: un directorio sin blueprints Flask o sin endpoints termina con código de salida `2` y no produce manifiesto.
- Solo AWS: los destinos de cómputo son Lambda, Fargate y App Runner, y el Skill no considera otros proveedores.
- Sin refactorizar la lógica de negocio: el Skill recomienda y no modifica ni reescribe el código del monolito.
- Sin migrar datos de producción: el Skill solo lee el código fuente y no se conecta a ninguna base de datos.

---

## Scripts y plantillas de referencia

**Script que invoca** (único): `<SKILL_DIR>/scripts/analyze_monolith.py`, con las opciones `--path` (obligatoria), `--output` y `--analyzed-at`. Usa solo la biblioteca estándar de Python.

**Plantillas de referencia** (`<SKILL_DIR>/templates/`):

- `migration-manifest.schema.json`: esquema JSON del manifiesto, el contrato entre este Skill y los Skills 02 al 05. Cierra los campos de cada objeto con `additionalProperties: false` y fija los valores permitidos de `compute_target`, `compute_target_rule`, `migration_complexity` y `recommended_pattern`.
- `migration-manifest.example.json`: manifiesto mínimo de ejemplo (un módulo y dos endpoints) con todos los campos, incluidos `_warning`, `compute_target_rule`, `recommended_pattern` y `pattern_summary`.

El Skill no genera infraestructura como código, así que no hay plantillas de CloudFormation.

---

## Prerrequisitos

- Python 3.9 o superior instalado en el sistema
- El monolito Flask debe estar accesible en el sistema de archivos local del workspace
- No se requieren dependencias adicionales (`pip install`) para el caso de uso básico — el script utiliza únicamente módulos de la biblioteca estándar de Python
- El análisis opera completamente en memoria local: ningún fragmento del código fuente del monolito es transmitido a servicios externos

---

## Output generado

- **`migration-manifest.json`**: archivo JSON con indentación de 2 espacios, escrito en el directorio raíz del monolito analizado (o en la ruta especificada con `--output`)

El Skill no crea ningún otro archivo y no modifica ningún otro archivo del monolito.
