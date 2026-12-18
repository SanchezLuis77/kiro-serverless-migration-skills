# Requirements Document

## Introduction

El Skill 05 — Validador de Infraestructura (`skill-05-validator`) comprueba con herramientas reales la infraestructura que generan los Skills 02 a 04, informa su completitud endpoint por endpoint y el estado de cada una de las 14 brechas de la Matriz_Brechas, y genera la observabilidad y la operación de la aplicación migrada. Tiene tres funciones que comparten un único script de entrada (`scripts/validate_infrastructure.py`): validar, generar la observabilidad en CloudWatch y X-Ray, y generar las pruebas, los datos de desarrollo y la configuración local (decisión P-1: la observabilidad y la operación viven en este Skill).

A partir del manifiesto de migración del Skill 01, que solo lee, y de la carpeta `serverless-output/` que dejan los Skills 02 a 04, el Validador escribe cuatro archivos de validación en `--output` (por defecto `<workspace>/serverless-output/validation`): `validation-report.json`, `validation-report.md`, `deployment-checklist.md` y `gap-coverage.json`. Con la opción `--generate` escribe además, antes de validar y en la misma ejecución, dos carpetas bajo `serverless-output/`: `observability/` (`template-observability.yaml` y `OBSERVABILITY_GUIDE.md`) con `--generate observability`, y `operations/` (eventos de API Gateway, pruebas `pytest`, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`) con `--generate operations`; con `--generate all` escribe las dos. Sin `--generate` solo valida.

El Skill valida y genera archivos, y no actúa sobre AWS. No despliega nada, no llama a AWS, no ejecuta las pruebas, el script de datos ni `sam local` que genera, no instrumenta el código de los handlers, no modifica las plantillas de los Skills 02 a 04, no migra datos de producción (ALC-X) y no crea roles de IAM ni `AWS::ApiGateway::Account`. Quien despliega, ejecuta lo generado y decide los umbrales de las alarmas es el desarrollador, siguiendo las guías y el checklist que el Skill escribe.

El Skill se implementa como un paquete instalable en Kiro IDE siguiendo el estándar agentskills.io, con un script de entrada y cuatro módulos hermanos (`template_inventory.py`, `gap_tracking.py`, `observability.py` y `operations.py`) que usan solo la biblioteca estándar de Python 3.9 o superior. `cfn-lint` y `sam` son programas externos que el script localiza con `shutil.which`; ningún Skill importa código de otro. Este documento especifica el Skill tal como está implementado. Sus cuatro requisitos tienen origen en los requisitos R15, R16, R17 y R18 de la especificación `skills-anteproyecto-compliance`, reformulados para que este spec se lea sin ella; la tabla «Trazabilidad con skills-anteproyecto-compliance» del final relaciona cada criterio con su origen.

Las brechas que la Matriz_Brechas (`docs/MATRIZ_BRECHAS.json`, con copia idéntica en `templates/gap-matrix.json`) asigna a este Skill son GAP-09 («Observabilidad y monitoreo»), GAP-10 («Suite de tests serverless»), GAP-11 («Seed de datos») y GAP-13 («Desarrollo local»), todas con estado máximo `cerrada`. GAP-14 («Idempotencia y reintentos») no tiene dueño y su estado máximo es `parcial`. El Skill evalúa las 14 brechas del catálogo, que usa la numeración de `GAP_ANALYSIS.md` (decisión P-7): el connection pooling (RDS Proxy) es GAP-07 y GAP-01 es el routing manual.

Límites que este spec declara y que ningún criterio puede contradecir. GAP-03 («Revocación de tokens») y GAP-14 exigen una decisión humana y su estado máximo es `parcial`; GAP-01, GAP-02, GAP-03 y GAP-08 son del Skill 03 o del Skill 04 con estado máximo `parcial`, de modo que el Validador informa «cobertura prevista» y nunca «cerrada». El Validador no despliega. `sam local` no se comprobó de punta a punta: el Skill genera `env.json` y `LOCAL_DEV.md`, y ninguna prueba arranca `sam local start-api`. Las propiedades 27, 28, 29 y 32 de la especificación de cumplimiento (tareas opcionales 16.5, 16.7, 16.10 y 16.13) solo tienen ejemplos y no una prueba con Hypothesis. La definición de cobertura de la tesis (29/29, la del diseño, o 28/29, la directa) está pendiente de una decisión del investigador que registra `docs/CORRECCIONES_POST_VALIDACION.md`: el Validador informa las dos cifras y este spec no elige.

---

## Glossary

- **Validador**: El script `validate_infrastructure.py` y los módulos hermanos que importa (`template_inventory.py`, `gap_tracking.py`, `observability.py` y `operations.py`), que producen todos los archivos del Skill.
- **TemplateValidator**: La clase de `validate_infrastructure.py` que ejecuta cfn-lint y `sam validate --lint` sobre las plantillas (C05.1).
- **LambdaCodeValidator**: La clase de `validate_infrastructure.py` que comprueba el código de las funciones Lambda generadas (C05.1).
- **CoverageAnalyzer**: La clase de `validate_infrastructure.py` que informa la completitud por endpoint (C05.2).
- **GapTracker**: La clase de `gap_tracking.py` que calcula el Estado_Brecha de cada brecha y arma `gap-coverage.json` (C05.3).
- **ObservabilityBuilder**: La clase de `observability.py` que escribe la plantilla de observabilidad (C05.4).
- **OperationsBuilder**: La clase de `operations.py` que escribe eventos, pruebas, datos de desarrollo y configuración local (C05.5).
- **TemplateInventory**: La clase de `template_inventory.py`, un lector de plantillas YAML o JSON que devuelve `Transform`, parámetros, recursos y salidas. No valida nada ni sustituye a cfn-lint.
- **Manifiesto**: El archivo `migration-manifest.json` que produce el Skill 01 y que el Validador recibe en `--manifest`. Lo lee con o sin BOM UTF-8 y exige la lista `modules` y el objeto `summary`.
- **Monolito de referencia**: La aplicación Flask *Taller PyME* ubicada en `monolith/` del repositorio: 29 endpoints en 5 módulos, de los cuales 28 son de despliegue directo y uno, `transacciones.subir_adjunto`, tiene `requires_architectural_transformation = true`.
- **Salida de los Skills**: La carpeta `serverless-output/` del workspace, con `persistence/`, `strangler/` y `uploads/` que dejan los Skills 02 a 04. El Validador agrega `validation/`, `observability/` y `operations/`.
- **Workspace**: La carpeta que contiene `serverless-output/`. Con `--workspace` se indica; sin la opción es la carpeta que contiene a la del Manifiesto (para `monolith/migration-manifest.json`, la raíz del repositorio).
- **Plantillas esperadas**: Las seis que el Validador exige: `persistence/template-vpc.yaml`, `persistence/template-rds.yaml`, `strangler/template-api-gateway.yaml`, `strangler/template-authorizer.yaml`, `uploads/template-s3.yaml` y `uploads/template-presigned-lambda.yaml`, todas bajo `serverless-output/`.
- **Paso de validación**: Una comprobación del reporte, con nombre, estado y detalle. Son cuatro: `plantillas esperadas`, `cfn-lint`, `sam validate --lint` y `código Lambda (ast y requirements.txt)`.
- **Estado de un paso**: Uno de cuatro valores. `aprobado`: el paso se ejecutó y no encontró problemas. `no ejecutado`: la herramienta opcional (`sam`) no está disponible, de modo que el paso ni aprueba ni falla. `no verificado`: la herramienta crítica (cfn-lint) no está disponible o no dio un resultado utilizable. `inválido`: el paso se ejecutó y encontró al menos un Error.
- **`deployment_ready`**: El campo booleano del reporte, que es una función pura de los estados de los pasos de validación (criterio 1.7).
- **Endpoint de despliegue directo**: Un endpoint del Manifiesto con `requires_architectural_transformation` distinto de `true`.
- **Matriz_Brechas**: El catálogo de 14 brechas (`docs/MATRIZ_BRECHAS.json`, copia en `templates/gap-matrix.json`), con capa, causa raíz, severidad, esfuerzo, Skill dueño, `max_status`, las reglas `closed_when` y `partial_when` y las pruebas verificadoras.
- **Estado_Brecha**: El estado de una brecha: `cerrada`, `parcial` o `sin_automatizar`. Es `cerrada` si se cumplen todas las reglas de `closed_when` (y esa lista no está vacía); si no, `parcial` si se cumplen todas las de `partial_when`; si no, `sin_automatizar`. Nunca supera a `max_status`.
- **Cobertura prevista**: La forma en que los informes nombran una brecha con tope `parcial` que llegó a `parcial`: «parcial (cobertura prevista)». Significa que el Skill generó lo que le corresponde y que falta una decisión o una acción del desarrollador; no es un cierre.
- **Plantilla de observabilidad**: El archivo `observability/template-observability.yaml`, una plantilla SAM con alarmas, tableros, grupos de logs, filtros de métricas y un tema SNS.
- **Plantilla SAM**: Una plantilla de CloudFormation con `Transform: AWS::Serverless-2016-10-31`, que acepta `sam validate --lint` y `sam deploy`.
- **Suite de pruebas**: El comando `python -m pytest` ejecutado desde la raíz del repositorio con `requirements-dev.txt` instalado.
- **cfn-lint**: El validador de plantillas CloudFormation que se instala desde `requirements-dev.txt`.
- **SAM_CLI**: La herramienta `sam`, cuya validación (`sam validate --lint`) se ejecuta solo donde está instalada.
- **Cláusulas del anteproyecto**: Abreviaturas con las que se cita el anteproyecto *Diseño y Evaluación de Agent Skills para Kiro IDE Orientados a la Migración de Aplicaciones Monolíticas a Arquitecturas Serverless en AWS*. **OG**: objetivo general (sec. 2.1). **OE1**, **OE2**, **OE3** y **OE4**: objetivos específicos (sec. 2.2). **ALC-T**: alcance técnico y funcional (sec. 3). **ALC-X**: limitaciones y exclusiones (sec. 3). **PLA**: planteamiento del problema y capas con brechas (sec. 1.1). **RES**: descripción de los cinco Skills en la ficha resumen (punto 16); **RES-5** es la del Skill 5. **MET-1**, **MET-2** y **MET-3**: las métricas de evaluación (cobertura funcional, esfuerzo residual y tasa de desplegabilidad). **ETI**: riesgos éticos y mitigaciones (sec. 5). **FAS**: fases del trabajo (sec. 6.4).
- **Decisiones P-n**: Las decisiones del investigador que registra la especificación `skills-anteproyecto-compliance`. Este spec cita P-1 y P-7, con el valor que Luis confirmó.
- **Decisiones de la iteración**: Las decisiones de la sección «Hallazgos sin fila» de `docs/ITERACION_SKILL_05.md` que el código aplica. Este spec las aplica sin citarlas por número: las advertencias de cfn-lint no cambian el código de salida, cfn-lint revisa las seis plantillas esperadas y todas las demás plantillas de `serverless-output/`, `--workspace` vale por defecto la carpeta que contiene a la del Manifiesto, `deployment_ready` depende solo de los pasos de validación, los JSON llevan `_warning` y no llevan marca de tiempo, y cfn-lint y `sam` se localizan con `shutil.which`.
- **Skill**: Paquete instalable en Kiro IDE que automatiza una etapa del pipeline de migración, siguiendo el estándar agentskills.io.

---

## Requirements

### Requirement 1: Validación de plantillas y código con herramientas reales

**User Story:** Como desarrollador que recibe la salida de los Skills 02 a 04, quiero que el Validador detecte las plantillas inválidas con herramientas reales y no declare éxito cuando no pudo verificar, para no recibir un «Validación EXITOSA» sobre una plantilla que no se despliega.

**Cláusulas del anteproyecto:** RES-5 (Skill 5, «validador post-generación que verifica la completitud del output»); FAS-3 (e); MET-3 (una plantilla inválida no puede desplegarse); ETI (advertencia de revisión profesional); OE4 y sec. 1.2 (resultados reproducibles). Convierte en prueba normal la prueba `xfail` estricta del Validador.

#### Acceptance Criteria

1. WHEN el Validador valida las plantillas, THE TemplateValidator SHALL ejecutar `cfn-lint --format json` como programa externo (localizado con `shutil.which`) en un solo proceso sobre todas las plantillas existentes (en lotes de 100 rutas si hay más), informar cada hallazgo de nivel Error con regla, línea y mensaje, y declarar `inválida` la plantilla con al menos un Error. THE hallazgos de nivel Advertencia SHALL informarse aparte, en el reporte y en la consola, y SHALL abstenerse de invalidar la plantilla.

2. THE TemplateValidator SHALL revisar tres clases de plantillas: las seis plantillas esperadas, que son obligatorias (si falta una, el paso `plantillas esperadas` queda `inválido` y la plantilla lleva un Error con la regla `S05-NO-ENCONTRADO`); la plantilla de observabilidad, si existe; y todas las demás `*.yaml` y `*.yml` que halle bajo `serverless-output/`, que informa aparte como «descubiertas» (por ejemplo las de `strangler/phases/` y `strangler/rollback/`). THE búsqueda SHALL excluir las carpetas `validation/`, `observability/` y `operations/` de primer nivel y las carpetas ocultas o de herramientas (`.aws-sam/`, `node_modules/`, `__pycache__/`).

3. WHERE `sam` está instalado, THE TemplateValidator SHALL ejecutar además `sam validate --lint` una vez por plantilla esperada y por la plantilla de observabilidad (no por las descubiertas), con `--region us-east-1` (que `sam validate` exige y que no se usa para ninguna llamada a AWS), e informar el resultado de cada plantilla como `aprobado` o `inválido`. IF `sam` supera su límite de 300 s o no se puede ejecutar, THEN THE TemplateValidator SHALL informar esa plantilla como `no verificado`. THE plantilla que `sam validate --lint` rechaza SHALL contar como un error del reporte.

4. WHILE `sam` no está instalado, THE TemplateValidator SHALL informar el paso `sam validate --lint` como `no ejecutado`, con el detalle de que no se ejecutó y no cuenta como aprobado, y SHALL abstenerse de contarlo como aprobado y como fallo. THE reporte SHALL listar el paso en `not_executed`.

5. IF cfn-lint no está instalado, o no devuelve una lista JSON utilizable (una salida que no es JSON, un código de salida distinto de 0 sin resultado o el límite de 900 s agotado), THEN THE TemplateValidator SHALL informar el paso `cfn-lint` como `no verificado` y SHALL abstenerse de convertir esa salida en una lista vacía de hallazgos. WHEN el paso `cfn-lint` queda `no verificado`, THE Validador SHALL mostrar el mensaje de instalación `python -m pip install cfn-lint`, SHALL abstenerse de emitir «Validación EXITOSA» y SHALL terminar con el código de salida 3.

6. FOR ALL archivos de código Lambda, THE LambdaCodeValidator SHALL verificar la sintaxis Python con `ast` (regla `S05-SINTAXIS`, con la línea), la presencia de `lambda_handler` en el nivel superior del módulo como función, asignación o importación (regla `S05-LAMBDA-HANDLER`; un comentario o una cadena con `def lambda_handler` no cuenta) y la declaración de cada dependencia de terceros en el `requirements.txt` de la carpeta del archivo (regla `S05-DEPENDENCIA`). THE archivos SHALL ser los dos esperados (`strangler/authorizer/lambda_function.py` y `uploads/presigned-function/lambda_function.py`, bajo `serverless-output/`) y todo `lambda_function.py` que se halle bajo `serverless-output/`. THE dependencia de terceros SHALL ser un módulo importado que no es de la biblioteca estándar, ni `boto3` o `botocore` (que el runtime de Lambda incluye), ni un módulo hermano del paquete; SHALL declararse por nombre de distribución (`jwt` se declara como `PyJWT`), sin distinguir mayúsculas ni `-`, `_` o `.`, y sin versión, extras ni comentarios.

7. THE reporte SHALL declarar `deployment_ready = true` únicamente cuando se ejecutó al menos un paso y todos los pasos ejecutados quedaron `aprobado`: un paso `no ejecutado` ni baja el resultado ni cuenta como aprobado, y un paso `no verificado` o `inválido` lo baja. THE valor SHALL ser una función pura de los estados de los pasos de validación y SHALL abstenerse de depender del estado de las brechas, de la completitud por endpoint y de las advertencias. THE reporte SHALL listar los pasos `no ejecutado` en `not_executed`.

8. THE Validador SHALL terminar con el código 0 si ninguna comprobación falló (las advertencias se informan y no cambian el código), 1 si la entrada es inválida o falta, 2 si algún paso quedó `inválido` y 3 si algún paso quedó `no verificado`. WHEN coinciden un paso `no verificado` y uno `inválido`, THE código SHALL ser 3: no se declara éxito ni se oculta que algo no se pudo verificar.

9. IF el Manifiesto no existe, no es legible, no es un JSON válido, no es un objeto, no tiene la lista `modules` o no tiene el objeto `summary`, o IF `--workspace` no es una carpeta, la matriz de brechas no se puede leer o `--generate` falla al escribir, THEN THE Validador SHALL terminar con el código 1 y un mensaje de una línea que nombra el archivo y qué hacer, sin traceback y sin escribir los reportes. THE opción `--workspace` SHALL reemplazar al workspace deducido del Manifiesto.

10. WHEN el Validador termina la validación, THE Validador SHALL escribir en `--output` los cuatro archivos: `validation-report.json`, `validation-report.md`, `deployment-checklist.md` y `gap-coverage.json`. THE `validation-report.json` SHALL llevar el campo `_warning` (la advertencia de revisión profesional) como primer campo, los `steps`, `not_executed`, `templates`, `lambda_code`, `coverage`, `gaps` y `deployment_ready`, y SHALL abstenerse de llevar marca de tiempo. THE dos reportes `.md` SHALL llevar la advertencia de revisión profesional y una sola línea `Fecha de generación: AAAA-MM-DD`, que es lo único que cambia entre dos ejecuciones con las mismas entradas. THE archivos SHALL escribirse en UTF-8 sin BOM y con finales de línea LF en cualquier sistema, y la salida de las herramientas externas que los reportes citan SHALL abstenerse de contener la ruta absoluta del workspace.

11. THE Suite de pruebas SHALL contener la prueba de rechazo de la plantilla S3 inválida sin marca `xfail` y en verde: una plantilla con propiedades inválidas se declara `inválida` con regla, línea y mensaje, y lo que el Validador informa es lo que cfn-lint encuentra.

---

### Requirement 2: Completitud por endpoint y seguimiento de las 14 brechas

**User Story:** Como investigador que calcula el esfuerzo residual, quiero que el Validador informe la completitud endpoint por endpoint y el estado real de cada brecha con su evidencia, para alimentar la evaluación con datos y no con constantes.

**Cláusulas del anteproyecto:** RES-5 (Skill 5, verifica la completitud del output); OE1 (Matriz_Brechas); MET-1 (cobertura por endpoint); MET-2 (el esfuerzo residual depende del Estado_Brecha de cada brecha); OE4. **Decisión P-7** (valor por defecto confirmado por Luis: la numeración de `GAP_ANALYSIS.md` y 14 brechas). **Brechas:** las 14 del catálogo; GAP-03 y GAP-14 con estado máximo `parcial` por exigir una decisión humana.

#### Acceptance Criteria

1. FOR ALL endpoints del Manifiesto, THE CoverageAnalyzer SHALL informar cuatro verificaciones separadas, cada una con su propio valor booleano: `route_in_final_phase` (la plantilla de la última fase del API tiene un `AWS::ApiGateway::Method` con el mismo método y la misma ruta, sin distinguir la barra final), `compute_defined` (con `compute_target = lambda`, la función del módulo está definida en esa misma plantilla; con `fargate` o `app_runner`, la plantilla de cómputo del Skill 03 define el servicio), `authorization_matches` (`CUSTOM` con un authorizer del API si `auth_required` es verdadero; `NONE` sin authorizer si es falso) y `blocking_anti_patterns_resolved` (cada anti-patrón con `severity = critical` cita brechas en `gap_ids` y todas están `cerrada`; sin brechas que lo respalden, no está resuelto).

2. THE última fase del API SHALL ser `strangler/phases/template-api-phase-<N>.yaml` con el mayor N, comparado como número; sin fases, la plantilla inicial `strangler/template-api-gateway.yaml`. THE verificación de la ruta SHALL abstenerse de contar las fases anteriores.

3. WHEN un endpoint tiene `requires_architectural_transformation = true`, THE CoverageAnalyzer SHALL contarlo aparte de los endpoints de despliegue directo, informar las dos cifras y SHALL abstenerse de contarlo como directo. THE objeto `endpoint_completeness` de `gap-coverage.json` SHALL llevar `total`, `direct`, `requires_transformation`, `checks` (cuántos endpoints cumplen cada verificación) y `endpoints` (una fila por endpoint con su `id`, `requires_architectural_transformation` y las cuatro verificaciones). Para el Monolito de referencia con la salida completa de los Skills 01 a 04, `total` es 29, `direct` 28, `requires_transformation` 1 y `checks` 29, 29, 29 y 28, porque `transacciones.subir_adjunto` tiene `AP-local-filesystem` (GAP-02, estado `parcial`) y no cumple la cuarta verificación.

4. THE resumen de la consola y de `validation-report` SHALL contar los endpoints de despliegue directo con las cuatro verificaciones cumplidas sobre el total de directos, e informar aparte los que requieren transformación. THE informe SHALL abstenerse de declarar 29 de 29 cuando no hay ninguna plantilla: la cobertura sale de las plantillas y no de `compute_target` del Manifiesto.

5. FOR ALL brechas de la Matriz_Brechas, THE GapTracker SHALL informar en `gap-coverage.json` el `status` (`cerrada`, `parcial` o `sin_automatizar`), el `max_status`, la `evidence` que lo motiva (por cada regla con elementos, el archivo bajo `serverless-output/` y lo hallado, por ejemplo `AWS::RDS::DBProxy x1`; un comentario o un id lógico parecido no es evidencia), los `verifying_tests` (las pruebas automatizadas que verifican el artefacto) y `missing` (las condiciones de cierre que no se cumplieron). THE estado informado SHALL abstenerse de superar a `max_status`.

6. THE GapTracker SHALL derivar el número total de brechas de la matriz que carga (`total_gaps`) y SHALL abstenerse de usar una constante: una matriz sintética de 17 brechas da `total_gaps = 17` y una de 3, `3`. THE reglas de cada brecha SHALL ser datos de `templates/gap-matrix.json`, de modo que cambiarlas no exige tocar código.

7. WHEN una prueba de mutación elimina de la salida el recurso o el archivo que satisface una regla de cierre (por ejemplo `DBProxy`, las alarmas de una función o el tablero de un módulo), THE GapTracker SHALL cambiar el estado de esa brecha a uno de menor cierre, en el orden `cerrada`, `parcial`, `sin_automatizar`, y SHALL abstenerse de subirlo. THE regla `per` SHALL exigir al menos un elemento por unidad (función Lambda, módulo, endpoint o endpoint de despliegue directo), de modo que quitar las alarmas de una sola función baja la brecha aunque queden las de las demás.

8. THE GapTracker SHALL abstenerse de contar como evidencia de cierre una plantilla que cfn-lint o `sam validate --lint` rechazan: la regla de `closed_when` que la nombra queda sin cumplir, y la plantilla rechazada no impide `parcial`.

9. THE `gap-coverage.json` SHALL tener como primer campo `_warning` (la advertencia de revisión profesional), después `schema_version`, `generated_from` (el Manifiesto en ruta relativa y la versión de la matriz), `total_gaps`, `gaps` (una entrada por brecha, en el orden de la matriz) y `endpoint_completeness`, y SHALL abstenerse de llevar `timestamp`. THE archivo SHALL escribirse en UTF-8 sin BOM, con sangría de 2 espacios, sin escapar los caracteres no ASCII, con LF y con rutas con `/` y sin rutas absolutas, en un formato que el Medidor consume sin transformación manual.

10. FOR ALL brechas que exigen una decisión humana inevitable (GAP-03, fail-open frente a fail-closed, y GAP-14, idempotencia y reintentos), THE GapTracker SHALL informar como máximo el estado `parcial`. THE GAP-14 SHALL quedar `sin_automatizar` porque ninguna regla la cierra ni la deja parcial. THE consola y los reportes SHALL escribir «parcial (cobertura prevista)» para toda brecha con estado máximo `parcial` que llegó a `parcial` (entre ellas GAP-01, GAP-02, GAP-03 y GAP-08) y SHALL abstenerse de llamarla «cerrada».

11. THE Validador SHALL usar la numeración de `GAP_ANALYSIS.md`: el connection pooling (RDS Proxy) es GAP-07 («Infraestructura stateful (RDS, Redis)», Skill 02, estado máximo `parcial`) y GAP-01 es «Routing manual con if/elif» (Skill 03, estado máximo `parcial`). THE salida y la documentación del Skill SHALL abstenerse de describir una brecha con el tema de otra.

12. THE estado `cerrada` que informa el GapTracker SHALL ser por artefacto: existen los recursos o archivos que la regla pide. THE confirmación de que el artefacto funciona (ejecutar las pruebas de `verifying_tests` y bajar la brecha a `parcial` si alguna falla) SHALL ser del Medidor de la evaluación y no del Validador. THE completitud por endpoint y las brechas SHALL abstenerse de entrar en `deployment_ready` ni de cambiar el código de salida.

13. THE definición de cobertura que usa la tesis (29/29, la del diseño, o 28/29, la directa) SHALL quedar registrada como decisión pendiente del investigador (`docs/CORRECCIONES_POST_VALIDACION.md`). THE Validador SHALL informar las dos cifras (`total` y `direct`) y SHALL abstenerse de elegir una por el investigador.

---

### Requirement 3: Observabilidad en CloudWatch y X-Ray

**User Story:** Como responsable de operar la aplicación migrada, quiero alarmas, tableros y filtros de métricas generados a partir de las plantillas de los Skills 02 a 04, para detectar fallos de las funciones, del API y de la base de datos sin construir la observabilidad a mano.

**Cláusulas del anteproyecto:** OG (capa de observabilidad); PLA (ninguna herramienta configuró alarmas, tableros ni métricas personalizadas de CloudWatch); OE3 (IaC para CloudWatch); ALC-T (CloudWatch y X-Ray); ALC-X (sin modificar la lógica de negocio); ETI (advertencia de revisión profesional). **Brecha:** GAP-09, con estado máximo `cerrada`. **Decisión P-1** (valor confirmado por Luis: la observabilidad vive en el Skill 05; los Skills 03 y 04 solo activan el trazado).

#### Acceptance Criteria

1. WHEN el Validador se ejecuta con `--generate observability` o `--generate all`, THE ObservabilityBuilder SHALL escribir exactamente dos archivos bajo `serverless-output/observability/`: `template-observability.yaml` y `OBSERVABILITY_GUIDE.md`, y SHALL abstenerse de modificar cualquier otro archivo de la salida. THE ObservabilityBuilder SHALL tomar las funciones de la plantilla de la última fase del API y de las demás plantillas de la salida (authorizer, función prefirmada, base de datos), sin contar las fases anteriores, `strangler/rollback/`, `validation/`, `observability/`, `operations/` ni las carpetas ocultas o de herramientas.

2. FOR ALL funciones Lambda de esas plantillas, THE Plantilla de observabilidad SHALL definir tres alarmas de `AWS/Lambda` (errores, limitación de concurrencia y duración p95), un grupo de logs `/aws/lambda/<función>` con retención por parámetro (salvo que la plantilla de la función ya lo defina, como el authorizer, para que un segundo grupo con el mismo nombre no choque al desplegar) y un filtro de métricas sobre ese grupo con un espacio de nombres propio.

3. THE Plantilla de observabilidad SHALL definir además las alarmas del API (`5XXError` y `Latency` de `AWS/ApiGateway`), las de la capa de datos (`DatabaseConnections` del RDS Proxy y `ServerlessDatabaseCapacity` de Aurora), un tablero de CloudWatch por módulo del Manifiesto y uno de plataforma, y un tema SNS con una suscripción de correo condicional al parámetro `AlertEmail`. THE acciones de toda alarma SHALL apuntar a ese tema.

4. THE umbrales de las alarmas y la retención de los logs SHALL ser parámetros `Number` con valor por defecto, porque los acuerdos de nivel de servicio del negocio no están en el código fuente: `ErrorsThreshold`, `ThrottlesThreshold`, `DurationP95ThresholdMs`, `Api5xxThreshold`, `ApiLatencyP95ThresholdMs`, `ProxyConnectionsThreshold`, `AuroraCapacityThreshold` y `LogRetentionDays` (con un valor que `RetentionInDays` acepta), además de `EnvironmentName`, `AlertEmail` y `LogMetricsNamespace`. Solo se declaran los parámetros que algo usa. THE `OBSERVABILITY_GUIDE.md` SHALL documentar el nombre y el valor por defecto de cada parámetro.

5. THE ObservabilityBuilder SHALL abstenerse de instrumentar el código de los handlers (ALC-X), de crear funciones o roles de IAM y de activar el registro de ejecución o de acceso de la etapa del API. THE Plantilla de observabilidad SHALL abstenerse de declarar `AWS::ApiGateway::Account`: la cuenta de evaluación no tiene configurado el `cloudwatchRoleArn` de API Gateway y activar el registro haría fallar la creación de la etapa. THE trazado (`Tracing: Active` en la función y `TracingEnabled: true` en la etapa) SHALL ser el que generan los Skills 03 y 04, y el Validador SHALL exigirlo por función al evaluar GAP-09.

6. THE Plantilla de observabilidad SHALL declarar `Transform: AWS::Serverless-2016-10-31`, leer con `Fn::ImportValue` los exports `<Modulo>FunctionName` y `ApiId` de las plantillas de los otros Skills (y usar el `FunctionName` fijo si la función no exporta su nombre; una función sin ninguno de los dos se informa en las notas y no se cubre), abstenerse de fijar cuenta, región o ARN literales y llevar la advertencia de revisión profesional como primer comentario. THE `OBSERVABILITY_GUIDE.md` SHALL llevar la advertencia de revisión profesional y la nota de dependencia de servicios propietarios de AWS.

7. WHEN se añade una función Lambda a una plantilla de la salida y no se regenera la observabilidad, THE Validador SHALL bajar GAP-09 a `parcial` y SHALL nombrar en `missing`, por cada función añadida, la alarma y el grupo de logs que faltan, sin nombrar las funciones que ya estaban cubiertas, hasta que la plantilla de observabilidad se regenere con `--generate observability`. THE falta de observabilidad SHALL abstenerse de cambiar el código de salida: no es un Error de validación.

8. THE Validador SHALL informar GAP-09 como `cerrada` únicamente WHEN cfn-lint no reporta Errores sobre la plantilla de observabilidad y la salida contiene alarma, filtro de métricas y trazado `Tracing: Active` para cada función, y tablero para cada módulo. WHERE la carpeta `observability/` no existe, THE GAP-09 SHALL quedar `sin_automatizar`.

9. THE Suite de pruebas SHALL validar la Plantilla de observabilidad del Monolito de referencia con cfn-lint (cero Errores) y, WHERE SAM_CLI está instalado, con `sam validate --lint`.

10. WHEN el Validador genera la observabilidad con las mismas entradas, THE archivos SHALL ser idénticos byte a byte, en UTF-8 sin BOM y con finales de línea LF, y SHALL abstenerse de contener rutas locales ni identificadores de cuenta. THE plantilla SHALL ordenar los módulos por nombre.

---

### Requirement 4: Operación: pruebas, datos de desarrollo y entorno local

**User Story:** Como desarrollador que opera la migración, quiero pruebas generadas para los handlers, un script de datos de desarrollo y la configuración para ejecutar localmente, para cerrar las brechas del plano operacional sin escribirlas a mano.

**Cláusulas del anteproyecto:** OG (capa de operación); PLA (la capa de operación carecía de tests unitarios y de integración y de scripts de datos); ALC-X (sin migración de datos en producción; el Skill no refactoriza la lógica de negocio); ETI (advertencia de revisión profesional, sin secretos en la salida). **Brechas:** GAP-10, GAP-11 y GAP-13, con estado máximo `cerrada`. **Decisiones P-1 y P-9** (valores confirmados por Luis: la operación vive en el Skill 05 y el script de datos de desarrollo se mantiene; sigue excluida cualquier migración de datos de producción).

#### Acceptance Criteria

1. WHEN el Validador se ejecuta con `--generate operations` o `--generate all`, THE OperationsBuilder SHALL escribir bajo `serverless-output/operations/` los archivos siguientes y SHALL abstenerse de escribir otros ni de borrar alguno existente: `events/<id del endpoint>.json`, `tests/test_handlers_<modulo>.py`, `tests/test_authorizer.py`, `tests/test_presigned_upload.py`, `seed_dev_data.py`, `env.json` y `LOCAL_DEV.md`.

2. FOR ALL endpoints de despliegue directo, THE OperationsBuilder SHALL generar un evento de ejemplo de API Gateway (proxy REST) en `events/`, con el campo `_warning` primero, sin marca de tiempo, con el token marcador `REEMPLAZAR_TOKEN_DE_PRUEBA` y con la cuenta de ejemplo `123456789012`, y SHALL abstenerse de generar uno para el endpoint con `requires_architectural_transformation`.

3. THE `tests/test_handlers_<modulo>.py` SHALL contener una prueba `pytest` por endpoint del módulo, que invoca el handler con el evento de ese endpoint y verifica el código de estado y el formato de la respuesta. THE ruta del handler SHALL ser un parámetro (`HANDLER_PATH_<MODULO>`, por defecto `functions/<modulo>/handler.py` junto a `operations/`) y, IF el archivo no existe, THEN cada prueba SHALL omitirse con un mensaje explícito.

4. THE pruebas generadas para el authorizer del Skill 03 (`tests/test_authorizer.py`, ruta en `AUTHORIZER_HANDLER_PATH`) y para la función prefirmada del Skill 04 (`tests/test_presigned_upload.py`, ruta en `PRESIGNED_HANDLER_PATH`) SHALL ejecutarse en la Suite de pruebas y pasar, con casos de éxito y de error.

5. THE `seed_dev_data.py` SHALL generarse a partir de los modelos adaptados del Skill 02 (`persistence/db-layer/models`), recibir la URL de la base de datos por parámetro, exigir la confirmación explícita del destino exacto antes de escribir y SHALL abstenerse de contener credenciales. IF la carpeta de modelos no existe o no declara ninguna tabla, THEN THE OperationsBuilder SHALL abstenerse de escribir el script y SHALL informar en las notas la carpeta que falta.

6. THE `env.json` SHALL tener el formato de `sam local start-api --env-vars`: un objeto por función Lambda de las plantillas, cuyas claves son iguales a las variables de entorno que la función declara (las de `Globals.Function` incluidas). THE valores SHALL ser el valor por defecto del parámetro al que apunta un `!Ref` escalar o el literal de la plantilla, y un marcador `REEMPLAZAR_<VARIABLE>` para los parámetros SSM, los secretos, las importaciones, las demás expresiones y cualquier valor con un identificador de cuenta distinto del de ejemplo. THE archivo SHALL abstenerse de llevar `_warning` y secretos, porque SAM CLI exige que cada valor de la raíz sea un objeto.

7. THE `LOCAL_DEV.md` SHALL describir la ejecución local con `sam local start-api`, las advertencias, los límites y las dependencias de lo generado, y SHALL llevar la advertencia de revisión profesional y la nota de dependencia de servicios propietarios de AWS. THE archivos Python generados SHALL llevar la advertencia de revisión profesional como comentario.

8. THE Validador SHALL abstenerse de ejecutar las pruebas generadas, el script de datos y `sam local` durante la generación y durante la validación.

9. THE Validador SHALL informar GAP-10, GAP-11 y GAP-13 como `cerrada` únicamente WHEN los artefactos correspondientes existen: para GAP-10, un evento por endpoint de despliegue directo, una prueba de handler por módulo y las pruebas del authorizer y de la función prefirmada; para GAP-11, `seed_dev_data.py`; para GAP-13, `env.json` y `LOCAL_DEV.md` con el comando `sam local start-api`. THE pruebas que verifican esos artefactos SHALL listarse en los `verifying_tests` de cada brecha en `gap-coverage.json`.

10. WHEN el Validador genera la operación dos veces con las mismas entradas, THE archivos SHALL ser idénticos byte a byte, en UTF-8 sin BOM y con finales de línea LF, y SHALL abstenerse de contener rutas locales, nombres de usuario o identificadores de cuenta distintos de `123456789012`. THE módulo SHALL abstenerse de leer el reloj y de generar identificadores al azar.

11. THE Skill SHALL declarar sus límites: no despliega, no llama a AWS y no migra datos de producción; `sam local` no se comprobó de punta a punta (`env.json` y `LOCAL_DEV.md` se generan y se prueban contra las plantillas, y ninguna prueba arranca `sam local start-api`); GAP-03 y GAP-14 quedan `parcial` como máximo y GAP-01, GAP-02, GAP-03 y GAP-08 se informan como «cobertura prevista», nunca «cerrada»; las propiedades 27, 28, 29 y 32 de la especificación de cumplimiento se comprueban con ejemplos y no con Hypothesis (tareas opcionales 16.5, 16.7, 16.10 y 16.13); y la definición de cobertura 29/29 o 28/29 es una decisión pendiente del investigador.

---

## Trazabilidad con skills-anteproyecto-compliance

Cada criterio de este spec tiene su origen en un requisito de la especificación `skills-anteproyecto-compliance`. Los docstrings de las pruebas del Skill citan los números de esa especificación (por ejemplo, `Validates: Requirements 15.6`); esta tabla los traduce a los de este documento. Los criterios «precisado en la implementación» describen comportamientos que el diseño de esa especificación deja abiertos o que la iteración del Skill completó.

| Criterio de este spec | Origen en skills-anteproyecto-compliance |
|---|---|
| 1.1 | R15.1; precisado en la implementación (un solo proceso, advertencias aparte) |
| 1.2 | R15.1; precisado en la implementación (plantillas esperadas, de observabilidad y descubiertas) |
| 1.3 | R15.2; precisado en la implementación (una plantilla por invocación, estado `no verificado` si `sam` no termina) |
| 1.4 | R15.3 |
| 1.5 | R15.4; precisado en la implementación (salida que no es JSON y código 3) |
| 1.6 | R15.5 |
| 1.7 | R15.6 y Property 26 |
| 1.8 | R15.6 y códigos de salida de «Skill 05, contrato» del diseño; precisado en la implementación (las advertencias no cambian el código; el 3 prevalece sobre el 2) |
| 1.9 | «Skill 05, contrato» del diseño (código 1); precisado en la implementación (mensaje sin traceback, `--workspace`) |
| 1.10 | R16.6, R27.1 y D-16 (reproducibilidad), R28.4 (advertencia de revisión profesional) |
| 1.11 | R15.7 y Property 26 |
| 2.1 | R16.1 y Property 28 |
| 2.2 | R16.1; precisado en la implementación (la última fase se compara como número) |
| 2.3 | R16.2 y Property 28 |
| 2.4 | R16.2 y MET-1; precisado en la implementación (la cobertura sale de las plantillas) |
| 2.5 | R16.3 |
| 2.6 | R16.4 y Property 29 |
| 2.7 | R16.5 y Property 30 |
| 2.8 | R17.5; precisado en la implementación (vale para toda regla con plantilla) |
| 2.9 | R16.6 y R27.1 (reproducibilidad); decisión de la iteración (`_warning` y sin marca de tiempo) |
| 2.10 | R16.7 y Property 30 |
| 2.11 | Decisión P-7 y numeración de `GAP_ANALYSIS.md` |
| 2.12 | R16.3 y D-8 del diseño de compliance (el Medidor confirma `cerrada`) |
| 2.13 | R16.2 y decisión pendiente de `docs/CORRECCIONES_POST_VALIDACION.md` |
| 3.1 | R17.1 y R17.2; precisado en la implementación (los dos archivos de `observability/`) |
| 3.2 | R17.1, R17.2 y R17.4 |
| 3.3 | R17.1 |
| 3.4 | R17.3 |
| 3.5 | R17.2, ALC-X y decisión de la iteración (la etapa del API sin registro por falta de `cloudwatchRoleArn`) |
| 3.6 | R17.1, R28.1, R28.4 y R28.5 |
| 3.7 | R17.4 y Property 31 |
| 3.8 | R17.5 |
| 3.9 | R17.6 |
| 3.10 | R27.1 y D-16 (reproducibilidad) |
| 4.1 | R18.1, R18.3 y R18.4 |
| 4.2 | R18.1 y R16.2 (el endpoint con transformación no genera evento) |
| 4.3 | R18.1 |
| 4.4 | R18.2 |
| 4.5 | R18.3 y decisión P-9 |
| 4.6 | R18.4 y Property 32 |
| 4.7 | R18.4, R28.4 y R28.5 |
| 4.8 | R18.5 |
| 4.9 | R18.6 |
| 4.10 | R27.1 y D-16 (reproducibilidad); privacidad (ETI) |
| 4.11 | R16.7, R29.4 y límites declarados (ALC-X); decisión pendiente de `docs/CORRECCIONES_POST_VALIDACION.md` |
