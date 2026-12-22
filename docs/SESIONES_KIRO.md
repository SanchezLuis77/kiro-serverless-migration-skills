# Registro de sesiones de prueba en Kiro IDE

Plantilla del registro que exige FAS-3 del anteproyecto (cada iteración incluye una sesión de prueba en Kiro que verifica la activación del Skill y la mejora de la salida) y R25.4 de `.kiro/specs/skills-anteproyecto-compliance/requirements.md`.

Solo Luis ejecuta Kiro IDE (suposición S-8). Por eso el repositorio no puede generar esta evidencia: el agente no inventa ni simula ninguna celda. Mientras una celda lleve la marca `PENDIENTE (acción del usuario)`, la sesión de ese Skill no está registrada.

## Cómo completar una fila

1. Abre Kiro IDE en un proyecto que tenga el Skill instalado en `.kiro/skills/` y ejecuta el prompt de la sesión.
2. En la fila de ese Skill, sustituye cada `PENDIENTE (acción del usuario)` por el dato real:
   - **Fecha**: día de la sesión, en formato `AAAA-MM-DD`.
   - **Versión de Kiro**: la versión tal como la muestra el IDE.
   - **Prompt**: el texto exacto que escribiste.
   - **Activación**: `automática` si Kiro activó el Skill por la descripción de su `SKILL.md`, o `/<skill>` (por ejemplo `/skill-01-analyzer`) si lo invocaste a mano.
   - **Archivos producidos**: las rutas de los archivos que la sesión generó, relativas al proyecto de la sesión.
   - **Transcripción o captura**: la ruta, dentro del repositorio, del archivo con la transcripción de la sesión o la captura de pantalla.
3. Si el Skill no se activa o la salida es defectuosa, anótalo como defecto en `docs/ITERACION_SKILL_0N.md` del mismo Skill.

La sesión T3 (Kiro con los cinco Skills sobre la copia limpia) se registra aparte, en `experiment/treatment-3/SESSION_RECORD.md`.

## Sesiones por Skill

| Skill | Fecha | Versión de Kiro | Prompt | Activación (automática o `/<skill>`) | Archivos producidos | Transcripción o captura |
|-------|-------|-----------------|--------|--------------------------------------|---------------------|-------------------------|
| skill-01-analyzer | 2026-12-21 | 1.7.61 (user setup), Kiro Agent 0.66.172 | `Analiza el monolito Flask de monolith/ con el Skill 01` | automática (Kiro cargó el Skill sin `/skill-01-analyzer`) | `monolith/migration-manifest.json` | `docs/sesiones-kiro/sesion-6.1-skill-01.md` |
| skill-02-persistence | 2026-12-21 | 1.7.61 (user setup), Kiro Agent 0.66.172 | `Genera la infraestructura de persistencia con el Skill 02` | automática (Kiro cargó el Skill sin `/skill-02-persistence`) | 16 archivos bajo `serverless-output/persistence/` (3 plantillas, guía, informe de portabilidad, `db-layer/` y `alembic/`) | `docs/sesiones-kiro/sesion-9.1-skill-02.md` |
| skill-03-strangler | 2026-12-21 | 1.7.61 (user setup), Kiro Agent 0.66.172 | `Genera la coexistencia Strangler Fig con el Skill 03` | automática (Kiro cargó el Skill sin `/skill-03-strangler`) | 26 archivos bajo `serverless-output/strangler/` (fase 0, 5 plantillas de fase, 15 de rollback, authorizer, `routing-rules.json` y guía) | `docs/sesiones-kiro/sesion-12.1-skill-03.md` |
| skill-04-uploads | 2026-12-22 | 1.7.61 (user setup), Kiro Agent 0.66.172 | `Genera la migración de uploads con el Skill 04` | automática (Kiro cargó el Skill sin `/skill-04-uploads`) | 7 archivos bajo `serverless-output/uploads/` (2 plantillas, función presigned POST, evaluación de estrategias y guías de migración y despliegue) | `docs/sesiones-kiro/sesion-15.1-skill-04.md` |
| skill-05-validator | 2026-12-22 | 1.7.61 (user setup), Kiro Agent 0.66.172 | `Valida la infraestructura generada y genera observabilidad y operación con el Skill 05` | automática (Kiro cargó el Skill sin `/skill-05-validator`) | 44 archivos bajo `serverless-output/` (`validation/`, `observability/` y `operations/`) y `run_skill05.py` en la raíz del proyecto, que no genera el Skill | `docs/sesiones-kiro/sesion-18.1-skill-05.md` |

## Verificación

La estructura (una fila por Skill y todos los campos presentes) se comprueba siempre con la suite normal. La puerta final exige además que ninguna celda conserve `PENDIENTE`:

```powershell
$env:REQUIRE_USER_EVIDENCE="1"; python -m pytest skills/_test_support/test_kiro_sessions_record.py -q
```
