# Skill 01 — Analizador de Monolito Flask

**Versión:** 1.1.0  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  

---

## Descripción

El Skill 01 examina el código fuente de un monolito Flask mediante análisis estático del Árbol de Sintaxis Abstracta (AST) y produce el archivo **`migration-manifest.json`** — el contrato de datos que los Skills 02 al 05 consumen como insumo para generar la infraestructura serverless en AWS. Por cada endpoint recomienda el destino de cómputo (Lambda, Fargate o App Runner) junto con la regla que lo motivó, y el patrón de diseño (capas simples o hexagonal).

El análisis opera **exclusivamente en memoria local**: ningún fragmento del código fuente es transmitido a servicios externos. Usa únicamente módulos de la biblioteca estándar de Python (`ast`, `os`, `json`, `pathlib`, `re`, `datetime`, `argparse`).

### ¿Qué es `migration-manifest.json`?

Es un archivo JSON que describe:

| Sección | Contenido |
|---|---|
| `_warning` | Primera clave del objeto raíz: advertencia de que un profesional debe revisar el manifiesto antes de aplicarlo en un entorno productivo |
| `metadata` | Fecha de análisis, ruta del monolito, versión del analizador, advertencias |
| `modules` | Cada blueprint Flask con sus endpoints (destino de cómputo y regla que lo motivó, complejidad, patrón de diseño recomendado, anti-patrones), cohesión, aislamiento y número de endpoints por patrón de diseño |
| `lambda_layers` | Lambda Layers recomendadas derivadas del análisis de dependencias compartidas |
| `migration_sequence` | Secuencia de migración por fases siguiendo el patrón Strangler Fig, ordenada por acoplamiento ascendente |
| `services` | Módulos de servicio (`*_service.py`) con sus anti-patrones de nivel módulo, p. ej. singletons con estado en memoria |
| `summary` | Contadores agregados: total de endpoints, candidatos por destino de cómputo, bloqueadores críticos, endpoints por patrón de diseño |

---

## Instalación

### En Kiro IDE (nivel de workspace)

Copia el directorio del Skill al directorio de Skills del workspace:

```bash
# Desde la raíz del workspace
cp -r skills/skill-01-analyzer .kiro/skills/
```

O bien, si el directorio ya está en `skills/skill-01-analyzer/` dentro del workspace, Kiro lo detecta automáticamente al leer `SKILL.md`.

### Verificar instalación

Abre Kiro IDE y escribe en el chat: "analizar monolito". Kiro debe reconocer el trigger y activar el Skill.

---

## Uso desde Kiro IDE

El Skill se activa por lenguaje natural. Ejemplos de prompts que lo disparan:

```
"Analiza el monolito Flask en monolith/"
"Genera el manifiesto de migración para comenzar la migración a serverless"
"Detecta anti-patrones de migración en mi aplicación Flask"
"Quiero migrar mi monolito a AWS Lambda, ¿por dónde empiezo?"
"Analiza el monolito y dame la secuencia de migración Strangler Fig"
```

El agente ejecutará el script automáticamente, leerá el manifiesto generado y presentará un resumen estructurado con los hallazgos, incluida la tabla del patrón de diseño recomendado por módulo.

---

## Uso desde terminal

### Caso básico — analizar el monolito de referencia

```bash
python skills/skill-01-analyzer/scripts/analyze_monolith.py --path monolith/
```

El manifiesto se escribe en `monolith/migration-manifest.json`.

### Especificar ruta de salida personalizada

```bash
python skills/skill-01-analyzer/scripts/analyze_monolith.py \
  --path /ruta/al/monolito \
  --output /ruta/manifiesto.json
```

### Manifiesto reproducible

`metadata.analyzed_at` es el único dato del manifiesto que depende del reloj. Para que dos ejecuciones sobre el mismo monolito produzcan archivos idénticos, fíjalo con `--analyzed-at` (fecha ISO 8601) o con la variable de entorno `SOURCE_DATE_EPOCH` (segundos Unix). La opción tiene prioridad sobre la variable, y un valor inválido termina con código `4` sin escribir el manifiesto.

```bash
python skills/skill-01-analyzer/scripts/analyze_monolith.py \
  --path monolith/ \
  --analyzed-at 2026-01-01T00:00:00+00:00
```

Los archivos del monolito se recorren en orden alfabético por ruta relativa y la secuencia de migración desempata por nombre de módulo, así que el resultado no depende del orden del sistema de archivos.

### Resumen por `stderr`

Al terminar, el script imprime por `stderr` los totales por destino de cómputo, los anti-patrones detectados y la tabla del patrón de diseño recomendado por módulo (la misma que el agente presenta). Para el monolito de referencia:

```
Patrón de diseño recomendado por módulo:
  Módulo        | capas_simples | hexagonal
  --------------+---------------+----------
  auth          |             3 |         2
  clientes      |             2 |         4
  servicios     |             1 |         5
  transacciones |             0 |         7
  reportes      |             0 |         5
```

### Verificar el resultado

```bash
# Ver el resumen del manifiesto
python -c "import json; m=json.load(open('monolith/migration-manifest.json')); print(json.dumps(m['summary'], indent=2))"

# Ver la secuencia de migración
python -c "import json; m=json.load(open('monolith/migration-manifest.json')); [print(f'Fase {p[\"phase\"]}: {p[\"module\"]}') for p in m['migration_sequence']]"
```

### Códigos de salida

| Código | Condición |
|---|---|
| `0` | Análisis completado exitosamente; manifiesto escrito |
| `1` | El directorio `--path` no existe (o no es un directorio) |
| `2` | No se encontraron blueprints Flask (`NO_BLUEPRINTS_FOUND`) o los blueprints no definen ningún endpoint (`NO_ENDPOINTS_FOUND`). No se escribe ningún manifiesto, y el mensaje y la lista `warnings` del JSON de error por `stderr` nombran la restricción «solo monolitos Python con Flask y SQLAlchemy» |
| `3` | Error de escritura del manifiesto (se intenta fallback a `cwd`) |
| `4` | Valor inválido de `--analyzed-at` o de `SOURCE_DATE_EPOCH` (`INVALID_ANALYZED_AT` por `stderr`); no se analiza nada ni se escribe el manifiesto |

---

## Output generado

- **`migration-manifest.json`**: archivo JSON con sangría de 2 espacios (UTF-8 sin BOM), escrito en el directorio raíz del monolito analizado o en la ruta indicada con `--output`

El Skill no crea ningún otro archivo y no modifica ningún otro archivo del monolito.

---

## Estructura del `migration-manifest.json`

El objeto raíz tiene, en este orden, las claves `_warning`, `metadata`, `summary`, `modules`, `lambda_layers`, `migration_sequence` y `services`. El esquema JSON del manifiesto está en `templates/migration-manifest.schema.json` y un manifiesto mínimo de ejemplo en `templates/migration-manifest.example.json`.

### `_warning`

Primera clave del objeto raíz. Lleva la advertencia de revisión profesional: «ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.»

### `metadata`

```json
{
  "analyzed_at": "2026-08-01T10:30:00+00:00",
  "monolith_path": "/workspace/monolith",
  "total_endpoints": 29,
  "analyzer_version": "1.1.0",
  "skill_version": "1.1.0",
  "warnings": []
}
```

`monolith_path` guarda la ruta tal como se pasó en `--path`, sin resolverla: con `--path /workspace/monolith` vale `/workspace/monolith` y con `--path monolith` vale `monolith`.

### `modules`

Array de objetos, uno por blueprint Flask. Cada objeto contiene:

- `name`: nombre del módulo (p. ej., `"auth"`)
- `url_prefix`: prefijo URL (p. ej., `"/api/auth"`)
- `cohesion`: `"high"` | `"medium"` | `"low"`
- `isolation`: `"high"` | `"medium"` | `"low"`
- `cross_blueprint_imports`: array de dependencias entre blueprints (p. ej., `"transacciones → clientes"`)
- `pattern_summary`: número de endpoints del módulo por patrón de diseño, con las dos claves siempre presentes (`{"capas_simples": 3, "hexagonal": 2}`); la suma es el número de endpoints del módulo
- `endpoints`: array de endpoints (ver estructura de endpoint abajo)

**Estructura de un endpoint:**

```json
{
  "id": "transacciones.subir_adjunto",
  "method": "POST",
  "path": "/api/transacciones/{orden_id}/adjunto",
  "auth_required": true,
  "admin_required": false,
  "compute_target": "lambda",
  "compute_target_rule": "default",
  "migration_complexity": "very_high",
  "recommended_pattern": "hexagonal",
  "requires_architectural_transformation": true,
  "anti_patterns": [
    {
      "code": "AP-local-filesystem",
      "description": "Almacenamiento de archivos en el sistema de archivos local del servidor. Incompatible con el almacenamiento efímero de AWS Lambda. Requiere migración a Amazon S3 con flujo de presigned URL.",
      "gap_ids": ["GAP-02"],
      "severity": "critical",
      "location": "función 'subir_adjunto()'"
    }
  ]
}
```

Campos de decisión del endpoint:

- `compute_target`: `"lambda"` | `"fargate"` | `"app_runner"`
- `compute_target_rule`: la regla que produjo el destino. Es `"unbounded-loop"` o `"temp-filesystem-state"` (destino `fargate`), `"readonly-public-module"` (destino `app_runner`) o `"default"` (destino `lambda`). Es `"default"` si y solo si el destino es `lambda`
- `migration_complexity`: `"low"` | `"medium"` | `"high"` | `"very_high"`
- `recommended_pattern`: `"capas_simples"` para complejidad `low`; `"hexagonal"` para `medium`, `high` y `very_high`

### `lambda_layers`

Lista de Lambda Layers recomendadas, derivada del análisis de dependencias compartidas:

```json
[
  {
    "name": "taller-db-layer",
    "description": "Modelos SQLAlchemy refactorizados e inicialización de conexión a RDS Proxy",
    "consumed_by": ["auth", "clientes", "servicios", "transacciones", "reportes"]
  }
]
```

### `migration_sequence`

Fases de migración ordenadas por puntuación de acoplamiento ascendente, con desempate por nombre de módulo (patrón Strangler Fig):

```json
[
  {
    "phase": 1,
    "module": "servicios",
    "justification": "Menor acoplamiento; 3 endpoints públicos permiten validación sin autenticación",
    "prerequisites": ["taller-db-layer", "taller-utils-layer"]
  }
]
```

**Criterio.** La puntuación de un módulo suma 10 puntos por cada importación desde otro blueprint (`cross_blueprint_imports`), 20 si su aislamiento es `low` (10 si es `medium`) y 30 por cada anti-patrón crítico. La fase 1 es el módulo con la menor puntuación; si dos módulos empatan, va primero el de nombre alfabéticamente menor (decisión P-14). Eso es lo que el Skill entiende por «de menor a mayor complejidad» (FAS-3): complejidad de acoplamiento entre módulos. No es la `migration_complexity` de cada endpoint, que no interviene en el orden de las fases y solo determina el patrón de diseño recomendado. El detalle está en la sección «Criterio de la secuencia de migración» de `SKILL.md`.

### `summary`

```json
{
  "total_endpoints": 29,
  "lambda_candidates": 28,
  "fargate_candidates": 0,
  "app_runner_candidates": 0,
  "requires_transformation": 1,
  "critical_blockers": 1,
  "anti_pattern_summary": {
    "AP-token-blacklist": 5,
    "AP-session-flask": 2,
    "AP-cross-blueprint": 12,
    "AP-order-num-ts": 2,
    "AP-local-filesystem": 1,
    "AP-strftime-sqlite": 1,
    "AP-in-memory-singleton": 2
  },
  "pattern_summary": {
    "capas_simples": 6,
    "hexagonal": 23
  }
}
```

**Invariantes verificables:**

```
summary.total_endpoints == Σ len(módulo.endpoints) para todo módulo   [I-1]
lambda_candidates + fargate_candidates + app_runner_candidates + requires_transformation == total_endpoints   [I-2]
Σ summary.pattern_summary == total_endpoints   [I-3]
Σ módulo.pattern_summary == len(módulo.endpoints) para todo módulo   [I-4]
```

---

## Anti-patrones detectados

El Analizador detecta los siguientes anti-patrones que bloquean o dificultan la migración a serverless:

| Código | Descripción | GAP ID | Severidad |
|---|---|---|---|
| `AP-local-filesystem` | Almacenamiento de archivos en el sistema de archivos local del servidor (`archivo.save(ruta)`, `os.path.join(UPLOAD_FOLDER, ...)`) | GAP-02 | critical |
| `AP-token-blacklist` | Lista negra de tokens JWT almacenada en un `set()` en memoria del proceso (`_tokens_revocados = set()`) | GAP-03 | high |
| `AP-strftime-sqlite` | Uso de `func.strftime()` de SQLAlchemy, función exclusiva del dialecto SQLite, incompatible con PostgreSQL/Aurora | GAP-04 | high |
| `AP-session-flask` | Uso de `session[...]` de Flask como mecanismo de autenticación, incompatible con el modelo stateless de Lambda | — (sin brecha asociada) | medium |
| `AP-order-num-ts` | Generación de identificadores únicos basada en `datetime.utcnow()`, susceptible a colisiones bajo concurrencia | GAP-14 | medium |
| `AP-cross-blueprint` | Importación directa entre blueprints (`from app.blueprints.A.routes import func`), genera acoplamiento lateral incompatible con Lambdas independientes | — | high |
| `AP-in-memory-singleton` | Singletons o estado compartido en memoria del proceso (p. ej., `CacheService`, `_cache = {}`) incompatibles con el modelo multi-instancia de Lambda | — | medium |

`AP-session-flask` no tiene brecha asociada en la Matriz de Brechas (`gap_ids: []`): GAP-06 es «VPC y cold start de ElastiCache» y ninguna de las 14 brechas trata de la sesión de Flask.

### Recomendaciones de remediación

| Anti-patrón | Remediación serverless |
|---|---|
| `AP-local-filesystem` | Migrar a flujo de S3 presigned URL (Skill 04) |
| `AP-token-blacklist` | Reemplazar `set()` con tabla DynamoDB para blacklist fail-closed (Skill 03) |
| `AP-strftime-sqlite` | Reemplazar `func.strftime` por `func.to_char` para PostgreSQL (Skill 02) |
| `AP-session-flask` | Eliminar uso de `session[]`; usar exclusivamente JWT stateless |
| `AP-order-num-ts` | Reemplazar `datetime.utcnow()` con `uuid.uuid4()` para identificadores únicos |
| `AP-cross-blueprint` | Mover funciones compartidas a Lambda Layer (`taller-utils-layer`) |
| `AP-in-memory-singleton` | Reemplazar con ElastiCache, DynamoDB o instanciación por invocación |

---

## Heurísticas y limitaciones conocidas

El Analizador es heurístico: decide por la forma del AST y por nombres de funciones y objetos, y nunca ejecuta el código. Sus recomendaciones son orientativas; un profesional debe revisarlas antes de aplicarlas. `SKILL.md` contiene la misma descripción para el agente.

### Destino de cómputo de cada endpoint

Las reglas se evalúan en este orden y decide la primera que se cumple; `compute_target_rule` guarda su nombre.

| Prioridad | `compute_target_rule` | `compute_target` | Condición |
|---|---|---|---|
| 1 | `unbounded-loop` | `fargate` | El endpoint tiene un `for` cuyo iterable es `<consulta>.all()` sin `limit` en la expresión, por ejemplo `for x in Modelo.query.all()` |
| 2 | `temp-filesystem-state` | `fargate` | El endpoint crea directorios (`makedirs`, `mkdtemp`, `mkdir`) o abre un archivo para escribir (`open(ruta, 'w')`, `'a'`, `'wb'` o `'ab'`, con el modo como segundo argumento) y no tiene `AP-local-filesystem`. Abrir para leer no cuenta |
| 3 | `readonly-public-module` | `app_runner` | TODOS los endpoints del módulo son GET públicos y ninguno tiene efectos secundarios (ver L2) |
| 4 | `default` | `lambda` | Cualquier otro caso |

Un endpoint `lambda` con `AP-local-filesystem` (subida de archivos) lleva `requires_architectural_transformation: true` y se cuenta en `summary.requires_transformation`, no en `summary.lambda_candidates`.

### Patrón de diseño recomendado

`recommended_pattern` depende solo de `migration_complexity`: `low` da `capas_simples`; `medium`, `high` y `very_high` dan `hexagonal`. El Analizador calcula `migration_complexity` con reglas por precedencia: `very_high` si hay `AP-local-filesystem`; `high` si hay `AP-strftime-sqlite` o `AP-cross-blueprint`, una llamada a `notificacion_service` o un diccionario de transiciones de estados; `medium` si el endpoint usa `cache_service`, importa modelos de varios dominios o llama a `get_jwt_identity()` con lógica no trivial; `low` en los demás casos.

### Cohesión y aislamiento de cada módulo

- `isolation` es `high` si `cross_blueprint_imports` del módulo está vacío, `medium` si tiene una o dos importaciones y `low` si tiene tres o más.
- `cohesion` es `low` si `cross_blueprint_imports` no está vacío. Si lo está, se cuentan los «verbos» distintos de sus funciones de ruta (el primer segmento del nombre, por ejemplo `crear` en `crear_cliente`): hasta dos da `high`, tres o cuatro da `medium` y cinco o más da `low`.

### Limitaciones conocidas

- **L1**: el bucle sin paginar solo se reconoce en la forma `for x in <consulta>.all()`. No se reconoce en una lista ya materializada (`ordenes = Orden.query.all()` y luego `for o in ordenes`), en un `while`, en una comprensión ni en una expresión generadora (`sum(o.total for o in Orden.query.all())`), ni en la iteración directa de la consulta (`for o in Orden.query.filter_by(...)`). Los recorridos acotados con `.paginate()` o con `.limit(...).all()` tampoco se marcan, a propósito. Un endpoint con una de esas formas queda en `lambda` aunque recorra una colección grande: revísalo a mano.
- **L2**: App Runner exige que TODO el módulo sea GET público sin efectos secundarios. Un solo endpoint con POST, con `jwt_required` o con efectos secundarios descalifica al módulo entero, también a sus GET públicos de solo lectura: ninguno de sus endpoints va a App Runner y quedan en `lambda`, salvo que cumplan una regla de Fargate. `_has_side_effects` decide por nombres, sin ejecutar nada. Detecta `commit` y `flush` con cualquier receptor; `add`, `merge` y `delete` sobre un receptor cuyo nombre termina en `session` (`db.session`, `session`, `db_session`); y `set`, `delete` y `clear` sobre un receptor cuyo nombre contiene `cache` (`cache_service`, `cache`). No detecta alias (`s = db.session` y luego `s.add(...)`), `Model.query.delete()` ni `.update()`, `db.session.execute(insert(...))`, otros métodos de caché como `invalidar_patron`, ni la escritura de archivos.

Cada limitación tiene al menos una prueba `test_limitation_L<n>_...` en `scripts/tests/test_s01_limitations.py`.

---

## Prerrequisitos

- **Python 3.9 o superior** — el script usa `typing.TypedDict` y `dataclasses` disponibles desde Python 3.9
- **Sin dependencias adicionales** — no se requiere `pip install` para el caso de uso básico (solo biblioteca estándar de Python)
- **Para tests de propiedad** (opcional, solo desarrollo): `pip install hypothesis pytest`

---

## Compatibilidad

| Componente | Versión compatible |
|---|---|
| Python | 3.9+ |
| Flask | 2.x |
| Flask-SQLAlchemy | 3.x |
| Flask-JWT-Extended | 4.x |
| Flask-Migrate | 4.x |
| Marshmallow | 3.x |
| Sistema operativo | Linux, macOS, Windows |

### Restricciones de compatibilidad

- Solo monolitos Python con Flask y SQLAlchemy: un directorio sin blueprints Flask o sin endpoints termina con código de salida `2` y no produce manifiesto.
- Solo AWS: los destinos de cómputo son Lambda, Fargate y App Runner, y el Skill no considera otros proveedores.
- Sin refactorizar la lógica de negocio: el Skill recomienda y no modifica ni reescribe el código del monolito.
- Sin migrar datos de producción: el Skill solo lee el código fuente y no se conecta a ninguna base de datos.

---

## Integración con el pipeline de Skills

```
Skill 01 (Analizador) ──► migration-manifest.json
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
             Skill 02         Skill 03        Skill 04
          (Persistencia)    (Strangler)      (Uploads)
          RDS + VPC + IaC   API GW + Auth   S3 presigned
                    │               │               │
                    └───────────────┴───────────────┘
                                    │
                                    ▼
                             Skill 05 (Validador)
                          Completitud + Observabilidad
```

---

## Licencia

MIT License — Proyecto de investigación académica, Pontificia Universidad Javeriana Cali.
