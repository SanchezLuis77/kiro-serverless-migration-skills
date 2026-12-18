# Documento de Diseño Técnico — Skill 05: Validador de Infraestructura

**Feature:** `skill-05-validator`  
**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software, Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, Amazon Web Services Colombia  

---

## Overview

El Skill 05 comprueba con herramientas reales la infraestructura que dejan los Skills 02 a 04, informa su completitud endpoint por endpoint y el estado de cada una de las 14 brechas de la Matriz_Brechas, y genera la observabilidad y la operación de la aplicación migrada. Tiene tres funciones y un único script de entrada, `scripts/validate_infrastructure.py`: validar, generar la observabilidad en CloudWatch y X-Ray (`--generate observability`) y generar las pruebas, los datos de desarrollo y la configuración local (`--generate operations`). Con `--generate all` hace las dos generaciones y después valida, en la misma ejecución (decisión P-1: la observabilidad y la operación viven en este Skill).

Lee el `migration-manifest.json` del Skill 01, que solo lee, y la carpeta `serverless-output/` con `persistence/`, `strangler/` y `uploads/`. Escribe en `--output` (por defecto `<workspace>/serverless-output/validation`) cuatro archivos: `validation-report.json`, `validation-report.md`, `deployment-checklist.md` y `gap-coverage.json`. Con `--generate` escribe además `serverless-output/observability/` (2 archivos) y `serverless-output/operations/` (eventos, pruebas, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`).

El Skill valida y genera archivos, y no actúa sobre AWS. No despliega, no llama a AWS, no ejecuta las pruebas, el script de datos ni `sam local` que genera, no instrumenta el código de los handlers, no modifica las plantillas de los Skills 02 a 04, no migra datos de producción (ALC-X) y no crea roles de IAM ni `AWS::ApiGateway::Account`. Quien despliega, ejecuta lo generado y decide los umbrales de las alarmas es el desarrollador, con las guías y el checklist que el Skill escribe.

Se distribuye como paquete instalable en Kiro IDE siguiendo el estándar agentskills.io. El script de entrada importa cuatro módulos hermanos por la ruta de su propia carpeta (`template_inventory.py`, `gap_tracking.py`, `observability.py` y `operations.py`), de modo que el Skill funciona copiado solo a `.kiro/skills/skill-05-validator/` sin importar código de otro Skill. Los cinco archivos usan solo la biblioteca estándar de Python 3.9 o superior, sin PyYAML. `cfn-lint` y `sam` son programas externos que el script localiza con `shutil.which`: `cfn-lint` se instala desde `requirements-dev.txt` y `sam` es opcional. Hypothesis y las demás bibliotecas de pruebas solo están en `requirements-dev.txt`. Las pruebas que el Skill genera para el desarrollador usan `pytest`.

Este documento describe el Skill tal como está implementado en `skills/skill-05-validator/`, en la versión 1.1.0 que declaran `SKILL_VERSION` del script, `metadata.version` de `SKILL.md` y `README.md`. Sus requisitos están en `requirements.md` de esta carpeta. Donde el diseño de la especificación `skills-anteproyecto-compliance` (sección «Skill 05 — Validador, observabilidad y operación», «Jerarquía de errores» y propiedades 26 a 32) difiere del código, este documento registra lo que el código hace; la sección «Hechos de la implementación» enumera las diferencias.

Los resultados concretos sobre el monolito de referencia *Taller PyME* (29 endpoints en 5 módulos, 28 de despliegue directo y 1 con transformación arquitectónica) son:

- **Completitud por endpoint**: `total` 29, `direct` 28, `requires_transformation` 1 y `checks` 29, 29, 29 y 28. `transacciones.subir_adjunto` no cumple la cuarta verificación porque conserva `AP-local-filesystem` (GAP-02, estado `parcial`).
- **14 brechas** en `gap-coverage.json`, con los estados que fijan las pruebas de `test_s05_gap_tracking.py` para la salida de la cadena 01 a 05: 5 `cerrada` (GAP-05, 09, 10, 11 y 13), 8 `parcial` (GAP-01, 02, 03, 04, 06, 07, 08 y 12) y 1 `sin_automatizar` (GAP-14). Los estados reales de la ejecución de cierre se anotan en `docs/ITERACION_SKILL_05.md` (tarea 16.25) y solo se confirman en la tarea 23 de la especificación de cumplimiento.
- **`--generate all`** escribe 2 archivos en `observability/` y 38 en `operations/` (28 eventos, 5 pruebas de handler, `test_authorizer.py`, `test_presigned_upload.py`, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`).

Las brechas que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`, con copia idéntica en `templates/gap-matrix.json`) asigna a este Skill son GAP-09 («Observabilidad y monitoreo»), GAP-10 («Suite de tests serverless»), GAP-11 («Seed de datos») y GAP-13 («Desarrollo local»), todas con estado máximo `cerrada`. GAP-14 («Idempotencia y reintentos») no tiene dueño y su estado máximo es `parcial`. El Skill evalúa las 14 brechas del catálogo, con la numeración de `GAP_ANALYSIS.md` (decisión P-7): el connection pooling (RDS Proxy) es GAP-07 y GAP-01 es el routing manual.

**Límites que este documento declara.** GAP-03 («Revocación de tokens») y GAP-14 exigen una decisión humana y su estado máximo es `parcial`. GAP-01, GAP-02, GAP-03 y GAP-08 son del Skill 03 o del Skill 04 con estado máximo `parcial`: el Validador informa «cobertura prevista» y nunca «cerrada». El Validador no despliega. `sam local` no se comprobó de punta a punta: el Skill genera `env.json` y `LOCAL_DEV.md`, y ninguna prueba arranca `sam local start-api`. Las propiedades 27, 28, 29 y 32 de la especificación de cumplimiento (tareas opcionales 16.5, 16.7, 16.10 y 16.13) solo tienen ejemplos y no una prueba con Hypothesis. La definición de cobertura de la tesis (29/29, la del diseño, o 28/29, la directa) es una decisión pendiente del investigador que registra `docs/CORRECCIONES_POST_VALIDACION.md`: el Validador informa las dos cifras y este documento no elige.

### Hechos de la implementación

Estos hechos se comprobaron contra el código de `skills/skill-05-validator/scripts/` y contra la sección «Hallazgos sin fila» de `docs/ITERACION_SKILL_05.md`. Sustituyen lo que el diseño de `skills-anteproyecto-compliance` diga en contra.

| # | Hecho | Dónde está | Relación con el diseño de skills-anteproyecto-compliance |
|---|---|---|---|
| H-1 | Códigos de salida: `0` ninguna comprobación falló (las advertencias se informan y no cambian el código); `1` entrada inválida o ausente (manifiesto inexistente, ilegible, que no es un JSON objeto, sin la lista `modules` o sin el objeto `summary`; `--workspace` que no es una carpeta; matriz de brechas ilegible; `--generate` que falla al escribir), con un mensaje de una línea y sin traceback; `2` algún paso `inválido`; `3` algún paso `no verificado`. Cuando coinciden `inválido` y `no verificado`, el código es 3. `argparse` termina con 2 si falta `--manifest` o `--generate` no es una de sus tres opciones, con un mensaje de uso distinto. | `main`, `exit_code_for`, `ManifestLoader.load` | Amplía el contrato del diseño: el 1 cubre más entradas que «manifiesto inexistente», el 3 cubre cualquier paso `no verificado` y no solo la ausencia de cfn-lint, y el 3 prevalece sobre el 2. |
| H-2 | `deployment_ready` es una función pura de los estados de los pasos de validación: verdadero únicamente si se ejecutó al menos un paso y todos los ejecutados están `aprobado`. Un paso `no ejecutado` no lo baja ni cuenta como aprobado. No depende de las brechas, de la completitud por endpoint ni de las advertencias. | `deployment_ready`, `ReportGenerator` | Concreta R15.6 y la Property 26. El código anterior lo hacía depender de `critical_pending == 0`; el estado de las brechas va solo en `gap-coverage.json`. |
| H-3 | cfn-lint se ejecuta como `cfn-lint --format json`, localizado con `shutil.which`, en un solo proceso sobre todas las plantillas existentes (en lotes de 100 rutas si hay más, por el límite de la línea de comandos de Windows). Solo el nivel `Error` invalida una plantilla; las `Warning` se informan aparte. Una salida que no es una lista JSON, un código distinto de 0 sin resultado o el límite de 900 s dejan el paso `no verificado`: nunca se convierten en una lista vacía de hallazgos. Una salida vacía con código 0 se acepta como lista vacía. | `TemplateValidator._run_cfn_lint`, `_cfn_lint_findings` | Concreta R15.1 y R15.4. El diseño llama «error fatal del paso» a una salida que no es JSON; el código deja el paso `no verificado`, escribe los reportes y termina con el código 3. |
| H-4 | `sam validate --lint --region us-east-1 --template-file <plantilla>` se ejecuta una vez por plantilla esperada y por la de observabilidad, no por las descubiertas. La región la exige `sam validate` y no se usa para ninguna llamada a AWS. Un rechazo es `inválido`. Si `sam` no termina en 300 s o no se puede ejecutar, esa plantilla queda `no verificado`. Sin `sam` el paso queda `no ejecutado`. | `TemplateValidator._run_sam_validate` | Concreta R15.2 y R15.3; añade el estado `no verificado` por plantilla y el límite de tiempo. |
| H-5 | Las plantillas que revisa son de tres clases: las seis esperadas (obligatorias; si falta una, el paso `plantillas esperadas` queda `inválido` y la plantilla lleva un Error con la regla `S05-NO-ENCONTRADO`), la de observabilidad si existe y todas las demás `*.yaml` y `*.yml` de `serverless-output/` («descubiertas», como las de `strangler/phases/` y `strangler/rollback/`). Quedan fuera `validation/`, `observability/` y `operations/` de primer nivel y las carpetas ocultas o de herramientas (`.aws-sam/`, `node_modules/`, `__pycache__/`). | `TemplateValidator.locate_templates`, `_discover_output_files` | Precisa R15.1: el diseño no decía qué plantillas cubre. Decisión de la iteración. |
| H-6 | `LambdaCodeValidator` aplica tres reglas con la línea: `S05-SINTAXIS` (`ast`), `S05-LAMBDA-HANDLER` (`lambda_handler` en el nivel superior del módulo como función, asignación o importación; un comentario o una cadena no cuenta) y `S05-DEPENDENCIA` (todo módulo de terceros importado está en el `requirements.txt` de la carpeta del archivo, por nombre de distribución: `jwt` se declara como `PyJWT`). `boto3` y `botocore` no se exigen porque el runtime de Lambda los incluye. Revisa los dos archivos esperados y todo `lambda_function.py` de `serverless-output/`. | `LambdaCodeValidator` | Concreta R15.5 y la Property 27. |
| H-7 | La última fase del API es `strangler/phases/template-api-phase-<N>.yaml` con el mayor N, comparado como número; sin fases, `strangler/template-api-gateway.yaml`. `CoverageAnalyzer`, `GapTracker` y `ObservabilityBuilder` usan la misma selección. Las fases anteriores y `strangler/rollback/` no cuentan. | `CoverageAnalyzer._final_phase`, `gap_tracking._template_files`, `observability._select_templates` | Precisa R16.1, R16.5 y R17.1: el diseño dice «plantilla de la fase final» sin fijar cómo se elige. |
| H-8 | La completitud por endpoint sale de las plantillas, no de `compute_target` del Manifiesto. `analyze` cuenta los endpoints directos con las cuatro verificaciones sobre el total de directos (para el monolito de referencia, 28 y 1 con transformación aparte) y `completeness` arma el objeto `endpoint_completeness` con `total`, `direct`, `requires_transformation`, `checks` y una fila por endpoint. Sin ninguna plantilla no declara 29 de 29. | `CoverageAnalyzer.analyze`, `completeness` | Concreta R16.1 y R16.2 y la Property 28; el diseño no definía el formato de `endpoint_completeness`. |
| H-9 | Las reglas de cada brecha son datos de `templates/gap-matrix.json` (copia de `docs/MATRIZ_BRECHAS.json`, D-9) y el total sale de la matriz: una matriz sintética de 17 brechas da `total_gaps = 17`. El estado es `cerrada` si `closed_when` no está vacía y se cumple entera; si no, `parcial` si `partial_when` no está vacía y se cumple; si no, `sin_automatizar`. Nunca supera a `max_status`. Una plantilla que cfn-lint o `sam validate --lint` rechazan no cuenta como evidencia de cierre. | `GapTracker._evaluate_gap`, `_evaluate_rule`, `_template_status` | Concreta R16.3 a R16.5 y la Property 30. La columna «Estado esperado» de la tabla «Reglas de brecha» del plan era una hipótesis de diseño; las pruebas de `test_s05_gap_tracking.py` fijan hoy esos estados. |
| H-10 | `gap-coverage.json` tiene como primer campo `_warning`, y después `schema_version`, `generated_from` (el Manifiesto en ruta relativa y la versión de la matriz), `total_gaps`, `gaps` y `endpoint_completeness`. No lleva marca de tiempo. Cada brecha lleva `id`, `status`, `max_status`, `evidence` (archivo y recurso hallado), `verifying_tests` y `missing`. Se escribe en UTF-8 sin BOM, con LF, sangría de 2 espacios y sin escapar los caracteres no ASCII. | `GapTracker.evaluate`, `dumps`, `write`; `main` añade `endpoint_completeness` | Define el formato que el diseño dejó abierto («consumible por el Medidor sin transformación»). |
| H-11 | Para toda brecha con `max_status = parcial` que llegó a `parcial`, la consola y los reportes escriben «parcial (cobertura prevista)». Ninguna brecha con tope `parcial` se informa `cerrada`. En la matriz las que tienen tope `parcial` son GAP-01, 02, 03, 04, 06, 07, 08, 12 y 14. | `GapTracker.label` | Concreta R16.7 y la regla de los límites declarados. |
| H-12 | Por cada función Lambda de las plantillas, la observabilidad define tres alarmas de `AWS/Lambda` (`Errors`, `Throttles` y `Duration` p95), un grupo de logs `/aws/lambda/<función>` con retención por parámetro y un filtro de métricas sobre ese grupo (patrón `?ERROR ?CRITICAL ?Traceback`) con un espacio de nombres propio. Si la plantilla de la función ya define su grupo de logs (el authorizer), no se crea otro con el mismo nombre. Además define las alarmas del API (`5XXError` y `Latency`), las de datos (`DatabaseConnections` del RDS Proxy y `ServerlessDatabaseCapacity` de Aurora), un tablero por módulo, uno de plataforma y un tema SNS con una suscripción de correo condicional a `AlertEmail`. El nombre de cada función sale de `Fn::ImportValue` del export `<Id>Name`; si no existe, de su `FunctionName` fijo; una función sin ninguno de los dos se informa en las notas y no se cubre. | `ObservabilityBuilder`, `read_plan` | Concreta R17.1 a R17.4; el diseño no fijaba de dónde sale el nombre de la función. |
| H-13 | Los umbrales y la retención son parámetros `Number` con valor por defecto y cada métrica tiene el suyo, porque sus unidades difieren. Hay 11 parámetros fijos (ver «Data Models») y la plantilla solo declara los que algo usa; se añaden `ApiStageName` y los nombres de función que hereda de otras plantillas. La guía documenta el nombre y el valor por defecto de cada uno. | `FIXED_PARAMETERS`, `_guide` | Concreta R17.3. Los acuerdos de nivel de servicio del negocio no están en el código fuente. |
| H-14 | La etapa del API no lleva registro de ejecución ni de acceso y la plantilla no declara `AWS::ApiGateway::Account`, porque la cuenta de evaluación no tiene configurado el `cloudwatchRoleArn` de API Gateway y activar el registro haría fallar la creación de la etapa. El trazado (`Tracing: Active` y `TracingEnabled: true`) lo generan los Skills 03 y 04 y el Validador lo exige por función al evaluar GAP-09. | `ObservabilityBuilder`; regla de GAP-09 | Decisión aprobada de la iteración; concreta R17.2. |
| H-15 | Al añadir una función Lambda a una plantilla sin regenerar la observabilidad, GAP-09 baja a `parcial` y `missing` nombra, por cada regla sin cumplir (la alarma y el filtro de métricas sobre el grupo de logs), las funciones sin cubrir (hasta 8 y un resumen del resto), sin nombrar las ya cubiertas. La falta de observabilidad no cambia el código de salida: no es un Error de validación. Sin la carpeta `observability/`, GAP-09 queda `sin_automatizar`. | regla `per: lambda_function` de GAP-09, `_evaluate_rule` | Concreta R17.4 y la Property 31. |
| H-16 | `OperationsBuilder` escribe `events/<id>.json` por endpoint de despliegue directo (ninguno para el que requiere transformación; `_warning` primero, sin marca de tiempo, token `REEMPLAZAR_TOKEN_DE_PRUEBA` y cuenta de ejemplo `123456789012`), `tests/test_handlers_<modulo>.py` (una prueba por endpoint; la ruta del handler es el parámetro `HANDLER_PATH_<MODULO>` y, si el archivo no existe, la prueba se omite), `tests/test_authorizer.py` (`AUTHORIZER_HANDLER_PATH`), `tests/test_presigned_upload.py` (`PRESIGNED_HANDLER_PATH`), `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`. Nunca borra un archivo existente. Sin `persistence/db-layer/models`, o sin tablas en ellos, no escribe `seed_dev_data.py` y una nota nombra la carpeta que falta. | `OperationsBuilder.build`, `write` | Concreta R18.1 a R18.5. |
| H-17 | `env.json` tiene el formato de `sam local start-api --env-vars`: un objeto por función, con las mismas claves que las variables de entorno que la función declara (las de `Globals.Function` incluidas). El valor es el literal de la plantilla o el valor por defecto del parámetro al que apunta un `!Ref` escalar; los parámetros SSM, los secretos, las importaciones, las demás expresiones y cualquier cuenta distinta de la de ejemplo llevan el marcador `REEMPLAZAR_<VARIABLE>`. No lleva `_warning`, porque SAM CLI exige que cada valor de la raíz sea un objeto. | `operations.py` | Concreta R18.4 y la Property 32. |
| H-18 | El `deployment-checklist.md` sigue las guías de los Skills 03 y 04: despliega cada plantilla con `--capabilities CAPABILITY_IAM`, nombra los stacks `upload-s3-stack` y `upload-lambda-stack` del Skill 04 y prueba `GET /upload-url` con el JWT en la cabecera `Authorization`. Marca como hecha la casilla de cfn-lint solo si no hubo Errores y el paso quedó `aprobado`, y la de cobertura solo si el porcentaje de endpoints directos es 100. | `ReportGenerator.generate_deployment_checklist` | Corrige el checklist anterior, que pedía `POST /upload-url` y desplegaba el authorizer sin las capacidades. |
| H-19 | Toda salida es reproducible: UTF-8 sin BOM, LF, sin reloj, sin identificadores al azar y sin rutas del equipo. La única marca de tiempo es la línea `Fecha de generación: AAAA-MM-DD` de los dos reportes `.md` y del checklist; los JSON y las plantillas no la llevan. Los JSON y los `.md` empiezan con la advertencia de revisión profesional. La salida de las herramientas externas que citan los reportes no contiene la ruta absoluta del workspace. | `OutputWriter._write_file`, `generation_date`, `_snippet` | D-16 y R27.1. |
| H-20 | `templates/` contiene `gap-matrix.json` y las tres referencias que la prueba de sincronía compara byte a byte con la salida del Validador: `template-observability.reference.yaml`, `seed_dev_data.reference.py` y `env.reference.json`. `.gitattributes` fija LF para ellas. | `templates/`, `test_s05_reference_templates_in_sync.py` | Concreta R24.3. |
| H-21 | Contrato de pruebas: las pruebas del Skill están en `skills/skill-05-validator/scripts/tests/` (archivos `test_s05_*.py` y `test_chain_default_layout.py`) y llevan el marcador `skill05` que `conftest.py` asigna por la ruta. Las propiedades 26, 30 y 31 tienen una prueba con Hypothesis; las 27, 28, 29 y 32 se ejercitan con ejemplos (ver «Cobertura pendiente»). | Sección «Testing Strategy» | Amplía la tabla «Estrategia de pruebas y puerta de salida (Skill 05)» con los archivos `*_module.py`, `test_s05_template_inventory.py`, `test_s05_reference_templates_in_sync.py` y `test_s05_versions.py`. |

### Decisiones de diseño

Cada decisión indica la alternativa descartada y la cláusula que la motiva. Los números D-n, P-n y los R<n> de la columna Cláusula son los de `skills-anteproyecto-compliance`; los H-n remiten a la tabla «Hechos de la implementación» de este documento. Las filas «Iteración» son decisiones de la sección «Hallazgos sin fila» de `docs/ITERACION_SKILL_05.md` que el código aplica; este documento las cita por lo que deciden y no por su número.

| # | Decisión | Alternativas descartadas | Motivo | Cláusula |
|---|---|---|---|---|
| P-1 | La observabilidad y la operación viven en este Skill: tiene tres funciones (validar, observabilidad, operación) y un solo script de entrada. Los Skills 03 y 04 solo activan el trazado. | Que los Skills 03 y 04 generen alarmas y tableros; un sexto Skill | El anteproyecto describe cinco Skills. El Skill 05 es el único que lee las plantillas de los otros tres, de modo que una sola plantilla de observabilidad cubre todas las funciones (H-12). | RES-5, OG, OE3, R17, R18 |
| D-3 | Un único script de entrada, `validate_infrastructure.py`, con `--generate {observability,operations,all}`. La lógica nueva va en cuatro módulos hermanos que el script importa por la ruta de su propia carpeta. | Un script por función; importar código de otro Skill | `test_skill_format.py` exige que el `SKILL.md` nombre un solo script. El Skill instalado solo en `.kiro/skills/skill-05-validator/` debe funcionar sin código de otro Skill. | OE2, R25.2 |
| P-7 | Las 14 brechas llevan la numeración de `GAP_ANALYSIS.md`: el connection pooling (RDS Proxy) es GAP-07 y GAP-01 es el routing manual. | Ampliar el catálogo a más de 14 brechas; renumerar `GAP_ANALYSIS.md` | Ampliar el catálogo cambiaría la suma de la rúbrica y la cifra de 14 brechas del anteproyecto. | OE1, MET-2 |
| P-9 | `seed_dev_data.py` se genera desde los modelos adaptados del Skill 02 y exige confirmar el destino exacto. No hay migración de datos de producción. | Migrar datos de producción | El anteproyecto excluye la migración de datos de producción (ALC-X). | R18.3, ALC-X |
| D-8 | `cerrada` es por artefacto: existen los recursos o archivos que la regla pide. Comprobar que funcionan (ejecutar los `verifying_tests`) es del Medidor. | Que el Validador ejecute pytest; informar constantes | El Validador es un Skill instalable sin pytest (H-9). | R16.3 |
| D-9 | Las reglas de cada brecha son datos de `templates/gap-matrix.json`, copia de `docs/MATRIZ_BRECHAS.json`, y el total de brechas sale de la matriz. | Que el Skill lea `docs/`; reglas en el código; fijar 14 como constante | El Skill debe funcionar instalado fuera de este repositorio y `test_gap_matrix.py` exige que la copia sea idéntica a la fuente. Cambiar una regla no exige tocar código (H-9). | OE1, MET-2, R16.4, R24.1 |
| D-16 | Los JSON llevan `_warning` como primer campo y ninguna marca de tiempo. La fecha va solo en la línea `Fecha de generación:` de los dos reportes `.md` y del checklist. | Una marca de tiempo en los JSON; fechar las plantillas | Dos ejecuciones con las mismas entradas dan los mismos bytes, salvo esa línea (H-19). | OE4, R27.1 |
| D-18 | La advertencia de revisión profesional y la nota de servicios propietarios se escriben con el bloque común `# BEGIN common:professional-review` ... `# END common:professional-review`, copiado en `gap_tracking.py`, `observability.py` y `operations.py`. | Importar el bloque desde una biblioteca común | Cada Skill es independiente y no puede importar código de otro. | ETI, R28.4, R28.5 |
| Iteración | `deployment_ready` es una función pura de los estados de los pasos de validación. No mira las brechas, la completitud por endpoint ni las advertencias. | Que dependa de `critical_pending == 0` (el código anterior); contar un paso `no ejecutado` como aprobado | El estado de una brecha no dice si una plantilla se despliega, y un paso que no corrió no prueba nada (H-2). | R15.6, MET-3 |
| Iteración | Cuatro estados para un paso (`aprobado`, `no ejecutado`, `no verificado`, `inválido`) y el código de salida 3 cuando algo no se pudo verificar. | Un booleano `valid`; tratar la ausencia de cfn-lint como un Error (código 2) | La ausencia de cfn-lint no es un resultado de validación. Con `no verificado` el Validador no imprime «Validación EXITOSA» (H-1, H-3). | R15.3, R15.4, R15.6 |
| Iteración | cfn-lint y `sam` se localizan con `shutil.which` y se ejecutan como subprocesos: cfn-lint una vez sobre todas las plantillas y `sam validate --lint` una vez por plantilla esperada y por la de observabilidad. | Importar cfn-lint como biblioteca; una invocación de cfn-lint por plantilla; `sam` sobre las plantillas descubiertas | El Skill usa solo la biblioteca estándar y la salida JSON de la línea de comandos es la que usa la prueba de referencia (`lint_findings`). Cada `sam validate --lint` tarda unos 8 s (H-3, H-4). | R15.1, R15.2 |
| Iteración | Se revisan las seis plantillas esperadas, la de observabilidad y todas las demás `*.yaml` y `*.yml` de `serverless-output/`. | Revisar solo las seis esperadas | Con solo las seis esperadas, una plantilla rota de `strangler/phases/` o de `strangler/rollback/` quedaba sin revisar (H-5). | R15.1 |
| Iteración | La completitud por endpoint sale de las plantillas, con cuatro verificaciones separadas por endpoint, y el endpoint con transformación se cuenta aparte. | Contar `compute_target == "lambda"` del Manifiesto | Sin ninguna plantilla el código anterior informaba 29 de 29 y contaba como directo el endpoint con transformación (H-8). | R16.1, R16.2, MET-1 |
| Iteración | La etapa del API no lleva registro de ejecución ni de acceso y la plantilla de observabilidad no declara `AWS::ApiGateway::Account`. | Activar el registro | La cuenta de evaluación no tiene configurado el `cloudwatchRoleArn` de API Gateway y activar el registro haría fallar la creación de la etapa (H-14). | R17.2, ALC-X |
| Iteración | `env.json` no lleva `_warning`. | Llevar `_warning` como primer campo, como los demás JSON | SAM CLI exige que cada valor de la raíz sea un objeto (H-17). | R18.4 |
| Iteración | La ruta de cada handler es un parámetro de las pruebas generadas (`HANDLER_PATH_<MODULO>`), con `functions/<modulo>/handler.py` por defecto. Si el archivo no existe, la prueba se omite con un mensaje. | Fijar la ruta; fallar si el archivo no existe | Ningún Skill genera los handlers (ALC-X) y el desarrollador decide dónde los pone. El valor por defecto es una suposición (ver «Cobertura pendiente»). | R18.1 |

---

## Architecture

El script `validate_infrastructure.py` carga el manifiesto y la matriz de brechas, genera la observabilidad y la operación si se le pide, valida las plantillas y el código Lambda, calcula el estado de las brechas y la completitud por endpoint, y solo entonces escribe los cuatro archivos de validación.

```mermaid
flowchart TD
    CLI["main()\nargparse: falta --manifest o --generate no es una de sus tres opciones: código 2 de uso"]
    ML["ManifestLoader.load\nmanifiesto inexistente, ilegible, sin modules o sin summary: código 1\n--workspace que no es una carpeta: código 1"]
    GT["GapTracker.load\nmatriz de brechas ilegible o con una regla mal formada: código 1"]
    GEN["--generate: C05.4 ObservabilityBuilder y C05.5 OperationsBuilder\nescriben observability/ y operations/ antes de validar\nfalla la generación: código 1"]
    TV["C05.1 TemplateValidator\ncfn-lint y sam validate --lint por shutil.which"]
    LV["C05.1 LambdaCodeValidator\nast y requirements.txt"]
    GP["C05.3 GapTracker.evaluate\nestado de las 14 brechas"]
    CA["C05.2 CoverageAnalyzer\ncuatro verificaciones por endpoint"]
    RG["ReportGenerator\ndeployment_ready y código de salida desde los estados de los pasos"]
    WR["OutputWriter\nUTF-8 sin BOM, LF\n4 archivos en --output"]
    EX["Código de salida\n0, 2 o 3"]

    CLI --> ML
    ML --> GT
    GT -->|"con --generate"| GEN
    GT --> TV
    GEN --> TV
    TV --> LV
    TV --> GP
    LV --> RG
    TV --> RG
    GP --> CA
    GP --> RG
    CA --> RG
    RG --> WR
    WR --> EX
```

### Principios arquitectónicos del script

1. **Solo biblioteca estándar:** el script y sus cuatro módulos hermanos usan exclusivamente la biblioteca estándar de Python 3.9 o superior. `cfn-lint` y `sam` son programas externos que se localizan con `shutil.which` y se ejecutan como subprocesos, sin entrada estándar y con un límite de 900 s (cfn-lint) y 300 s (`sam`). Ningún Skill importa código de otro (D-3, D-18).
2. **Sin AWS ni red:** ni `cfn-lint` ni `sam validate --lint` necesitan credenciales. La región `us-east-1` que recibe `sam validate` es un requisito de esa orden y no se usa para ninguna llamada a AWS (H-4). Las pruebas, el script de datos y `sam local` que genera el Skill nunca se ejecutan durante la generación ni la validación.
3. **Escritura acotada:** la validación escribe solo en `--output`. `--generate` escribe solo `observability/` y `operations/` bajo `serverless-output/`, y nunca modifica las plantillas ni el código de los Skills 02 a 04 ni borra un archivo existente.
4. **Generar antes de validar:** con `--generate`, las dos carpetas se escriben antes de validar, de modo que cfn-lint, `sam validate --lint` y `gap-coverage.json` ven lo generado en la misma ejecución.
5. **Entrada resuelta antes de escribir:** el manifiesto, el workspace y la matriz de brechas se leen antes de generar o de escribir nada. Si alguno falla, el Validador termina con el código 1 y no escribe los reportes. Un error de escritura de los reportes sí puede dejar archivos a medias (ver «Cobertura pendiente»).
6. **Estados y no booleanos:** cada paso de validación tiene uno de cuatro estados. `deployment_ready` y el código de salida son funciones puras de esos estados (H-2).
7. **Brechas como datos:** las reglas de cada brecha están en `templates/gap-matrix.json` y el número de brechas sale de la matriz que se carga (H-9).
8. **Salida determinista:** mismo manifiesto y mismas plantillas dan los mismos bytes, salvo la línea `Fecha de generación:` de los `.md` (H-19). Los archivos se escriben en UTF-8 sin BOM y con LF.

---

## Components and Interfaces

El diseño de `skills-anteproyecto-compliance` nombra los componentes C05.1 a C05.5. `main`, `ManifestLoader`, `ReportGenerator` y `OutputWriter` forman parte de C05.1 y C05.2 y no tienen identificador propio. `TemplateInventory` (`template_inventory.py`) es el lector de plantillas que usan C05.2 a C05.5; su cabecera lo ubica en C05.1. Es un lector y no un validador: lee lo que dice una plantilla, aunque CloudFormation la rechace, y solo falla con un mensaje de una línea que empieza por el nombre del archivo cuando no la puede leer (`TemplateInventoryError`).

| Componente | Archivo | Clase o función principal |
|---|---|---|
| C05.1 | `validate_infrastructure.py` | `TemplateValidator`, `LambdaCodeValidator` |
| C05.2 | `validate_infrastructure.py` | `CoverageAnalyzer` |
| C05.3 | `gap_tracking.py` | `GapTracker` |
| C05.4 | `observability.py` | `ObservabilityBuilder`, `generate_observability` |
| C05.5 | `operations.py` | `OperationsBuilder`, `generate_operations` |

### C05.1 — Validación de plantillas y de código Lambda (`TemplateValidator`, `LambdaCodeValidator`)

**Responsabilidad:** validar las plantillas con `cfn-lint` y `sam validate --lint` reales y el código Lambda con `ast`, y entregar cada hallazgo con regla, línea y mensaje. No busca texto en las plantillas ni sustituye a las herramientas: lo que informa es lo que ellas encuentran (Property 26). Ninguna de las dos clases llama a AWS.

**Interfaz de `TemplateValidator`.** `TemplateValidator(workspace_root, verbose=False, which=shutil.which)`:

| Método | Qué devuelve |
|---|---|
| `locate_templates()` | Una entrada por plantilla, en este orden: las seis esperadas (existan o no), la de observabilidad si existe y las descubiertas, por orden alfabético |
| `validate()` | La pareja `(resultados por plantilla, pasos)`. Los pasos son `plantillas esperadas`, `cfn-lint` y `sam validate --lint` |

Cada entrada de plantilla tiene `path` (relativa al workspace, con `/`), `kind` (`esperada`, `observabilidad` o `descubierta`), `skill`, `status` (el peor estado de la plantilla: `inválido` > `no verificado` > `aprobado`), `errors` y `warnings`; las plantillas que `sam` revisa llevan además `sam` con `status`, `exit_code` y `output`. Cada hallazgo es un objeto con `rule`, `line`, `message` y, cuando cfn-lint lo da, `column`. Los hallazgos van ordenados por línea, columna, regla y mensaje.

**Los cuatro pasos del reporte.** Cada paso tiene `name`, `status` y `detail`. Es lo que lee `deployment_ready` (sección siguiente).

| Paso | Qué ejecuta | Estados que puede tener |
|---|---|---|
| `plantillas esperadas` | Comprueba que existen las seis plantillas esperadas | `aprobado`; `inválido` si falta alguna (la plantilla lleva un Error con la regla `S05-NO-ENCONTRADO` y el detalle lista las que faltan) |
| `cfn-lint` | `cfn-lint --format json` en un solo proceso sobre todas las plantillas que existen, en lotes de 100 rutas si hay más | `aprobado`; `inválido` si hay al menos un Error; `no verificado` si `cfn-lint` no está en el `PATH`, si no devuelve una lista JSON, si termina con un código distinto de 0 sin resultado o si pasa de 900 s; `no ejecutado` si no hay ninguna plantilla que revisar |
| `sam validate --lint` | `sam validate --lint --region us-east-1 --template-file <plantilla>`, una vez por plantilla esperada y por la de observabilidad, con 300 s por plantilla | `aprobado`; `inválido` si `sam` rechaza alguna plantilla; `no verificado` si alguna no terminó en 300 s o no se pudo ejecutar y ninguna se rechazó; `no ejecutado` si `sam` no está en el `PATH` o no hay plantillas que validar |
| `código Lambda (ast y requirements.txt)` | `LambdaCodeValidator` sobre los archivos de código | `aprobado`; `inválido` si algún archivo tiene un hallazgo |

Solo el nivel `Error` de cfn-lint invalida una plantilla. Las `Warning` se guardan en `warnings`, se informan aparte en el reporte y en la consola, y no cambian el código de salida. Un hallazgo de cfn-lint sobre un archivo que el Validador no pasó (una ruta que no corresponde a ninguna plantilla de la lista) cuenta igualmente como Error del paso. Cuando `cfn-lint` queda `no verificado`, las plantillas existentes quedan `no verificado` y se descartan los hallazgos parciales: el paso nunca se convierte en una lista vacía. La salida de `sam` y de cfn-lint que cita el reporte se recorta a 600 caracteres, sin la ruta absoluta del workspace y con `/` como separador.

**Qué plantillas se revisan.** Son tres clases (H-5): las seis esperadas, que son obligatorias (`persistence/template-vpc.yaml`, `persistence/template-rds.yaml`, `strangler/template-api-gateway.yaml`, `strangler/template-authorizer.yaml`, `uploads/template-s3.yaml` y `uploads/template-presigned-lambda.yaml`); la de observabilidad (`observability/template-observability.yaml`), si existe; y las descubiertas, que son todas las demás `*.yaml` y `*.yml` de `serverless-output/`. La búsqueda recorre las carpetas en orden alfabético y excluye `validation/`, `observability/` y `operations/` de primer nivel y las carpetas ocultas o de herramientas (`.aws-sam/`, `node_modules/`, `__pycache__/`). Con la salida completa del monolito de referencia son 28 plantillas: 6 esperadas, 1 de observabilidad y 21 descubiertas.

**`LambdaCodeValidator`.** `LambdaCodeValidator(workspace_root, verbose=False)` revisa los dos archivos esperados (`strangler/authorizer/lambda_function.py` y `uploads/presigned-function/lambda_function.py`) y todo `lambda_function.py` que halle bajo `serverless-output/`, con la misma exclusión de carpetas. Un archivo esperado que falta lleva el Error `S05-NO-ENCONTRADO` y uno que no se puede leer, `S05-LECTURA`. Las reglas (H-6):

| Regla | Qué comprueba |
|---|---|
| `S05-SINTAXIS` | El archivo se analiza con `ast.parse`; el hallazgo lleva la línea y la columna del error. Si no se puede analizar, no se aplican las otras dos reglas |
| `S05-LAMBDA-HANDLER` | `lambda_handler` está definido en el nivel superior del módulo, como `def`, `async def`, asignación (con o sin anotación) o importación. Un comentario o una cadena con `def lambda_handler` no cuenta |
| `S05-DEPENDENCIA` | Cada módulo de terceros que el archivo importa, en cualquier parte y con una importación absoluta, está declarado en el `requirements.txt` de la carpeta del archivo. No cuentan como terceros la biblioteca estándar, `boto3` y `botocore` (el runtime de Lambda los incluye) ni un módulo o carpeta hermano. Se declara por nombre de distribución, sin distinguir mayúsculas ni `-`, `_` o `.`, sin versión, extras ni comentarios, y con los archivos que incluya `-r`; `jwt` se declara como `PyJWT` (tabla `DISTRIBUTION_NAMES`). El mensaje distingue «no está declarado en requirements.txt» de «el paquete no tiene requirements.txt» |

Con la salida de los Skills 03 y 04, el authorizer importa `jwt`, que su `requirements.txt` declara como `PyJWT`, y la función prefirmada solo importa la biblioteca estándar y `boto3`.

### Estados de certeza y `deployment_ready`

El estado de un paso nunca se reduce a un booleano optimista. Hay cuatro valores (constantes `STATUS_*` de `validate_infrastructure.py`):

| Estado | Significado | Efecto en el reporte |
|---|---|---|
| `aprobado` | El paso se ejecutó y no encontró problemas | Cuenta como ejecutado y aprobado |
| `no ejecutado` | La herramienta opcional (`sam`) no está disponible, o no hay nada que revisar | Se lista en `not_executed`; ni aprueba ni falla |
| `no verificado` | La herramienta crítica (cfn-lint) no está disponible o no dio un resultado utilizable, o `sam` no terminó | Baja `deployment_ready`; el código de salida es 3 |
| `inválido` | El paso se ejecutó y encontró al menos un Error | Baja `deployment_ready`; el código de salida es 2 |

`deployment_ready(statuses)` y `exit_code_for(statuses)` son funciones puras de los estados de los cuatro pasos (H-2, Property 26):

- `deployment_ready` es verdadero si y solo si se ejecutó al menos un paso y todos los ejecutados están `aprobado`. Un paso `no ejecutado` no cuenta como ejecutado: no baja el resultado ni lo respalda. No depende de las brechas, de la completitud por endpoint ni de las advertencias. En el `main` actual los pasos `plantillas esperadas` y `código Lambda` siempre se ejecutan, de modo que la condición «al menos un paso» protege a la función cuando se la llama con otros datos.
- `exit_code_for` devuelve 3 si algún paso está `no verificado`, 2 si alguno está `inválido` y 0 en otro caso. Cuando coinciden `no verificado` e `inválido` el código es 3: no se declara éxito ni se oculta que algo no se pudo verificar.

| Pasos | `deployment_ready` | Código de salida |
|---|---|---|
| Todos `aprobado` | verdadero | 0 |
| Todos `aprobado` salvo `sam validate --lint`, `no ejecutado` | verdadero, y el reporte lo lista en `not_executed` | 0 |
| Algún paso `inválido` y ninguno `no verificado` | falso | 2 |
| Algún paso `no verificado` (con o sin otro `inválido`) | falso | 3 |

El reporte lleva además `status`: `success`, `warning` (el código de salida es 0 y cfn-lint dio advertencias), `error` (código 2) o `unverified` (código 3). Cuando el código es 3, la consola imprime «Validación NO VERIFICADA» y, si el paso `cfn-lint` quedó `no verificado`, la orden de instalación `python -m pip install cfn-lint`. Nunca imprime «Validación EXITOSA».

La misma disciplina rige a `GapTracker`: una brecha solo sube de `sin_automatizar` a `parcial` o `cerrada` con evidencia objetiva (un archivo o un recurso hallado en la salida), y nunca por omisión de la comprobación.

### C05.2 — Completitud por endpoint (`CoverageAnalyzer`)

**Responsabilidad:** informar, endpoint por endpoint, cuatro verificaciones separadas que salen de las plantillas de la salida y no de `compute_target` del Manifiesto, y contar aparte el endpoint con transformación arquitectónica (R16.1, R16.2, MET-1). Lo que calcula no entra en `deployment_ready` ni cambia el código de salida.

**Interfaz.** `CoverageAnalyzer(manifest, workspace_root, gaps=None)`, con `gaps` el documento de `GapTracker.evaluate` (da el estado de las brechas para la cuarta verificación):

| Método | Qué devuelve |
|---|---|
| `completeness()` | El objeto `endpoint_completeness` de `gap-coverage.json` (ver «Data Models») |
| `analyze()` | El resumen `coverage` de `validation-report.json`: `total_endpoints`, `direct_endpoints`, `requires_transformation`, `covered_endpoints` y `percentage` |

**Las cuatro verificaciones.** Cada una tiene su propio valor booleano por endpoint:

| Verificación | Se cumple cuando |
|---|---|
| `route_in_final_phase` | La plantilla de la última fase del API tiene un `AWS::ApiGateway::Method` con el mismo método y la misma ruta, sin distinguir la barra final. La ruta se arma con los `PathPart` de la cadena de `ParentId` del recurso del método |
| `compute_defined` | Con `compute_target = lambda`, la plantilla de la última fase define una función del módulo (su id lógico sin el sufijo `Function` coincide con el nombre del módulo, sin distinguir mayúsculas ni separadores). Con `fargate`, `strangler/compute/template-fargate.yaml` define un `AWS::ECS::Service`; con `app_runner`, `strangler/compute/template-app-runner.yaml` define un `AWS::AppRunner::Service` |
| `authorization_matches` | Con `auth_required` verdadero, el método tiene `AuthorizationType: CUSTOM` y un `AuthorizerId` que apunta a un `AWS::ApiGateway::Authorizer` de la misma plantilla (un `AuthorizerId` que no es una referencia local, como una importación, se acepta porque no se puede comprobar). Con `auth_required` falso, el método tiene `NONE` y ningún authorizer. Sin el método de la ruta, no se cumple |
| `blocking_anti_patterns_resolved` | Cada anti-patrón del endpoint con `severity = critical` cita brechas en `gap_ids` y todas están `cerrada` en `gaps`. Un anti-patrón crítico sin brechas que lo respalden no está resuelto. Un endpoint sin anti-patrones críticos cumple la verificación |

**Última fase del API (H-7).** Es `strangler/phases/template-api-phase-<N>.yaml` con el mayor N, comparado como número (la fase 10 va después de la 2). Sin fases, es `strangler/template-api-gateway.yaml`. Las fases anteriores no cuentan. Sin la plantilla de la última fase, no se cumplen la ruta, el cómputo en Lambda ni la autorización de ningún endpoint: el Validador no declara 29 de 29 por omisión.

**Conteo (H-8).** `completeness` lleva `total`, `direct`, `requires_transformation`, `checks` (cuántos endpoints cumplen cada verificación) y `endpoints` (una fila por endpoint). `analyze` cuenta los endpoints directos con las cuatro verificaciones sobre el total de directos y deja el endpoint con transformación en `requires_transformation`; `percentage` es el cociente redondeado a dos decimales, y 0.0 si no hay endpoints directos.

**Resultado con el monolito de referencia** y la salida completa de los Skills 01 a 04 (medido con `--generate all`):

| Cifra | Valor |
|---|---|
| `total`, `direct` y `requires_transformation` | 29, 28 y 1 |
| `checks` (`route_in_final_phase`, `compute_defined`, `authorization_matches`, `blocking_anti_patterns_resolved`) | 29, 29, 29 y 28 |
| `coverage` | 28 endpoints directos completos de 28 (100.0 %), y 1 con transformación aparte |

`transacciones.subir_adjunto` no cumple la cuarta verificación porque conserva `AP-local-filesystem`, con `severity = critical`, y GAP-02 queda `parcial` (su estado máximo), nunca `cerrada`. Por eso el Validador informa las dos cifras de cobertura (`total` y `direct`) y no elige entre 29/29 y 28/29: es la decisión pendiente del investigador que registra `docs/CORRECCIONES_POST_VALIDACION.md` (ver «Cobertura pendiente»).

### C05.3 — Seguimiento de brechas (`gap_tracking.py`, `GapTracker`)

**Responsabilidad:** calcular el Estado_Brecha de cada brecha de la matriz con reglas que son datos, citar la evidencia que lo motiva y armar `gap-coverage.json`. Es por artefacto: `cerrada` significa que existen los recursos o archivos que la regla pide, no que funcionen (D-8). Ejecutar los `verifying_tests` es tarea del Medidor. El módulo usa solo la biblioteca estándar y `template_inventory.py`, no lee el reloj y no llama a ningún programa externo.

**Interfaz.** `GapTracker(matrix, source="gap-matrix.json")` y:

| Miembro | Qué hace |
|---|---|
| `GapTracker.load(path=None)` | Lee la matriz, por defecto `<Skill>/templates/gap-matrix.json`, en UTF-8 con o sin BOM. Lanza `GapTrackerError` si falta, no es JSON o una regla está mal formada |
| `tracker.evaluate(workspace_root, manifest, manifest_path=None, template_results=None)` | Devuelve el documento de `gap-coverage.json` sin `endpoint_completeness`. `manifest` da los módulos y los endpoints de las reglas `per`; `template_results` son los resultados de `TemplateValidator` |
| `GapTracker.dumps(document)` y `GapTracker.write(path, document)` | JSON con sangría de 2, sin escapar los caracteres no ASCII, con un salto final, UTF-8 sin BOM y LF |
| `GapTracker.summarize(document)` | `total` y cuántas brechas hay en `cerrada`, `parcial` y `sin_automatizar` |
| `GapTracker.label(entry)` | El estado para los informes: «parcial (cobertura prevista)» si el tope de la brecha es `parcial` y llegó a `parcial`; si no, el estado tal cual |
| `tracker.titles` | `{id: título}` de la matriz |

**Cálculo del estado (H-9).** Para cada brecha, en el orden de la matriz: `cerrada` si `closed_when` no está vacía y se cumplen todas sus reglas; si no, `parcial` si `partial_when` no está vacía y se cumplen todas las suyas; si no, `sin_automatizar`. Una lista vacía nunca se cumple. El resultado no supera a `max_status`. `missing` lista, en lenguaje llano, las condiciones de `closed_when` que no se cumplieron, y queda vacía si se cumplieron todas aunque el tope impida `cerrada`.

**Claves de una regla.** Las rutas son relativas a `serverless-output/`. Una clave que no existe, una regla sin `file`, `template` ni `property`, o una combinación inválida lanza `GapTrackerError` al cargar la matriz: una regla mal escrita no se ignora en silencio.

| Clave | Qué pide |
|---|---|
| `file` | Archivos que existen (con `*`, `?` o `[` es un patrón). `contains` exige ese texto dentro del archivo |
| `template` y `resource_type` | Recursos de ese tipo en la plantilla. `property` los limita a los que tienen ese texto en su bloque, sin contar los comentarios |
| `template` y `parameter` | Que el parámetro exista en la plantilla |
| `property` sin `resource_type` | Funciones Lambda cuyo bloque contiene ese texto, de la plantilla indicada o de toda la salida (`Globals` no se resuelve: el texto debe estar en la función) |
| `at_least` | Mínimo de elementos hallados (1 por defecto) |
| `per` | Cada unidad (`lambda_function`, `module`, `endpoint` o `direct_endpoint`) necesita al menos un elemento que la nombre |

La regla `per` no se cumple por vacuidad y no basta con contar: quitar las alarmas de una sola función baja la brecha aunque queden las de las demás (Property 30 y 31). Un recurso nombra a una función si su texto, o el de los recursos de la misma plantilla a los que hace referencia hasta dos niveles (así un filtro de métricas llega a la función por su grupo de logs), menciona el id lógico de la función, el nombre de su export `<Id>Name` o su `FunctionName` fijo. Las unidades `lambda_function` salen de la plantilla de la última fase del API y de las demás de la salida, con la misma selección que `ObservabilityBuilder` (H-7).

**Plantilla que no pasa la validación.** Una regla de `closed_when` con `template` solo se cumple si el estado de esa plantilla en `TemplateValidator` es `aprobado`. Una plantilla `inválido` o `no verificado` no es evidencia de cierre y no impide `parcial`. Medido sin cfn-lint ni `sam`: GAP-09 baja de `cerrada` a `parcial` y `missing` dice «la plantilla no pasó la validación de cfn-lint o de sam validate (estado no verificado)».

**Reglas de las brechas del Skill 05** (GAP-09, GAP-10, GAP-11 y GAP-13, con estado máximo `cerrada`):

| Brecha | `closed_when` | `partial_when` |
|---|---|---|
| GAP-09, observabilidad y monitoreo | En `observability/template-observability.yaml`: una alarma `AWS::CloudWatch::Alarm` por cada función Lambda, un tablero `AWS::CloudWatch::Dashboard` por cada módulo y un filtro `AWS::Logs::MetricFilter` por cada función; y `Tracing: Active` en cada función Lambda de las plantillas | Al menos una alarma en esa plantilla |
| GAP-10, suite de tests serverless | En `operations/`: un evento de `events/*.json` por cada endpoint de despliegue directo, un `tests/test_handlers_*.py` por cada módulo, un `tests/test_*authorizer*.py` y un `tests/test_*presigned*.py` | Al menos un `tests/test_handlers_*.py` |
| GAP-11, seed de datos | `operations/seed_dev_data.py` | Ninguna: queda `cerrada` o `sin_automatizar` |
| GAP-13, desarrollo local | `operations/env.json` y `operations/LOCAL_DEV.md` con el texto `sam local start-api` | `operations/env.json` |

**Brechas con tope `parcial` (H-11).** GAP-01, 02, 03, 04, 06, 07, 08, 12 y 14. GAP-03 y GAP-14 lo tienen por exigir una decisión humana (fail-open frente a fail-closed, e idempotencia y reintentos). GAP-14 no tiene dueño ni reglas y queda `sin_automatizar`. GAP-01, 02, 03 y 08 son del Skill 03 o del Skill 04: el Validador las informa «parcial (cobertura prevista)» y nunca «cerrada».

**Resultado con la cadena 01 a 05** del monolito de referencia (medido con `--generate all`): 5 brechas `cerrada` (GAP-05, 09, 10, 11 y 13), 8 `parcial` (GAP-01, 02, 03, 04, 06, 07, 08 y 12) y 1 `sin_automatizar` (GAP-14). La evidencia de GAP-09, por ejemplo, cita 25 alarmas de 7 funciones, 6 tableros de 5 módulos, 7 filtros de métricas y `Tracing: Active` en las 7 funciones.

### C05.4 — Observabilidad (`observability.py`, `ObservabilityBuilder`)

**Responsabilidad:** leer las plantillas que dejan los Skills 02 a 04 y escribir `observability/template-observability.yaml` y `observability/OBSERVABILITY_GUIDE.md`, con alarmas, grupos de logs, filtros de métricas, tableros y un tema SNS (R17.1 a R17.4, GAP-09). No instrumenta el código de los handlers (ALC-X), no modifica las plantillas de las funciones, no crea roles de IAM y no ejecuta nada de lo que genera.

**Interfaz.** Con `--generate observability` o `--generate all`, `main` llama a `generate_observability(manifest_path, serverless_dir, observability_dir=None)`:

| Miembro | Qué hace |
|---|---|
| `ObservabilityBuilder(manifest, serverless_dir).build(observability_dir=None)` | Devuelve `ObservabilityOutput` (`files`: ruta relativa a `observability/` y bytes; `notes`: avisos en español que nombran solo archivos; `destination`) sin tocar el disco. El Manifiesto es opcional y solo da el nombre de cada módulo para su tablero |
| `ObservabilityBuilder(...).write(observability_dir=None)` | Escribe exactamente los dos archivos de `build`, en UTF-8 sin BOM y con LF, por defecto en `<serverless_dir>/observability` |
| `generate_observability(manifest_path, serverless_dir, ...)` | Lee el Manifiesto y llama a `write`. Un Manifiesto ilegible lanza `ObservabilityError` y no escribe nada |

**Qué plantillas cuentan (H-7).** La de la última fase del API (`strangler/phases/template-api-phase-<N>.yaml` con el mayor N, o `strangler/template-api-gateway.yaml` si no hay fases) y las demás de la salida: authorizer, función prefirmada y capa de datos. No cuentan las fases anteriores, `strangler/rollback/`, `validation/`, `observability/`, `operations/` ni las carpetas ocultas o de herramientas.

**Qué define la plantilla (H-12).**

| Recurso | Cantidad | Detalle |
|---|---|---|
| `AWS::CloudWatch::Alarm` por función Lambda | 3 por función | `Errors`, `Throttles` y `Duration` (p95) de `AWS/Lambda`, con periodo de 300 s |
| `AWS::Logs::LogGroup` por función | 1 por función | `/aws/lambda/<función>` con `RetentionInDays` por parámetro. No se crea si la plantilla de la función ya lo define (el authorizer), para que un segundo grupo con el mismo nombre no choque al desplegar |
| `AWS::Logs::MetricFilter` por función | 1 por función | Sobre ese grupo, con el patrón `?ERROR ?CRITICAL ?Traceback` y el espacio de nombres del parámetro `LogMetricsNamespace` |
| Alarmas del API | 2 | `5XXError` y `Latency` (p95) de `AWS/ApiGateway`, con el nombre del API y la etapa |
| Alarmas de la capa de datos | hasta 2 | `DatabaseConnections` del RDS Proxy y `ServerlessDatabaseCapacity` de Aurora, derivados de los exports `DBProxyEndpoint` y `DBClusterEndpoint` |
| `AWS::CloudWatch::Dashboard` | 1 por módulo y 1 de plataforma | Los módulos van ordenados por nombre |
| `AWS::SNS::Topic` y `AWS::SNS::Subscription` | 1 y 1 | Toda alarma apunta al tema. La suscripción de correo existe solo si `AlertEmail` no está vacío (condición `HasAlertEmail`) |

El nombre de cada función sale de `Fn::ImportValue` del export `<Id>Name` (el patrón `<Modulo>FunctionName` del Skill 03) y, si no existe, de su `FunctionName` fijo, con los parámetros de esa expresión heredados con su valor por defecto. Una función sin ninguno de los dos se informa en `notes` y no se cubre. La plantilla declara `Transform: AWS::Serverless-2016-10-31`, no fija cuenta, región ni ARN literales, lleva la advertencia de revisión profesional como primer comentario y tiene como única salida `AlertTopicArn`. No declara `AWS::ApiGateway::Account`, no activa el registro de ejecución ni de acceso de la etapa y no crea roles de IAM (H-14). El trazado lo generan los Skills 03 y 04 y el Validador lo exige por función al evaluar GAP-09.

**Parámetros (H-13).** Los umbrales y la retención son parámetros `Number` con valor por defecto, uno por métrica porque sus unidades difieren. Los 11 parámetros fijos y sus valores por defecto están en «Data Models». La plantilla solo declara los que algo usa y suma `ApiStageName` y los nombres de función que hereda de otras plantillas. Los acuerdos de nivel de servicio del negocio no están en el código fuente, de modo que los valores por defecto son un punto de partida que el desarrollador ajusta. `OBSERVABILITY_GUIDE.md` tiene las secciones «Qué crea la plantilla», «Cobertura», «Parámetros: umbrales y retención» (nombre y valor por defecto de cada uno), «Despliegue», «Límites» y «Avisos de la generación», y lleva la advertencia de revisión profesional y la nota de dependencia de servicios propietarios.

**Resultado con el monolito de referencia** (medido): 7 funciones Lambda, 25 alarmas (21 de funciones, 2 del API y 2 de datos), 6 grupos de logs (el authorizer ya tiene el suyo), 7 filtros de métricas y 6 tableros (5 módulos y la plataforma). La plantilla pasa cfn-lint sin Errores ni Advertencias y `sam validate --lint`.

**Qué pasa al añadir una función (H-15, Property 31).** Si se añade una función a una plantilla de la salida y no se regenera la observabilidad, GAP-09 baja a `parcial` y `missing` nombra, por cada regla sin cumplir, las funciones sin cubrir (hasta 8 y un resumen del resto), sin nombrar las ya cubiertas. La falta de observabilidad no cambia el código de salida: no es un Error de validación. Se corrige con `--generate observability`. Sin la carpeta `observability/`, GAP-09 queda `sin_automatizar`.

### C05.5 — Operación (`operations.py`, `OperationsBuilder`)

**Responsabilidad:** generar a partir del Manifiesto y de la salida de los Skills 02 a 04 los eventos de API Gateway, las pruebas `pytest`, el script de datos de desarrollo, `env.json` y `LOCAL_DEV.md` (R18.1 a R18.5; GAP-10, GAP-11 y GAP-13). No ejecuta nada de lo que genera: ni las pruebas, ni `seed_dev_data.py`, ni `sam local`. No migra datos de producción (ALC-X).

**Interfaz.** Con `--generate operations` o `--generate all`, `main` llama a `generate_operations(manifest_path, serverless_dir, operations_dir=None)`:

| Miembro | Qué hace |
|---|---|
| `OperationsBuilder(manifest, serverless_dir).build(operations_dir=None)` | Devuelve `OperationsOutput` (`files`: ruta relativa a `operations/` y bytes, en orden alfabético; `notes`: avisos en español; `destination`) sin tocar el disco. El Manifiesto debe ser un diccionario |
| `OperationsBuilder(...).write(operations_dir=None)` | Escribe exactamente esos archivos en UTF-8 sin BOM y con LF, crea las carpetas y nunca borra un archivo. Un evento que ya no corresponde a ningún endpoint se queda y se borra a mano |
| `generate_operations(manifest_path, serverless_dir, ...)` | Lee el Manifiesto (con o sin BOM) y llama a `write`. Un Manifiesto ilegible lanza `OperationsError` y no escribe nada |

**Archivos que genera (bajo `serverless-output/operations/`).** Solo el endpoint con `requires_architectural_transformation` queda fuera de los eventos y las pruebas.

| Archivo | Contenido |
|---|---|
| `events/<id>.json` | Un evento de API Gateway (proxy REST, formato 1.0) por endpoint de despliegue directo. Lleva `_warning` como primer campo, ninguna marca de tiempo, la cuenta de ejemplo `123456789012` y, si el endpoint exige autenticación, `Authorization: Bearer REEMPLAZAR_TOKEN_DE_PRUEBA` y un `requestContext.authorizer` con el rol `admin` o `tecnico`. Los parámetros de ruta toman el valor `1` si el nombre termina en `id` y `ejemplo` si no |
| `tests/test_handlers_<modulo>.py` | Una prueba `pytest` por endpoint de despliegue directo del módulo. Invoca el handler con el evento, comprueba que `statusCode` es un entero con el valor de éxito del método (`GET`, `PUT` y `PATCH` 200; `POST` 200 o 201; `DELETE` 200 o 204) y que `body` es texto JSON y `headers`, si existe, un diccionario |
| `tests/test_authorizer.py` | Diez pruebas del authorizer del Skill 03, con éxito y error: token válido, rol `admin` en el contexto, token ausente, sin el prefijo `Bearer`, firmado con otra clave, vencido, revocado, `methodArn` inesperado y los dos modos de fallo de DynamoDB (abierto y cerrado) |
| `tests/test_presigned_upload.py` | Siete pruebas de la función prefirmada del Skill 04: POST firmado con `filename` en la consulta y en el cuerpo JSON, respuesta JSON y los rechazos por `filename` ausente, extensión no permitida, `content_type` inválido y cuerpo que no es JSON |
| `seed_dev_data.py` | Datos de desarrollo a partir de `persistence/db-layer/models` |
| `env.json` | Variables de entorno de cada función, en el formato de `sam local start-api --env-vars` |
| `LOCAL_DEV.md` | Guía de ejecución local |

**Rutas de los handlers (H-16).** La ruta del handler de cada módulo es el parámetro `HANDLER_PATH_<MODULO>` (variable de entorno); el nombre de la función, `HANDLER_FUNCTION_<MODULO>` (por defecto `handler` o `lambda_handler`). Sin la variable, la prueba busca `functions/<modulo>/handler.py` bajo `serverless-output/`. Si el archivo no existe, cada prueba se omite con un mensaje que nombra la variable. `tests/test_authorizer.py` y `tests/test_presigned_upload.py` usan `AUTHORIZER_HANDLER_PATH` y `PRESIGNED_HANDLER_PATH`, con la ruta por defecto del código que generan los Skills 03 y 04.

**`seed_dev_data.py`.** Se genera desde los modelos adaptados del Skill 02 y usa los tipos, las longitudes, las claves foráneas y los valores por defecto de `Base.metadata`. Inserta 3 filas de ejemplo por tabla. No contiene credenciales: la URL llega por `--database-url` o por `DATABASE_URL`, y solo escribe si `--confirm-target` es idéntico al destino. Sin la URL o sin la confirmación termina con el código 2 sin abrir la base y nombra el destino con la contraseña oculta. Con un error, o si alguna tabla ya tiene filas, termina con el código 1 sin escribir nada. Sin la carpeta `persistence/db-layer/models`, o sin ninguna tabla (`__tablename__`) en ella, no escribe el script y una nota nombra la carpeta que falta.

**`env.json` (H-17).** Un objeto por función Lambda de las plantillas, cuya clave es el id lógico de la función y cuyas claves internas son las variables de entorno que la función declara, incluidas las de `Globals.Function`. El valor es el literal de la plantilla o el valor por defecto del parámetro al que apunta un `!Ref` escalar. Llevan el marcador `REEMPLAZAR_<VARIABLE>` los parámetros SSM, los secretos (por el nombre de la variable o del parámetro), las importaciones, las demás expresiones y cualquier valor con un identificador de cuenta distinto del de ejemplo. Si una función aparece en varias plantillas, valen las variables de la que va después en el orden natural de las rutas (las fases posteriores sustituyen a las anteriores). No lleva `_warning` porque SAM CLI exige que cada valor de la raíz sea un objeto.

**`LOCAL_DEV.md`.** Lleva la advertencia de revisión profesional y la nota de dependencia de servicios propietarios, y las secciones «Contenido», «Pruebas», «Datos de desarrollo» y «Ejecución local con SAM CLI». Describe las dependencias (Python 3.9 o superior, `pytest`, `PyJWT` y `boto3`), el comando `sam local start-api -t <plantilla del API> --env-vars operations/env.json` con la plantilla de la última fase y los límites de `sam local` (el `CodeUri` de las plantillas apunta a un paquete en S3 o a una carpeta que debe existir).

**Resultado con el monolito de referencia** (medido con `--generate all`): `operations/` tiene 38 archivos: 28 eventos, 5 archivos `test_handlers_<modulo>.py` (`auth`, `clientes`, `reportes`, `servicios` y `transacciones`), `test_authorizer.py`, `test_presigned_upload.py`, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`.

### Contrato de salida del Skill 05

**Interfaz de línea de comandos:**

```
python validate_infrastructure.py --manifest <ruta> [--output <dir>] [--workspace <dir>] [--generate {observability,operations,all}] [--verbose]
```

| Opción | Descripción | Obligatoria | Valor por defecto | Validación |
|---|---|---|---|---|
| `--manifest` | Ruta al `migration-manifest.json` del Skill 01 (con o sin BOM UTF-8) | Sí | | Debe existir y ser un JSON objeto con la lista `modules` y el objeto `summary` (código 1) |
| `--output` | Carpeta de los cuatro archivos de validación | No | `<workspace>/serverless-output/validation` (una ruta relativa cuenta desde el directorio actual) | Se crea si no existe |
| `--workspace` | Raíz del workspace: la carpeta que contiene `serverless-output/` | No | La carpeta que contiene a la del Manifiesto (para `monolith/migration-manifest.json`, la raíz del repositorio) | Debe ser una carpeta (código 1) |
| `--generate` | Genera antes de validar: `observability`, `operations` o `all` (las dos) | No | Sin la opción, solo valida | Una de las tres opciones; otro valor lo rechaza `argparse` con el código 2 de uso |
| `--verbose` | Muestra el detalle de cada plantilla y los archivos generados | No | Apagada | |

**Códigos de salida (H-1):**

| Código | Condición |
|---|---|
| `0` | Ninguna comprobación falló. Las advertencias de cfn-lint se informan y no cambian el código. Un paso `no ejecutado` (`sam` ausente) tampoco lo cambia |
| `1` | Entrada inválida o ausente: el Manifiesto no existe, no se puede leer, no es un JSON objeto, no tiene `modules` o no tiene `summary`; `--workspace` no es una carpeta; la matriz de brechas no se puede leer o tiene una regla mal formada; o `--generate` falla al escribir. No se escribe ningún reporte |
| `2` | Algún paso quedó `inválido`: NO desplegar. `argparse` usa el mismo código para un error de uso (falta `--manifest` o `--generate` no es una de sus tres opciones), con un mensaje de uso distinto |
| `3` | Algún paso quedó `no verificado`: no se declara éxito. Prevalece sobre el 2 cuando coinciden |

Las comprobaciones ocurren en este orden y el primer fallo de entrada termina el proceso: Manifiesto (1), workspace (1), matriz de brechas (1), generación con `--generate` (1), y después la validación, cuyos estados fijan el código 0, 2 o 3. El mensaje de error va a la consola de errores.

**Archivos creados.** Cuatro rutas fijas bajo `--output`, siempre las mismas, más las carpetas de `--generate`:

| Ruta | Componente | Contenido |
|---|---|---|
| `validation-report.json` | C05.1, C05.2 | `_warning`, `status`, `summary`, `steps`, `not_executed`, `templates`, `lambda_code`, `coverage`, `gaps` (el conteo por estado) y `deployment_ready`. Sin marca de tiempo |
| `validation-report.md` | C05.1, C05.2, C05.3 | Resumen, pasos de validación, plantillas por Skill, de observabilidad y descubiertas, código Lambda, cobertura por endpoint y estado de las brechas. Lleva la advertencia de revisión profesional y una sola línea `Fecha de generación: AAAA-MM-DD` |
| `deployment-checklist.md` | C05.1 | Validación previa, secuencia de despliegue en tres fases (H-18), pruebas posteriores y monitoreo. Misma advertencia y misma línea de fecha |
| `gap-coverage.json` | C05.2, C05.3 | Estado de las brechas y completitud por endpoint (ver «Data Models») |
| `serverless-output/observability/` (con `--generate observability` o `all`) | C05.4 | `template-observability.yaml` y `OBSERVABILITY_GUIDE.md` |
| `serverless-output/operations/` (con `--generate operations` o `all`) | C05.5 | Eventos, pruebas, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md` |

**`deployment-checklist.md` (H-18).** Sigue las guías de los Skills 03 y 04: despliega cada plantilla con `--capabilities CAPABILITY_IAM`, usa los nombres de stack `upload-s3-stack` y `upload-lambda-stack` del Skill 04 y prueba `GET /upload-url` con el JWT en la cabecera `Authorization`. Marca como hecha la casilla de cfn-lint solo si no hubo Errores y el paso quedó `aprobado`, y la de cobertura solo si el porcentaje de endpoints directos es 100.

**Plantillas de referencia.** `templates/` contiene `gap-matrix.json` (copia idéntica de `docs/MATRIZ_BRECHAS.json`) y tres referencias que son la salida del Validador con `--generate all` sobre la cadena 01 a 04 del monolito de referencia: `template-observability.reference.yaml`, `seed_dev_data.reference.py` y `env.reference.json`. `test_s05_reference_templates_in_sync.py` las compara byte a byte con lo que genera el Validador, y `.gitattributes` fija LF para ellas (H-20).

---

## Data Models

Los esquemas de esta sección se verificaron contra `gap_tracking.py` y `validate_infrastructure.py` y contra una ejecución real de `--generate all` sobre la cadena 01 a 04 del monolito de referencia.

### `gap-coverage.json`

Lo escribe `GapTracker.write` y lo completa `main` con `endpoint_completeness`. El primer campo es `_warning`. No lleva `timestamp` ni ninguna otra marca de tiempo. Las rutas llevan `/` y ninguna es absoluta.

```json
{
  "_warning": "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. ...",
  "schema_version": "1.0.0",
  "generated_from": {
    "manifest": "monolith/migration-manifest.json",
    "matrix_version": "1.0.0"
  },
  "total_gaps": 14,
  "gaps": [
    {
      "id": "GAP-02",
      "status": "parcial",
      "max_status": "parcial",
      "evidence": [
        {"file": "serverless-output/uploads/template-s3.yaml", "found": "AWS::S3::Bucket x1"},
        {"file": "serverless-output/uploads/MIGRATION_GUIDE.md", "found": "archivo presente"}
      ],
      "verifying_tests": ["skills/skill-04-uploads/scripts/tests/test_s04_templates.py"],
      "missing": []
    }
  ],
  "endpoint_completeness": { "total": 29, "direct": 28, "requires_transformation": 1, "checks": {}, "endpoints": [] }
}
```

(El ejemplo abrevia `evidence`, `verifying_tests`, `gaps` y `endpoint_completeness`; el archivo real tiene las 14 brechas y los 29 endpoints.)

| Campo | Contenido |
|---|---|
| `_warning` | La advertencia de revisión profesional |
| `schema_version` | `1.0.0` |
| `generated_from` | `manifest` (la ruta del Manifiesto relativa al workspace, o solo su nombre si queda fuera de él) y `matrix_version` (la `version` de la matriz) |
| `total_gaps` | El número de brechas de la matriz que se cargó; no es una constante |
| `gaps` | Una entrada por brecha, en el orden de la matriz |
| `endpoint_completeness` | La completitud por endpoint (ver más abajo) |

**Entrada de una brecha.**

| Campo | Contenido |
|---|---|
| `id` | `GAP-01` a `GAP-14` en la matriz real |
| `status` | `cerrada`, `parcial` o `sin_automatizar`; nunca supera a `max_status` |
| `max_status` | `cerrada` o `parcial`, el tope de la matriz |
| `evidence` | Una lista de `{"file", "found"}`: el archivo bajo `serverless-output/` y lo hallado (`AWS::RDS::DBProxy x1`, `archivo presente`, `Tracing: Active en 5 funciones (7 de 7 funciones Lambda)`). La misma condición de `closed_when` y de `partial_when` se cita una vez. Un comentario o un id lógico parecido no es evidencia |
| `verifying_tests` | Las pruebas de la matriz que verifican el artefacto; las ejecuta el Medidor |
| `missing` | Las condiciones de `closed_when` que no se cumplieron, en lenguaje llano; vacía si se cumplieron todas |

**`endpoint_completeness`.**

| Campo | Contenido |
|---|---|
| `total` | Los endpoints del Manifiesto (29 en el monolito de referencia) |
| `direct` | Los de despliegue directo (28) |
| `requires_transformation` | Los que tienen `requires_architectural_transformation = true` (1) |
| `checks` | Cuántos endpoints cumplen cada verificación: `route_in_final_phase`, `compute_defined`, `authorization_matches` y `blocking_anti_patterns_resolved` (29, 29, 29 y 28) |
| `endpoints` | Una fila por endpoint con `id`, `requires_architectural_transformation` y `checks`, un objeto con las cuatro verificaciones como booleanos |

Fila del endpoint con transformación en el monolito de referencia:

```json
{
  "id": "transacciones.subir_adjunto",
  "requires_architectural_transformation": true,
  "checks": {
    "route_in_final_phase": true,
    "compute_defined": true,
    "authorization_matches": true,
    "blocking_anti_patterns_resolved": false
  }
}
```

### `validation-report.json`

Lo arma `ReportGenerator.generate_json_report`, con sangría de 2 y sin escapar los caracteres no ASCII. El primer campo es `_warning` y no lleva marca de tiempo.

| Campo | Contenido |
|---|---|
| `_warning` | La advertencia de revisión profesional |
| `status` | `success`, `warning`, `error` o `unverified` (ver «Estados de certeza y `deployment_ready`») |
| `summary` | `total_templates`, `valid_templates` (las que quedaron `aprobado`), `lambda_code_files`, `warnings` y `errors` |
| `steps` | Los cuatro pasos de validación, cada uno con `name`, `status` y `detail` |
| `not_executed` | Los nombres de los pasos en estado `no ejecutado` |
| `templates` | Una entrada por plantilla (ver abajo) |
| `lambda_code` | Una entrada por archivo de código Lambda, con la misma forma que las plantillas pero sin `sam` |
| `coverage` | `total_endpoints`, `direct_endpoints`, `requires_transformation`, `covered_endpoints` y `percentage` |
| `gaps` | El conteo: `total`, `cerrada`, `parcial` y `sin_automatizar` (el detalle va en `gap-coverage.json`) |
| `deployment_ready` | Booleano, función pura de los estados de los pasos |

Con la ejecución de referencia: `steps` trae `plantillas esperadas` (`Existen las 6 plantillas esperadas`), `cfn-lint` (`28 plantillas revisadas con cfn-lint: 0 Errores y 0 Advertencias`), `sam validate --lint` (`7 plantillas con sam validate --lint: 7 aprobadas, 0 inválidas, 0 sin resultado`) y `código Lambda (ast y requirements.txt)` (`2 archivos de código Lambda sin errores`), los cuatro `aprobado`; `not_executed` es `[]` y `deployment_ready` es verdadero.

**Entrada de una plantilla (`templates`) y de un archivo de código (`lambda_code`).**

| Campo | Contenido |
|---|---|
| `path` | Ruta relativa al workspace, con `/` (`serverless-output/uploads/template-s3.yaml`) |
| `kind` | `esperada`, `observabilidad` o `descubierta` |
| `skill` | `skill-02`, `skill-03` o `skill-04` para las esperadas; `null` en las demás |
| `status` | `aprobado`, `no verificado` o `inválido` (el peor de los pasos que la tocaron) |
| `errors` y `warnings` | Listas de hallazgos |
| `sam` | Solo en plantillas esperadas y de observabilidad cuando `sam` está instalado: `status`, `exit_code` (`null` si `sam` no terminó o no se pudo ejecutar) y `output` |

**Hallazgo.** Un objeto con `rule` (el id de la regla de cfn-lint, por ejemplo `E3003`, o `S05-NO-ENCONTRADO`, `S05-LECTURA`, `S05-SINTAXIS`, `S05-LAMBDA-HANDLER` o `S05-DEPENDENCIA`), `line` (entero o `null`), `message` y, si la herramienta lo da, `column`.

### Matriz de brechas

`templates/gap-matrix.json` es la copia idéntica de `docs/MATRIZ_BRECHAS.json`. Tiene en la raíz `version`, `source`, notas (`effort_note`, `numbering_note`, `rules_note` y `classification_notes`), `gaps` y `anti_pattern_links`. Cada brecha de `gaps` lleva `id`, `title`, `layer`, `layer_justification`, `root_cause`, `severity`, `effort_person_days`, `owner_skill` (`skill-0N-...` o `ninguno`), `max_status`, `closed_when`, `partial_when` y `verifying_tests`. Las reglas de `closed_when` y de `partial_when` usan las claves de «C05.3».

### Parámetros de la plantilla de observabilidad

Los 11 parámetros fijos, en el orden en que se escriben. `ApiStageName` y los nombres de función que se heredan de otras plantillas se suman según lo que se lee, y solo se declaran los que algo usa.

| Parámetro | Tipo | Valor por defecto | Restricción |
|---|---|---|---|
| `EnvironmentName` | `String` | `taller` | Debe coincidir con el de los stacks de los Skills 02 a 04: los nombres de los exports empiezan por él |
| `AlertEmail` | `String` | vacío | Vacío o un correo; vacío no crea la suscripción |
| `LogRetentionDays` | `Number` | 14 | Uno de los valores que acepta `RetentionInDays` |
| `LogMetricsNamespace` | `String` | `ServerlessMigration/Logs` | |
| `ErrorsThreshold` | `Number` | 1 | Mínimo 0 |
| `ThrottlesThreshold` | `Number` | 1 | Mínimo 0 |
| `DurationP95ThresholdMs` | `Number` | 5000 | Mínimo 0 |
| `Api5xxThreshold` | `Number` | 1 | Mínimo 0 |
| `ApiLatencyP95ThresholdMs` | `Number` | 3000 | Mínimo 0 |
| `ProxyConnectionsThreshold` | `Number` | 80 | Mínimo 0 |
| `AuroraCapacityThreshold` | `Number` | 1.5 | Mínimo 0 |

### Evento de API Gateway y `env.json`

Cada `operations/events/<id>.json` tiene, en este orden, `_warning`, `resource` (la ruta con sus parámetros), `path` (la ruta concreta), `httpMethod`, `headers`, `queryStringParameters`, `pathParameters`, `stageVariables`, `requestContext`, `body` (`"{}"` en `POST`, `PUT` y `PATCH`, y `null` en los demás) e `isBase64Encoded`. El `requestContext` lleva `accountId` con `123456789012`, `apiId`, `stage`, `requestId`, `resourcePath`, `httpMethod`, `path` e `identity`, y `authorizer` si el endpoint exige autenticación.

`env.json` es un objeto por función (el id lógico de la función como clave), sin `_warning`:

```json
{
  "AuthorizerFunction": {
    "BLACKLIST_TABLE_NAME": "REEMPLAZAR_BLACKLIST_TABLE_NAME",
    "JWT_SECRET_KEY": "REEMPLAZAR_JWT_SECRET_KEY",
    "LOG_LEVEL": "INFO",
    "REVOCATION_FAIL_MODE": "open"
  }
}
```

---

## Correctness Properties

*Una propiedad es una característica o comportamiento que debe ser verdadera en todas las ejecuciones válidas de un sistema. Las propiedades actúan como puente entre especificaciones legibles por humanos y garantías de corrección verificables por máquina.*

La numeración es la de la especificación `skills-anteproyecto-compliance`, que es la que usan los docstrings de las pruebas. Las referencias «Validates» usan los números de criterio de `requirements.md` de esta carpeta. Las propiedades 26, 30 y 31 se comprueban con Hypothesis. Las propiedades 27, 28, 29 y 32 son las tareas opcionales 16.5, 16.7, 16.10 y 16.13 de esa especificación y no tienen una prueba con Hypothesis: se comprueban con ejemplos (ver «Cobertura pendiente»).

| Propiedad | Cómo se comprueba | Pruebas |
|---|---|---|
| 26 | Hypothesis, dos pruebas | `test_s05_validation_depth.py`: `test_property_26_the_validator_reports_exactly_what_cfn_lint_finds` (plantillas esperadas válidas o mutadas, con cfn-lint real como oráculo) y `test_property_26_deployment_ready_only_when_every_executed_step_passed` (cfn-lint con o sin Error, `sam` ausente, aprobado o rechazado, y código Lambda válido o roto) |
| 27 | Ejemplos | `test_s05_lambda_code.py` |
| 28 | Ejemplos | `test_s05_coverage.py` |
| 29 | Ejemplos: dos matrices sintéticas, de 17 y de 3 brechas | `test_s05_gap_tracking.py` |
| 30 | Hypothesis | `test_s05_gap_tracking.py`: `test_property_30_removing_evidence_only_lowers_the_status_of_a_gap` (subconjuntos de mutaciones sobre la salida real y sobre una copia con evidencia completa inyectada) |
| 31 | Hypothesis | `test_s05_observability.py`: `test_property_31_observability_scales_with_the_functions_in_the_generated_templates` (funciones nuevas añadidas a la fase final del Skill 03). `test_s05_gap_tracking_module.py` añade una prueba con Hypothesis de la regla `per` con salidas sintéticas |
| 32 | Ejemplos | `test_s05_operations.py` y `test_s05_operations_module.py` |

---

### Property 26: El Validador informa exactamente lo que cfn-lint encuentra y nunca declara éxito sin validar todo

*Para cualquier* plantilla entregada al Validador, válida o inválida, el Validador informa cada hallazgo de nivel Error de cfn-lint con su regla, su línea y su mensaje, y declara inválida la plantilla si y solo si hay al menos uno; y *para cualquier* combinación de pasos de validación ejecutados o no ejecutados, `deployment_ready` es verdadero si y solo si se ejecutó al menos un paso y todos los ejecutados quedaron `aprobado`, sin que el Validador imprima «Validación EXITOSA» cuando algún paso falló o no se pudo verificar.

**Validates: Requirements 1.1, 1.7, 1.11**

---

### Property 27: La validación del código Lambda es exhaustiva

*Para cualquier* archivo de código Lambda generado, sea válido, con un error de sintaxis, sin `lambda_handler` o con una dependencia de terceros sin declarar, el Validador marca el error de sintaxis (`S05-SINTAXIS`), la ausencia del handler (`S05-LAMBDA-HANDLER`) y cada dependencia de terceros que el `requirements.txt` de la carpeta del archivo no declara (`S05-DEPENDENCIA`), y no marca nada en un archivo que cumple las tres condiciones.

**Validates: Requirements 1.6**

---

### Property 28: Las verificaciones de completitud por endpoint son exhaustivas e independientes

*Para cualquier* endpoint del Manifiesto, el Validador informa cuatro verificaciones independientes, cada una con su propio valor booleano (ruta en la plantilla de la última fase, cómputo definido, autorización conforme a `auth_required` y anti-patrones bloqueantes resueltos), y cuenta los endpoints con `requires_architectural_transformation` aparte de los de despliegue directo.

**Validates: Requirements 2.1, 2.3**

---

### Property 29: El número de brechas se deriva y nunca se fija como constante

*Para cualquier* matriz de brechas, incluidas las matrices sintéticas con un número de brechas distinto de 14, el total que informa el Validador (`total_gaps`) es igual al número de entradas de la matriz que cargó.

**Validates: Requirements 2.6**

---

### Property 30: Quitar evidencia solo puede bajar el estado de una brecha

*Para cualquier* conjunto de mutaciones que eliminan de la salida los recursos o archivos que satisfacen las reglas de cierre de una brecha, el estado informado de cada brecha es igual o menor, en el orden `cerrada` > `parcial` > `sin_automatizar`, que el de la salida sin mutar, y nunca mayor; y *para cualquier* brecha que la matriz limita a `parcial` (GAP-03 y GAP-14, y las demás con ese tope), ninguna evidencia produce `cerrada`.

**Validates: Requirements 2.7, 2.10**

---

### Property 31: La observabilidad escala con las funciones generadas

*Para cualquier* conjunto de funciones Lambda de las plantillas generadas, la plantilla de observabilidad define para cada una sus alarmas, su grupo de logs con retención (salvo que la plantilla de la función ya lo defina) y su filtro de métricas; y al añadir funciones a una plantilla sin regenerar la observabilidad, una nueva ejecución del Validador deja GAP-09 en `parcial` y nombra en `missing` lo que falta de cada función añadida y de ninguna de las ya cubiertas, hasta que la observabilidad se regenera con `--generate observability`.

**Validates: Requirements 3.2, 3.7**

---

### Property 32: Las pruebas generadas cubren cada endpoint y la configuración local coincide con el código

*Para cualquier* endpoint de despliegue directo, existen un evento de ejemplo de API Gateway y una prueba `pytest` para su handler; y *para cualquier* función Lambda de las plantillas, las claves de su objeto en `env.json` son iguales al conjunto de variables de entorno que la función declara, las de `Globals.Function` incluidas.

**Validates: Requirements 4.1, 4.2, 4.3, 4.6**

---

## Error Handling

### Errores fatales (terminan el proceso)

Con el código 1 no se escribe ningún reporte. Los mensajes de error van a la consola de errores, sin traceback.

| Condición | Código de salida | Mensaje |
|---|---|---|
| El Manifiesto no existe | `1` | `Manifest no encontrado: <ruta>`, con la ruta tal como se pasó en `--manifest`, y una segunda línea que indica ejecutar primero el Skill 01 |
| El Manifiesto no se puede leer (permisos o codificación) | `1` | `No se pudo leer el manifest <ruta>: <motivo>`, con la misma segunda línea |
| El Manifiesto no es un JSON válido | `1` | `Manifest inválido: <ruta> no es JSON válido`, con el motivo, la línea y la columna |
| El Manifiesto no es un objeto JSON, no tiene la lista `modules` o no tiene el objeto `summary` | `1` | `Manifest inválido: <ruta>` y lo que falta |
| El workspace (`--workspace` o el deducido del Manifiesto) no es una carpeta | `1` | `Workspace no encontrado: <ruta>`, con la indicación de usar `--workspace` |
| La matriz de brechas no existe, no es UTF-8, no es JSON o tiene una regla mal formada (`GapTrackerError`) | `1` | Una línea que nombra solo el archivo (`gap-matrix.json`) y, para una regla, la brecha |
| `--generate` falla (`ObservabilityError`, `OperationsError` u `OSError` al escribir) | `1` | `No se pudo generar con --generate <opción>: <motivo>`; el motivo de los módulos es una línea que nombra solo el archivo, por ejemplo `migration-manifest.json: el Manifiesto no es JSON válido` |
| Algún paso de validación quedó `inválido` y ninguno `no verificado` | `2` | `Validación FALLIDA` con el número de errores y la ruta de `validation-report.md`. Los cuatro archivos sí se escriben |
| Algún paso quedó `no verificado` | `3` | `Validación NO VERIFICADA` con los pasos afectados y, si es `cfn-lint`, `python -m pip install cfn-lint`. Los cuatro archivos sí se escriben |
| Falta `--manifest` o `--generate` no es una de sus tres opciones | `2` | El mensaje de uso de `argparse`. Es el mismo código que el de un paso `inválido`, con un mensaje distinto |

### Jerarquía de errores

Todos son subclases de `ValueError`. Cada módulo lanza el suyo y solo `main` decide el código de salida.

| Error | Dónde se lanza | Quién lo trata |
|---|---|---|
| `ManifestError` | `ManifestLoader.load`, para cualquier problema del Manifiesto | `main`: mensaje y código 1 |
| `GapTrackerError` | `GapTracker.load` y la validación de la matriz | `main`: mensaje y código 1 |
| `ObservabilityError` | `generate_observability`, con un Manifiesto ilegible, que no es JSON o que no es un objeto | `main` con `--generate`: código 1 |
| `OperationsError` | `generate_operations` y `OperationsBuilder`, con un Manifiesto ilegible, vacío, sin codificación UTF-8 o que no es un objeto, o con la carpeta de `operations/` en otra unidad que la salida de los Skills | `main` con `--generate`: código 1 |
| `TemplateInventoryError` | `TemplateInventory.read` y `parse`, con una plantilla ausente, vacía, que no es UTF-8, que no es YAML ni JSON de plantilla, con tabuladores en la sangría o con un recurso sin `Type` | No llega a `main`. `CoverageAnalyzer` deja sin cumplir la verificación, `GapTracker` deja sin cumplir la regla con el motivo en `missing`, y los constructores de observabilidad y operación lo anotan en `notes` y siguen |

Los mensajes de `GapTrackerError`, `ObservabilityError`, `OperationsError` y `TemplateInventoryError` son de una línea y nombran solo el nombre del archivo (`path.name`), nunca una carpeta ni una ruta del equipo. El de `ManifestError` es la excepción: nombra la ruta que el usuario pasó en `--manifest` y añade una segunda línea con qué hacer.

### Errores no fatales (la validación continúa y escribe los reportes)

| Condición | Comportamiento | Dónde se informa |
|---|---|---|
| `sam` no está en el `PATH` | El paso `sam validate --lint` queda `no ejecutado`: no cuenta como aprobado ni como fallo, y el código sigue siendo 0 si nada más falla | Consola, `steps` y `not_executed` de `validation-report.json` |
| cfn-lint da advertencias | Se informan aparte y no invalidan la plantilla ni cambian el código | Reporte y consola |
| Falta una plantilla esperada | La plantilla lleva el Error `S05-NO-ENCONTRADO` y el paso `plantillas esperadas` queda `inválido` (código 2) | Reportes y consola |
| `cfn-lint` no está en el `PATH`, no devuelve una lista JSON, termina con un código distinto de 0 sin resultado o pasa de 900 s | El paso `cfn-lint` queda `no verificado` y nunca se convierte en una lista vacía de hallazgos (código 3) | Consola, con la orden de instalación, y reportes |
| `sam` pasa de 300 s o no se puede ejecutar en una plantilla | Esa plantilla queda `no verificado`. El paso queda `no verificado` (código 3), salvo que `sam` rechace otra plantilla: entonces el paso queda `inválido` (código 2) | `sam` de la plantilla y detalle del paso |
| Una plantilla no se puede leer con `TemplateInventory` | La verificación de completitud o la regla de brecha que la usa queda sin cumplir; la validación sigue | `missing` de la brecha |
| Una plantilla no pasa la validación | Su regla de `closed_when` no se cumple y la brecha no llega a `cerrada` | `missing` de la brecha |
| Falta la observabilidad o una función se añadió sin regenerarla | GAP-09 queda `sin_automatizar` o `parcial`, y `missing` nombra lo que falta. No cambia el código de salida | `gap-coverage.json` y consola |
| Una función no tiene `Fn::ImportValue` ni `FunctionName` | No se cubre con alarmas | `notes` de la generación y `OBSERVABILITY_GUIDE.md` |
| Falta `persistence/db-layer/models` o no declara tablas | No se escribe `seed_dev_data.py` y GAP-11 queda `sin_automatizar` | `notes`, con la carpeta que falta, y `LOCAL_DEV.md` |
| Un evento de `operations/events/` ya no corresponde a ningún endpoint | Se queda: `write` nunca borra | Ninguno; se borra a mano |

### Errores del script de datos generado

`seed_dev_data.py` no lo ejecuta el Validador. Cuando lo ejecuta el desarrollador, termina así:

| Condición | Código de salida | Mensaje |
|---|---|---|
| Falta la URL (`--database-url` o `DATABASE_URL`) o la confirmación `--confirm-target`, o no coincide con el destino | `2` | Nombra el destino con la contraseña oculta y dice que no se abrió la base ni se escribió nada |
| Falta SQLAlchemy, no cargan los modelos, no definen tablas, alguna tabla ya tiene filas o falla la inserción | `1` | `No se escribió nada: <motivo>`, con la contraseña oculta |
| Se insertaron las filas | `0` | El total de filas y de tablas |

### Cobertura pendiente

- Las propiedades 27, 28, 29 y 32 no tienen prueba con Hypothesis (son las tareas opcionales 16.5, 16.7, 16.10 y 16.13 de la especificación de cumplimiento): se comprueban solo con ejemplos de los archivos de prueba del Skill (`test_s05_lambda_code.py`, `test_s05_coverage.py`, `test_s05_gap_tracking.py` y `test_s05_operations.py`).
- Las tres pruebas con Hypothesis (propiedades 26, 30 y 31) usan como máximo 10, 3 y 3 ejemplos, y no el mínimo de 100 iteraciones que fija el diseño de la especificación de cumplimiento. Cada ejemplo ejecuta el Validador como subproceso sobre una copia de la salida de los Skills 01 a 04, y las de las propiedades 30 y 31 usan `derandomize`.
- `sam local` no se comprobó de punta a punta. El Skill genera `env.json` y `LOCAL_DEV.md`, y las pruebas los comparan con las plantillas, pero ninguna arranca `sam local start-api`.
- Las pruebas de los estados de `sam` (`no ejecutado`, `aprobado` e `inválido`) usan un ejecutable `sam` falso al principio del `PATH`. La prueba `test_sam_validate_lint_accepts_the_generated_template` de `test_s05_observability.py` ejecuta el `sam` real sobre la plantilla de observabilidad.
- La ruta por defecto de los handlers en las pruebas generadas, `functions/<modulo>/handler.py` bajo `serverless-output/`, es una suposición: ningún Skill genera los handlers (ALC-X). Si el archivo no existe, cada prueba se omite con un mensaje, de modo que una suite de handlers que no falla puede ser una suite omitida hasta que el desarrollador defina `HANDLER_PATH_<MODULO>`. Las pruebas de handler se ejecutaron con handlers de prueba, no con los del monolito migrado.
- `seed_dev_data.py` se probó contra una base SQLite temporal y no contra PostgreSQL. Los tipos y las claves foráneas salen de `Base.metadata`, pero ninguna prueba inserta datos en una base PostgreSQL.
- Si `--output` apunta a un archivo, o la carpeta de reportes no se puede crear o escribir, `OutputWriter` lanza una excepción de Python sin capturar (se midió `FileExistsError`): el proceso termina con un traceback y el código 1. Ninguna prueba lo fija y el Validador no lo trata, a diferencia del código 1 de las entradas inválidas. Los archivos se escriben uno tras otro y un error a mitad de la escritura puede dejarlos a medias.
- La definición de cobertura de la tesis es una decisión pendiente del investigador, registrada en la sección «Pendiente de decisión» de `docs/CORRECCIONES_POST_VALIDACION.md`: 29/29 (la del diseño, con el endpoint con transformación incluido) o 28/29 (la directa). Este documento no la toma. El Validador informa las dos cifras (`total` 29 y `direct` 28 en `endpoint_completeness`; la consola muestra 28 de 28 endpoints directos y 1 con transformación aparte). El texto de ese documento todavía describe el cálculo anterior del Validador (`compute_target == "lambda"`), que ya no es el del código.
- Los estados `cerrada` son por artefacto. Que las pruebas de `verifying_tests` pasen es una comprobación del Medidor y no del Validador. Los estados reales de la ejecución de cierre se anotan en `docs/ITERACION_SKILL_05.md` (tarea 16.25) y solo se confirman en la tarea 23 de la especificación de cumplimiento.
- Estados máximos que ningún cambio en el Validador debe superar: GAP-03 y GAP-14 quedan `parcial` como máximo, porque exigen una decisión humana. GAP-01, GAP-02, GAP-03 y GAP-08 se informan como «cobertura prevista» y nunca como «cerrada».

---

## Testing Strategy

Las pruebas del Skill están en `skills/skill-05-validator/scripts/tests/` y se ejecutan solas con `python -m pytest -m skill05`; el `conftest.py` de la raíz asigna el marcador por la ruta. Las pruebas de contrato ejecutan el Validador como subproceso sobre la salida real de los Skills 01 a 04 del monolito de referencia, que se construye una vez por sesión en una carpeta temporal, con cfn-lint real y, salvo donde se indica, un `sam` falso al principio del `PATH` (cada `sam validate --lint` real tarda unos 8 s). Las pruebas de módulo importan `gap_tracking.py`, `observability.py`, `operations.py` o `template_inventory.py` y los alimentan con entradas sintéticas pequeñas, sin subprocesos. Ninguna prueba llama a AWS. Hypothesis, cfn-lint, boto3, PyJWT y las demás bibliotecas de pruebas solo están en `requirements-dev.txt`.

| Archivo de pruebas | Qué fija | Requisitos |
|---|---|---|
| `test_s05_validation_depth.py` | Una plantilla S3 inválida se rechaza (la prueba que era un `xfail` estricto ya es una prueba normal); el reporte lista el hallazgo de nivel Error con regla, línea y mensaje; una plantilla mutada de `strangler/phases/` o de `strangler/rollback/` también se rechaza; Property 26 (a) y (b) con Hypothesis | 1.1, 1.2, 1.7, 1.11 |
| `test_s05_sam_validate.py` | `sam` ausente (`no ejecutado`, listado en `not_executed`), `sam` presente (un ejecutable falso que aprueba o rechaza), cfn-lint ausente (`no verificado`, código 3, orden de instalación y ningún «Validación EXITOSA»), `deployment_ready` por combinación de pasos, `--workspace` y el código 1 de la entrada inválida | 1.3 a 1.5, 1.7 a 1.9 |
| `test_s05_lambda_code.py` | `S05-SINTAXIS` con archivo y línea, `S05-LAMBDA-HANDLER`, `S05-DEPENDENCIA`, `boto3` y `botocore` sin declarar, requisitos leídos por nombre de distribución (`jwt` como `PyJWT`) y el código real de los Skills 03 y 04 sin hallazgos | 1.6 |
| `test_s05_coverage.py` | Las cuatro verificaciones por endpoint como booleanos separados; cada mutación (quitar una ruta, el cómputo, la autorización o resolver un anti-patrón) baja solo su verificación; las cifras 29, 28 y 1 y `checks` 29, 29, 29 y 28; sin ninguna plantilla no se declara 29 de 29; la cobertura no cambia `deployment_ready` | 2.1 a 2.4 |
| `test_s05_gap_tracking.py` | Estado y evidencia por brecha con la salida real; el total sale de la matriz (matrices sintéticas de 17 y de 3 brechas); `gap-coverage.json` con `_warning` primero y sin marca de tiempo, contra un esquema pequeño y consumible por el cálculo de MET-2; tope `parcial` de GAP-03 y GAP-14; «parcial (cobertura prevista)»; un comentario o un tipo distinto de `AWS::RDS::DBProxy` no es evidencia; numeración de `GAP_ANALYSIS.md`; mutaciones dirigidas y Property 30 con Hypothesis | 2.5 a 2.12 |
| `test_s05_gap_tracking_module.py` | La API de `GapTracker`: matriz mal formada lanza `GapTrackerError` con el nombre del archivo, semántica de las claves de regla, `per` sin vacuidad, una plantilla rechazada no cierra la brecha, selección de la última fase como número y una prueba con Hypothesis del estado y de `missing` según las funciones sin alarma o sin filtro | 2.5 a 2.8 |
| `test_s05_template_inventory.py` | El lector de plantillas con fragmentos sintéticos: `Transform`, parámetros, recursos, salidas, etiquetas cortas y `Fn::` largas, escalares de bloque, comentarios, JSON equivalente a YAML y los errores de lectura con el nombre del archivo | 2.5, 3.7 |
| `test_s05_observability.py` | Con `--generate observability`: dos archivos, ningún otro archivo cambia, las 7 funciones con alarmas, grupo de logs y filtro de métricas, alarmas del API y de datos, un tablero por módulo, tema SNS, parámetros con valor por defecto documentados en la guía, sin `AWS::ApiGateway::Account`, GAP-09 `cerrada`, `parcial` o `sin_automatizar` según lo generado, cfn-lint sin Errores, una plantilla que cfn-lint rechaza no deja cerrar GAP-09, `sam validate --lint` real sobre la plantilla y Property 31 con Hypothesis | 3.1 a 3.9 |
| `test_s05_observability_module.py` | La API de `ObservabilityBuilder` con entradas sintéticas: `build` sin tocar el disco y `write` con UTF-8 sin BOM y LF, un Manifiesto ilegible como error controlado que nombra solo el archivo, solo la última fase y las demás plantillas, de dónde sale el nombre de cada función, parámetros heredados, función sin nombre informada en `notes`, grupo de logs propio sin duplicar, alarmas del API y de datos, tableros, un tema y una suscripción condicional, la guía con cada parámetro y su valor por defecto, solo biblioteca estándar y Python 3.9, y los mismos bytes con cualquier orden del Manifiesto | 3.1 a 3.7, 3.10 |
| `test_s05_operations.py` | Con `--generate operations`: 28 eventos, una prueba por endpoint de despliegue directo, omisión una por una con mensaje si falta el handler, las pruebas del authorizer y de la función prefirmada se ejecutan y pasan, `seed_dev_data.py` contra una base SQLite temporal y su exigencia de confirmar el destino, claves de `env.json` iguales a las variables que declara cada función y sin secretos, `LOCAL_DEV.md` con `sam local start-api`, GAP-10, GAP-11 y GAP-13 según los artefactos, y dos generaciones idénticas salvo las líneas de fecha, con LF | 4.1 a 4.11 |
| `test_s05_operations_module.py` | La API de `OperationsBuilder` con ejemplos sintéticos: `build` sin tocar el disco y `write` con UTF-8 sin BOM y LF, `OperationsError` con un Manifiesto ilegible que nombra solo el archivo, el endpoint con transformación sin evento ni prueba, eventos con el marcador de token y sin reloj, reglas de `env.json` (referencias, literales, SSM, secretos e importaciones, y `Globals`), sin modelos o sin tablas no hay `seed_dev_data.py` y la nota nombra la carpeta, el script de datos escribe solo tras confirmar el destino, falla sin duplicar en la segunda ejecución y oculta la contraseña, la guía y los mismos bytes con cualquier orden del Manifiesto | 4.1 a 4.7, 4.10 |
| `test_s05_reference_templates_in_sync.py` | Cada referencia de `templates/` (`template-observability.reference.yaml`, `seed_dev_data.reference.py` y `env.reference.json`) es idéntica, byte a byte, a lo que el Validador genera con `--generate all` sobre la cadena por defecto | 3.10, 4.10 |
| `test_s05_versions.py` | La versión de `SKILL.md` (`metadata.version`), la de `README.md`, `SKILL_VERSION` del script y la que imprime la consola son la misma, 1.1.0 | Ninguno: no hay criterio de versión en `requirements.md` |
| `test_chain_default_layout.py` | La cadena 01 a 05 con la disposición por defecto: sin errores y con las plantillas que generan los Skills 03 y 04; con `--generate all`, código 0, los cuatro archivos y las dos carpetas, cfn-lint sin Errores en las 28 plantillas, `GET /upload-url` y `--capabilities CAPABILITY_IAM` en el checklist | 1.8, 1.10, 3.1, 4.1 |

Pruebas transversales de `skills/_test_support/` que también ejecutan este Skill: independencia entre Skills (`test_independence.py`), determinismo (`test_determinism.py`), salida declarada igual a salida creada (`test_docs_match_outputs.py`), política de salida de plantillas, guías e informes (`test_generated_output_policy.py`), plantillas de referencia (`test_reference_templates.py`), ausencia de red y de AWS durante la generación (`test_no_network_no_aws.py`), ausencia de `xfail` huérfanos (`test_no_stale_xfail.py`), contratos de exports entre plantillas (`test_cross_skill_contracts.py`), formato del `SKILL.md` (`test_skill_format.py`), copia idéntica de la matriz de brechas (`test_gap_matrix.py`) y esta especificación (`test_spec_per_skill.py`).

---

## Relación con Kiro

Esta sección cierra para el Skill 05 la tabla T2 de `design.md` de la especificación `skills-anteproyecto-compliance` (R24.5; OE2, FAS-2). Los archivos citados existen en `.kiro/steering/` y en `.kiro/hooks/`. No modifica el diseño descrito arriba.

| Elemento | Qué acompaña al Skill 05 | Motivo |
|---|---|---|
| Steering | `.kiro/steering/skills-development.md`, `.kiro/steering/project-context.md` y `.kiro/steering/monolith-reference.md` | Fijan las reglas que el agente sigue al editar el Skill 05, el lugar del Validador en la cadena de cinco Skills y el monolito de referencia (29 endpoints en 5 módulos) sobre el que se mide. |
| Hooks | `gap-coverage-check.json`, `validate-sam-templates.json` y `validate-skill-md.json` | Automatizan durante el desarrollo la revisión de la cobertura de brechas, de las plantillas SAM y del formato del `SKILL.md`. |
| Powers | No se empaqueta como Power. | Un Power agrupa Skills, servidores MCP y steering. El Skill 05 no usa ningún servidor MCP: ejecuta `cfn-lint` y `sam` como programas locales, sin red y sin servicios de AWS. |

### Steering

- `.kiro/steering/skills-development.md`: formato obligatorio del `SKILL.md` (frontmatter, secciones «Cuándo activar este Skill» e «Instrucciones para el agente», uso de `<SKILL_DIR>` en los comandos), estructura de carpetas de un Skill (`scripts/`, `templates/` y `README.md`), el orden de construcción de los cinco Skills y las responsabilidades del Skill 05 (sección «Skill 5: Validador Post-Generación»).
- `.kiro/steering/project-context.md`: objetivo del proyecto, el Skill 05 en la tabla de Skills (validador post-generación, capa de observabilidad y validación), IaC con AWS SAM exclusivamente y las restricciones de alcance (solo monolitos Python con Flask y SQLAlchemy, solo AWS, los Skills no refactorizan la lógica de negocio).
- `.kiro/steering/monolith-reference.md`: el monolito de referencia *Taller PyME*, con sus 29 endpoints en 5 módulos y las brechas críticas, que es la entrada canónica de las cifras de este documento.
- **Ajuste pendiente.** La sección «Skill 5» de `skills-development.md` describe una versión anterior del Skill. Lista GAP-12 entre las brechas que cierra (la Matriz_Brechas la asigna al Skill 02 con estado máximo `parcial`; las del Skill 05 son GAP-09, GAP-10, GAP-11 y GAP-13). Da como entrada «output completo generado por Kiro (directorio serverless)» (el Skill lee el Manifiesto del Skill 01 y `serverless-output/`). Promete un «checklist de todos los gaps conocidos» (el Skill escribe `gap-coverage.json` con las 14 brechas y su evidencia), «skeleton de tests con `moto`» (el Skill genera pruebas `pytest` por endpoint, para el authorizer y para la función prefirmada, sin `moto`), una «configuración `serverless-offline`» (el Skill genera `env.json` y `LOCAL_DEV.md` para `sam local start-api`) y un «proceso de creación de secretos en SSM Parameter Store» (el Skill no lo genera). Este spec prevalece. Ese archivo de steering se actualiza en la tarea 19 de la especificación de cumplimiento, no en esta.

### Hooks

| Hook | Evento | Qué pide al agente |
|---|---|---|
| `gap-coverage-check.json` | `postTaskExecution` | Comprobar que el resultado cubre los gaps que corresponden al Skill (para cada uno, que existe un artefacto) y documentar los pendientes en el `README.md` del Skill. Hoy lee `monolith/serverless_taller/GAP_ANALYSIS.md`: no lee `gap-coverage.json` ni `docs/MATRIZ_BRECHAS.json`. Que lea también la matriz corresponde a la tarea 19.8 de `skills-anteproyecto-compliance` y esta especificación no lo realiza. |
| `validate-sam-templates.json` | `fileEdited` sobre `skills/**/*.yaml` y `skills/**/*.yml` | Comprobar que la plantilla declara `Transform: AWS::Serverless-2016-10-31`, que cada recurso tiene `Type` y `Properties` correctos, que los parámetros están referenciados, que los roles IAM usan mínimo privilegio y que no hay cuenta ni región fijas. En el Skill 05 solo alcanza a `templates/template-observability.reference.yaml`: la plantilla que el Validador escribe en `serverless-output/observability/` queda fuera de `skills/` y el hook no la ve. |
| `validate-skill-md.json` | `fileEdited` sobre `skills/**/SKILL.md` | Comprobar el estándar agentskills.io del `SKILL.md` del Skill 05 (campos del frontmatter, secciones obligatorias, comandos con `<SKILL_DIR>` y menos de 500 líneas) con `python -m pytest skills/_test_support/test_skill_format.py`. |

El hook `python-script-lint.json` también se dispara al editar los cinco scripts de `skills/skill-05-validator/scripts/`, pero su texto está escrito para los Skills de análisis AST: pide que el script no llame a servicios externos y que su salida sea JSON serializable. El Validador no llama a ningún servicio de AWS ni a la red, pero sí ejecuta `cfn-lint` y `sam` como programas locales, de modo que ese punto del hook no describe a este Skill.

### Powers

El Skill 05 no se empaqueta como Power. El motivo es que un Power agrupa Skills, servidores MCP y steering, y este Skill no usa ningún servidor MCP: el Validador lee el Manifiesto y las plantillas con la biblioteca estándar, ejecuta `cfn-lint` y `sam` como programas locales y escribe archivos locales, sin conexiones de red, de base de datos ni de AWS. Se entrega como Skill instalable, copiando `skills/skill-05-validator/` a `.kiro/skills/` o importándolo desde el repositorio de GitHub (RES-6). Si el usuario quiere un Power, puede copiar esa carpeta sin cambios dentro de él.
