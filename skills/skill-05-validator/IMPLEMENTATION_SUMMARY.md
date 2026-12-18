# IMPLEMENTATION SUMMARY — Skill 05: Validador de Infraestructura

**Versión:** 1.1.0
**Estado:** versión 1.1.0, plantillas de partida que requieren revisión profesional antes de producción. Verificado con `cfn-lint` y `sam validate --lint` sobre la salida de los Skills 02 a 04; sin despliegue en AWS.

---

## Resumen ejecutivo

El Skill 05 valida la infraestructura que generan los Skills 02 a 04, calcula la cobertura por endpoint, lleva el estado de las 14 brechas de la Matriz de Brechas y, con `--generate`, produce la plantilla de observabilidad y los archivos de operación. No despliega, no ejecuta lo que genera y no modifica el código del monolito.

Esta versión sustituye al Validador anterior, que comprobaba el texto de las plantillas (por ejemplo, la cadena `DBProxy`) y declaraba éxito con plantillas inválidas.

---

## Componentes

Todos están en `scripts/` y usan solo la biblioteca estándar de Python (3.9 o superior). `cfn-lint` y `sam` son programas externos que se buscan en el `PATH`.

| Módulo | Responsabilidad |
|--------|-----------------|
| `validate_infrastructure.py` | Línea de comandos y orquestación. Contiene `TemplateValidator` (cfn-lint y `sam validate --lint`), `LambdaCodeValidator`, `CoverageAnalyzer`, los generadores de reportes y las funciones puras `deployment_ready` y `exit_code_for` |
| `template_inventory.py` | Lector de plantillas YAML y JSON sin dependencias: `Transform`, parámetros, recursos y salidas. No sustituye a cfn-lint |
| `gap_tracking.py` | `GapTracker`: evalúa las reglas de cada brecha sobre las plantillas y los archivos, respeta el estado máximo de cada una y escribe `gap-coverage.json` |
| `observability.py` | `ObservabilityBuilder`: alarmas, tableros, filtros de métricas, grupos de logs con retención y tema SNS |
| `operations.py` | `OperationsBuilder`: eventos y pruebas de handler, script de datos de desarrollo, `env.json` y `LOCAL_DEV.md` |

La carpeta `templates/` contiene `gap-matrix.json` (copia idéntica de `docs/MATRIZ_BRECHAS.json`) y las plantillas de referencia de la salida: `template-observability.reference.yaml`, `seed_dev_data.reference.py` y `env.reference.json`.

---

## Qué valida

1. **Plantillas esperadas:** las seis de los Skills 02 a 04 deben existir; si falta una, el paso queda `inválido`.
2. **cfn-lint:** una sola invocación sobre todas las plantillas YAML de `serverless-output/` y sobre la de observabilidad, con cada Error informado con regla, línea y mensaje.
3. **sam validate --lint:** sobre las seis plantillas esperadas y la de observabilidad. Sin `sam`, el paso queda «no ejecutado».
4. **Código Lambda:** sintaxis con `ast`, `lambda_handler` presente y dependencias de terceros declaradas en el `requirements.txt` del paquete.
5. **Cobertura por endpoint:** ruta en la fase final, función de cómputo definida, autorización conforme a `auth_required` y anti-patrones críticos resueltos. Los endpoints con transformación arquitectónica se cuentan aparte: en el monolito de referencia, 28 directos y 1 con transformación.
6. **Brechas:** las 14 de la matriz, cada una `cerrada`, `parcial` o `sin_automatizar`, con evidencia y sin superar su estado máximo.

### Estados de los pasos y código de salida

Cada paso es `aprobado`, `no ejecutado`, `no verificado` o `inválido`. `deployment_ready` es verdadero solo si todos los pasos ejecutados pasaron; no depende del estado de las brechas.

| Código | Significado |
|--------|-------------|
| 0 | Sin errores. Las advertencias de cfn-lint se informan pero no cambian el código |
| 1 | Manifiesto inexistente, ilegible o incompleto |
| 2 | Validación con errores: no desplegar |
| 3 | No verificado: falta cfn-lint |

---

## Reportes y archivos generados

- `validation/`: `validation-report.json`, `validation-report.md`, `deployment-checklist.md` y `gap-coverage.json`.
- `observability/` (con `--generate`): `template-observability.yaml` y `OBSERVABILITY_GUIDE.md`.
- `operations/` (con `--generate`): `events/<id>.json`, `tests/test_handlers_<modulo>.py`, `tests/test_authorizer.py`, `tests/test_presigned_upload.py`, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`.

Todos los archivos se escriben en UTF-8 sin BOM y con LF, también en Windows. Los JSON llevan `_warning` como primera clave y no llevan marca de tiempo. Los reportes `.md` llevan la advertencia de revisión profesional y la línea `Fecha de generación: AAAA-MM-DD`, que es lo único que cambia entre dos ejecuciones con el mismo manifiesto.

`deployment-checklist.md` prueba `GET /upload-url` y lleva, en cada comando de despliegue, la plantilla y `--capabilities CAPABILITY_IAM`, tomados de las guías de los Skills 03 y 04.

---

## Decisiones aplicadas

- **Numeración de brechas (P-7):** el connection pooling (RDS Proxy) es GAP-07. El Validador anterior lo llamaba GAP-01.
- **Estado máximo de las brechas:** GAP-03 y GAP-14 llegan como máximo a `parcial`. GAP-01, GAP-02, GAP-03 y GAP-08 se informan como «cobertura prevista», nunca «cerrada».
- **El total de brechas sale de la matriz**, no de una constante. Antes eran 14 fijas y solo se verificaban 3.
- **`deployment_ready` no depende de las brechas:** GAP-14 queda `sin_automatizar` por decisión humana y un valor que nunca fuera verdadero no distinguiría una plantilla válida de una inválida.
- **El stage del API no tiene registro de ejecución ni de acceso:** la cuenta de despliegue no tiene el rol de CloudWatch Logs de API Gateway (`cloudwatchRoleArn`).
- **Pendiente de decisión del investigador:** si la tesis cita la cobertura como 29/29 o como 28/29 (ver `docs/CORRECCIONES_POST_VALIDACION.md`). El Skill informa 28 directos más 1 con transformación.

---

## Pruebas

Las pruebas viven en `scripts/tests/` y se ejecutan con:

```bash
python -m pytest skills/skill-05-validator -q
```

Cubren la validación con cfn-lint, SAM CLI ausente y presente, el código Lambda, la cobertura, el seguimiento de las 14 brechas (incluidas las pruebas de mutación: quitar evidencia solo puede bajar el estado), la observabilidad, la operación, el lector de plantillas, las plantillas de referencia, la versión y la cadena completa de los Skills 01 a 05. El registro de cada defecto, con su prueba antes y después, está en `docs/ITERACION_SKILL_05.md`, y la especificación en `.kiro/specs/skill-05-validator/`.

---

## Limitaciones conocidas

1. **No despliega ni ejecuta lo generado.** El Validador no ejecuta las pruebas generadas, `seed_dev_data.py` ni `sam local`, y no instrumenta los handlers.
2. **`sam local` sin comprobar de punta a punta:** las plantillas usan `CodeUri` que puede no resolverse sin el paquete local.
3. **Handlers de las pruebas generadas:** la ruta por defecto (`functions/<modulo>/handler.py`) es una suposición; se cambia con `HANDLER_PATH_<MODULO>`.
4. **El script de datos de desarrollo** se probó contra SQLite, no contra PostgreSQL.
5. **Propiedades opcionales:** las propiedades 27, 28, 29 y 32 solo tienen pruebas de ejemplo, sin Hypothesis.
6. **Sin despliegue real:** ninguna plantilla se ha desplegado en AWS. Esa comprobación es la medición MET-3.
7. **Sin sesión en Kiro IDE:** pendiente (tarea 18.1).

---

## Integración con el ecosistema

**Consume:** `migration-manifest.json` (Skill 01), las plantillas de `persistence/` y los modelos adaptados (Skill 02), las de `strangler/` con `phases/` y `rollback/` y el código del authorizer (Skill 03), y las de `uploads/` con el código de la función prefirmada (Skill 04).

**Produce:** `validation-report.json` y el código de salida para pipelines de CI/CD, `deployment-checklist.md` para el despliegue y `gap-coverage.json` para la medición de brechas.

---

## Conclusión

El Skill 05 valida las plantillas con las herramientas oficiales, no con búsquedas de texto, informa cada paso con su estado real y nunca declara éxito sin haber validado todo lo que ejecuta. Las plantillas que genera son un punto de partida: requieren revisión profesional antes de usarse en producción.
