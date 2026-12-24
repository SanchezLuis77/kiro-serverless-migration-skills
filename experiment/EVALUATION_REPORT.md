# Informe de evaluación: Baseline frente a T3

Cada valor lleva la etiqueta `medido` o `no medido` (y `no aplicable` solo para el Baseline de MET-3); ningún valor se estima. El informe no declara un umbral que la medición no respalda.

## Baseline frente a T3

| Métrica | Baseline | T3 | Umbral | Mejora relativa | Estado |
|---|---|---|---|---|---|
| MET-1 cobertura funcional (cifra comparable y principal) | 0 de 29 (0,0 %) | 23 de 29 (79,3 %) | más de 85 % (25 de 29) | mejora relativa no definida (cifra comparable 0); diferencia absoluta: +23 endpoints y +79,3 puntos porcentuales | medido |
| MET-2 esfuerzo residual (Cifra_Principal) | 36,75 días-persona | 12,125 días-persona | reducción de al menos 60 % | reducción de 67,0 % | medido |
| MET-3 desplegabilidad | no aplicable | 45 de 169 (26,6 %) (medición 1); 167 de 169 (98,8 %) (medición 2) | más de 80 % | no se calcula | medido |

## MET-1: cobertura funcional (umbral de más de 85 %)

| # | Tratamiento | Entorno | Variante | Cobertura funcional | Estado | Rol |
|---|---|---|---|---|---|---|
| 1 | T3 | Entorno_Entregado | `with_declared_corrections` | 23 de 29 (79,3 %) | `medido` | principal |
| 2 | Baseline | Entorno_Entregado | `with_declared_corrections` | 0 de 29 (0,0 %) | `medido` | comparable |
| 3 | T3 | Entorno_Común | `with_declared_corrections` | 23 de 29 (79,3 %) | `medido` | control |
| 4 | Baseline | Entorno_Común | `with_declared_corrections` | 23 de 29 (79,3 %) | `medido` | control |
| 5 | T3 | Entorno_Entregado | `as_delivered` | 0 de 29 (0,0 %) | `medido` | control |
| 6 | Baseline | Entorno_Entregado | `as_delivered` | 0 de 29 (0,0 %) | `medido` | control |
| 7 | T3 | Entorno_Común | `as_delivered` | 0 de 29 (0,0 %) | `medido` | control |
| 8 | Baseline | Entorno_Común | `as_delivered` | 0 de 29 (0,0 %) | `medido` | control |

El Entorno_Entregado mide el conjunto de handlers más la infraestructura de base de datos que cada tratamiento entregó (T3, la revisión de Alembic del Skill 02; el Baseline, ninguna tabla). El Entorno_Común mide solo la calidad del código de los handlers con la misma infraestructura para ambos.

La cifra del Baseline en el Entorno_Común puede igualar la de T3.

MET-1 no cumple el umbral de más de 85 % (cifra principal: 23 de 29 (79,3 %); mínimo 25 de 29). El umbral se evalúa solo sobre la cifra principal.

Mejora relativa de la cifra principal sobre la comparable: mejora relativa no definida (cifra comparable 0); diferencia absoluta: +23 endpoints y +79,3 puntos porcentuales.

La cifra 4 (Baseline, Entorno_Común) es mayor o igual que la cifra 3 (T3, Entorno_Común): la diferencia entre las cifras 1 y 2 se atribuye a la infraestructura de base de datos que cada tratamiento entregó y no al código de los handlers.

Procedencia de los endpoints funcionales de T3 (cifra principal) — baseline_reused: 23.

El 62 % del anteproyecto es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una proporción de endpoints; no se compara con las cifras de esta tabla.

## MET-2: esfuerzo residual (reducción de al menos 60 %)

| Cifra | Esfuerzo de T3 | Reducción frente al Baseline | Estado |
|---|---|---|---|
| Cifra_Principal | 12,125 días-persona | 67,0 % | `medido` |
| Cota conservadora (`parcial` al 100 %) | 21,25 días-persona | 42,2 % | `medido` |
| Cota optimista (`parcial` al 0 %) | 3 días-persona | 91,8 % | `medido` |

Esfuerzo del Baseline (`medido`): 36,75 días-persona con la misma Rúbrica (36,75 frente a 37 a 40 días-persona del rango del anteproyecto).

MET-2 cumple el umbral de reducción de al menos 60 % (Cifra_Principal: 12,125 días-persona; máximo 14,7). El umbral se evalúa solo sobre la Cifra_Principal.

## MET-3: desplegabilidad con `sam deploy` (umbral de más de 80 %)

Hay dos mediciones de MET-3 sobre las mismas plantillas generadas por los Skills. Cada una se informa con sus notas y ninguna se descarta; el informe no elige entre ellas.

### Primera medición

| Tasa | Recursos desplegados | Estado |
|---|---|---|
| Tasa de T3 (principal) | 45 de 169 (26,6 %) | `medido` |
| Sin las plantillas que exigen imagen de contenedor | 45 de 169 (26,6 %) | `medido` |
| Sensibilidad: sin fallas externas | 45 de 169 (26,6 %) | `medido` |

MET-3 no cumple el umbral de más de 80 % (tasa de T3: 45 de 169 (26,6 %)).

### Baseline de MET-3

El Baseline produce `serverless.yml` del Serverless Framework y no una Plantilla_SAM; el intento usa este procedimiento de empaquetado: serverless package sobre una copia de trabajo y sam deploy con el mismo protocolo que T3.

Tasa del Baseline: `no aplicable` (no es un 0 %).

Motivo exacto: El empaquetado falló por causas ajenas a las plantillas: Serverless plugin "serverless-python-requirements" not found. Make sure it's installed and listed in the "plugins" section of your serverless config file. Run "serverless plugin install -n serverless-python-requirements" to install it.

- Evidencia: comando `serverless --version`, código de salida 0, fecha 2026-12-23. Salida:
  ```text
  Framework Core: 3.40.0
  Plugin: 7.2.3
  SDK: 4.5.1
  ```
- Evidencia: comando `serverless package`, código de salida 1, fecha 2026-12-23. Salida:
  ```text
  Error:
  Serverless plugin "serverless-python-requirements" not found. Make sure it's installed and listed in the "plugins" section of your serverless config file. Run "serverless plugin install -n serverless-python-requirements" to install it.
  Environment: win32, node 24.13.0, framework 3.40.0, plugin 7.2.3, SDK 4.5.1
  Docs:        docs.serverless.com
  Support:     forum.serverless.com
  Bugs:        github.com/serverless/serverless/issues
  ```

La mejora relativa no se calcula porque el Baseline no tiene una tasa medida.

El umbral de 80 % se evalúa solo sobre la tasa de T3.

### Notas de la medición

Estas notas describen la corrida que produjo `experiment/results/deployability.json`. No cambian la cifra publicada.

**Corrida.** Una sola pasada del Medidor el 2026-12-24, de las 09:08 a las 10:25 (la limpieza incluida), con el commit `64473cd`, en la cuenta y la región autorizadas, sin editar ningún archivo generado y con los parámetros declarados en `experiment/treatment-3/deploy-plan.json`. Versiones comprobadas con lecturas antes de la corrida: SAM CLI 1.175.0 y AWS CLI 2.43.7. El bloque `run` de `deployability.json` no registró la versión de SAM CLI ni la de Docker (quedaron en `null`): es una omisión del registro, no de la comprobación.

**Cifra publicada.** 45 de 169 recursos lógicos (26,6 %), tal como la calculó el Medidor con la regla fijada antes de medir. El umbral (más de 80 %) no se cumple.

| Stack | Estado final | Recursos lógicos creados |
|---|---|---|
| `kiro-migration-vpc` | `CREATE_COMPLETE` | 20 de 20 |
| `kiro-migration-rds` | `CREATE_COMPLETE` | 8 de 8 |
| `kiro-migration-ssm` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-authorizer` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-s3` | `CREATE_COMPLETE` | 2 de 2 |
| `kiro-migration-api` | `ROLLBACK_FAILED` | 1 de 78 (ver la limitación 2) |
| `kiro-migration-presigned-lambda` | `CREATE_COMPLETE` | 6 de 7 (ver la limitación 1) |
| `kiro-migration-observability` | `ROLLBACK_COMPLETE` | 0 de 46 |

**Causas (eventos de CloudFormation).**
- `kiro-migration-api`: el primer fallo fue `ProxyMethod` (`AWS::ApiGateway::Method`) con `CREATE_FAILED`: `Invalid HTTP endpoint specified for URI`. La integración declara `Uri: !Sub '${MonolithURL}/{proxy}'`, y el plan no define `MonolithURL`, así que tomó el valor por defecto de la plantilla, `http://internal-monolith-nlb.local`. CloudFormation revirtió el stack. En la reversión, `VpcLink` quedó en `DELETE_FAILED` (`InternalFailure`), y el stack terminó en `ROLLBACK_FAILED`. La limpieza lo borró después. La guía generada del Skill 03 (`strangler/DEPLOYMENT_GUIDE.md`, paso 4) indica sustituir ese valor de ejemplo por la URL real del monolito (`MonolithURL=<URL_DE_TU_MONOLITO>`); el plan de esta corrida no lo hizo. Por eso esta falla refleja que el plan no siguió la guía, y no está establecido que sea un defecto de la plantilla. Una respuesta de la comunidad de AWS (re:Post) sugiere que API Gateway exige en ese URI un dominio con un TLD válido, y `.local` no lo es; no está verificado con la documentación oficial.
- `kiro-migration-observability`: se revirtió antes de crear ningún recurso: `No export named taller-ClientesFunctionName found`. La plantilla de la fase 5 sí exporta ese nombre, pero su stack no se creó. Es una consecuencia del fallo anterior y cuenta como no desplegado por fallo previo.
- No hubo fallas externas (cuota, permisos o colisión de nombre): la tasa sin ellas coincide con la principal.

**Dos limitaciones del conteo, con su sensibilidad.**
1. En `kiro-migration-presigned-lambda`, SAM da al `AWS::ApiGateway::Deployment` un identificador con un sufijo calculado a partir del contenido real del paquete. El simulacro sin AWS predijo `PresignedApiDeployment0c8f92f443` y el stack creó `PresignedApiDeployment34d1b6bb40` (`CREATE_COMPLETE`). El Medidor lo contó como no creado aunque el stack se creó completo. Con esa corrección serían 46 de 169.
2. En `kiro-migration-api`, `MonolithNLB` seguía en `CREATE_COMPLETE` cuando se leyeron los eventos, porque la reversión falló en `VpcLink`. El Medidor lo cuenta como desplegado, aunque el stack se revirtió. Sin él serían 44 de 169 (45 con la corrección 1).

Rango según estas lecturas: de 44 a 46 de 169, es decir, de 26,0 % a 27,2 %. Ninguna se acerca al 80 %. No se repite la medición ni se cambia la cifra publicada.

**Alcance.** Las fases 0 a 4 de la plantilla del API no se despliegan: solo la fase 5. Ninguna plantilla del plan exige imagen de contenedor, así que la tasa con y sin esa exclusión coincide.

**Intento interrumpido.** La primera pasada del mismo día se interrumpió por un defecto del Medidor y no produjo medición. Ver `experiment/results/met3-intento-interrumpido-2026-12-24/NOTA.md`. Los cinco primeros stacks se desplegaron dos veces.

**Limpieza y costo.** Después de cada corrida se verificó con lecturas que no quedaban stacks `kiro-migration*`, buckets `kiro-lambda-code-*`, snapshots, clústeres RDS, NAT Gateways, IP elásticas, VPC Links, balanceadores, funciones Lambda, parámetros SSM ni secretos. Los registros están en `experiment/results/met3-limpieza-2026-12-24/`. Los recursos existieron como máximo unas 0,7 h en el intento interrumpido y unas 1,3 h en la pasada completa; con 0,4671 USD por hora, la cota es de 0,9 USD en total (estimación por tarifa, no facturación) frente al tope de 10 USD.

**Segunda medición.** La falla de `kiro-migration-api` se debió a que el plan no siguió la guía en `MonolithURL`. Se corrigió el plan y se repitió la pasada completa el mismo día; ver «Segunda medición».

### Segunda medición

| Tasa | Recursos desplegados | Estado |
|---|---|---|
| Tasa de T3 (principal) | 167 de 169 (98,8 %) | `medido` |
| Sin las plantillas que exigen imagen de contenedor | 167 de 169 (98,8 %) | `medido` |
| Sensibilidad: sin fallas externas | 167 de 169 (98,8 %) | `medido` |

MET-3 cumple el umbral de más de 80 % en la segunda medición (tasa de T3: 167 de 169 (98,8 %)).

#### Notas de la segunda medición

Estas notas describen la corrida que produjo `experiment/results/deployability-pasada-2.json`. No cambian la cifra publicada.

**Por qué hay una segunda medición.** En la primera, el plan de despliegue no pasó `MonolithURL`, aunque la guía generada del Skill 03 (`strangler/DEPLOYMENT_GUIDE.md`, paso 4) indica sustituir el valor de ejemplo por la URL real del monolito. Tras ver esa falla se corrigió solo el plan, con el commit `852cb2d`, que se publicó en GitHub antes de esta corrida: `MonolithURL=http://monolito.example.com:5000`, un valor de prueba con un dominio de TLD válido y el puerto del listener del NLB. No se cambió ninguna plantilla, ningún Skill ni ningún archivo de `experiment/treatment-3/output/`. La segunda medición se hizo conociendo el resultado de la primera. Cuál de las dos cuenta como MET-3 lo deciden el director y el jurado; el informe presenta las dos.

**Corrida.** Una sola pasada del Medidor el 2026-12-24, de las 15:35 a las 16:53 (la limpieza incluida), con el commit `852cb2d`, en la cuenta y la región autorizadas, sin editar ningún archivo generado y con los parámetros declarados en `experiment/treatment-3/deploy-plan.json`. Versión de SAM CLI comprobada con lecturas antes de la corrida: 1.175.0; el bloque `run` del resultado vuelve a no registrarla.

**Cifra publicada.** 167 de 169 recursos lógicos (98,8 %), tal como la calculó el Medidor con la misma regla que en la primera medición. Los 8 stacks terminaron en `CREATE_COMPLETE`. No hubo fallas externas.

| Stack | Estado final | Recursos lógicos creados |
|---|---|---|
| `kiro-migration-vpc` | `CREATE_COMPLETE` | 20 de 20 |
| `kiro-migration-rds` | `CREATE_COMPLETE` | 8 de 8 |
| `kiro-migration-ssm` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-authorizer` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-s3` | `CREATE_COMPLETE` | 2 de 2 |
| `kiro-migration-api` | `CREATE_COMPLETE` | 78 de 78 |
| `kiro-migration-presigned-lambda` | `CREATE_COMPLETE` | 6 de 7 (ver la limitación 1) |
| `kiro-migration-observability` | `CREATE_COMPLETE` | 45 de 46 (ver la limitación 2) |

**Dos limitaciones del conteo, con su sensibilidad.** Las dos hacen que el Medidor cuente de menos.
1. En `kiro-migration-presigned-lambda`, SAM da al `AWS::ApiGateway::Deployment` un identificador con un sufijo que depende del contenido real del paquete. El simulacro sin AWS predijo `PresignedApiDeployment0c8f92f443`, y el Medidor lo contó como no creado aunque el stack terminó en `CREATE_COMPLETE`. En la primera medición se comprobó con los eventos de CloudFormation que el identificador real era `PresignedApiDeployment34d1b6bb40`.
2. En `kiro-migration-observability`, `AlertSubscription` (`AWS::SNS::Subscription`) existe en la plantilla con la condición `HasAlertEmail`. La guía de observabilidad dice que con `AlertEmail` vacío esa suscripción no se crea. El plan no pasó `AlertEmail`, así que la condición la excluyó. El conteo sin AWS no evalúa condiciones y la incluyó en el denominador.

Rango según estas lecturas: de 167 de 169 (98,8 %) a 168 de 168 (100 %). No se cambia la cifra publicada ni la regla de conteo.

**Qué no demuestra.** MET-3 mide solo que los recursos se desplieguen con `sam deploy`. No se registró ningún monolito en el NLB, no se invocó ningún endpoint y `MonolithURL` es un valor de prueba: el funcionamiento en ejecución no se evaluó.

**Alcance, limpieza y costo.** Las fases 0 a 4 de la plantilla del API no se despliegan: solo la fase 5. Ninguna plantilla del plan exige imagen de contenedor. Al terminar se verificó con lecturas que no quedaba ningún stack, bucket, snapshot, clúster RDS, NAT Gateway, IP elástica, VPC Link, balanceador, función Lambda, parámetro SSM, secreto, tabla DynamoDB ni tema SNS. Los registros de limpieza están en `experiment/results/met3-pasada-2-limpieza/`. Los recursos existieron unas 1,3 h; con 0,4671 USD por hora la cota de esta corrida es de 0,6 USD. Sumadas las tres corridas del 2026-12-24, la cota es de 1,5 USD (estimación por tarifa, no facturación) frente al tope de 10 USD.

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

Cada medición registra su propio commit, fecha y herramientas; las que comparten el mismo registro se agrupan.

### Medición de MET-1 (T3) y MET-1 (Baseline)

- Commit evaluado: 9760423923893e847c2fd56b2ec69748a9f54fef
- Fecha: 2026-12-22
- Python: 3.11.9
- cfn-lint: 1.61.0
- SAM CLI: no registrada en el resultado
- AWS CLI: 2.43.7
- Docker (cliente): 29.1.3
- Docker (motor): 29.1.3
- Imagen de PostgreSQL_Prueba: postgres:15.4

### Medición de MET-2

- Commit evaluado: f0bffffa4e8c8a36db2ffe4b68243e9af0e5e6d8
- Fecha: 2026-12-22
- Python: 3.11.9
- cfn-lint: 1.61.0
- SAM CLI: no registrada en el resultado
- AWS CLI: 2.43.7
- Docker (cliente): 29.1.3
- Docker (motor): 29.1.3
- Imagen de PostgreSQL_Prueba: postgres:15.4

### Medición de MET-3

- Commit evaluado: 64473cd64fc644e581d0ccb8179f53315f8368c8
- Fecha: 2026-12-24
- Python: 3.11.9
- cfn-lint: 1.61.0
- SAM CLI: no registrada en el resultado
- AWS CLI: 2.43.7
- Docker (cliente): no registrada en el resultado
- Docker (motor): no registrada en el resultado
- Imagen de PostgreSQL_Prueba: postgres:15.4
- Las versiones que este registro no guardó, si se comprobaron, constan en «Notas de la medición» de MET-3.

### Medición de MET-3 (segunda medición)

- Commit evaluado: 852cb2d90b7fecd2ff77c4e92585dc1081ba562b
- Fecha: 2026-12-24
- Python: 3.11.9
- cfn-lint: 1.61.0
- SAM CLI: no registrada en el resultado
- AWS CLI: 2.43.7
- Docker (cliente): no registrada en el resultado
- Docker (motor): no registrada en el resultado
- Imagen de PostgreSQL_Prueba: postgres:15.4

### Sesión de T3

- Kiro IDE: 1.7.61 (user setup)
