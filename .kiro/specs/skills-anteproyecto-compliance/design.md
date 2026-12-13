# Documento de Diseño — Cumplimiento de los objetivos del anteproyecto por los cinco Agent Skills

## Overview

Este documento diseña los cambios que hacen que los cinco Agent Skills de `kiro-serverless-migration-skills` cumplan cada objetivo, general y específico, del anteproyecto *Diseño y Evaluación de Agent Skills para Kiro IDE Orientados a la Migración de Aplicaciones Monolíticas a Arquitecturas Serverless en AWS* (`Anteproyecto_MIS_KIRO.md`, 24 de junio de 2026). La universidad califica el trabajo contra esos objetivos: si uno queda sin cumplirse, el trabajo no se aprueba. Por eso el diseño tiene una sola prioridad, el cumplimiento verificable de los objetivos, y subordina a ella la elegancia, la reutilización y la simplicidad.

### Principios de diseño

| # | Principio | Consecuencia concreta en el diseño |
|---|-----------|-------------------------------------|
| P1 | Cumplimiento verificable antes que elegancia. | Toda decisión se justifica con la cláusula que cumple. Si dos opciones compiten, gana la que deja una prueba o un archivo de evidencia más difícil de eludir (por ejemplo, ejecutar el handler contra PostgreSQL real en lugar de contar funciones en el AST). |
| P2 | Ni más, ni menos. | Cada componente cita su cláusula. Lo que el anteproyecto no pide (pipeline CI/CD generado, alojar el monolito en Fargate, ElastiCache, métricas ANOVA) no entra. Lo que pide no se omite, aunque sea costoso (Fargate, App Runner, rollback por módulo). |
| P3 | Un Skill se itera y se prueba solo. | Cada Skill tiene un único script de entrada, módulos hermanos propios, Manifiestos de prueba versionados y una puerta de salida. Ningún script importa módulos de otro Skill. |
| P4 | Los resultados se informan tal como salen. | Todo valor de métrica es `medido`, `estimado` o `no medido` (y `no aplicable`, solo para MET-3 del Baseline cuando el intento de medirlo no es factible, con su motivo y su evidencia; nunca se expresa como 0 %). Un umbral solo se declara cumplido con una medición real. Una métrica bajo el umbral se informa bajo el umbral. |
| P5 | Los scripts de los Skills usan solo la biblioteca estándar. | PyYAML, cfn-lint, SQLAlchemy, Alembic, Flask-JWT-Extended, psycopg2 y similares viven en `requirements-dev.txt` y solo los usan las pruebas y el Medidor. Los Skills llaman a herramientas externas (`cfn-lint`, `sam`) como programas, si existen. |
| P6 | Los Skills generan, no ejecutan. | Los generadores no se conectan a bases de datos, no invocan la CLI de AWS, no despliegan y no modifican el monolito. Solo el Medidor, con autorización registrada, toca AWS. |
| P7 | Compatibilidad con lo ya probado. | La suite actual (379 pasan, 1 omitida, 5 `xfail` estrictos) no retrocede. Los nombres de archivo que las pruebas actuales y el Validador esperan (`template-api-gateway.yaml`, `template-authorizer.yaml`, `template-rds.yaml`, `template-vpc.yaml`, `template-s3.yaml`, `template-presigned-lambda.yaml`) se conservan. |

### Convenciones de este documento

- **Cláusulas del anteproyecto** (OG, OE1 a OE4, ALC-T, ALC-X, ALC-S, MET, RES, FAS, PLA, ETI, MAR): las del Glosario de `requirements.md`.
- **Componentes**: `C0N.x` (Skill N), `E1` a `E6` (evaluación) y `T1` a `T6` (transversales). Se definen en *Components and Interfaces*.
- **Decisiones**: `D-n`, con alternativas descartadas y motivo (sección *Architecture*).
- **Hallazgos del código**: `H-n`, comprobados leyendo el código el 2026-12-03 (sección *Architecture*). Condicionan el diseño y se indican allí.
- **Preguntas y decisiones del usuario**: las preguntas P-1 a P-17 de `requirements.md` están resueltas. P-7, P-8, P-10, P-12, P-13 y P-14 se resolvieron con el valor por defecto que el diseño ya usaba, confirmado por el usuario; P-11 se resolvió con una modificación (procedimiento de MET-3 del Baseline, D-21); P-16 y P-17 registran los datos del experimento preliminar y la Tabla_Equivalencias (D-20). La tabla de la sección *Preguntas y decisiones del usuario y su efecto en el diseño* registra cada una. Las decisiones nuevas que este diseño toma por su cuenta (D-n) y que el usuario puede revisar se marcan "revisión sugerida".
- **Alcance de esta fase**: solo diseño. Este documento no modifica código, `requirements.md` ni `.config.kiro`.

### Qué entrega el usuario y qué automatiza el repositorio

Solo el usuario ejecuta Kiro IDE y tiene acceso a la cuenta de AWS (suposición S-8). El repositorio automatiza todo lo demás y deja el hueco de cada aporte del usuario marcado con una plantilla y una prueba que lo exige.

| Evidencia | La produce | El repositorio automatiza | Qué debe aportar el usuario |
|-----------|-----------|---------------------------|-----------------------------|
| Sesión de prueba en Kiro por Skill (FAS-3, R25.4) | Usuario | Plantilla `docs/SESIONES_KIRO.md` con una fila por Skill; `test_kiro_sessions_record.py` falla en la puerta final si falta una fila o un campo | Fecha, versión de Kiro, prompt, forma de activación (automática o `/<skill>`), archivos producidos y captura o transcripción de la salida |
| Sesión T3 con los cinco Skills (R23.4) | Usuario | `experiment/treatment-3/SESSION_RECORD.md` (plantilla), `provenance.json` calculado por `build_provenance.py` comparando archivos con la salida de los scripts | Prompt, versión de Kiro, Skills activados y el árbol de archivos que Kiro produjo (se copia al repositorio) |
| Datos del experimento preliminar (R19.5) | Usuario | `experiment/EXPERIMENT_DESIGN.md` con campos obligatorios; prueba que verifica que no están vacíos | Prompt exacto y fecha (2026-04-16) del experimento que produjo `monolith/serverless_taller/`; la versión de Kiro consta como "versión disponible en abril de 2026; número de versión no registrado" y no se inventa (P-16) |
| Autorización de despliegue (R22.1) | Usuario | `experiment/DEPLOY_AUTHORIZATION.md` ya con los términos de P-6; el Medidor la lee y se niega a desplegar si falta o no coincide | Confirmar la fecha de registro; instalar SAM_CLI (R22.3); tener las credenciales de AWS CLI v2 activas en la cuenta 123677442970 |
| CLI de Serverless para el intento sobre el Baseline (R22.17, D-21) | Usuario | `package_baseline.py` detecta si el CLI falta y lo registra como evidencia; el intento termina en `no aplicable` con ese motivo si el CLI no está o exige cuenta o licencia | Decidir si instala el CLI de Serverless compatible con `frameworkVersion: '3'` (hoy no está instalado) para que el intento se haga |
| Motor de Docker para PostgreSQL_Prueba (R7.9, R20.19) | Usuario | `experiment/REPRODUCIR.md` lista la comprobación como precondición de MET-1; el Medidor y las pruebas con `postgres` ejecutan `docker ps` antes de empezar y, si falla, omiten con motivo explícito y declaran MET-1 `no medido` | Iniciar Docker Desktop antes de medir y comprobar que `docker ps` responde sin error (el CLI de Docker 29.1.3 ya está instalado, pero el motor no estaba corriendo el 2026-12-03 ni el 2026-12-11; V10 del Anexo A de `requirements.md`) |
| Revisión de la Tabla_Equivalencias (R19.8 a R19.14, D-20) | Usuario (investigador) | `experiment/claude_gap_equivalences.json` y su vista `.md`, con una propuesta del agente por fila (campo `revision`) y una prueba estructural | Revisar cada asignación y cambiar el destino o pasarlo a `sin_equivalente` si la coincidencia no le parece clara |
| Decisiones P-1 a P-17 | Usuario | Resueltas; el diseño las aplica sin condicionales (tabla de *Preguntas y decisiones del usuario y su efecto en el diseño*) | Ninguna acción pendiente |

## Cobertura de objetivos del anteproyecto

Esta sección es la rúbrica del diseño. Cada fila es una cláusula del anteproyecto, con el componente que la cumple, los requisitos de `requirements.md` que la fijan y la prueba o evidencia que demostrará el cumplimiento. Los identificadores de cláusula (OG, OE1 a OE4, ALC-T, ALC-X, ALC-S, MET, RES, FAS, PLA, ETI, MAR) son los del Glosario de `requirements.md`. Los identificadores de componente (C01.x a C05.x, E1 a E6, T1 a T6) se definen en *Components and Interfaces*. Los nombres de archivo de prueba son los previstos en la Matriz de trazabilidad de `requirements.md`; viven en `skills/skill-0N-*/scripts/tests/` (pruebas de un Skill), `skills/_test_support/` (pruebas transversales) o `experiment/scripts/tests/` (Medidor).

### Objetivo general y objetivos específicos

| Cláusula | Qué exige el anteproyecto | Componente de diseño | Requisitos | Prueba o evidencia |
|----------|---------------------------|----------------------|------------|--------------------|
| OG-1 (sec. 2.1) | Diseñar, desarrollar y evaluar un conjunto de Agent Skills para Kiro IDE | Cinco Skills (C01 a C05), Medidor (E2 a E5) y puertas de salida por Skill | R24, R25, R23 | `test_skill_format.py` (cuenta exactamente cinco carpetas), `docs/ITERACION_SKILL_0N.md`, `experiment/EVALUATION_REPORT.md` |
| OG-2 | Reducir brechas de la capa de persistencia | C02.1 a C02.4 y C02.6; E2 aplica la revisión inicial de Alembic del Skill 02 como esquema del Entorno_Entregado de T3 y del Entorno_Común | R5, R6, R7, R20.3, R20.6, R20.12 | `test_s02_templates.py`, `test_s02_models.py`, `test_s02_alembic.py`, `test_s02_postgres.py` (PostgreSQL_Prueba); `test_measure_functional_coverage.py` (el esquema de T3 sale de la revisión generada, sin editarla) |
| OG-3 | Reducir brechas de la capa de autenticación | C03.1 (authorizer y revocación) y C03.3 (login público en la fase 0) | R8, R9 | `test_s03_authorizer_handler.py`, `test_s03_templates.py`, `test_s03_cli_and_guide.py` |
| OG-4 | Reducir brechas de la capa de observabilidad | C05.4 ObservabilityBuilder; `Tracing: Active` en C03.2 y C04.2 | R17, R10.1, R10.5, R14.6 | `test_s05_observability.py`, `test_s03_phases.py`, `test_s04_templates.py` |
| OG-5 | Reducir brechas de la capa de operación | C03.5 RollbackBuilder y C05.5 OperationsBuilder | R11, R18 | `test_s03_rollback.py`, `test_s05_operations.py` |
| OG-6 | Migrar monolitos Flask a serverless en AWS | Cadena 01 → 02, 03, 04 → 05 sobre el Monolito_Referencia | R26.5, R29.3 | `test_chain_default_layout.py` (cfn-lint de toda la salida), `test_scope_guardrails.py` |
| OE1-1 (sec. 2.2.1) | Caracterizar empíricamente las brechas con experimentos controlados con Claude y Kiro | E1 Matriz_Brechas y archivo del Baseline en `monolith/serverless_taller/` (Kiro); E1.1 Tabla_Equivalencias con las 18 brechas del Informe_Claude (Claude) | R19.5, R19.6, R19.7, R19.8 a R19.15 | `experiment/EXPERIMENT_DESIGN.md` (prompt, fecha, versión tal como consta, procedencia de las cifras de Claude y aclaración de la fila T1); `experiment/claude_gap_equivalences.json` y `.md` |
| OE1-2 | Clasificar los gaps por capa, causa raíz y severidad | E1 `docs/MATRIZ_BRECHAS.json` (14 brechas de Kiro); E1.1 (18 brechas de Claude, con Capa y causa raíz heredadas o clasificadas y la severidad que declara el Informe_Claude) | R19.1 a R19.4, R19.8 a R19.14 | `skills/_test_support/test_gap_matrix.py` (14 brechas, 3 críticas, suma 36,75); `skills/_test_support/test_claude_gap_equivalences.py` (cada CL una vez, destinos existentes, herencia de Capa y causa raíz) |
| OE2-1 (sec. 2.2.2) | Diseñar la arquitectura y la especificación funcional de cada Skill | `.kiro/specs/skill-0N-*/` (requirements, design, tasks) | R24.4 | Existencia y validación con `validate_spec_format` de los cinco directorios |
| OE2-2 | Definir alcance, instrucciones de dominio, scripts de análisis y plantillas de referencia por Skill | `SKILL.md`, `scripts/` y `templates/` de cada Skill | R24.2, R24.3 | `test_skill_format.py` (secciones del `SKILL.md`), `test_reference_templates.py` (cfn-lint de `templates/`) |
| OE2-3 | Alinear con el estándar abierto Agent Skills | T1 Conformidad agentskills.io | R24.1 | `skills-ref` sobre cada `SKILL.md` y comprobación de `<SKILL_DIR>` |
| OE2-4 | Alinear con steering, hooks y Powers de Kiro | T2 (sección "Relación con Kiro" de cada especificación) | R24.5 | `test_skill_format.py` verifica la sección en cada `design.md` de Skill |
| OE3-1 (sec. 2.2.3) | Construir los Agent Skills especializados | C01 a C05 | R1 a R18 | Puerta de salida de cada Skill (ver cada sección) |
| OE3-2 | Integrar análisis estático de código fuente | C01.1 a C01.5 (AST, sin ejecutar el código analizado) | R1, R4 | `test_s01_manifest_contract.py`, `test_s01_privacy.py` |
| OE3-3 (Lambda) | IaC de Lambda | C03.2 ModuleFunctionBuilder | R10.1, R10.5 | `test_s03_phases.py` (cfn-lint, `AWS::Serverless::Function`, `Tracing: Active`) |
| OE3-3 (Fargate) | IaC de Fargate | C03.4 ComputeTemplateBuilder | R12.1, R12.4, R12.5 | `test_s03_compute_templates.py` con `manifest-three-targets.json` |
| OE3-3 (API Gateway) | IaC de API Gateway | C03.3 PhaseApiBuilder | R10.2 a R10.4 | `test_s03_phases.py` (fases 0 a N, ruta única) |
| OE3-3 (Aurora Serverless) | IaC de Aurora Serverless | C02.4 (`template-rds.yaml` con Transform SAM) | R5.1, R5.2, R28.1 | `test_s02_templates.py` (cfn-lint, `sam validate --lint` si SAM_CLI) |
| OE3-3 (S3) | IaC de S3 | C04.2 UploadTemplates | R14.1 a R14.6 | `test_s04_templates.py` |
| OE3-3 (CloudWatch) | IaC de CloudWatch | C05.4 ObservabilityBuilder | R17.1 a R17.6 | `test_s05_observability.py` |
| OE3-4 | Lógica de recomendación por endpoint (servicio objetivo y patrón de diseño) | C01.2 PatternRecommender y C01.3 ComputeTargetClassifier | R2, R3 | `test_s01_compute_target_fixtures.py`, `test_s01_recommended_pattern.py` |
| OE4-1 (sec. 2.2.4) | Comparar cuantitativamente Kiro sin Skills (baseline) con Kiro con los Skills sobre el mismo monolito | E2, E3, E4 y E5 EvaluationReporter; T3 sobre copia limpia del Monolito_Referencia; MET-1 medida en dos Entornos por tratamiento (Entorno_Entregado y Entorno_Común) y dos Variantes, con el mismo procedimiento para ambos tratamientos | R20 a R23 | `experiment/EVALUATION_REPORT.md` (tabla única con las ocho cifras de MET-1), `experiment/results/*.json` con hash de commit |
| OE4-2 | Usar cobertura funcional, esfuerzo residual y desplegabilidad | E2 (MET-1: ocho cifras, cifra principal, cifra comparable y control), E3 (MET-2), E4 (MET-3) | R20, R21, R22 | `measure_functional_coverage.py`, `measure_residual_effort.py`, `measure_deployability.py` y sus pruebas; `experiment/EXPERIMENT_DESIGN.md` (regla de MET-1 versionada antes de medir, R20.18) |

### Alcance técnico y funcional (sec. 3)

| Cláusula | Qué exige el anteproyecto | Componente de diseño | Requisitos | Prueba o evidencia |
|----------|---------------------------|----------------------|------------|--------------------|
| ALC-T-1 | Skills solo para Kiro IDE, con estándar Agent Skills (`SKILL.md`, scripts Python, plantillas) | T1; estructura `skills/skill-0N-*/{SKILL.md,scripts,templates}` | R24.1 a R24.3 | `test_skill_format.py` ampliada |
| ALC-T-2 | Monolito de referencia con al menos 5 módulos, 20 endpoints y 4 tablas interrelacionadas | `monolith/` (5 módulos, 29 endpoints, 5 modelos) y prueba de mínimos | R29.5 | `test_scope_guardrails.py` |
| ALC-T-3 (Lambda, API Gateway) | Servicios AWS objetivo: Lambda y API Gateway | C03.2, C03.3 | R10 | `test_s03_phases.py` |
| ALC-T-3 (Fargate, App Runner) | Servicios AWS objetivo: Fargate y App Runner | C03.4 | R12 | `test_s03_compute_templates.py` |
| ALC-T-3 (Aurora Serverless v2, RDS Proxy, SSM) | Servicios AWS objetivo de persistencia y configuración | C02.4 | R5 | `test_s02_templates.py` |
| ALC-T-3 (S3) | Servicio AWS objetivo S3 | C04.2 | R14 | `test_s04_templates.py` |
| ALC-T-3 (CloudWatch, X-Ray) | Servicios AWS objetivo de observabilidad | C05.4; `Tracing` en C03.2 y C04.2 | R17, R10.5, R14.6 | `test_s05_observability.py` |
| ALC-T-4 | La generación de IaC se hace con AWS SAM | T5 (política de salida: Transform SAM, parámetros) | R28.1, R28.2 | `test_generated_output_policy.py` |
| ALC-T-5 | Skill de análisis con recomendación de servicio y de patrón | C01.2, C01.3 | R2, R3 | `test_s01_recommended_pattern.py` (6 `capas_simples` y 23 `hexagonal`) |
| ALC-T-6 | Ejecutarse dentro de 192 horas | Plan de `tasks.md` por Skill con puertas de salida y lista de elementos excluidos; ningún componente fuera de cláusula | R25 | `docs/ITERACION_SKILL_0N.md` (cada cambio cita su cláusula, R25.6) |

### Limitaciones y exclusiones (sec. 3)

| Cláusula | Qué exige el anteproyecto | Componente de diseño | Requisitos | Prueba o evidencia |
|----------|---------------------------|----------------------|------------|--------------------|
| ALC-X-1 | Solo monolitos Python (con Flask y SQLAlchemy según ETI) | C01.5 (advertencia de restricción) y T6 | R4.4, R29.2 | `test_s01_privacy.py`, `test_docs_match_outputs.py` |
| ALC-X-2 | Sin proveedores distintos de AWS | T6 (documentación y plantillas solo AWS) | R29.2 | `test_docs_match_outputs.py` |
| ALC-X-3 | Sin refactorización automática de la lógica de negocio | T6 (hash de `app/` antes y después); el IaC de funciones referencia el código del desarrollador por parámetros | R29.3, R17.2, R10.1 | `test_scope_guardrails.py` |
| ALC-X-4 | Sin migración de datos en producción | C02.3 (generación sin base de datos ni cadena de conexión), C05.5 (script de datos solo de desarrollo, con confirmación) | R7.4, R18.3, R18.5 | `test_s02_alembic.py`, `test_s05_operations.py` |
| ALC-X-5 | La función de los Skills es generar infraestructura, plantillas y recomendaciones; el desarrollador ejecuta | T6 (red bloqueada, sin CLI de AWS en la generación) | R29.4, R18.5 | `test_scope_guardrails.py` |
| ALC-X-6 | Evaluación en entorno controlado, no en producción | E4 con Autorización_Despliegue, cuenta 123677442970, us-east-1, tope de 10 USD y limpieza el mismo día | R22.1, R22.5 a R22.9 | `experiment/DEPLOY_AUTHORIZATION.md`, `test_measure_deployability.py` (AWS simulado) |
| ALC-S-1 | Se asume acceso a una cuenta de AWS para validar la desplegabilidad | E4 | R22 | `experiment/results/deployability.json` o declaración "no medida" |
| ALC-S-2 | Se asume que Kiro mantiene compatibilidad con Agent Skills | T1 y E6 (registro de la versión de Kiro) | R24.1, R25.4 | `docs/SESIONES_KIRO.md` |
| ALC-S-3 | Se asume el monolito de referencia construido de antemano | `monolith/` fijado por hash | R1.1, R20.5 | `test_s01_manifest_contract.py`, hash en cada resultado del Medidor |

### Métricas de la sec. 6.5

| Cláusula | Qué exige el anteproyecto | Componente de diseño | Requisitos | Prueba o evidencia |
|----------|---------------------------|----------------------|------------|--------------------|
| MET-1 | Cobertura funcional superior a 85 %: endpoints con función Lambda o contenedor Fargate con código funcional (handler completo, validación de entrada, acceso a BD, respuesta HTTP) sobre el total | E2 FunctionalCoverageMeter: verificación estática (AST) y dinámica (handler contra PostgreSQL_Prueba), con el mismo procedimiento para ambos tratamientos, en dos Entornos (Entorno_Entregado y Entorno_Común) y dos Variantes: ocho cifras. Cifra principal: T3 en el Entorno_Entregado con `with_declared_corrections`, contra el umbral de 25 de 29 (D-19) | R20 (R20.1 a R20.19), R6, R7, R23.9 a R23.13 | `experiment/results/functional-coverage-baseline.json` y `-t3.json` (cada uno con cuatro ejecuciones: dos Entornos por dos Variantes) y `functional-coverage-summary.json` (las ocho cifras con su rol); `test_measure_functional_coverage.py` (ocho cifras, cifra principal solo sobre T3, Baseline entregado parte de una base sin tablas); prueba AST de que el Baseline no crea tablas (R20.14); regla fijada en `experiment/EXPERIMENT_DESIGN.md` en un commit anterior a la medición (R20.18); si el motor de Docker no está en ejecución, "no medido" |
| MET-2 | Reducción del esfuerzo residual de al menos 60 % frente al baseline, con la rúbrica de la Fase 1 | E3 ResidualEffortMeter y `experiment/rubric.json`; umbral de 14,7 días-persona sobre la Cifra_Principal | R21, R16 | `experiment/results/residual-effort.json`; `test_measure_residual_effort.py` (propiedades); hash de la rúbrica anterior al cálculo de T3 |
| MET-3 | Desplegabilidad superior a 80 %: recursos del template SAM que se despliegan con `sam deploy` al primer intento | E4 DeployabilityMeter con autorización, simulacro, tope de costo y limpieza; intento de medir también el Baseline: empaquetado con `serverless package` (o equivalente) sobre una copia y despliegue con `sam deploy` con el mismo procedimiento que T3, o `no aplicable` con motivo y evidencia (D-21) | R22 (R22.17 a R22.21) | `experiment/results/deployability.json` (con el bloque `baseline`); `test_measure_deployability.py` y `test_package_baseline.py`; si falta autorización o SAM_CLI, "no medida"; si el intento sobre el Baseline no es factible, `no aplicable` y nunca 0 % |
| MET-4 (tabulación) | Tabular los valores del baseline y de T3 y calcular la mejora relativa; determinar si se alcanzan los umbrales | E5 EvaluationReporter (tabla única con las ocho cifras de MET-1; mejora relativa no definida si la cifra comparable es 0; MET-3 del Baseline medido o `no aplicable`) | R23.1, R23.2, R23.8 a R23.15 | `experiment/EVALUATION_REPORT.md` (cada valor marcado `medido`, `estimado` o `no medido`, y `no aplicable` solo para MET-3 del Baseline) |

### Descripción de los cinco Skills (ficha resumen, punto 16), fases (sec. 6.4), planteamiento (sec. 1.1), ética (sec. 5) y marco teórico (sec. 4.1)

| Cláusula | Qué exige el anteproyecto | Componente de diseño | Requisitos | Prueba o evidencia |
|----------|---------------------------|----------------------|------------|--------------------|
| RES-1 | Skill 1: analizador de monolitos con manifiesto y servicio objetivo por endpoint | C01 | R1 a R4 | Puerta de salida del Skill 01 |
| RES-2 | Skill 2: migrador de persistencia (infraestructura de base de datos y adaptación de modelos ORM) | C02 | R5 a R7 | Puerta de salida del Skill 02 |
| RES-3 | Skill 3: orquestador de coexistencia Strangler Fig | C03 | R8 a R12 | Puerta de salida del Skill 03 |
| RES-4 | Skill 4: migrador de uploads con evaluación de estrategias de almacenamiento | C04 | R13, R14 | Puerta de salida del Skill 04 |
| RES-5 | Skill 5: validador post-generación que verifica la completitud | C05.1 a C05.3 (más C05.4 y C05.5 por la decisión P-1 a) | R15, R16 | Puerta de salida del Skill 05 |
| RES-6 | Skills publicados como código abierto, instalables desde el repositorio de GitHub | T3 (README con dos vías de instalación) | R24.7 | `test_skill_format.py` (cadena 01 a 05 desde `.kiro/skills/`) |
| FAS-1 | Formalizar el experimento preliminar (con Claude y Kiro) y producir la Matriz de Brechas; el baseline cuantitativo incluye la tasa de desplegabilidad | E1, E1.1 y E4 (intento sobre el Baseline, D-21) | R19, R22.17 a R22.21 | `docs/MATRIZ_BRECHAS.json`; `experiment/claude_gap_equivalences.json`; `experiment/results/deployability.json` (bloque `baseline`) |
| FAS-2 | Especificaciones funcionales de los cinco Skills | `.kiro/specs/skill-0N-*/` | R24.4 | Directorios validados |
| FAS-3 | Construcción iterativa en el orden (a) a (e), con una sesión de prueba en Kiro por iteración | Puertas de salida por Skill y E6 SessionRecorder (registro aportado por el usuario) | R25.1, R25.4 | `docs/SESIONES_KIRO.md` |
| FAS-4 | Experimento comparativo e Informe de Evaluación | E2 a E6 | R20 a R23 | `experiment/EVALUATION_REPORT.md`, `experiment/treatment-3/SESSION_RECORD.md` |
| PLA-1 | Cuatro capas con brechas: persistencia, autenticación y coexistencia, observabilidad, operación | C02, C03, C05.4, C03.5 y C05.5 | R5 a R11, R17, R18 | Filas OG-2 a OG-5 |
| PLA-2 | Cuatro causas raíz (contexto del entorno, decisiones con tradeoffs, cambio de contrato, ausencia de IaC y operaciones) | E1 (clasificación); C04.1 (tradeoffs de almacenamiento); C04.3 (cambio de contrato); C02.4 (contexto de VPC por parámetros) | R19.2, R13, R14.7 | `test_gap_matrix.py`, `test_s04_strategy_evaluation.py` |
| ETI-1 | Privacidad por diseño: análisis estático local, sin transmitir código | C01.5 y T6 | R4.1 a R4.3, R29.4 | `test_s01_privacy.py`, `test_scope_guardrails.py` |
| ETI-2 | Documentar restricciones de compatibilidad (sesgo de cobertura tecnológica) | T6 y C01.5 | R29.2, R4.4 | `test_docs_match_outputs.py` |
| ETI-3 | Plantillas SAM con parámetros y advertencia de dependencia de servicios propietarios | T5 | R28.2, R28.5 | `test_generated_output_policy.py` |
| ETI-4 | Advertencia de revisión profesional y mínimo privilegio (IAM, S3 público, endpoints sin autenticación, costos) | T5; C04.2 (bucket privado, authorizer en `/upload-url`); C03.1; E4 (estimación de costo) | R28.3, R28.4, R14.1 a R14.4, R22.7 | `test_generated_output_policy.py`, `test_s04_templates.py` |
| MAR-1 | Strangler Fig con API Gateway como capa de intercepción | C03.3 (fases 0 a N) | R10.2 a R10.4 | `test_s03_phases.py` |
| MAR-2 | Arquitectura hexagonal o capas simples según la complejidad | C01.2 | R3 | `test_s01_recommended_pattern.py` |
| MAR-3 | Criterios de elección del servicio objetivo (duración, patrón de invocación, estado, tolerancia al cold start) | C01.3 (reglas registradas por endpoint) | R2.4, R2.7 | `test_s01_compute_target_fixtures.py` |

**Cobertura.** Ninguna cláusula de los objetivos, del alcance ni de las métricas queda sin fila. Las cláusulas que el anteproyecto no contiene (por ejemplo, sustituir `datetime.utcnow()` o elegir una licencia) quedan fuera, conforme a la lista "Elementos considerados y excluidos" de `requirements.md`.

## Riesgos para el cumplimiento de objetivos

Esta sección nombra lo que podría dejar un objetivo sin cumplir, con la mitigación de diseño y, sobre todo, la forma en que el informe lo declara si el umbral no se alcanza. El diseño no ajusta la definición de una métrica después de ver el resultado, no excluye handlers o brechas incómodas sin regla previa, y no reemplaza una medición por una estimación sin decirlo. Cuando el repositorio no puede, por sí solo, demostrar una cláusula (porque depende de que el usuario ejecute Kiro o autorice un despliegue), esta sección lo dice en vez de darlo por hecho.

### OG y OE3 — Que una capa quede sin reducir brechas de verdad

| Riesgo | Por qué puede pasar | Mitigación de diseño | Si ocurre, cómo se informa |
|--------|----------------------|------------------------|------------------------------|
| El Skill 02 genera plantillas y modelos, pero `cfn-lint` encuentra errores reales en Aurora o RDS Proxy (sintaxis válida no implica plantilla desplegable). | Las plantillas actuales no declaran `Transform` y usan recursos con propiedades estrictas (`AWS::RDS::DBProxy`, `AWS::RDS::DBCluster`) que cfn-lint valida con detalle. | `test_s02_templates.py` corre cfn-lint real (no una búsqueda de texto) antes de cerrar la puerta del Skill 02; ningún hallazgo de nivel Error pasa. | La puerta de salida del Skill 02 no se declara superada; `docs/ITERACION_SKILL_02.md` registra el hallazgo y la corrección antes de avanzar al Skill 03. |
| El rol de ejecución de alguna plantilla termina con `Resource: '*'` en una acción que sí admite ARN concreto (regresión al corregir H-7). | El código actual ya tiene ese patrón en la guía del Skill 02; es fácil reintroducirlo al escribir una plantilla nueva (SSM, Fargate, App Runner). | `test_generated_output_policy.py` (T5) recorre toda la salida de la cadena 01 a 05 y falla si un `Resource: '*'` no está en la lista versionada de excepciones. | El informe no declara cumplido R28.3; la prueba señala el archivo y el recurso exactos. |
| GAP-03 (revocación) o GAP-14 (idempotencia) se marcan `cerrada` aunque dependan de una decisión humana que el Skill no toma. | Es tentador declarar cerrada una brecha cuando el artefacto (tabla DynamoDB, numeración `OT-` con UUID) ya existe, sin notar que la decisión de fondo (fail-open/closed, reintentos) sigue sin resolver. | `gap-matrix.json` fija `max_status: parcial` para GAP-03 y GAP-14 (R16.7); `GapTracker` no puede asignar `cerrada` aunque el inventario de recursos lo sugiera; `test_s05_gap_tracking.py` lo prueba con mutación. | `gap-coverage.json` y el informe muestran `parcial` para esas dos brechas sin excepción, con la evidencia de por qué no suben más. |

### OE1 — Caracterización empírica incompleta

| Riesgo | Por qué puede pasar | Mitigación de diseño | Si ocurre, cómo se informa |
|--------|----------------------|------------------------|------------------------------|
| Las cifras de Claude del anteproyecto (aproximadamente 18 %, 4 de 29 y 78 gaps) se apoyan en un informe que no está en el repositorio, y el experimento con Claude no se va a re-ejecutar (S-6). | El Informe_Claude (2026-04-16) se conserva fuera del repositorio por decisión del usuario (P-16): el repositorio solo guarda la documentación de los Skills y lo necesario para evaluarlos. `experiment/treatment-1/` está vacío. | El diseño no simula ni re-crea esa evidencia. Registra la procedencia de cada cifra (informe, fecha y modelo declarado por el usuario) sin modificar las del anteproyecto (R19.6) y añade la Tabla_Equivalencias (E1.1, D-20), que relaciona las 18 brechas del informe con las 14 de la Matriz_Brechas para que OE1 cubra los experimentos con Claude y con Kiro. | `EXPERIMENT_DESIGN.md` y el informe final citan las cifras de Claude tal como están en el anteproyecto y declaran su procedencia y que el informe original queda fuera del repositorio; el modelo (Claude Sonnet 4.6) consta como dato declarado por el usuario sin confirmación en archivo. Cada fila de la Tabla_Equivalencias lleva la marca "propuesta del agente, pendiente de revisión del investigador". Riesgo residual: la caracterización con Claude se apoya en un documento que el jurado solo puede verificar si el usuario lo aporta. |
| Los identificadores de brecha quedan contradictorios entre `GAP_ANALYSIS.md`, el Analizador y el Validador (H-9) si P-7 no se confirma a tiempo. | `AP-session-flask` usa hoy GAP-06 (que en la fuente es VPC y cold start) y el Validador usa GAP-01 para "connection pooling" (que en la fuente es routing manual). | Se aplica la decisión P-7 (canónica: `GAP_ANALYSIS.md`, confirmada por el usuario) y `test_gap_matrix.py` compara cada `gap_ids` del Analizador contra `anti_pattern_links` de la matriz. | Una prueba falla si algún identificador de brecha de un Skill, de su documentación o del Medidor no existe en la matriz o contradice su descripción (R19.3); la matriz conserva las 14 brechas del anteproyecto. |
| Una asignación de la Tabla_Equivalencias parece forzada: una brecha de Claude y una de Kiro tratan el mismo tema desde ángulos distintos, y la Capa y la causa raíz se heredarían de una equivalencia dudosa. | Los dos informes usan vocabularios distintos: CL-03 habla de binary media types y GAP-02 de cambio de contrato de API; CL-12 de un script de migración de SQLite a PostgreSQL y GAP-05 de migraciones sin el CLI de Flask. | R19.10: solo se asigna equivalencia cuando la descripción coincide con claridad y, ante duda, `sin_equivalente`; cada fila lleva su justificación y la marca `revision`; la prueba estructural verifica que la Capa y la causa raíz de las filas con equivalencia son las de su destino (D-20). | El investigador revisa las 18 filas. Si cambia un destino, edita el JSON, regenera la vista `.md` y la prueba vuelve a pasar; ninguna cifra del anteproyecto ni la Rúbrica de MET-2 dependen de la tabla. |

### MET-1 — La cobertura funcional de T3 podría no superar 85 % y la comparación con el Baseline podría no discriminar

| Riesgo | Por qué puede pasar | Mitigación de diseño | Si ocurre, cómo se informa |
|--------|----------------------|------------------------|------------------------------|
| Los cinco handlers de T3 son los del Baseline (ALC-X prohíbe refactorizar la lógica de negocio); si ese código no pasa contra PostgreSQL real, ningún Skill lo corrige para que pase. | `shared/db.py` del Baseline no compila tal como está (H-1); las consultas de reportes usan `func.strftime`, que no existe en PostgreSQL, y el Skill 02 solo informa el reemplazo, no reescribe el código (ALC-X-3). | E2 mide dos Variantes (`as_delivered` y `with_declared_corrections`, D-11) en dos Entornos (Entorno_Entregado y Entorno_Común, D-19) y publica las ocho cifras. Evalúa el umbral solo sobre la cifra principal (T3, Entorno_Entregado, `with_declared_corrections`) y declara siempre las otras siete al lado. El Skill 05 genera pruebas de handler que hacen visible el fallo antes de medir (R18.1). | Si ni con la corrección mínima se llegan a 25 de 29, el informe dice "N de 29 (X %), bajo el umbral de 85 %" sin matizarlo, y la tabla de procedencia (E6) muestra cuántos endpoints son `baseline_reused` sin acceso a BD corregido. |
| El Baseline en el Entorno_Entregado da cerca de 0, y la cifra de T3 en ese mismo Entorno depende de que los handlers del Baseline coincidan con el esquema que generó el Skill 02 (nombres de columna y tipos). | El Baseline no entregó ninguna tabla (R20.13, V11): casi todo endpoint con acceso a base de datos falla en su Entorno_Entregado con un error de relación inexistente, de modo que esa cifra mide la infraestructura que no entregó (GAP-05, GAP-07) y no la calidad de sus handlers. A la vez, los handlers de T3 son los del Baseline y usan los modelos de `shared/models.py`, mientras que la revisión de Alembic del Skill 02 se genera a partir de los modelos del monolito; cualquier diferencia de columna o de tipo entre ambos hace fallar un endpoint de T3. Al revisar el código para esta actualización, las definiciones de columna coinciden salvo `archivo_adjunto` (`String(500)` en el Baseline y `String(300)` en el monolito, H-14), de modo que el riesgo existe pero hoy es acotado. | D-19: el Entorno_Común separa las dos causas. Un endpoint que falla por una diferencia entre el modelo del handler y el esquema generado cuenta como no funcional y no se ajusta ni el esquema ni el handler más allá de las correcciones declaradas antes de medir (R20.15). El arnés registra el error de PostgreSQL y un diagnóstico `schema_diff` por ejecución, que solo documenta y no corrige. Si el ensayo previo revela un defecto real del generador del Skill 02, se corrige en el Skill y se anota en `docs/ITERACION_SKILL_02.md` antes de fijar la regla; después de conocer el resultado, el esquema no se regenera para mejorar la cifra. La prueba AST de R20.14 fija que el Baseline no crea tablas. | El informe publica las ocho cifras y explica qué mide cada Entorno (R23.9, R23.10). Si T3 queda bajo el umbral porque los modelos del Baseline no coinciden con el esquema, lo declara tal cual, con la lista de diferencias del diagnóstico. Si la cifra comparable del Baseline es 0, expresa la mejora como diferencia absoluta en endpoints y en puntos porcentuales y declara la mejora relativa como no definida (R23.13); no la sustituye por un cociente ni por un valor arbitrario. |
| En el Entorno_Común el Baseline y T3 dan la misma cifra. | Los cinco handlers de T3 son los del Baseline y ambos tratamientos reciben el mismo esquema y los mismos datos, de modo que con la misma Variante las dos cifras coinciden salvo diferencias de código que un Skill o la sesión de Kiro hayan aportado. Ocurre por construcción y no es un defecto de la medición (R23.11). | El Entorno_Común existe para mostrarlo: aísla la calidad del código de los handlers de la contribución de la infraestructura (D-19). Sus cuatro cifras se publican siempre, aunque coincidan, y no se omiten ni se reordenan. | El informe lo declara de forma expresa y atribuye la diferencia entre ambos tratamientos en el Entorno_Entregado a la infraestructura de base de datos (la revisión de Alembic del Skill 02 frente a la ausencia de esquema en el Baseline) y no al código de los handlers (R23.12). No presenta la cifra principal de MET-1 como mejora del código de los handlers. |
| La elección de la cifra principal parece hecha a conveniencia, después de ver cuál de las ocho luce mejor. | Con ocho cifras posibles, escoger la favorable a posteriori sería tentador y restaría credibilidad ante el jurado. | La regla (Entornos, Variantes, cifra principal, cifra comparable y control) se registra en `experiment/EXPERIMENT_DESIGN.md` en un commit anterior a la medición y una prueba compara el hash de ese commit, guardado en los resultados, con el historial de git y verifica que la sección no cambió después (R20.18), igual que la Rúbrica de MET-2. | Si la regla llegara a cambiar después del commit, la prueba falla y el informe no declara medida la Métrica 1. Las ocho cifras se publican siempre en una sola tabla, sin omitir la menos favorable (R23.9). |
| PostgreSQL_Prueba no está disponible en la máquina donde se mide: el CLI de Docker está instalado (versión 29.1.3) pero el motor no está en ejecución, o no hay un servicio PostgreSQL de CI. | `docker ps` falló el 2026-12-03 y el 2026-12-11 con "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine" (V10): Docker Desktop no estaba iniciado. Sin el motor activo no se puede crear el contenedor desechable. | Precondición documentada: iniciar Docker Desktop y comprobar que `docker ps` responde sin error (R20.19, `experiment/REPRODUCIR.md`). El fixture ejecuta `docker ps` antes de medir y distingue tres causas: CLI ausente, motor no iniciado y servicio de CI disponible. `test_s02_postgres.py`, `test_s02_alembic.py` (parte dinámica) y E2 comparten el mismo mecanismo de omisión con motivo explícito (R7.9); CI declara un servicio PostgreSQL fijo para que esa ejecución nunca dependa de Docker local. | MET-1 se informa `no medido` para los dos tratamientos, los dos Entornos y las dos Variantes, no `estimado` ni `0 %`; el informe lista "iniciar el motor de Docker o disponer de un servicio PostgreSQL con la imagen fijada" como lo que falta para medirla (R20.9, R23.2) y no declara cumplido el umbral. |
| La prueba de equivalencia de `strftime` (R6.7) destapa que la traducción `%W` (semana de SQLite) frente a `WW`/`IW` de PostgreSQL no coincide en los bordes de año. | SQLite numera las semanas desde el primer lunes del año; PostgreSQL con `to_char(..., 'WW')` numera bloques de 7 días desde el 1 de enero, e `IW` usa semanas ISO desde el lunes de la semana que contiene el primer jueves. Ninguna de las dos coincide con SQLite en general. | D-12 no usa `WW` ni `IW`: calcula explícitamente la misma regla que SQLite (`(doy - 1 + 7 - ((dow + 6) % 7)) / 7`) y R6.7 la prueba con fechas de enero de años con distinto día de inicio, además de una prueba de contraste que confirma que la sustitución ingenua falla para esos mismos datos. | Si a pesar de D-12 la prueba sigue fallando para algún caso, no se relaja la aserción ni se reduce el conjunto de fechas de prueba: se declara el defecto en `docs/ITERACION_SKILL_02.md`, se corrige la expresión y la puerta del Skill 02 no se da por superada hasta que la prueba pase con el conjunto completo de fechas. |

### MET-2 — El esfuerzo residual podría no bajar 60 %

| Riesgo | Por qué puede pasar | Mitigación de diseño | Si ocurre, cómo se informa |
|--------|----------------------|------------------------|------------------------------|
| Varias brechas que los Skills solo "detectan, recomiendan o documentan" (GAP-01, GAP-02, GAP-06, GAP-07, GAP-08, GAP-12) quedan en `parcial` por diseño (R16: la propia definición de `parcial` de R21.2 las limita), y su peso al 50 % puede no ser suficiente para llegar a 14,7 días-persona. | La rúbrica es fija (36,75 días-persona) y ninguna brecha con alcance excluido por ALC-X (migrar datos, reescribir consultas, generar Redis) puede llegar a `cerrada` sin violar "ni más, ni menos". | El diseño no infla artificialmente el número de brechas `cerrada`: D-8 exige que una `cerrada` tenga prueba verde y no dependa de código reutilizado del baseline. La estimación de diseño de la sección de evaluación (Cifra_Principal 12,125, 67,0 % de reducción) tiene un margen de 2,575 días-persona sobre el umbral, pero es una hipótesis, no el resultado. | Si al calcular con los estados reales de T3 el umbral no se alcanza sobre la Cifra_Principal, el informe lo declara sin matizarlo (R21.6) y muestra igualmente las dos Cotas; nunca se declara cumplido el umbral mirando solo la Cota optimista. |
| GAP-03 depende de código reutilizado del Baseline (`revocar_token()` escribe `jti`/`expira_en` mientras la tabla generada exige `token_jti`/`expires_at`), y R21.10 impide contarla como `cerrada` aunque el artefacto exista. | El contrato de escritura que el Skill 03 documenta no coincide con el código del monolito, que ningún Skill puede tocar (ALC-X-3). | `measure_residual_effort.py` aplica la regla de D-8/R21.10 de forma automática, citando la prueba que documenta la discrepancia. | GAP-03 queda en `parcial` con la cita de `test_s03_authorizer_handler.py` como evidencia del desacople; no se presenta como cerrada en ningún informe. |

### MET-3 — La desplegabilidad podría no superar 80 % al primer intento

| Riesgo | Por qué puede pasar | Mitigación de diseño | Si ocurre, cómo se informa |
|--------|----------------------|------------------------|------------------------------|
| Sin `Autorización_Despliegue` vigente registrada, o sin SAM_CLI instalado, la medición no puede empezar. | A la fecha de verificación de `requirements.md`, SAM_CLI no estaba instalado en el equipo del usuario; la autorización debe registrarse antes de medir (R22.1, R22.2). | `experiment/REPRODUCIR.md` documenta la instalación de SAM_CLI como precondición explícita (R22.3); el Medidor comprueba `sam --version` antes de cualquier llamada a AWS. | MET-3 se informa "no medida" (no `estimada` a partir de cfn-lint ni de `sam validate`), con el requisito que falta nombrado (R22.4, R23.2). |
| Un recurso falla por causa externa a la plantilla (cuota de NAT Gateway, colisión de nombre de bucket, límite de VPCs por región) y no por un defecto del Skill. | Las cuentas de AWS tienen cuotas por defecto que un despliegue de prueba puede agotar sin que la plantilla tenga ningún error. | R22.13 separa esas fallas, las anota con su causa y calcula la tasa con y sin exclusión, como sensibilidad declarada, no como forma de inflar el resultado. | El informe presenta ambas cifras una junto a la otra; el umbral de 80 % se evalúa sobre la tasa que incluye las fallas externas, salvo que el informe declare expresamente por qué usa la variante que las excluye. |
| Las plantillas de Fargate o App Runner no se despliegan por falta de una imagen de contenedor parametrizada (el Monolito_Referencia no las genera, porque sus 29 endpoints son `lambda`). | `ComputeTargetClassifier` no asigna Fargate ni App Runner a ningún endpoint del Monolito_Referencia (R2.6); el denominador de MET-3 para la referencia no incluye esas plantillas. | R22.14 y R22.15 excluyen del denominador las plantillas sin imagen parametrizada y lo declaran de forma explícita, con la tasa calculada con y sin esa exclusión. | El informe declara la exclusión; no se cuenta como "no desplegado" lo que nunca debía desplegarse para este monolito. |
| El Baseline produce `serverless.yml` del Serverless Framework y no una Plantilla_SAM, de modo que `sam deploy` no se puede ejecutar directamente sobre él, y el intento de medir MET-3 del Baseline (D-21) podría no ser factible. | `serverless package` necesita el CLI de Serverless (hoy no instalado en el equipo del usuario), el plugin `serverless-python-requirements`, Docker para `dockerizePip` y credenciales con los cuatro parámetros SSM que resuelve `serverless.yml` (H-15); el CLI puede exigir una cuenta o una licencia. Además, la plantilla empaquetada referencia artefactos que `serverless deploy` sube a un bucket de despliegue, paso que `sam deploy` no hace solo, de modo que el primer intento podría fallar por el formato y no por la calidad de la salida de Kiro (no verificado). | D-21: el Medidor intenta empaquetar una copia de trabajo sin modificar los archivos del Baseline (comparación de hashes), con un tiempo acotado de 4 horas de trabajo (R22.19), y despliega con el mismo procedimiento, el mismo tope de 10 USD compartido con T3 y la misma limpieza del mismo día. El informe declara el procedimiento de empaquetado usado. | Si el intento no es factible, el informe declara MET-3 del Baseline `no aplicable` con el motivo exacto y la evidencia (comando, salida y fecha), nunca 0 % (R22.20, R23.14). Si se completa y la tasa del Baseline es baja, la declara `medido` junto con la nota de que el Baseline produce `serverless.yml` y de cómo se empaquetó. El umbral de 80 % se aplica solo al escenario con Skills (R22.21). |

### FAS-3 y R25.4 — Falta de evidencia que solo el usuario puede producir

| Riesgo | Por qué puede pasar | Mitigación de diseño | Si ocurre, cómo se informa |
|--------|----------------------|------------------------|------------------------------|
| Falta la sesión real de Kiro para T3, o el registro de sesiones por Skill, porque solo el usuario ejecuta Kiro IDE (S-8) y el repositorio no puede generar esa evidencia por su cuenta. | El diseño y la construcción de los Skills pueden completarse sin abrir Kiro; la evidencia de activación y de calidad del output en una sesión real depende de que el usuario la ejecute y la documente. | `docs/SESIONES_KIRO.md` y `experiment/treatment-3/SESSION_RECORD.md` son plantillas con campos obligatorios; `test_kiro_sessions_record.py` falla si falta una fila o un campo, de modo que la ausencia es visible y no silenciosa. | Mientras falte, la puerta de salida de ese Skill marca la evidencia del usuario como pendiente (no bloquea el paso al Skill siguiente, pero sí el cierre del trabajo); el informe de evaluación no declara T3 "con sesión real de Kiro" sin el registro, y FAS-3 no puede declararse cumplido en la defensa sin esa evidencia. |

### Riesgo transversal de todas las métricas

Ningún medidor (E2, E3, E4) ajusta su definición, su rúbrica o su conjunto de casos después de ver el resultado de T3: las reglas de E3 quedan versionadas antes del cálculo (R21.9), la de E2 (Entornos, Variantes, cifra principal, cifra comparable y control) se registra en `EXPERIMENT_DESIGN.md` en un commit anterior a la medición (R20.18) y las de E4 se fijan junto a ellas. Un resultado por debajo del umbral se declara como tal en `EVALUATION_REPORT.md`, con la etiqueta `medido`, el valor exacto y el umbral al lado; el diseño no sustituye una medición desfavorable por una estimación más favorable, ni oculta una variante, un Entorno o una cifra (`as_delivered`, Entorno_Común, Baseline en 0, Cota conservadora, tasa con fallas externas incluidas) que muestre un número peor.

## Architecture

### Vista general

El manifiesto de migración es el único contrato entre los Skills. El Skill 01 lo produce a partir del código del monolito; los Skills 02, 03 y 04 lo leen y generan archivos; el Skill 05 lee el manifiesto y esos archivos, genera la observabilidad y la operación, y valida el conjunto. El Medidor vive fuera de los Skills (en `experiment/`) y es el único componente que puede tocar PostgreSQL de prueba y, con autorización, AWS.

```mermaid
flowchart LR
    MONO[monolith/ Flask] -->|AST, sin ejecutar| S01[Skill 01 Analizador]
    S01 -->|migration-manifest.json| S02[Skill 02 Persistencia]
    S01 --> S03[Skill 03 Strangler Fig]
    S01 --> S04[Skill 04 Uploads]
    S01 --> S05[Skill 05 Validador]
    S02 -->|template-vpc, template-rds, template-ssm, db-layer, alembic| OUT[(serverless-output/)]
    S03 -->|template-api-gateway, fases, rollback, authorizer, compute| OUT
    S04 -->|template-s3, template-presigned-lambda, evaluacion| OUT
    OUT --> S05
    S05 -->|observabilidad, operaciones, validation-report, gap-coverage.json| OUT
    OUT --> MED[Medidor experiment/]
    PG[(PostgreSQL_Prueba Docker)] --> MED
    AWS[(AWS 123677442970 us-east-1, con autorizacion)] -.->|solo MET-3| MED
    MED --> REP[EVALUATION_REPORT.md y results/*.json]
    USR[Usuario: sesiones Kiro, autorizacion, respuestas P-n] -.-> REP
```

### Contrato del manifiesto: qué lee cada Skill

| Campo del manifiesto | Skill 01 | Skill 02 | Skill 03 | Skill 04 | Skill 05 | Medidor |
|----------------------|:--------:|:--------:|:--------:|:--------:|:--------:|:-------:|
| `metadata.total_endpoints`, `summary.*` | escribe | | lee | | lee | lee (E2, E4) |
| `modules[].name`, `url_prefix` | escribe | | lee | | lee | lee |
| `modules[].endpoints[].id`, `method`, `path` | escribe | | lee | lee | lee | lee (E2) |
| `endpoints[].auth_required`, `admin_required` | escribe | | lee (autorización por ruta) | | lee (R16.1) | lee |
| `endpoints[].compute_target` y `compute_target_rule` (nuevo) | escribe | | lee (Lambda, Fargate, App Runner) | | lee | |
| `endpoints[].recommended_pattern` (nuevo) | escribe | | | | lee (informe) | |
| `endpoints[].migration_complexity` | escribe | | | | | |
| `endpoints[].requires_architectural_transformation` | escribe | | lee (destino) | lee | lee (R16.2) | lee |
| `endpoints[].anti_patterns[].gap_ids` | escribe | | | lee | lee (R16.1) | |
| `migration_sequence[]` | escribe | | lee (fases 0 a N) | | lee | |
| `services[]`, `lambda_layers[]` | escribe | | | | | |

El Skill 02 lee además los modelos SQLAlchemy y las consultas del monolito directamente (ruta `--monolith`), no el manifiesto, porque el manifiesto no describe columnas. Ningún Skill lee archivos generados por otro, con una excepción declarada: el Skill 05 lee `serverless-output/` porque ese es su propósito (RES-5).

### Disposición de la salida (conserva la actual y añade las carpetas nuevas)

```
serverless-output/
├── persistence/                 Skill 02
│   ├── template-vpc.yaml            (Transform SAM, nuevo)
│   ├── template-rds.yaml            (Transform SAM, nuevo)
│   ├── template-ssm.yaml            (nuevo: parámetros SSM, R5.1)
│   ├── db-layer/models/*.py         (nuevo: modelos adaptados, R6.1)
│   ├── alembic/                     (nuevo: alembic.ini, env.py, versions/0001_initial.py, R7.1)
│   ├── sql-portability-report.json  (nuevo: funciones SQLite y reemplazos, R6.4)
│   └── DEPLOYMENT_GUIDE.md
├── strangler/                   Skill 03
│   ├── template-api-gateway.yaml    (= fase 0, nombre conservado)
│   ├── template-authorizer.yaml
│   ├── authorizer/                  (lambda_function.py, requirements.txt)
│   ├── phases/template-api-phase-<k>.yaml          (nuevo, k = 1..N)
│   ├── rollback/template-api-phase-<k>-without-<modulo>.yaml   (nuevo, R11)
│   ├── compute/template-fargate.yaml, template-app-runner.yaml (nuevo, solo si el manifiesto los requiere)
│   ├── routing-rules.json           (ampliado, R10.3)
│   └── DEPLOYMENT_GUIDE.md
├── uploads/                     Skill 04
│   ├── template-s3.yaml, template-presigned-lambda.yaml, presigned-function/
│   ├── STORAGE_STRATEGY_EVALUATION.md   (nuevo, R13)
│   └── MIGRATION_GUIDE.md, DEPLOYMENT_GUIDE.md
├── observability/               Skill 05, con --generate observability (nuevo)
│   └── template-observability.yaml
├── operations/                  Skill 05, con --generate operations (nuevo)
│   ├── events/*.json, tests/test_handlers_*.py, seed_dev_data.py, env.json, LOCAL_DEV.md
└── validation/                  Skill 05
    ├── validation-report.json, validation-report.md, deployment-checklist.md
    └── gap-coverage.json            (nuevo, R16.6)
```

### Flujo de ejecución de la cadena

```mermaid
sequenceDiagram
    participant U as Desarrollador en Kiro
    participant K as Agente Kiro
    participant S1 as Skill 01
    participant S234 as Skills 02, 03 y 04
    participant S5 as Skill 05
    U->>K: "migrar este monolito a serverless"
    K->>S1: analyze_monolith.py --path monolith
    S1-->>K: migration-manifest.json y tabla de patrones por módulo
    K->>S234: generate_persistence.py, generate_strangler.py, generate_uploads.py
    S234-->>K: plantillas, modelos, Alembic, fases, evaluación de almacenamiento
    K->>S5: validate_infrastructure.py --generate all y validación
    S5-->>K: observabilidad, operaciones, validation-report.json y gap-coverage.json
    K-->>U: resumen, advertencia de revisión profesional y pasos de despliegue de las guías
    Note over U: El desarrollador revisa y despliega; los Skills no despliegan
```

### Flujo de la evaluación (OE4)

```mermaid
flowchart TD
    subgraph T3[Tratamiento T3: copia limpia del Monolito_Referencia]
        K3[Sesion real de Kiro con los 5 Skills - la ejecuta el usuario] --> OUT3[experiment/treatment-3/ salida y SESSION_RECORD.md]
    end
    BASE[Baseline: monolith/serverless_taller] --> E2
    OUT3 --> E2[E2 Cobertura funcional MET-1: 2 tratamientos x 2 Entornos x 2 Variantes = 8 cifras]
    OUT3 --> E3[E3 Esfuerzo residual MET-2]
    OUT3 --> E4[E4 Desplegabilidad MET-3]
    PG[(PostgreSQL_Prueba: una base nueva por ejecucion, vacia o con la revision de Alembic del Skill 02)] --> E2
    RULE1[regla de MET-1 en EXPERIMENT_DESIGN.md, commit anterior a medir] --> E2
    RUB[rubric.json versionada antes de T3] --> E3
    GAPCOV[gap-coverage.json y pruebas verdes] --> E3
    AUTH[DEPLOY_AUTHORIZATION.md y SAM_CLI] --> E4
    BASE --> PKG[package_baseline.py: serverless package sobre una copia, 4 horas como maximo] --> E4
    E2 --> E5[E5 EvaluationReporter]
    E3 --> E5
    E4 --> E5
    PROV[provenance.json] --> E5
    E5 --> REP[EVALUATION_REPORT.md: medido, estimado o no medido]
```

### Decisiones de diseño

Cada decisión indica las alternativas descartadas y la cláusula que la motiva. Las marcadas "revisión sugerida" son elecciones nuevas del diseño que el usuario puede cambiar sin afectar los requisitos.

| # | Decisión | Alternativas descartadas | Motivo | Cláusula |
|---|----------|--------------------------|--------|----------|
| D-1 | El manifiesto es el único contrato. Cada Skill lleva su propio cargador de manifiesto tolerante a BOM. El esquema JSON vive en `skills/skill-01-analyzer/templates/migration-manifest.schema.json` y las pruebas lo validan con `jsonschema` (solo desarrollo). | Biblioteca común `skills/_common` importada por todos | Un Skill se instala solo en `.kiro/skills/<skill>/`; una biblioteca común no viajaría con él y rompería R25.2. | OE2, OE3, R1.2, R25.2 |
| D-2 | Los bloques de código repetidos entre scripts (cargador de manifiesto, advertencia de revisión profesional, escritura de archivos, saneo de nombres) se copian y una prueba (`test_common_blocks_in_sync.py`) comprueba que las copias son idénticas entre marcadores `# BEGIN common:<nombre>` y `# END common:<nombre>`. | Dejar que cada copia evolucione | Evita que la advertencia ETI o el cargador difieran entre Skills (R28.4, R1.3) sin crear dependencias. | ETI-4, R28.4 |
| D-3 | Cada Skill conserva un único script de entrada (el actual). La lógica nueva va en módulos hermanos del mismo Skill, importados por ruta del propio script. El Skill 05 usa `--generate {observability,operations,all}` y, sin la opción, valida como hoy. | Un script por función (por ejemplo `generate_observability.py`) | `test_skill_format.py` exige que el `SKILL.md` nombre exactamente el script del Skill y `test_the_whole_chain...` fija las carpetas producidas por el comando actual. Se conserva la compatibilidad (P7). | OE2, P7 |
| D-4 | El API del Skill 03 se genera con recursos nativos `AWS::ApiGateway::*` más `Transform: AWS::Serverless-2016-10-31` y funciones `AWS::Serverless::Function`. El despliegue usa el id lógico `ApiDeployment<hash8>`, donde `hash8` son los 8 primeros caracteres hexadecimales del SHA-256 del conjunto ordenado de rutas e integraciones, de modo que cada fase fuerza un nuevo despliegue del stage de forma determinista. | `AWS::Serverless::Api` con OpenAPI incrustado | La estructura nativa ya se desplegó en T3 (`DEPLOYMENT_SUCCESS_REPORT.md`) y cfn-lint valida cada recurso; un OpenAPI incrustado solo falla al desplegar y arriesga MET-3. | OE3, MET-3, R10, R22 |
| D-5 | La plantilla de la fase k es autocontenida: API, authorizer importado y las funciones Lambda de los módulos migrados hasta k. Pasar de k a k+1 es desplegar la plantilla k+1 sobre el mismo stack. El rollback del módulo m es `render(S_k \ {m})`, es decir, la fase k con m sin migrar, y su resultado depende solo del conjunto de módulos (idempotente). | Un stack por módulo; rollback como parche de la plantilla | Cumple R10.4 ("único cambio") y hace que R11.1 a R11.3 sean propiedades de una función pura verificable con Hypothesis. | PLA-1, R10.4, R11 |
| D-6 | El destino del endpoint con `requires_architectural_transformation` en un módulo migrado es, por defecto, la función del módulo. La opción `--uploads-integration uploads` lo envía a la función del Skill 04 mediante el parámetro `UploadsFunctionArn`. (Revisión sugerida.) | Fijar siempre el destino a Skill 04 | R10.3 menciona tres destinos posibles; el valor por defecto coincide con T3 (el handler del baseline atiende el adjunto) y no acopla Skill 03 con Skill 04. | R10.3 |
| D-7 | El código de negocio de las funciones Lambda por módulo se referencia con `CodeUri` en forma de objeto S3 (`Bucket`, `Key`) cuyos valores son parámetros de la plantilla (`LambdaCodeBucket`, `<Modulo>CodeKey`) y `Handler` también es parámetro. El Skill no genera ni empaqueta handlers. | Generar un esqueleto de handler; empaquetar el código | ALC-X prohíbe refactorizar la lógica de negocio; T3 reutiliza los handlers del baseline y los empaqueta `experiment/treatment-3/package_lambdas.py` (herramienta del experimento). | ALC-X-3, R10.1 |
| D-8 | El Estado_Brecha lo calcula el Skill 05 con reglas sobre un inventario de recursos de las plantillas y sobre la existencia de artefactos, con un identificador de prueba por brecha cerrada. El Medidor confirma que esas pruebas pasaron (informe JUnit) y baja a `parcial` toda brecha `cerrada` cuyo artefacto no tiene prueba verde o depende de código reutilizado del baseline (R21.10). | Que el Validador ejecute pytest; constantes | El Validador es un Skill instalable sin pytest. Separar la regla de la confirmación mantiene a los Skills simples y deja la evidencia en el Medidor. | MET-2, R16, R21.2, R21.10 |
| D-9 | La fuente única de la Matriz_Brechas es `docs/MATRIZ_BRECHAS.json`. El Skill 05 lleva una copia en `templates/gap-matrix.json` y una prueba exige que ambas sean idénticas; el esfuerzo de la matriz debe ser igual al de `experiment/rubric.json`. | Que el Skill lea `docs/`; duplicar sin control | El Skill debe funcionar instalado fuera de este repositorio (R24.1) y la rúbrica debe poder auditarse sin ejecutar nada. | OE1, MET-2, R19, R21 |
| D-10 | PostgreSQL_Prueba es un contenedor desechable `postgres:15.4` administrado por el fixture `skills/_test_support/postgres.py` (CLI de Docker por `subprocess`). Antes de crearlo, el fixture ejecuta `docker ps` y distingue tres situaciones: CLI de Docker ausente, CLI presente con el motor sin iniciar (el caso del equipo del usuario el 2026-12-03 y el 2026-12-11, V10) y motor en ejecución; en las dos primeras omite con un motivo que nombra la causa y la acción (iniciar Docker Desktop). Si existe la variable `POSTGRES_TEST_URL` (servicio de CI) se usa esa base. La imagen se define en una sola constante y una prueba exige que `.github/workflows/validate.yml` y la plantilla de Aurora usen la misma versión mayor. | `testcontainers` u otra dependencia; imagen `latest`; tratar "CLI instalado" como "Docker disponible" | R7.8 y R7.10 piden imagen fijada y coincidencia con CI; evita una dependencia nueva. El CLI instalado sin el motor en ejecución falla con un error de conexión poco claro; nombrar la causa hace que la omisión se corrija iniciando Docker Desktop y no se confunda con un defecto de la prueba (R7.9, R20.19). | MET-1, R6, R7, R20 |
| D-11 | El Medidor evalúa MET-1 en dos Variantes y dos Entornos, todos declarados antes de medir. Variantes: `as_delivered` (el código tal como está) y `with_declared_corrections` (el mismo conjunto mínimo de correcciones aplicado a ambos tratamientos y a ambos Entornos, registrado en `experiment/results/handler-corrections.json` con el hash del diff). Entornos (D-19): Entorno_Entregado (la base de datos que cada tratamiento entregó) y Entorno_Común (control: el mismo esquema para ambos). Las dos Variantes y los dos Entornos se miden para el Baseline y para T3, con lo que resultan ocho cifras. La comparación contra el umbral de 85 % se hace solo sobre la cifra principal (T3, Entorno_Entregado, `with_declared_corrections`, equivalente al código que T3 despliega) y se informa siempre junto a las otras siete. (Revisión sugerida para las Variantes, ver H-1; los Entornos son decisión del usuario, P-15.) | Medir solo `as_delivered`; medir solo la variante corregida sin declarar la otra; medir en un solo Entorno (ver D-19) | El baseline no se importa tal como llega (H-1). Medir solo `as_delivered` haría que el Baseline valga 0 por un defecto de dos líneas que ningún Skill corrige. Declarar las dos Variantes y los dos Entornos evita inflar u ocultar la mejora (P4). | MET-1, R20.5, R20.10, R20.12, R20.16, R20.17, R23.3 |
| D-12 | La traducción de `strftime` a PostgreSQL es una tabla por formato, no una sustitución de nombre: `%Y-%m` a `to_char(c, 'YYYY-MM')`; `%Y-%m-%d` a `to_char(c, 'YYYY-MM-DD')`; `%Y-%W` a la expresión explícita de la semana de SQLite (`(doy - 1 + 7 - ((dow + 6) % 7)) / 7`, con relleno a dos dígitos), nunca `WW` ni `IW`. La prueba contra PostgreSQL real, con fechas de enero, es la que la valida. | `to_char(c, 'YYYY-WW')` | `%W` de SQLite cuenta semanas desde el primer lunes; `WW` de PostgreSQL cuenta bloques de 7 días desde el 1 de enero. Difieren en enero y en cada año según el día de la semana del 1 de enero. | PLA-1, R6.5, R6.7 |
| D-13 | Las variantes de plantilla de la fase 0 en adelante marcan como públicas (`AuthorizationType: NONE`) exactamente las rutas con `auth_required = false`. El resto lleva el authorizer. | Poner el authorizer en `{proxy+}` y dejar el login detrás de él (defecto actual, H-2) | Corrige el `xfail` de la fase 0 y convierte R9.1 en una propiedad del manifiesto. | OG-3, R9 |
| D-14 | La política `Allow` del authorizer cubre todas las rutas del stage (`arn:aws:execute-api:<region>:<cuenta>:<api>/<stage>/*/*`) y el `Deny` conserva `Resource: '*'`. | Política limitada a `methodArn` (defecto actual, H-7) | Con la caché del authorizer activa, una política de una sola ruta niega al mismo token en las demás rutas. El authorizer decide por token, no por ruta, así que la política amplia mantiene la decisión efectiva igual con y sin caché. | OG-3, R9.3 |
| D-15 | Los modelos adaptados (R6) se obtienen por transformación AST de las clases `db.Model` a SQLAlchemy puro (`declarative_base()`), sin importar Flask ni ejecutar el monolito. Los métodos de las clases se copian sin cambios. La revisión inicial de Alembic se genera de forma estática con `op.create_table` a partir del mismo AST, no con `autogenerate`. | Importar los modelos para introspeccionar la metadata | Los scripts usan solo la biblioteca estándar (P5) y no pueden importar SQLAlchemy; el AST ya es la técnica del anteproyecto (OE3-2). | OE3-2, R6, R7 |
| D-16 | Los timestamps de generación aparecen solo en líneas que empiezan por `Fecha de generación:`; la prueba de determinismo las elimina antes de comparar. | Eliminar todas las fechas | Mantiene la trazabilidad de cada archivo y hace R27.1 comprobable con una sola expresión regular. | R27.1 |
| D-17 | Las dependencias nuevas, solo en `requirements-dev.txt`: `jsonschema`, `SQLAlchemy==2.0.23`, `alembic`, `psycopg2-binary==2.9.9` (mismas versiones que el baseline), `Flask==2.3.3`, `Werkzeug==2.3.7` y `Flask-JWT-Extended==4.5.3` (mismas versiones que el monolito, para emitir tokens con la biblioteca real, R8.1). | Simular el emisor de tokens | R8.1 exige la biblioteca real. | R8.1, R6.6, R7.6 |
| D-18 | Los Skills generan una advertencia de revisión profesional y una nota de dependencia de servicios propietarios en cada archivo de salida (plantillas, guías, reportes, informes) mediante el bloque común `# BEGIN common:professional-review`. | Una sola advertencia en la guía | R28.4 pide la advertencia en cada archivo y una prueba la busca archivo por archivo. | ETI-3, ETI-4, R28 |
| D-19 | La regla de MET-1 son ocho cifras (2 tratamientos × 2 Entornos × 2 Variantes), publicadas siempre juntas en una sola tabla (la tabla de las ocho cifras está en E2). **Cifra principal:** T3 en el Entorno_Entregado con `with_declared_corrections`; es la única que se compara con el umbral de más de 85 % (25 de 29). **Cifra comparable:** el Baseline en su Entorno_Entregado con la misma Variante. **Control:** las cuatro cifras del Entorno_Común (ambos tratamientos con la revisión inicial de Alembic del Skill 02, aplicada sin editar) y las dos cifras `as_delivered` del Entorno_Entregado. En el Entorno_Entregado, T3 parte del esquema que entregó (esa misma revisión de Alembic) y el Baseline parte de una base sin tablas ni datos, porque su salida no crea ninguna (R20.13, V11); una prueba AST de `monolith/serverless_taller/` lo fija (R20.14). Un endpoint que falla por una diferencia entre el modelo del handler y el esquema cuenta como no funcional, sin ajustar el esquema ni el handler más allá de las correcciones declaradas (R20.15). La regla se registra en `experiment/EXPERIMENT_DESIGN.md` en un commit anterior a la medición y una prueba compara su hash con el historial de git (R20.18). Si la cifra comparable del Baseline es 0, la mejora relativa no está definida y el informe da la diferencia absoluta en endpoints y en puntos porcentuales (R23.13). Si el Baseline en el Entorno_Común iguala o supera a T3, el informe lo declara y atribuye la diferencia en el Entorno_Entregado a la infraestructura (R23.12). | (a) Medir ambos tratamientos solo en el Entorno_Común: descartada porque los handlers de T3 son los del Baseline y las dos cifras serían iguales, de modo que MET-1 no mostraría ninguna contribución de los Skills (no discrimina). (b) Medir solo en el Entorno_Entregado: descartada porque la cifra del Baseline mediría casi solo la infraestructura que no entregó (GAP-05, GAP-07) y no la calidad de sus handlers. (c) Darle al Baseline el `create_all` que describe su `README.md`: descartada porque el README lo presenta como paso manual con una Lambda de administración "no incluida", es decir, no entregado; dárselo agregaría al Baseline algo que no produjo y falsearía la comparación "Kiro sin Skills". (d) Escoger la cifra principal después de ver los resultados: descartada por P4. | Decisión del usuario (P-15, opción b). El Entorno_Entregado mide lo que cada tratamiento entregó (handlers más infraestructura de base de datos) y el Entorno_Común aísla la calidad del código de los handlers con la misma infraestructura; juntos permiten atribuir cada diferencia a su causa y no ocultan ningún número (P4). Fijar la regla antes de medir, como se hace con la Rúbrica de MET-2, evita escoger a posteriori la cifra más favorable. | MET-1, OE4, R20.12 a R20.18, R23.9 a R23.13 |
| D-20 | La Tabla_Equivalencias (`experiment/claude_gap_equivalences.json`, con la vista `experiment/claude_gap_equivalences.md` que genera `experiment/scripts/render_claude_equivalences.py`) asigna cada una de las 18 brechas del Inventario_Claude, identificadas CL-01 a CL-18, a exactamente una de las GAP-01 a GAP-14 de la Matriz_Brechas o a `sin_equivalente`. Reglas: equivalencia solo si la descripción coincide con claridad y, ante duda, `sin_equivalente`; la Capa y la causa raíz se heredan del destino o, si es `sin_equivalente`, se clasifican con los dominios cerrados de la matriz; la severidad es la que declara el Informe_Claude, normalizada a `critica`, `alta`, `media` y `baja`; el esfuerzo de Claude queda en horas, copiado sin sumar ni comparar; cada fila lleva `justification` y `revision` igual a "propuesta del agente, pendiente de revisión del investigador". Varias brechas de Claude pueden compartir destino (por ejemplo, CL-14 y CL-16 con GAP-08), y cada CL aparece una sola vez. La propuesta de las 18 filas está en *Data Models*. (Revisión sugerida: las asignaciones son propuesta del agente.) | (a) Ampliar la Matriz_Brechas con las 18 brechas de Claude: cambiaría la suma de la Rúbrica (36,75), el umbral de 14,7 días-persona y la cifra de 14 brechas del anteproyecto. (b) Reutilizar los identificadores GAP-NN del informe de Claude: colisionan con los de Kiro y con los del informe en Markdown. (c) Escribir a mano la vista `.md`: puede divergir del JSON; por eso la genera un script y una prueba la compara. | OE1 pide caracterizar las brechas de los experimentos con Claude y con Kiro, clasificadas por capa, causa raíz y severidad, y la Matriz_Brechas solo contiene las 14 de Kiro. La tabla relaciona las dos fuentes sin alterar las cifras del anteproyecto ni la Rúbrica de MET-2 (decisión del usuario, P-17). | OE1, FAS-1, PLA, R19.8 a R19.14 |
| D-21 | MET-3 del Baseline se intenta medir sin modificar sus archivos. `experiment/scripts/package_baseline.py` copia `monolith/serverless_taller/` a una carpeta de trabajo, verifica por hash que el original no cambió, ejecuta `serverless package` (o un procedimiento equivalente que el intento documenta) para obtener la Plantilla_Baseline_Empaquetada y conserva como evidencia el comando, la salida, el código de salida y la fecha. `measure_deployability.py --treatment baseline` la despliega con `sam deploy` con el mismo protocolo que T3 (simulacro, comprobación de cuenta y región, estimación de costo sumada a la de T3 bajo el mismo tope de 10 USD, primer intento en una sola pasada y eventos por recurso), con un nombre de stack con prefijo `kiro-migration-baseline` para que `cleanup_infrastructure.ps1` y su verificación lo cubran el mismo día que T3. El intento tiene un tiempo acotado de 4 horas de trabajo. Si no es factible, el resultado es `no aplicable` con el motivo exacto y la evidencia, nunca 0 %. El umbral de MET-3 se aplica solo al escenario con Skills. | (a) Declarar 0 % por no producir una plantilla SAM: descartada porque mezcla "no es SAM" con "no se despliega". (b) No medir el Baseline y declarar la limitación (propuesta por defecto de P-11): descartada porque FAS-1 incluye la tasa de desplegabilidad en el baseline cuantitativo y la sec. 6.5 tabula cada métrica sin Skills frente a con Skills. (c) Editar el Baseline para convertirlo a SAM: descartada porque falsearía la comparación "Kiro sin Skills", igual que en D-19 (c). | El anteproyecto exige un baseline con tasa de desplegabilidad (sec. 6.4) y la tabulación sin Skills y con Skills (sec. 6.5). La salida del Baseline es del Serverless Framework, por lo que `sam deploy` no se puede ejecutar directamente sobre ella (decisión del usuario, P-11). | MET-3, FAS-1, OE4, R22.17 a R22.21, R23.14, R23.15 |

### Hallazgos del código que condicionan el diseño

Estos hallazgos se comprobaron leyendo el código el 2026-12-03 y completan el Anexo A de `requirements.md`.

| # | Hallazgo | Evidencia | Consecuencia en el diseño |
|---|----------|-----------|----------------------------|
| H-1 | `monolith/serverless_taller/shared/db.py` no compila: el bloque `finally` de `DBSession.__exit__` queda después de un `if/else` sin `try` (`SyntaxError: invalid syntax`). Los cinco handlers del baseline importan ese módulo, por lo que ninguno se importa tal como se entregó. `experiment/treatment-3/package_lambdas.py` aplica la corrección (`DB_BROKEN` y `DB_FIXED`) al empaquetar. | `compile()` sobre cada archivo del baseline; `package_lambdas.py:46-57` | MET-1 se mide en dos Variantes y dos Entornos (D-11, D-19). T3 reutiliza handlers del baseline con una corrección: el informe lo registra como "editado a mano" en `provenance.json` (R23.3). El Skill 05 verifica la sintaxis de todo código Lambda con `ast` (R15.5) y habría detectado el defecto si el handler hubiera sido generado por un Skill. |
| H-2 | `template-api-gateway.yaml` solo define la fase 0 y pone el authorizer en `{proxy+}`, incluido el login. Las fases 1 a N solo existen en `routing-rules.json`. El API completo de T3 lo genera `experiment/treatment-3/build_api_template.py`, una herramienta del experimento. | `generate_strangler.py:303-309`; `build_api_template.py` | El Skill 03 absorbe esa lógica (C03.2, C03.3) con D-4, D-5 y D-13. `build_api_template.py` queda como histórico del experimento y se reemplaza por la salida del Skill en T3. |
| H-3 | `SKILL.md` del Skill 02 declara `db-layer/`, `alembic/` y `config-ssm.yaml`, pero el script solo escribe `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md`. | `SKILL.md:65-67` y `main()` | C02.1 a C02.4 producen esas salidas; `test_docs_match_outputs.py` compara los conjuntos (R5.3, R29.1). |
| H-4 | `ModelAnalyzer` solo registra nombres de clases `db.Model`; no extrae columnas, tipos ni claves foráneas. | `generate_persistence.py:198-217` | C02.1 añade un extractor de columnas por AST. |
| H-5 | `SQLITE_FUNCTIONS_TO_REPLACE` mapea `strftime` a `to_char` sin mirar el formato; `reportes/routes.py` usa un formato variable (`formato_fecha`) con tres valores constantes. | `generate_persistence.py:83-87`; `reportes/routes.py:140-145` | C02.2 resuelve el formato por asignaciones constantes dentro de la función y traduce cada valor con D-12. |
| H-6 | El authorizer generado limita la política `Allow` a `methodArn` y falla abierto si DynamoDB falla (`return False`). El baseline escribe `jti` y `expira_en`, y la tabla generada exige `token_jti` y `expires_at`. | `generate_strangler.py:608-657`; `auth_utils.py` del baseline | D-14; modo de falla según P-12 (por defecto fail-open, declarado); R21.10 impide que GAP-03 llegue a `cerrada`. |
| H-7 | Las plantillas de VPC, RDS y API no declaran `Transform`; la de S3 tampoco. La guía del Skill 02 usa `Resource: '*'` para `rds-db:connect`. | `generate_persistence.py:326-743`; `generate_strangler.py:185-396` | T5 y R28.1 a R28.3: Transform en todas, parámetros de entorno y ARNs concretos. |
| H-8 | El Validador busca texto (`AWSTemplateFormatVersion`, `DBProxy`) en vez de ejecutar cfn-lint, cuenta `compute_target == "lambda"` como cobertura y fija `total_gaps_in_manifest = 14`. | `validate_infrastructure.py:211-212`, `:331`, `:405` | C05.1 a C05.3 reemplazan esas comprobaciones por ejecución real, cuatro verificaciones por endpoint y estados derivados de la Matriz_Brechas. |
| H-9 | Los anti-patrones usan GAP ids que contradicen `GAP_ANALYSIS.md`: `AP-session-flask` usa GAP-06 (en la fuente, VPC y cold start de ElastiCache) y el Validador usa GAP-01 para connection pooling (en la fuente, routing manual). | `analyze_monolith.py:1045`; `validate_infrastructure.py:92-97` | Con la decisión P-7 (valor por defecto confirmado por el usuario) la fuente canónica es `GAP_ANALYSIS.md`; la tabla `anti_pattern_links` de la matriz fija los enlaces y una prueba la compara con el Analizador. |
| H-10 | `test_skill_format.py` exige exactamente un script nombrado en cada `SKILL.md` y `test_the_whole_chain_runs_from_the_installed_location` fija las carpetas producidas por la cadena. | `test_skill_format.py:91-95`, `:133-135` | D-3: un script de entrada por Skill y flags para las funciones nuevas. |
| H-11 | `summary.lambda_candidates` excluye los endpoints con transformación, y el invariante I-2 ya suma `requires_transformation`. El orden de `migration_sequence` es estable pero depende del orden de descubrimiento de blueprints. | `analyze_monolith.py:2184-2232`, `:2360-2440` | R2.5 ya se cumple por construcción y se fija con prueba. Para R1.5 se añade la clave secundaria `name` al orden. Si el orden del Monolito_Referencia cambia, el manifiesto versionado se regenera en el mismo commit (el paso "Versioned manifest is up to date" de CI lo exige). |
| H-12 | La suite de `measure_coverage.py` mide infraestructura por endpoint (29/29 y 28/29), no cobertura funcional. | `experiment/scripts/measure_coverage.py` | E2 es un Medidor nuevo; `measure_coverage.py` se conserva como métrica complementaria (R23.6). |
| H-13 | Los handlers del baseline dependen de `DATABASE_URL`, `JWT_SECRET_KEY`, `REDIS_URL` (opcional, con modo degradado), `S3_BUCKET_ADJUNTOS`, `TOKENS_TABLE` y `SES_SENDER_EMAIL`, y llaman a `boto3` para S3, DynamoDB y SES. | `shared/*.py` y `functions/*/handler.py` del baseline | E2 usa PostgreSQL real para la base y dobles de prueba de `boto3` para S3, DynamoDB y SES. La limitación se declara en el informe. |
| H-14 | El código del Baseline no crea ninguna tabla: la búsqueda de `create_all`, `create_table`, `drop_all`, `metadata.`, `CREATE TABLE` y `alembic` en los `.py` de `monolith/serverless_taller/` no devuelve coincidencias, `serverless.yml` deja RDS como comentario y el `README.md` presenta la creación del esquema como paso manual (V11). Además, las definiciones de columna de `shared/models.py` coinciden con las de `app/models/` salvo `archivo_adjunto` (`String(500)` en el Baseline, `String(300)` en el monolito). | Búsqueda en `monolith/serverless_taller/**/*.py` y comparación de `shared/models.py` con `app/models/*.py` al revisar el código para esta actualización | El Entorno_Entregado del Baseline es una base sin tablas ni datos (D-19, R20.13) y una prueba AST lo mantiene (R20.14). El riesgo de que el esquema que genera el Skill 02 no coincida con los modelos de los handlers de T3 es real pero hoy se reduce a esa columna; el diagnóstico `schema_diff` de E2 lo registra y no lo corrige. |
| H-15 | El Baseline entrega `serverless.yml` del Serverless Framework 3, no una Plantilla_SAM. Declara `frameworkVersion: '3'`, el plugin `serverless-python-requirements` con `dockerizePip: true`, cuatro variables de entorno que se resuelven con `${ssm:/taller/<stage>/...}` (`database_url`, `jwt_secret`, `redis_url`, `ses_sender`), el bucket S3 de adjuntos y la tabla DynamoDB de tokens; RDS y ElastiCache figuran como comentario. En el equipo del usuario hay Node.js v24.13.0, npm, SAM CLI 1.175.0, AWS CLI 2.43.7 y el CLI de Docker, y falta el CLI de Serverless (2026-12-13). | `monolith/serverless_taller/serverless.yml` (líneas 2, 15 a 19 y el bloque `custom.pythonRequirements`); V13 de `requirements.md`. La documentación del Serverless Framework describe que `serverless package` construye los paquetes de código y las plantillas de CloudFormation en `.serverless`, y que `serverless deploy` sube a un bucket de despliegue la plantilla compilada y los zips que lee Lambda ([package](https://www.serverless.com/framework/docs/providers/aws/cli-reference/package), [bucket de despliegue](https://www.serverless.com/framework/docs/guides/deployment-bucket)). Contenido parafraseado de esas páginas por restricciones de licencia. | `sam deploy` no se ejecuta directamente sobre el Baseline. El intento de D-21 (empaquetar una copia y desplegar con `sam deploy`) no es seguro: depende del CLI de Serverless, del plugin, de Docker, de credenciales con los parámetros SSM y de cómo la plantilla empaquetada obtiene su código. Por eso lleva un tiempo acotado de 4 horas y un resultado `no aplicable` con evidencia (R22.19, R22.20). Si el empaquetado necesita valores para las variables `${ssm:...}`, se suministran como parámetros con valores de prueba registrados y todo recurso que ello cree se borra en la limpieza del mismo día; si no se puede sin editar archivos del Baseline, el intento es `no aplicable` con ese motivo. |

### Preguntas y decisiones del usuario y su efecto en el diseño

Ninguna pregunta queda pendiente de confirmación. El usuario confirmó el valor por defecto de P-7, P-8, P-10, P-12, P-13 y P-14, resolvió P-11 con una modificación y registró P-16 y P-17. La columna "Alternativa descartada" conserva, solo como registro, qué habría cambiado con la opción que el usuario no eligió.

| # | Estado | Decisión aplicada | Alternativa descartada | Componentes y requisitos afectados |
|---|--------|-------------------|---------------------------------|------------------------------------|
| P-7 | Resuelta (valor por defecto confirmado por el usuario) | `GAP_ANALYSIS.md` es la numeración canónica; el catálogo mantiene 14 brechas; `AP-session-flask` pasa a `gap_ids` vacío y el Validador reasigna "connection pooling" a GAP-07. | Ampliar el catálogo (más de 14) habría cambiado la suma de la rúbrica (36,75), el umbral de 14,7 días-persona y la cifra de 14 brechas del anteproyecto. Renumerar `GAP_ANALYSIS.md` solo habría cambiado el dato de `anti_pattern_links`. | E1, C01.1, C05.3, `experiment/rubric.json`, R1, R16, R19, R21 |
| P-8 | Resuelta (valor por defecto confirmado por el usuario) | El Skill 03 genera funciones por módulo, Fargate y App Runner; el monolito no se aloja. | Excluir App Runner habría omitido su plantilla y cubierto la fila de ALC-T-3 correspondiente solo con la recomendación (R12.2 se eliminaba). Alojar el monolito en Fargate o App Runner habría añadido una plantilla de alojamiento del NLB y ampliado el denominador de MET-3. | C03.4, R10, R12, R22.14 |
| P-10 | Resuelta (valor por defecto confirmado por el usuario) | Se evalúan POST prefirmado a S3, carga por API Gateway y Lambda, EFS y CloudFront. | Un conjunto distinto habría cambiado las filas de la tabla de `STORAGE_STRATEGY_EVALUATION.md` y las pruebas de celdas completas; el IaC sigue siendo solo el de la estrategia seleccionada. | C04.1, R13 |
| P-11 | Resuelta (con modificación del usuario) | T3 con sesión real de Kiro. MET-3 del Baseline se intenta medir (D-21): `serverless package` sobre una copia de trabajo y `sam deploy` con el mismo procedimiento que T3, con tiempo acotado de 4 horas; si no es factible, `no aplicable` con motivo y evidencia, nunca 0 %. MET-3 se mide con `sam deploy` real; cfn-lint y `sam validate` no lo sustituyen. | Con la propuesta por defecto original (no medir el Baseline y declarar la limitación) no habría modo `--treatment baseline` en E4. Con la opción de declarar 0 % se habría mezclado "no es SAM" con "no se despliega". Ejecutar T3 a mano habría sustituido el registro de sesión por un registro de ejecución de scripts y ajustado R23.4; esta opción no se eligió. | E4, E5, E6, R22.17 a R22.21, R23.1, R23.14, R23.15 |
| P-12 | Resuelta (valor por defecto confirmado por el usuario) | El authorizer falla abierto, declarado en la guía con su riesgo; el parámetro `RevocationFailMode` permite cambiarlo. | Con fail-closed habría cambiado una línea del handler generado y la prueba de caracterización habría invertido su aserción. GAP-03 sigue con tope `parcial`. | C03.1, R8.5 |
| P-13 | Resuelta (valor por defecto confirmado por el usuario) | No se genera pipeline de CI/CD; el rollback es una plantilla y la guía documenta cómo invocarlo. | Pedir el pipeline habría añadido un generador al Skill 03 (GitHub Actions o CodePipeline) y una prueba de sintaxis; habría crecido el alcance respecto del anteproyecto, que lo menciona solo como lugar donde falta el rollback. | C03.5, R11.4 |
| P-14 | Resuelta (valor por defecto confirmado por el usuario) | La secuencia se ordena por puntuación de acoplamiento y desempata por nombre; `SKILL.md` documenta la relación con "de menor a mayor complejidad". | Ordenar por `migration_complexity` habría cambiado `_build_migration_sequence`, regenerado el manifiesto versionado y posiblemente reordenado las fases de T3. | C01.4, R1.5, R1.6 |
| P-15 | Resuelta (decisión del usuario, firme; opción b) | MET-1 se mide en dos Entornos por tratamiento (Entorno_Entregado y Entorno_Común) y dos Variantes: ocho cifras publicadas juntas; cifra principal T3 en el Entorno_Entregado con `with_declared_corrections`; cifra comparable el Baseline en su Entorno_Entregado; control el Entorno_Común (D-19). | No aplica: la decisión no está sujeta a confirmación. Para el registro: con la opción (a), un único esquema para ambos, las dos cifras serían iguales y MET-1 no mostraría contribución de los Skills; con la opción (c), solo el Entorno_Entregado, la cifra del Baseline mediría casi solo la infraestructura que no entregó. | E2, E5, D-11, D-19, R20, R23.9 a R23.13 |
| P-16 | Resuelta (decisión del usuario, firme) | Solo se registra lo comprobable del experimento preliminar: del experimento con Kiro, prompt exacto, fecha 2026-04-16 y salida archivada, con la versión de Kiro como "versión disponible en abril de 2026; número de versión no registrado (`session.json` no lo guarda)"; de Claude, las cifras del anteproyecto con su procedencia (Informe_Claude fuera del repositorio; modelo Claude Sonnet 4.6, dato declarado por el usuario). El repositorio solo conserva la documentación de los Skills y lo necesario para evaluarlos: `Prueba-monolito/`, la exportación de la sesión de Kiro, el historial reconstruido y el PDF del chat no se suben, y `.git/info/exclude` ya los excluye. | Subir esos archivos al repositorio habría añadido material fuera de lo que el anteproyecto exige evaluar. Atribuir un número de versión a Kiro habría registrado un dato que ningún archivo respalda. | E1, `experiment/EXPERIMENT_DESIGN.md`, R19.5, R19.6, R19.15 |
| P-17 | Resuelta (decisión del usuario, firme) | Tabla_Equivalencias con identificadores `CL-01` a `CL-18` entre el Inventario_Claude y las 14 brechas de la Matriz_Brechas (D-20). | Ampliar la Matriz_Brechas habría cambiado la suma de 36,75, el umbral de 14,7 y la cifra de 14 brechas del anteproyecto; no relacionar las brechas habría dejado OE1 sin la caracterización de Claude. | E1.1, D-20, R19.8 a R19.14 |

Las decisiones P-1 a P-17 de `requirements.md` están resueltas y se aplican sin condicionales (P-7, P-8, P-10, P-12, P-13 y P-14 con el valor por defecto que el diseño ya usaba, y P-11, P-16 y P-17 con las decisiones de las filas anteriores): observabilidad y operación en el Skill 05; regla de patrón por `migration_complexity` (6 `capas_simples`, 23 `hexagonal`); "funcional" medido ejecutando el handler contra PostgreSQL real, en dos Entornos por tratamiento con la regla de las ocho cifras de D-19; rúbrica y estados de brecha de R21; regla de conteo de R22 con autorización de despliegue; modelos adaptados y Alembic dentro del Skill 02; intento de medir MET-3 del Baseline (R22.17 a R22.21, D-21) y Tabla_Equivalencias de las brechas de Claude (R19.8 a R19.14, D-20).

### Decisiones derivadas que el usuario debería revisar

| # | Qué decide el diseño | Por qué importa para el cumplimiento |
|---|----------------------|---------------------------------------|
| D-6 | Destino por defecto del endpoint de adjunto (función del módulo, con opción de enviarlo a Skill 04). | Interpreta el tercer destino de R10.3 sin acoplar Skills. |
| D-11 | MET-1 en dos Variantes (tal como se entrega y con las correcciones declaradas), con el umbral evaluado solo sobre la cifra principal (T3, Entorno_Entregado, variante corregida). Los dos Entornos no son una elección del diseño: los fijó el usuario en P-15 (D-19). | El baseline no se importa sin la corrección de `shared/db.py` (H-1). La elección de las Variantes cambia la cifra del Baseline de 0 a lo que dé la variante corregida. Se informan las ocho cifras, de modo que la decisión no oculta ningún resultado. |
| D-3 | Un script de entrada por Skill y banderas para las funciones nuevas del Skill 05. | Mantiene intactas las pruebas de formato existentes. |
| D-20 | Las 18 asignaciones de la Tabla_Equivalencias son propuesta del agente (campo `revision`); el usuario las revisa. | Un destino mal elegido trasladaría una Capa o una causa raíz equivocadas a una brecha de Claude, aunque no altera ninguna cifra. |
| D-21 | Procedimiento de empaquetado del Baseline, tiempo acotado de 4 horas y nombre de stack con prefijo `kiro-migration-baseline` (la regla de que el Baseline se intenta medir es decisión del usuario, P-11). | Determina si MET-3 del Baseline queda medido o `no aplicable`; ninguna de las dos salidas cambia el umbral, que se aplica solo al escenario con Skills. |

## Components and Interfaces

### Catálogo de componentes

| Id | Componente | Archivo principal | Cláusula | Requisitos |
|----|------------|-------------------|----------|------------|
| C01.1 | Esquema del manifiesto | `skills/skill-01-analyzer/templates/migration-manifest.schema.json` | OE3-2, ALC-T-1 | R1.2 |
| C01.2 | `PatternRecommender` | `analyze_monolith.py` | OE3-4, MAR-2 | R3 |
| C01.3 | `ComputeTargetClassifier` ampliado | `analyze_monolith.py` | OE3-4, MAR-3 | R2 |
| C01.4 | `ManifestBuilder` ampliado | `analyze_monolith.py` | OE3-2 | R1, R3.5 |
| C01.5 | Garantías de privacidad y alcance | `analyze_monolith.py` y `test_s01_privacy.py` | ETI-1, ALC-X-1 | R4 |
| C02.1 | `ModelAdapter` | `generate_persistence.py` y `model_adapter.py` | RES-2, OG-2 | R6.1 a R6.3 |
| C02.2 | `SqlPortabilityReporter` | `sql_portability.py` | PLA-1, OG-2 | R6.4, R6.5, R6.7 |
| C02.3 | `AlembicScaffolder` | `alembic_scaffold.py` | PLA-1, OG-2 | R7 |
| C02.4 | Plantillas de persistencia (VPC, Aurora, RDS Proxy, SSM) | `generate_persistence.py` | OE3-3, ALC-T-3 | R5, R28 |
| C02.6 | Fixture PostgreSQL_Prueba | `skills/_test_support/postgres.py` | MET-1 | R6.6, R7.6 a R7.10 |
| C03.1 | `AuthorizerBuilder` | `generate_strangler.py` | OG-3 | R8, R9.3 |
| C03.2 | `ModuleFunctionBuilder` | `phase_builder.py` | OE3-3 (Lambda) | R10.1, R10.5 |
| C03.3 | `PhaseApiBuilder` | `phase_builder.py` | OE3-3 (API Gateway), MAR-1 | R9.1, R9.2, R10.2 a R10.4 |
| C03.4 | `ComputeTemplateBuilder` | `compute_templates.py` | OE3-3 (Fargate), ALC-T-3 | R12 |
| C03.5 | `RollbackBuilder` | `phase_builder.py` | OG-5 | R11 |
| C04.1 | `StrategyEvaluator` | `strategy_evaluation.py` | RES-4, PLA-2 | R13 |
| C04.2 | Plantillas de uploads | `generate_uploads.py` | OE3-3 (S3), ETI-4 | R14 |
| C04.3 | Guía del cambio de contrato | `generate_uploads.py` | PLA-2 | R14.7 |
| C05.1 | `TemplateValidator` | `validate_infrastructure.py` | RES-5 | R15 |
| C05.2 | `CoverageAnalyzer` ampliado | `validate_infrastructure.py` | RES-5, MET-1 | R16.1, R16.2 |
| C05.3 | `GapTracker` | `gap_tracking.py` | OE1-2, MET-2 | R16.3 a R16.7 |
| C05.4 | `ObservabilityBuilder` | `observability.py` | OG-4, OE3-3 (CloudWatch) | R17 |
| C05.5 | `OperationsBuilder` | `operations.py` | OG-5 | R18 |
| E1 | Matriz_Brechas | `docs/MATRIZ_BRECHAS.json` | OE1 | R19 |
| E1.1 | Tabla_Equivalencias entre las brechas de Claude y las de Kiro | `experiment/claude_gap_equivalences.json` (vista `.md` generada por `experiment/scripts/render_claude_equivalences.py`) | OE1, FAS-1 | R19.8 a R19.14 |
| E2 | Medidor de cobertura funcional (dos Entornos, dos Variantes, ocho cifras) | `experiment/scripts/measure_functional_coverage.py`, con `environments.py` y `functional_figures.py` | MET-1 | R20 |
| E3 | Medidor de esfuerzo residual | `experiment/scripts/measure_residual_effort.py` | MET-2 | R21 |
| E4 | Medidor de desplegabilidad (T3 y, con `--treatment baseline`, el Baseline), con `package_baseline.py` | `experiment/scripts/measure_deployability.py` y `experiment/scripts/package_baseline.py` | MET-3 | R22 |
| E5 | Generador del informe comparativo | `experiment/scripts/build_report.py` | OE4-1, MET-4 | R23 |
| E6 | Registro de sesiones | `docs/SESIONES_KIRO.md`, `experiment/treatment-3/SESSION_RECORD.md` | FAS-3 | R23.4, R25.4 |
| T1 | Conformidad agentskills.io | `skills/_test_support/test_skill_format.py` | OE2-3 | R24.1 |
| T2 | Relación con steering, hooks y Powers | `.kiro/specs/skill-0N-*/design.md` | OE2-4 | R24.5 |
| T3 | Instalación, CI y reproducibilidad | `README.md`, `.github/workflows/validate.yml`, `experiment/REPRODUCIR.md` | RES-6 | R24.7, R26, R27 |
| T4 | Trazabilidad | `docs/TRAZABILIDAD.md` y `test_traceability.py` | todas | R26.3 |
| T5 | Política de salida (SAM, parámetros, IAM, advertencias) | `test_generated_output_policy.py` | ALC-T-4, ETI-3, ETI-4 | R28 |
| T6 | Barandillas de alcance | `test_scope_guardrails.py`, `test_docs_match_outputs.py`, `test_independence.py` | ALC-X | R4, R25.2, R29 |

El identificador C02.5 no existe: la guía de despliegue del Skill 02 forma parte de C02.4.

### Marcadores y puertas de salida

`pytest.ini` registra los marcadores `skill01` a `skill05`, `postgres`, `chain` y `evaluation`. Un `conftest.py` en la raíz asigna `skillNN` por ruta (`skills/skill-0N-*`), de modo que `python -m pytest -m skill03` ejecuta solo las pruebas de ese Skill sin editar cada prueba (R25.1). Cada Skill termina con una **puerta de salida**, que se divide en dos partes:

- **Puerta automatizada** (bloquea el paso al Skill siguiente): las pruebas del Skill pasan con `python -m pytest -m skillNN` aislado, el `SKILL.md` pasa `test_skill_format.py` y `skills-ref`, el Registro_Iteración (`docs/ITERACION_SKILL_0N.md`) existe y cita la cláusula de cada cambio, y la suite completa no retrocede.
- **Evidencia del usuario** (bloquea el cierre del trabajo, no el paso entre Skills): la fila del Skill en `docs/SESIONES_KIRO.md` con la sesión real en Kiro.

---

### Skill 01 — Analizador de monolito (OE3-2, OE3-4, RES-1, ETI-1)

**Qué cambia respecto del código actual.** El Analizador ya cubre el descubrimiento de blueprints, la extracción de endpoints, siete anti-patrones y el manifiesto. Quedan por añadir el esquema del manifiesto, el patrón recomendado, la regla que motiva cada destino no Lambda, el desempate de la secuencia y las pruebas de privacidad.

| Archivo | Clase o función | Cambio | Requisito |
|---------|-----------------|--------|-----------|
| `scripts/analyze_monolith.py` | `PatternRecommender` (nueva) | Tabla `PATTERN_BY_COMPLEXITY = {low: capas_simples, medium: hexagonal, high: hexagonal, very_high: hexagonal}` y `recommend(migration_complexity)`. Un valor desconocido lanza `ValueError`: nunca se recomienda por defecto. | R3.1, R3.2 |
| `scripts/analyze_monolith.py` | `ComputeTargetClassifier` | Se añade `classify_with_rule(...)` que devuelve `(compute_target, requires_transformation, rule)` con `rule` en `{"unbounded-loop", "temp-filesystem-state", "readonly-public-module", "default"}`. `classify(...)` conserva su firma y delega. Se añade `_has_side_effects(func_node)` (llamadas a `commit`, `add`, `delete`, `flush`, `merge`, escrituras de caché) a la regla de App Runner, para cumplir "sin efectos secundarios". | R2.1 a R2.4 |
| `scripts/analyze_monolith.py` | `ManifestBuilder._build_modules` | Cada endpoint recibe `compute_target_rule` y `recommended_pattern`; cada módulo recibe `pattern_summary` (conteo por patrón). | R2.4, R3.1 |
| `scripts/analyze_monolith.py` | `ManifestBuilder._build_summary` | Se añade `pattern_summary` (`capas_simples`, `hexagonal`). | R3.5 |
| `scripts/analyze_monolith.py` | `ManifestBuilder._validate_invariants` | Nuevo invariante I-3: la suma de `pattern_summary` es `total_endpoints`; I-4: `pattern_summary` de cada módulo suma `len(endpoints)`. I-1 e I-2 se conservan. | R3.5, R2.5 |
| `scripts/analyze_monolith.py` | `ManifestBuilder._build_migration_sequence` | La clave de orden pasa de `x[1]` a `(x[1], x[0])`: puntuación y, en empate, nombre del módulo. El resultado ya no depende del orden de descubrimiento de blueprints. | R1.5 |
| `scripts/analyze_monolith.py` | `_run_analysis` | Si no hay blueprints o ninguno tiene endpoints, el mensaje de error y `metadata.warnings` nombran la restricción "solo monolitos Python con Flask y SQLAlchemy". El código de salida 2 se conserva. El resumen final imprime la tabla de patrón por módulo. | R4.4, R3.7 |
| `scripts/analyze_monolith.py` | `ANALYZER_VERSION`, `SKILL_VERSION` | `1.1.0` por los campos nuevos. | R1.7 |
| `scripts/analyze_monolith.py` | detectores (`SessionDetector.GAP_IDS`) | Con la decisión P-7 (valor por defecto confirmado por el usuario), `AP-session-flask` pasa a `GAP_IDS = []` (no figura en las 14 brechas); los demás enlaces se declaran en la tabla `anti_pattern_links` de la Matriz_Brechas y se prueban contra el código. | R19.3 |
| `templates/migration-manifest.schema.json` | (nuevo, C01.1) | JSON Schema del manifiesto con todos los campos de *Data Models*, `additionalProperties: false` en endpoint, módulo y resumen. | R1.2 |
| `templates/migration-manifest.example.json` | (nuevo) | Manifiesto mínimo (un módulo, dos endpoints) como plantilla de referencia. | R24.3 |
| `monolith/migration-manifest.json` | (regenerado) | Se regenera con el Skill 01 actualizado en el mismo commit. | R1.1, R3.6 |
| `scripts/tests/fixtures/monoliths/` | (nuevo) | Tres monolitos de prueba de solo lectura: `fargate_loop/`, `app_runner_readonly/` y `mixed_three_targets/`, más `sentinel_import/` cuyos módulos escriben un archivo centinela al importarse. Nunca se ejecutan. | R2.2, R2.3, R4.2 |

**Contrato.** Entrada: `--path <directorio del monolito>` y opcional `--output <archivo>`. Salida: `migration-manifest.json` (UTF-8 sin BOM, sangría de 2 espacios) y un resumen por `stderr`. Códigos de salida: 0 éxito, 1 directorio inexistente, 2 sin blueprints o sin endpoints, 3 fallo de escritura. El análisis no ejecuta el código analizado, no abre sockets y solo escribe el manifiesto.

**Plantillas de referencia (`templates/`).** `migration-manifest.schema.json` y `migration-manifest.example.json`. El Skill 01 no genera IaC, de modo que no hay plantilla CloudFormation que validar (R24.3 aplica solo a Skills que generan IaC).

**`SKILL.md` resultante.** Conserva el frontmatter actual (`name: skill-01-analyzer`, `description` con "Úsalo cuando", `metadata` de solo texto) y las secciones "Cuándo activar este Skill" e "Instrucciones para el agente" con `python <SKILL_DIR>/scripts/analyze_monolith.py --path <ruta_al_monolito>`. Cambios:

1. El Paso 4 añade el punto "Patrón de diseño recomendado por módulo", con tabla Módulo | `capas_simples` | `hexagonal`, tomada de `modules[*].pattern_summary` (R3.7).
2. Una sección "Criterio de la secuencia de migración" dice que la secuencia se ordena por puntuación de acoplamiento ascendente, que el empate se resuelve por nombre de módulo, y que esa puntuación es la lectura que el Skill hace de "de menor a mayor complejidad" de FAS-3 (decisión P-14, confirmada por el usuario; R1.6).
3. Una sección "Heurísticas y limitaciones conocidas" lista las reglas de Fargate, App Runner y cohesión, y numera las limitaciones `L1`, `L2`, ... (por ejemplo, L1: el bucle sin paginar solo se reconoce en `for x in <consulta>.all()`; L2: App Runner exige que todo el módulo sea GET público). `test_s01_limitations.py` exige al menos una prueba `test_limitation_L<n>_...` por cada limitación (R2.7).
4. Una sección "Restricciones de compatibilidad": solo Python, Flask y SQLAlchemy; solo AWS; sin refactorizar la lógica de negocio (ETI-2, R29.2).

**Estrategia de pruebas y puerta de salida (Skill 01).**

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_s01_manifest_contract.py` | Esquema válido para el manifiesto versionado; BOM (carga con y sin BOM en los cinco cargadores, con Manifiestos generados por Hypothesis); ida y vuelta JSON; 29 endpoints, 5 módulos y conteos de anti-patrones de `CORRECCIONES_POST_VALIDACION.md`; desempate de la secuencia y repetibilidad | R1.1 a R1.5 |
| `test_s01_compute_target_fixtures.py` | Fargate para el bucle sin paginar, App Runner para el módulo GET público sin efectos secundarios, invariante `lambda + fargate + app_runner + requires_transformation = total`, Monolito_Referencia con 29 `lambda` y una sola transformación | R2 |
| `test_s01_recommended_pattern.py` | Propiedades de determinismo y monotonía sobre `migration_complexity`; partición `capas_simples + hexagonal = total`; regresión 6 y 23 | R3 |
| `test_s01_privacy.py` | Sin sockets (se sustituye `socket.socket`), sin archivo centinela, hash del árbol del monolito sin cambios salvo el manifiesto, advertencia de restricción con un directorio sin Flask | R4 |
| `test_s01_limitations.py` | Una prueba por limitación declarada en `SKILL.md` | R2.7 |
| Pruebas existentes | `test_blueprint_discoverer.py`, `test_endpoint_extractor.py`, `test_integration.py`, `test_properties.py`, `test_manifest_antipatterns.py`, `test_final_validation.py` sin debilitar aserciones; solo se admiten cambios para campos nuevos o ids de brecha corregidos | R1.7 |

*Puerta de salida del Skill 01.* (1) `python -m pytest -m skill01` en verde y aislado; (2) el manifiesto versionado coincide con el que produce el Skill (paso de CI "Versioned manifest is up to date") y valida contra el esquema; (3) `SKILL.md` conforme y con las cuatro secciones nuevas; (4) `docs/ITERACION_SKILL_01.md` con cada defecto, su corrección, la prueba que falla antes y pasa después, y la cláusula del anteproyecto; (5) el resto de la suite sin regresión. La sesión de Kiro del Skill 01 (R25.4) la aporta el usuario.

---

### Skill 02 — Migrador de persistencia (OG-2, RES-2, PLA-1, OE3-3 Aurora)

**Qué cambia respecto del código actual.** Hoy el script escribe `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md`, y detecta nombres de modelos y usos de funciones SQLite. Su `SKILL.md` promete además `db-layer/`, `alembic/` y `config-ssm.yaml` (H-3). El diseño genera esas salidas, corrige las plantillas (Transform, parámetros, IAM) y hace que lo declarado y lo creado coincidan.

| Archivo | Clase o función | Cambio | Requisito |
|---------|-----------------|--------|-----------|
| `scripts/model_adapter.py` (nuevo) | `ModelSpecExtractor` | Por AST extrae de cada clase `db.Model` el nombre de tabla, las columnas (tipo, `nullable`, `primary_key`, `unique`, `index`, `server_default`), las claves foráneas (`ForeignKey('tabla.col')`) y las relaciones. No importa Flask ni SQLAlchemy. | R6.1, R7.1 |
| `scripts/model_adapter.py` | `ModelAdapter` | Reescribe cada módulo de modelos como SQLAlchemy puro. Quita `from app.extensions import db`; importa solo los tipos usados desde `sqlalchemy`; sustituye `db.Model` por `Base`, `db.Column`/`db.Integer`/`db.String`/... por sus nombres de SQLAlchemy, `db.relationship` por `relationship` y `db.ForeignKey` por `ForeignKey`; cambia `from app.models.x import Y` por `from .x import Y`; traduce `server_default` SQLite (`datetime('now')`, `CURRENT_TIMESTAMP`, `'0'`/`'1'` en booleanos) a `func.now()` y `true()`/`false()`. Copia sin cambios los métodos y los valores `default=` del lado Python. Todo uso de `db.` que no pueda traducir se deja tal cual y se lista en el informe con archivo y línea (el desarrollador lo revisa). | R6.1, R6.2 |
| `scripts/model_adapter.py` | `ModelAdapter.write_package` | Escribe `db-layer/models/__init__.py`, `base.py` (`Base = declarative_base()`) y un módulo por archivo de modelo; escribe `db-layer/connection.py` (referencia de conexión: lee `DB_PROXY_ENDPOINT`, `DB_NAME` y `DB_SECRET_ARN`, resuelve las credenciales con Secrets Manager y crea el engine con `pool_pre_ping`). | R5.3, R6.1 |
| `scripts/sql_portability.py` (nuevo) | `SqlPortabilityReporter` | Reutiliza la detección AST de `ModelAnalyzer._detect_sqlite_functions` y escribe `sql-portability-report.json` con archivo, línea, función, formatos resueltos y la expresión PostgreSQL por formato. | R6.4, R6.5 |
| `scripts/sql_portability.py` | `StrftimeFormatResolver` | Resuelve el primer argumento de `func.strftime`: si es una constante, la usa; si es un nombre, reúne las asignaciones de constantes a ese nombre en la misma función. En `reportes/routes.py:149` obtiene `%Y-%m`, `%Y-%W` y `%Y-%m-%d`. Si no resuelve, marca `resolved: false` y exige revisión manual. | R6.4, R6.5 |
| `scripts/sql_portability.py` | `STRFTIME_TO_POSTGRES` y `translate_format(fmt, column)` | Tabla de D-12. Soporta `%Y %m %d %H %M %S %j %W %%`; un código no soportado devuelve `None` y queda para revisión manual. `%W` usa la expresión exacta de SQLite, nunca `WW`. | R6.5, R6.7 |
| `scripts/alembic_scaffold.py` (nuevo) | `AlembicScaffolder` | Escribe `alembic/alembic.ini`, `env.py` (lee `DATABASE_URL`; en modo `--sql` usa `postgresql://` sin conectar), `script.py.mako` y `versions/0001_initial.py`. | R7.1 |
| `scripts/alembic_scaffold.py` | `AlembicScaffolder.render_initial_revision` | Genera estáticamente `upgrade()` con un `op.create_table` por modelo (claves primarias, foráneas, únicas e índices) y `downgrade()` con los `drop` en orden inverso. Ordena las tablas topológicamente por claves foráneas; un ciclo detiene la generación con un mensaje que nombra las tablas. | R7.1 a R7.3 |
| `scripts/generate_persistence.py` | `VPCTemplateGenerator` | `Transform: AWS::Serverless-2016-10-31`; el CIDR pasa a ser el parámetro `VpcCidr`; subredes derivadas con `!Cidr`; sin región ni cuenta fijas. | R28.1, R28.2 |
| `scripts/generate_persistence.py` | `RDSTemplateGenerator` | `Transform` SAM; se conserva `EngineVersion: '15.4'` (referencia de la imagen de PostgreSQL_Prueba, D-10). | R28.1 |
| `scripts/generate_persistence.py` | `SSMTemplateGenerator` (nueva) | Escribe `template-ssm.yaml` con `AWS::SSM::Parameter` (`/${EnvironmentName}/db/proxy-endpoint`, `/db/name`, `/db/secret-arn`, `/db/port`), con valores importados de los exports del stack RDS. Solo referencias; ningún valor secreto. | R5.1, R5.4 |
| `scripts/generate_persistence.py` | `generate_deployment_guide` | Se reemplaza el `rds-db:connect` con `Resource: '*'` por `secretsmanager:GetSecretValue` sobre el ARN del secreto (el proxy usa `IAMAuth: DISABLED`); se documentan el orden de despliegue, `alembic upgrade head` y `downgrade -1` desde un equipo con acceso a la VPC; se mantiene el procedimiento manual de datos como recomendación para el desarrollador (el Skill no mueve datos); se añaden la advertencia de revisión profesional y la nota de dependencia de servicios propietarios. | R7.5, R28.3 a R28.5 |
| `scripts/generate_persistence.py` | `main` | Escribe los archivos nuevos. No abre conexiones, no ejecuta Alembic, no usa `DATABASE_URL`. | R7.4 |
| `SKILL.md` | salidas declaradas | Lista exactamente lo que el script crea (ver abajo). | R5.3, R29.1 |
| `templates/` | (nuevo, R24.3) | `template-vpc.reference.yaml`, `template-rds.reference.yaml`, `template-ssm.reference.yaml`: salida del generador para el Monolito_Referencia con parámetros por defecto, validadas con cfn-lint. | R24.3 |

**Reglas de adaptación de modelos (comprobables).**

| Regla | Entrada del monolito | Salida adaptada |
|-------|----------------------|-----------------|
| A1 | `from app.extensions import db` | `from sqlalchemy import ...` y `from .base import Base` |
| A2 | `class X(db.Model)` | `class X(Base)` |
| A3 | `db.Column(db.String(100), ...)` | `Column(String(100), ...)` |
| A4 | `db.ForeignKey('clientes.id')` | `ForeignKey('clientes.id')` |
| A5 | `server_default=text("(datetime('now'))")` | `server_default=func.now()` |
| A6 | `db.session` o `db.Query` en un método | sin cambios, listado en `adaptation_warnings` |

Los modelos del monolito usan solo valores `default=` del lado Python, de modo que las reglas A5 y A6 no se activan en el Monolito_Referencia. Se prueban con modelos sintéticos de prueba para que no queden sin cobertura.

**Contrato.** Entrada: `--manifest`, `--monolith`, `--output` (por defecto `serverless-output/persistence`), `--db-name`, `--vpc-cidr`. Salida exacta, declarada en `SKILL.md`:

```
template-vpc.yaml  template-rds.yaml  template-ssm.yaml  DEPLOYMENT_GUIDE.md  sql-portability-report.json
db-layer/models/__init__.py  db-layer/models/base.py  db-layer/models/<un módulo por archivo de modelos>.py  db-layer/connection.py
alembic/alembic.ini  alembic/env.py  alembic/script.py.mako  alembic/versions/0001_initial.py
```

Códigos de salida: 0 éxito, 1 manifiesto inexistente o inválido, 2 monolito inexistente, 3 ciclo de claves foráneas. Para el Monolito_Referencia: 5 modelos, 5 tablas, un uso de `func.strftime` (`app/blueprints/reportes/routes.py`, línea 149) con tres formatos.

**Informe de portabilidad SQL.** Para el Monolito_Referencia, `sql-portability-report.json` contiene, por cada formato resuelto, la expresión PostgreSQL que el desarrollador debe aplicar:

| Formato SQLite | Expresión PostgreSQL |
|----------------|----------------------|
| `%Y-%m` | `to_char(<col>, 'YYYY-MM')` |
| `%Y-%m-%d` | `to_char(<col>, 'YYYY-MM-DD')` |
| `%Y-%W` | `to_char(<col>, 'YYYY') \|\| '-' \|\| lpad((((extract(doy from <col>)::int - 1) + 7 - ((extract(dow from <col>)::int + 6) % 7)) / 7)::text, 2, '0')` |

El Skill recomienda y no reescribe el código del monolito (ALC-X-3); por eso GAP-04 solo llega a `parcial` en la rúbrica.

**`SKILL.md` resultante.** Conserva el frontmatter y los pasos 1 a 4 actuales. Cambios: la sección "Output generado" lista exactamente los archivos de arriba (sin `config-ssm.yaml`); el Paso 3 presenta la tabla de funciones SQLite con la expresión por formato; el Paso 4 explica `alembic upgrade head` y `alembic downgrade -1` desde un equipo con acceso a la VPC; una sección "Limitaciones" declara que el Skill no se conecta a ninguna base, no migra datos, no genera Redis ni ElastiCache y no reescribe consultas; el comando usa `python <SKILL_DIR>/scripts/generate_persistence.py`.

**Estrategia de pruebas y puerta de salida (Skill 02).**

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_s02_templates.py` | cfn-lint sin errores en VPC, RDS y SSM; `Transform` presente; parámetros de CIDR y entorno; sin identificadores de cuenta o región; el conjunto de rutas del `SKILL.md` es igual al creado; ningún valor secreto en la salida; ejecución sobre el manifiesto versionado sin depender de otro Skill | R5, R28.1, R28.2 |
| `test_s02_models.py` | Importación de `db-layer/models` con `flask` y `flask_sqlalchemy` bloqueados; CREATE TABLE compilado con el dialecto PostgreSQL de SQLAlchemy sin servidor, con tantas tablas como modelos (5); hashes del monolito sin cambios; reglas A1 a A6 con modelos sintéticos; informe con un uso de `func.strftime` en la línea 149 | R6.1 a R6.5 |
| `test_s02_alembic.py` | `alembic upgrade head --sql` produce un `CREATE TABLE` por modelo en orden compatible con las claves foráneas (propiedad sobre grafos de dependencia generados con Hypothesis); `downgrade` en `--sql` elimina en orden inverso; generación con red bloqueada y sin `DATABASE_URL` | R7.1 a R7.4 |
| `test_s02_postgres.py` (marcador `postgres`) | Contra PostgreSQL_Prueba: `upgrade` crea 5 tablas con claves primarias y foráneas iguales a las de los modelos adaptados; `downgrade` no deja tablas; ciclo `upgrade`, `downgrade`, `upgrade` con esquema igual; ida y vuelta de una fila por modelo con Hypothesis (ejemplos acotados); equivalencia de los tres formatos de `strftime` contra SQLite en memoria con fechas de enero | R6.6, R6.7, R7.6, R7.7 |
| `test_sqlite_detection.py` | Existente; se conserva | R6.4 |

La prueba de equivalencia de `strftime` (R6.7) usa filas `OrdenTrabajo` con `fecha_completado` en `2023-01-01` (domingo), `2024-01-01` (lunes), `2024-01-07`, `2024-01-08`, `2024-12-31` y una fecha de mitad de año, con totales `Numeric(10,2)`. Compara en ambos motores período, conteo y suma (la suma de SQLite se redondea a centavos para compararla con `NUMERIC`). Una prueba de contraste confirma que la sustitución ingenua `to_char(c, 'YYYY-WW')` no coincide con SQLite para esas fechas: así el conjunto de datos demuestra que ejercita la diferencia.

*Puerta de salida del Skill 02.* (1) `python -m pytest -m skill02` en verde; (2) las pruebas `postgres` se **ejecutan** (0 omitidas) en CI y en la máquina que cierra el Skill; una omisión por falta de PostgreSQL_Prueba (CLI de Docker ausente, motor sin iniciar y sin servicio de CI) no cierra la puerta (R7.9); (3) `SKILL.md` conforme y con salida declarada igual a la creada; (4) `docs/ITERACION_SKILL_02.md`; (5) suite completa sin regresión. Evidencia del usuario: la sesión de Kiro del Skill 02.

---

### Skill 03 — Orquestador de coexistencia Strangler Fig (OG-3, OG-5, OE3-3, MAR-1, RES-3)

**Qué cambia respecto del código actual.** Hoy `generate_strangler.py` produce la fase 0 (todo al monolito, con el authorizer también sobre el login), un authorizer con política de una sola ruta y `routing-rules.json` con las fases 1 a N como datos sin plantilla (H-2, H-6). El API completo de T3 sale de `experiment/treatment-3/build_api_template.py`, que no es un Skill. El diseño traslada esa capacidad al Skill, la hace por fase, corrige el authorizer y añade rollback, Fargate y App Runner.

La estructura de módulos hermanos sigue D-3: `generate_strangler.py` conserva `main()` y los generadores del authorizer; `phase_builder.py` y `compute_templates.py` contienen los constructores nuevos. Los tres se importan por la ruta del propio script.

| Archivo | Clase o función | Cambio | Requisito |
|---------|-----------------|--------|-----------|
| `scripts/generate_strangler.py` | `AuthorizerCodeGenerator.generate_handler` | (1) La política `Allow` usa `allow_resource(method_arn)`, que reduce `arn:aws:execute-api:<r>:<c>:<api>/<stage>/<METHOD>/<ruta>` a `arn:aws:execute-api:<r>:<c>:<api>/<stage>/*/*` (D-14); el `Deny` conserva `Resource: '*'`. (2) El modo de falla de DynamoDB se lee de `REVOCATION_FAIL_MODE` (`open` por defecto, P-12): con `open` un error de DynamoDB permite el token y lo registra; con `closed` lo niega. (3) Se mantienen `algorithms=['HS256']` (rechaza `none`), la verificación de `exp` y la clave `token_jti`. (4) El secreto sigue viniendo solo de `JWT_SECRET_KEY`. | R8.1 a R8.3, R8.5, R9.3 |
| `scripts/generate_strangler.py` | `AuthorizerTemplateGenerator` | Parámetro `RevocationFailMode` (`open`, `closed`; por defecto `open`) hacia la variable de entorno; `Tracing: Active` en la función; retención de logs como parámetro; la tabla conserva `token_jti` y `expires_at` (TTL). | R8.4, R8.5, R10.5, R28.2 |
| `scripts/phase_builder.py` (nuevo) | `ModuleFunctionBuilder` (C03.2) | Por cada módulo con endpoints de `compute_target = lambda`, un recurso `AWS::Serverless::Function` con `Runtime`, `MemorySize` y `Timeout` como parámetros, `Handler` y `CodeUri` en forma de objeto S3 con `LambdaCodeBucket` y `<Modulo>CodeKey` como parámetros (D-7), `Tracing: Active`, y un rol propio de permisos mínimos. Variables de entorno: `ENVIRONMENT`, `TOKENS_TABLE` (importada del stack del authorizer), `DB_PROXY_ENDPOINT`, `DB_NAME` y `DB_SECRET_ARN` (parámetros de tipo `AWS::SSM::Parameter::Value<String>` con las rutas de `template-ssm.yaml`), `JWT_SECRET_KEY` (parámetro `NoEcho`, sin valor por defecto) y, solo en módulos con un endpoint de transformación, `S3_BUCKET_ADJUNTOS`. | R10.1 |
| `scripts/phase_builder.py` | `ModuleFunctionBuilder` (rol) | Permisos derivados del manifiesto: `secretsmanager:GetSecretValue` sobre `DB_SECRET_ARN`; `dynamodb:GetItem` y `dynamodb:PutItem` sobre el ARN de la tabla solo si el módulo tiene `AP-token-blacklist`; `s3:PutObject` sobre `<bucket>/*` solo si tiene un endpoint de transformación; `AWSLambdaBasicExecutionRole` y `AWSXRayDaemonWriteAccess`; `AWSLambdaVPCAccessExecutionRole` y `VpcConfig` solo con el parámetro `AttachToVpc = true` (subredes y grupo de seguridad importados del stack de VPC). Los permisos que el manifiesto no revela (por ejemplo SES) los agrega el desarrollador y la guía lo dice. | R10.1, R28.3 |
| `scripts/phase_builder.py` | `PhaseApiBuilder.render(migrated)` (C03.3) | Función pura: dado el conjunto de módulos migrados, devuelve la plantilla completa del API (D-4, D-5): `RestApi`, `Authorizer` (TTL como parámetro, 300 por defecto), un `Resource` por segmento de ruta, un `Method` por cada endpoint del manifiesto, `ApiDeployment<hash8>`, `Stage` con `TracingEnabled: true`, el VPC Link y el NLB hacia el monolito (como hoy), el catch-all `{proxy+}` hacia el monolito con authorizer para las rutas que el manifiesto no lista, y las funciones de los módulos migrados con sus `AWS::Lambda::Permission`. | R9.1, R9.2, R10.2 a R10.5 |
| `scripts/phase_builder.py` | `PhaseApiBuilder` (reglas de ruta) | Para cada endpoint: `AuthorizationType: NONE` si `auth_required = false`, `CUSTOM` con el authorizer si es `true` (D-13); destino `lambda:<modulo>` si el módulo está migrado y `compute_target = lambda`, `lambda:uploads` solo con `--uploads-integration uploads` y `requires_architectural_transformation = true` (D-6), y `monolith` en cualquier otro caso. Los endpoints con `fargate` o `app_runner` quedan en `monolith` y su `deferred_target` se registra en `routing-rules.json`. | R9.1, R10.3 |
| `scripts/phase_builder.py` | `RollbackBuilder.render(k, module)` (C03.5) | `PhaseApiBuilder.render(S_k \ {module})`, es decir, la fase k con ese módulo sin migrar. Depende solo del conjunto de módulos, así que aplicarlo dos veces da el mismo resultado y no altera las rutas de los demás módulos. | R11.1 a R11.3 |
| `scripts/compute_templates.py` (nuevo) | `ComputeTemplateBuilder.fargate` (C03.4) | Si el manifiesto tiene endpoints `fargate`: `template-fargate.yaml` con `AWS::ECS::Cluster`, `AWS::ECS::TaskDefinition` (imagen como parámetro), `AWS::ECS::Service` (Fargate), `AWS::ElasticLoadBalancingV2::TargetGroup`, `AWS::Logs::LogGroup`, y subredes y grupo de seguridad como parámetros con los nombres de las salidas de la VPC del Skill 02 (`PrivateSubnet1`, `PrivateSubnet2`, `LambdaSG`). Rol de ejecución limitado a extracción de imagen, escritura de logs y lectura de los parámetros SSM que la plantilla declara. | R12.1, R12.5 |
| `scripts/compute_templates.py` | `ComputeTemplateBuilder.app_runner` | Si hay endpoints `app_runner`: `template-app-runner.yaml` con `AWS::AppRunner::Service`, `AWS::AppRunner::ObservabilityConfiguration` (trazado X-Ray), imagen como parámetro y el mismo criterio de mínimo privilegio. | R12.2, R12.5 |
| `scripts/compute_templates.py` | `ComputeTemplateBuilder.omitted_notice` | Sin endpoints `fargate` ni `app_runner`, no escribe esas plantillas; la consola y la guía dicen que ningún endpoint las requiere. | R12.3 |
| `scripts/generate_strangler.py` | `RoutingRulesGenerator` | `routing-rules.json` pasa a listar, por fase, una ruta por endpoint con `module`, `method`, `path`, `target`, `integration_type`, `authorization` y `deferred_target`, más el catch-all; ver *Data Models*. | R10.3 |
| `scripts/generate_strangler.py` | `generate_deployment_guide` | Orden de despliegue (VPC, RDS, SSM, authorizer, plantilla de la fase k), empaquetado del código del desarrollador en S3, contrato de escritura de la tabla de revocación (`token_jti`, `expires_at`), modo de falla y su riesgo, retraso de revocación con TTL de caché mayor que 0, cómo avanzar de fase (desplegar la plantilla k+1 o cambiar un parámetro declarado), cómo revertir un módulo (desplegar `rollback/...`) y cómo invocarlo desde un pipeline (sin generar el pipeline, P-13); advertencias ETI. | R8.4, R8.5, R10.4, R11.4 |
| `scripts/generate_strangler.py` | `main` | Escribe `template-api-gateway.yaml` (= fase 0), `phases/`, `rollback/`, `compute/` (si aplica), `authorizer/`, `routing-rules.json` y la guía. Nuevo `--uploads-integration {module,uploads}` (por defecto `module`). El secreto JWT no se escribe nunca. | R8.6, R10 |
| `templates/` | (nuevo) | `template-api-gateway.reference.yaml` (fase 0 del Monolito_Referencia), `template-api-phase.reference.yaml` (fase 2), `template-authorizer.reference.yaml`, `template-fargate.reference.yaml` y `template-app-runner.reference.yaml` (del Manifiesto de tres destinos). | R24.3 |

`experiment/treatment-3/build_api_template.py` deja de ser el origen del API de T3: la sesión de T3 usa la salida de la fase N del Skill 03. El archivo se conserva como registro del experimento anterior.

**Contrato.** Entrada: `--manifest`, `--output` (por defecto `serverless-output/strangler`), `--api-stage`, `--monolith-url`, `--uploads-integration`; `--jwt-secret` sigue obsoleto e ignorado. Salida:

```
template-api-gateway.yaml  template-authorizer.yaml  authorizer/{lambda_function.py,requirements.txt}
phases/template-api-phase-<k>.yaml            (k = 1..N, N = número de fases del manifiesto)
rollback/template-api-phase-<k>-without-<modulo>.yaml   (una por cada par k, módulo migrado en k)
compute/template-fargate.yaml  compute/template-app-runner.yaml   (solo si el manifiesto los requiere)
routing-rules.json  DEPLOYMENT_GUIDE.md
```

Para el Monolito_Referencia: 5 fases, 15 plantillas de rollback (5 + 4 + 3 + 2 + 1) y ninguna plantilla de Fargate ni App Runner. Códigos de salida: 0 éxito, 1 manifiesto inexistente, 2 manifiesto inválido.

**Estados de despliegue de una fase.** Una fase se activa desplegando su plantilla sobre el mismo stack; el cambio entre k y k+1 se limita al recurso de función, su permiso y las rutas de un módulo.

```mermaid
stateDiagram-v2
    [*] --> Fase0
    Fase0: Fase 0, todo al monolito
    Fase1: Fase 1, modulo 1 en Lambda
    FaseK: Fase k, modulos 1 a k en Lambda
    FaseN: Fase N, todos en Lambda
    Fase0 --> Fase1: desplegar template-api-phase-1
    Fase1 --> FaseK: desplegar template-api-phase-k
    FaseK --> FaseN: desplegar template-api-phase-N
    FaseK --> FaseK: rollback del modulo m, desplegar rollback/phase-k-without-m
    FaseN --> FaseK: rollback de un modulo
```

**`SKILL.md` resultante.** Conserva el frontmatter y los pasos actuales con `python <SKILL_DIR>/scripts/generate_strangler.py --manifest <ruta>`. Añade al Paso 3 la tabla de fases (módulo, endpoints públicos y protegidos, destino), la explicación del contrato de revocación y del modo de falla (por defecto `open`, riesgo declarado; si el usuario decide `closed` basta el parámetro `RevocationFailMode`), el procedimiento para avanzar de fase y para revertir un módulo, y una sección "Limitaciones": los endpoints `fargate` y `app_runner` quedan en el monolito dentro de las plantillas del API y se enrutan cambiando `MonolithURL` (P-8); el Skill no aloja el monolito ni genera pipeline (P-13); el código de las funciones lo aporta el desarrollador.

**Estrategia de pruebas y puerta de salida (Skill 03).**

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_s03_authorizer_handler.py` | Token emitido por Flask-JWT-Extended 4.5.3 con la misma clave devuelve `Allow` con `principalId` y rol; vencido, firma alterada y algoritmo `none` devuelven `Deny`; `jti` revocado devuelve `Deny`; falla de DynamoDB en modo `open` y `closed`; la prueba de la política con caché pasa de `xfail` a normal | R8.1 a R8.5, R9.3 |
| `test_s03_templates.py` | La prueba de login detrás del authorizer pasa de `xfail` a normal; cfn-lint de todas las plantillas; `Transform` presente; ningún valor del secreto centinela en los archivos | R8.6, R9.1, R9.2, R9.4 |
| `test_s03_phases.py` | Para cada fase k de 0 a N: cfn-lint sin errores; cada endpoint del manifiesto tiene exactamente un `Method` cuyo destino coincide con `routing-rules.json`; los módulos migrados hasta k resuelven a su función y los demás al monolito; la diferencia entre k y k+1 se limita a un recurso de función, su permiso y las rutas del módulo; `Tracing: Active` y `TracingEnabled: true`; `sam validate --lint` si hay SAM_CLI | R10.1 a R10.6 |
| `test_s03_rollback.py` | Propiedades (Hypothesis) sobre manifiestos generados: el rollback de m en la fase k es igual a la fase k con m sin migrar; no cambia las rutas de los demás módulos; es idempotente | R11 |
| `test_s03_compute_templates.py` | Con `fixtures/manifest-three-targets.json`: Fargate y App Runner generados y validados con cfn-lint; mínimo privilegio del rol; omisión con aviso cuando no hay endpoints | R12 |
| `test_s03_routing_rules.py`, `test_s03_cli_and_guide.py` | Existentes, ampliados con el contrato de `routing-rules.json` y el contenido de la guía | R10.3, R8.4, R11.4 |
| `_test_support/test_cross_skill_contracts.py` | Todo `Fn::ImportValue` de las plantillas de los Skills 03 a 05 corresponde a una salida exportada por las plantillas del Skill 02 o del authorizer, usando `cfn.imports` y `cfn.exports` | R10, R12.1 |

La prueba de caché (R9.3) usa `simulate_api_gateway_cache(token, requests)` de `skills/_test_support/apigw.py`: devuelve la política de la primera petición con el token y la aplica a las siguientes con la regla de comodines de IAM de `execute-api`; la propiedad compara esa decisión con la que da el authorizer ejecutado en cada petición.

*Puerta de salida del Skill 03.* (1) `python -m pytest -m skill03` en verde, incluidas las dos pruebas que dejan de ser `xfail`; (2) cfn-lint sin errores en las plantillas de las fases 0 a N, de rollback y de cómputo; (3) `SKILL.md` conforme; (4) `docs/ITERACION_SKILL_03.md`; (5) `test_cross_skill_contracts.py` en verde; (6) suite completa sin regresión. Evidencia del usuario: la sesión de Kiro del Skill 03. El despliegue real de las fases lo mide E4, no esta puerta.

---

### Skill 04 — Migrador de uploads (OE3-3 S3, RES-4, PLA-2, ETI-4)

**Qué cambia respecto del código actual.** El Skill 04 detecta endpoints con `AP-local-filesystem`, genera el bucket S3 y la función de POST prefirmado, y las guías. Le faltan la evaluación de estrategias (RES-4 la exige en su definición), la autorización del endpoint `/upload-url`, el trazado X-Ray, los orígenes como parámetro y la restricción del permiso al prefijo de subida.

| Archivo | Clase o función | Cambio | Requisito |
|---------|-----------------|--------|-----------|
| `scripts/strategy_evaluation.py` (nuevo) | `StrategyEvaluator` (C04.1) | Genera `STORAGE_STRATEGY_EVALUATION.md`. Evalúa las estrategias de P-10 (por defecto: POST prefirmado a S3, carga a través de API Gateway y Lambda, sistema de archivos EFS y distribución con CloudFront) en las dimensiones límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa. `STRATEGIES` es una tabla de datos con una celda de texto no vacía por estrategia y dimensión, y la fuente de cada cifra (documentación de AWS). El generador no consulta la red. | R13.1, R13.2 |
| `scripts/strategy_evaluation.py` | `StrategyEvaluator.recommend` | Para cada endpoint detectado indica la estrategia recomendada y la justifica con al menos un dato del manifiesto (id y ubicación del anti-patrón) o de las opciones: con el valor por defecto `--max-file-size 16` la carga a través de API Gateway y Lambda queda descartada porque Lambda admite 6 MB de carga síncrona y API Gateway 10 MB. Indica qué estrategias evaluadas quedan sin IaC. | R13.3, R13.4 |
| `scripts/generate_uploads.py` | `S3TemplateGenerator` | `Transform` SAM; `AllowedOrigins` pasa a ser un parámetro `CommaDelimitedList` cuyo valor por defecto es la lista de `--allowed-origins`; se conservan bloqueo de acceso público, cifrado, versionado, ciclo de vida y política de transporte seguro. Con un origen `*` la consola y la guía emiten una advertencia. | R14.1, R14.3, R28.2 |
| `scripts/generate_uploads.py` | `LambdaTemplateGenerator` | (1) Parámetro `AuthorizerFunctionArn` (sin valor por defecto) y `Auth` en `PresignedApi` con `DefaultAuthorizer` y `AddDefaultAuthorizerToCorsPreflight: false`: es el mecanismo de asociación del authorizer y no acopla el Skill al Skill 03, porque el ARN llega por parámetro (la guía indica tomarlo de la salida `AuthorizerFunctionArn` del stack del Skill 03). (2) `Tracing: Active` en la función y `TracingEnabled: true` en el API. (3) `Cors.AllowOrigin` desde el parámetro `AllowedOrigin`. (4) El permiso pasa de `${BucketArn}/*` a `${BucketArn}/uploads/*`, que es el prefijo de `generate_s3_key`. | R14.2, R14.3, R14.4, R14.6 |
| `scripts/generate_uploads.py` | `_PRESIGNED_HANDLER_SOURCE` | El encabezado `Access-Control-Allow-Origin` toma el valor de la variable `ALLOWED_ORIGIN` (parámetro de la plantilla) en vez de `*`; `filename` y `content_type` se leen de la cadena de consulta o, si no están, del cuerpo JSON (para el caso `--uploads-integration uploads` del Skill 03). Se conservan `content-length-range`, clave exacta, `Content-Type` y saneo del nombre. | R14.3, R14.5 |
| `scripts/generate_uploads.py` | `MigrationGuideGenerator`, `DeploymentGuideGenerator` | Documentan el cambio de contrato (de `multipart/form-data` a dos pasos) con el procedimiento para actualizar el cliente, el parámetro `AuthorizerFunctionArn`, la advertencia de orígenes y las advertencias ETI (revisión profesional, servicios propietarios). | R14.7, R28.4, R28.5 |
| `scripts/generate_uploads.py` | `OutputWriter` | Escribe también `STORAGE_STRATEGY_EVALUATION.md`. Sin endpoints con `AP-local-filesystem` conserva el código de salida 2. | R13.5 |
| `templates/` | (nuevo, R24.3) | `template-s3.reference.yaml` y `template-presigned-lambda.reference.yaml` (Monolito_Referencia, parámetros por defecto). | R24.3 |

Las pruebas existentes cambian de forma mínima: el ayudante `cors_origins` de `test_s04_templates.py` resuelve el parámetro `AllowedOrigins` con su valor por defecto antes de comparar con `DEFAULT_ORIGINS`, de modo que la aserción sobre la lista efectiva de orígenes se conserva.

**Contrato.** Entrada: `--manifest`, `--output` (por defecto `serverless-output/uploads`), `--bucket-name`, `--max-file-size`, `--allowed-extensions`, `--allowed-origins`. Salida: `template-s3.yaml`, `template-presigned-lambda.yaml`, `presigned-function/{lambda_function.py,requirements.txt}`, `STORAGE_STRATEGY_EVALUATION.md`, `MIGRATION_GUIDE.md`, `DEPLOYMENT_GUIDE.md`. Códigos de salida: 0 éxito, 1 manifiesto inexistente o sin módulos, 2 sin endpoints con `AP-local-filesystem` (el Monolito_Referencia tiene uno).

**Estructura de `STORAGE_STRATEGY_EVALUATION.md`.** (1) Endpoints detectados y parámetros usados. (2) Tabla de estrategias por dimensión, sin celdas vacías. (3) Estrategia recomendada por endpoint con su justificación. (4) Estrategia con IaC generado (POST prefirmado) y estrategias evaluadas sin IaC. (5) Fuentes y fecha de las cifras. (6) Advertencia de revisión profesional.

**`SKILL.md` resultante.** Conserva frontmatter y pasos con `python <SKILL_DIR>/scripts/generate_uploads.py --manifest <ruta> --bucket-name <nombre>`. El Paso de presentación incorpora la tabla de estrategias y la recomendación; el de despliegue explica el orden (S3, luego la función con `AuthorizerFunctionArn`); la sección "Limitaciones" declara que CloudFront, EFS y la carga por API Gateway y Lambda se evalúan pero no se generan, y que el cambio de contrato exige actualizar al cliente (causa raíz "cambio de contrato externo", GAP-02 queda `parcial`).

**Estrategia de pruebas y puerta de salida (Skill 04).**

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_s04_strategy_evaluation.py` | Tabla completa (ninguna celda vacía, propiedad sobre `--max-file-size` y `--allowed-extensions` generados); la justificación cita un dato del manifiesto o de las opciones; IaC solo de la estrategia seleccionada; salida con código 2 sin endpoints | R13 |
| `test_s04_templates.py` | La prueba `test_presign_endpoint_requires_authorization` pasa de `xfail` a normal; cfn-lint; `Transform`; parámetros de origen; advertencia con `*`; permiso solo `s3:PutObject` sobre `uploads/*`; `Tracing: Active` y `TracingEnabled: true`; bucket privado, cifrado y CORS restringido | R14.1 a R14.4, R14.6, R14.8 |
| `test_s04_presigned_handler.py` | Existente: condiciones del POST prefirmado y saneo del nombre; se añade lectura desde cuerpo JSON y encabezado CORS parametrizado | R14.5 |
| `test_s04_detection_cli_guides.py` | Existente: se añade `STORAGE_STRATEGY_EVALUATION.md` a los archivos documentados; guía con el cambio de contrato | R13, R14.7 |

*Puerta de salida del Skill 04.* (1) `python -m pytest -m skill04` en verde, con el `xfail` convertido; (2) cfn-lint sin errores; (3) `SKILL.md` conforme; (4) `docs/ITERACION_SKILL_04.md`; (5) suite sin regresión. Evidencia del usuario: la sesión de Kiro del Skill 04.

---

### Skill 05 — Validador, observabilidad y operación (RES-5, OG-4, OG-5, OE1-2, MET-2)

**Qué cambia respecto del código actual.** El Validador hoy busca texto en las plantillas, cuenta `compute_target == "lambda"` como cobertura y fija en 14 el número de brechas (H-8). Por la decisión P-1 a, además de validar, el Skill 05 genera la observabilidad y la operación. Los tres roles comparten un único script de entrada (D-3).

| Archivo | Clase o función | Cambio | Requisito |
|---------|-----------------|--------|-----------|
| `scripts/template_inventory.py` (nuevo) | `TemplateInventory` | Lector de bloque para plantillas YAML o JSON con la biblioteca estándar: devuelve, por plantilla, `Transform`, parámetros y recursos (id lógico, `Type`, bloque de propiedades como texto). Sirve a las reglas de brecha, a la observabilidad y a las pruebas de mutación. No sustituye a cfn-lint. | R16.3, R17.4 |
| `scripts/validate_infrastructure.py` | `TemplateValidator` (C05.1, reemplaza la validación por texto de `FileValidator`) | Ejecuta `cfn-lint --format json` como programa externo e informa cada hallazgo de nivel Error con regla, línea y mensaje; una plantilla con al menos uno es inválida. Si `sam` existe ejecuta además `sam validate --lint` y lo informa; si no, lo marca "no ejecutado" y no lo cuenta como aprobado. Si cfn-lint no está disponible, termina con el mensaje de instalación y el estado `no verificado`, sin emitir "Validación EXITOSA". | R15.1 a R15.4 |
| `scripts/validate_infrastructure.py` | `LambdaCodeValidator` | Para cada archivo de código Lambda generado: sintaxis con `ast`, presencia de `lambda_handler` y dependencias de terceros declaradas en el `requirements.txt` del paquete. | R15.5 |
| `scripts/validate_infrastructure.py` | `CoverageAnalyzer` (C05.2) | Por endpoint, cuatro verificaciones separadas: ruta presente en la plantilla de la fase final, función de cómputo definida, autorización conforme a `auth_required` y anti-patrones bloqueantes resueltos. Los endpoints con `requires_architectural_transformation` se cuentan aparte (para el Monolito_Referencia, 28 directos y 1 con transformación). | R16.1, R16.2 |
| `scripts/gap_tracking.py` (nuevo) | `GapTracker` (C05.3) | Carga `templates/gap-matrix.json` y evalúa las reglas de cada brecha sobre el inventario y los archivos de la salida: `cerrada`, `parcial` o `sin_automatizar`, con la evidencia (archivo y recurso hallado) y los identificadores de las pruebas que verifican el artefacto. El número de brechas sale de la matriz, no de una constante. GAP-03 y GAP-14 tienen `max_status: parcial`. Escribe `gap-coverage.json`. | R16.3 a R16.7 |
| `scripts/observability.py` (nuevo) | `ObservabilityBuilder` (C05.4) | Con `--generate observability`, escribe `observability/template-observability.yaml` a partir del inventario de las plantillas generadas: por función Lambda, alarmas de errores, limitación de concurrencia y duración, un grupo de logs con retención y filtros de métricas; para el API, alarmas de 5XX y latencia; para la capa de datos, alarmas de conexiones del RDS Proxy y de capacidad de Aurora; un tablero por módulo y un tema SNS. Umbrales y retención son parámetros con valores por defecto documentados. No modifica el código de los handlers. | R17.1 a R17.4 |
| `scripts/operations.py` (nuevo) | `OperationsBuilder` (C05.5) | Con `--generate operations`, escribe `operations/events/<endpoint>.json` (evento de API Gateway por endpoint de despliegue directo), `operations/tests/test_handlers_<modulo>.py` (invoca el handler con el evento y comprueba código y formato; la ruta del handler es parámetro y, si no existe, la prueba se omite con mensaje), pruebas del authorizer y de la función de POST prefirmado, `seed_dev_data.py` (a partir de los modelos adaptados, con URL por parámetro y confirmación explícita del destino), `env.json` (claves iguales a las variables de entorno de cada función) y `LOCAL_DEV.md` con `sam local start-api`. Nunca ejecuta nada de lo generado. | R18.1 a R18.5 |
| `scripts/validate_infrastructure.py` | `main` | Nueva opción `--generate {observability,operations,all}`; sin ella valida como hoy. `deployment_ready = true` solo si todos los pasos ejecutados pasan, y lista los no ejecutados. Los nombres de plantilla que el Validador espera se conservan. | R15.6 |
| `scripts/validate_infrastructure.py` | `CRITICAL_GAPS`, `GapAnalyzer` | Se retiran; los reemplaza `GapTracker`. | R16.4 |
| `templates/gap-matrix.json` | (nuevo, copia de `docs/MATRIZ_BRECHAS.json`, D-9) | Catálogo de 14 brechas con capa, causa raíz, severidad, esfuerzo, `max_status`, reglas y pruebas de verificación. | R16, R19 |
| `templates/` | (nuevo, R24.3) | `template-observability.reference.yaml` (salida para el Monolito_Referencia), `seed_dev_data.reference.py`, `env.reference.json`. | R24.3 |

**Reglas de brecha (`GapTracker`).** Cada regla es dato en `gap-matrix.json`, de modo que cambiarla no exige tocar código. La tabla resume el comportamiento esperado para el Monolito_Referencia; son hipótesis de diseño que la evidencia confirma o corrige, no resultados.

| Brecha | Tarea que describe | Artefacto que la cierra | `max_status` | Estado esperado |
|--------|--------------------|-------------------------|--------------|-----------------|
| GAP-01 | Routing manual en los handlers | Rutas declarativas por endpoint en las plantillas del API (no refactoriza el código del handler) | `parcial` | `parcial` |
| GAP-02 | Contrato de upload | POST prefirmado, guía de migración y evaluación de estrategias (el cliente lo actualiza el desarrollador) | `parcial` | `parcial` |
| GAP-03 | Revocación de tokens, fail-open frente a fail-closed | Tabla DynamoDB con TTL, authorizer y modo de falla parametrizado | `parcial` (R16.7) | `parcial` |
| GAP-04 | `strftime` SQLite a PostgreSQL | Informe con la expresión por formato (no reescribe consultas) | `parcial` | `parcial` |
| GAP-05 | Migraciones de esquema | Entorno Alembic y revisión inicial con `upgrade` y `downgrade` | `cerrada` | `cerrada` |
| GAP-06 | VPC y cold start de ElastiCache | VPC con subredes y grupos de seguridad; no genera ElastiCache | `parcial` | `parcial` |
| GAP-07 | Infraestructura con estado (RDS, Redis) | Aurora Serverless v2 y RDS Proxy; no genera Redis | `parcial` | `parcial` |
| GAP-08 | CORS y seguridad del API | Authorizer en rutas protegidas, orígenes como parámetro en S3 y en el API de uploads (los dominios del frontend dependen del contexto) | `parcial` | `parcial` |
| GAP-09 | Observabilidad | Alarmas, tablero, filtros de métricas y X-Ray por función | `cerrada` | `cerrada` |
| GAP-10 | Pruebas serverless | Eventos y pruebas de handler, authorizer y función prefirmada | `cerrada` | `cerrada` |
| GAP-11 | Datos de desarrollo | `seed_dev_data.py` con confirmación de destino | `cerrada` | `cerrada` |
| GAP-12 | Gestión de secretos | Parámetros SSM y referencias a Secrets Manager sin valores; el secreto JWT sigue siendo parámetro `NoEcho` | `parcial` | `parcial` |
| GAP-13 | Desarrollo local | `env.json` y `sam local start-api` | `cerrada` | `cerrada` |
| GAP-14 | Idempotencia y reintentos | Ninguno (decisión humana) | `parcial` (R16.7) | `sin_automatizar` |

**Confirmación posterior de la tarea `cerrada`.** El Validador informa `cerrada` por artefacto; el Medidor (E3) la confirma ejecutando las pruebas que `gap-coverage.json` lista como `verifying_tests` y la baja a `parcial` si alguna falla o si el artefacto depende de código reutilizado del baseline (D-8, R21.10).

**Contrato.** Entrada: `--manifest`, `--output` (por defecto `serverless-output/validation`), `--workspace` (raíz que contiene `serverless-output/`, por defecto el directorio actual), `--generate`, `--verbose`. Salida de validación: `validation-report.json`, `validation-report.md`, `deployment-checklist.md`, `gap-coverage.json`. Salida de generación: las carpetas `observability/` y `operations/`. Códigos de salida: 0 validación sin errores, 1 manifiesto inexistente, 2 validación con errores, 3 cfn-lint no disponible (`no verificado`).

**`SKILL.md` resultante.** Conserva frontmatter y la referencia a los Skills hermanos con `<SKILLS_DIR>`. Pasos: (1) verificar prerrequisitos y la salida de los Skills 02 a 04; (2) `python <SKILL_DIR>/scripts/validate_infrastructure.py --manifest <ruta> --generate all`; (3) presentar el resultado de cfn-lint y de `sam validate` (o "no ejecutado"), las cuatro verificaciones por endpoint, el estado de las 14 brechas con su evidencia y los pasos no ejecutados; (4) indicar los umbrales y la retención como parámetros; (5) advertir que las pruebas generadas y `seed_dev_data.py` no se ejecutan. La sección "Limitaciones" declara que el Skill no despliega, no ejecuta `sam local`, no instrumenta los handlers y que GAP-03 y GAP-14 exigen una decisión humana.

**Estrategia de pruebas y puerta de salida (Skill 05).**

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_s05_validation_depth.py` | La prueba de rechazo de la plantilla S3 inválida pasa de `xfail` a normal: una plantilla con propiedades inválidas se declara inválida con regla, línea y mensaje | R15.1, R15.7 |
| `test_s05_sam_validate.py` | Con SAM_CLI ausente (se simula quitando `sam` del `PATH`) el paso se informa "no ejecutado" y no suma como aprobado; con cfn-lint ausente el resultado es `no verificado` | R15.2 a R15.4 |
| `test_s05_lambda_code.py` | Sintaxis, `lambda_handler` y dependencias declaradas, con código Lambda generado por Hypothesis (válido, con error de sintaxis, sin handler) | R15.5, R15.6 |
| `test_s05_gap_tracking.py` | Pruebas de mutación sobre la salida: eliminar `DBProxy`, una alarma, el tablero o `Tracing: Active` cambia el estado de la brecha a uno de menor cierre; GAP-03 y GAP-14 no superan `parcial`; el total sale de la matriz; `gap-coverage.json` es consumible por el Medidor sin transformación | R16.3 a R16.7 |
| `test_s05_coverage.py` | Cuatro verificaciones por endpoint y cifras 28 directos y 1 con transformación para el Monolito_Referencia | R16.1, R16.2 |
| `test_s05_observability.py` | cfn-lint de la plantilla; al añadir una función a una plantilla de prueba el Validador informa la alarma faltante (propiedad); umbrales y retención como parámetros; GAP-09 solo `cerrada` con alarma, tablero, filtro de métricas y X-Ray por función | R17 |
| `test_s05_operations.py` | Las pruebas generadas para el authorizer y la función prefirmada se ejecutan y pasan, con casos de éxito y de error; las claves de `env.json` son iguales a las variables de entorno de cada función (propiedad); `seed_dev_data.py` exige confirmación; el Validador no ejecuta nada de lo generado; GAP-10, GAP-11 y GAP-13 `cerrada` solo si los artefactos existen y las pruebas pasan | R18 |
| `test_chain_default_layout.py` | Existente: cadena 01 a 05 con la disposición por defecto verificada con cfn-lint | R26.5 |

*Puerta de salida del Skill 05.* (1) `python -m pytest -m skill05` en verde, con el `xfail` convertido; (2) la cadena completa 01 a 05 con `--generate all` produce plantillas sin errores de cfn-lint; (3) `gap-coverage.json` del Monolito_Referencia lista las 14 brechas con evidencia; (4) `SKILL.md` conforme; (5) `docs/ITERACION_SKILL_05.md`; (6) suite completa sin regresión. Evidencia del usuario: la sesión de Kiro del Skill 05.

---

### Evaluación (OE1, OE4, MET-1, MET-2, MET-3)

La evaluación compara el Baseline (`monolith/serverless_taller/`, salida de Kiro sin Skills) con T3 (Kiro con los cinco Skills sobre una copia limpia del Monolito_Referencia en `experiment/treatment-3/`). Tres medidores (E2 a E4) y un generador de informe (E5) producen archivos JSON versionados con el hash del commit evaluado. Los medidores no editan el código evaluado y no estiman lo que no pueden medir.

```mermaid
flowchart LR
    subgraph Entradas
      RUB[experiment/rubric.json]
      MAT[docs/MATRIZ_BRECHAS.json]
      CASES[functional-cases.json y functional-seed.json]
      RULE[EXPERIMENT_DESIGN.md: regla de MET-1 fijada antes de medir]
      PLAN[deploy-plan.json y cost-rates.json]
    end
    CASES --> E2[E2 measure_functional_coverage.py: ocho cifras]
    RULE --> E2
    RUB --> E3[E3 measure_residual_effort.py]
    MAT --> E3
    PLAN --> E4[E4 measure_deployability.py]
    E2 --> R1[functional-coverage-baseline.json, functional-coverage-t3.json y functional-coverage-summary.json]
    E3 --> R2[residual-effort.json]
    E4 --> R3[deployability.json]
    R1 --> E5[E5 build_report.py]
    R2 --> E5
    R3 --> E5
    E5 --> REP[EVALUATION_REPORT.md]
```

#### E1 — Matriz_Brechas y línea base (OE1, FAS-1)

| Archivo | Contenido | Requisito |
|---------|-----------|-----------|
| `docs/MATRIZ_BRECHAS.json` | Las 14 brechas de `GAP_ANALYSIS.md` con identificador, descripción, capa (`persistencia`, `autenticacion`, `observabilidad`, `operacion` u `otra` con justificación), causa raíz (una de las cuatro de PLA), severidad, esfuerzo en días-persona, Skill responsable (o `ninguno`), `max_status`, reglas de cierre, pruebas de verificación y el enlace de cada anti-patrón (`anti_pattern_links`). Copia idéntica en `skills/skill-05-validator/templates/gap-matrix.json` (D-9). | R19.1, R19.2 |
| `skills/_test_support/test_gap_matrix.py` | 14 brechas; 3 críticas (GAP-02, GAP-05, GAP-07); suma de esfuerzo calculada en 36,75; cada brecha tiene capa y causa raíz únicas; los identificadores usados por los Skills, su documentación y el Medidor existen en la matriz y su descripción no los contradice; `anti_pattern_links` coincide con los `GAP_IDS` de los detectores; la copia del Skill 05 es idéntica; el esfuerzo coincide con `experiment/rubric.json`. | R19.3, R19.4 |
| `experiment/EXPERIMENT_DESIGN.md` | Sección "Experimento preliminar y Baseline" con el prompt exacto, la fecha (2026-04-16), la versión de Kiro tal como consta ("versión disponible en abril de 2026; número de versión no registrado", sin inventar un número) y la ruta de la salida archivada (R19.5); las cifras de Claude tal como las declara el anteproyecto, con su procedencia: Informe_Claude fechado 2026-04-16, conservado fuera del repositorio, modelo Claude Sonnet 4.6 (dato declarado por el usuario), cobertura de 13,8 % (4 de 29), "aproximadamente 15-20 %", "78 gaps documentados" e inventario de 18 brechas (R19.6); la decisión de no re-ejecutar T1 ni T2 y su motivo (S-6, R19.7); la aclaración de que la fila T1 ("Claude 3.5 Sonnet", con API) describe un T1 formal que no se ejecutó y de que el experimento preliminar con Claude fue una sesión de chat con Claude Sonnet 4.6 (R19.15). Las secciones "Reglas de medición fijadas antes de medir T3" (E3) y "Regla de medición de MET-1 fijada antes de medir" (E2, R20.18) viven en el mismo archivo. | R19.5 a R19.7, R19.15, R20.18 |
| `experiment/claude_gap_equivalences.json` y `experiment/claude_gap_equivalences.md` | E1.1 Tabla_Equivalencias (D-20): las 18 brechas del Inventario_Claude (CL-01 a CL-18), cada una con su equivalencia (una de GAP-01 a GAP-14 o `sin_equivalente`), Capa, causa raíz, severidad que declara el Informe_Claude, esfuerzo en horas tal como lo declara el informe, justificación y `revision`. La vista `.md` la genera `experiment/scripts/render_claude_equivalences.py` desde el JSON. | R19.8 a R19.13 |
| `skills/_test_support/test_claude_gap_equivalences.py` | Prueba estructural de la Tabla_Equivalencias: los 18 identificadores CL aparecen exactamente una vez; todo destino distinto de `sin_equivalente` existe en `docs/MATRIZ_BRECHAS.json`; cada fila tiene justificación y el texto de `revision`; la Capa y la causa raíz de las filas con equivalencia son las del destino, y las de las filas `sin_equivalente` están en los dominios cerrados de la matriz; no hay ninguna suma ni total de esfuerzo; la vista `.md` es igual al render del JSON. | R19.14 |

La Matriz_Brechas y la Tabla_Equivalencias cumplen OE1 en lo que el repositorio puede demostrar. El Informe_Claude queda fuera del repositorio por decisión del usuario (P-16): el repositorio cita sus cifras con su procedencia, relaciona sus brechas con las de Kiro y el informe de evaluación lo declara. El riesgo residual se describe en *Riesgos para el cumplimiento de objetivos*.

#### E2 — Medidor de cobertura funcional (MET-1)

**Qué hace.** Calcula `Endpoint_Funcional / total_endpoints × 100` y lo informa como "N de 29 (X %)" para cada combinación de tratamiento (Baseline, T3), Entorno (Entorno_Entregado, Entorno_Común) y Variante (`as_delivered`, `with_declared_corrections`): ocho cifras (R20.1, R20.17). Un endpoint es funcional solo si pasa la verificación estática y la dinámica en ese Entorno y esa Variante (P-3 B con A como precondición). El procedimiento, la versión del Monolito_Referencia (verificada por hash), la imagen de PostgreSQL_Prueba y los casos por endpoint son los mismos para ambos tratamientos; los tratamientos se diferencian únicamente por el esquema y los datos de cada Entorno (R20.5).

| Archivo | Responsabilidad |
|---------|-----------------|
| `experiment/scripts/measure_functional_coverage.py` | Orquesta el procedimiento para un tratamiento (`--treatment baseline` o `--treatment t3`): recorre los dos Entornos y las dos Variantes (cuatro ejecuciones), prepara cada Entorno con `environments.py` y escribe `experiment/results/functional-coverage-<tratamiento>.json`, con una entrada de `runs` por cada combinación de Entorno y Variante. No hay un archivo por combinación: `-baseline.json` y `-t3.json` contienen las ocho ejecuciones (cuatro cada uno); el resumen de las ocho cifras va en `functional-coverage-summary.json`. |
| `experiment/scripts/environments.py` | `EnvironmentBuilder`: prepara el Entorno de una ejecución sobre PostgreSQL_Prueba y garantiza el aislamiento (ver "Preparación y aislamiento de cada Entorno"). Usa `skills/_test_support/postgres.py` (D-10) para el ciclo de vida del contenedor. |
| `experiment/scripts/functional_figures.py` | Funciones puras que combinan los dos archivos de resultados: `build_figures` (las ocho cifras con su rol), `threshold_met` (solo sobre la cifra principal), `relative_improvement` (devuelve `None` si la cifra comparable es 0) y `baseline_common_ge_t3`. Al ejecutarse como programa escribe `experiment/results/functional-coverage-summary.json` a partir de los dos archivos por tratamiento. E5 las importa; no calculan nada que no esté en los resultados. |
| `experiment/EXPERIMENT_DESIGN.md` | Sección "Regla de medición de MET-1 fijada antes de medir": los dos Entornos, las dos Variantes, la cifra principal, la cifra comparable y el control (R20.18). Su commit se registra en los resultados (`rule.commit`). |
| `experiment/functional-cases/cases.json` | Un caso por cada uno de los 29 endpoints: función del handler que lo atiende, evento de API Gateway, datos de partida, estado esperado y subconjunto esperado del cuerpo con los campos volátiles excluidos. |
| `experiment/functional-cases/functional-seed.json` | Datos de partida únicos para SQLite (monolito) y PostgreSQL_Prueba (handlers). Se cargan en todo Entorno que tenga esquema y en ninguno que no lo tenga (R20.6). |
| `experiment/scripts/derive_expected_cases.py` | Calcula el resultado esperado ejecutando cada caso contra el Monolito_Referencia (cliente de pruebas de Flask sobre SQLite con los mismos datos) y escribe `expected.json` con el hash del monolito. Se ejecuta una vez y su salida se versiona; el Medidor no necesita Flask. |
| `experiment/scripts/handler_harness.py` | Importa el handler en un subproceso con `DATABASE_URL` hacia PostgreSQL_Prueba, `JWT_SECRET_KEY` de prueba y dobles de `boto3` para S3, DynamoDB y SES (H-13); invoca `handler(event, None)` y devuelve estado y cuerpo como JSON. Un subproceso por endpoint aísla el estado y registra el error de importación como fallo del caso. Si el handler falla con un error de PostgreSQL (relación o columna inexistente, tipo incompatible), registra la clase y el mensaje del error; en la Variante `with_declared_corrections` calcula además `schema_diff` (tablas y columnas de `Base.metadata` del handler que faltan o difieren en el catálogo de la base). El diagnóstico solo se registra: nunca modifica el esquema ni el handler (R20.15). |

**Procedimiento (el mismo para ambos tratamientos).**

1. *Precondición estática.* Para cada endpoint registra, con la línea del código como evidencia, tres comprobaciones independientes sobre la función del handler: validación de entrada (esquema o comprobación explícita), acceso a base de datos (`DBSession` o `session`) y respuesta HTTP (`ok`, `error` o un diccionario con `statusCode`). Solo los endpoints con las tres pasan a la verificación dinámica.
2. *Entorno.* Para cada combinación de Entorno y Variante, `EnvironmentBuilder` crea una base nueva de PostgreSQL_Prueba, a partir de una base vacía de la misma imagen, y la deja como indica la tabla de las ocho cifras (abajo). El esquema depende del tratamiento y del Entorno: T3 en el Entorno_Entregado y ambos tratamientos en el Entorno_Común reciben la revisión inicial de Alembic que generó el Skill 02, aplicada sin editarla (R20.6), con lo que la medición ejercita también la capa de persistencia; el Baseline en su Entorno_Entregado recibe una base sin tablas ni datos, porque su salida no creó ninguna (R20.13).
3. *Verificación dinámica.* En cada Entorno, carga los datos de partida (solo si el Entorno tiene esquema), ejecuta el handler con el evento del caso y compara estado y cuerpo con `expected.json` (R20.3).
4. *Clasificación.* `funcional = estática ∧ dinámica` (R20.4). El resultado lista, por endpoint, las tres comprobaciones estáticas, el resultado dinámico y el motivo del fallo. Un endpoint que falla por una diferencia entre el modelo de su handler y el esquema del Entorno cuenta como no funcional en ese Entorno y la diferencia se registra (error de PostgreSQL y `schema_diff`), sin tocar el esquema ni el handler más allá de las correcciones de la Variante (R20.15).
5. *Procedencia (R20.10).* Cada endpoint funcional se etiqueta `skill`, `kiro_session` o `baseline_reused` con `provenance.json` (E6).

**Variantes de medición (D-11, H-1).** Las dos se miden para ambos tratamientos y en ambos Entornos, con el mismo procedimiento y la misma imagen, y se informan juntas:

| Variante | Código evaluado | Para qué sirve |
|----------|-----------------|----------------|
| `as_delivered` | Exactamente lo entregado, sin tocar | Muestra que `shared/db.py` del baseline no compila y que ningún handler se importa tal como llegó |
| `with_declared_corrections` | Lo entregado más las correcciones mínimas de `experiment/results/handler-corrections.json` (hoy, el bloque `finally` de `shared/db.py`), con el hash del diff | Mide lo que T3 despliega (`package_lambdas.py` aplica la misma corrección) y compara en igualdad de condiciones |

**Los dos Entornos y las ocho cifras (D-19, R20.12, R20.16, R20.17).** Cada tratamiento se mide en dos Entornos, ambos creados desde una base vacía de la misma imagen de PostgreSQL_Prueba. El Entorno_Entregado reproduce la infraestructura de base de datos que cada tratamiento entregó; el Entorno_Común es el control, con el mismo esquema y los mismos datos para ambos. Con las dos Variantes resultan ocho cifras, que se publican siempre juntas:

| # | Tratamiento | Entorno | Variante | Base de datos de la ejecución | Rol |
|---|-------------|---------|----------|-------------------------------|-----|
| 1 | T3 | Entorno_Entregado | `with_declared_corrections` | Revisión inicial de Alembic del Skill 02 sin editar, más datos de partida | **Principal**: única cifra contra el umbral de más de 85 % (25 de 29) |
| 2 | Baseline | Entorno_Entregado | `with_declared_corrections` | Base sin tablas ni datos (su salida no creó ninguna, R20.13) | **Comparable** con la cifra principal |
| 3 | T3 | Entorno_Común | `with_declared_corrections` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 4 | Baseline | Entorno_Común | `with_declared_corrections` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 5 | T3 | Entorno_Entregado | `as_delivered` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 6 | Baseline | Entorno_Entregado | `as_delivered` | Base sin tablas ni datos | Control |
| 7 | T3 | Entorno_Común | `as_delivered` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 8 | Baseline | Entorno_Común | `as_delivered` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |

El umbral de 85 % se evalúa solo sobre la cifra 1 (R20.7, R20.16); las otras siete se imprimen al lado, sin omitir ni reordenar ninguna (R20.17). Las cifras 3 y 4 son el control que R20.16 define (ambos tratamientos en el Entorno_Común); las cifras 5 a 8 muestran qué cambian las correcciones declaradas y se marcan también como control. Para el Baseline, `as_delivered` no importa ningún handler (H-1), de modo que sus cifras 6 y 8 serán 0 en cualquiera de los dos Entornos; se publican igual. La mejora relativa de MET-1 es `(cifra 1 − cifra 2) / cifra 2 × 100`; si la cifra 2 es 0, `relative_improvement` queda en `null` con el motivo "cifra comparable 0", y el resultado guarda la diferencia absoluta en endpoints y en puntos porcentuales (R23.13); la función nunca divide por cero. Si la cifra 4 es mayor o igual que la cifra 3, el resultado marca `baseline_common_ge_t3 = true` para que el informe lo declare y atribuya la diferencia entre las cifras 1 y 2 a la infraestructura de base de datos (R23.12). El 62 % del anteproyecto se informa aparte, declarando que es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una proporción de endpoints (R20.7). Si PostgreSQL_Prueba no está disponible (incluido el motor de Docker sin iniciar, R7.9), MET-1 se informa `no medido` para las ocho cifras y el informe no declara cumplido el umbral (R20.9). El procedimiento es determinista: dos ejecuciones sobre la misma entrada dan los mismos conteos en cada tratamiento, Entorno y Variante (R20.11).

**Preparación y aislamiento de cada Entorno.** `EnvironmentBuilder` aplica estas reglas, y el resultado de cada ejecución guarda la evidencia de que se cumplieron:

1. *Una base nueva por ejecución.* Cada combinación de tratamiento, Entorno y Variante usa su propia base `entorno_<tratamiento>_<entorno>_<variante>_<id>`, creada con `CREATE DATABASE ... TEMPLATE template0` dentro del contenedor desechable de PostgreSQL_Prueba (o del servicio de CI, D-10). Ninguna ejecución reutiliza una base de otra, y al terminar la medición se elimina el contenedor.
2. *Entorno con esquema* (cifras 1, 3, 4, 5, 7 y 8). Aplica `upgrade head` de Alembic con la revisión `versions/0001_initial.py` de la salida de T3 del Skill 02, copiada byte a byte; el resultado registra `alembic_revision_sha256` y la prueba comprueba que coincide con el archivo de T3. Después carga `functional-seed.json` con inserciones de SQLAlchemy Core. No edita la revisión, el esquema ni los datos entre tratamientos (R20.6).
3. *Entorno sin esquema* (cifras 2 y 6, Baseline en el Entorno_Entregado). No ejecuta ninguna sentencia sobre la base. Antes de medir, comprueba que el catálogo no contiene tablas, secuencias ni tipos propios fuera de `pg_catalog` e `information_schema`; si contiene alguno, aborta la ejecución y no la cuenta (un Entorno mal preparado no se mide).
4. *Huella del esquema.* Cada ejecución guarda `schema_fingerprint`, el SHA-256 de la descripción canónica del catálogo (tablas, columnas con tipo y nulabilidad, claves primarias y foráneas, ordenadas). Una prueba verifica que las ejecuciones con esquema comparten la misma huella y que las del Baseline en el Entorno_Entregado tienen la huella de la base vacía.
5. *Una base por caso.* Antes de ejecutar cada endpoint, el Medidor crea una base de caso con `CREATE DATABASE caso_<n> TEMPLATE <base de la ejecución>` (la base de la ejecución no tiene conexiones abiertas durante la copia) y la elimina al terminar el caso. Así ningún caso ve los cambios de otro y el orden de los casos no altera el resultado, condición necesaria para el determinismo de R20.11.

**Qué puede impedir los 25 de 29.** Que los handlers del baseline que T3 reutiliza fallen contra el esquema que generó el Skill 02 (nombres de columnas y tipos; hoy solo difiere `archivo_adjunto`, H-14), que las consultas con `strftime` no funcionen sobre PostgreSQL (el baseline tiene GAP-04 abierto: sus reportes de ingresos usan `func.strftime`), o que dependan de Redis o servicios no simulados. Además, la cifra del Baseline en su Entorno_Entregado puede ser cercana a 0 porque no entregó tablas: esa cifra mide infraestructura y no código, y por eso el Entorno_Común se publica al lado. El diseño no corrige los handlers ni el esquema para alcanzar el umbral (R20.15); el informe publica el número que salga. Véase *Riesgos para el cumplimiento de objetivos*.

**Pruebas de E2 y de la precondición de Docker.** Viven en `experiment/scripts/tests/` (las del fixture, en `skills/_test_support/`); las marcadas `postgres` siguen la política de omisión con motivo explícito de R7.9.

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_measure_functional_coverage.py` | Las ocho cifras (2 tratamientos × 2 Entornos × 2 Variantes) con su rol y en orden fijo; la cifra principal sale solo de T3, Entorno_Entregado, `with_declared_corrections`; el Baseline y T3 usan el mismo hash del monolito, la misma imagen y los mismos casos, y difieren solo en el esquema y los datos del Entorno; el esquema de T3 (Entorno_Entregado) y el de ambos tratamientos (Entorno_Común) vienen de la revisión de Alembic aplicada sin editar (`alembic_revision_sha256` y `schema_fingerprint` iguales entre sí); un endpoint que falla por diferencia modelo-esquema es no funcional y deja `schema_diff` (marcador `postgres`); sin llamadas a la CLI de AWS (aws simulado); `no medido` para las ocho cifras si PostgreSQL_Prueba no está disponible | R20.1 a R20.9, R20.12, R20.15 a R20.17 |
| `test_functional_figures.py` | Propiedades 34 (parte pura), 40 y 42 sobre `build_figures`, `threshold_met` y `relative_improvement`, con generadores de conteos de 0 a 29 | R20.1, R20.7, R20.16, R23.13 |
| `test_functional_isolation.py` (marcador `postgres`) | Propiedad 43: el resultado de cada caso no depende del orden ni de las repeticiones, y el Baseline en el Entorno_Entregado arranca sin tablas, secuencias ni datos en cada caso | R20.11 a R20.13 |
| `test_baseline_creates_no_tables.py` | Análisis AST de `monolith/serverless_taller/functions/` y `shared/`: ninguna llamada a `create_all`, `create_table`, `drop_all` ni a Alembic; si falla, la regla de MET-1 se revisa antes de medir | R20.14 |
| `test_met1_rule_frozen.py` | `rule.commit` y `rule.section_sha256` de los resultados coinciden con el historial de git: la sección de `EXPERIMENT_DESIGN.md` no cambió después de ese commit, y el commit es anterior a la medición | R20.18 |
| `test_docker_precondition.py` (en `skills/_test_support/`) | El fixture distingue CLI ausente, motor sin iniciar (`docker ps` falla) y servicio de CI, y el motivo de omisión nombra la causa y la acción (iniciar Docker Desktop); `experiment/REPRODUCIR.md` contiene la precondición de iniciar Docker Desktop y comprobar `docker ps` | R7.9, R20.19 |

#### E3 — Medidor de esfuerzo residual (MET-2)

| Archivo | Responsabilidad |
|---------|-----------------|
| `experiment/rubric.json` | Esfuerzo por brecha de `GAP_ANALYSIS.md`, sec. 4 (1 día-persona = 8 horas): GAP-01 2; GAP-02 5; GAP-03 1; GAP-04 0,25; GAP-05 5; GAP-06 2; GAP-07 5; GAP-08 2; GAP-09 4; GAP-10 4; GAP-11 0,5; GAP-12 1; GAP-13 2; GAP-14 3; suma 36,75. Factores: `cerrada` 0, `parcial` 0,5, `sin_automatizar` 1. Versionada antes de calcular T3 (R21.9). |
| `experiment/scripts/measure_residual_effort.py` | Lee `gap-coverage.json` de T3 y el informe JUnit de las pruebas verificadoras; confirma `cerrada` solo si todas pasaron y el artefacto no es código reutilizado del baseline (R21.10, por ejemplo `revocar_token()`, que escribe `jti` y `expira_en` mientras la tabla generada exige `token_jti` y `expires_at`); calcula la Cifra_Principal y las dos Cotas; asigna `sin_automatizar` a las 14 brechas del Baseline (36,75); calcula la reducción para las tres cifras. |
| `experiment/results/residual-effort.json` | Estados efectivos, evidencia, cifras, reducción y el hash del commit de la rúbrica. |

*Reglas fijadas antes de medir T3* (en `EXPERIMENT_DESIGN.md`, con commit anterior al cálculo): la rúbrica, los factores 0 / 0,5 / 1, el umbral de reducción del 60 % sobre la Cifra_Principal (14,7 días-persona o menos), la regla de D-8 y la lista de `max_status`. Una prueba compara el hash del commit de la rúbrica guardado en el resultado con el historial de git y verifica que `rubric.json` no cambió después (R21.9).

*Declaración obligatoria del informe.* Se informan siempre la Cifra_Principal y las dos Cotas, y la diferencia entre 36,75 días-persona y el rango de 37 a 40 del anteproyecto (R21.4, R21.8). Si solo la Cota optimista alcanza el 60 %, el informe lo dice y no declara cumplido el umbral (R21.6).

*Estimación de diseño, no resultado.* Con los estados esperados de la tabla del Skill 05, la Cifra_Principal sería 12,125 días-persona (reducción de 67,0 %), la Cota conservadora 21,25 (42,2 %) y la optimista 3,0 (91,8 %). El margen sobre el umbral de 14,7 es de 2,575 días-persona ponderados. Véase *Riesgos para el cumplimiento de objetivos*.

#### E4 — Medidor de desplegabilidad (MET-3)

| Archivo | Responsabilidad |
|---------|-----------------|
| `experiment/DEPLOY_AUTHORIZATION.md` | Autorización de P-6: cuenta 123677442970, región us-east-1, uso solo para MET-3, condiciones de R22.5 a R22.9 y la fecha de registro que se anota al crearlo. |
| `experiment/treatment-3/deploy-plan.json` | Plan ordenado de stacks, derivado de las guías de los Skills: nombre (prefijo `kiro-migration`), plantilla, `sam build` requerido o no, capacidades, parámetros (con su origen: literal, variable de entorno o salida de un stack anterior) y si exige una imagen de contenedor. Se versiona antes de medir y su hash se registra. |
| `experiment/cost-rates.json` | Tarifas por hora (NAT Gateway, Aurora Serverless v2, RDS Proxy, otros) con fuente y fecha de consulta. |
| `experiment/scripts/measure_deployability.py` | Protocolo de medición (abajo); escribe `experiment/results/deployability.json`. Con `--treatment baseline` aplica el mismo protocolo a la Plantilla_Baseline_Empaquetada (D-21). |
| `experiment/scripts/package_baseline.py` | Copia `monolith/serverless_taller/` a una carpeta de trabajo, verifica por hash que el original no cambió, ejecuta `serverless package` (o el procedimiento equivalente que el intento documenta) con un tiempo máximo de 4 horas de trabajo y escribe `experiment/results/baseline-packaging.json` con la plantilla obtenida o, si no es factible, el motivo exacto y la evidencia (comando, salida, código de salida y fecha). No despliega: puede leer AWS (por ejemplo, para resolver variables `${ssm:...}`), pero no crea, modifica ni elimina recursos. |
| `experiment/REPRODUCIR.md` | Instalación de SAM_CLI y comprobaciones previas (`sam --version`, `aws --version` de v2, `docker --version` y `docker ps` sin error, es decir, Docker Desktop iniciado, R20.19, R22.3), comandos exactos de las tres métricas, permisos IAM necesarios, región, estimación de costo y limpieza (R22.3, R27.2, R27.4). |

**Protocolo (cada paso termina la ejecución sin tocar AWS si falla).**

```mermaid
flowchart TD
    A[Leer DEPLOY_AUTHORIZATION.md] -->|ausente o no vigente| X1[no medida: sin llamar a AWS]
    A --> B[sam --version y sam validate --lint de cada plantilla]
    B -->|falla| X2[terminar con motivo e instrucciones de instalacion]
    B --> C[aws sts get-caller-identity: cuenta y region]
    C -->|distinta de 123677442970 y us-east-1| X3[terminar sin crear recursos]
    C --> D[Simulacro: --dry-run y redeploy_all.ps1 -DryRun]
    D -->|falla| X4[no desplegar]
    D --> E[Lista de recursos con costo y estimacion por hora y total]
    E -->|total mayor de 10 USD| F[esperar confirmacion del usuario]
    E -->|total hasta 10 USD| G
    F --> G[Primera pasada en el orden del plan, sin editar archivos]
    G --> H[Registrar eventos de cada stack: estado final e instante]
    H --> I[cleanup_infrastructure.ps1 el mismo dia]
    I --> J[Verificar: sin stacks kiro-migration ni bucket kiro-lambda-code]
    J --> K[Calcular la Tasa_Desplegabilidad y sus variantes]
```

**Regla de conteo (R22.10 a R22.16).** La unidad es el recurso lógico que ve CloudFormation tras la transformación SAM. Un recurso no creado porque falló uno previo o porque el stack revirtió cuenta como no desplegado. Un fallo por causa externa a la plantilla (cuota, permisos, colisión de nombre) también cuenta como no desplegado, se anota aparte con su causa y se publica la tasa que lo excluye como sensibilidad. El denominador incluye todas las plantillas que los Skills generan para el Monolito_Referencia: VPC, RDS, SSM, authorizer, S3, función prefirmada, API de la fase final y observabilidad. Las plantillas que exigen una imagen de contenedor propia (Fargate, App Runner) se validan de forma estática y se despliegan solo si hay una imagen parametrizada; el Monolito_Referencia no las genera, de modo que el denominador de la referencia no las incluye y el informe lo declara. El plan por defecto despliega la fase final del API y el informe lista las fases 0 a N-1 como no desplegadas (R22.16). El Baseline se mide con la misma regla de conteo sobre la Plantilla_Baseline_Empaquetada (abajo), porque produce `serverless.yml` del Serverless Framework y no una Plantilla_SAM.

**Intento sobre el Baseline (D-21, R22.17 a R22.21).** (1) `package_baseline.py` copia `monolith/serverless_taller/` a una carpeta de trabajo, registra el hash del árbol original antes y después y ejecuta `serverless package` (o un procedimiento equivalente que documenta); el original nunca se modifica. (2) El intento tiene un tiempo acotado de 4 horas de trabajo. (3) Si el empaquetado produce una plantilla, `measure_deployability.py --treatment baseline` la despliega con `sam deploy` con el mismo protocolo que T3: autorización vigente, cuenta y región, simulacro, lista de recursos con costo, estimación sumada a la de T3 bajo el mismo tope de 10 USD, primer intento en una sola pasada con solo los parámetros que declara la plantilla, eventos por recurso, y un nombre de stack con prefijo `kiro-migration-baseline` para que `cleanup_infrastructure.ps1` y su verificación (sin stacks `kiro-migration` ni bucket `kiro-lambda-code-*`) lo cubran el mismo día que T3. (4) Si el intento no es factible (CLI de Serverless que exige cuenta o licencia, empaquetado que falla por causas ajenas, tiempo agotado, o variables `${ssm:...}` que no se pueden resolver sin editar archivos del Baseline), el resultado es `no aplicable` con el motivo exacto y la evidencia, y el informe lo muestra así, nunca como 0 %. (5) El umbral de 80 % se evalúa solo sobre la tasa de T3; la tasa del Baseline, medida o `no aplicable`, solo sirve para la comparación (R22.21). Si la tasa medida del Baseline es 0, la mejora relativa de MET-3 no está definida y el informe da la diferencia en puntos porcentuales (R23.15).

**Uso de `sam deploy`.** El Medidor despliega con `sam deploy --template-file ... --stack-name ... --s3-bucket kiro-lambda-code-<cuenta>-<n> --capabilities CAPABILITY_IAM --no-confirm-changeset --parameter-overrides ...`; el bucket propio evita que `--resolve-s3` cree un stack administrado que la limpieza no borraría. Las funciones con código del desarrollador usan los `.zip` que `package_lambdas.py` sube a ese bucket.

**Pruebas del Medidor sin AWS.** Un fixture coloca ejecutables simulados `aws`, `sam` y `serverless` al inicio del `PATH`; registran cada llamada y devuelven respuestas de ejemplo (`test_measure_deployability.py` y `test_package_baseline.py`). Para el Baseline verifican: el hash del árbol de `monolith/serverless_taller/` es el mismo antes y después; con `serverless` ausente, con un error de licencia o de cuenta, con un fallo de empaquetado o con el tiempo agotado, el resultado es `no aplicable` con el motivo y la evidencia y nunca 0 %; con una plantilla empaquetada, el despliegue sigue el mismo protocolo que T3 y suma su estimación a la de T3 bajo el tope de 10 USD. Para ambos tratamientos verifican: sin autorización no hay llamadas; cuenta o región distintas terminan sin crear; el simulacro precede al despliegue y no invoca `aws`; con un total mayor de 10 USD espera confirmación; la limpieza se ejecuta aunque falle el despliegue; la regla de conteo es una función pura probada con propiedades (más recursos fallidos nunca elevan la tasa; la tasa está en [0, 1]; excluir fallas externas nunca la baja).

#### E5 — Informe comparativo (OE4, MET-4)

`experiment/scripts/build_report.py` genera `experiment/EVALUATION_REPORT.md` desde los JSON de resultados. Reglas del generador, verificadas con pruebas:

1. Cada valor lleva la etiqueta `medido`, `estimado` o `no medido` (R23.1).
2. El texto "cumple el umbral" solo se escribe si la métrica está `medido` y supera el umbral; con `no medido` el informe lista qué falta (para MET-1, PostgreSQL_Prueba: iniciar el motor de Docker y comprobar `docker ps`, o disponer de un servicio PostgreSQL con la imagen fijada; para MET-3, autorización vigente o SAM_CLI) y no declara el umbral (R23.2).
3. La Métrica 2 se presenta como Cifra_Principal con las dos Cotas; la Métrica 3, con y sin la exclusión de plantillas que exigen imagen y con la sensibilidad que excluye fallas externas (R23.8).
4. Una tabla de procedencia por artefacto de T3: `skill_script`, `kiro_session`, `baseline_reused` o `edited` con la diferencia (R23.3).
5. Limitaciones del estudio: una ejecución por tratamiento, un investigador, Baseline no re-ejecutado, handlers de T3 reutilizados del Baseline, servicios de AWS simulados en la verificación dinámica (R23.5), y las cifras de Claude citadas tal como las declara el anteproyecto con su procedencia: Informe_Claude fuera del repositorio, modelo declarado por el usuario y relación de sus brechas con las de Kiro en la Tabla_Equivalencias (R19.6).
6. Las métricas de `EXPERIMENT_DESIGN.md` que MET-1 a MET-3 no incluyen (tiempo, intervenciones manuales, anti-patrones detectados, páginas) se presentan como complementarias, nunca como criterio de cumplimiento (R23.6).
7. Versiones de Python, cfn-lint, SAM_CLI, AWS CLI, Docker (cliente y motor), la imagen de PostgreSQL_Prueba y Kiro IDE, y el hash del commit evaluado (R23.7).
8. *Tabla única de las ocho cifras de MET-1* (R23.1, R23.9). Una sola tabla con las ocho cifras "N de 29 (X %)" de E2, una junto a otra, con columnas tratamiento, Entorno, Variante, cifra y rol (`principal`, `comparable`, `control`). Identifica la cifra principal (T3, Entorno_Entregado, `with_declared_corrections`), la cifra comparable del Baseline (su Entorno_Entregado, misma Variante) y las seis de control (cuatro en el Entorno_Común y dos `as_delivered` en el Entorno_Entregado). Las ocho cifras salen de `functional_figures.build_figures`, que siempre devuelve ocho filas en el mismo orden; el generador no omite ni reordena ninguna, tampoco la menos favorable. El umbral de MET-1 se declara cumplido o no solo a partir de la cifra principal.
9. *Qué mide cada Entorno* (R23.10). Texto fijo del generador: el Entorno_Entregado mide el conjunto de handlers más la infraestructura de base de datos que cada tratamiento entregó (T3, la revisión de Alembic del Skill 02; el Baseline, ninguna tabla); el Entorno_Común mide solo la calidad del código de los handlers con la misma infraestructura para ambos.
10. *Declaración sobre el Baseline en el Entorno_Común* (R23.11, R23.12). El informe declara siempre que la cifra del Baseline en el Entorno_Común puede igualar la de T3. Si la cifra 4 es mayor o igual que la cifra 3 (`baseline_common_ge_t3`), lo declara de forma expresa y atribuye la diferencia entre las cifras 1 y 2 a la infraestructura de base de datos y no al código de los handlers.
11. *Mejora relativa no definida* (R23.13). Si la cifra comparable es 0, `relative_improvement` es `null`: el informe expresa la mejora como diferencia absoluta en endpoints y en puntos porcentuales y escribe "mejora relativa no definida (cifra comparable 0)"; nunca muestra un cociente, infinito ni un porcentaje inventado.
12. *MET-3 del Baseline* (R23.1, R23.14). Si el intento de D-21 produjo una tasa, el informe la presenta como `medido` junto a la de T3, con el procedimiento de empaquetado usado y la declaración de que el Baseline produce `serverless.yml` del Serverless Framework y no una Plantilla_SAM. Si el intento no fue factible, la presenta como `no aplicable` con el motivo exacto y la evidencia (comando, salida y fecha), nunca como 0 %, y no calcula la mejora relativa de MET-3. El umbral de 80 % se declara cumplido o no solo a partir de la tasa de T3 (R22.21).
13. *Mejora relativa de MET-3 con el Baseline en 0* (R23.15). Si la tasa medida del Baseline es 0, el informe expresa la mejora como diferencia en puntos porcentuales y escribe "mejora relativa no definida (tasa comparable 0)".

#### E6 — Registro de sesiones y procedencia (FAS-3, R23.4, R25.4)

| Archivo | Quién lo produce | Contenido |
|---------|------------------|-----------|
| `docs/SESIONES_KIRO.md` | Usuario (plantilla del repositorio) | Una fila por Skill: fecha, versión de Kiro, prompt, activación (automática o `/<skill>`), archivos producidos y transcripción o captura. |
| `experiment/treatment-3/SESSION_RECORD.md` | Usuario (plantilla del repositorio) | Versión de Kiro, fecha, prompt, Skills activados en `.kiro/skills/` de la copia limpia, y lista de archivos producidos. |
| `experiment/scripts/build_provenance.py` | Repositorio | Escribe `experiment/treatment-3/provenance.json`: para cada archivo de T3, `skill_script` (su hash coincide con el que produce el script del Skill sobre el mismo manifiesto), `baseline_reused` (coincide con el del Baseline), `edited` (existe en el Baseline pero cambió, con el hash del diff) o `kiro_session` (cualquier otro archivo declarado en `SESSION_RECORD.md`). |
| `skills/_test_support/test_kiro_sessions_record.py` | Repositorio | Falla en la puerta final si falta una fila de Skill o un campo obligatorio de `SESIONES_KIRO.md` o de `SESSION_RECORD.md`. |

**Qué automatiza el repositorio y qué debe aportar el usuario** está resumido en la tabla de *Overview*. Sin las sesiones reales de Kiro, el repositorio no puede demostrar FAS-3 ni la columna T3 del informe: los medidores corren sobre la salida de los scripts de los Skills, pero la comparación del anteproyecto es contra Kiro con los Skills instalados, y esa parte la aporta el usuario.

**Puerta de salida de la evaluación (antes de medir T3).** (1) Los cinco Skills pasaron sus puertas; (2) las reglas de medición están versionadas en un commit anterior: la Rúbrica de MET-2 (R21.9) y la regla de MET-1 de `EXPERIMENT_DESIGN.md` (R20.18), cada una con la prueba de hash contra el historial de git; (3) PostgreSQL_Prueba disponible: Docker Desktop iniciado y `docker ps` sin error (el CLI instalado no basta, R20.19), o un servicio PostgreSQL de CI con la imagen fijada; (4) `SESSION_RECORD.md` completo; (5) para MET-3, autorización registrada y SAM_CLI instalado; (6) la prueba AST de que el Baseline no crea tablas (R20.14) pasa, porque de ella depende la preparación del Entorno_Entregado del Baseline. Si falta (3) o (5), la métrica correspondiente se informa `no medido` y la evaluación continúa con las demás. Si falla (6), la regla de MET-1 se revisa antes de medir y se vuelve a fijar en un commit nuevo anterior a la medición.

---

### Diseño transversal (OE2, RES-6, ALC-T, ALC-X, ETI)

#### T1 — Conformidad con agentskills.io (OE2-3, R24.1)

`skills/_test_support/test_skill_format.py` ya comprueba nombre igual a la carpeta, campos permitidos, límite de descripción, menos de 500 líneas, uso de `<SKILL_DIR>` y el validador de referencia. Cambios: (1) en CI la variable `REQUIRE_SKILLS_REF=1` convierte la ausencia de `skills-ref` en un fallo en vez de una omisión; (2) una prueba cuenta exactamente cinco carpetas `skills/skill-0N-*` (ya existe como `test_the_five_skills_are_present`); (3) una prueba exige las secciones "Cuándo activar este Skill", "Instrucciones para el agente", "Output generado" y "Limitaciones" en cada `SKILL.md`. Todos los `SKILL.md` siguen esta forma:

```markdown
---
name: skill-0N-<nombre>            # igual a la carpeta
description: "Qué hace. Úsalo cuando el usuario pida: \"frase 1\", \"phrase 2\"."   # hasta 1024 caracteres
metadata:                           # solo texto: version, author, tags
  version: "1.1.0"
  author: "Luis Gerardo Sánchez Ordóñez"
  tags: "aws, serverless, migration"
---
# Skill 0N — Título
## Cuándo activar este Skill
## Instrucciones para el agente      (> `<SKILL_DIR>` es la carpeta donde está instalado este Skill ...)
### Paso 1 ... Paso N                (comandos: python <SKILL_DIR>/scripts/<script>.py ...)
## Prerrequisitos
## Output generado                   (exactamente lo que el script crea)
## Limitaciones y restricciones de compatibilidad   (Python, Flask, SQLAlchemy, solo AWS, sin refactorizar, sin migrar datos)
```

#### T2 — Relación con steering, hooks y Powers (OE2-4, R24.5)

Cada especificación `.kiro/specs/skill-0N-*/design.md` incluye la sección "Relación con Kiro" con esta tabla, ya resuelta aquí:

| Elemento | Qué acompaña a los Skills | Motivo |
|----------|---------------------------|--------|
| Steering | `.kiro/steering/skills-development.md` (formato de `SKILL.md`, estructura de carpetas, uso de `<SKILL_DIR>`), `.kiro/steering/project-context.md` (contexto del proyecto y del monolito) y `.kiro/steering/monolith-reference.md` | Fijan las reglas que el agente sigue al editar un Skill. Se actualiza `project-context.md` cuando MET-3 se mida (hoy dice "Por medir"). |
| Hooks | `validate-skill-md.json` (al editar `SKILL.md`), `validate-sam-templates.json` (al editar `*.yaml`), `python-script-lint.json` (al editar scripts) y `gap-coverage-check.json` (al completar una tarea de spec); este último pasa a leer `docs/MATRIZ_BRECHAS.json` además de `GAP_ANALYSIS.md` | Automatizan las comprobaciones de P5, P6 y R28 durante el desarrollo. |
| Powers | No se empaquetan como Power. | Un Power agrupa Skills, servidores MCP y steering; los cinco Skills no necesitan ningún servidor MCP y la ficha resumen los entrega como Skills publicados en GitHub (RES-6). La carpeta `skills/` se puede copiar sin cambios dentro de un Power si el usuario lo decide. |

#### T3 — Instalación, integración continua y reproducibilidad (RES-6, R24.7, R26, R27)

- **Instalación.** El `README.md` describe dos vías: copiar la carpeta de cada Skill a `.kiro/skills/` o importarla desde el repositorio de GitHub. `test_the_whole_chain_runs_from_the_installed_location` (existente) ejecuta la cadena 01 a 05 desde `.kiro/skills/` en un proyecto vacío; se añade una variante con `--generate all`.
- **Integración continua.** `.github/workflows/validate.yml` (a) declara un servicio `postgres` con la imagen fijada (`postgres:15.4`, D-10) y la variable `POSTGRES_TEST_URL`; (b) en el trabajo de Linux fija `CI_REQUIRE_POSTGRES=1`, de modo que la falta de PostgreSQL es un fallo y no una omisión; (c) añade un trabajo de Windows que ejecuta la misma suite sin PostgreSQL (los servicios de contenedores no existen en ese ejecutor) e informa el número de pruebas omitidas con su motivo; (d) ejecuta un trabajo por Skill con `python -m pytest -m skillNN` para demostrar la ejecución aislada (R25.1); (e) conserva el paso "Versioned manifest is up to date"; (f) instala `requirements-dev.txt` ampliado (D-17). `test_ci_postgres_image_matches.py` lee el YAML del flujo y compara la imagen con la constante del fixture y la versión mayor con la de la plantilla de Aurora.
- **Reproducibilidad de la generación (R27.1).** `test_determinism.py` ejecuta dos veces cada Skill con el mismo manifiesto y las mismas opciones y compara los archivos tras eliminar las líneas que empiezan por `Fecha de generación:` (D-16). Los generadores ordenan sus listas (módulos, rutas, recursos) por clave estable.
- **Reproducibilidad de la evaluación (R27.2, R27.3, R27.4).** `experiment/REPRODUCIR.md` da los comandos exactos desde un clon limpio para MET-1 (con el motor de Docker en ejecución: Docker Desktop iniciado y `docker ps` sin error, R20.19), MET-2 y MET-3 (con autorización y SAM_CLI), y para la reproducción en AWS declara cuenta, permisos IAM, región, estimación de costo y limpieza. Cada resultado JSON lleva el hash del commit evaluado.

#### T4 — Trazabilidad verificable (R26.3)

`docs/TRAZABILIDAD.md` reproduce la matriz de `requirements.md` con los nombres reales de archivo. `skills/_test_support/test_traceability.py` comprueba que cada R1 a R29 figura en la matriz y que cada archivo o prueba citados existen (por ruta y, para pruebas, por nombre de función). Cuando un archivo previsto cambia de nombre durante la construcción, la prueba obliga a actualizar la matriz.

#### T5 — Política de salida: SAM, parámetros, IAM y advertencias (ALC-T-4, ETI-3, ETI-4, R28)

`skills/_test_support/test_generated_output_policy.py` ejecuta la cadena 01 a 05 completa en un directorio temporal y comprueba sobre todos los archivos generados:

| Regla | Comprobación | Requisito |
|-------|--------------|-----------|
| Transform SAM | Toda plantilla declara `Transform: AWS::Serverless-2016-10-31`; con SAM_CLI instalado pasa `sam validate --lint` | R28.1 |
| Parámetros | Entorno, CIDR y orígenes son `Parameters`; ninguna plantilla contiene un identificador de cuenta de 12 dígitos ni un nombre de región fuera de descripciones | R28.2 |
| Mínimo privilegio | Todo `Resource` de IAM es un ARN concreto (referencia a un recurso o `Fn::Sub` con parámetros), salvo las acciones de la lista versionada `skills/_test_support/iam_no_resource_level.json` (por ejemplo `ec2:CreateNetworkInterface`, `xray:PutTraceSegments`, `cloudwatch:PutMetricData`) | R28.3 |
| Advertencia de revisión | Cada plantilla, guía y reporte contiene la advertencia del bloque común `professional-review` (D-18) | R28.4 |
| Dependencia propietaria | Cada guía de despliegue contiene la nota sobre servicios propietarios de AWS y sus implicaciones | R28.5 |

#### T6 — Barandillas de alcance (ALC-X, ETI-1, ETI-2, R25.2, R29)

| Prueba | Qué fija | Requisito |
|--------|----------|-----------|
| `test_independence.py` | Ningún script de `skills/skill-0N-*/scripts/` importa módulos de otro Skill (análisis AST) | R25.2 |
| `test_scope_guardrails.py` | La cadena 01 a 05 sobre una copia del Monolito_Referencia deja intactos los archivos bajo `app/` (hash antes y después); se ejecuta con `socket.socket` sustituido y con un `aws` simulado en el `PATH` que falla si se invoca, y termina bien; el monolito cumple el mínimo de ALC-T (5 módulos, 20 endpoints, 4 tablas) | R29.3 a R29.5 |
| `test_docs_match_outputs.py` | Para cada Skill, las salidas que declaran `SKILL.md` y `README.md` son exactamente las que el script crea; la documentación declara las restricciones de compatibilidad | R5.3, R29.1, R29.2 |
| `test_no_stale_xfail.py` | Ningún `xfail` estricto permanece en `skills/`; el único permitido es el del contrato de revocación del Baseline (`experiment/treatment-3/tests/test_blacklist_contract.py`), que documenta código reutilizado | R25.5, R26.2 |
| `test_iteration_records.py` | Cada `docs/ITERACION_SKILL_0N.md` tiene, por defecto, columnas de corrección, prueba que falla antes y pasa después, y cláusula o requisito citado | R25.3, R25.6 |
| `test_common_blocks_in_sync.py` | Las copias de los bloques comunes (D-2) son idénticas | R1.3, R28.4 |

#### Conservación de la suite actual (P7, R26.2)

La suite de partida (379 pasan, 1 omitida, 5 `xfail` estrictos) se conserva. Los cinco `xfail` evolucionan así: cuatro (`test_s05_validation_depth.py`, login detrás del authorizer en `test_s03_templates.py`, política con caché en `test_s03_authorizer_handler.py`, `/upload-url` en `test_s04_templates.py`) pasan a pruebas normales cuando el cambio de su Skill las corrige; el quinto (contrato de revocación del Baseline) permanece con su motivo porque documenta código que ningún Skill genera (R21.10). Las pruebas nuevas de PostgreSQL pueden figurar como omitidas únicamente con el motivo explícito de R7.9.

(continúa: modelos de datos)

## Data Models

Todos los archivos JSON se escriben en UTF-8 sin BOM con sangría de 2 espacios y claves en el orden que indican estos ejemplos. Todos los cargadores aceptan BOM (`utf-8-sig`). Los campos nuevos respecto de los archivos actuales se marcan con `(nuevo)`.

### Manifiesto `migration-manifest.json` (Skill 01, esquema ampliado)

```json
{
  "metadata": {
    "analyzed_at": "2026-12-03T00:00:00+00:00",
    "monolith_path": "/ruta/al/monolito",
    "total_endpoints": 29,
    "analyzer_version": "1.1.0",
    "skill_version": "1.1.0",
    "warnings": []
  },
  "summary": {
    "total_endpoints": 29,
    "lambda_candidates": 28,
    "fargate_candidates": 0,
    "app_runner_candidates": 0,
    "requires_transformation": 1,
    "critical_blockers": 1,
    "anti_pattern_summary": { "AP-token-blacklist": 5 },
    "pattern_summary": { "capas_simples": 6, "hexagonal": 23 }
  },
  "modules": [
    {
      "name": "servicios",
      "url_prefix": "/api/servicios",
      "cohesion": "high",
      "isolation": "high",
      "cross_blueprint_imports": [],
      "pattern_summary": { "capas_simples": 2, "hexagonal": 4 },
      "endpoints": [
        {
          "id": "servicios.listar_servicios",
          "method": "GET",
          "path": "/api/servicios/",
          "auth_required": false,
          "admin_required": false,
          "compute_target": "lambda",
          "compute_target_rule": "default",
          "migration_complexity": "low",
          "recommended_pattern": "capas_simples",
          "requires_architectural_transformation": false,
          "anti_patterns": []
        }
      ]
    }
  ],
  "lambda_layers": [],
  "migration_sequence": [
    { "phase": 1, "module": "auth", "justification": "...", "prerequisites": [] }
  ],
  "services": []
}
```

| Campo nuevo | Dominio | Regla |
|-------------|---------|-------|
| `endpoints[].compute_target_rule` | `unbounded-loop`, `temp-filesystem-state`, `readonly-public-module`, `default` | `default` si y solo si el destino es `lambda` por omisión |
| `endpoints[].recommended_pattern` | `capas_simples`, `hexagonal` | `capas_simples` si y solo si `migration_complexity = low` (R3.2) |
| `modules[].pattern_summary`, `summary.pattern_summary` | conteos enteros no negativos | La suma por módulo es `len(endpoints)` y la suma global es `total_endpoints` (invariantes I-3 e I-4) |

El esquema JSON (`migration-manifest.schema.json`) fija `additionalProperties: false` en `metadata`, `summary`, módulo y endpoint, y los dominios cerrados de `compute_target`, `migration_complexity`, `recommended_pattern` y `compute_target_rule`.

### `routing-rules.json` (Skill 03)

```json
{
  "version": "1.1.0",
  "total_phases": 6,
  "current_phase": 0,
  "uploads_integration": "module",
  "phases": [
    {
      "phase": 2,
      "name": "clientes",
      "migrated_modules": ["auth", "clientes"],
      "routes": [
        {
          "endpoint_id": "auth.login",
          "module": "auth",
          "method": "POST",
          "path": "/api/auth/login",
          "target": "lambda:auth",
          "integration_type": "AWS_PROXY",
          "authorization": "NONE",
          "deferred_target": null
        }
      ],
      "catch_all": { "path": "/{proxy+}", "method": "ANY", "target": "monolith", "authorization": "CUSTOM" }
    }
  ]
}
```

Dominios: `target` en `monolith`, `lambda:<modulo>`, `lambda:uploads`; `authorization` en `NONE`, `CUSTOM`; `deferred_target` en `null`, `fargate`, `app_runner`. Regla: cada endpoint del manifiesto aparece exactamente una vez por fase y `authorization = NONE` si y solo si `auth_required = false`.

### Informe de portabilidad SQL `sql-portability-report.json` (Skill 02)

```json
{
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

### Matriz de brechas `docs/MATRIZ_BRECHAS.json` (E1; copia en `skills/skill-05-validator/templates/gap-matrix.json`)

```json
{
  "version": "1.0.0",
  "source": "monolith/serverless_taller/GAP_ANALYSIS.md",
  "gaps": [
    {
      "id": "GAP-09",
      "title": "Observabilidad y monitoreo",
      "layer": "observabilidad",
      "root_cause": "ausencia_codigo_infraestructura_operaciones",
      "severity": "media",
      "effort_person_days": 4,
      "owner_skill": "skill-05-validator",
      "max_status": "cerrada",
      "closed_when": [
        { "template": "observability/template-observability.yaml", "resource_type": "AWS::CloudWatch::Alarm", "per": "lambda_function" },
        { "template": "observability/template-observability.yaml", "resource_type": "AWS::CloudWatch::Dashboard", "per": "module" },
        { "template": "observability/template-observability.yaml", "resource_type": "AWS::Logs::MetricFilter", "per": "lambda_function" },
        { "property": "Tracing: Active", "per": "lambda_function" }
      ],
      "partial_when": [
        { "template": "observability/template-observability.yaml", "resource_type": "AWS::CloudWatch::Alarm", "at_least": 1 }
      ],
      "verifying_tests": ["skills/skill-05-validator/scripts/tests/test_s05_observability.py"]
    }
  ],
  "anti_pattern_links": {
    "AP-local-filesystem": ["GAP-02"],
    "AP-strftime-sqlite": ["GAP-04"],
    "AP-token-blacklist": ["GAP-03"],
    "AP-order-num-ts": ["GAP-14"],
    "AP-session-flask": [],
    "AP-cross-blueprint": [],
    "AP-in-memory-singleton": []
  }
}
```

Dominios: `layer` en `persistencia`, `autenticacion`, `observabilidad`, `operacion`, `otra` (con `layer_justification`); `root_cause` en `falta_contexto_entorno`, `decision_arquitectura_tradeoffs`, `cambio_contrato_externo`, `ausencia_codigo_infraestructura_operaciones`; `severity` en `critica`, `alta`, `media`, `baja`; `max_status` en `cerrada`, `parcial`, `sin_automatizar`. Los enlaces de `anti_pattern_links` son los de la decisión P-7 (valor por defecto confirmado por el usuario).

### Tabla de equivalencias `experiment/claude_gap_equivalences.json` (E1.1, D-20)

Relaciona las 18 brechas del Inventario_Claude con las 14 de la Matriz_Brechas. No es una segunda matriz: no añade brechas al catálogo, no suma esfuerzos y no altera ninguna cifra del anteproyecto. Los valores de `layer` y `root_cause` de las filas con equivalencia se copian de `docs/MATRIZ_BRECHAS.json` (herencia), y la prueba verifica que coinciden con los del destino.

```json
{
  "version": "1.0.0",
  "source": {
    "report": "Informe 'Gap Analysis' de Claude (versión en Word), fechado 2026-04-16, conservado fuera del repositorio",
    "model": "Claude Sonnet 4.6 (dato declarado por el usuario, sin confirmación en archivo; el informe solo dice 'Claude (Anthropic)')",
    "scope": "Inventario detallado de 18 brechas de la versión en Word; el informe en Markdown de la misma fecha enumera 22 y no se cubre aquí",
    "numbering_note": "El informe en Word, el informe en Markdown y la Matriz_Brechas de Kiro usan GAP-NN con significados distintos; las brechas de Claude se identifican CL-01 a CL-18"
  },
  "target_matrix": "docs/MATRIZ_BRECHAS.json",
  "effort_note": "El esfuerzo del Informe_Claude está en horas y el de la Rúbrica de Kiro en días-persona: no se suman ni se comparan. La Rúbrica de MET-2 sigue siendo solo la de GAP_ANALYSIS.md (36,75 días-persona).",
  "equivalences": [
    {
      "id": "CL-01",
      "claude_severity": "critica",
      "description": "Base de datos NO generada: sin RDS/Aurora, VPC, Subnets, Security Groups, RDS Proxy ni Secrets Manager",
      "claude_effort_hours": "4-8 h",
      "maps_to": "GAP-07",
      "layer": "persistencia",
      "root_cause": "falta_contexto_entorno",
      "justification": "Ambas describen la infraestructura de base de datos sin generar.",
      "revision": "propuesta del agente, pendiente de revisión del investigador"
    },
    {
      "id": "CL-02",
      "claude_severity": "critica",
      "description": "24 de 29 funciones Lambda sin código; solo 4 handlers de ejemplo",
      "claude_effort_hours": "8-12 h",
      "maps_to": "sin_equivalente",
      "layer": "otra",
      "layer_justification": "Código de los handlers de la aplicación; no es una de las cuatro capas del OG.",
      "root_cause": "ausencia_codigo_infraestructura_operaciones",
      "justification": "Kiro entregó los cinco handlers con la lógica de negocio completa; ninguna de las 14 brechas describe handlers sin código.",
      "revision": "propuesta del agente, pendiente de revisión del investigador"
    }
  ]
}
```

Dominios: `claude_severity` en `critica`, `alta`, `media`, `baja` (normalización de CRÍTICO, ALTO, MEDIO y MENOR del Informe_Claude); `maps_to` en `GAP-01` a `GAP-14` o `sin_equivalente`; `layer` y `root_cause` en los mismos dominios cerrados de la Matriz_Brechas (`layer_justification` obligatorio cuando `layer` es `otra`). `claude_effort_hours` es el texto que declara el Informe_Claude y no se convierte ni se suma. El archivo no contiene ningún campo `total` ni ninguna suma. `revision` es igual en las 18 filas. Cada fila lleva `justification` no vacía.

**Propuesta del agente para las 18 filas** (contenido de origen: Informe_Claude, sección 3; destinos y justificaciones: este diseño, tras leer `monolith/serverless_taller/GAP_ANALYSIS.md`, secciones 2 a 5). Las asignaciones usan la regla del criterio 10 de R19: solo con coincidencia clara; ante duda, `sin_equivalente`. Para las filas con equivalencia, la Capa y la causa raíz son las del destino en la Matriz_Brechas.

| CL | Sev. | Descripción (Informe_Claude) | Horas | Destino | Capa y causa raíz | Justificación |
|----|------|------------------------------|-------|---------|-------------------|---------------|
| CL-01 | critica | Base de datos NO generada: sin RDS/Aurora, VPC, Subnets, Security Groups, RDS Proxy ni Secrets Manager | 4-8 h | GAP-07 | Heredadas de GAP-07 | Ambas describen la infraestructura de base de datos sin generar. GAP-07 añade ElastiCache; CL-01 añade VPC, subredes, grupos de seguridad, RDS Proxy y Secrets Manager. |
| CL-02 | critica | 24 de 29 funciones Lambda sin código; solo 4 handlers de ejemplo | 8-12 h | sin_equivalente | `otra` (código de los handlers de la aplicación); `ausencia_codigo_infraestructura_operaciones` (la más cercana: PLA la define para código que no es lógica de negocio, así que el encaje es parcial) | Kiro entregó los cinco handlers con la lógica de negocio completa (`GAP_ANALYSIS.md`, sec. 2.1 y 2.5); ninguna de las 14 brechas describe handlers sin código. |
| CL-03 | critica | Upload de archivos NO funcional: falta configuración de binary media types y parsing multipart en API Gateway | 2-4 h | GAP-02 | Heredadas de GAP-02 | Ambas tratan la subida multipart del adjunto que no funciona tal cual con API Gateway y Lambda. El propio Informe_Claude propone el patrón de S3 con URL prefirmada, que es la solución que describe GAP-02. Claude lo formula como configuración faltante y Kiro como cambio de contrato. |
| CL-04 | critica | SSM Parameters / Secrets no creados (DATABASE_URL y JWT_SECRET) | 30 min | GAP-12 | Heredadas de GAP-12 | Ambas señalan que los parámetros de SSM o los secretos no se crean antes del primer despliegue. |
| CL-05 | alta | Tokens JWT incompatibles entre monolito y Lambda durante la coexistencia Strangler Fig | 2-4 h | sin_equivalente | `autenticacion`; `cambio_contrato_externo` (el token que emite un backend deja de valer en el otro) | `GAP_ANALYSIS.md` (sec. 2.2) declara que Kiro migró el JWT a PyJWT y ninguna de las 14 brechas trata la compatibilidad de tokens entre monolito y Lambda; GAP-03 trata la revocación. |
| CL-06 | alta | Token blacklist (logout) no implementada: Lambda sin estado persistente | 2-3 h | GAP-03 | Heredadas de GAP-03 | Ambas tratan la revocación de tokens que el monolito resolvía con memoria. Kiro la implementó con DynamoDB y deja la brecha en el modo de falla y en la tabla previa; Claude no la implementó. |
| CL-07 | alta | Cache en memoria no reemplazado (cache_service singleton en 15+ lugares) | 3-5 h | sin_equivalente | `otra` (caché en memoria, estado de aplicación que las cuatro capas del OG no nombran); `decision_arquitectura_tradeoffs` (ElastiCache o DynamoDB) | Kiro reemplazó la caché por un wrapper de Redis con la misma interfaz (`GAP_ANALYSIS.md`, sec. 2.3); lo que le falta es la infraestructura (GAP-06 y GAP-07), que es otro hecho. La coincidencia no es clara. |
| CL-08 | alta | Notificaciones parciales: SNS sin suscriptores, sin integración SES | 2-3 h | sin_equivalente | `otra` (notificaciones); `falta_contexto_entorno` (suscriptores y remitente son datos de la cuenta) | Kiro reemplazó las notificaciones por llamadas a SES (`GAP_ANALYSIS.md`, sec. 2.4) y solo anota que SES requiere configuración manual, sin brecha propia entre las 14. |
| CL-09 | alta | SQL no portable: func.strftime() de SQLite no existe en PostgreSQL | 1-2 h | GAP-04 | Heredadas de GAP-04 | Misma brecha: `func.strftime()` de SQLite no existe en PostgreSQL. |
| CL-10 | alta | Validación Marshmallow no reimplementada; validación manual básica | 3-4 h | sin_equivalente | `otra` (validación de entrada de la aplicación); `ausencia_codigo_infraestructura_operaciones` (misma nota que CL-02) | Kiro copió los esquemas Marshmallow sin cambios (`GAP_ANALYSIS.md`, sec. 2.1 y 6); no hay brecha equivalente. |
| CL-11 | media | Tests unitarios y de integración: 0 generados | 4-6 h | GAP-10 | Heredadas de GAP-10 | Misma brecha: ningún test generado para la versión serverless. |
| CL-12 | media | Script de migración de BD (SQLite a PostgreSQL) no generado | 3-4 h | GAP-05 | Heredadas de GAP-05 | Ambas tratan el script de migración de base de datos que no se generó. El Informe_Claude añade como impacto la ausencia de un proceso de migración de datos y GAP-05 trata las migraciones de esquema; coinciden en el script no generado. Es la asignación con la coincidencia más matizada y la que el investigador debe revisar con más atención. |
| CL-13 | media | CloudWatch Alarms no configuradas | 1-2 h | GAP-09 | Heredadas de GAP-09 | GAP-09 lista las alarmas de CloudWatch entre lo que falta, junto con tableros, X-Ray y registro estructurado; CL-13 es el subconjunto de las alarmas. |
| CL-14 | media | Lambda Authorizer no implementado; cada función valida JWT internamente | 2-3 h | GAP-08 | Heredadas de GAP-08 | GAP-08 lista la autorización a nivel de API Gateway con Lambda Authorizer entre lo que `serverless.yml` no incluye; CL-14 es ese mismo faltante. |
| CL-15 | media | Rollback granular no implementado en el pipeline CI/CD | 2-3 h | sin_equivalente | `operacion`; `ausencia_codigo_infraestructura_operaciones` | GAP-05 menciona la estrategia de rollback de migraciones de base de datos, no el rollback granular por módulo; el CI/CD figura con 0 % en `GAP_ANALYSIS.md` (sec. 6) sin brecha propia entre las 14. |
| CL-16 | baja | CORS permisivo (*), S3 sin cifrado, sin WAF, sin custom domain | 2-4 h | GAP-08 | Heredadas de GAP-08 | Ambas citan el CORS con `*` y la ausencia de WAF; CL-16 añade el cifrado de S3 y el dominio propio. |
| CL-17 | baja | Cold start no optimizado, sin provisioned concurrency | 1 h | sin_equivalente | `otra` (rendimiento: arranque en frío); `decision_arquitectura_tradeoffs` (la concurrencia aprovisionada tiene costo) | GAP-06 trata el arranque en frío que añade la VPC por ElastiCache, no la ausencia de concurrencia aprovisionada; la coincidencia no es clara. |
| CL-18 | baja | generar_numero_orden() puede colisionar bajo concurrencia en Lambda | 30 min | GAP-14 | Heredadas de GAP-14 | `anti_pattern_links` (decisión P-7) enlaza `AP-order-num-ts` con GAP-14; ambas tratan la generación del número de orden y su comportamiento bajo concurrencia o reintentos. |

Resultado de la propuesta: 11 filas con equivalencia (GAP-02, GAP-03, GAP-04, GAP-05, GAP-07, GAP-08 con dos filas, GAP-09, GAP-10, GAP-12 y GAP-14) y 7 `sin_equivalente` (CL-02, CL-05, CL-07, CL-08, CL-10, CL-15 y CL-17). Estos conteos describen la propuesta; el investigador puede cambiarlos y la prueba solo exige las propiedades de R19.14.

### `gap-coverage.json` (Skill 05, consumido por E3)

```json
{
  "schema_version": "1.0.0",
  "generated_from": { "manifest": "monolith/migration-manifest.json", "matrix_version": "1.0.0" },
  "total_gaps": 14,
  "gaps": [
    {
      "id": "GAP-09",
      "status": "cerrada",
      "max_status": "cerrada",
      "evidence": [
        { "file": "serverless-output/observability/template-observability.yaml", "found": "AWS::CloudWatch::Alarm x15" }
      ],
      "verifying_tests": ["skills/skill-05-validator/scripts/tests/test_s05_observability.py"],
      "missing": []
    }
  ],
  "endpoint_completeness": {
    "total": 29,
    "direct": 28,
    "requires_transformation": 1,
    "checks": { "route_in_final_phase": 29, "compute_defined": 29, "authorization_matches": 29, "blocking_anti_patterns_resolved": 28 }
  }
}
```

`status` en `cerrada`, `parcial`, `sin_automatizar`, nunca por encima de `max_status`. `missing` lista las condiciones de `closed_when` que no se cumplieron.

### `experiment/rubric.json` (E3)

```json
{
  "version": "1.0.0",
  "person_day_hours": 8,
  "source": "monolith/serverless_taller/GAP_ANALYSIS.md#4",
  "status_factor": { "cerrada": 0.0, "parcial": 0.5, "sin_automatizar": 1.0 },
  "threshold_reduction_percent": 60,
  "baseline_total": 36.75,
  "efforts": { "GAP-01": 2, "GAP-02": 5, "GAP-03": 1, "GAP-04": 0.25, "GAP-05": 5, "GAP-06": 2, "GAP-07": 5,
               "GAP-08": 2, "GAP-09": 4, "GAP-10": 4, "GAP-11": 0.5, "GAP-12": 1, "GAP-13": 2, "GAP-14": 3 }
}
```

### Casos funcionales `experiment/functional-cases/cases.json` (E2)

```json
{
  "monolith_manifest_sha256": "...",
  "postgres_image": "postgres:15.4",
  "cases": [
    {
      "endpoint_id": "servicios.listar_servicios",
      "handler_module": "functions/servicios/handler.py",
      "handler_function": "_listar",
      "event": { "httpMethod": "GET", "path": "/api/servicios/", "headers": {}, "queryStringParameters": null, "pathParameters": null, "body": null },
      "auth": null,
      "expected": { "status": 200, "body_subset": { "datos.total": 4 }, "ignore": ["datos.items[*].created_at"] }
    }
  ]
}
```

### Resultados de la evaluación (`experiment/results/*.json`)

Todos comparten el bloque `run`: `{ "commit": "<sha>", "date": "...", "python": "...", "tools": { "cfn-lint": "...", "sam": "...|null", "aws": "...", "docker": { "client": "...", "engine": "...|null" } } }` (`engine` es `null` si el motor no responde a `docker ps`) y el estado de la métrica: `"status": "medido" | "estimado" | "no medido"` con `"reason"` cuando no se midió.

```json
{
  "run": { "commit": "abc123", "date": "2026-12-10" },
  "metric": "MET-1",
  "treatment": "t3",
  "status": "medido",
  "monolith_manifest_sha256": "...",
  "postgres_image": "postgres:15.4",
  "rule": { "file": "experiment/EXPERIMENT_DESIGN.md", "commit": "9f3c2a1", "section_sha256": "..." },
  "corrections": { "file": "experiment/results/handler-corrections.json", "diff_sha256": "..." },
  "total_endpoints": 29,
  "threshold_percent": 85,
  "threshold_min_endpoints": 25,
  "runs": [
    {
      "environment": "entregado",
      "variant": "with_declared_corrections",
      "status": "medido",
      "database": { "has_schema": true, "alembic_revision_sha256": "...", "schema_fingerprint": "...", "seed_loaded": true, "tables": 5 },
      "functional": 27,
      "percent": 93.1,
      "endpoints": [
        {
          "id": "servicios.listar_servicios",
          "static": { "input_validation": { "ok": true, "line": 71 }, "db_access": { "ok": true, "line": 78 }, "http_response": { "ok": true, "line": 80 } },
          "dynamic": { "ok": true, "expected_status": 200, "actual_status": 200, "diff": [] },
          "functional": true,
          "failure": null,
          "provenance": "baseline_reused"
        }
      ]
    }
  ]
}
```

Cada archivo `functional-coverage-<tratamiento>.json` contiene exactamente cuatro entradas en `runs`: `environment` en {`entregado`, `comun`} por `variant` en {`as_delivered`, `with_declared_corrections`}. El archivo del Baseline y el de T3 usan el mismo formato JSON. Una ejecución con `status = "no medido"` lleva `reason` (por ejemplo, "motor de Docker sin iniciar") y no lleva `functional` ni `percent`. `database` registra cómo quedó preparada la base de la ejecución: `has_schema = false` y `tables = 0` para el Baseline en el Entorno_Entregado; para las demás, el hash de la revisión de Alembic aplicada, la huella del esquema y el número de tablas. `failure` es `null` en un endpoint funcional y, en uno no funcional, `{ "kind": "import_error" | "postgres_error" | "response_mismatch" | "static_check_failed", "message": "...", "schema_diff": [...] }` (`schema_diff` solo en la Variante `with_declared_corrections`, R20.15). `rule.commit` y `rule.section_sha256` permiten a la prueba de R20.18 comparar la regla con el historial de git.

El resumen de las ocho cifras lo escribe `functional_figures.py` a partir de los dos archivos anteriores; no contiene ninguna medición nueva:

```json
{
  "run": { "commit": "abc123", "date": "2026-12-10" },
  "metric": "MET-1",
  "status": "medido",
  "total_endpoints": 29,
  "threshold": { "percent": 85, "min_endpoints": 25 },
  "figures": [
    { "n": 1, "treatment": "t3", "environment": "entregado", "variant": "with_declared_corrections", "functional": 27, "percent": 93.1, "role": "principal" },
    { "n": 2, "treatment": "baseline", "environment": "entregado", "variant": "with_declared_corrections", "functional": 4, "percent": 13.8, "role": "comparable" },
    { "n": 3, "treatment": "t3", "environment": "comun", "variant": "with_declared_corrections", "functional": 27, "percent": 93.1, "role": "control" },
    { "n": 4, "treatment": "baseline", "environment": "comun", "variant": "with_declared_corrections", "functional": 27, "percent": 93.1, "role": "control" },
    { "n": 5, "treatment": "t3", "environment": "entregado", "variant": "as_delivered", "functional": 27, "percent": 93.1, "role": "control" },
    { "n": 6, "treatment": "baseline", "environment": "entregado", "variant": "as_delivered", "functional": 0, "percent": 0.0, "role": "control" },
    { "n": 7, "treatment": "t3", "environment": "comun", "variant": "as_delivered", "functional": 27, "percent": 93.1, "role": "control" },
    { "n": 8, "treatment": "baseline", "environment": "comun", "variant": "as_delivered", "functional": 0, "percent": 0.0, "role": "control" }
  ],
  "threshold_met_on_principal": true,
  "improvement": { "absolute_endpoints": 23, "absolute_percentage_points": 79.3, "relative_percent": 575.0, "relative_undefined_reason": null },
  "baseline_common_ge_t3": true
}
```

`figures` siempre tiene ocho elementos, numerados del 1 al 8 en el orden de la tabla de E2 y con exactamente un `principal` y un `comparable`. `threshold_met_on_principal` depende solo de la cifra 1. Si la cifra 2 es 0, `relative_percent` es `null`, `relative_undefined_reason` es "cifra comparable 0" y `absolute_endpoints` y `absolute_percentage_points` siguen informados (R23.13). Si algún `status` de las ocho ejecuciones es `no medido`, el resumen es `no medido`, conserva las cifras que sí se midieron y no calcula `threshold_met_on_principal`, `improvement` ni `baseline_common_ge_t3`.

Las cifras de estos ejemplos son ilustrativas del formato, no una predicción.

```json
{
  "run": { "commit": "abc123", "date": "2026-12-10" },
  "metric": "MET-2",
  "status": "medido",
  "rubric": { "version": "1.0.0", "commit": "def456", "sha256": "..." },
  "baseline": { "effort_person_days": 36.75, "difference_with_proposal_range": "36,75 frente a 37 a 40" },
  "t3": {
    "gaps": [ { "id": "GAP-05", "status": "cerrada", "effective_status": "cerrada", "downgrade_reason": null } ],
    "principal": 12.125,
    "conservative": 21.25,
    "optimistic": 3.0,
    "reduction_percent": { "principal": 67.0, "conservative": 42.2, "optimistic": 91.8 },
    "threshold_met_on_principal": true
  }
}
```

```json
{
  "run": { "commit": "abc123", "date": "2026-12-10" },
  "metric": "MET-3",
  "status": "medido",
  "authorization": { "file": "experiment/DEPLOY_AUTHORIZATION.md", "account": "123677442970", "region": "us-east-1" },
  "plan_sha256": "...",
  "cost_estimate_usd": { "per_hour": 0.0, "session_hours": 0, "total": 0.0 },
  "stacks": [
    { "name": "kiro-migration-vpc", "resources": [ { "logical_id": "VPC", "type": "AWS::EC2::VPC", "final_status": "CREATE_COMPLETE", "at": "..." } ] }
  ],
  "rate": { "deployed": 0, "total": 0, "percent": 0.0 },
  "rate_excluding_external_causes": { "deployed": 0, "total": 0, "percent": 0.0 },
  "rate_excluding_container_image_templates": { "deployed": 0, "total": 0, "percent": 0.0 },
  "external_failures": [],
  "phases_not_deployed": [0, 1, 2, 3, 4],
  "cleanup": { "stacks_remaining": [], "buckets_remaining": [] },
  "threshold_percent": 80,
  "threshold_applies_to": "t3",
  "baseline": {
    "status": "medido | no aplicable | no medido",
    "reason": "solo con no aplicable o no medido: motivo exacto",
    "attempt": {
      "procedure": "serverless package sobre una copia de trabajo y sam deploy con el mismo protocolo que T3",
      "time_box_hours": 4,
      "source_tree_sha256_before": "...",
      "source_tree_sha256_after": "...",
      "evidence": [ { "command": "serverless package", "exit_code": 1, "output_excerpt": "...", "date": "2026-12-14" } ]
    },
    "stack_name_prefix": "kiro-migration-baseline",
    "rate": { "deployed": 0, "total": 0, "percent": 0.0 },
    "improvement": { "absolute_percentage_points": 0.0, "relative_percent": null, "relative_undefined_reason": null }
  }
}
```

El bloque `baseline` de `deployability.json` se rige por estas reglas: con `status = "medido"`, lleva `rate` (calculada con la misma regla de conteo que la de T3), `improvement` y los eventos por recurso; con `status = "no aplicable"`, lleva `reason` y `attempt.evidence`, y no lleva `rate` ni `improvement` (nunca `percent: 0`); con `status = "no medido"` (sin autorización vigente o sin SAM_CLI, que afectan también a T3), lleva `reason`. `source_tree_sha256_before` y `source_tree_sha256_after` son iguales siempre. `threshold_applies_to` es `t3`. Si `rate.percent` es 0, `relative_percent` es `null` y `relative_undefined_reason` es "tasa comparable 0" (R23.15). Las cifras del ejemplo ilustran el formato.

### Plan de despliegue `experiment/treatment-3/deploy-plan.json` (E4)

```json
{
  "project_prefix": "kiro-migration",
  "environment_name": "taller",
  "code_bucket": "kiro-lambda-code-<cuenta>-<n>",
  "stacks": [
    {
      "name": "kiro-migration-vpc",
      "template": "serverless-output/persistence/template-vpc.yaml",
      "build": false,
      "capabilities": [],
      "parameters": {},
      "requires_container_image": false
    }
  ]
}
```

Si el empaquetado del Baseline produjo una plantilla, el plan añade la clave `baseline_stack` con el formato de un elemento de `stacks`: `name` con prefijo `kiro-migration-baseline`, `template` que apunta a la Plantilla_Baseline_Empaquetada registrada en `experiment/results/baseline-packaging.json`, y `requires_container_image: false`. Sin plantilla, la clave no existe y MET-3 del Baseline es `no aplicable` (D-21).

### Procedencia `experiment/treatment-3/provenance.json` (E6)

```json
{
  "commit": "abc123",
  "artifacts": [
    { "path": "output/strangler/template-api-gateway.yaml", "origin": "skill_script", "skill": "skill-03-strangler" },
    { "path": "functions/auth/handler.py", "origin": "baseline_reused" },
    { "path": "shared/db.py", "origin": "edited", "baseline_sha256": "...", "diff_sha256": "...", "diff_lines": 3 }
  ]
}
```

### Contrato de exports entre plantillas

Las plantillas se acoplan solo por nombres de export (documentados en las guías) y `test_cross_skill_contracts.py` los verifica.

| Export | Lo produce | Lo consume |
|--------|-----------|------------|
| `${EnvironmentName}-VPCId`, `-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG`, `-RDSSG` | `template-vpc.yaml` (Skill 02) | RDS (Skill 02), NLB y funciones en VPC (Skill 03), Fargate (Skill 03) |
| `${EnvironmentName}-DBProxyEndpoint`, `-DBSecretArn`, `-DBName`, `-DBClusterEndpoint` | `template-rds.yaml` (Skill 02) | `template-ssm.yaml` (Skill 02), observabilidad (Skill 05) |
| `${EnvironmentName}-AuthorizerFunctionArn`, `-TokenBlacklistTableName`, `-TokenBlacklistTableArn` | `template-authorizer.yaml` (Skill 03) | Plantillas de fase (Skill 03); el ARN del authorizer llega al Skill 04 como parámetro `AuthorizerFunctionArn` |
| `${EnvironmentName}-<Modulo>FunctionName` y `-ApiId` (nuevos) | Plantilla de fase (Skill 03) | Observabilidad (Skill 05) |
| `${AWS::StackName}-BucketName`, `-BucketArn` | `template-s3.yaml` (Skill 04) | `template-presigned-lambda.yaml` (Skill 04) |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system - esencialmente, una afirmación formal sobre lo que el sistema debe hacer. Las propiedades son el puente entre las especificaciones legibles por humanos y las garantías de corrección verificables por máquina.*

El prework de esta sección clasificó cada criterio de aceptación de `requirements.md`. La mayoría de los criterios testables como propiedad comparten el mismo mecanismo subyacente con otros criterios del mismo requisito o de requisitos vecinos (por ejemplo, "Allow con un token válido", "Deny con uno vencido" y "Deny con uno revocado" son tres ramas de la misma función de decisión del authorizer). La reflexión de propiedades fusionó esos casos en una sola propiedad que los cubre a todos, y dejó fuera los criterios que son organizativos, de proceso, o que solo tienen sentido como ejemplo sobre una entrada fija (el Monolito_Referencia, un archivo de configuración concreto). El resultado son 43 propiedades que cubren los 29 requisitos (las Propiedades 40 a 43 se añadieron al medir MET-1 en dos Entornos por tratamiento, decisión P-15); cada Skill y cada Medidor implementa las suyas con una única prueba basada en propiedades (Hypothesis, ya en `requirements-dev.txt`), con un mínimo de 100 iteraciones.

### Property 1: Ida y vuelta del manifiesto

*For all* manifiestos producidos por el Analizador (con o sin marca BOM UTF-8), el manifiesto valida contra el esquema JSON, todos los Skills 02 a 05 lo cargan sin error, y serializarlo y volver a cargarlo produce un objeto equivalente al original.

**Validates: Requirements 1.2, 1.3, 1.4**

### Property 2: Determinismo del manifiesto y de su orden de migración

*For all* ejecuciones repetidas del Analizador sobre el mismo monolito, el manifiesto producido (incluida `migration_sequence`) es idéntico.

**Validates: Requirements 1.5**

### Property 3: Dominio de `compute_target` y partición del resumen

*For all* endpoints de cualquier monolito Flask válido, `compute_target` toma exactamente uno de los valores {`lambda`, `fargate`, `app_runner`}; y *for all* manifiestos, `lambda_candidates + fargate_candidates + app_runner_candidates + requires_transformation` es igual a `total_endpoints`.

**Validates: Requirements 2.1, 2.5**

### Property 4: Todo destino distinto de Lambda por defecto queda explicado

*For all* endpoints a los que el Analizador asigna un `compute_target` distinto de `lambda` por omisión, el Analizador registra una regla no vacía que identifica el motivo.

**Validates: Requirements 2.4**

### Property 5: El patrón recomendado es una función pura y monótona de la complejidad

*For all* endpoints, `recommended_pattern` se deriva únicamente de `migration_complexity` (`low` → `capas_simples`; `medium`, `high` y `very_high` → `hexagonal`); *for all* pares de endpoints con la misma complejidad, el patrón asignado es el mismo; *for all* pares (A, B) donde la complejidad de B es mayor o igual que la de A, si A es `hexagonal` entonces B también lo es; y *for all* manifiestos, la suma de los conteos de patrón por módulo y global es igual a los conteos de endpoints correspondientes.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5**

### Property 6: El análisis es de solo lectura y no toca la red

*For all* monolitos analizados, el Analizador nunca abre una conexión de red, nunca ejecuta el código analizado, y deja cada archivo del monolito con el mismo hash salvo el manifiesto escrito en la ruta de salida declarada; y *for all* ejecuciones de la cadena completa de los Skills 01 a 05 sobre una copia del monolito, los archivos bajo `app/` conservan el mismo hash antes y después.

**Validates: Requirements 4.1, 4.3, 29.3**

### Property 7: Las plantillas generadas son desplegables de verdad

*For all* plantillas generadas por los Skills 02 a 05 (variando el manifiesto y las opciones de línea de comandos), la plantilla declara `Transform: AWS::Serverless-2016-10-31`, cfn-lint informa cero hallazgos de nivel Error, y `sam validate --lint` pasa cuando SAM_CLI está instalado.

**Validates: Requirements 5.2, 12.4, 26.5, 28.1**

### Property 8: La salida declarada es igual a la salida creada

*For all* ejecuciones del generador de un Skill, el conjunto de rutas de archivo que su `SKILL.md` declara como salida es igual al conjunto de rutas de archivo que realmente escribe en disco.

**Validates: Requirements 5.3**

### Property 9: Ningún secreto llega jamás a la salida generada

*For all* archivos escritos por cualquier Skill, ninguno contiene el valor de un secreto colocado en el entorno (clave de firma JWT, contraseña de base de datos).

**Validates: Requirements 5.4, 8.6**

### Property 10: La adaptación de modelos preserva la forma y no depende de Flask

*For all* modelos SQLAlchemy detectados en un monolito, el Skill escribe un módulo adaptado que se importa con éxito sin Flask ni Flask-SQLAlchemy disponibles, y el número de sentencias CREATE TABLE a las que compilan los modelos adaptados bajo el dialecto PostgreSQL es igual al número de modelos detectados.

**Validates: Requirements 6.1, 6.2, 6.3**

### Property 11: La detección de SQL no portable nunca modifica el monolito

*For all* monolitos escaneados en busca de funciones SQLite no portables, el Skill informa archivo, línea, función y reemplazo, y deja los archivos de código fuente del monolito sin cambios.

**Validates: Requirements 6.4**

### Property 12: Ida y vuelta de filas en los modelos adaptados (requiere PostgreSQL_Prueba)

*For all* modelos adaptados y filas válidas generadas para ellos, insertar una fila y leerla de nuevo a través del modelo adaptado produce un valor igual al insertado.

**Validates: Requirements 6.6**

### Property 13: El reemplazo de `strftime` es equivalente a SQLite (requiere PostgreSQL_Prueba)

*For all* los tres formatos de agrupación de fechas que usa el Monolito_Referencia y *for all* fechas (incluidos los límites del cambio de año, donde `%W` de SQLite y la numeración de semana de PostgreSQL difieren), la expresión PostgreSQL recomendada produce el mismo período, conteo y suma que la consulta SQLite original sobre las mismas filas.

**Validates: Requirements 6.7**

### Property 14: La migración de esquema respeta las claves foráneas y es su propia inversa

*For all* conjuntos de modelos detectados (incluidos grafos de claves foráneas sintéticos), la revisión inicial de Alembic crea una tabla por modelo en un orden que respeta las dependencias de claves foráneas (verificado en modo `--sql` y contra PostgreSQL_Prueba), `downgrade` las elimina en el orden inverso, y la secuencia `upgrade`, `downgrade`, `upgrade` produce un esquema idéntico al del primer `upgrade`.

**Validates: Requirements 7.1, 7.2, 7.3, 7.6, 7.7**

### Property 15: La generación y la validación nunca producen efectos secundarios

*For all* ejecuciones del generador de cualquier Skill y del validador u orquestador de operaciones del Skill 05, no se abre ninguna conexión de base de datos, no se invoca la CLI de AWS, y ninguno de los artefactos que el Skill genera (pruebas, script de datos, `sam local`) se ejecuta durante la generación.

**Validates: Requirements 7.4, 18.3, 18.5, 20.8, 29.4**

### Property 16: La decisión del authorizer es una función pura de la validez del token y de su revocación

*For all* tokens JWT, el authorizer devuelve Allow con el identificador de usuario y el rol del token si y solo si la firma es válida con la clave configurada, el algoritmo es HS256, el token no está vencido, y su `jti` no figura en la tabla de revocación; en cualquier otro caso devuelve Deny.

**Validates: Requirements 8.1, 8.2, 8.3**

### Property 17: El modo de falla de la revocación se respeta siempre

*For all* fallos simulados de la consulta de revocación, la decisión del authorizer coincide exactamente con el modo configurado (fail-open o fail-closed).

**Validates: Requirements 8.5**

### Property 18: El enrutamiento y la autorización son consistentes con el manifiesto en cada fase

*For all* endpoints y *for all* fases 0 a N, el endpoint resuelve a exactamente un destino (monolito, función Lambda de un módulo, o función de uploads), y su tipo de autorización es `NONE` si y solo si `auth_required` es falso en el manifiesto.

**Validates: Requirements 9.1, 10.3**

### Property 19: La caché del authorizer no cambia la decisión efectiva de acceso

*For all* pares de peticiones que presentan el mismo token dentro del TTL de la caché del authorizer, la decisión de acceso obtenida simulando la caché de API Gateway es igual a la decisión que se obtiene invocando el authorizer en cada petición.

**Validates: Requirements 9.3**

### Property 20: Avanzar o revertir una fase solo cambia ese módulo

*For all* fases k, la plantilla de la fase k+1 difiere de la de la fase k únicamente en los recursos, el permiso y las rutas del módulo migrado; y *for all* fases k y módulos m migrados en k, el artefacto de rollback de m es igual a la fase k con las rutas de m devueltas al monolito y las rutas de los demás módulos migrados sin cambio, y aplicar ese rollback dos veces produce el mismo resultado que aplicarlo una vez.

**Validates: Requirements 10.4, 11.1, 11.2, 11.3**

### Property 21: El trazado está activo en todo lo generado

*For all* funciones Lambda y etapas de API producidas por cualquier Skill, el trazado X-Ray (`Tracing` o `TracingEnabled`) está activo.

**Validates: Requirements 10.5, 14.6**

### Property 22: Las plantillas de cómputo aparecen exactamente cuando se necesitan, con permisos mínimos

*For all* manifiestos, se genera una plantilla de Fargate (o de App Runner) si y solo si el manifiesto contiene al menos un endpoint con ese `compute_target`; y *for all* esas plantillas y *for all* rol IAM declarado por cualquier Skill (salvo las acciones de la lista versionada sin soporte de permisos a nivel de recurso), todo `Resource` es un ARN concreto.

**Validates: Requirements 12.1, 12.2, 12.5, 14.4, 28.3**

### Property 23: La evaluación de estrategias de almacenamiento no deja celdas vacías y justifica con datos

*For all* combinaciones de opciones de subida y endpoints detectados, ninguna celda de dimensión de la tabla de evaluación está vacía, y la estrategia recomendada para cada endpoint se justifica con al menos un dato tomado del manifiesto o de las opciones de línea de comandos.

**Validates: Requirements 13.2, 13.3**

### Property 24: La seguridad del bucket de subidas se mantiene para cualquier configuración, y el comodín se advierte

*For all* listas de orígenes permitidos pasadas al generador, el bucket resultante bloquea el acceso público, cifra los objetos en reposo y restringe CORS exactamente a los orígenes configurados; y siempre que esa lista contiene `*`, se emite una advertencia.

**Validates: Requirements 14.1, 14.3**

### Property 25: Las subidas prefirmadas son seguras para cualquier nombre de archivo

*For all* nombres de archivo (incluidos los que tienen separadores de ruta, caracteres de control o extensiones no permitidas), la política de POST prefirmado restringe `content-length-range` y `Content-Type`, y la clave de S3 se deriva de una versión saneada del nombre, sin segmentos de recorrido de ruta.

**Validates: Requirements 14.5**

### Property 26: El validador informa exactamente lo que cfn-lint encuentra, y nunca declara éxito sin validar todo

*For all* plantillas entregadas al validador (válidas e inválidas), informa cada hallazgo de nivel Error con regla, línea y mensaje, y declara inválida la plantilla si y solo si existe al menos uno; y *for all* combinaciones de pasos de validación ejecutados u omitidos, `deployment_ready` es verdadero si y solo si todos los pasos ejecutados pasaron.

**Validates: Requirements 15.1, 15.6**

### Property 27: La validación de código Lambda es exhaustiva

*For all* archivos de código Lambda generados (válidos, con un error de sintaxis, o sin `lambda_handler`), el validador marca correctamente los errores de sintaxis, la ausencia del handler y las dependencias de terceros no declaradas.

**Validates: Requirements 15.5**

### Property 28: Las verificaciones de completitud por endpoint son exhaustivas e independientes

*For all* endpoints del manifiesto, el validador informa cuatro verificaciones independientes (ruta en la fase final, cómputo definido, autorización conforme a `auth_required`, anti-patrones bloqueantes resueltos), y los endpoints con `requires_architectural_transformation` se cuentan aparte de los de despliegue directo.

**Validates: Requirements 16.1, 16.2**

### Property 29: El número de brechas se deriva, nunca se fija como constante

*For all* matrices de brechas (incluidas matrices sintéticas con un número distinto de brechas), el total que informa el validador es igual al número de entradas de la matriz.

**Validates: Requirements 16.4**

### Property 30: Quitar evidencia solo puede bajar el estado de una brecha

*For all* artefactos que cierran una brecha, eliminar el recurso o la propiedad que satisface la regla de cierre cambia el estado informado de esa brecha a un nivel igual o menor en el orden `cerrada` > `parcial` > `sin_automatizar`, nunca mayor; y *for all* brechas cuya entrada en la matriz las limita a `parcial` (GAP-03, GAP-14), ninguna evidencia produce `cerrada`.

**Validates: Requirements 16.5, 16.7, 21.2**

### Property 31: La observabilidad escala con las funciones generadas

*For all* conjuntos de funciones Lambda a través de las plantillas generadas, cada una tiene al menos una alarma de CloudWatch y un grupo de logs con retención; y al añadir una función a una plantilla de prueba, una nueva ejecución del validador siempre informa la alarma faltante hasta que la plantilla de observabilidad se regenera.

**Validates: Requirements 17.4**

### Property 32: Las pruebas generadas cubren cada endpoint, y la configuración local coincide con el código

*For all* endpoints de despliegue directo, existe un evento de ejemplo de API Gateway y una prueba `pytest` para su handler; y *for all* funciones Lambda generadas, las claves del archivo de variables de entorno local son iguales al conjunto de variables de entorno que la función declara.

**Validates: Requirements 18.1, 18.4**

### Property 33: El informe de evaluación nunca declara más de lo que midió

*For all* resultados de métrica que recibe el generador del informe, un umbral se declara cumplido únicamente cuando el estado de la métrica es `medido` y el valor supera el umbral; cuando el estado es cualquier otro, el informe indica qué falta y no declara el umbral; y *for all* resultados de MET-2 y MET-3, el informe siempre presenta la Cifra_Principal junto con las dos Cotas, y la tasa de desplegabilidad con y sin las exclusiones declaradas. Esto incluye a MET-1: si PostgreSQL_Prueba no está disponible (por falta de servicio o porque el motor de Docker no está en ejecución), la métrica es `no medido` para los dos tratamientos, los dos Entornos y las dos Variantes, y el informe lista qué falta y no declara cumplido el umbral. Y *for all* resultados del intento de medir MET-3 del Baseline cuyo estado no es `medido` por no ser factible (CLI de Serverless que exige cuenta o licencia, empaquetado fallido, tiempo agotado), el informe lo presenta como `no aplicable` con el motivo exacto y la evidencia del intento, nunca como 0 %, sin calcular la mejora relativa de MET-3, y evalúa el umbral de MET-3 solo sobre la tasa de T3.

**Validates: Requirements 20.9, 21.4, 21.6, 22.20, 22.21, 23.1, 23.2, 23.8, 23.14**

### Property 34: La cobertura funcional es un conteo puro, consistente y determinista

*For all* combinaciones de tratamiento, Entorno y Variante, y *for all* conjuntos de resultados estáticos y dinámicos por endpoint, la Cobertura_Funcional es igual al número de endpoints donde ambas verificaciones pasan, dividido por el total, y se informa como "N de 29 (X %)"; solo los endpoints con las tres comprobaciones estáticas verdaderas llegan a la verificación dinámica; un endpoint que falla por una diferencia entre el modelo del handler y el esquema de un Entorno es no funcional en ese Entorno aunque sea funcional en el otro; y *for all* ejecuciones repetidas del Medidor sobre la misma entrada, los conteos son idénticos en cada tratamiento, Entorno y Variante.

**Validates: Requirements 20.1, 20.2, 20.3, 20.4, 20.11, 20.15**

### Property 35: El esfuerzo residual es una función monótona y acotada del estado de las brechas

*For all* asignaciones de Estado_Brecha a las 14 brechas, la Cifra_Principal es 0 cuando todas están `cerrada` e igual al Esfuerzo_Baseline cuando todas están `sin_automatizar`; mejorar el estado de una sola brecha nunca aumenta la Cifra_Principal; y la Cota optimista es siempre menor o igual que la Cifra_Principal, que a su vez es menor o igual que la Cota conservadora. Ninguna brecha cuyo único artefacto de cierre depende de código del Baseline con un contrato incompatible recibe el estado `cerrada`.

**Validates: Requirements 21.3, 21.5, 21.10, 21.11**

### Property 36: La contabilidad de despliegue nunca cuenta dos veces ni infla el éxito

*For all* conjuntos de resultados de despliegue por recurso, la Tasa_Desplegabilidad es igual a los recursos desplegados dividido por el total; un recurso no creado porque uno previo falló o el stack revirtió siempre cuenta como no desplegado; y excluir los recursos que fallaron por una causa externa a la plantilla, o las plantillas que exigen una imagen de contenedor que nunca se proporcionó, nunca reduce la tasa informada respecto de la tasa sin esa exclusión que se declara al lado. La misma regla de conteo se aplica a la Plantilla_Baseline_Empaquetada del Baseline.

**Validates: Requirements 22.5, 22.6, 22.8, 22.11, 22.12, 22.13, 22.15, 22.17**

### Property 37: El despliegue y el control de costo solo se relajan con autorización explícita

*For all* intentos de despliegue, no se crea ningún recurso de AWS a menos que exista una autorización vigente para la cuenta y la región activas; y el despliegue continúa sin pedir confirmación al usuario únicamente mientras la estimación de costo sea menor o igual a 10 USD. La estimación suma el despliegue de T3 y el intento sobre el Baseline, que comparten el tope.

**Validates: Requirements 22.2, 22.8, 22.18**

### Property 38: La generación es reproducible byte a byte

*For all* Skills, ejecutar el generador dos veces con el mismo manifiesto y las mismas opciones produce archivos idénticos, salvo las líneas que llevan una marca de tiempo de generación.

**Validates: Requirements 27.1**

### Property 39: Todo artefacto generado lleva sus advertencias obligatorias

*For all* archivos generados por cualquier Skill que sean plantillas, guías o reportes, la advertencia de revisión profesional está presente; y *for all* guías de despliegue generadas, la nota de dependencia de servicios propietarios está presente.

**Validates: Requirements 28.2, 28.4, 28.5**

### Property 40: Solo la cifra principal decide el umbral de MET-1

*For all* conjuntos de ocho cifras de MET-1 (conteos de 0 a 29 por tratamiento, Entorno y Variante, con estado `medido`), el umbral se declara cumplido si y solo si la cifra principal (T3, Entorno_Entregado, `with_declared_corrections`) es de al menos 25 de 29; y *for all* modificaciones de cualquiera de las otras siete cifras, el veredicto del umbral y la identificación de las cifras principal y comparable no cambian.

**Validates: Requirements 20.7, 20.16**

### Property 41: El informe publica siempre las ocho cifras y declara lo que implican

*For all* resultados de MET-1 del Baseline y de T3 (incluidos conteos iguales, ceros y una cifra del Baseline en el Entorno_Común menor, igual o mayor que la de T3), el informe contiene una sola tabla con las ocho cifras, una por cada combinación de tratamiento, Entorno y Variante, en un orden fijo, sin omitir ninguna y con exactamente una principal, una comparable y seis de control; contiene siempre la explicación de qué mide cada Entorno y la declaración de que el Baseline en el Entorno_Común puede igualar a T3; y cuando la cifra del Baseline en el Entorno_Común es mayor o igual que la de T3 en la misma Variante, lo declara además de forma expresa y atribuye la diferencia entre ambos tratamientos en el Entorno_Entregado a la infraestructura de base de datos y no al código de los handlers.

**Validates: Requirements 20.17, 23.9, 23.10, 23.11, 23.12**

### Property 42: La mejora relativa nunca divide por cero

*For all* pares de cifras (principal, comparable) con valores enteros de 0 a 29, la mejora relativa es `(principal − comparable) / comparable × 100` cuando la cifra comparable es mayor que 0 y es indefinida cuando es 0; en ese caso la diferencia absoluta en endpoints y en puntos porcentuales sigue calculada y el informe declara la mejora relativa como no definida, sin mostrar un cociente, un infinito ni un porcentaje inventado. Lo mismo vale *for all* pares de tasas de desplegabilidad de MET-3 (T3, Baseline medido) con la tasa del Baseline en 0: la diferencia en puntos porcentuales sigue calculada y la mejora relativa se declara no definida.

**Validates: Requirements 23.13, 23.15**

### Property 43: Cada ejecución de MET-1 parte de una base aislada, y el Baseline entregado parte de una base sin tablas ni datos (requiere PostgreSQL_Prueba)

*For all* permutaciones del orden de ejecución de los casos funcionales y *for all* repeticiones de una ejecución, el resultado de cada endpoint (funcional o no, y su motivo de fallo) es el mismo que al ejecutarlo solo, porque cada caso parte de una copia nueva de la base de la ejecución; y *for all* casos del Baseline en el Entorno_Entregado, la base que recibe el handler no contiene ninguna tabla, secuencia ni dato antes de ejecutar el caso.

**Validates: Requirements 20.11, 20.12, 20.13**

### Criterios que quedaron fuera de las propiedades formales

El prework clasificó como "no testable como propiedad" los criterios que son reglas de proceso sobre el repositorio o el historial de git (R1.7, R5.5, R6.8, R7.8 a R7.10, R9.4, R10.6, R11.4 en su parte de decisión, R14.8, R15.7, R19.5 a R19.7, R19.15, R20.5, R20.6, R20.14, R20.18, R20.19, R21.9, R22.3, R22.19, R23.4 a R23.7, R25.3 a R25.6, R26.1 a R26.4, R26.6, R27.2 a R27.4, R29.2), y los que son comprobaciones de contenido de documentación o cifras de regresión sobre una entrada fija (R1.1, R1.6, R2.2, R2.3, R2.6, R2.7, R3.6, R3.7, R4.2, R4.4, R5.1, R6.5, R7.5, R8.4, R9.2, R12.3, R13.1, R13.4, R13.5, R14.2, R14.7, R15.2 a R15.4, R16.3, R16.6, R17.1 a R17.3, R17.5, R17.6, R18.2, R18.6, R19.1 a R19.4, R19.8 a R19.14, R20.10, R22.1, R22.4, R22.7, R22.9, R22.10, R22.14, R22.16, R23.3, R24.1 a R24.7, R25.1, R25.2, R29.1, R29.5). Estos se cubren con pruebas unitarias, de regresión o estructurales en la *Testing Strategy* de cada Skill, no con pruebas basadas en propiedades.

## Error Handling

El manejo de errores sigue un principio único en los cinco Skills y en el Medidor: **un componente que no puede verificar algo lo dice, y nunca lo sustituye por una suposición favorable.** Esto es la aplicación directa de P4 y P6 del diseño, y de la regla del usuario de que ningún resultado se oculta ni se suaviza.

### Códigos de salida (consistentes entre los cinco Skills)

| Código | Significado | Skills que lo usan |
|--------|-------------|---------------------|
| 0 | Éxito; para el Skill 05 en modo validación, significa que no hubo hallazgos de nivel Error (no que todo esté "verificado": ver `no verificado` abajo) | 01 a 05 |
| 1 | Entrada inválida o ausente (directorio del monolito, manifiesto) | 01 a 05 |
| 2 | Precondición de dominio no satisfecha (sin blueprints en el Skill 01; sin endpoints con el anti-patrón correspondiente en el Skill 04; validación con al menos un Error en el Skill 05) | 01, 04, 05 |
| 3 | Fallo de escritura en disco (Skill 01) o ciclo de claves foráneas irresoluble (Skill 02) | 01, 02 |
| 3 | `no verificado`: cfn-lint no está disponible (Skill 05) | 05 |

### Jerarquía de errores por componente

**Analizador (Skill 01).** Errores fatales (terminan el proceso): directorio inexistente (código 1), sin blueprints Flask (código 2), fallo de escritura del manifiesto incluso con el `fallback` a `cwd` (código 3, ya implementado). Errores no fatales (se acumulan en `metadata.warnings` y el análisis continúa): archivo con `SyntaxError`, blueprint sin archivo de rutas localizable, decorador de ruta con forma inesperada. El invariante de diseño: una advertencia nunca enmascara un hallazgo de anti-patrón; si el Analizador no puede decidir, prefiere sobreestimar `migration_complexity` en vez de subestimarla silenciosamente (ya es el comportamiento de `ComplexityScorer`, que no se modifica en ese aspecto).

**Generadores (Skills 02, 03 y 04).** Errores fatales: manifiesto inexistente o sin las claves requeridas (código 1), directorio del monolito inexistente donde aplica (código 2), ciclo de claves foráneas en el Skill 02 (código 3). Ningún generador atrapa una excepción de escritura de archivo de forma silenciosa: si `output_dir` no es escribible, el proceso termina con el mensaje de la excepción del sistema operativo y un código distinto de 0 (no hay `fallback` a `cwd` en los Skills 02 a 04, a diferencia del Skill 01, porque sus guías asumen una ruta de salida explícita del desarrollador). Un anti-patrón que el Skill no sabe traducir (por ejemplo, un formato de `strftime` no resuelto) no detiene la generación: se registra en el informe correspondiente (`sql-portability-report.json`, `STORAGE_STRATEGY_EVALUATION.md`) con `resolved: false` para que el desarrollador lo revise, y la advertencia de revisión profesional ya cubre ese caso.

**Validador, observabilidad y operación (Skill 05).** Tres niveles de certeza, nunca colapsados en un booleano optimista:
- `aprobado`: el paso se ejecutó y no encontró problemas.
- `no ejecutado`: la herramienta externa (SAM_CLI) no está disponible; no cuenta como aprobado ni como fallo.
- `no verificado`: la herramienta crítica (cfn-lint) no está disponible; el Validador termina sin emitir "Validación EXITOSA" y con instrucciones de instalación (código de salida 3).
- `inválido`: se ejecutó y encontró al menos un hallazgo de nivel Error.

`deployment_ready` es una función pura de estos cuatro estados (Property 26): verdadero solo si todo lo ejecutado es `aprobado` y no hay ningún `inválido`; los pasos `no ejecutado` se listan aparte. La misma disciplina aplica a `GapTracker`: un estado de brecha solo sube de `sin_automatizar` a `parcial` o a `cerrada` con evidencia objetiva (archivo, recurso, prueba citada); nunca por omisión de la comprobación.

**Medidor (E2 a E4).** Cada medidor distingue tres resultados para cada métrica: `medido` (con el valor), `estimado` (no se usa en este diseño: ninguna métrica se estima a partir de una proxy cuando no se puede medir directamente) y `no medido` (con el motivo exacto: PostgreSQL_Prueba no disponible porque el CLI de Docker no existe o su motor no está en ejecución y no hay servicio de CI, falta `Autorización_Despliegue`, falta SAM_CLI, la cuenta o región activas no coinciden). `no medido` nunca se convierte en 0 % ni se omite de la tabla del informe: aparece con su motivo (Property 33). Solo MET-3 del Baseline admite un cuarto resultado, `no aplicable`: el intento de empaquetar y desplegar el Baseline (D-21) no fue factible (el CLI de Serverless exige una cuenta o una licencia, el empaquetado falla por causas ajenas a las plantillas o se agota el tiempo de 4 horas). Se informa con el motivo exacto y la evidencia del intento (comando, salida y fecha) y, igual que `no medido`, nunca se convierte en 0 % (Property 33). Un error de un caso individual (por ejemplo, un handler que lanza una excepción no capturada al invocarlo con el evento de prueba, o que falla con un error de PostgreSQL porque el Entorno no tiene la tabla o la columna que su modelo espera) se registra como ese endpoint no funcional en ese Entorno, con el `traceback` o el error de PostgreSQL y el `schema_diff` en la evidencia; no se descarta el caso, no se reduce el denominador y no se ajusta el esquema ni el handler (R20.15). En cambio, un Entorno mal preparado (por ejemplo, la base del Baseline en el Entorno_Entregado contiene alguna tabla, o el hash de la revisión de Alembic aplicada no coincide con el de la salida de T3) es un error de la medición y no del tratamiento: aborta esa ejecución con un mensaje que lo nombra y no la cuenta como cifra.

**Fallos de herramientas externas.** cfn-lint, `sam`, `aws` y `docker` se invocan como subprocesos. Para Docker se distingue el CLI instalado del motor en ejecución: `docker --version` correcto con `docker ps` fallido (el caso del equipo del usuario el 2026-12-03 y el 2026-12-11) se informa como "motor de Docker sin iniciar; iniciar Docker Desktop y repetir", no como "Docker no instalado" ni como un fallo de la prueba. Un código de salida distinto de 0 de cfn-lint con una salida JSON bien formada se interpreta según sus hallazgos; una salida que no es JSON válido (cfn-lint roto o una versión incompatible) es un error fatal del paso, no una lista vacía de hallazgos (ya es el comportamiento de `skills/_test_support/cfn.py::lint_findings`, que lanza `AssertionError` con el `stdout`/`stderr` capturados en ese caso, y no cambia).

**Errores durante el despliegue real (E4).** Cualquier paso puede fallar: el simulacro, la lectura de identidad de AWS CLI, la creación de un stack. En todos los casos la regla es la misma: si un paso anterior a la creación de recursos falla, no se crea ningún recurso (Property 37); si falla durante la creación, la limpieza (`cleanup_infrastructure.ps1`) se ejecuta de todas formas el mismo día, y el recurso que falló se registra como no desplegado con su causa (externa a la plantilla o no).

### Qué nunca ocurre (invariantes de manejo de errores)

- Ningún Skill generador atrapa una excepción solo para imprimir "✅ Generación completada" a continuación.
- Ninguna prueba se marca como `xfail` para ocultar un defecto que el spec exige corregir (R25.5); el único `xfail` que permanece documenta código reutilizado del Baseline que ningún Skill puede tocar.
- Ninguna variante desfavorable de una métrica (la cifra `as_delivered`, la Cota conservadora, la tasa de despliegue con fallas externas incluidas) se omite del informe en favor de la variante que luce mejor.
- Ninguna de las ocho cifras de MET-1 se omite ni se reordena (tampoco la del Baseline en el Entorno_Común ni una del Baseline en 0), y la cifra principal no se elige después de ver los resultados: la fija la regla de `EXPERIMENT_DESIGN.md` en un commit anterior a la medición.
- Una mejora relativa con la cifra comparable en 0 nunca se presenta como un cociente o un porcentaje: se declara no definida.

## Testing Strategy

### Enfoque dual

Las pruebas unitarias y de integración cubren ejemplos concretos, casos límite y puntos de integración entre componentes (por ejemplo, el Monolito_Referencia produciendo 29 `lambda` y una transformación, o la fase 0 del Skill 03 con el login público). Las pruebas basadas en propiedades cubren las 43 propiedades de la sección anterior sobre un espacio de entradas generado, con un mínimo de 100 iteraciones cada una. Ninguna de las dos sustituye a la otra: las pruebas de ejemplo fijan cifras de regresión sobre la única entrada que de verdad importa para la tesis (el Monolito_Referencia), y las de propiedades evitan que un cambio futuro rompa el comportamiento general sin que ninguna de esas cifras concretas lo note.

Cada sección "Estrategia de pruebas y puerta de salida" de los Skills 01 a 05 (en *Components and Interfaces*) ya lista los archivos de prueba, qué fijan y el requisito que cubren; esta sección añade las reglas transversales de construcción y ejecución de esas pruebas.

### Biblioteca de propiedades y configuración

- **Biblioteca:** Hypothesis (`hypothesis>=6`, ya en `requirements-dev.txt`). No se implementa generación de casos a mano donde Hypothesis ya resuelve el problema.
- **Iteraciones:** `@settings(max_examples=100)` como mínimo en cada prueba de propiedad; las que dependen de PostgreSQL_Prueba pueden acotar el número de ejemplos (documentado en el propio test) porque cada ejemplo abre una conexión real, pero nunca bajan de 20.
- **Etiqueta de cada prueba de propiedad:** un comentario inmediatamente antes de la función, con el formato exigido:

  ```python
  # Feature: skills-anteproyecto-compliance, Property 16: La decisión del authorizer es una
  # función pura de la validez del token y de su revocación
  @settings(max_examples=100)
  @given(token=valid_or_invalid_jwt(), revoked=st.booleans())
  def test_authorizer_decision_is_pure_function_of_validity_and_revocation(token, revoked):
      ...
  ```

- **Generadores compartidos** (`skills/_test_support/generators.py`, nuevo): `manifests()` (manifiestos sintéticos con módulos, endpoints, anti-patrones y complejidades aleatorias que respetan el esquema de C01.1), `monolith_trees()` (árboles de archivo Python sintéticos para las propiedades de privacidad y de modelos), `jwt_tokens()` (válidos, vencidos, con firma alterada, con `alg: none`), `filenames()` (cadenas arbitrarias, incluidas con `../`, nulos y extensiones fuera de la lista permitida), `gap_status_vectors()` (vectores de 14 estados para las propiedades de R21), `deployment_outcomes()` (conjuntos de resultados de recursos con fallos internos/externos para R22), `met1_figures()` (ocho conteos de 0 a 29 por tratamiento, Entorno y Variante, con estado `medido` o `no medido`, para las Propiedades 34, 40, 41 y 42) y `case_orders()` (permutaciones del orden de los casos funcionales para la Propiedad 43). Cada Skill importa solo los generadores que necesita; ninguno importa un módulo de otro Skill (coherente con D-1 y T6).
- **Reglas de las propiedades que dependen de PostgreSQL_Prueba:** se marcan con `@pytest.mark.postgres`; el fixture de `skills/_test_support/postgres.py` (D-10) se comparte entre los Skills 02 y el Medidor E2; con el CLI de Docker ausente o con el motor sin iniciar (`docker ps` falla) y sin `POSTGRES_TEST_URL`, se omiten con el mensaje que exige R7.9, que nombra la causa y la acción (iniciar Docker Desktop), nunca en silencio.

### Balance de pruebas unitarias

Las pruebas unitarias no intentan cubrir el espacio de entradas que ya cubre una propiedad. Se concentran en:

- **Ejemplos que demuestran comportamiento correcto:** la clasificación de los 29 endpoints del Monolito_Referencia, la fase 0 con el login público, el bucket con los orígenes por defecto.
- **Puntos de integración entre componentes:** que el Skill 03 importe los exports correctos del Skill 02 (`test_cross_skill_contracts.py`), que el Skill 05 consuma la salida real de los Skills 02 a 04 en la cadena completa (`test_chain_default_layout.py`).
- **Casos límite y de error** que una propiedad generada al azar raramente alcanzaría por sí sola: el ciclo de claves foráneas, el CLI de Docker instalado con el motor sin iniciar, la ausencia del CLI de Docker, la ausencia de SAM_CLI, el manifiesto sin la clave `modules`, el nombre de archivo vacío.

Esto evita la duplicación: una propiedad con 100 iteraciones ya ejercita muchos más casos que una lista larga de ejemplos, y una lista larga de ejemplos sin propiedades detrás dejaría sin cubrir las entradas que nadie pensó en escribir a mano (el motivo original por el que R6.7 encontró la diferencia entre `%W` y `WW`).

### Pruebas de mutación

El spec exige explícitamente pruebas de mutación sobre los defectos que debe detectar (Property 30, R16.5): `skills/skill-05-validator/scripts/tests/test_s05_gap_tracking.py` genera la salida completa de la cadena 01 a 04 para el Monolito_Referencia una sola vez por sesión de pytest, y luego, para cada brecha `cerrada` esperada, aplica una mutación dirigida sobre una copia de esa salida (eliminar el recurso `DBProxy`, eliminar una alarma de CloudWatch, poner `Tracing: Active` en `false`, vaciar `gap-coverage.json` de una regla) y vuelve a ejecutar `GapTracker` sobre la copia mutada. La aserción no es "el estado cambia", sino la relación de orden exacta de Property 30: el nuevo estado es igual o menor en `cerrada > parcial > sin_automatizar`, nunca mayor. Esto evita el defecto que tenía el Validador anterior, donde la detección por texto podía no notar un recurso eliminado si otra palabra clave seguía presente en el archivo (H-8).

### Pirámide de pruebas por nivel

```mermaid
flowchart TD
    A[Pruebas de propiedades - Hypothesis, >=100 iteraciones, 43 propiedades] --> B[Pruebas unitarias - ejemplos, límites, integración]
    B --> C[Pruebas de plantilla con cfn-lint real - skills/_test_support/cfn.py]
    C --> D[Pruebas de mutación - gap tracking]
    D --> E[Cadena completa 01 a 05 - test_chain_default_layout.py, test_the_whole_chain_runs_from_the_installed_location]
    E --> F[Medicion real opcional - PostgreSQL_Prueba Docker, contra postgres marker]
    F --> G[Despliegue real opcional y autorizado - E4, solo con DEPLOY_AUTHORIZATION.md vigente]
```

Los niveles A a E se ejecutan siempre, en cada máquina, sin AWS y sin el motor de Docker (aunque con el CLI ausente o el motor sin iniciar algunas pruebas del nivel B se omiten con el motivo de R7.9). El nivel F exige PostgreSQL_Prueba: el motor de Docker iniciado (Docker Desktop, con `docker ps` sin error) o el servicio de CI. La medición de MET-1 (E2) pertenece a este nivel. El nivel G exige autorización humana vigente y solo lo ejecuta el Medidor E4, nunca una prueba de la suite de los Skills.

### Independencia por Skill (R25.1)

`pytest.ini` conserva `testpaths = skills experiment/treatment-3/tests`. Un `conftest.py` nuevo en la raíz del repositorio recorre `skills/skill-0N-*/scripts/tests/` y aplica el marcador `skillNN` a cada prueba según su ruta, sin que cada archivo de prueba tenga que declararlo. `python -m pytest -m skill03` ejecuta solo las pruebas del Skill 03, usando los Manifiestos de prueba versionados de `fixtures/`, nunca archivos que otro Skill haya generado en disco durante la misma sesión. El flujo de CI añade una matriz de cinco trabajos (uno por Skill) que ejecuta exactamente ese comando, además del trabajo que ejecuta toda la suite.

### Qué no se prueba con propiedades (y por qué)

Siguiendo la guía de "cuándo NO usar PBT" del flujo de trabajo: las plantillas IaC se validan con cfn-lint real (snapshot funcional de una herramienta externa), no generando plantillas YAML arbitrarias; el despliegue real en AWS se mide con 1 a 3 ejecuciones autorizadas (E4), no con cientos de intentos que costarían dinero; la activación de un Skill en una sesión real de Kiro se registra como evidencia humana (E6), porque no hay una función pura que probar; y los textos fijos de documentación (SKILL.md, guías) se verifican por contenido exacto, no por propiedades sobre un espacio de textos generado.
