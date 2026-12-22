# Informe de evaluación: Baseline frente a T3

Cada valor lleva la etiqueta `medido` o `no medido` (y `no aplicable` solo para el Baseline de MET-3); ningún valor se estima. El informe no declara un umbral que la medición no respalda.

## Baseline frente a T3

| Métrica | Baseline | T3 | Umbral | Mejora relativa | Estado |
|---|---|---|---|---|---|
| MET-1 cobertura funcional (cifra comparable y principal) | 0 de 29 (0,0 %) | 23 de 29 (79,3 %) | más de 85 % (25 de 29) | mejora relativa no definida (cifra comparable 0); diferencia absoluta: +23 endpoints y +79,3 puntos porcentuales | medido |
| MET-2 esfuerzo residual (Cifra_Principal) | 36,75 días-persona | 12,125 días-persona | reducción de al menos 60 % | reducción de 67,0 % | medido |
| MET-3 desplegabilidad | no medido | no medido | más de 80 % | no definida | no medido |

## MET-1: cobertura funcional (umbral de más de 85 %)

| # | Tratamiento | Entorno | Variante | Cobertura funcional | Rol |
|---|---|---|---|---|---|
| 1 | T3 | Entorno_Entregado | `with_declared_corrections` | 23 de 29 (79,3 %) | principal |
| 2 | Baseline | Entorno_Entregado | `with_declared_corrections` | 0 de 29 (0,0 %) | comparable |
| 3 | T3 | Entorno_Común | `with_declared_corrections` | 23 de 29 (79,3 %) | control |
| 4 | Baseline | Entorno_Común | `with_declared_corrections` | 23 de 29 (79,3 %) | control |
| 5 | T3 | Entorno_Entregado | `as_delivered` | 0 de 29 (0,0 %) | control |
| 6 | Baseline | Entorno_Entregado | `as_delivered` | 0 de 29 (0,0 %) | control |
| 7 | T3 | Entorno_Común | `as_delivered` | 0 de 29 (0,0 %) | control |
| 8 | Baseline | Entorno_Común | `as_delivered` | 0 de 29 (0,0 %) | control |

El Entorno_Entregado mide el conjunto de handlers más la infraestructura de base de datos que cada tratamiento entregó (T3, la revisión de Alembic del Skill 02; el Baseline, ninguna tabla). El Entorno_Común mide solo la calidad del código de los handlers con la misma infraestructura para ambos.

La cifra del Baseline en el Entorno_Común puede igualar la de T3.

MET-1 no cumple el umbral de más de 85 % (cifra principal: 23 de 29 (79,3 %); mínimo 25 de 29). El umbral se evalúa solo sobre la cifra principal.

Mejora relativa de la cifra principal sobre la comparable: mejora relativa no definida (cifra comparable 0); diferencia absoluta: +23 endpoints y +79,3 puntos porcentuales.

La cifra 4 (Baseline, Entorno_Común) es mayor o igual que la cifra 3 (T3, Entorno_Común): la diferencia entre las cifras 1 y 2 se atribuye a la infraestructura de base de datos que cada tratamiento entregó y no al código de los handlers.

Procedencia de los endpoints funcionales de T3 (cifra principal) — baseline_reused: 23.

El 62 % del anteproyecto es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una proporción de endpoints; no se compara con las cifras de esta tabla.

## MET-2: esfuerzo residual (reducción de al menos 60 %)

| Cifra | Esfuerzo de T3 | Reducción frente al Baseline |
|---|---|---|
| Cifra_Principal | 12,125 días-persona | 67,0 % |
| Cota conservadora (`parcial` al 100 %) | 21,25 días-persona | 42,2 % |
| Cota optimista (`parcial` al 0 %) | 3 días-persona | 91,8 % |

Esfuerzo del Baseline: 36,75 días-persona con la misma Rúbrica (36,75 frente a 37 a 40 días-persona del rango del anteproyecto).

MET-2 cumple el umbral de reducción de al menos 60 % (Cifra_Principal: 12,125 días-persona; máximo 14,7). El umbral se evalúa solo sobre la Cifra_Principal.

## MET-3: desplegabilidad con `sam deploy` (umbral de más de 80 %)

MET-3 no medido: pendiente; se mide al final, tras congelar los Skills y con una autorización de despliegue vigente; el informe no declara el umbral.

Falta: una autorización de despliegue vigente (`experiment/DEPLOY_AUTHORIZATION.md`) y SAM CLI instalado (`sam --version`).

## Procedencia de los artefactos de T3

| Origen | Artefactos |
|---|---|
| skill_script | 94 |
| baseline_reused | 12 |
| edited | 0 |
| kiro_session | 16 |

<details><summary>Todos los artefactos</summary>

| Artefacto | Origen | Detalle |
|---|---|---|
| `functions/auth/handler.py` | baseline_reused |  |
| `functions/clientes/handler.py` | baseline_reused |  |
| `functions/reportes/handler.py` | baseline_reused |  |
| `functions/servicios/handler.py` | baseline_reused |  |
| `functions/transacciones/handler.py` | baseline_reused |  |
| `output/migration-manifest.json` | skill_script | skill-01-analyzer |
| `output/observability/OBSERVABILITY_GUIDE.md` | skill_script | skill-05-validator |
| `output/observability/template-observability.yaml` | skill_script | skill-05-validator |
| `output/operations/LOCAL_DEV.md` | skill_script | skill-05-validator |
| `output/operations/env.json` | skill_script | skill-05-validator |
| `output/operations/events/auth.cambiar_password.json` | skill_script | skill-05-validator |
| `output/operations/events/auth.login.json` | skill_script | skill-05-validator |
| `output/operations/events/auth.logout.json` | skill_script | skill-05-validator |
| `output/operations/events/auth.perfil.json` | skill_script | skill-05-validator |
| `output/operations/events/auth.register.json` | skill_script | skill-05-validator |
| `output/operations/events/clientes.actualizar_cliente.json` | skill_script | skill-05-validator |
| `output/operations/events/clientes.crear_cliente.json` | skill_script | skill-05-validator |
| `output/operations/events/clientes.eliminar_cliente.json` | skill_script | skill-05-validator |
| `output/operations/events/clientes.historial_cliente.json` | skill_script | skill-05-validator |
| `output/operations/events/clientes.listar_clientes.json` | skill_script | skill-05-validator |
| `output/operations/events/clientes.obtener_cliente.json` | skill_script | skill-05-validator |
| `output/operations/events/reportes.estado_cache.json` | skill_script | skill-05-validator |
| `output/operations/events/reportes.reporte_ingresos.json` | skill_script | skill-05-validator |
| `output/operations/events/reportes.reporte_tecnicos.json` | skill_script | skill-05-validator |
| `output/operations/events/reportes.resumen_negocio.json` | skill_script | skill-05-validator |
| `output/operations/events/reportes.servicios_mas_solicitados.json` | skill_script | skill-05-validator |
| `output/operations/events/servicios.actualizar_servicio.json` | skill_script | skill-05-validator |
| `output/operations/events/servicios.crear_servicio.json` | skill_script | skill-05-validator |
| `output/operations/events/servicios.eliminar_servicio.json` | skill_script | skill-05-validator |
| `output/operations/events/servicios.listar_categorias.json` | skill_script | skill-05-validator |
| `output/operations/events/servicios.listar_servicios.json` | skill_script | skill-05-validator |
| `output/operations/events/servicios.obtener_servicio.json` | skill_script | skill-05-validator |
| `output/operations/events/transacciones.actualizar_orden.json` | skill_script | skill-05-validator |
| `output/operations/events/transacciones.cambiar_estado_orden.json` | skill_script | skill-05-validator |
| `output/operations/events/transacciones.cancelar_orden.json` | skill_script | skill-05-validator |
| `output/operations/events/transacciones.crear_orden.json` | skill_script | skill-05-validator |
| `output/operations/events/transacciones.listar_ordenes.json` | skill_script | skill-05-validator |
| `output/operations/events/transacciones.obtener_orden.json` | skill_script | skill-05-validator |
| `output/operations/seed_dev_data.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_authorizer.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_handlers_auth.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_handlers_clientes.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_handlers_reportes.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_handlers_servicios.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_handlers_transacciones.py` | skill_script | skill-05-validator |
| `output/operations/tests/test_presigned_upload.py` | skill_script | skill-05-validator |
| `output/persistence/DEPLOYMENT_GUIDE.md` | skill_script | skill-02-persistence |
| `output/persistence/alembic/alembic.ini` | skill_script | skill-02-persistence |
| `output/persistence/alembic/env.py` | skill_script | skill-02-persistence |
| `output/persistence/alembic/script.py.mako` | skill_script | skill-02-persistence |
| `output/persistence/alembic/versions/0001_initial.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/connection.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/models/__init__.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/models/base.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/models/cliente.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/models/orden_trabajo.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/models/servicio.py` | skill_script | skill-02-persistence |
| `output/persistence/db-layer/models/usuario.py` | skill_script | skill-02-persistence |
| `output/persistence/sql-portability-report.json` | skill_script | skill-02-persistence |
| `output/persistence/template-rds.yaml` | skill_script | skill-02-persistence |
| `output/persistence/template-ssm.yaml` | skill_script | skill-02-persistence |
| `output/persistence/template-vpc.yaml` | skill_script | skill-02-persistence |
| `output/strangler/DEPLOYMENT_GUIDE.md` | skill_script | skill-03-strangler |
| `output/strangler/authorizer/lambda_function.py` | skill_script | skill-03-strangler |
| `output/strangler/authorizer/requirements.txt` | skill_script | skill-03-strangler |
| `output/strangler/phases/template-api-phase-1.yaml` | skill_script | skill-03-strangler |
| `output/strangler/phases/template-api-phase-2.yaml` | skill_script | skill-03-strangler |
| `output/strangler/phases/template-api-phase-3.yaml` | skill_script | skill-03-strangler |
| `output/strangler/phases/template-api-phase-4.yaml` | skill_script | skill-03-strangler |
| `output/strangler/phases/template-api-phase-5.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-1-without-auth.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-2-without-auth.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-2-without-clientes.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-3-without-auth.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-3-without-clientes.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-3-without-servicios.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-4-without-auth.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-4-without-clientes.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-4-without-reportes.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-4-without-servicios.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-5-without-auth.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-5-without-clientes.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-5-without-reportes.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-5-without-servicios.yaml` | skill_script | skill-03-strangler |
| `output/strangler/rollback/template-api-phase-5-without-transacciones.yaml` | skill_script | skill-03-strangler |
| `output/strangler/routing-rules.json` | skill_script | skill-03-strangler |
| `output/strangler/template-api-gateway.yaml` | skill_script | skill-03-strangler |
| `output/strangler/template-authorizer.yaml` | skill_script | skill-03-strangler |
| `output/uploads/DEPLOYMENT_GUIDE.md` | skill_script | skill-04-uploads |
| `output/uploads/MIGRATION_GUIDE.md` | skill_script | skill-04-uploads |
| `output/uploads/STORAGE_STRATEGY_EVALUATION.md` | skill_script | skill-04-uploads |
| `output/uploads/presigned-function/lambda_function.py` | skill_script | skill-04-uploads |
| `output/uploads/presigned-function/requirements.txt` | skill_script | skill-04-uploads |
| `output/uploads/template-presigned-lambda.yaml` | skill_script | skill-04-uploads |
| `output/uploads/template-s3.yaml` | skill_script | skill-04-uploads |
| `output/validation/deployment-checklist.md` | skill_script | skill-05-validator |
| `output/validation/gap-coverage.json` | skill_script | skill-05-validator |
| `output/validation/validation-report.json` | skill_script | skill-05-validator |
| `output/validation/validation-report.md` | skill_script | skill-05-validator |
| `session-files/GAP_ANALYSIS_IA_SERVERLESS.md` | kiro_session |  |
| `session-files/INFORME_CONVERSION_SERVERLESS.md` | kiro_session |  |
| `session-files/cfnlint_api.json` | kiro_session |  |
| `session-files/cfnlint_api2.json` | kiro_session |  |
| `session-files/cfnlint_auth.json` | kiro_session |  |
| `session-files/cfnlint_auth2.json` | kiro_session |  |
| `session-files/cfnlint_presigned.json` | kiro_session |  |
| `session-files/cfnlint_presigned2.json` | kiro_session |  |
| `session-files/cfnlint_rds.json` | kiro_session |  |
| `session-files/cfnlint_rds2.json` | kiro_session |  |
| `session-files/cfnlint_s3.json` | kiro_session |  |
| `session-files/cfnlint_s32.json` | kiro_session |  |
| `session-files/cfnlint_vpc.json` | kiro_session |  |
| `session-files/cfnlint_vpc2.json` | kiro_session |  |
| `session-files/validation_err.txt` | kiro_session |  |
| `session-files/validation_out.txt` | kiro_session |  |
| `shared/__init__.py` | baseline_reused |  |
| `shared/auth_utils.py` | baseline_reused |  |
| `shared/cache.py` | baseline_reused |  |
| `shared/db.py` | baseline_reused |  |
| `shared/models.py` | baseline_reused |  |
| `shared/notificaciones.py` | baseline_reused |  |
| `shared/response.py` | baseline_reused |  |

</details>

## Limitaciones

- Hay una ejecución por tratamiento: no hay repeticiones ni intervalos de confianza.
- Todo lo ejecutó un investigador, las sesiones y las mediciones.
- Baseline no re-ejecutado: se usa la salida del experimento preliminar de abril.
- Hay handlers de T3 reutilizados del Baseline: no prueban lo que generaron los Skills, y la procedencia por endpoint lo distingue.
- La verificación dinámica de MET-1 se hace con servicios de AWS simulados (S3, DynamoDB y SES).

## Cifras de Claude

El anteproyecto declara: Claude (Anthropic) logró aproximadamente un 18 % de cobertura funcional, generó solo 4 de 29 funciones Lambda con código funcional y documentó 78 gaps. Ninguna cifra se modifica.

Procedencia: el Informe_Claude (gap analysis de Claude, versión en Word, fechado 2026-04-16) está conservado fuera del repositorio. Registra 13,8 % (4 de 29 endpoints con código) y una estimación de "aproximadamente 15-20 % de lo necesario para un despliegue funcional". El modelo, Claude Sonnet 4.6, es un dato declarado por el investigador, sin confirmación en archivo. El repositorio no concilia el 18 % del anteproyecto con el 13,8 % del informe ni los 78 gaps con las 18 brechas detalladas; la relación de sus brechas con las de Kiro está en la Tabla_Equivalencias (`experiment/claude_gap_equivalences.md`).

## Métricas complementarias

Las métricas de `EXPERIMENT_DESIGN.md` que MET-1 a MET-3 no incluyen son complementarias y no son criterio de cumplimiento.

| Métrica | Valor |
|---|---|
| Tiempo de la sesión (minutos) | no medido |
| Intervenciones manuales | no medido |
| Anti-patrones detectados | no medido |
| Páginas de documentación | no medido |

## Versiones

- Commit evaluado: 9760423923893e847c2fd56b2ec69748a9f54fef
- Fecha: 2026-12-22
- Python: 3.11.9
- cfn-lint: 1.61.0
- SAM CLI: no disponible
- AWS CLI: 2.43.7
- Docker (cliente): 29.1.3
- Docker (motor): 29.1.3
- Imagen de PostgreSQL_Prueba: postgres:15.4
- Kiro IDE: - Kiro IDE: 1.7.61 (user setup)
