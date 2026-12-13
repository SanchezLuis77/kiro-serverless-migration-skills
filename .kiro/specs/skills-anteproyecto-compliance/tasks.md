# Implementation Plan: Cumplimiento de los objetivos del anteproyecto por los cinco Agent Skills

## Overview

Este plan convierte `requirements.md` (R1 a R29) y `design.md` (componentes C01 a C05, E1 a E6 con E1.1, T1 a T6; decisiones D-1 a D-21; propiedades 1 a 43) en tareas que un agente de código puede ejecutar. La fuente de verdad es `Anteproyecto_MIS_KIRO.md`: es la rúbrica de calificación de la universidad y ningún objetivo, general o específico, puede quedar sin cumplirse. Regla "ni más, ni menos": ninguna tarea añade alcance que el anteproyecto no tenga, y todo objetivo tiene al menos una tarea que lo cumple (tabla de verificación al final).

Este plan solo escribe tareas. No modifica código, `requirements.md`, `design.md` ni `.config.kiro`.

### Cómo leer las tareas

- Cada tarea cita `_Requirements:_` (criterios de `requirements.md`, por ejemplo `6.6` = R6, criterio 6) y `_Cláusula:_` (cláusula del anteproyecto, con las abreviaturas del Glosario: OG, OE1 a OE4, ALC-T, ALC-X, ALC-S, MET-1 a MET-3, RES, FAS, PLA, ETI, MAR).
- **(acción del usuario)**: solo Luis puede hacerla (Docker Desktop, SAM CLI, sesiones en Kiro, datos del experimento, decisiones). El agente no debe ejecutarla ni simularla: debe detenerse, pedirla y verificar su evidencia.
- **(el usuario inicia)**: tarea con recursos AWS con costo (cuenta 123677442970, us-east-1). El agente la prepara y comprueba; el usuario da la orden de ejecutar. Siempre con simulacro previo, tope de 10 USD y borrado el mismo día (R22).
- Las pruebas que verifican un criterio de aceptación ligado a un objetivo son **requeridas**. Llevan `*` (opcionales) solo las pruebas de propiedad que generalizan un criterio que ya cubre una prueba de ejemplo REQUERIDA en la misma tarea o en el mismo bloque: Propiedades 2, 4, 9, 11, 17, 21, 22 (la parte "se genera si y solo si"), 23, 24, 25, 27, 28, 29, 32, 36 y 37. Las demás propiedades de las 43 son requeridas, incluidas las que R26.4 exige como propiedad (1, 3, 5, 12, 14, 18, 20, 34 y 35). Cada tarea opcional nombra el ejemplo requerido que ya cubre el criterio.
- Actualización del 2026-12-13 (decisiones P-7, P-8, P-10 a P-14, P-16 y P-17): no añade propiedades, que siguen siendo 43. Amplía las Propiedades 33, 36, 37 y 42 (MET-3 del Baseline `no aplicable`, tope de costo compartido y mejora relativa con el Baseline en 0) sin cambiar la lista de propiedades opcionales: la parte nueva de la 33 y de la 42 se prueba en las tareas requeridas 24.1 y 25.9, y la de la 36 y la 37 está cubierta por los ejemplos requeridos de 25.3, de modo que 36 y 37 siguen siendo opcionales con el mismo criterio. La Tabla_Equivalencias (R19.8 a R19.14) se comprueba con una prueba estructural de ejemplo, requerida, en la tarea 2.11. Las tareas nuevas son 2.11, 25.9, 25.10 y 27.5; los ID, títulos, orden y estado de las tareas existentes no cambian (las tareas 1 y 1.1 a 1.6 están completadas y no se tocaron). Se amplió el cuerpo de las tareas 2.8, 21.1, 21.2, 22.1, 24.1, 24.2, 25.1, 25.2, 25.3, 25.6, 25.7, 25.8, 26, 27.1 a 27.4 y 28.1, y se retiró el lenguaje condicional de las preguntas ya resueltas P-7, P-8, P-10, P-12, P-13 y P-14 en las tareas 2.4, 4.1, 4.9, 4.14, 4.15, 10.1, 10.3, 10.13, 10.15, 10.17, 10.18, 13.1, 13.2, 13.10, 16.8 y 19.4.
- Orden dentro de cada Skill (FAS-3): (a) pruebas que fallan primero, con la salida roja registrada en `docs/ITERACION_SKILL_0N.md`; (b) implementación; (c) plantillas de referencia y `SKILL.md`; (d) especificación funcional `.kiro/specs/skill-0N-*/`; (e) puerta de salida con comando exacto y commit; (f) sesión real en Kiro del usuario. No se avanza a un Skill hasta superar la puerta del anterior.
- Verificación: desde la raíz del repositorio, con `python -m pip install -r requirements-dev.txt` hecho. En PowerShell 5 hay que borrar las variables de codificación antes de las pruebas: `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` (R26.1). Los archivos del repositorio usan CRLF y UTF-8 sin BOM.

### Secuencia y calendario (unas 5 semanas hasta la sustentación del 2027-01-19; 192 horas del anteproyecto)

1. Día 1: tarea 1 completa (decisiones, Docker, SAM CLI, datos preliminares, agenda de sesiones). Son pasos con plazo o dependencia del usuario y no deben bloquear después.
2. Semana 1: tareas 2 y 3 (cimientos y reglas congeladas), Skill 01 (tareas 4 a 6) y Skill 02 (tareas 7 a 9).
3. Semana 2: Skill 03 (tareas 10 a 12, el más grande) y Skill 04 (tareas 13 a 15).
4. Semana 3: Skill 05 (tareas 16 a 18), cierre transversal (19) y congelación de los Skills (20). Las sesiones de Kiro de cada Skill (tareas 6, 9, 12, 15 y 18) se hacen en paralelo, el mismo día en que se supera su puerta.
5. Semana 4: sesión T3 (21), MET-1 (22), MET-2 (23), informe parcial (24) y preparación de MET-3 (25).
6. Semana 5: MET-3 (27) con despliegue y borrado el mismo día, informe final, trazabilidad y punto de control final (28 y 29). Dejar al menos 3 días de margen antes de la sustentación; la redacción de la tesis corre en paralelo fuera de este repositorio.

### Qué recortar primero si el tiempo aprieta (sin dejar ningún objetivo sin cumplir)

Orden de recorte, de lo más prescindible a lo menos:

1. Las tareas opcionales `*` (pruebas de propiedad suplementarias). Cada una tiene una prueba de ejemplo requerida que ya cubre el criterio.
2. Tareas de apoyo que no cumplen una cláusula por sí mismas: trabajos de CI por Skill y `test_common_blocks_in_sync.py` (la copia idéntica de bloques comunes se revisa a mano), actualización de hooks y steering (la relación con Kiro se documenta igual en cada especificación, R24.5), `PROGRESS.md` y guías extra.
3. Profundidad de los ejemplos de propiedad requeridos: bajar `max_examples` solo en las pruebas con PostgreSQL_Prueba (el diseño lo permite, mínimo 20), nunca en las demás.
4. Nunca se recorta: pruebas rojas de criterios, puertas de salida, reglas congeladas, sesiones de Kiro (FAS-3), especificaciones de los cinco Skills (OE2), medición de MET-1 a MET-3. Si MET-3 no puede medirse (sin SAM CLI, sin autorización o por costo), el informe la declara "no medida" y el umbral de MET-3 no se declara cumplido: es el único recorte que deja una métrica sin cifra, por eso MET-3 se prepara pronto (tareas 1.3 y 25) y se mide en la semana 5 como máximo.

## Tasks

- [x] 1. Arranque: acciones del usuario con plazo largo y línea base
  - [x] 1.1 (acción del usuario) Confirmar o cambiar las preguntas abiertas P-7, P-8, P-10, P-11, P-12, P-13 y P-14
    - El diseño avanza con la propuesta por defecto de cada pregunta. Si Luis no responde, el plan usa la propuesta. Si cambia una opción, la respuesta debe llegar antes de la tarea que cada pregunta indica como "Antes de".
    - El agente anota cada respuesta en el encabezado "Decisiones aplicadas" del `docs/ITERACION_SKILL_0N.md` del Skill afectado cuando lo crea. Si una respuesta cambia un requisito, el agente no edita `requirements.md` ni `design.md` en este plan: devuelve el cambio al flujo de especificación.
    - P-7 (numeración canónica de brechas; propuesta: `GAP_ANALYSIS.md`, catálogo de 14, `AP-session-flask` sin brecha, "connection pooling" a GAP-07). Tareas que cambian: 2.4, 4.9, 4.14, 16.8, 16.18, 19.4. Antes de: 2.4. Si se amplía el catálogo, cambian la suma de la rúbrica (36,75), el umbral (14,7) y la cifra de 14 brechas del anteproyecto.
    - P-8 (IaC de cómputo; propuesta: funciones por módulo, Fargate y App Runner, sin alojar el monolito). Tareas: 10.10, 10.11, 10.16, 10.18, 25.2. Antes de: 10.1.
    - P-10 (estrategias de almacenamiento; propuesta: POST prefirmado, API Gateway y Lambda, EFS, CloudFront). Tareas: 13.2, 13.3, 13.10. Antes de: 13.1.
    - P-11 (T3 por sesión real y MET-3 del Baseline no medido; alternativa: ejecución manual de scripts, o medir el Baseline con `serverless package`). Tareas: 21.1, 21.2, 24.1, 24.2, 25.2, 25.6. Antes de: 21.1.
    - P-12 (authorizer fail-open; alternativa fail-closed). Tareas: 10.3, 10.4, 10.13, 10.15. Antes de: 10.3.
    - P-13 (sin generar pipeline CI/CD; alternativa: generarlo, lo que añade alcance respecto del anteproyecto). Tareas: 10.13, 10.17. Antes de: 10.8.
    - P-14 (secuencia por acoplamiento con desempate por nombre; alternativa: ordenar por `migration_complexity`). Tareas: 4.2, 4.14, 4.15, 4.16. Antes de: 4.2.
    - _Requirements: 1.5, 1.6, 10, 11.4, 12, 13.1, 19.3, 22.17_
    - _Cláusula: OE3 (decisiones arquitectónicas con tradeoffs); FAS-3; "ni más, ni menos"_

  - [x] 1.2 (acción del usuario) Iniciar Docker Desktop y comprobar que el motor responde
    - Luis inicia Docker Desktop y ejecuta `docker ps` sin error. El CLI instalado (versión 29.1.3) no basta: el motor no estaba corriendo el 2026-12-03 ni el 2026-12-11.
    - El agente comprueba con `docker version --format "{{.Server.Version}}"` y `docker ps`. Si fallan, no intenta iniciar Docker: se detiene y pide la acción. Sin el motor, las pruebas con PostgreSQL_Prueba se omiten y MET-1 queda "no medido".
    - Se necesita desde la tarea 7.7 (pruebas de PostgreSQL del Skill 02) y de forma obligatoria en la puerta del Skill 02 (tarea 8).
    - _Requirements: 7.9, 20.9, 20.19_
    - _Cláusula: MET-1 (cobertura funcional); OE4_

  - [x] 1.3 (acción del usuario) Instalar SAM CLI y comprobar AWS CLI v2 y la cuenta activa
    - Luis instala SAM CLI con el instalador oficial de AWS para Windows y comprueba `sam --version`. Comprueba también `aws --version` (v2) y que `aws sts get-caller-identity` y la región activa muestran la cuenta 123677442970 y `us-east-1`. Son lecturas: no crean recursos.
    - Sin SAM CLI, `sam validate --lint` queda "no ejecutado" en las puertas de salida y MET-3 no puede medirse. Se instala ahora para que las puertas ya lo usen.
    - _Requirements: 15.2, 22.3, 22.5, 28.1_
    - _Cláusula: MET-3 (desplegabilidad con `sam deploy`); ALC-S (cuenta de AWS); ALC-T (AWS SAM)_

  - [x] 1.4 (acción del usuario) Aportar los datos del experimento preliminar
    - Luis entrega el prompt exacto, la versión de Kiro y la fecha del experimento que produjo `monolith/serverless_taller/` (el Baseline de Kiro sin Skills). Entrega también cualquier evidencia que conserve del experimento con Claude (18 %, 78 brechas). Si no existe, el informe lo declarará como dato del anteproyecto sin evidencia archivada.
    - El agente los escribe en `experiment/EXPERIMENT_DESIGN.md` en la tarea 2.8. Si Luis no los tiene a tiempo, la sección conserva el marcador `PENDIENTE (acción del usuario)` y la prueba de la tarea 2.8 solo lo exige en la puerta final.
    - _Requirements: 19.5, 19.6, 19.7_
    - _Cláusula: OE1 (caracterizar empíricamente las brechas); FAS-1_

  - [x] 1.5 (acción del usuario) Agendar las sesiones de Kiro y el día de MET-3
    - Luis reserva con anticipación seis sesiones en Kiro IDE: una por Skill (tareas 6, 9, 12, 15 y 18) y la sesión T3 (tarea 21.2). Cada una se hace el día en que se supera la puerta de su Skill.
    - Luis reserva un día de la semana 5 para MET-3 (tarea 27), antes del 2027-01-12, con tiempo para borrar toda la infraestructura el mismo día.
    - Confirma que la fecha de la Autorización_Despliegue (cuenta 123677442970, us-east-1, tope de 10 USD) sigue vigente; el agente la escribe en la tarea 25.1.
    - _Requirements: 22.1, 23.4, 25.4_
    - _Cláusula: FAS-3 (una sesión de prueba en Kiro por iteración); ALC-S; MET-3_

  - [x] 1.6 Medir la línea base de la suite y confirmar los documentos del spec en git
    - En PowerShell 5: `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue; python -m pip install -r requirements-dev.txt; python -m pytest -q`. Esperado: 379 pasan, 1 omitida, 5 `xfail` estrictos. Si el resultado difiere, informar a Luis antes de seguir.
    - Anotar el resultado para copiarlo al encabezado de `docs/ITERACION_SKILL_01.md` (tarea 4.1) y a `docs/TRAZABILIDAD.md` (tarea 28.2).
    - Confirmar los documentos del spec, que hoy están sin seguimiento: `git add .kiro/specs/skills-anteproyecto-compliance` y `git commit -m "docs(spec): requisitos, diseño y plan de cumplimiento del anteproyecto"`. Nunca usar `git add -A`.
    - _Requirements: 26.1, 26.2_
    - _Cláusula: OE3 (suite de pruebas como evidencia); sec. 6.1 (rigor técnico)_

- [ ] 2. Cimientos del repositorio
  - [ ] 2.1 Dependencias de desarrollo, marcadores de pytest y asignación de marcadores por Skill
    - `requirements-dev.txt`: añadir `jsonschema`, `SQLAlchemy==2.0.23`, `alembic`, `psycopg2-binary==2.9.9`, `Flask==2.3.3`, `Werkzeug==2.3.7`, `Flask-JWT-Extended==4.5.3` (mismas versiones que el monolito y el Baseline; D-17). Solo ahí: los scripts de los Skills no ganan dependencias (P5).
    - `pytest.ini`: registrar los marcadores `skill01` a `skill05`, `postgres`, `chain` y `evaluation`. Conservar `testpaths`, `pythonpath = skills` y `addopts`.
    - Crear `conftest.py` en la raíz: `pytest_collection_modifyitems` asigna `skillNN` según la ruta `skills/skill-0N-*`, de modo que `python -m pytest -m skill03` ejecute solo ese Skill sin editar cada prueba.
    - Verificar: `python -m pip install -r requirements-dev.txt`, `python -m pytest --collect-only -m skill01 -q` lista solo pruebas del Skill 01, y `python -m pytest -q` conserva 379 / 1 / 5.
    - _Requirements: 25.1, 26.1_
    - _Cláusula: OE3 (construir Skills por iteraciones, FAS-3); sec. 6.3 (herramientas)_

  - [ ] 2.2 Fixture de PostgreSQL_Prueba con imagen fijada y precondición de Docker
    - Crear `skills/_test_support/postgres.py` (C02.6, D-10): constante única `POSTGRES_IMAGE = "postgres:15.4"` (misma versión mayor que `EngineVersion: '15.4'` de la plantilla de Aurora); función que distingue tres estados con `docker ps`: CLI ausente, CLI presente con motor sin iniciar, motor en ejecución.
    - Fixture de sesión: crea un contenedor `postgres:15.4` desechable con contraseña generada y puerto aleatorio, espera `pg_isready`, lo elimina siempre al terminar. Si existe `POSTGRES_TEST_URL`, usa esa base (servicio de CI). Ofrece `create_database(nombre, template=None)` y `drop_database` para una base nueva por ejecución y por caso (D-19).
    - Política de omisión: sin PostgreSQL disponible, las pruebas marcadas `postgres` se omiten con un motivo que nombra la causa y la acción (por ejemplo "CLI de Docker instalado pero el motor no está iniciado: iniciar Docker Desktop y comprobar `docker ps`"). Con `CI_REQUIRE_POSTGRES=1`, la falta de PostgreSQL es un fallo, no una omisión.
    - `conftest.py` raíz: `pytest_terminal_summary` imprime cuántas pruebas `postgres` se omitieron y por qué (R7.9).
    - Crear `skills/_test_support/test_docker_precondition.py`: simula (PATH con un `docker` falso) CLI ausente, motor caído (`docker ps` falla con el mensaje `dockerDesktopLinuxEngine`) y motor listo; verifica los motivos y que `CI_REQUIRE_POSTGRES=1` convierte la omisión en fallo. Esta prueba no necesita Docker real.
    - _Requirements: 7.8, 7.9, 20.19_
    - _Cláusula: MET-1 (ejecución local contra base real); OE3 (calidad de la capa de persistencia)_

  - [ ] 2.3 Integración continua: servicio PostgreSQL, trabajo de Windows y coincidencia de imagen
    - Editar `.github/workflows/validate.yml`: servicio `postgres` con `image: postgres:15.4`, variable `POSTGRES_TEST_URL`, `CI_REQUIRE_POSTGRES: "1"` y `REQUIRE_SKILLS_REF: "1"` en el trabajo de Linux; conservar el paso "Versioned manifest is up to date" y la instalación de `requirements-dev.txt`.
    - Añadir un trabajo `windows-latest` que ejecuta `python -m pytest -q` sin servicio PostgreSQL e imprime el número de pruebas omitidas con su motivo (T3, R26.1).
    - Crear `skills/_test_support/test_ci_postgres_image_matches.py`: con PyYAML lee el flujo y comprueba que `services.postgres.image` es igual a `POSTGRES_IMAGE` y que la versión mayor coincide con el `EngineVersion` del `template-rds.yaml` que produce `generate_persistence.py` (ejecutado como subproceso, sin importarlo).
    - Verificar: la prueba pasa y `python -c "import yaml; yaml.safe_load(open('.github/workflows/validate.yml', encoding='utf-8'))"` no falla. La ejecución real en GitHub se confirma en la tarea 28.4 (acción del usuario).
    - _Requirements: 7.10, 26.1, 26.6_
    - _Cláusula: OE3; sec. 6.3 (evaluación reproducible)_

  - [ ] 2.4 Matriz_Brechas versionada, copia para el Skill 05 y prueba estructural
    - Leer `monolith/serverless_taller/GAP_ANALYSIS.md` (secs. 4 y 5) y crear `docs/MATRIZ_BRECHAS.json` con las 14 brechas: `id`, `title`, `layer` (persistencia, autenticacion, observabilidad, operacion u otra con `layer_justification`), `root_cause` (una de las cuatro de PLA), `severity`, `effort_person_days`, `owner_skill` (o `ninguno`), `max_status`, `closed_when`, `partial_when`, `verifying_tests`; más `anti_pattern_links` con la decisión P-7 (valor por defecto confirmado por Luis) y un campo que declare la diferencia entre 36,75 y el rango de 37 a 40 del anteproyecto.
    - Propuesta de `owner_skill` (ajustar contra `GAP_ANALYSIS.md`): GAP-01 y GAP-03 y GAP-08 skill-03; GAP-02 skill-04; GAP-04, GAP-05, GAP-06, GAP-07 y GAP-12 skill-02; GAP-09, GAP-10, GAP-11 y GAP-13 skill-05; GAP-14 ninguno. `max_status` y reglas: tabla "Reglas de brecha (GapTracker)" de `design.md`; GAP-03 y GAP-14 con tope `parcial`.
    - Copiar la matriz a `skills/skill-05-validator/templates/gap-matrix.json` (D-9, byte a byte).
    - Crear `skills/_test_support/test_gap_matrix.py` (parte estructural): 14 brechas, 3 críticas (GAP-02, GAP-05, GAP-07), suma de esfuerzo 36,75, una capa y una causa raíz por brecha en dominios cerrados, `max_status` parcial para GAP-03 y GAP-14, copia del Skill 05 idéntica. Las verificaciones de identificadores por Skill (R19.3) se añaden en 4.8 y 16.1.
    - _Requirements: 19.1, 19.2, 19.4, 16.7, 21.2_
    - _Cláusula: OE1 (clasificar gaps por capa, causa raíz y severidad); FAS-1 (Matriz de Brechas); PLA (cuatro causas raíz)_

  - [ ] 2.5 Rúbrica versionada de MET-2 y su prueba
    - Crear `experiment/rubric.json` con `version`, `person_day_hours: 8`, `source`, `status_factor` (`cerrada` 0,0; `parcial` 0,5; `sin_automatizar` 1,0), `threshold_reduction_percent: 60`, `baseline_total: 36.75`, `efforts` con los 14 valores de R21.1 (GAP-01 2; GAP-02 5; GAP-03 1; GAP-04 0,25; GAP-05 5; GAP-06 2; GAP-07 5; GAP-08 2; GAP-09 4; GAP-10 4; GAP-11 0,5; GAP-12 1; GAP-13 2; GAP-14 3) y la diferencia con el rango de 37 a 40.
    - Ampliar `skills/_test_support/test_gap_matrix.py`: los esfuerzos de la rúbrica son iguales a los de la matriz, la suma es 36,75, los factores y el umbral son los fijados.
    - _Requirements: 21.1, 21.4, 21.5, 21.8_
    - _Cláusula: MET-2 (esfuerzo residual con rúbrica de la Fase 1); FAS-1_

  - [ ] 2.6 Plantillas de registro de sesiones y formato del Registro_Iteración
    - Crear `docs/SESIONES_KIRO.md` con una fila por Skill (01 a 05) y las columnas: fecha, versión de Kiro, prompt, activación (automática o `/<skill>`), archivos producidos, transcripción o captura. Las celdas llevan `PENDIENTE (acción del usuario)`.
    - Crear `experiment/treatment-3/SESSION_RECORD.md` con: versión de Kiro, fecha, prompt, Skills activados en `.kiro/skills/` de la copia limpia, lista de archivos producidos.
    - Crear `skills/_test_support/test_kiro_sessions_record.py`: siempre verifica la estructura (una fila por Skill, campos presentes). Con `REQUIRE_USER_EVIDENCE=1` exige además que ninguna celda conserve `PENDIENTE`. Así la suite normal no se rompe y la puerta final sí exige la evidencia.
    - Definir el formato del Registro_Iteración: tabla con columnas `Defecto o brecha | Corrección | Prueba (falla antes, pasa después) | Cláusula o requisito` y un encabezado "Decisiones aplicadas". Crear `skills/_test_support/test_iteration_records.py`, que valida ese formato en cada `docs/ITERACION_SKILL_0N.md` existente y exige que la última columna cite un `R<n>` o una cláusula del anteproyecto.
    - _Requirements: 23.4, 25.3, 25.4, 25.6_
    - _Cláusula: FAS-3 (sesión de prueba en Kiro por iteración); OE2; ETI (trazabilidad de cambios)_

  - [ ] 2.7 Política de salida transversal: ayudantes de prueba, lista de IAM y advertencias canónicas
    - Crear `skills/_test_support/policy.py` (T5): detectar `Transform: AWS::Serverless-2016-10-31`; listar los `Resource: '*'` de IAM que no estén en la lista versionada; detectar identificadores de cuenta de 12 dígitos o regiones fijas fuera de descripciones; detectar la advertencia de revisión profesional y la nota de dependencia de servicios propietarios.
    - Crear `skills/_test_support/iam_no_resource_level.json` con las acciones sin permisos a nivel de recurso que se aceptan (por ejemplo `ec2:CreateNetworkInterface`, `xray:PutTraceSegments`, `cloudwatch:PutMetricData`), cada una con su justificación.
    - Fijar los dos textos canónicos en español, con una frase de reconocimiento estable cada uno: "ADVERTENCIA DE REVISIÓN PROFESIONAL" (revisar IAM, CORS, costos y autenticación antes de usar en producción) y "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS" (la infraestructura usa servicios propietarios de AWS; migrar de proveedor exige rediseñar). Definir en `policy.py` la lista explícita de archivos de datos puros exentos (eventos de ejemplo y `env.json`); los reportes JSON llevan la advertencia en un campo `_warning`.
    - Los generadores de los Skills copiarán el bloque entre marcadores `# BEGIN common:professional-review` y `# END common:professional-review` (D-2, D-18) en las tareas 7.15, 10.19, 13.12 y 16.21.
    - _Requirements: 28.1, 28.2, 28.3, 28.4, 28.5_
    - _Cláusula: ETI (mínimo privilegio, advertencia de revisión profesional, vendor lock-in); ALC-T (AWS SAM)_

  - [ ] 2.8 Reglas de medición congeladas y datos del experimento preliminar en EXPERIMENT_DESIGN.md
    - Editar `experiment/EXPERIMENT_DESIGN.md` sin borrar su contenido previo; añadir estas secciones con estos encabezados exactos:
    - `## Experimento preliminar y Baseline`: (1) Kiro (R19.5): el prompt exacto que Luis aportó en la tarea 1.4, la fecha 2026-04-16, la ruta `monolith/serverless_taller/` y la versión de Kiro escrita como "versión disponible en abril de 2026; número de versión no registrado (`session.json` no lo guarda)", sin inventar un número. (2) Claude (R19.6): las cifras del anteproyecto tal como están (aproximadamente 18 %, 4 de 29 y 78 gaps) con su procedencia: el Informe_Claude fechado 2026-04-16, conservado fuera del repositorio, generado con el modelo Claude Sonnet 4.6 (dato declarado por Luis, sin confirmación en archivo: el informe solo dice "Claude (Anthropic)"); el informe registra cobertura de 13,8 % (4 de 29 endpoints con código), "aproximadamente 15-20 % de lo necesario para un despliegue funcional", "78 gaps documentados" en su resumen y un inventario detallado de 18 brechas (un informe en Markdown de la misma fecha, aportado por Luis, enumera 22; la Tabla_Equivalencias cubre solo las 18 de la versión en Word). Ninguna cifra del anteproyecto se modifica: la sección solo documenta su procedencia. (3) Enlace a la Tabla_Equivalencias (`experiment/claude_gap_equivalences.json`, tarea 2.11). (4) Decisión de no re-ejecutar T1 ni T2 y su motivo (S-6), con la aclaración de que la fila `T1: Claude Baseline` de la tabla de tratamientos ("Claude 3.5 Sonnet sin contexto especializado", con API y prompt manual) describe un T1 formal que no se ejecutó, y de que el experimento preliminar con Claude fue otro: una sesión de chat con Claude Sonnet 4.6 (R19.15). (5) El repositorio solo conserva la documentación de los Skills y lo necesario para evaluarlos: no incluye `Prueba-monolito/`, la exportación de la sesión de Kiro, el historial reconstruido ni el PDF del chat (P-16). (6) El 62 % es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una proporción de endpoints; Baseline de 36,75 días-persona frente al rango de 37 a 40.
    - `## Regla de medición de MET-1 fijada antes de medir`: dos tratamientos (Baseline, T3), dos Entornos (Entorno_Entregado y Entorno_Común), dos Variantes (`as_delivered`, `with_declared_corrections`), ocho cifras publicadas juntas; cifra principal = T3 en Entorno_Entregado con `with_declared_corrections`; cifra comparable = Baseline en su Entorno_Entregado con la misma Variante; control = Entorno_Común y `as_delivered`; umbral 25 de 29 solo sobre la principal; Baseline entregado = base sin tablas ni datos; mismas imagen, hash del monolito y casos; sin ajuste de esquema ni de handler más allá de `handler-corrections.json`.
    - `## Reglas de medición fijadas antes de medir T3 (MET-2)`: ruta y hash de `experiment/rubric.json`, factores 0 / 0,5 / 1, Cifra_Principal y Cotas, umbral de 14,7 días-persona, regla de D-8 (una brecha `cerrada` exige prueba verde y no depender de código reutilizado del Baseline), tope `parcial` de GAP-03 y GAP-14.
    - `## Regla de medición de MET-3 fijada antes de medir`: unidad (recurso lógico tras la transformación SAM), recurso no creado = no desplegado, primer intento en una sola pasada sin editar, causas externas anotadas aparte con sensibilidad, denominador y exclusión de plantillas que exigen imagen, tope de 10 USD compartido por T3 y el intento sobre el Baseline, limpieza el mismo día, y el procedimiento del Baseline (P-11 resuelta con modificación, R22.17 a R22.21): empaquetar una copia de `monolith/serverless_taller/` con `serverless package` (o equivalente) sin modificar sus archivos, desplegar con `sam deploy` con el mismo protocolo que T3, tiempo acotado de 4 horas de trabajo, `no aplicable` con motivo exacto y evidencia si no es factible (nunca 0 %), umbral de 80 % aplicado solo a T3 y por qué el Baseline produce `serverless.yml` y no una Plantilla_SAM. MET-3 se mide con `sam deploy` real: cfn-lint y `sam validate` no lo sustituyen.
    - `## Métricas complementarias y pruebas inferenciales`: tiempo, intervenciones manuales, anti-patrones y páginas de documentación son complementarias y no criterio de cumplimiento; ANOVA, Wilcoxon y d de Cohen no aplican con una ejecución por tratamiento.
    - Crear `experiment/results/handler-corrections.json` (`version`, `target` = `monolith/serverless_taller/shared/db.py`, `description`, diff, `diff_sha256`) con la corrección mínima del bloque `finally` de `DBSession.__exit__` (la misma de `experiment/treatment-3/package_lambdas.py`, líneas 46 a 57), declarada antes de medir.
    - Crear `skills/_test_support/test_experiment_record.py`: los cinco encabezados existen; el diff de `handler-corrections.json` aplicado al original compila con `ast.parse` y su hash coincide; la sección preliminar contiene la fecha `2026-04-16`, la versión de Kiro tal como consta (la cadena "número de versión no registrado" y ningún número de versión atribuido a Kiro), `Claude Sonnet 4.6`, la procedencia de las cifras de Claude y la aclaración de la fila T1; la sección de MET-3 menciona `serverless package`, `no aplicable`, las 4 horas y el tope compartido de 10 USD; con `REQUIRE_USER_EVIDENCE=1`, los campos de la sección preliminar no conservan `PENDIENTE`.
    - _Requirements: 19.5, 19.6, 19.7, 19.15, 20.5, 20.10, 20.16, 20.17, 20.18, 21.9, 22.10, 22.17, 22.18, 22.19, 22.20, 22.21, 23.6_
    - _Cláusula: OE1 (FAS-1: formalizar el experimento preliminar); MET-1, MET-2, MET-3; riesgo de cumplimiento: las reglas se fijan antes de ver resultados_

  - [ ] 2.9 REPRODUCIR.md con las precondiciones de la evaluación
    - Crear `experiment/REPRODUCIR.md` con las precondiciones comunes: Python 3.11, `pip install -r requirements-dev.txt`, borrar `PYTHONIOENCODING` y `PYTHONUTF8` en PowerShell 5; iniciar Docker Desktop y comprobar `docker ps` sin error (R20.19, V10); instalar SAM CLI y comprobar `sam --version`, `aws --version` (v2) y la identidad de la cuenta (R22.3).
    - Dejar títulos vacíos para los comandos exactos de MET-1, MET-2 y MET-3; se completan en las tareas 22.10 (MET-1), 23.3 (MET-2) y 25.7 (MET-3).
    - Ampliar `skills/_test_support/test_docker_precondition.py`: `experiment/REPRODUCIR.md` contiene la precondición de iniciar Docker Desktop y comprobar `docker ps`.
    - _Requirements: 20.19, 22.3, 27.2_
    - _Cláusula: OE4 (evaluación reproducible); sec. 1.2 (resultados reproducibles)_

  - [ ] 2.10 Pruebas transversales parametrizadas por Skill y registro de Skills con puerta
    - Crear `skills/_test_support/skill_registry.py` con `GATED_SKILLS` (lista vacía) y, por Skill, una entrada con: carpeta, script de entrada, argumentos estándar (manifiesto de prueba versionado, monolito, salida en un directorio temporal), plantillas esperadas en `templates/` y carpeta de especificación en `.kiro/specs/`. Cada bloque de Skill añade su entrada en su tarea "Registrar el Skill" (rojo transversal) y esa entrada obliga a cumplir las pruebas de abajo antes de su puerta de salida.
    - Con `GATED_SKILLS` vacía, cada prueba se parametriza con un valor `None` que pasa sin comprobar nada (evita una omisión que cambie la línea base de 1 omitida).
    - `test_independence.py` (R25.2; P5): análisis AST, ningún script de `skills/skill-0N-*/scripts/` importa módulos de otro Skill. `test_determinism.py` (R27.1, **Property 38**): ejecutar el Skill dos veces con el mismo manifiesto y opciones; los archivos son idénticos salvo líneas que empiezan por `Fecha de generación:` (D-16). `test_docs_match_outputs.py` (R5.3, R29.1, R29.2, **Property 8**): el conjunto de rutas que declara `SKILL.md` es igual al creado, el `README.md` declara solo salidas reales y ambos declaran las restricciones de compatibilidad (solo Python con Flask y SQLAlchemy, solo AWS, sin refactorizar lógica de negocio, sin migrar datos de producción).
    - `test_generated_output_policy.py` (T5; R28.1 a R28.5; **Property 39** y la parte de IAM de la **Property 22**): sobre la salida de cada Skill registrado, `Transform` SAM en plantillas, parámetros de entorno/CIDR/orígenes sin cuentas ni regiones fijas, ARN concretos en IAM salvo `iam_no_resource_level.json`, advertencia de revisión en cada plantilla, guía y reporte, nota de dependencia en cada guía. `test_reference_templates.py` (R24.3): cada Skill que genera IaC tiene una Plantilla_Referencia por tipo de artefacto en `templates/` y pasa cfn-lint (usar `skills/_test_support/cfn.py`).
    - `test_no_network_no_aws.py` (R29.4, **Property 15**): cada Skill genera con `socket.socket` sustituido por una función que falla y con un ejecutable `aws` falso en el `PATH` que registra cualquier llamada y falla; la generación termina bien y sin llamadas. `test_spec_per_skill.py` (R24.4, R24.5): existen `.kiro/specs/<skill>/requirements.md` y `design.md`, y el `design.md` tiene la sección "Relación con Kiro" con steering, hooks y Powers. `test_no_stale_xfail.py` (R25.5): ningún `xfail` en las pruebas de los Skills registrados.
    - Verificar: `python -m pytest skills/_test_support -q` pasa con la lista vacía y la suite conserva 379 / 1 / 5.
    - _Requirements: 5.3, 24.3, 24.4, 24.5, 25.2, 25.5, 27.1, 28, 29.1, 29.2, 29.4_
    - _Cláusula: OE2 (alcance, plantillas de referencia y alineación con steering, hooks y Powers); ALC-X (sin ejecutar, sin refactorizar); ETI; FAS-3 (iteración independiente por Skill)_

  - [ ] 2.11 Tabla de equivalencias de las 18 brechas de Claude con la Matriz_Brechas y su prueba estructural
    - Depende de la tarea 2.4: la Capa y la causa raíz de las filas con equivalencia se copian de `docs/MATRIZ_BRECHAS.json`.
    - Crear `experiment/claude_gap_equivalences.json` con el formato y las 18 filas propuestas en la sección "Tabla de equivalencias" de `design.md` (D-20): identificadores `CL-01` a `CL-18`; `claude_severity`, `description` y `claude_effort_hours` tal como los da el Informe_Claude; `maps_to` (una de `GAP-01` a `GAP-14` o `sin_equivalente`); `layer`; `root_cause`; `justification`; y `revision` igual a "propuesta del agente, pendiente de revisión del investigador" en las 18 filas. Para las filas con equivalencia, copiar `layer` y `root_cause` de la brecha de destino; para las `sin_equivalente`, usar los dominios cerrados de la matriz y `layer_justification` cuando `layer` sea `otra`. No añadir ninguna cifra: el esfuerzo queda en horas, sin sumar y sin compararlo con los días-persona de la Rúbrica, y no hay campo `total`.
    - Crear `experiment/scripts/render_claude_equivalences.py` (solo biblioteca estándar), que genera `experiment/claude_gap_equivalences.md` desde el JSON (UTF-8 sin BOM, CRLF): encabezado con la procedencia (Informe_Claude fechado 2026-04-16, conservado fuera del repositorio; modelo Claude Sonnet 4.6 declarado por el usuario; inventario de 18 brechas de la versión en Word; nota de la numeración; nota del esfuerzo en horas), la tabla con las 18 filas y la marca de revisión. Versionar el JSON y la vista.
    - Crear `skills/_test_support/test_claude_gap_equivalences.py` (R19.14, prueba de ejemplo requerida): (a) los 18 identificadores `CL-01` a `CL-18` aparecen exactamente una vez; (b) todo `maps_to` distinto de `sin_equivalente` existe en `docs/MATRIZ_BRECHAS.json`; (c) cada fila tiene `justification` no vacía y `revision` igual al texto fijado; (d) `layer` y `root_cause` de las filas con equivalencia son los de su destino, y los de las `sin_equivalente` están en los dominios cerrados, con `layer_justification` cuando `layer` es `otra`; (e) `claude_severity` está en `critica`, `alta`, `media` o `baja`, `claude_effort_hours` es texto, ninguna fila tiene campos en días-persona y el archivo no contiene `total` ni suma de horas; (f) `experiment/claude_gap_equivalences.md` es igual al render del JSON.
    - Verificar: `python -m pytest skills/_test_support/test_claude_gap_equivalences.py skills/_test_support/test_gap_matrix.py -q`. Avisar a Luis de que las asignaciones son propuesta del agente y que debe revisarlas, en especial CL-03, CL-12, CL-14 y CL-18, las de coincidencia más matizada, y la clasificación de CL-02 y CL-10 (código de negocio frente a la causa de ausencia de código de infraestructura).
    - _Requirements: 19.8, 19.9, 19.10, 19.11, 19.12, 19.13, 19.14_
    - _Cláusula: OE1 (sec. 2.2: experimentos con Claude y con Kiro, clasificados por capa, causa raíz y severidad); FAS-1 (sec. 6.4); PLA (sec. 1.1); "ni más, ni menos": la Matriz_Brechas conserva sus 14 brechas y ninguna cifra del anteproyecto cambia_

- [ ] 3. Checkpoint - Cimientos listos y reglas de medición congeladas
  - Verificar desde la raíz del repositorio: `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue; python -m pytest -q`. Esperado: sin fallos; las pruebas nuevas pasan; 5 `xfail` estrictos; las pruebas de PostgreSQL se omiten solo con motivo explícito si Docker no está iniciado.
  - Commit A de cimientos, con rutas explícitas y sin `experiment/EXPERIMENT_DESIGN.md`, `experiment/rubric.json` ni `experiment/results/handler-corrections.json`: `git commit -m "chore(cimientos): fixture PostgreSQL, CI, matriz de brechas, plantillas de registro y politica de salida"`.
  - Commit B dedicado a las reglas, con exactamente `experiment/EXPERIMENT_DESIGN.md`, `experiment/rubric.json` y `experiment/results/handler-corrections.json`: `git commit -m "chore(experiment): fijar reglas de medicion MET-1, MET-2 y MET-3 antes de medir"`. Anotar su hash (`git log -1 --format=%H`) en la respuesta: lo leen las tareas 22.3 y 22.8 (R20.18) y la tarea 23.1 (R21.9). Después de este commit las secciones de reglas no se editan; un cambio exigiría un commit nuevo anterior a cualquier medición de T3 y debe avisarse a Luis.
  - (acción del usuario, recomendada) `git push` y comprobar que CI queda verde con el servicio PostgreSQL. Si falla, corregir antes del Skill 01.
  - Preguntar a Luis si hay dudas antes de empezar el Skill 01.
  - _Requirements: 7.10, 19, 20.18, 21.9, 25.1, 26.1_
  - _Cláusula: OE1, OE4; MET-1 y MET-2 (reglas fijadas antes de medir)_
- [ ] 4. Skill 01 - Analizador de monolito (OE3-2, OE3-4, RES-1, ETI-1; R1 a R4)
  - [ ] 4.1 Crear el Registro_Iteración del Skill 01
    - Crear `docs/ITERACION_SKILL_01.md` con el formato de la tarea 2.6: encabezado "Decisiones aplicadas" (P-14 y P-7: valor por defecto confirmado por Luis), línea base de la suite de la tarea 1.6 y la tabla `Defecto o brecha | Corrección | Prueba (falla antes, pasa después) | Cláusula o requisito`.
    - Cada defecto de las tareas siguientes se agrega como fila en cuanto se detecta. Defectos esperados: ausencia de `recommended_pattern`, de `compute_target_rule`, de esquema del manifiesto, orden de la secuencia dependiente del descubrimiento (H-11), mensaje sin la restricción de alcance y GAP-06 de `AP-session-flask` (H-9).
    - _Requirements: 25.3, 25.6_
    - _Cláusula: FAS-3 (iteración con prueba por Skill); OE3_

  - [ ] 4.2 (rojo) Contrato del manifiesto: esquema, conteos de referencia, BOM, ida y vuelta y desempate
    - Crear `skills/_test_support/generators.py` con `manifests()` (manifiestos sintéticos que respetan el esquema: módulos, endpoints, anti-patrones, complejidades y destinos aleatorios) y `monolith_trees()` (árboles Python sintéticos). Los demás bloques añaden sus generadores en este mismo archivo.
    - Crear `skills/skill-01-analyzer/scripts/tests/test_s01_manifest_contract.py`: el manifiesto del Monolito_Referencia valida contra `templates/migration-manifest.schema.json` (R1.2); tiene 29 endpoints en 5 módulos y los conteos de `anti_pattern_summary` de `docs/CORRECCIONES_POST_VALIDACION.md` (token-blacklist 5, cross-blueprint 12, session-flask 2, order-num-ts 2, local-filesystem 1, strftime-sqlite 1, in-memory-singleton 2) (R1.1); dos módulos con la misma puntuación se ordenan por nombre y dos ejecuciones dan la misma `migration_sequence` (R1.5, con un monolito de prueba con empate).
    - Ampliar `skills/_test_support/test_manifest_bom.py` con **Property 1: Ida y vuelta del manifiesto**: para todo manifiesto de `manifests()`, con y sin BOM UTF-8, valida contra el esquema, los cargadores de los Skills 02 a 05 lo cargan sin error (ejecutados como subproceso sobre cada script, sin importarlos) y serializar y recargar da un objeto equivalente.
    - Rojo esperado: falla porque el esquema no existe. Registrar la salida en `docs/ITERACION_SKILL_01.md`.
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 26.4_
    - _Cláusula: OE3 (análisis estático y manifiesto de migración); RES (Skill 1: manifiesto de migración); ALC-S (monolito de referencia fijado)_

  - [ ]* 4.3 Prueba de propiedad: determinismo del manifiesto y de su orden de migración
    - **Property 2: Determinismo del manifiesto y de su orden de migración**
    - En `test_s01_manifest_contract.py`, con `monolith_trees()` generados en un directorio temporal: ejecutar dos veces el Analizador (subproceso) y comparar el manifiesto sin `metadata`, incluida `migration_sequence`.
    - **Validates: Requirements 1.5**
    - _Cláusula: OE3 (reproducibilidad del análisis)_

  - [ ] 4.4 (rojo) Patrón de diseño recomendado por endpoint
    - Crear `skills/skill-01-analyzer/scripts/tests/test_s01_recommended_pattern.py`:
    - **Property 5: El patrón recomendado es una función pura y monótona de la complejidad**: con manifiestos de `manifests()` y la tabla `low` a `capas_simples`; `medium`, `high` y `very_high` a `hexagonal`, comprobar determinismo (misma complejidad, mismo patrón), monotonía (si A es `hexagonal` y la complejidad de B es mayor o igual, B es `hexagonal`) y partición (la suma de `pattern_summary` por módulo y global es igual a los endpoints). Un valor de complejidad desconocido lanza `ValueError`.
    - Regresión del Monolito_Referencia: 6 `capas_simples` y 23 `hexagonal` (R3.6) y la presencia de `recommended_pattern` en cada endpoint (R3.1).
    - Prueba de contenido (R3.7): el `SKILL.md` instruye al agente a presentar la tabla de patrón de diseño por módulo.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 26.4_
    - _Cláusula: OE3 (recomendación de servicio objetivo y patrón de diseño); ALC-T (recomendación de patrón arquitectónico); MAR sec. 4.1 (capas simples frente a puertos y adaptadores)_

  - [ ] 4.5 (rojo) Destino de cómputo con evidencia para Lambda, Fargate y App Runner
    - Crear los monolitos de prueba de solo lectura bajo `skills/skill-01-analyzer/scripts/tests/fixtures/monoliths/`: `fargate_loop/` (endpoint con bucle sin paginar sobre una consulta completa), `app_runner_readonly/` (módulo solo con GET públicos sin efectos secundarios) y `mixed_three_targets/` (los tres destinos). Nunca se ejecutan.
    - Crear `test_s01_compute_target_fixtures.py`: `fargate_loop` asigna `fargate` (R2.2); `app_runner_readonly` asigna `app_runner` a todos los endpoints del módulo (R2.3); `mixed_three_targets` cumple `lambda + fargate + app_runner + requires_transformation = total_endpoints` en `summary` (R2.5); el Monolito_Referencia asigna `lambda` a los 29 endpoints y `requires_architectural_transformation = true` solo a `transacciones.subir_adjunto` (R2.6).
    - **Property 3: Dominio de `compute_target` y partición del resumen**: para todo monolito sintético de `monolith_trees()`, `compute_target` es exactamente uno de {`lambda`, `fargate`, `app_runner`} y el invariante de partición se cumple.
    - _Requirements: 2.1, 2.2, 2.3, 2.5, 2.6, 26.4_
    - _Cláusula: OE3 (servicio objetivo por endpoint); ALC-T (Lambda, Fargate o App Runner); RES (Skill 1); MAR sec. 4.1 (criterios de elección del servicio)_

  - [ ]* 4.6 Prueba de propiedad: todo destino distinto de Lambda por defecto queda explicado
    - **Property 4: Todo destino distinto de Lambda por defecto queda explicado**
    - En `test_s01_compute_target_fixtures.py`, con monolitos sintéticos: todo endpoint con `compute_target` distinto de `lambda` por omisión trae `compute_target_rule` no vacío y distinto de `default`. El ejemplo requerido de R2.4 es la comprobación de `fargate_loop` y `app_runner_readonly` de la tarea 4.5 (agregarla allí).
    - **Validates: Requirements 2.4**
    - _Cláusula: MAR sec. 4.1 (criterios de elección del servicio)_

  - [ ] 4.7 (rojo) Privacidad del análisis y restricción de alcance
    - Crear `skills/skill-01-analyzer/scripts/tests/fixtures/monoliths/sentinel_import/` (módulos que escribirían un archivo centinela al importarse; nunca se ejecutan) y `test_s01_privacy.py`:
    - **Property 6 (parte del Analizador): El análisis es de solo lectura y no toca la red**: con `socket.socket` sustituido por una función que falla, el análisis termina bien (R4.1); con `sentinel_import` no aparece el archivo centinela (R4.2); el hash del árbol del monolito es el mismo antes y después salvo el manifiesto de salida (R4.3).
    - Un directorio sin ningún endpoint Flask termina con código 2 y una advertencia que nombra "solo monolitos Python con Flask y SQLAlchemy" (R4.4).
    - _Requirements: 4.1, 4.2, 4.3, 4.4_
    - _Cláusula: ETI (privacy by design: análisis estático local sin transmitir código); ALC-X (solo Python; sin refactorización automática)_

  - [ ] 4.8 (rojo) Limitaciones declaradas y sus pruebas
    - Crear `test_s01_limitations.py`: lee en `SKILL.md` la sección "Heurísticas y limitaciones conocidas", extrae las limitaciones `L1`, `L2`, ... y exige que cada una tenga al menos una prueba `test_limitation_L<n>_...` en el Skill. Escribir ahora las pruebas de las limitaciones previstas: L1, el bucle sin paginar solo se reconoce en `for x in <consulta>.all()`; L2, App Runner exige que todo el módulo sea GET público sin efectos secundarios.
    - _Requirements: 2.7_
    - _Cláusula: OE3 (heurísticas y limitaciones documentadas); ETI (restricciones de compatibilidad)_

  - [ ] 4.9 (rojo) Identificadores de brecha del Analizador contra la Matriz_Brechas
    - Ampliar `skills/_test_support/test_gap_matrix.py` (R19.3, parte del Skill 01): cada `GAP_IDS` de los siete detectores del Analizador es igual a `anti_pattern_links` de `docs/MATRIZ_BRECHAS.json`, y la descripción asociada no contradice a la matriz (hoy `AP-session-flask` usa GAP-06, que en la fuente es "VPC y cold start").
    - Rojo esperado: falla en `AP-session-flask`. Anotarlo en `docs/ITERACION_SKILL_01.md`. Con la decisión P-7 (valor por defecto confirmado por Luis), el enlace pasa a `[]`.
    - _Requirements: 19.3_
    - _Cláusula: OE1 (clasificación coherente de brechas por capa, causa raíz y severidad)_

  - [ ] 4.10 (rojo) Registrar el Skill 01 y capturar la salida roja
    - Añadir la entrada `skill-01-analyzer` a `skills/_test_support/skill_registry.py` y a `GATED_SKILLS`.
    - Ejecutar `python -m pytest -m skill01 -q` y `python -m pytest skills/_test_support -q -k "skill-01"` y copiar la salida roja resumida (pruebas que fallan y motivo) a `docs/ITERACION_SKILL_01.md`. Las pruebas existentes del Skill 01 deben seguir en verde.
    - _Requirements: 25.1, 25.3, 24.3, 24.4, 24.5_
    - _Cláusula: FAS-3; OE2_

  - [ ] 4.11 Esquema JSON del manifiesto y manifiesto de ejemplo (C01.1)
    - Crear `skills/skill-01-analyzer/templates/migration-manifest.schema.json` con `additionalProperties: false` en `metadata`, `summary`, módulo y endpoint, y dominios cerrados para `compute_target`, `migration_complexity`, `recommended_pattern` y `compute_target_rule` (tabla "Contrato del manifiesto" y sección "Data Models" de `design.md`).
    - Crear `skills/skill-01-analyzer/templates/migration-manifest.example.json` (un módulo, dos endpoints) como Plantilla_Referencia. Borrar `templates/.gitkeep`.
    - Verificar: `python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_manifest_contract.py -q` avanza (las pruebas de campos nuevos siguen rojas hasta 4.12 y 4.13).
    - _Requirements: 1.2, 24.3_
    - _Cláusula: OE3; OE2 (plantillas de referencia); ALC-T (SKILL.md, scripts, plantillas)_

  - [ ] 4.12 `PatternRecommender` y campos nuevos del manifiesto (C01.2, C01.4)
    - En `skills/skill-01-analyzer/scripts/analyze_monolith.py`: crear `PatternRecommender` con `PATTERN_BY_COMPLEXITY = {low: capas_simples, medium: hexagonal, high: hexagonal, very_high: hexagonal}` y `recommend()` (`ValueError` con un valor desconocido). Solo biblioteca estándar.
    - `ManifestBuilder._build_modules`: cada endpoint recibe `recommended_pattern` y cada módulo `pattern_summary`. `_build_summary`: `pattern_summary` global. `_validate_invariants`: I-3 (suma global igual a `total_endpoints`) e I-4 (suma por módulo igual a `len(endpoints)`); conservar I-1 e I-2.
    - Subir `ANALYZER_VERSION` y `SKILL_VERSION` a `1.1.0`.
    - Verificar: `python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_recommended_pattern.py -q` en verde.
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5_
    - _Cláusula: OE3 (patrón de diseño por endpoint); ALC-T; MAR sec. 4.1_

  - [ ] 4.13 `ComputeTargetClassifier.classify_with_rule` y regla por endpoint (C01.3)
    - Añadir `classify_with_rule(...)` que devuelve `(compute_target, requires_transformation, rule)` con `rule` en `unbounded-loop`, `temp-filesystem-state`, `readonly-public-module` o `default`; `classify(...)` conserva su firma y delega. Añadir `_has_side_effects(func_node)` (llamadas a `commit`, `add`, `delete`, `flush`, `merge` y escrituras de caché) a la regla de App Runner.
    - `ManifestBuilder._build_modules` escribe `compute_target_rule` en cada endpoint.
    - Verificar: `python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_compute_target_fixtures.py skills/skill-01-analyzer/scripts/tests/test_s01_limitations.py -q` en verde (esta última puede quedar roja hasta 4.16).
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
    - _Cláusula: OE3 (servicio objetivo por endpoint); ALC-T; RES (Skill 1); MAR sec. 4.1_

  - [ ] 4.14 Desempate de la secuencia, advertencia de alcance y enlaces de brecha (C01.4, C01.5)
    - `ManifestBuilder._build_migration_sequence`: clave de orden `(x[1], x[0])` (puntuación y nombre del módulo) para que no dependa del orden de descubrimiento (H-11); el criterio de acoplamiento es el que Luis confirmó en P-14.
    - `_run_analysis`: sin blueprints o sin endpoints, el mensaje de error y `metadata.warnings` nombran la restricción "solo monolitos Python con Flask y SQLAlchemy"; el código de salida 2 se conserva. El resumen final imprime la tabla de patrón por módulo (Módulo | `capas_simples` | `hexagonal`).
    - `SessionDetector.GAP_IDS`: aplicar el enlace de `docs/MATRIZ_BRECHAS.json` según P-7 (confirmado: `[]`).
    - Verificar: `python -m pytest -m skill01 -q` completo en verde, salvo las pruebas de `SKILL.md` pendientes de 4.16.
    - _Requirements: 1.5, 3.7, 4.4, 19.3_
    - _Cláusula: OE3; ETI (documentar restricciones de compatibilidad); FAS-3 (orden de menor a mayor complejidad)_

  - [ ] 4.15 Regenerar el manifiesto versionado del Monolito_Referencia
    - Ejecutar `python skills/skill-01-analyzer/scripts/analyze_monolith.py --path monolith --output monolith/migration-manifest.json`. Comprobar con un diff que solo cambian los campos nuevos (`compute_target_rule`, `recommended_pattern`, `pattern_summary`) y, solo si el desempate por nombre (P-14 confirmada) altera el orden descubierto, el orden de la secuencia.
    - Comprobar el paso de CI "Versioned manifest is up to date" ejecutando localmente el mismo script de Python del flujo con rutas de Windows (`$env:TEMP`).
    - Debe quedar en el mismo commit que los cambios del Analizador. Hash esperado de 6 `capas_simples` y 23 `hexagonal`.
    - _Requirements: 1.1, 3.6, 26.6_
    - _Cláusula: ALC-S (monolito de referencia construido de antemano); OE3_

  - [ ] 4.16 `SKILL.md`, README y documentación del Skill 01
    - `skills/skill-01-analyzer/SKILL.md`: conservar frontmatter (`name: skill-01-analyzer`, `description` con "Úsalo cuando", `metadata` solo texto) y las secciones actuales. Añadir: (1) en el Paso 4, el punto "Patrón de diseño recomendado por módulo" con la tabla; (2) "Criterio de la secuencia de migración" (acoplamiento ascendente, desempate por nombre y su relación con "de menor a mayor complejidad" de FAS-3; P-14); (3) "Heurísticas y limitaciones conocidas" con `L1`, `L2`, ...; (4) "Restricciones de compatibilidad" (solo Python con Flask y SQLAlchemy, solo AWS, sin refactorizar lógica de negocio, sin migrar datos de producción). Declarar los scripts que invoca y las plantillas de `templates/`. Comandos con `<SKILL_DIR>`.
    - Actualizar `README.md` y `API_DOCUMENTATION.md` del Skill con los campos nuevos. Todo en CRLF y UTF-8 sin BOM.
    - Verificar: `python -m pytest skills/_test_support/test_skill_format.py skills/skill-01-analyzer -q` en verde.
    - _Requirements: 1.6, 2.7, 3.7, 4.4, 24.2, 29.2_
    - _Cláusula: OE2 (alcance, instrucciones de dominio, scripts y plantillas); ETI (restricciones de compatibilidad); RES_

  - [ ] 4.17 Especificación funcional del Skill 01 y relación con Kiro (OE2)
    - Completar `.kiro/specs/skill-01-analyzer/design.md` con la sección "Relación con Kiro" de la tabla T2 de `design.md` de este spec (steering: `skills-development.md`, `project-context.md`, `monolith-reference.md`; hooks: `validate-skill-md.json`, `python-script-lint.json`, `gap-coverage-check.json`; Powers: no se empaqueta y el motivo) y una sección "Cambios de la versión 1.1.0" con los campos nuevos. No reescribir el contenido existente. El hook `gap-coverage-check.json` pasa a leer también `docs/MATRIZ_BRECHAS.json` (se ajusta en la tarea 19.8).
    - Verificar con `validate_spec_format` sobre `.kiro/specs/skill-01-analyzer/design.md` y con `python -m pytest skills/_test_support -q -k "skill-01"`.
    - _Requirements: 24.4, 24.5_
    - _Cláusula: OE2 (especificación funcional por Skill; alineación con steering, hooks y Powers); FAS-2_

  - [ ] 4.18 Confirmar que no se debilitaron las pruebas existentes y completar el Registro_Iteración
    - `git diff -- skills/skill-01-analyzer/scripts/tests/test_blueprint_discoverer.py skills/skill-01-analyzer/scripts/tests/test_endpoint_extractor.py skills/skill-01-analyzer/scripts/tests/test_final_validation.py skills/skill-01-analyzer/scripts/tests/test_integration.py skills/skill-01-analyzer/scripts/tests/test_manifest_antipatterns.py skills/skill-01-analyzer/scripts/tests/test_properties.py`: solo se admiten cambios para campos nuevos o ids de brecha corregidos. Pegar el resultado resumido en `docs/ITERACION_SKILL_01.md`.
    - Completar las filas del Registro_Iteración con defecto, corrección, prueba y cláusula (cada fila cita un `R<n>` o una cláusula).
    - _Requirements: 1.7, 25.3, 25.6_
    - _Cláusula: OE3; FAS-3_

- [ ] 5. Checkpoint - Puerta de salida del Skill 01
  - Verificar en este orden, desde la raíz del repositorio, con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes:
  - `python -m pytest -m skill01 -q` (ejecución aislada del Skill 01: verde, sin depender de archivos generados por otro Skill).
  - `python -m pytest skills/_test_support -q -k "skill-01"` (independencia, determinismo, salida declarada, política de salida, especificación y plantillas de referencia, para el Skill 01).
  - `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q` (agentskills.io con `skills-ref`).
  - `python skills/skill-01-analyzer/scripts/analyze_monolith.py --path monolith --output $env:TEMP\fresh-manifest.json` y comparar con `monolith/migration-manifest.json` sin `metadata`, como hace CI.
  - `python -m pytest -q` (suite completa sin regresión: sin fallos y con 5 `xfail` estrictos; las pruebas nuevas se suman a las 379; la omitida y las de PostgreSQL se omiten solo con motivo explícito).
  - `docs/ITERACION_SKILL_01.md` completo; `validate_spec_format` sin errores en `.kiro/specs/skill-01-analyzer/`.
  - Commit con rutas explícitas (sin `git add -A`): `git add skills/skill-01-analyzer skills/_test_support monolith/migration-manifest.json docs/ITERACION_SKILL_01.md .kiro/specs/skill-01-analyzer; git commit -m "feat(skill-01): patron recomendado, regla de destino, esquema del manifiesto, privacidad y desempate"`.
  - No avanzar al Skill 02 hasta que esta puerta pase. La sesión de Kiro (tarea 6) no bloquea el paso al Skill siguiente, pero sí el cierre del trabajo.
  - Preguntar a Luis si hay dudas.
  - _Requirements: 1, 2, 3, 4, 24, 25.1, 25.3, 26.2_
  - _Cláusula: OE3 (Skill de análisis); OE2; FAS-3_

- [ ] 6. Sesión de prueba en Kiro del Skill 01 (acción del usuario)
  - [ ] 6.1 (acción del usuario) Ejecutar el Skill 01 en Kiro IDE y registrar la sesión
    - Luis copia `skills/skill-01-analyzer` a `.kiro/skills/` de un proyecto con el Monolito_Referencia, abre Kiro y pide: "Analiza el monolito Flask de `monolith/` con el Skill 01". Comprueba que el Skill se activa (automático o `/skill-01-analyzer`), que el manifiesto se genera, que presenta la tabla de patrón por módulo y la restricción de compatibilidad.
    - Registra en `docs/SESIONES_KIRO.md`, fila del Skill 01: fecha, versión de Kiro, prompt, activación, archivos producidos y captura o transcripción de la salida. El agente solo verifica que la fila esté completa (`REQUIRE_USER_EVIDENCE=1 python -m pytest skills/_test_support/test_kiro_sessions_record.py -q`) y no inventa el contenido.
    - Si el Skill no se activa o la salida es defectuosa, el hallazgo vuelve como defecto al Registro_Iteración del Skill 01.
    - _Requirements: 25.4_
    - _Cláusula: FAS-3 (cada iteración incluye una sesión de prueba con Kiro que verifica la activación y mejora el output); ALC-S (Kiro compatible con Agent Skills)_
- [ ] 7. Skill 02 - Migrador de persistencia (OG-2, RES-2, PLA-1, OE3-3 Aurora; R5 a R7)
  - [ ] 7.1 Crear el Registro_Iteración del Skill 02
    - Crear `docs/ITERACION_SKILL_02.md` con el formato de la tarea 2.6 y la línea base de la suite al cerrar el Skill 01.
    - Defectos esperados: `SKILL.md` declara `db-layer/`, `alembic/` y `config-ssm.yaml` pero el script solo escribe `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md` (H-3); plantillas sin `Transform` ni parámetros (H-7); `rds-db:connect` con `Resource: '*'` (H-7); ninguna prueba aplica cfn-lint a `template-rds.yaml`; los modelos solo se detectan por nombre (H-4); `strftime` se traduce sin mirar el formato (H-5).
    - _Requirements: 25.3, 25.6_
    - _Cláusula: FAS-3; OG (capa de persistencia)_

  - [ ] 7.2 (rojo) Plantillas de VPC, Aurora, RDS Proxy y SSM verificadas con cfn-lint
    - Crear `skills/skill-02-persistence/scripts/tests/test_s02_templates.py`, ejecutando el generador como subproceso sobre `monolith/migration-manifest.json` y `monolith` sin depender de la salida de otro Skill (R5.5): genera VPC (subredes públicas y privadas, grupos de seguridad), clúster Aurora Serverless v2, RDS Proxy y parámetros SSM (R5.1); cfn-lint con cero hallazgos de nivel Error en las tres plantillas (R5.2, con `skills/_test_support/cfn.py`); los parámetros SSM incluyen el punto de enlace del RDS Proxy, el nombre de la base y la referencia al secreto (R5.4); un secreto centinela colocado en el entorno (`DB_PASSWORD`, `JWT_SECRET_KEY`) no aparece en ningún archivo de salida (R5.4).
    - **Property 7: Las plantillas generadas son desplegables de verdad** (parte del Skill 02): para opciones `--db-name` y `--vpc-cidr` generadas con Hypothesis y los manifiestos de `manifests()`, cada plantilla declara `Transform: AWS::Serverless-2016-10-31`, cfn-lint no da errores y, si `sam` está instalado, `sam validate --lint` pasa.
    - Rojo esperado: falta `template-ssm.yaml` y `Transform`. Registrar la salida en `docs/ITERACION_SKILL_02.md`.
    - _Requirements: 5.1, 5.2, 5.4, 5.5, 28.1, 28.2_
    - _Cláusula: OG (capa de persistencia); OE3 (IaC de Aurora Serverless); ALC-T (Aurora Serverless v2, RDS Proxy, SSM, AWS SAM); PLA (la capa carecía de RDS, VPC, subredes, grupos de seguridad y RDS Proxy)_

  - [ ] 7.3 (rojo) Adaptación de modelos ORM sin Flask y compilación a PostgreSQL
    - Crear `test_s02_models.py`: las copias adaptadas de `db-layer/models` se importan en un proceso con `flask` y `flask_sqlalchemy` bloqueados (R6.2); `CreateTable` compilado con el dialecto PostgreSQL de SQLAlchemy sin servidor da tantas sentencias como modelos detectados, 5 para el Monolito_Referencia (R6.3, R6.5); las reglas de adaptación A1 a A6 de `design.md` con modelos sintéticos (incluidas A5 `server_default` de SQLite y A6 `db.session` en un método, que el Monolito_Referencia no activa); el hash de los archivos del monolito no cambia (R6.1, R6.4).
    - **Property 10: La adaptación de modelos preserva la forma y no depende de Flask**: con árboles de modelos de `monolith_trees()`, la importación con Flask bloqueado tiene éxito y el número de `CREATE TABLE` compilados es igual al de modelos detectados.
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
    - _Cláusula: RES (Skill 2: adapta los modelos ORM); OG (persistencia); ALC-X (sin refactorizar lógica de negocio)_

  - [ ]* 7.4 Prueba de propiedad: la detección de SQL no portable nunca modifica el monolito
    - **Property 11: La detección de SQL no portable nunca modifica el monolito**
    - En `test_s02_models.py`, con `monolith_trees()` que contienen `func.strftime` y otras funciones de SQLite: el informe trae archivo, línea, función y reemplazo, y los archivos del monolito conservan el mismo hash. El ejemplo requerido de R6.4 es la comprobación de hashes de la tarea 7.3.
    - **Validates: Requirements 6.4**
    - _Cláusula: ALC-X (sin refactorización automática)_

  - [ ] 7.5 (rojo) Entorno Alembic generado: orden por claves foráneas, `downgrade` y generación sin base
    - Crear `test_s02_alembic.py`: `alembic upgrade head --sql` sobre el entorno generado produce un `CREATE TABLE` por modelo en orden compatible con las claves foráneas (R7.1, R7.2); `downgrade` en modo `--sql` elimina en orden inverso (R7.3); un ciclo de claves foráneas termina con código 3 y un mensaje que nombra las tablas.
    - **Property 14 (parte `--sql`): La migración de esquema respeta las claves foráneas**: con grafos de dependencias sintéticos generados con Hypothesis, el orden de creación respeta las claves foráneas y el de `downgrade` es el inverso.
    - Generación sin `DATABASE_URL`, sin conexión y con `socket.socket` bloqueado, sin ejecutar Alembic contra ninguna base (R7.4).
    - _Requirements: 7.1, 7.2, 7.3, 7.4_
    - _Cláusula: PLA (la capa carecía de scripts de migración de esquema de SQLite a PostgreSQL); OG (persistencia); ALC-X (sin migración de datos en producción)_

  - [ ] 7.6 (rojo) Informe de portabilidad SQL: resolución de formatos de `strftime`
    - Crear `test_s02_portability_report.py`: para `app/blueprints/reportes/routes.py` línea 149, el informe lista exactamente un uso de `func.strftime` con `resolved: true` y los tres formatos `%Y-%m`, `%Y-%W` y `%Y-%m-%d`, y 5 modelos detectados (R6.5); `translate_format` devuelve `to_char(c, 'YYYY-MM')`, `to_char(c, 'YYYY-MM-DD')` y la expresión explícita de la semana de SQLite para `%W` sin usar `WW` ni `IW` (D-12); un formato no soportado devuelve `None` y queda `resolved: false` con revisión manual.
    - `test_sqlite_detection.py` (existente) se conserva sin cambios.
    - _Requirements: 6.4, 6.5_
    - _Cláusula: PLA (adaptación de funciones SQL no portables entre motores); OG (persistencia)_

  - [ ] 7.7 (rojo) PostgreSQL_Prueba: `upgrade`, `downgrade` y ciclo `upgrade`-`downgrade`-`upgrade`
    - Crear `skills/skill-02-persistence/scripts/tests/test_s02_postgres.py` (marcador `postgres`, fixture de la tarea 2.2, base nueva por prueba). `upgrade head` sobre una base vacía crea tantas tablas como modelos (5) y, consultando el catálogo de PostgreSQL, sus claves primarias y foráneas (columna, tabla y columna referenciadas) son iguales a las de los modelos adaptados (R7.6); `downgrade` después de `upgrade` no deja ninguna tabla de los modelos (R7.7).
    - **Property 14 (parte PostgreSQL): la migración es su propia inversa**: para toda secuencia `upgrade`, `downgrade`, `upgrade` el esquema resultante (descripción canónica del catálogo) es igual al del primer `upgrade`. Hypothesis con `max_examples` acotado (mínimo 20, documentado en la prueba).
    - Sin motor de Docker ni `POSTGRES_TEST_URL`, se omite con el motivo de R7.9.
    - _Requirements: 7.6, 7.7, 7.8, 7.9, 26.4_
    - _Cláusula: OG (persistencia); MET-1 (pruebas contra PostgreSQL real); PLA (scripts de migración de esquema)_

  - [ ] 7.8 (rojo) PostgreSQL_Prueba: ida y vuelta de filas por modelo
    - En `test_s02_postgres.py`: sobre la base creada con la revisión inicial de Alembic, para cada modelo adaptado, insertar al menos una fila con valores válidos para cada tipo de columna y respetando las claves foráneas, consultarla con el modelo adaptado y comprobar valores iguales (R6.6).
    - **Property 12: Ida y vuelta de filas en los modelos adaptados (requiere PostgreSQL_Prueba)**: filas generadas con Hypothesis (`max_examples` acotado, mínimo 20) para cada modelo. Los generadores de filas se añaden a `skills/_test_support/generators.py`.
    - _Requirements: 6.6, 6.8, 26.4_
    - _Cláusula: RES (Skill 2: adapta los modelos ORM); OG (persistencia); MET-1_

  - [ ] 7.9 (rojo) PostgreSQL_Prueba: equivalencia de `strftime` con SQLite, con fechas de enero
    - En `test_s02_postgres.py`: con filas de `OrdenTrabajo` y `fecha_completado` en `2023-01-01`, `2024-01-01`, `2024-01-07`, `2024-01-08`, `2024-12-31` y una de mitad de año, con totales `Numeric(10,2)`, ejecutar para cada uno de los tres formatos de `reportes/routes.py` (`%Y-%m`, `%Y-%W`, `%Y-%m-%d`) la expresión PostgreSQL del informe y la consulta con `func.strftime` sobre SQLite en memoria con las mismas filas, y comprobar mismos períodos, conteos y sumas (la suma de SQLite se redondea a centavos) (R6.7).
    - **Property 13: El reemplazo de `strftime` es equivalente a SQLite (requiere PostgreSQL_Prueba)**: fechas generadas, con límites de año.
    - Prueba de contraste: la sustitución ingenua `to_char(c, 'YYYY-WW')` no coincide con SQLite para esas fechas (demuestra que el conjunto de datos ejercita la diferencia).
    - _Requirements: 6.7, 6.8_
    - _Cláusula: PLA (funciones SQL no portables entre motores); OG (persistencia)_

  - [ ] 7.10 (rojo) Guía de despliegue: mínimo privilegio, Alembic y advertencias
    - Crear `test_s02_deployment_guide.py`: la guía no contiene `Resource: '*'` para `rds-db:connect` (usa `secretsmanager:GetSecretValue` sobre el ARN del secreto) (R28.3); documenta `alembic upgrade head` y `alembic downgrade -1` desde un equipo con acceso a la VPC (R7.5); documenta el procedimiento manual de datos como recomendación sin que el Skill mueva datos (ALC-X); contiene la advertencia de revisión profesional y la nota de servicios propietarios (R28.4, R28.5).
    - _Requirements: 7.5, 28.3, 28.4, 28.5_
    - _Cláusula: ETI (mínimo privilegio, advertencia de revisión profesional, vendor lock-in); ALC-X (sin migración de datos en producción)_

  - [ ] 7.11 (rojo) Registrar el Skill 02 y capturar la salida roja
    - Añadir `skill-02-persistence` a `skills/_test_support/skill_registry.py` y a `GATED_SKILLS` (salida esperada: las 12 rutas de `design.md`, sección "Skill 02", contrato).
    - Ejecutar `python -m pytest -m skill02 -q` y `python -m pytest skills/_test_support -q -k "skill-02"` y copiar la salida roja resumida a `docs/ITERACION_SKILL_02.md`. Si Docker no está iniciado, las pruebas `postgres` se omiten: iniciar Docker (tarea 1.2) y repetir antes de seguir.
    - _Requirements: 25.1, 25.3_
    - _Cláusula: FAS-3_

  - [ ] 7.12 Extractor y adaptador de modelos (C02.1, D-15)
    - Crear `skills/skill-02-persistence/scripts/model_adapter.py` (solo biblioteca estándar; se importa por la ruta del propio script, nunca de otro Skill): `ModelSpecExtractor` (AST: nombre de tabla, columnas con tipo, `nullable`, `primary_key`, `unique`, `index`, `server_default`, claves foráneas y relaciones; sin importar Flask ni SQLAlchemy) y `ModelAdapter` (reglas A1 a A6; copia sin cambios los métodos y los `default=` del lado Python; lo que no puede traducir queda listado en `adaptation_warnings` con archivo y línea).
    - `ModelAdapter.write_package`: escribe `db-layer/models/__init__.py`, `base.py` (`Base = declarative_base()`), un módulo por archivo de modelos y `db-layer/connection.py` (lee `DB_PROXY_ENDPOINT`, `DB_NAME` y `DB_SECRET_ARN`, resuelve credenciales con Secrets Manager, `pool_pre_ping`, sin valores secretos).
    - Verificar: `python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_models.py -q`.
    - _Requirements: 6.1, 6.2, 6.3, 7.1_
    - _Cláusula: RES (Skill 2); OE3 (análisis estático AST); ALC-X (sin refactorizar la lógica de negocio)_

  - [ ] 7.13 Informe de portabilidad SQL (C02.2, D-12)
    - Crear `scripts/sql_portability.py`: `SqlPortabilityReporter` (reutiliza la detección AST de `ModelAnalyzer._detect_sqlite_functions`), `StrftimeFormatResolver` (resuelve constantes o las asignaciones de constantes a ese nombre en la misma función; si no resuelve, `resolved: false`), `STRFTIME_TO_POSTGRES` y `translate_format(fmt, column)` (soporta `%Y %m %d %H %M %S %j %W %%`; `%W` con la expresión exacta de SQLite).
    - Escribir `sql-portability-report.json` con el formato de "Data Models" de `design.md`. El Skill recomienda y no reescribe el código del monolito (ALC-X).
    - Verificar: `python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_portability_report.py skills/skill-02-persistence/scripts/tests/test_sqlite_detection.py -q`.
    - _Requirements: 6.4, 6.5, 6.7_
    - _Cláusula: PLA (funciones SQL no portables); OG (persistencia); ALC-X_

  - [ ] 7.14 Entorno Alembic generado estáticamente (C02.3, D-15)
    - Crear `scripts/alembic_scaffold.py`: `AlembicScaffolder` escribe `alembic/alembic.ini`, `env.py` (lee `DATABASE_URL`; en modo `--sql` usa `postgresql://` sin conectar), `script.py.mako` y `versions/0001_initial.py`. `render_initial_revision` genera de forma estática `upgrade()` con un `op.create_table` por modelo (claves primarias, foráneas, únicas e índices, ordenadas topológicamente) y `downgrade()` con los `drop` en orden inverso; un ciclo detiene la generación con código 3. No usa `autogenerate`.
    - Verificar: `python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_alembic.py -q` y, con Docker iniciado, `python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_postgres.py -q -rs` sin omisiones.
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.6, 7.7_
    - _Cláusula: PLA (scripts de migración de esquema); OG (persistencia); ALC-X_

  - [ ] 7.15 Plantillas SAM, plantilla SSM, guía y salida de `generate_persistence.py` (C02.4)
    - Editar `scripts/generate_persistence.py`: `VPCTemplateGenerator` con `Transform` SAM, `VpcCidr` como parámetro y subredes con `!Cidr`; `RDSTemplateGenerator` con `Transform` SAM (conservar `EngineVersion: '15.4'`); nueva `SSMTemplateGenerator` que escribe `template-ssm.yaml` (`/${EnvironmentName}/db/proxy-endpoint`, `/db/name`, `/db/secret-arn`, `/db/port`, solo referencias, sin valores secretos).
    - `generate_deployment_guide`: reemplazar `rds-db:connect` con `Resource: '*'` por `secretsmanager:GetSecretValue` sobre el ARN del secreto; documentar el orden de despliegue, `alembic upgrade head` y `downgrade -1` desde un equipo con acceso a la VPC, y los procedimientos manuales; incluir el bloque común `# BEGIN common:professional-review` ... `# END common:professional-review` (D-2, D-18) con la advertencia y la nota de la tarea 2.7.
    - `main`: escribir `template-vpc.yaml`, `template-rds.yaml`, `template-ssm.yaml`, `DEPLOYMENT_GUIDE.md`, `sql-portability-report.json`, `db-layer/...` y `alembic/...`. No abre conexiones, no ejecuta Alembic, no lee `DATABASE_URL`. Códigos: 0 éxito, 1 manifiesto inexistente o inválido, 2 monolito inexistente, 3 ciclo de claves foráneas.
    - Verificar: `python -m pytest -m skill02 -q`.
    - _Requirements: 5.1, 5.3, 5.4, 7.4, 7.5, 28.1, 28.2, 28.3, 28.4, 28.5_
    - _Cláusula: OG (persistencia); OE3 (IaC de Aurora Serverless); ALC-T (SAM, SSM); ETI_

  - [ ] 7.16 Plantillas de referencia del Skill 02
    - Crear `skills/skill-02-persistence/templates/` con `template-vpc.reference.yaml`, `template-rds.reference.yaml` y `template-ssm.reference.yaml`: la salida del generador para el Monolito_Referencia con parámetros por defecto, generadas ejecutando el script (no a mano). Borrar `.gitkeep` de la raíz del Skill si no se usa.
    - Verificar: `python -m pytest skills/_test_support -q -k "skill-02 and reference"` (cfn-lint sobre cada plantilla de referencia).
    - _Requirements: 24.3_
    - _Cláusula: OE2 (plantillas de referencia por Skill); ALC-T_

  - [ ] 7.17 `SKILL.md` y README del Skill 02: salida declarada igual a salida creada
    - `skills/skill-02-persistence/SKILL.md`: la sección "Output generado" lista exactamente lo que el script crea (sin `config-ssm.yaml`); el Paso 3 presenta la tabla de funciones SQLite con la expresión PostgreSQL por formato; el Paso 4 explica `alembic upgrade head` y `alembic downgrade -1` desde un equipo con acceso a la VPC; sección "Limitaciones" (no se conecta a ninguna base, no migra datos, no genera Redis ni ElastiCache, no reescribe consultas; GAP-04 queda `parcial`); restricciones de compatibilidad; comando con `python <SKILL_DIR>/scripts/generate_persistence.py`. Actualizar `README.md` en CRLF.
    - Verificar: `python -m pytest skills/_test_support/test_skill_format.py skills/_test_support -q -k "skill-02"` (la prueba de salida declarada igual a creada, **Property 8**, incluida).
    - _Requirements: 5.3, 24.2, 29.1, 29.2_
    - _Cláusula: OE2; ETI (restricciones de compatibilidad); ALC-X_

  - [ ] 7.18 Especificación funcional del Skill 02 y relación con Kiro (OE2)
    - Crear `.kiro/specs/skill-02-persistence/` con `.config.kiro` (`specId` nuevo, `workflowType` `requirements-first`, `specType` `feature`), `requirements.md` (R5, R6 y R7 de este spec, en español, con las cláusulas citadas) y `design.md` (componentes C02.1 a C02.4, contrato de salida, reglas A1 a A6, D-12 y D-15, y la sección "Relación con Kiro": steering, hooks `validate-sam-templates.json` y `python-script-lint.json`, Powers no empaquetado).
    - Verificar con `validate_spec_format` en cada documento y `python -m pytest skills/_test_support -q -k "skill-02 and spec"`.
    - _Requirements: 24.4, 24.5_
    - _Cláusula: OE2 (especificación funcional por Skill); FAS-2_

  - [ ] 7.19 Cerrar el Registro_Iteración del Skill 02 y confirmar pruebas existentes
    - Completar las filas del Registro con defecto, corrección, prueba que falla antes y pasa después, y cláusula (cada fila cita un `R<n>`). Confirmar con `git diff` que `test_sqlite_detection.py` no se debilitó.
    - _Requirements: 25.3, 25.6_
    - _Cláusula: FAS-3_

- [ ] 8. Checkpoint - Puerta de salida del Skill 02
  - Requiere Docker Desktop iniciado: `docker ps` sin error (tarea 1.2). Una omisión de las pruebas `postgres` no cierra esta puerta (R7.9). Ejecutar con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` antes:
  - `python -m pytest -m skill02 -q` (aislado, verde, sin depender de otro Skill).
  - `python -m pytest -m "skill02 and postgres" -q -rs` con 0 omitidas (R6.6, R6.7, R7.6, R7.7 se ejecutan de verdad) y `python -m pytest skills/_test_support/test_ci_postgres_image_matches.py -q`.
  - `python -m pytest skills/_test_support -q -k "skill-02"` (independencia, determinismo, **Property 8** y **Property 15** con red bloqueada y `aws` falso, política de salida, plantillas de referencia, especificación).
  - Con SAM CLI: generar en un directorio temporal y ejecutar `sam validate --lint --region us-east-1 --template-file <cada plantilla>`; si no está instalado, queda "no ejecutado" en el Registro_Iteración (no cuenta como aprobado).
  - `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q`.
  - `python -m pytest -q` completo sin regresión (sin fallos; 5 `xfail` estrictos).
  - `docs/ITERACION_SKILL_02.md` completo; `validate_spec_format` sin errores en `.kiro/specs/skill-02-persistence/`.
  - Commit: `git add skills/skill-02-persistence skills/_test_support docs/ITERACION_SKILL_02.md .kiro/specs/skill-02-persistence requirements-dev.txt; git commit -m "feat(skill-02): modelos adaptados, Alembic, SSM, Transform SAM y pruebas contra PostgreSQL"`.
  - No avanzar al Skill 03 hasta superar esta puerta. Preguntar a Luis si hay dudas.
  - _Requirements: 5, 6, 7, 24, 25.1, 25.3, 26.2, 28, 29.1_
  - _Cláusula: OG (persistencia); RES-2; OE3; OE2; FAS-3_

- [ ] 9. Sesión de prueba en Kiro del Skill 02 (acción del usuario)
  - [ ] 9.1 (acción del usuario) Ejecutar el Skill 02 en Kiro IDE y registrar la sesión
    - Luis copia `skills/skill-01-analyzer` y `skills/skill-02-persistence` a `.kiro/skills/` de un proyecto con el Monolito_Referencia y pide: "Genera la infraestructura de persistencia con el Skill 02". Comprueba la activación, que se generan las plantillas, los modelos adaptados y el entorno Alembic, que se presenta la tabla de funciones SQLite y que la salida lista coincide con lo declarado.
    - Registra en `docs/SESIONES_KIRO.md`, fila del Skill 02, los seis campos. El agente solo verifica que la fila esté completa y no inventa su contenido. Los defectos hallados vuelven a `docs/ITERACION_SKILL_02.md`.
    - _Requirements: 25.4_
    - _Cláusula: FAS-3 (sesión de prueba en Kiro por iteración)_
- [ ] 10. Skill 03 - Orquestador de coexistencia Strangler Fig (OG-3, OG-5, OE3-3, MAR-1, RES-3; R8 a R12)
  - [ ] 10.1 Crear el Registro_Iteración del Skill 03
    - Crear `docs/ITERACION_SKILL_03.md` con el formato de la tarea 2.6, la línea base de la suite al cerrar el Skill 02 y "Decisiones aplicadas" (P-8, P-12, P-13: valor por defecto confirmado por Luis).
    - Defectos esperados: la plantilla del API solo realiza la fase 0 y las fases 1 a N existen solo como datos (H-2); el login queda detrás del authorizer (`xfail`); la política `Allow` de una sola ruta falla con la caché del authorizer (`xfail`); modo fail-open sin declarar (H-6); sin funciones Lambda por módulo ni `Tracing: Active` (V1); sin `Transform` en las plantillas (H-7).
    - _Requirements: 25.3, 25.6_
    - _Cláusula: FAS-3; OG (autenticación y coexistencia)_

  - [ ] 10.2 (rojo) Decisión del authorizer con tokens emitidos por Flask-JWT-Extended
    - Ampliar `skills/_test_support/generators.py` con `jwt_tokens()` (válidos, vencidos, firma alterada, `alg: none`, `jti` aleatorio) emitidos con la biblioteca real Flask-JWT-Extended 4.5.3 con la misma clave del monolito.
    - Ampliar `skills/skill-03-strangler/scripts/tests/test_s03_authorizer_handler.py` (cargando el handler con `skills/_test_support/lambda_loader.py`): un token emitido por el mecanismo del Monolito_Referencia da política `Allow` con identificador de usuario y rol (R8.1); vencido, firma alterada y `alg: none` dan `Deny` (R8.2); un `jti` de la tabla de revocación da `Deny` (R8.3).
    - **Property 16: La decisión del authorizer es una función pura de la validez del token y de su revocación**: para todo token de `jwt_tokens()` y todo estado de revocación, `Allow` si y solo si la firma es válida con la clave configurada, el algoritmo es HS256, no está vencido y su `jti` no figura revocado; en otro caso `Deny`.
    - _Requirements: 8.1, 8.2, 8.3_
    - _Cláusula: OG (capa de autenticación); PLA (tokens JWT del monolito y de Lambda incompatibles en la coexistencia); RES (Skill 3)_

  - [ ] 10.3 (rojo) Contrato de revocación y modo de falla de DynamoDB
    - En `test_s03_authorizer_handler.py`: la tabla de revocación generada usa `token_jti` como clave y `expires_at` como TTL (R8.4); con `REVOCATION_FAIL_MODE=open` un error de DynamoDB permite el token y lo registra, con `closed` lo niega, y la prueba de caracterización refleja el modo `open` que Luis confirmó en P-12 (R8.5).
    - Prueba de que `experiment/treatment-3/tests/test_blacklist_contract.py` (el `xfail` del contrato de revocación del Baseline) sigue como `xfail` con su motivo: documenta código reutilizado que ningún Skill puede tocar (R21.10).
    - _Requirements: 8.4, 8.5_
    - _Cláusula: OG (autenticación); PLA (la lista negra en memoria no tenía equivalente serverless); ALC-X_

  - [ ]* 10.4 Prueba de propiedad: el modo de falla de la revocación se respeta siempre
    - **Property 17: El modo de falla de la revocación se respeta siempre**
    - En `test_s03_authorizer_handler.py`: para todo fallo simulado de DynamoDB (excepciones de distintos tipos) y todo token válido, la decisión coincide con el modo configurado. El ejemplo requerido de R8.5 son las dos pruebas de modo de la tarea 10.3.
    - **Validates: Requirements 8.5**
    - _Cláusula: OG (autenticación)_

  - [ ] 10.5 (rojo) Fase 0 operativa: login público y autorización conforme al manifiesto
    - En `test_s03_templates.py`: quitar la marca `xfail` de la prueba "login detrás del authorizer" (R9.4, R25.5). Para las fases 0 a N, los endpoints con `auth_required = false` van sin autorización y los de `auth_required = true` con el authorizer (R9.1); la fase 0 permite `/api/auth/login` sin token y exige token en el resto (R9.2); cfn-lint sin errores en cada plantilla.
    - Con un secreto centinela en el entorno, ningún archivo generado por el Skill 03 contiene su valor (R8.6).
    - Rojo esperado: la prueba del login falla (antes era `xfail`). Registrarlo.
    - _Requirements: 8.6, 9.1, 9.2, 9.4_
    - _Cláusula: OG (autenticación y coexistencia); PLA; RES (Skill 3, FAS-3 c)_

  - [ ] 10.6 (rojo) Caché del authorizer: la decisión efectiva no cambia
    - Crear `skills/_test_support/apigw.py` con `simulate_api_gateway_cache(token, requests)`: devuelve la política de la primera petición con el token y la aplica a las siguientes con la regla de comodines de IAM de `execute-api`.
    - En `test_s03_authorizer_handler.py`: quitar la marca `xfail` de la prueba "política con caché" (R9.4, R25.5).
    - **Property 19: La caché del authorizer no cambia la decisión efectiva de acceso**: para todo par de peticiones (método, ruta) con el mismo token dentro del TTL de la caché, la decisión simulada con caché es igual a la decisión del authorizer invocado en cada petición.
    - _Requirements: 9.3, 9.4_
    - _Cláusula: OG (autenticación); PLA (coexistencia monolito-Lambda)_

  - [ ] 10.7 (rojo) Fases 1 a N: funciones Lambda por módulo, API por fase y trazado X-Ray
    - Crear `test_s03_phases.py` (ejecuta el generador como subproceso sobre el manifiesto versionado): por cada módulo con endpoints de `compute_target = lambda`, un `AWS::Serverless::Function` con runtime, memoria, tiempo máximo, variables tomadas de parámetros SSM, rol de permisos mínimos y `Tracing: Active` (R10.1); para cada fase k de 0 a N, cfn-lint sin errores, módulos migrados hasta k resueltos a su función y los demás al monolito (R10.2); `TracingEnabled: true` en etapas (R10.5); con SAM CLI, `sam validate --lint` por fase (R10.6).
    - **Property 18: El enrutamiento y la autorización son consistentes con el manifiesto en cada fase**: para todo endpoint y fase 0 a N, exactamente un destino (monolito, función de módulo o función de uploads) coincide con `routing-rules.json`, y el tipo de autorización es `NONE` si y solo si `auth_required` es falso (R9.1, R10.3).
    - Ampliar `test_s03_routing_rules.py` con el contrato de `routing-rules.json` (cada endpoint una vez por fase, con `module`, `method`, `path`, `target`, `integration_type`, `authorization`, `deferred_target`, y el `catch_all`).
    - _Requirements: 9.1, 10.1, 10.2, 10.3, 10.5, 10.6, 26.4_
    - _Cláusula: OE3 (IaC de Lambda y API Gateway); ALC-T (API Gateway, Lambda, X-Ray); MAR sec. 4.1 (Strangler Fig con API Gateway como capa de intercepción); RES (Skill 3)_

  - [ ] 10.8 (rojo) Avance de fase y rollback granular por módulo
    - Crear `test_s03_rollback.py`: la plantilla de la fase k+1 difiere de la de la fase k solo en el recurso de función, su permiso y las rutas del módulo que se migra (R10.4); el artefacto de rollback de m en la fase k devuelve las rutas de m al monolito y deja las de los demás módulos migrados sin cambio (R11.1, R11.2); aplicarlo dos veces da el mismo resultado (R11.3). Para el Monolito_Referencia, 5 fases y 15 plantillas de rollback (5 + 4 + 3 + 2 + 1).
    - **Property 20: Avanzar o revertir una fase solo cambia ese módulo**: sobre manifiestos de `manifests()` con módulos y fases generados, el rollback de m en k es igual a la fase k con m sin migrar, no altera las rutas de los demás y es idempotente.
    - _Requirements: 10.4, 11.1, 11.2, 11.3, 26.4_
    - _Cláusula: PLA (la capa de operación carecía de rollback granular por módulo); OG (operación); FAS-3 (c)_

  - [ ]* 10.9 Prueba de propiedad: el trazado está activo en todo lo generado
    - **Property 21: El trazado está activo en todo lo generado**
    - En `skills/_test_support/test_generated_output_policy.py`: para toda función Lambda y etapa de API de los Skills registrados, `Tracing: Active` o `TracingEnabled: true`. Aquí se activa para el Skill 03; el Skill 04 queda cubierto sin más cambios cuando se registra en la tarea 13.9. Los ejemplos requeridos de R10.5 y R14.6 están en `test_s03_phases.py` (tarea 10.7) y `test_s04_templates.py` (tarea 13.4).
    - **Validates: Requirements 10.5, 14.6**
    - _Cláusula: ALC-T (X-Ray); OG (observabilidad)_

  - [ ] 10.10 (rojo) IaC de Fargate y App Runner
    - Crear `skills/skill-03-strangler/scripts/tests/fixtures/manifest-three-targets.json` (al menos un endpoint por destino) y `test_s03_compute_templates.py`: con endpoints `fargate`, una Plantilla_SAM con clúster ECS, definición de tarea, servicio Fargate, grupo de destino y grupo de logs, con subredes y grupos de seguridad como parámetros cuyos nombres coinciden con las salidas de la VPC del Skill 02 (R12.1); con `app_runner`, un `AWS::AppRunner::Service` con configuración de observabilidad (R12.2); sin endpoints de esos destinos, se omiten las plantillas y la consola y la guía lo informan (R12.3); cfn-lint sin errores en las plantillas del manifiesto de tres destinos (R12.4); el rol de ejecución concede solo extracción de imagen, escritura de logs y lectura de los parámetros SSM que la plantilla declara (R12.5).
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5_
    - _Cláusula: OE3 (IaC de Fargate); ALC-T (Fargate y App Runner); RES (Skill 1: servicio objetivo); P-8_

  - [ ]* 10.11 Prueba de propiedad: las plantillas de cómputo aparecen exactamente cuando se necesitan, con permisos mínimos
    - **Property 22: Las plantillas de cómputo aparecen exactamente cuando se necesitan, con permisos mínimos**
    - En `test_s03_compute_templates.py`, con `manifests()` de destinos aleatorios: se genera plantilla de Fargate (o App Runner) si y solo si el manifiesto tiene al menos un endpoint con ese destino. La parte de permisos de IAM de esta propiedad la verifica el `test_generated_output_policy.py` requerido (tarea 2.10).
    - **Validates: Requirements 12.1, 12.2, 12.5, 14.4, 28.3**
    - _Cláusula: ALC-T; ETI (mínimo privilegio)_

  - [ ] 10.12 (rojo) Contratos entre plantillas de los Skills 02 y 03
    - Crear `skills/_test_support/test_cross_skill_contracts.py`: genera en un directorio temporal la salida de los Skills 02 y 03 y comprueba que todo `Fn::ImportValue` de las plantillas del Skill 03 (y, al registrarse, de los Skills 04 y 05) corresponde a una salida exportada por las plantillas del Skill 02 o del authorizer, con `cfn.imports` y `cfn.exports` de `skills/_test_support/cfn.py` (tabla "Contrato de exports entre plantillas" de `design.md`).
    - _Requirements: 10.1, 12.1_
    - _Cláusula: OE3 (IaC integrada); ALC-T_

  - [ ] 10.13 (rojo) Guía de despliegue del Skill 03
    - Ampliar `test_s03_cli_and_guide.py`: la guía documenta el orden de despliegue (VPC, RDS, SSM, authorizer, fase k), el empaquetado del código del desarrollador en S3, el contrato de escritura de la tabla de revocación (R8.4), el modo de falla y su riesgo (R8.5), el retraso de revocación con TTL de caché mayor que 0, cómo avanzar de fase (R10.4), cómo revertir un módulo y cómo invocarlo desde un pipeline sin generar el pipeline (P-13 confirmada, R11.4), y las advertencias (R28.4, R28.5).
    - _Requirements: 8.4, 8.5, 10.4, 11.4, 28.4, 28.5_
    - _Cláusula: OG (operación); ETI; P-13_

  - [ ] 10.14 (rojo) Registrar el Skill 03 y capturar la salida roja
    - Añadir `skill-03-strangler` a `skills/_test_support/skill_registry.py` y a `GATED_SKILLS` (salida esperada: ver "Skill 03, contrato" de `design.md`; para el Monolito_Referencia, 5 fases, 15 rollbacks y sin Fargate ni App Runner).
    - Ejecutar `python -m pytest -m skill03 -q` y `python -m pytest skills/_test_support -q -k "skill-03 or cross_skill"`; copiar la salida roja resumida a `docs/ITERACION_SKILL_03.md`.
    - _Requirements: 25.1, 25.3, 25.5_
    - _Cláusula: FAS-3_

  - [ ] 10.15 Authorizer: política amplia, modo de falla y trazado (C03.1, D-14)
    - Editar `skills/skill-03-strangler/scripts/generate_strangler.py`: `AuthorizerCodeGenerator.generate_handler` reduce `arn:aws:execute-api:<r>:<c>:<api>/<stage>/<METHOD>/<ruta>` a `.../<stage>/*/*` para `Allow` (el `Deny` conserva `Resource: '*'`), lee `REVOCATION_FAIL_MODE` (`open` por defecto, el modo que Luis confirmó en P-12), mantiene `algorithms=['HS256']`, la verificación de `exp` y la clave `token_jti`; el secreto viene solo de `JWT_SECRET_KEY`.
    - `AuthorizerTemplateGenerator`: parámetro `RevocationFailMode` (`open`, `closed`), `Tracing: Active`, retención de logs como parámetro, `Transform` SAM, tabla con `token_jti` y `expires_at` (TTL).
    - Verificar: `python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_authorizer_handler.py -q` en verde, con las dos marcas `xfail` ya retiradas.
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5, 9.3, 10.5, 28.1, 28.2_
    - _Cláusula: OG (autenticación); PLA (coexistencia de JWT, revocación sin estado); ETI (secretos fuera del código)_

  - [ ] 10.16 Funciones por módulo y API por fase: `phase_builder.py` (C03.2, C03.3, D-4, D-5, D-6, D-7, D-13)
    - Crear `skills/skill-03-strangler/scripts/phase_builder.py` (solo biblioteca estándar, importado por la ruta del propio script): `ModuleFunctionBuilder` (un `AWS::Serverless::Function` por módulo Lambda con `Runtime`, `MemorySize` y `Timeout` como parámetros; `Handler` y `CodeUri` en forma de objeto S3 con `LambdaCodeBucket` y `<Modulo>CodeKey` como parámetros; variables `ENVIRONMENT`, `TOKENS_TABLE`, `DB_PROXY_ENDPOINT`, `DB_NAME`, `DB_SECRET_ARN` desde parámetros SSM, `JWT_SECRET_KEY` como parámetro `NoEcho` sin valor por defecto; `S3_BUCKET_ADJUNTOS` solo si el módulo tiene un endpoint de transformación; `Tracing: Active`; rol con `secretsmanager:GetSecretValue` sobre el secreto, `dynamodb:GetItem` y `PutItem` solo con `AP-token-blacklist`, `s3:PutObject` sobre `<bucket>/*` solo con transformación, `AWSLambdaBasicExecutionRole`, `AWSXRayDaemonWriteAccess` y `VpcConfig` solo con `AttachToVpc = true`). El Skill no genera ni empaqueta handlers.
    - `PhaseApiBuilder.render(migrated)` (función pura): `RestApi`, `Authorizer` (TTL 300 por parámetro), un `Resource` por segmento, un `Method` por endpoint del manifiesto (`AuthorizationType: NONE` si `auth_required = false`, `CUSTOM` en otro caso), `ApiDeployment<hash8>` (SHA-256 del conjunto ordenado de rutas e integraciones), `Stage` con `TracingEnabled: true`, VPC Link y NLB hacia el monolito, catch-all `{proxy+}` al monolito con authorizer, las funciones de los módulos migrados y sus `AWS::Lambda::Permission`. Destino `lambda:<modulo>`, `lambda:uploads` solo con `--uploads-integration uploads` y transformación (D-6), y `monolith` en otro caso; los endpoints `fargate` y `app_runner` quedan en el monolito con su `deferred_target` (P-8).
    - Verificar: `python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_phases.py skills/skill-03-strangler/scripts/tests/test_s03_templates.py skills/skill-03-strangler/scripts/tests/test_s03_routing_rules.py -q`.
    - _Requirements: 9.1, 9.2, 10.1, 10.2, 10.3, 10.4, 10.5_
    - _Cláusula: OE3 (IaC de Lambda y API Gateway); MAR sec. 4.1 (Strangler Fig); ALC-X (no refactoriza lógica de negocio); RES (Skill 3)_

  - [ ] 10.17 Rollback por módulo en `phase_builder.py` (C03.5, D-5)
    - Añadir `RollbackBuilder.render(k, module)` = `PhaseApiBuilder.render(S_k \ {module})`. Depende solo del conjunto de módulos, así que es idempotente y no cambia las rutas de los demás. Sin generar pipeline de CI/CD (P-13 confirmada).
    - Verificar: `python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_rollback.py -q`.
    - _Requirements: 11.1, 11.2, 11.3, 11.4_
    - _Cláusula: PLA (rollback granular por módulo); OG (operación)_

  - [ ] 10.18 IaC de Fargate y App Runner: `compute_templates.py` (C03.4)
    - Crear `scripts/compute_templates.py`: `ComputeTemplateBuilder.fargate` (clúster ECS, definición de tarea con imagen como parámetro, servicio Fargate, grupo de destino, grupo de logs; subredes y `LambdaSG` como parámetros con los nombres de las salidas de la VPC del Skill 02; rol de ejecución mínimo), `app_runner` (`AWS::AppRunner::Service`, `AWS::AppRunner::ObservabilityConfiguration`, imagen como parámetro) y `omitted_notice` (consola y guía cuando no hay endpoints de esos destinos). La plantilla de App Runner y su prueba se incluyen (P-8 confirmada).
    - Verificar: `python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_compute_templates.py -q`.
    - _Requirements: 12.1, 12.2, 12.3, 12.5_
    - _Cláusula: OE3 (IaC de Fargate); ALC-T (Fargate y App Runner); P-8_

  - [ ] 10.19 `main`, `routing-rules.json` y guía de `generate_strangler.py`
    - Editar `generate_strangler.py`: `main` escribe `template-api-gateway.yaml` (= fase 0), `template-authorizer.yaml`, `authorizer/`, `phases/template-api-phase-<k>.yaml`, `rollback/template-api-phase-<k>-without-<modulo>.yaml`, `compute/` (solo si aplica), `routing-rules.json` (formato de "Data Models") y `DEPLOYMENT_GUIDE.md`; opción `--uploads-integration {module,uploads}` (por defecto `module`); `--jwt-secret` sigue obsoleto e ignorado y el secreto no se escribe nunca. Códigos: 0 éxito, 1 manifiesto inexistente, 2 manifiesto inválido.
    - La guía cubre lo de la tarea 10.13 e incluye el bloque común `professional-review` (D-2, D-18). Todas las plantillas con `Transform` SAM y parámetros de entorno, sin cuentas ni regiones fijas.
    - `experiment/treatment-3/build_api_template.py` se conserva como registro histórico (no se edita; la sesión T3 usa la salida de la fase N del Skill).
    - Verificar: `python -m pytest -m skill03 -q`.
    - _Requirements: 8.6, 10.3, 10.4, 11.4, 28.1, 28.2, 28.4, 28.5_
    - _Cláusula: OE3; MAR sec. 4.1; ETI_

  - [ ] 10.20 Plantillas de referencia del Skill 03
    - Crear `skills/skill-03-strangler/templates/` con `template-api-gateway.reference.yaml` (fase 0 del Monolito_Referencia), `template-api-phase.reference.yaml` (fase 2), `template-authorizer.reference.yaml`, `template-fargate.reference.yaml` y `template-app-runner.reference.yaml` (estas dos del manifiesto de tres destinos), producidas ejecutando el script.
    - Verificar: `python -m pytest skills/_test_support -q -k "skill-03 and reference"`.
    - _Requirements: 24.3_
    - _Cláusula: OE2 (plantillas de referencia); ALC-T_

  - [ ] 10.21 `SKILL.md` y README del Skill 03
    - `skills/skill-03-strangler/SKILL.md`: conservar frontmatter y pasos; el Paso 3 añade la tabla de fases (módulo, endpoints públicos y protegidos, destino), el contrato de revocación y el modo de falla declarado, cómo avanzar de fase y cómo revertir un módulo; "Output generado" igual a lo que el script crea (árbol de "Skill 03, contrato"); "Limitaciones" (los endpoints `fargate` y `app_runner` quedan en el monolito dentro de las plantillas del API y se enrutan cambiando `MonolithURL`; el Skill no aloja el monolito ni genera pipeline; el código de las funciones lo aporta el desarrollador; restricciones de compatibilidad). `README.md` en CRLF.
    - Verificar: `python -m pytest skills/_test_support/test_skill_format.py -q` y `-k "skill-03"` (**Property 8** del Skill 03).
    - _Requirements: 24.2, 29.1, 29.2_
    - _Cláusula: OE2; ETI (restricciones de compatibilidad); ALC-X_

  - [ ] 10.22 Especificación funcional del Skill 03 y relación con Kiro (OE2)
    - Crear `.kiro/specs/skill-03-strangler/` con `.config.kiro` (`specId` nuevo, `requirements-first`, `feature`), `requirements.md` (R8 a R12) y `design.md` (C03.1 a C03.5, D-4 a D-7, D-13, D-14, máquina de estados de fases, y "Relación con Kiro": steering, hooks `validate-sam-templates.json` y `validate-skill-md.json`, Powers no empaquetado).
    - Verificar con `validate_spec_format` y `python -m pytest skills/_test_support -q -k "skill-03 and spec"`.
    - _Requirements: 24.4, 24.5_
    - _Cláusula: OE2; FAS-2_

  - [ ] 10.23 Cerrar el Registro_Iteración del Skill 03 y confirmar que no quedan `xfail` del Skill
    - Completar el Registro con las filas de los dos `xfail` convertidos (login detrás del authorizer y política con caché) y los demás defectos, cada una con prueba y cláusula. Confirmar con `python -m pytest skills/skill-03-strangler -q -rx` que no queda ningún `xfail` en el Skill 03.
    - _Requirements: 25.3, 25.5, 25.6, 26.2_
    - _Cláusula: FAS-3; OG (autenticación)_

- [ ] 11. Checkpoint - Puerta de salida del Skill 03
  - Con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes:
  - `python -m pytest -m skill03 -q` (aislado y verde; incluye las dos pruebas que dejaron de ser `xfail`).
  - `python -m pytest skills/_test_support -q -k "skill-03 or cross_skill"` (independencia, determinismo, salida declarada, **Property 15** con red bloqueada y `aws` falso, política de salida, plantillas de referencia, especificación, contratos entre plantillas).
  - Con SAM CLI, `sam validate --lint --region us-east-1 --template-file <plantilla>` para cada plantilla de `phases/`, `rollback/`, `compute/` y las de la raíz de la salida generada en un directorio temporal: `Get-ChildItem <salida> -Recurse -Filter template-*.yaml | ForEach-Object { sam validate --lint --region us-east-1 --template-file $_.FullName }`. Sin SAM CLI queda "no ejecutado" y se registra.
  - `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q`.
  - `python -m pytest -q` completo sin regresión: sin fallos y 3 `xfail` estrictos (contrato de revocación del Baseline, `/upload-url` del Skill 04 y rechazo de plantilla inválida del Skill 05); las pruebas de PostgreSQL con Docker iniciado se ejecutan.
  - `docs/ITERACION_SKILL_03.md` completo; `validate_spec_format` sin errores en `.kiro/specs/skill-03-strangler/`.
  - Commit: `git add skills/skill-03-strangler skills/_test_support docs/ITERACION_SKILL_03.md .kiro/specs/skill-03-strangler; git commit -m "feat(skill-03): authorizer compatible, fases 1..N, rollback por modulo, Fargate y App Runner"`.
  - No avanzar al Skill 04 hasta superar esta puerta. Preguntar a Luis si hay dudas.
  - _Requirements: 8, 9, 10, 11, 12, 24, 25, 26.2, 28, 29_
  - _Cláusula: OG (autenticación, operación); OE3; RES-3; MAR-1; FAS-3_

- [ ] 12. Sesión de prueba en Kiro del Skill 03 (acción del usuario)
  - [ ] 12.1 (acción del usuario) Ejecutar el Skill 03 en Kiro IDE y registrar la sesión
    - Luis copia los Skills 01 a 03 a `.kiro/skills/` y pide: "Genera la coexistencia Strangler Fig con el Skill 03". Comprueba la activación, la tabla de fases, la plantilla de la fase 0 con el login público, las plantillas de las fases 1 a N y de rollback, la declaración del modo de falla y que no se genera pipeline.
    - Registra la sesión en `docs/SESIONES_KIRO.md` (fila del Skill 03, seis campos). El agente solo verifica que la fila esté completa. Los defectos hallados vuelven a `docs/ITERACION_SKILL_03.md`.
    - _Requirements: 25.4_
    - _Cláusula: FAS-3_

- [ ] 13. Skill 04 - Migrador de uploads (OE3-3 S3, RES-4, PLA-2, ETI-4; R13 y R14)
  - [ ] 13.1 Crear el Registro_Iteración del Skill 04
    - Crear `docs/ITERACION_SKILL_04.md` con el formato de la tarea 2.6, la línea base al cerrar el Skill 03 y "Decisiones aplicadas" (P-10: valor por defecto confirmado por Luis).
    - Defectos esperados: el Skill no evalúa estrategias de almacenamiento y su `SKILL.md` menciona CloudFront como "opcional, no incluido" (V9 d); `/upload-url` público y con CORS `*` (V9 h, `xfail`); sin `Tracing` en la función ni en la etapa (V1); permiso `s3:PutObject` sobre todo el bucket y no solo `uploads/*`; plantillas sin `Transform` ni parámetro de orígenes; sin advertencias de ETI.
    - _Requirements: 25.3, 25.6_
    - _Cláusula: FAS-3; RES (Skill 4)_

  - [ ] 13.2 (rojo) Evaluación de estrategias de almacenamiento
    - Crear `skills/skill-04-uploads/scripts/tests/test_s04_strategy_evaluation.py` (generador como subproceso sobre el manifiesto versionado): `STORAGE_STRATEGY_EVALUATION.md` compara las estrategias confirmadas en P-10 (POST prefirmado a S3, carga a través de API Gateway y Lambda, EFS y CloudFront) (R13.1); en la tabla, ninguna celda de las dimensiones límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa está vacía (R13.2); cada endpoint detectado tiene estrategia recomendada y una justificación con al menos un dato del manifiesto o de `--max-file-size` y `--allowed-extensions` (R13.3); solo se genera IaC de la estrategia seleccionada y el documento indica cuáles quedan sin IaC (R13.4); sin endpoints con `AP-local-filesystem`, código de salida 2 y un mensaje de que no hay subida de archivos a disco (R13.5; el Monolito_Referencia tiene uno).
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5_
    - _Cláusula: RES (Skill 4: evaluación de estrategias de almacenamiento); PLA (decisiones arquitectónicas con tradeoffs, pre-signed URLs frente a CloudFront); OE3 (lógica de recomendación)_

  - [ ]* 13.3 Prueba de propiedad: la evaluación no deja celdas vacías y justifica con datos
    - **Property 23: La evaluación de estrategias de almacenamiento no deja celdas vacías y justifica con datos**
    - En `test_s04_strategy_evaluation.py`, con `--max-file-size` y `--allowed-extensions` generados con Hypothesis (se añaden a `skills/_test_support/generators.py`): ninguna celda vacía y la justificación de cada endpoint cita un dato del manifiesto o de las opciones. Los ejemplos requeridos de R13.2 y R13.3 están en la tarea 13.2.
    - **Validates: Requirements 13.2, 13.3**
    - _Cláusula: RES (Skill 4); PLA_

  - [ ] 13.4 (rojo) Plantillas del bucket S3 y de la función de POST prefirmado
    - Ampliar `skills/skill-04-uploads/scripts/tests/test_s04_templates.py`: quitar la marca `xfail` de `test_presign_endpoint_requires_authorization` (R14.2, R14.8, R25.5); el bucket bloquea todo acceso público, cifra en reposo y restringe CORS a los orígenes configurados (R14.1; el ayudante `cors_origins` resuelve el parámetro `AllowedOrigins` con su valor por defecto antes de comparar con `DEFAULT_ORIGINS`); un origen `*` emite advertencia en consola y en la guía (R14.3); el rol de la Lambda_Presigned_Generada concede solo `s3:PutObject` sobre `uploads/*` (R14.4); `Tracing: Active` en la función y `TracingEnabled: true` en la etapa (R14.6); cfn-lint sin errores, `Transform` SAM y, con SAM CLI, `sam validate --lint` (R28.1); un secreto centinela del entorno no aparece en la salida.
    - Rojo esperado: falla la prueba de `/upload-url` (antes `xfail`) y las de `Tracing` y prefijo. Registrarlo.
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.6, 14.8, 28.1_
    - _Cláusula: OE3 (IaC de S3 y Lambda); ETI (endpoints sin autenticación, buckets públicos, mínimo privilegio); ALC-T (S3, X-Ray); PLA (cambios de contrato)_

  - [ ]* 13.5 Prueba de propiedad: la seguridad del bucket se mantiene con cualquier lista de orígenes
    - **Property 24: La seguridad del bucket de subidas se mantiene para cualquier configuración, y el comodín se advierte**
    - En `test_s04_templates.py`, con listas de orígenes generadas (con y sin `*`): bloqueo de acceso público, cifrado en reposo y CORS igual a los orígenes configurados; con `*` hay advertencia. El ejemplo requerido de R14.1 y R14.3 está en la tarea 13.4.
    - **Validates: Requirements 14.1, 14.3**
    - _Cláusula: ETI (buckets S3 públicos)_

  - [ ] 13.6 (rojo) Handler del POST prefirmado: condiciones, saneo y CORS parametrizado
    - Ampliar `test_s04_presigned_handler.py` (existente): el POST prefirmado incluye `content-length-range`, la clave exacta del objeto y el `Content-Type`, y sanea el nombre de archivo (R14.5); lee `filename` y `content_type` de la cadena de consulta o, si faltan, del cuerpo JSON; `Access-Control-Allow-Origin` toma el valor de la variable `ALLOWED_ORIGIN`, no `*`.
    - _Requirements: 14.3, 14.5_
    - _Cláusula: ETI; OE3 (IaC de Lambda); PLA (cambio de contrato de multipart a dos pasos)_

  - [ ]* 13.7 Prueba de propiedad: las subidas prefirmadas son seguras para cualquier nombre de archivo
    - **Property 25: Las subidas prefirmadas son seguras para cualquier nombre de archivo**
    - En `test_s04_presigned_handler.py`, con `filenames()` (separadores de ruta, caracteres de control, nulos, extensiones no permitidas; se añade a `generators.py`): `content-length-range` y `Content-Type` restringidos y clave derivada de la versión saneada, sin segmentos de recorrido. El ejemplo requerido de R14.5 está en la tarea 13.6.
    - **Validates: Requirements 14.5**
    - _Cláusula: ETI (seguridad)_

  - [ ] 13.8 (rojo) Guías: cambio de contrato, `AuthorizerFunctionArn` y advertencias
    - Ampliar `test_s04_detection_cli_guides.py` (existente): la guía documenta el cambio de contrato de `multipart/form-data` a dos pasos y el procedimiento para actualizar el cliente (R14.7); explica el orden de despliegue (S3 y luego la función con el parámetro `AuthorizerFunctionArn`, tomado de la salida del stack del Skill 03); documenta la advertencia de orígenes; incluye `STORAGE_STRATEGY_EVALUATION.md` entre los archivos documentados; contiene la advertencia de revisión profesional y la nota de servicios propietarios (R28.4, R28.5).
    - _Requirements: 14.7, 28.4, 28.5_
    - _Cláusula: PLA (cambio de contrato externo, ruptura de la API al migrar uploads); ETI_

  - [ ] 13.9 (rojo) Registrar el Skill 04 y capturar la salida roja
    - Añadir `skill-04-uploads` a `skills/_test_support/skill_registry.py` y a `GATED_SKILLS` (salida esperada: ver "Skill 04, contrato" de `design.md`). Añadir el contrato de exports del Skill 04 a `test_cross_skill_contracts.py` (la función prefirmada importa `BucketName` y `BucketArn` del bucket).
    - Ejecutar `python -m pytest -m skill04 -q` y `python -m pytest skills/_test_support -q -k "skill-04"` y copiar la salida roja resumida a `docs/ITERACION_SKILL_04.md`.
    - _Requirements: 25.1, 25.3, 25.5_
    - _Cláusula: FAS-3_

  - [ ] 13.10 Evaluador de estrategias de almacenamiento (C04.1)
    - Crear `skills/skill-04-uploads/scripts/strategy_evaluation.py` (solo biblioteca estándar): `StrategyEvaluator` con la tabla de datos `STRATEGIES` (una celda de texto no vacía por estrategia y dimensión, con la fuente de cada cifra; el generador no consulta la red) y `recommend` (por cada endpoint, estrategia recomendada y justificación con un dato del manifiesto o de las opciones; con `--max-file-size 16` la carga por API Gateway y Lambda queda descartada porque Lambda admite 6 MB síncronos y API Gateway 10 MB; lista las estrategias sin IaC). Genera `STORAGE_STRATEGY_EVALUATION.md` con las seis secciones del diseño y la advertencia de revisión. Las filas de `STRATEGIES` son las cuatro estrategias que Luis confirmó en P-10.
    - Verificar: `python -m pytest skills/skill-04-uploads/scripts/tests/test_s04_strategy_evaluation.py -q`.
    - _Requirements: 13.1, 13.2, 13.3, 13.4_
    - _Cláusula: RES (Skill 4); PLA; OE3_

  - [ ] 13.11 Plantillas S3 y Lambda: parámetros, autorización, trazado y mínimo privilegio (C04.2)
    - Editar `skills/skill-04-uploads/scripts/generate_uploads.py`: `S3TemplateGenerator` con `Transform` SAM y `AllowedOrigins` como parámetro `CommaDelimitedList` (por defecto la lista de `--allowed-origins`), conservando bloqueo de acceso público, cifrado, versionado, ciclo de vida y transporte seguro; advertencia con origen `*`. `LambdaTemplateGenerator`: parámetro `AuthorizerFunctionArn` (sin valor por defecto) y `Auth` en `PresignedApi` con `DefaultAuthorizer` y `AddDefaultAuthorizerToCorsPreflight: false` (el ARN llega por parámetro, sin acoplar al Skill 03), `Tracing: Active`, `TracingEnabled: true`, `Cors.AllowOrigin` desde el parámetro `AllowedOrigin` y permiso `${BucketArn}/uploads/*`.
    - Verificar: `python -m pytest skills/skill-04-uploads/scripts/tests/test_s04_templates.py -q` con la marca `xfail` ya retirada.
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.6, 28.1, 28.2_
    - _Cláusula: OE3 (IaC de S3 y Lambda); ETI; ALC-T_

  - [ ] 13.12 Handler, guías, `main` y bloque de advertencias (C04.2, C04.3)
    - Editar `_PRESIGNED_HANDLER_SOURCE`: `ALLOWED_ORIGIN` desde el entorno, `filename` y `content_type` de la consulta o del cuerpo JSON, conservando `content-length-range`, clave exacta, `Content-Type` y saneo. `MigrationGuideGenerator` y `DeploymentGuideGenerator`: cambio de contrato y procedimiento para actualizar el cliente, `AuthorizerFunctionArn`, advertencia de orígenes y el bloque común `professional-review` (D-2, D-18). `OutputWriter` escribe `STORAGE_STRATEGY_EVALUATION.md`. Códigos: 0 éxito, 1 manifiesto inexistente o sin módulos, 2 sin `AP-local-filesystem`.
    - Verificar: `python -m pytest -m skill04 -q` en verde.
    - _Requirements: 13.5, 14.3, 14.5, 14.7, 28.4, 28.5_
    - _Cláusula: PLA (cambio de contrato); ETI; OE3_

  - [ ] 13.13 Plantillas de referencia del Skill 04
    - Crear `skills/skill-04-uploads/templates/template-s3.reference.yaml` y `template-presigned-lambda.reference.yaml` (Monolito_Referencia, parámetros por defecto), producidas ejecutando el script.
    - Verificar: `python -m pytest skills/_test_support -q -k "skill-04 and reference"`.
    - _Requirements: 24.3_
    - _Cláusula: OE2; ALC-T_

  - [ ] 13.14 `SKILL.md` y README del Skill 04
    - `skills/skill-04-uploads/SKILL.md`: conservar frontmatter y pasos; el paso de presentación incorpora la tabla de estrategias y la recomendación; el de despliegue explica el orden (S3 y luego la función con `AuthorizerFunctionArn`); "Output generado" igual a lo que el script crea; "Limitaciones": CloudFront, EFS y la carga por API Gateway y Lambda se evalúan pero no se generan; el cambio de contrato exige actualizar al cliente (GAP-02 queda `parcial`); restricciones de compatibilidad. Actualizar `README.md` en CRLF.
    - Verificar: `python -m pytest skills/_test_support/test_skill_format.py -q` y `-k "skill-04"` (**Property 8** del Skill 04).
    - _Requirements: 24.2, 29.1, 29.2_
    - _Cláusula: OE2; RES-4; ETI_

  - [ ] 13.15 Especificación funcional del Skill 04 y relación con Kiro (OE2)
    - Crear `.kiro/specs/skill-04-uploads/` con `.config.kiro` (`specId` nuevo, `requirements-first`, `feature`), `requirements.md` (R13 y R14) y `design.md` (C04.1 a C04.3, estructura de `STORAGE_STRATEGY_EVALUATION.md` y "Relación con Kiro": steering, hooks `validate-sam-templates.json` y `validate-skill-md.json`, Powers no empaquetado).
    - Verificar con `validate_spec_format` y `python -m pytest skills/_test_support -q -k "skill-04 and spec"`.
    - _Requirements: 24.4, 24.5_
    - _Cláusula: OE2; FAS-2_

  - [ ] 13.16 Cerrar el Registro_Iteración del Skill 04
    - Completar el Registro con la fila del `xfail` de `/upload-url` convertido y los demás defectos, cada una con prueba y cláusula. Confirmar con `python -m pytest skills/skill-04-uploads -q -rx` que no queda ningún `xfail` en el Skill 04.
    - _Requirements: 25.3, 25.5, 25.6_
    - _Cláusula: FAS-3_

- [ ] 14. Checkpoint - Puerta de salida del Skill 04
  - Con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes:
  - `python -m pytest -m skill04 -q` (aislado y verde, con la prueba de `/upload-url` ya normal).
  - `python -m pytest skills/_test_support -q -k "skill-04 or cross_skill"` (independencia, determinismo, salida declarada, **Property 15**, política de salida, plantillas de referencia, especificación, contratos entre plantillas).
  - Con SAM CLI: `Get-ChildItem <salida del Skill 04> -Recurse -Filter template-*.yaml | ForEach-Object { sam validate --lint --region us-east-1 --template-file $_.FullName }`; sin SAM CLI queda "no ejecutado".
  - `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q`.
  - `python -m pytest -q` completo sin regresión: sin fallos y 2 `xfail` estrictos (contrato de revocación del Baseline y rechazo de plantilla inválida del Skill 05).
  - `docs/ITERACION_SKILL_04.md` completo; `validate_spec_format` sin errores en `.kiro/specs/skill-04-uploads/`.
  - Commit: `git add skills/skill-04-uploads skills/_test_support docs/ITERACION_SKILL_04.md .kiro/specs/skill-04-uploads; git commit -m "feat(skill-04): evaluacion de estrategias, /upload-url autenticado, trazado y minimo privilegio"`.
  - No avanzar al Skill 05 hasta superar esta puerta. Preguntar a Luis si hay dudas.
  - _Requirements: 13, 14, 24, 25, 26.2, 28, 29_
  - _Cláusula: RES-4; OE3 (S3); ETI; FAS-3_

- [ ] 15. Sesión de prueba en Kiro del Skill 04 (acción del usuario)
  - [ ] 15.1 (acción del usuario) Ejecutar el Skill 04 en Kiro IDE y registrar la sesión
    - Luis copia los Skills 01, 03 y 04 a `.kiro/skills/` y pide: "Genera la migración de uploads con el Skill 04". Comprueba la activación, que se presenta la tabla de estrategias con la recomendación, que se generan el bucket privado y la función con el parámetro `AuthorizerFunctionArn`, y que se explica el cambio de contrato para el cliente.
    - Registra la sesión en `docs/SESIONES_KIRO.md` (fila del Skill 04, seis campos). El agente solo verifica que la fila esté completa. Los defectos hallados vuelven a `docs/ITERACION_SKILL_04.md`.
    - _Requirements: 25.4_
    - _Cláusula: FAS-3_

- [ ] 16. Skill 05 - Validador, observabilidad y operación (RES-5, OG-4, OG-5, OE1-2, MET-2; R15 a R18)
  - [ ] 16.1 Crear el Registro_Iteración del Skill 05
    - Crear `docs/ITERACION_SKILL_05.md` con el formato de la tarea 2.6, la línea base al cerrar el Skill 04 y "Decisiones aplicadas" (P-1 a: la observabilidad y la operación viven en el Skill 05; P-7).
    - Defectos esperados: valida plantillas buscando texto (`AWSTemplateFormatVersion`, `DBProxy`) y no con cfn-lint (H-8, `xfail` estricto); cuenta `compute_target == "lambda"` como cobertura; `total_gaps_in_manifest = 14` es una constante y solo se verifican 3 brechas; GAP-01 significa "connection pooling" en el Validador y "routing manual" en la fuente (H-9); no genera alarmas, tableros, filtros de métricas, pruebas de handler, script de datos ni entorno local (V1, OG).
    - _Requirements: 25.3, 25.6_
    - _Cláusula: FAS-3; RES (Skill 5); OG (observabilidad y operación)_

  - [ ] 16.2 (rojo) Validación de plantillas con cfn-lint real
    - En `skills/skill-05-validator/scripts/tests/test_s05_validation_depth.py`: quitar la marca `xfail` de la prueba de rechazo de la plantilla S3 inválida (R15.7, R25.5). Una plantilla inválida se declara inválida y se informa cada hallazgo de nivel Error con regla, línea y mensaje (R15.1).
    - **Property 26: El validador informa exactamente lo que cfn-lint encuentra, y nunca declara éxito sin validar todo**: con plantillas válidas y mutaciones inválidas (propiedad requerida eliminada, tipo incorrecto), la plantilla se declara inválida si y solo si cfn-lint da al menos un Error y el informe lista los mismos hallazgos; y para toda combinación de pasos ejecutados u omitidos, `deployment_ready` es verdadero si y solo si todos los pasos ejecutados pasaron.
    - _Requirements: 15.1, 15.6, 15.7_
    - _Cláusula: RES (Skill 5: validador post-generación); MET-3 (una plantilla inválida no se despliega); FAS-3 (e)_

  - [ ] 16.3 (rojo) SAM CLI ausente, cfn-lint ausente y pasos no ejecutados
    - Crear `test_s05_sam_validate.py`: con `sam` fuera del `PATH` (simulado), `sam validate` se informa "no ejecutado" y no suma como aprobado (R15.3); con `sam` presente (ejecutable falso), se ejecuta `sam validate --lint` y se informa su resultado (R15.2); con cfn-lint ausente, el resultado es `no verificado`, el código de salida es 3, el mensaje indica cómo instalarlo y no aparece "Validación EXITOSA" (R15.4); el reporte lista los pasos no ejecutados y `deployment_ready = true` solo si todos los ejecutados pasan (R15.6).
    - _Requirements: 15.2, 15.3, 15.4, 15.6_
    - _Cláusula: RES (Skill 5); MET-3_

  - [ ] 16.4 (rojo) Validación del código Lambda generado
    - Crear `test_s05_lambda_code.py`: para el código Lambda generado (authorizer y función prefirmada), sintaxis con `ast`, presencia de `lambda_handler` y dependencias de terceros declaradas en el `requirements.txt` del paquete (R15.5), con ejemplos concretos: válido, con error de sintaxis, sin `lambda_handler` y con una dependencia sin declarar.
    - _Requirements: 15.5_
    - _Cláusula: RES (Skill 5: verifica la completitud del output)_

  - [ ]* 16.5 Prueba de propiedad: la validación de código Lambda es exhaustiva
    - **Property 27: La validación de código Lambda es exhaustiva**
    - En `test_s05_lambda_code.py`, con código Lambda generado por Hypothesis (válido, con error de sintaxis, sin handler, con importaciones no declaradas): el validador marca correctamente cada error. Los ejemplos requeridos de R15.5 están en la tarea 16.4.
    - **Validates: Requirements 15.5**
    - _Cláusula: RES (Skill 5)_

  - [ ] 16.6 (rojo) Completitud por endpoint: cuatro verificaciones separadas
    - Crear `test_s05_coverage.py`: por cada endpoint del manifiesto, cuatro verificaciones independientes (ruta en la fase final, definición de cómputo, autorización conforme a `auth_required`, anti-patrones bloqueantes resueltos) (R16.1); el endpoint con `requires_architectural_transformation = true` se cuenta aparte y las cifras del Monolito_Referencia son 28 directos y 1 con transformación, sin contarlo como directo (R16.2).
    - _Requirements: 16.1, 16.2_
    - _Cláusula: RES (Skill 5: verifica la completitud del output); MET-1 (cobertura por endpoint)_

  - [ ]* 16.7 Prueba de propiedad: las verificaciones de completitud son exhaustivas e independientes
    - **Property 28: Las verificaciones de completitud por endpoint son exhaustivas e independientes**
    - En `test_s05_coverage.py`, con `manifests()`: siempre cuatro verificaciones por endpoint y los endpoints con transformación se cuentan aparte. Los ejemplos requeridos de R16.1 y R16.2 están en la tarea 16.6.
    - **Validates: Requirements 16.1, 16.2**
    - _Cláusula: RES (Skill 5)_

  - [ ] 16.8 (rojo) Seguimiento de las 14 brechas con estado y evidencia
    - Crear `test_s05_gap_tracking.py`: para cada brecha de la matriz, `gap-coverage.json` informa `status` (`cerrada`, `parcial`, `sin_automatizar`, nunca por encima de `max_status`) y la evidencia (archivo y texto o recurso hallado y, para `cerrada`, el identificador de la prueba verificadora) (R16.3); el total sale de la matriz y no de una constante (R16.4); el archivo es consumible por el Medidor sin transformación (valida contra un esquema pequeño de `gap-coverage.json`, R16.6); GAP-03 y GAP-14 llegan como máximo a `parcial` con cualquier evidencia (R16.7); los GAP-xx que usa el Validador existen en la matriz y su descripción no los contradice (R19.3; con P-7 confirmada, "connection pooling" pasa a GAP-07).
    - _Requirements: 16.3, 16.4, 16.6, 16.7, 19.3_
    - _Cláusula: OE1 (Matriz de Brechas); MET-2 (estado por brecha); OE4_

  - [ ] 16.9 (rojo) Pruebas de mutación: quitar evidencia solo puede bajar el estado
    - En `test_s05_gap_tracking.py`: generar una vez por sesión la salida de los Skills 01 a 04 y, sobre copias, aplicar mutaciones dirigidas (eliminar `DBProxy`, una alarma de CloudWatch, el tablero, poner `Tracing: Active` en `false`, vaciar una regla) y volver a evaluar (R16.5).
    - **Property 30: Quitar evidencia solo puede bajar el estado de una brecha**: el nuevo estado es igual o menor en el orden `cerrada` > `parcial` > `sin_automatizar`, nunca mayor; las brechas con `max_status: parcial` nunca producen `cerrada` con ninguna evidencia.
    - _Requirements: 16.5, 16.7, 21.2_
    - _Cláusula: MET-2 (esfuerzo residual por estado de brecha); RES (Skill 5)_

  - [ ]* 16.10 Prueba de propiedad: el número de brechas se deriva, nunca se fija
    - **Property 29: El número de brechas se deriva, nunca se fija como constante**
    - En `test_s05_gap_tracking.py`, con matrices sintéticas de N brechas (N variable): `total_gaps` es igual al número de entradas. El ejemplo requerido de R16.4 está en la tarea 16.8.
    - **Validates: Requirements 16.4**
    - _Cláusula: OE1_

  - [ ] 16.11 (rojo) Observabilidad: CloudWatch y X-Ray generados desde el manifiesto
    - Crear `test_s05_observability.py` (`--generate observability` sobre la salida de los Skills 02 a 04): la plantilla contiene alarmas por función (errores, limitación de concurrencia y duración), alarmas del API (5XX y latencia), alarmas de la capa de datos (conexiones del RDS Proxy y capacidad de Aurora), un tablero por módulo y un tema SNS (R17.1); filtros de métricas sobre los grupos de logs de las funciones, y el código de los handlers conserva el mismo hash (R17.2); umbrales y retención son parámetros con valores por defecto documentados en la guía (R17.3); cfn-lint sin errores (R17.6); GAP-09 solo `cerrada` si hay alarma, tablero, filtro de métricas y `Tracing: Active` para cada función (R17.5).
    - **Property 31: La observabilidad escala con las funciones generadas**: al añadir funciones a una plantilla de prueba, el validador informa la alarma y el grupo de logs con retención faltantes de cada una hasta regenerar la plantilla de observabilidad.
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.5, 17.6_
    - _Cláusula: OG (capa de observabilidad); PLA (ninguna herramienta configuró alarmas, tableros ni métricas); OE3 (IaC de CloudWatch); ALC-T (CloudWatch, X-Ray); ALC-X (sin instrumentar la lógica)_

  - [ ] 16.12 (rojo) Operación: pruebas de handler, datos de desarrollo y entorno local
    - Crear `test_s05_operations.py` (`--generate operations`): un evento de ejemplo de API Gateway y una prueba `pytest` por endpoint de despliegue directo; la ruta del handler es parámetro y, si el archivo no existe, la prueba se omite con un mensaje explícito (R18.1); las pruebas generadas para el authorizer y la función prefirmada se ejecutan en un subproceso de pytest y pasan, con casos de éxito y de error (R18.2); `seed_dev_data.py` se genera a partir de los modelos adaptados, parametrizado por la URL de la base y exige confirmación explícita del destino antes de escribir (R18.3); `env.json` y `LOCAL_DEV.md` con `sam local start-api` (R18.4); el Validador nunca ejecuta las pruebas generadas, el script de datos ni `sam local` (R18.5); GAP-10, GAP-11 y GAP-13 solo `cerrada` si los artefactos existen y pasa la prueba de R18.2 (R18.6).
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5, 18.6_
    - _Cláusula: OG (capa de operación); PLA (la capa carecía de tests y de scripts de datos); ALC-X (sin migración de datos en producción)_

  - [ ]* 16.13 Prueba de propiedad: las pruebas generadas cubren cada endpoint y la configuración local coincide con el código
    - **Property 32: Las pruebas generadas cubren cada endpoint, y la configuración local coincide con el código**
    - En `test_s05_operations.py`, con manifiestos y funciones de `manifests()`: existe evento y prueba para cada endpoint de despliegue directo y las claves de `env.json` son iguales a las variables de entorno que declara cada función. Los ejemplos requeridos de R18.1 y R18.4 están en la tarea 16.12.
    - **Validates: Requirements 18.1, 18.4**
    - _Cláusula: OG (operación)_

  - [ ] 16.14 (rojo) Registrar el Skill 05, ampliar la cadena completa y capturar la salida roja
    - Añadir `skill-05-validator` a `skills/_test_support/skill_registry.py` y a `GATED_SKILLS`. Ampliar `skills/skill-05-validator/scripts/tests/test_chain_default_layout.py` (existente) para ejecutar la cadena 01 a 05 con `--generate all` y la disposición por defecto, con cfn-lint sobre todas las plantillas (R26.5); añadir los exports de la plantilla de observabilidad a `test_cross_skill_contracts.py`.
    - Ejecutar `python -m pytest -m skill05 -q` y `python -m pytest skills/_test_support -q -k "skill-05"` y copiar la salida roja resumida a `docs/ITERACION_SKILL_05.md`.
    - _Requirements: 25.1, 25.3, 25.5, 26.5_
    - _Cláusula: FAS-3; OG_

  - [ ] 16.15 Lector de plantillas: `template_inventory.py` (C05.1)
    - Crear `skills/skill-05-validator/scripts/template_inventory.py` (solo biblioteca estándar): `TemplateInventory` lee plantillas YAML o JSON y devuelve por plantilla `Transform`, parámetros y recursos (id lógico, `Type`, bloque de propiedades como texto). Sirve a las reglas de brecha, a la observabilidad y a las pruebas de mutación; no sustituye a cfn-lint.
    - _Requirements: 16.3, 17.4_
    - _Cláusula: RES (Skill 5)_

  - [ ] 16.16 `TemplateValidator` y `LambdaCodeValidator` (C05.1)
    - Editar `skills/skill-05-validator/scripts/validate_infrastructure.py`: `TemplateValidator` ejecuta `cfn-lint --format json` como programa externo e informa cada Error con regla, línea y mensaje; si `sam` existe ejecuta además `sam validate --lint` y lo informa, si no, "no ejecutado"; si cfn-lint no está disponible termina con el mensaje de instalación, estado `no verificado` y código 3, sin emitir "Validación EXITOSA". `LambdaCodeValidator`: sintaxis con `ast`, `lambda_handler` y dependencias declaradas. `deployment_ready` es función pura de los estados `aprobado`, `no ejecutado`, `no verificado` e `inválido`, y lista los pasos no ejecutados. Se retira la validación por texto de `FileValidator`.
    - Verificar: `python -m pytest skills/skill-05-validator/scripts/tests/test_s05_validation_depth.py skills/skill-05-validator/scripts/tests/test_s05_sam_validate.py skills/skill-05-validator/scripts/tests/test_s05_lambda_code.py -q`.
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.5, 15.6_
    - _Cláusula: RES (Skill 5); MET-3_

  - [ ] 16.17 `CoverageAnalyzer` ampliado (C05.2)
    - Reemplazar el conteo por `compute_target == "lambda"` por cuatro verificaciones separadas por endpoint (ruta en la plantilla de la fase final, función de cómputo definida, autorización conforme a `auth_required`, anti-patrones bloqueantes resueltos) y contar aparte los endpoints con `requires_architectural_transformation` (28 directos y 1 con transformación para el Monolito_Referencia).
    - Verificar: `python -m pytest skills/skill-05-validator/scripts/tests/test_s05_coverage.py -q`.
    - _Requirements: 16.1, 16.2_
    - _Cláusula: RES (Skill 5); MET-1_

  - [ ] 16.18 `GapTracker` y `gap-coverage.json` (C05.3, D-8, D-9)
    - Crear `scripts/gap_tracking.py`: `GapTracker` carga `templates/gap-matrix.json` (copia idéntica de `docs/MATRIZ_BRECHAS.json`), evalúa las reglas `closed_when` y `partial_when` de cada brecha sobre el inventario y los archivos de la salida, respeta `max_status` y escribe `gap-coverage.json` (formato de "Data Models") con evidencia y `verifying_tests`. Retirar `CRITICAL_GAPS`, `GapAnalyzer` y la constante `total_gaps_in_manifest = 14`; el total sale de la matriz. Corregir los GAP-xx del Validador según P-7.
    - Verificar: `python -m pytest skills/skill-05-validator/scripts/tests/test_s05_gap_tracking.py -q`.
    - _Requirements: 16.3, 16.4, 16.5, 16.6, 16.7_
    - _Cláusula: OE1 (Matriz de Brechas); MET-2; RES (Skill 5)_

  - [ ] 16.19 `ObservabilityBuilder` (C05.4)
    - Crear `scripts/observability.py`: con `--generate observability` escribe `observability/template-observability.yaml` desde el inventario de las plantillas generadas: por función Lambda, alarmas de errores, limitación de concurrencia y duración, grupo de logs con retención y filtros de métricas; para el API, alarmas de 5XX y latencia; para la capa de datos, alarmas de conexiones del RDS Proxy y de capacidad de Aurora; un tablero por módulo y un tema SNS. Umbrales y retención como parámetros con valores por defecto. `Transform` SAM, exports `<Modulo>FunctionName` y `ApiId` leídos con `Fn::ImportValue`. No modifica el código de los handlers.
    - Verificar: `python -m pytest skills/skill-05-validator/scripts/tests/test_s05_observability.py -q`.
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.5, 17.6_
    - _Cláusula: OG (observabilidad); OE3 (IaC de CloudWatch); ALC-T; ALC-X_

  - [ ] 16.20 `OperationsBuilder` (C05.5)
    - Crear `scripts/operations.py`: con `--generate operations` escribe `operations/events/<endpoint>.json`, `operations/tests/test_handlers_<modulo>.py` (invoca el handler con el evento y comprueba código y formato; ruta del handler como parámetro; omisión con mensaje si no existe), pruebas del authorizer y de la función prefirmada, `seed_dev_data.py` (desde los modelos adaptados, URL por parámetro, confirmación explícita del destino, nunca ejecutado por el Validador), `env.json` (claves iguales a las variables de entorno de cada función) y `LOCAL_DEV.md` con `sam local start-api`. No ejecuta nada de lo generado.
    - Verificar: `python -m pytest skills/skill-05-validator/scripts/tests/test_s05_operations.py -q`.
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5_
    - _Cláusula: OG (operación); ALC-X (sin migración de datos en producción)_

  - [ ] 16.21 `main`, opciones y salida de `validate_infrastructure.py`
    - Editar `main`: opción `--generate {observability,operations,all}` (sin ella valida como hoy), `--workspace` (raíz con `serverless-output/`), `--output` y `--verbose`; escribe `validation-report.json`, `validation-report.md`, `deployment-checklist.md` y `gap-coverage.json`; conserva los nombres de plantilla que espera (`template-api-gateway.yaml`, `template-authorizer.yaml`, `template-rds.yaml`, `template-vpc.yaml`, `template-s3.yaml`, `template-presigned-lambda.yaml`); incluye el bloque común `professional-review` (D-2, D-18) en reportes, plantillas y guías. Códigos: 0 sin errores, 1 manifiesto inexistente, 2 validación con errores, 3 `no verificado`.
    - Verificar: `python -m pytest -m skill05 -q`.
    - _Requirements: 15.6, 16.6, 17.1, 18.1, 28.1, 28.4, 28.5_
    - _Cláusula: RES (Skill 5); ETI_

  - [ ] 16.22 Plantillas de referencia del Skill 05
    - Crear `skills/skill-05-validator/templates/` con `template-observability.reference.yaml`, `seed_dev_data.reference.py` y `env.reference.json` (salida para el Monolito_Referencia, producida ejecutando el script) además de `gap-matrix.json` ya creado en la tarea 2.4.
    - Verificar: `python -m pytest skills/_test_support -q -k "skill-05 and reference"` (cfn-lint sobre la plantilla de observabilidad y comparación de `gap-matrix.json` con `docs/MATRIZ_BRECHAS.json`).
    - _Requirements: 24.3, 17.6_
    - _Cláusula: OE2; ALC-T_

  - [ ] 16.23 `SKILL.md` y README del Skill 05
    - `skills/skill-05-validator/SKILL.md`: conservar frontmatter y la referencia a los Skills hermanos con `<SKILLS_DIR>`; pasos: (1) verificar prerrequisitos y la salida de los Skills 02 a 04, (2) `python <SKILL_DIR>/scripts/validate_infrastructure.py --manifest <ruta> --generate all`, (3) presentar cfn-lint y `sam validate` (o "no ejecutado"), las cuatro verificaciones por endpoint, el estado de las 14 brechas con evidencia y los pasos no ejecutados, (4) umbrales y retención como parámetros, (5) advertir que las pruebas generadas y `seed_dev_data.py` no se ejecutan; "Output generado" igual a lo que el script crea; "Limitaciones": no despliega, no ejecuta `sam local`, no instrumenta handlers, GAP-03 y GAP-14 exigen decisión humana; restricciones de compatibilidad. `README.md` en CRLF.
    - Verificar: `python -m pytest skills/_test_support/test_skill_format.py -q` y `-k "skill-05"` (**Property 8** del Skill 05).
    - _Requirements: 24.2, 29.1, 29.2_
    - _Cláusula: OE2; RES-5; ETI_

  - [ ] 16.24 Especificación funcional del Skill 05 y relación con Kiro (OE2)
    - Crear `.kiro/specs/skill-05-validator/` con `.config.kiro` (`specId` nuevo, `requirements-first`, `feature`), `requirements.md` (R15 a R18) y `design.md` (C05.1 a C05.5, reglas de brecha, estados de certeza y "Relación con Kiro": steering, hooks `gap-coverage-check.json`, `validate-sam-templates.json` y `validate-skill-md.json`, Powers no empaquetado).
    - Verificar con `validate_spec_format` y `python -m pytest skills/_test_support -q -k "skill-05 and spec"`.
    - _Requirements: 24.4, 24.5_
    - _Cláusula: OE2; FAS-2_

  - [ ] 16.25 Cerrar el Registro_Iteración del Skill 05 y comprobar la lista de 14 brechas
    - Completar el Registro con la fila del `xfail` de rechazo de plantilla convertido y los demás defectos. Ejecutar el Skill 05 sobre la salida de los Skills 02 a 04 del Monolito_Referencia y comprobar que `gap-coverage.json` lista las 14 brechas con evidencia, con GAP-03 y GAP-14 como máximo `parcial`. Anotar los estados reales: son la entrada de MET-2 y solo se confirman en la tarea 23.
    - _Requirements: 16.3, 16.7, 25.3, 25.5, 25.6_
    - _Cláusula: OE1; MET-2; FAS-3_

- [ ] 17. Checkpoint - Puerta de salida del Skill 05
  - Con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes:
  - `python -m pytest -m skill05 -q` (aislado y verde, con la prueba de rechazo ya normal).
  - La cadena completa 01 a 05 con la disposición por defecto: `python -m pytest skills/skill-05-validator/scripts/tests/test_chain_default_layout.py -q` (cfn-lint sin errores en todas las plantillas con `--generate all`).
  - `python -m pytest skills/_test_support -q -k "skill-05 or cross_skill"` (independencia, determinismo, salida declarada, **Property 15**, política de salida, plantillas de referencia, especificación, contratos entre plantillas).
  - Con SAM CLI, `sam validate --lint --region us-east-1` sobre la plantilla de observabilidad y las de la cadena; sin SAM CLI queda "no ejecutado".
  - `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q`.
  - `python -m pytest -q` completo sin regresión: sin fallos y 1 `xfail` estricto (el contrato de revocación del Baseline, que documenta código reutilizado). Comprobar con `python -m pytest -q -rx` que es el único.
  - `gap-coverage.json` de la cadena del Monolito_Referencia lista las 14 brechas con evidencia. `docs/ITERACION_SKILL_05.md` completo; `validate_spec_format` sin errores en `.kiro/specs/skill-05-validator/`.
  - Commit: `git add skills/skill-05-validator skills/_test_support docs/ITERACION_SKILL_05.md .kiro/specs/skill-05-validator; git commit -m "feat(skill-05): cfn-lint real, 14 brechas, observabilidad y operacion"`.
  - No avanzar al cierre transversal hasta superar esta puerta. Preguntar a Luis si hay dudas.
  - _Requirements: 15, 16, 17, 18, 24, 25, 26.2, 26.5, 28, 29_
  - _Cláusula: RES-5; OG (observabilidad y operación); OE1; OE3; FAS-3_

- [ ] 18. Sesión de prueba en Kiro del Skill 05 (acción del usuario)
  - [ ] 18.1 (acción del usuario) Ejecutar el Skill 05 en Kiro IDE y registrar la sesión
    - Luis instala los cinco Skills en `.kiro/skills/` de un proyecto con el Monolito_Referencia y pide: "Valida la infraestructura generada y genera observabilidad y operación con el Skill 05". Comprueba la activación, el resultado de cfn-lint y de `sam validate`, las cuatro verificaciones por endpoint, el estado de las 14 brechas, la plantilla de observabilidad y los archivos de operación, y que advierte que no ejecuta las pruebas ni el script de datos.
    - Registra la sesión en `docs/SESIONES_KIRO.md` (fila del Skill 05, seis campos). El agente solo verifica que la fila esté completa. Los defectos hallados vuelven a `docs/ITERACION_SKILL_05.md`.
    - _Requirements: 25.4_
    - _Cláusula: FAS-3_

- [ ] 19. Cierre transversal de los cinco Skills (OG-6, ALC-X, ETI, OE2; R24 a R29)
  - [ ] 19.1 Pruebas de la cadena completa 01 a 05: plantillas, salida declarada, determinismo y advertencias
    - Ampliar `skills/_test_support/test_generated_output_policy.py`, `test_determinism.py` y `test_docs_match_outputs.py` para ejecutar la cadena completa 01 a 05 con `--generate all` y la disposición por defecto en un directorio temporal (T5, T3).
    - **Property 7: Las plantillas generadas son desplegables de verdad** (cadena completa): toda plantilla de los Skills 02 a 05, con opciones y manifiestos variados, declara `Transform` SAM, cfn-lint da cero Errores y `sam validate --lint` pasa si SAM CLI está instalado (R5.2, R12.4, R26.5, R28.1).
    - **Property 8: La salida declarada es igual a la salida creada** (los cinco Skills): `SKILL.md` y `README.md` declaran exactamente las rutas que el script crea (R5.3, R29.1).
    - **Property 22: Las plantillas de cómputo aparecen exactamente cuando se necesitan, con permisos mínimos** (parte de IAM): todo `Resource` de IAM de la cadena es un ARN concreto salvo `iam_no_resource_level.json` (R14.4, R28.3).
    - **Property 38: La generación es reproducible byte a byte**: dos ejecuciones con el mismo manifiesto y opciones dan archivos idénticos, salvo las líneas que empiezan por `Fecha de generación:` (R27.1, D-16).
    - **Property 39: Todo artefacto generado lleva sus advertencias obligatorias**: advertencia de revisión profesional en cada plantilla, guía y reporte, y nota de servicios propietarios en cada guía (R28.2, R28.4, R28.5).
    - Los parámetros de entorno, CIDR y orígenes están en `Parameters` y no hay cuentas ni regiones fijas (R28.2).
    - _Requirements: 5.2, 5.3, 12.4, 14.4, 26.5, 27.1, 28.1, 28.2, 28.3, 28.4, 28.5, 29.1_
    - _Cláusula: ALC-T (AWS SAM); ETI (mínimo privilegio, advertencia de revisión profesional, vendor lock-in); OE3 (IaC desplegable); sec. 1.2 (resultados reproducibles)_

  - [ ] 19.2 Barandillas de alcance: nada se ejecuta, nada se refactoriza, nada sale a la red
    - Crear `skills/_test_support/test_scope_guardrails.py`: **Property 6 (cadena completa): el análisis es de solo lectura y no toca la red**: la cadena 01 a 05 sobre una copia del Monolito_Referencia deja los archivos bajo `app/` con el mismo hash antes y después (R29.3); se ejecuta con `socket.socket` sustituido y con un `aws` falso en el `PATH` que falla si se invoca, y termina bien (R29.4); el monolito cumple el mínimo de ALC-T: al menos 5 módulos, 20 endpoints y 4 tablas (R29.5).
    - **Property 15: La generación y la validación nunca producen efectos secundarios**: ningún Skill abre conexiones de base de datos, invoca la CLI de AWS ni ejecuta las pruebas, el script de datos o `sam local` generados (R7.4, R18.3, R18.5, R20.8, R29.4).
    - Verificar que la cadena no tiene dependencias de terceros: análisis AST de todos los `scripts/*.py` de los cinco Skills; solo importan la biblioteca estándar y módulos hermanos del propio Skill (P5, R25.2).
    - _Requirements: 4.1, 4.3, 7.4, 18.3, 18.5, 20.8, 25.2, 29.3, 29.4, 29.5_
    - _Cláusula: ALC-X (sin refactorización automática, sin migración de datos en producción, solo genera); ETI (privacy by design); ALC-T (monolito de referencia mínimo)_

  - [ ]* 19.3 Prueba de propiedad: ningún secreto llega a la salida generada
    - **Property 9: Ningún secreto llega jamás a la salida generada**
    - Crear `skills/_test_support/test_no_secrets_in_output.py`: con valores de secreto generados (clave de firma JWT, contraseña de base de datos) en el entorno, ninguno de los archivos escritos por los cinco Skills los contiene. Los ejemplos requeridos de R5.4 y R8.6 están en las tareas 7.2 y 10.5.
    - **Validates: Requirements 5.4, 8.6**
    - _Cláusula: ETI (secretos, mínimo privilegio)_

  - [ ] 19.4 Identificadores de brecha coherentes en toda la documentación
    - Ampliar `skills/_test_support/test_gap_matrix.py` (R19.3): todo `GAP-xx` citado en los `SKILL.md`, `README.md`, guías generadas, reportes del Validador y los scripts del Medidor existe en `docs/MATRIZ_BRECHAS.json` y su descripción asociada no la contradice (hoy GAP-01 y GAP-06 tienen significados distintos entre `GAP_ANALYSIS.md`, el Validador y el Analizador; con P-7 confirmada la fuente canónica es `GAP_ANALYSIS.md`).
    - Corregir en la documentación de los Skills cualquier cita contradictoria que la prueba encuentre.
    - _Requirements: 19.3_
    - _Cláusula: OE1 (Matriz de Brechas); PLA_

  - [ ] 19.5 Cinco Skills exactos, estructura de los `SKILL.md` y alineación con agentskills.io
    - Ampliar `skills/_test_support/test_skill_format.py`: exactamente cinco carpetas `skills/skill-0N-*` (R24.6; no hay sexto Skill); cada `SKILL.md` tiene las secciones "Cuándo activar este Skill", "Instrucciones para el agente", "Output generado" y "Limitaciones y restricciones de compatibilidad" (R24.2, T1); con `REQUIRE_SKILLS_REF=1` la ausencia de `skills-ref` falla en vez de omitir (R24.1); los comandos usan `<SKILL_DIR>` y no rutas del repositorio.
    - Verificar: `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q`.
    - _Requirements: 24.1, 24.2, 24.6_
    - _Cláusula: OE2 (alineación con el estándar abierto Agent Skills); ALC-T (cinco Skills con `SKILL.md`, scripts y plantillas)_

  - [ ] 19.6 Instalación desde `.kiro/skills/` y README con las dos vías
    - Ampliar `test_the_whole_chain_runs_from_the_installed_location` en `test_skill_format.py`: ejecutar la cadena 01 a 05 desde `.kiro/skills/` en un proyecto vacío, con una variante con `--generate all` (R24.7).
    - Verificar que `README.md` describe las dos vías (copiar la carpeta a `.kiro/skills/` o importar desde el repositorio de GitHub) y que ninguna tarea de este plan publica en el marketplace de Kiro.
    - _Requirements: 24.7_
    - _Cláusula: RES (Skills publicados como código abierto, instalables desde un repositorio de GitHub); sec. 1.2_

  - [ ] 19.7 Matriz de trazabilidad verificable
    - Crear `docs/TRAZABILIDAD.md` con la matriz "Por requisito" y "Por objetivo del anteproyecto" de `requirements.md` con los nombres reales de archivo y de función de prueba (R1 a R29) y una columna "Evidencia de usuario" para las sesiones de Kiro. Crear `skills/_test_support/test_traceability.py` (T4): cada R1 a R29 figura en la matriz y cada archivo y función de prueba citados existen por ruta y nombre. Si un archivo previsto cambió de nombre durante la construcción, la prueba obliga a actualizar la matriz.
    - Las filas de evaluación (R19.5 a R23 y R27) aún no tienen sus archivos: llevan la marca `PENDIENTE (tarea 28.2)` y la prueba solo exige que existan cuando `REQUIRE_EVAL_EVIDENCE=1`, variable que se activa en las tareas 28.2 y 29.
    - _Requirements: 26.3_
    - _Cláusula: todas (trazabilidad de los objetivos del anteproyecto a evidencia)_

  - [ ] 19.8 (apoyo) Integración continua por Skill y hooks de Kiro
    - Editar `.github/workflows/validate.yml`: matriz de cinco trabajos, uno por Skill, que ejecuta `python -m pytest -m skillNN -q` (R25.1, T3 d); conservar el trabajo completo, el servicio PostgreSQL y el paso "Versioned manifest is up to date".
    - Actualizar `.kiro/hooks/gap-coverage-check.json` para que lea también `docs/MATRIZ_BRECHAS.json` además de `GAP_ANALYSIS.md`.
    - Es una tarea de apoyo: no cumple por sí sola ninguna cláusula del anteproyecto y es la primera candidata a recortar si el tiempo aprieta.
    - _Requirements: 25.1, 26.6_
    - _Cláusula: FAS-3 (iteración independiente por Skill)_

  - [ ] 19.9 (apoyo) Bloques comunes sincronizados
    - Crear `skills/_test_support/test_common_blocks_in_sync.py` (D-2): las copias de los bloques `# BEGIN common:<nombre>` ... `# END common:<nombre>` (cargador de manifiesto tolerante a BOM, advertencia de revisión profesional, escritura de archivos) son idénticas entre los cinco scripts.
    - Tarea de apoyo, recortable: si se recorta, las copias se revisan a mano.
    - _Requirements: 1.3, 28.4_
    - _Cláusula: ETI_

- [ ] 20. Checkpoint - Congelación de los Skills
  - Con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes, y con Docker Desktop iniciado:
  - `python -m pytest -q -rs -rx` completo: sin fallos; exactamente 1 `xfail` (el contrato de revocación del Baseline, `experiment/treatment-3/tests/test_blacklist_contract.py`, que documenta código reutilizado) y las pruebas `postgres` ejecutadas (0 omitidas por causa de Docker).
  - Para cada Skill, `python -m pytest -m skill01 -q`, `-m skill02`, `-m skill03`, `-m skill04`, `-m skill05` en verde de forma aislada.
  - Cadena completa: `python -m pytest skills/skill-05-validator/scripts/tests/test_chain_default_layout.py skills/_test_support -q`.
  - `$env:REQUIRE_SKILLS_REF="1"; python -m pytest skills/_test_support/test_skill_format.py -q`. Con SAM CLI, `sam validate --lint --region us-east-1` sobre cada plantilla de la salida de la cadena completa.
  - Los cinco `docs/ITERACION_SKILL_0N.md` completos; los cinco `.kiro/specs/skill-0N-*` validados con `validate_spec_format`; `docs/SESIONES_KIRO.md` con las cinco filas (si falta alguna sesión de Kiro, avisar a Luis: no bloquea el congelado, pero sí el cierre del trabajo, tarea 29).
  - Commit y etiqueta: `git add <rutas de los cambios de las tareas 19.1 a 19.9>; git commit -m "chore(skills): cierre transversal y congelacion de los cinco Skills"; git tag -a skills-freeze-v1.0 -m "Skills 01 a 05 congelados antes de la evaluacion"`. (acción del usuario) `git push origin main --tags` y confirmar que CI queda verde.
  - A partir de esta etiqueta no se edita ningún archivo bajo `skills/` salvo un defecto que invalide una medición. Cualquier cambio de plantillas obliga a repetir MET-3 (tarea 27) y a regenerar T3 (tarea 21): se documenta en `docs/ITERACION_SKILL_0N.md` del Skill afectado, se crea una etiqueta nueva `skills-freeze-v1.1` y se avisa a Luis antes de seguir. La comprobación `git diff --stat skills-freeze-v1.0 -- skills` en las tareas 26 y 29 debe quedar vacía o explicada.
  - Preguntar a Luis si hay dudas.
  - _Requirements: 24, 25, 26.1, 26.2, 26.5, 26.6, 27.1, 28, 29_
  - _Cláusula: OG-1 (conjunto de Agent Skills); OE3; ALC-T_

- [ ] 21. Evaluación: sesión T3 y procedencia (E6; OE4-1, FAS-4; R23.3, R23.4)
  - [ ] 21.1 Preparar la copia limpia del Monolito_Referencia con los cinco Skills instalados
    - Crear `experiment/scripts/prepare_t3_workspace.py` y su prueba `experiment/scripts/tests/test_prepare_t3_workspace.py`: copia `monolith/` a `experiment/treatment-3/session-workspace/` excluyendo `serverless_taller/` (salida del Baseline) y `migration-manifest.json` (salida del Skill 01), instala en su `.kiro/skills/` los cinco Skills exactamente como están en la etiqueta `skills-freeze-v1.0` (`git archive` o `git show`, sin `.hypothesis` ni `__pycache__`) y escribe `T3_PROMPT.md` con el prompt que Luis aportó en la tarea 1.4 para el Baseline, de modo que ambos tratamientos reciban la misma instrucción. Por la decisión P-11 (resuelta), T3 es una sesión real de Kiro con los cinco Skills en `.kiro/skills/`; el repositorio no sustituye esa sesión por la ejecución manual de los scripts.
    - La prueba verifica: el hash de `app/` es el de `monolith/app`, no existe `serverless_taller`, los cinco Skills son iguales a los de la etiqueta y `T3_PROMPT.md` no está vacío ni contiene `PENDIENTE`.
    - Ampliar `skills/_test_support/test_experiment_record.py` con `REQUIRE_USER_EVIDENCE=1` para el prompt. Añadir `experiment/scripts/tests` a `testpaths` de `pytest.ini` (la tarea 22.1 lo confirma).
    - _Requirements: 20.5, 23.4_
    - _Cláusula: OE4 (mismo monolito de referencia y comparación Kiro sin Skills frente a Kiro con Skills); FAS-4_

  - [ ] 21.2 (acción del usuario) Ejecutar la sesión T3 en Kiro IDE y archivar su registro
    - Luis abre `experiment/treatment-3/session-workspace/` en Kiro IDE (versión que anota), pega el contenido de `T3_PROMPT.md` y deja que Kiro use los Skills. Es una sola ejecución por tratamiento (limitación declarada en el informe, R23.5).
    - Luis completa `experiment/treatment-3/SESSION_RECORD.md`: versión de Kiro, fecha, prompt, Skills activados en `.kiro/skills/` y lista de archivos producidos. Guarda la salida de Kiro en `experiment/treatment-3/session-workspace/` y la copia, sin editarla, a `experiment/treatment-3/output/` (salida de los Skills) y a las carpetas de handlers (`functions/`, `shared/`) que Kiro haya producido o reutilizado del Baseline. Cualquier edición manual posterior debe quedar anotada en el registro.
    - El agente verifica con `REQUIRE_USER_EVIDENCE=1 python -m pytest skills/_test_support/test_kiro_sessions_record.py -q` que el registro esté completo y no inventa su contenido. La decisión P-11 (resuelta) fija que T3 es una sesión real de Kiro: un registro de ejecución manual de scripts no cumple esta tarea.
    - _Requirements: 23.4_
    - _Cláusula: FAS-3, FAS-4 (sesión de prueba en Kiro y experimento comparativo); OE4_

  - [ ] 21.3 Procedencia de cada artefacto de T3 (E6)
    - Crear `experiment/scripts/build_provenance.py` y `experiment/scripts/tests/test_build_provenance.py` (árboles sintéticos): para cada archivo de T3 escribe `experiment/treatment-3/provenance.json` con `origin` en `skill_script` (su hash coincide con el que produce el script del Skill sobre el mismo manifiesto), `baseline_reused` (coincide con el del Baseline), `edited` (existe en el Baseline pero cambió; incluye `baseline_sha256`, `diff_sha256` y `diff_lines`) o `kiro_session` (otro archivo declarado en `SESSION_RECORD.md`), más el hash del commit.
    - Ejecutarlo sobre la salida real de T3 y verificar que `shared/db.py` figura como `edited` con la corrección declarada.
    - _Requirements: 20.10, 23.3_
    - _Cláusula: OE4 (procedencia de lo que produjeron los Skills frente a lo reutilizado); FAS-4_

  - [ ] 21.4 Commit de la salida de T3
    - `git add experiment/treatment-3/SESSION_RECORD.md experiment/treatment-3/provenance.json experiment/treatment-3/output experiment/treatment-3/session-workspace experiment/scripts docs; git commit -m "feat(experiment): salida y procedencia de la sesion T3"`. No incluir `serverless-output` ajenos ni credenciales: revisar con `git status` antes y buscar secretos con `git grep -n -i -E "(secret|password|AKIA)" -- experiment/treatment-3/output experiment/treatment-3/session-workspace`.
    - _Requirements: 23.3, 27.3_
    - _Cláusula: OE4_

- [ ] 22. Evaluación: medidor de cobertura funcional MET-1 (E2; OE4-2, MET-1; R20)
  - [ ] 22.1 Utilidades comunes de los medidores: bloque `run`, estados y escritura de resultados
    - Crear `experiment/scripts/run_info.py` con `run_block()` (hash del commit, fecha, versiones de Python, cfn-lint, SAM CLI o `null`, AWS CLI, Docker cliente y motor o `null` si `docker ps` falla, imagen de PostgreSQL_Prueba), los estados `medido`, `estimado`, `no medido` y `no aplicable` (este diseño no usa `estimado`; `no aplicable` solo lo usa MET-3 del Baseline cuando el intento no es factible, R22.20), y `write_result(path, payload)` (UTF-8 sin BOM, sangría de 2 espacios, orden de claves de "Data Models"). Solo biblioteca estándar.
    - Crear `experiment/scripts/tests/test_run_info.py`: el bloque `run` tiene los campos de R23.7 y el hash del commit; un resultado sin `run` falla la validación; `no medido` exige `reason`; `no aplicable` exige `reason` y la evidencia del intento (comando, salida y fecha) y no admite `percent`. Confirmar que `pytest.ini` incluye `experiment/scripts/tests` en `testpaths`; añadir el marcador `evaluation` a esas pruebas desde `conftest.py` raíz.
    - _Requirements: 22.20, 23.7, 27.3_
    - _Cláusula: OE4 (evaluación reproducible); sec. 1.2; sec. 6.5 (el resultado se registra por recurso); el estado `no aplicable` es decisión del usuario (P-11)_

  - [ ] 22.2 (rojo) Las ocho cifras, el umbral y la mejora relativa
    - Ampliar `skills/_test_support/generators.py` con `met1_figures()` (ocho conteos de 0 a 29 por tratamiento, Entorno y Variante, con estado `medido` o `no medido`) y `case_orders()` (permutaciones del orden de los casos).
    - Crear `experiment/scripts/tests/test_functional_figures.py` sobre `experiment/scripts/functional_figures.py`: `build_figures` devuelve siempre ocho filas en orden fijo con exactamente una `principal` (T3, Entorno_Entregado, `with_declared_corrections`), una `comparable` (Baseline, Entorno_Entregado, misma Variante) y seis de `control` (R20.16, R20.17); la cobertura se informa como "N de 29 (X %)" (R20.1).
    - **Property 34 (parte pura): La cobertura funcional es un conteo puro, consistente y determinista**: la cifra es el número de endpoints con verificación estática y dinámica verdaderas sobre el total; solo los que tienen las tres comprobaciones estáticas llegan a la dinámica; un endpoint que falla por diferencia modelo-esquema es no funcional en ese Entorno; dos ejecuciones sobre la misma entrada dan los mismos conteos.
    - **Property 40: Solo la cifra principal decide el umbral de MET-1**: `threshold_met` es verdadero si y solo si la principal es de al menos 25 de 29, y no cambia al modificar cualquiera de las otras siete.
    - **Property 42: La mejora relativa nunca divide por cero**: `(principal - comparable) / comparable * 100` si la comparable es mayor que 0; `None` con "cifra comparable 0" y diferencia absoluta en endpoints y puntos porcentuales si es 0.
    - Con algún `status` `no medido`, el resumen es `no medido`, conserva las cifras medidas y no calcula umbral, mejora ni `baseline_common_ge_t3` (R20.9). `baseline_common_ge_t3` es verdadero si la cifra 4 es mayor o igual que la 3.
    - _Requirements: 20.1, 20.7, 20.9, 20.11, 20.15, 20.16, 20.17, 23.13, 26.4_
    - _Cláusula: MET-1 (cobertura funcional superior al 85 %); OE4 (comparación cuantitativa)_

  - [ ] 22.3 (rojo) El Baseline no crea tablas y la regla de MET-1 no cambió después de fijarse
    - Crear `experiment/scripts/tests/test_baseline_creates_no_tables.py` (R20.14): análisis AST de `monolith/serverless_taller/functions/` y `shared/` sin llamadas a `create_all`, `create_table`, `drop_all` ni a Alembic. Si falla, la regla de MET-1 se revisa y se vuelve a fijar en un commit nuevo anterior a medir (avisar a Luis).
    - Crear `test_met1_rule_frozen.py` (R20.18): con un repositorio git temporal verifica la lógica (el hash de la sección "Regla de medición de MET-1 fijada antes de medir" no cambió después del commit registrado en `rule.commit`; el commit es anterior a la medición); con los resultados reales de MET-1, aplica la misma comprobación contra el historial real (se omite con motivo si aún no hay resultados).
    - _Requirements: 20.13, 20.14, 20.18_
    - _Cláusula: MET-1; OE4 (reglas fijadas antes de medir)_

  - [ ] 22.4 Casos funcionales de los 29 endpoints, datos de partida y resultado esperado del monolito
    - Crear `experiment/functional-cases/cases.json` con un caso por endpoint del manifiesto (`endpoint_id`, `handler_module`, `handler_function`, `event` de API Gateway, `auth`, `expected` con estado, subconjunto del cuerpo y campos volátiles ignorados), `functional-seed.json` (datos de partida únicos para SQLite del monolito y PostgreSQL_Prueba de los handlers) y `experiment/scripts/derive_expected_cases.py`, que ejecuta cada caso contra el Monolito_Referencia con el cliente de pruebas de Flask sobre SQLite con los mismos datos y escribe `expected.json` con el hash del monolito y de `migration-manifest.json`. Se ejecuta una vez y su salida se versiona; el Medidor no necesita Flask.
    - Crear `experiment/scripts/tests/test_functional_cases.py`: 29 casos, sus ids coinciden con los del manifiesto, `derive_expected_cases.py` es determinista (dos ejecuciones dan el mismo `expected.json`) y el hash del monolito coincide.
    - _Requirements: 20.3, 20.5_
    - _Cláusula: MET-1 (ejecución del handler con evento de API Gateway; resultado esperado derivado del monolito)_

  - [ ] 22.5 (rojo) Medidor con dos tratamientos, dos Entornos y dos Variantes; aislamiento por caso
    - Crear `experiment/scripts/tests/test_measure_functional_coverage.py`, con un árbol de handlers sintético para las pruebas sin Docker: las tres comprobaciones estáticas por endpoint con la línea de evidencia, y solo los que pasan las tres llegan a la dinámica (R20.2); ejecución con evento de API Gateway y comparación de estado y cuerpo (R20.3, `postgres`); funcional solo si pasa estática y dinámica (R20.4); mismos procedimiento, hash del monolito, imagen y casos para ambos tratamientos, que difieren solo en esquema y datos del Entorno (R20.5); el esquema de T3 en el Entorno_Entregado y el de ambos en el Entorno_Común viene de la revisión de Alembic del Skill 02 aplicada sin editar (`alembic_revision_sha256` y `schema_fingerprint` iguales) y se cargan los mismos datos de partida (R20.6, `postgres`); la medición no usa recursos de AWS (con `aws` falso, cero llamadas, R20.8); un endpoint que falla por diferencia modelo-esquema es no funcional en ese Entorno y deja `schema_diff` sin tocar esquema ni handler (R20.15, `postgres`); cada archivo por tratamiento tiene exactamente cuatro `runs` (R20.12, R20.17); el Baseline en el Entorno_Entregado parte de una base sin tablas ni datos y se aborta una ejecución con la base mal preparada (R20.13).
    - Crear `test_functional_isolation.py` (marcador `postgres`): **Property 43: Cada ejecución de MET-1 parte de una base aislada, y el Baseline entregado parte de una base sin tablas ni datos**: con `case_orders()` y repeticiones, el resultado de cada endpoint es el mismo que ejecutado solo, porque cada caso parte de una copia nueva de la base de la ejecución (`CREATE DATABASE ... TEMPLATE`); en el Baseline entregado la base no contiene tablas, secuencias ni datos antes de cada caso (R20.11, R20.12, R20.13).
    - Sin motor de Docker ni `POSTGRES_TEST_URL`, las pruebas `postgres` se omiten con el motivo de R7.9 y el Medidor informa `no medido` para las ocho cifras (R20.9).
    - _Requirements: 20.2, 20.3, 20.4, 20.5, 20.6, 20.8, 20.9, 20.11, 20.12, 20.13, 20.15_
    - _Cláusula: MET-1; OE4 (mismo procedimiento para Baseline y T3); OG (persistencia ejercitada por la medición)_

  - [ ] 22.6 Constructor de Entornos (`environments.py`)
    - Crear `experiment/scripts/environments.py`: `EnvironmentBuilder` prepara cada ejecución en una base nueva `entorno_<tratamiento>_<entorno>_<variante>_<id>` con `CREATE DATABASE ... TEMPLATE template0` en PostgreSQL_Prueba (fixture de la tarea 2.2); con esquema, aplica `upgrade head` con la revisión `versions/0001_initial.py` de la salida de T3 del Skill 02 copiada byte a byte (registra `alembic_revision_sha256`) y carga `functional-seed.json` con SQLAlchemy Core; sin esquema, no ejecuta sentencias y comprueba que el catálogo no tiene tablas, secuencias ni tipos propios (si los tiene, aborta la ejecución); calcula `schema_fingerprint` (SHA-256 del catálogo canónico: tablas, columnas con tipo y nulabilidad, claves primarias y foráneas, ordenadas); crea una base de caso con `CREATE DATABASE caso_<n> TEMPLATE <base de la ejecución>` y la elimina al terminar.
    - Verificar: `python -m pytest experiment/scripts/tests/test_functional_isolation.py -q -rs` con Docker iniciado.
    - _Requirements: 20.6, 20.11, 20.12, 20.13_
    - _Cláusula: MET-1; OE4_

  - [ ] 22.7 Arnés de handlers (`handler_harness.py`)
    - Crear `experiment/scripts/handler_harness.py`: importa el handler en un subproceso con `DATABASE_URL` hacia la base del caso, `JWT_SECRET_KEY` de prueba y dobles de `boto3` para S3, DynamoDB y SES (H-13); invoca `handler(event, None)` y devuelve estado y cuerpo como JSON; un error de importación o una excepción se registra como fallo del caso con su `traceback`; un error de PostgreSQL registra clase y mensaje y, en `with_declared_corrections`, `schema_diff` (tablas y columnas de `Base.metadata` del handler que faltan o difieren en el catálogo). Aplica `experiment/results/handler-corrections.json` en una copia temporal del árbol de handlers para la Variante `with_declared_corrections`. Nunca modifica el esquema ni el handler del tratamiento.
    - _Requirements: 20.3, 20.15, 20.10_
    - _Cláusula: MET-1; OE4_

  - [ ] 22.8 Medidor `measure_functional_coverage.py` y resumen de las ocho cifras
    - Crear `experiment/scripts/measure_functional_coverage.py` (`--treatment baseline|t3`): verificación estática por AST con la evidencia de cada comprobación, verificación dinámica por Entorno y Variante, clasificación `funcional = estática y dinámica`, procedencia por endpoint desde `provenance.json` (`skill`, `kiro_session` o `baseline_reused`, R20.10), bloque `run`, `rule.commit` y `rule.section_sha256` de la regla fijada (tarea 3, commit B), `corrections.diff_sha256` y `functional-coverage-<tratamiento>.json` con exactamente cuatro entradas en `runs` (formato de "Data Models"). Si PostgreSQL_Prueba no está disponible, cada ejecución queda `no medido` con `reason` y no se estima nada.
    - Completar `experiment/scripts/functional_figures.py` como programa: lee los dos archivos y escribe `functional-coverage-summary.json` con las ocho cifras, `threshold_met_on_principal`, `improvement` y `baseline_common_ge_t3`; no contiene mediciones nuevas.
    - Verificar: `python -m pytest experiment/scripts/tests -q -rs`.
    - _Requirements: 20.1, 20.2, 20.3, 20.4, 20.7, 20.9, 20.10, 20.16, 20.17, 20.18_
    - _Cláusula: MET-1 (cobertura funcional); OE4_

  - [ ] 22.9 Medir MET-1 y archivar los resultados (requiere Docker iniciado, tarea 1.2)
    - Con Docker Desktop iniciado y `docker ps` sin error: `python experiment/scripts/measure_functional_coverage.py --treatment baseline`, luego `--treatment t3`, luego `python experiment/scripts/functional_figures.py`. Los resultados quedan en `experiment/results/functional-coverage-baseline.json`, `-t3.json` y `functional-coverage-summary.json`.
    - Si el motor no responde, el agente se detiene y pide a Luis iniciarlo; no deja la métrica `no medido` sin avisar. No se editan handlers, esquema ni casos para mejorar una cifra (R20.15). La cifra que salga se informa tal cual, incluida la de un Baseline en 0.
    - Verificar: `python -m pytest experiment/scripts/tests/test_met1_rule_frozen.py -q` contra los resultados reales; `git add experiment/results experiment/functional-cases; git commit -m "feat(experiment): resultados de MET-1 en dos entornos y dos variantes"`.
    - _Requirements: 20.1, 20.7, 20.9, 20.16, 20.17, 20.18, 27.3_
    - _Cláusula: MET-1 (umbral superior al 85 %); OE4_

  - [ ] 22.10 Comandos exactos de MET-1 en `experiment/REPRODUCIR.md`
    - Completar la sección de MET-1 de `REPRODUCIR.md` (tarea 2.9) con los comandos de la tarea 22.9 desde un clon limpio, la precondición de Docker Desktop y `docker ps`, y la imagen fijada.
    - _Requirements: 20.19, 27.2_
    - _Cláusula: OE4; sec. 1.2_

- [ ] 23. Evaluación: medidor de esfuerzo residual MET-2 (E3; OE4-2, MET-2; R21)
  - [ ] 23.1 (rojo) Cálculo del esfuerzo residual, cotas, umbral y rúbrica congelada
    - Crear `experiment/scripts/tests/test_measure_residual_effort.py`: la Cifra_Principal pondera `cerrada` 0 %, `parcial` 50 % y `sin_automatizar` 100 % (R21.3); las dos Cotas con `parcial` al 100 % y al 0 % se informan siempre junto a la principal (R21.4); la reducción `(Esfuerzo_Baseline - Esfuerzo_T3) / Esfuerzo_Baseline * 100` se calcula para la principal y cada Cota y el umbral de 60 % (14,7 días-persona o menos) se evalúa solo sobre la principal (R21.5); si solo la Cota optimista alcanza el umbral, el resultado lo declara y no marca cumplido (R21.6); el Baseline recibe `sin_automatizar` en las 14 brechas (36,75), con la misma rúbrica y ponderaciones que T3 (R21.7) y la diferencia con el rango de 37 a 40 informada (R21.8); una brecha `cerrada` se baja a `parcial` si su prueba verificadora no pasó o depende de código reutilizado del Baseline (R21.10, D-8), citando `experiment/treatment-3/tests/test_blacklist_contract.py` para GAP-03.
    - **Property 35: El esfuerzo residual es una función monótona y acotada del estado de las brechas**: con `gap_status_vectors()` (se añade a `generators.py`), la principal es 0 con todo `cerrada` y 36,75 con todo `sin_automatizar`; mejorar el estado de una brecha nunca la aumenta; Cota optimista menor o igual que principal menor o igual que Cota conservadora; ninguna brecha cuyo único artefacto depende de código del Baseline con contrato incompatible queda `cerrada`.
    - Crear `test_rubric_frozen.py` (R21.9): con un repositorio git temporal verifica que el hash del commit de la rúbrica guardado en el resultado coincide con el historial y que `rubric.json` no cambió después; con el resultado real, la misma comprobación contra el commit B de la tarea 3 (se omite con motivo si aún no hay resultado).
    - _Requirements: 21.2, 21.3, 21.4, 21.5, 21.6, 21.7, 21.8, 21.9, 21.10, 21.11, 26.4_
    - _Cláusula: MET-2 (esfuerzo residual con reducción de al menos 60 %); FAS-1 (rúbrica); OE4_

  - [ ] 23.2 Medidor `measure_residual_effort.py`
    - Crear `experiment/scripts/measure_residual_effort.py`: lee `gap-coverage.json` de T3 y el informe JUnit de las pruebas verificadoras, confirma `cerrada` solo si todas pasaron y el artefacto no es código reutilizado del Baseline, calcula la Cifra_Principal, las dos Cotas y las reducciones, asigna `sin_automatizar` a las 14 brechas del Baseline, y escribe `experiment/results/residual-effort.json` con bloque `run`, el hash y el commit de la rúbrica, los estados efectivos y los motivos de rebaja (formato de "Data Models").
    - Verificar: `python -m pytest experiment/scripts/tests/test_measure_residual_effort.py experiment/scripts/tests/test_rubric_frozen.py -q`.
    - _Requirements: 21.2, 21.3, 21.4, 21.5, 21.7, 21.10_
    - _Cláusula: MET-2; OE4_

  - [ ] 23.3 Medir MET-2 sobre T3 y archivar el resultado
    - Ejecutar el Skill 05 sobre la salida de T3 (`python skills/skill-05-validator/scripts/validate_infrastructure.py --manifest experiment/treatment-3/output/migration-manifest.json --workspace experiment/treatment-3/output --generate all`) para obtener el `gap-coverage.json` de T3; ejecutar las pruebas verificadoras listadas en él con `python -m pytest <pruebas> --junitxml=experiment/results/t3-verifying-tests.xml`; ejecutar `python experiment/scripts/measure_residual_effort.py`.
    - Informar el resultado tal cual: si la Cifra_Principal supera 14,7 días-persona, el umbral no se declara cumplido (R21.6) y se anota qué brechas lo impiden. No se edita la rúbrica ni los estados para mejorar la cifra. Completar la sección de MET-2 de `experiment/REPRODUCIR.md` con estos comandos (R27.2).
    - `git add experiment/results experiment/REPRODUCIR.md; git commit -m "feat(experiment): resultados de MET-2 con cifra principal y cotas"`.
    - _Requirements: 21.3, 21.4, 21.5, 21.6, 21.9, 27.2, 27.3_
    - _Cláusula: MET-2 (reducción de al menos 60 % del esfuerzo residual); OE4_

- [ ] 24. Evaluación: informe comparativo (E5) con MET-1 y MET-2 (OE4-1, MET-4; R23)
  - [ ] 24.1 (rojo) Reglas del informe: etiquetas, umbrales, ocho cifras y declaraciones obligatorias
    - Crear `experiment/scripts/tests/test_build_report.py` sobre resultados sintéticos y `experiment/scripts/build_report.py`:
    - **Property 33: El informe de evaluación nunca declara más de lo que midió**: un umbral se declara cumplido solo si la métrica es `medido` y el valor lo supera; con `no medido` (por ejemplo, PostgreSQL_Prueba sin motor de Docker para MET-1, o autorización o SAM CLI ausentes para MET-3) el informe lista qué falta y no declara el umbral (R20.9, R23.2); MET-2 siempre con Cifra_Principal y las dos Cotas, y con "solo la Cota optimista alcanza" declarado sin cumplir (R21.6, R23.8); MET-3 con y sin la exclusión de plantillas que exigen imagen y con la sensibilidad que excluye fallas externas (R23.8); MET-3 del Baseline con un intento no factible se muestra `no aplicable` con el motivo exacto y la evidencia del intento, nunca como 0 %, sin calcular la mejora relativa, y el umbral de MET-3 se evalúa solo sobre la tasa de T3 (R22.20, R22.21, R23.14).
    - **Property 41: El informe publica siempre las ocho cifras y declara lo que implican**: una sola tabla con las ocho cifras en orden fijo (una principal, una comparable, seis de control), sin omitir la menos favorable; la explicación de qué mide cada Entorno; la declaración de que el Baseline en el Entorno_Común puede igualar a T3; y, si la cifra 4 es mayor o igual que la 3, la declaración expresa que atribuye la diferencia en el Entorno_Entregado a la infraestructura de base de datos y no al código de los handlers (R23.9, R23.10, R23.11, R23.12).
    - **Property 42 (parte del informe): La mejora relativa nunca divide por cero**: con comparable 0, "mejora relativa no definida (cifra comparable 0)" y diferencia absoluta en endpoints y puntos porcentuales; nunca un cociente, infinito ni porcentaje inventado (R23.13); lo mismo para MET-3 cuando la tasa medida del Baseline es 0: diferencia en puntos porcentuales y "mejora relativa no definida (tasa comparable 0)" (R23.15).
    - Otras comprobaciones de contenido: tabla Baseline frente a T3 de las tres métricas con valor, umbral y mejora relativa, cada valor marcado `medido`, `estimado` o `no medido` (R23.1); tabla de procedencia por artefacto de T3 (R23.3); limitaciones (una ejecución por tratamiento, un investigador, Baseline no re-ejecutado, handlers de T3 reutilizados del Baseline, servicios de AWS simulados en la verificación dinámica) (R23.5); las cifras de Claude citadas tal como las declara el anteproyecto, con su procedencia (Informe_Claude fuera del repositorio, modelo declarado por el usuario, 13,8 %, "aproximadamente 15-20 %" y 78 gaps del informe) sin modificar ninguna cifra del anteproyecto (R19.6); las métricas de `measure_coverage.py` (tiempo, intervenciones, anti-patrones, páginas) como complementarias y no como criterio (R23.6); versiones y hash del commit (R23.7); el 62 % como promedio ponderado por capas (R20.7); MET-3 del Baseline medido con el procedimiento de empaquetado usado o `no aplicable` con su motivo y su evidencia, con la declaración de que produce `serverless.yml` y no una Plantilla_SAM (R22.17, R22.20, R23.14).
    - _Requirements: 19.6, 20.7, 20.9, 21.6, 22.17, 22.20, 22.21, 23.1, 23.2, 23.3, 23.5, 23.6, 23.7, 23.8, 23.9, 23.10, 23.11, 23.12, 23.13, 23.14, 23.15_
    - _Cláusula: OE4 (comparación cuantitativa y tabulación de la mejora relativa); MET-1, MET-2, MET-3; sec. 6.5_

  - [ ] 24.2 Generador del informe `build_report.py` (E5)
    - Crear `experiment/scripts/build_report.py`: lee `experiment/results/*.json`, `provenance.json` y `SESSION_RECORD.md` y escribe `experiment/EVALUATION_REPORT.md` en español con las trece reglas de E5 de `design.md`. Las figuras de MET-1 salen de `functional_figures.build_figures` sin reordenar. Una métrica sin archivo de resultados aparece `no medido` con su motivo; MET-3 del Baseline lee el bloque `baseline` de `deployability.json` y aparece `medido` o `no aplicable` con su motivo y su evidencia (reglas 12 y 13 de E5). El texto "cumple el umbral" solo se escribe con los criterios de la Property 33.
    - Verificar: `python -m pytest experiment/scripts/tests/test_build_report.py -q`.
    - _Requirements: 23.1, 23.2, 23.3, 23.5, 23.6, 23.7, 23.8, 23.9, 23.13, 23.14, 23.15_
    - _Cláusula: OE4; MET-4 (tabular y calcular la mejora relativa)_

  - [ ] 24.3 Generar el informe parcial con MET-1 y MET-2 medidos
    - Ejecutar `python experiment/scripts/build_report.py`. MET-3 aparece `no medido` con el motivo "pendiente de la tarea 27" (se mide al final, tras congelar los Skills). Revisar que ninguna cifra desfavorable se oculte ni se reordene.
    - `git add experiment/EVALUATION_REPORT.md; git commit -m "docs(experiment): informe de evaluacion parcial con MET-1 y MET-2"`.
    - _Requirements: 23.1, 23.2, 23.9_
    - _Cláusula: OE4_

- [ ] 25. Evaluación: preparación del medidor de desplegabilidad MET-3 (E4; OE4-2, MET-3, ALC-S, ALC-X; R22)
  - [ ] 25.1 (acción del usuario) Confirmar y registrar la Autorización_Despliegue
    - El agente crea `experiment/DEPLOY_AUTHORIZATION.md` con los términos de P-6: cuenta de AWS 123677442970, región us-east-1, uso exclusivo para medir MET-3, simulacro previo sin llamadas a AWS, lista de recursos con costo y estimación por hora y total, despliegue sin nueva autorización mientras el total no supere 10 USD y confirmación del usuario si lo supera, borrado de toda la infraestructura el mismo día con `cleanup_infrastructure.ps1` y verificación de que no quedan stacks `kiro-migration` ni bucket `kiro-lambda-code-*`, y la fecha de registro (la del día en que se crea). Anota también que el intento de medir MET-3 del Baseline (R22.17, P-11) forma parte de MET-3: se hace en la misma cuenta y región, con el mismo simulacro, el tope de 10 USD compartido con T3 (la estimación suma ambos despliegues) y el borrado el mismo día que T3.
    - Luis lee el documento y confirma que sigue vigente (o lo corrige). Sin esta confirmación el Medidor informa MET-3 "no medida" (R22.2).
    - Crear `experiment/scripts/tests/test_deploy_authorization.py`: el archivo contiene la cuenta, la región, el tope de 10 USD, las condiciones de los criterios 5 a 9, la mención del intento sobre el Baseline con el tope compartido y una fecha `AAAA-MM-DD`.
    - _Requirements: 22.1, 22.2, 22.18_
    - _Cláusula: ALC-S (acceso a una cuenta de AWS para validar la desplegabilidad); ALC-X (entorno controlado); ETI (costos operativos no anticipados); MET-3_

  - [ ] 25.2 Plan de despliegue, denominador y tarifas con fuente
    - Crear `experiment/treatment-3/deploy-plan.json` (formato de "Data Models"): `project_prefix: kiro-migration`, bucket `kiro-lambda-code-<cuenta>-<n>` y, en el orden de las guías de despliegue de los Skills, los stacks de VPC, RDS, SSM, authorizer, S3, función prefirmada, observabilidad y API de la fase final, cada uno con plantilla, `build`, capacidades, parámetros con su origen (literal, variable de entorno o salida de un stack anterior) y `requires_container_image`. El denominador incluye todas las plantillas que los Skills generan para el Monolito_Referencia; las que exigen imagen de contenedor (Fargate, App Runner) se validan de forma estática y se despliegan solo con imagen parametrizada (el Monolito_Referencia no las genera, R22.14, R22.15). Las fases 0 a N-1 se declaran no desplegadas (R22.16). La decisión P-8 (confirmada) no cambia el plan: el monolito no se aloja. La clave `baseline_stack` del plan y las tarifas de los recursos con costo de la Plantilla_Baseline_Empaquetada las añade la tarea 25.10 si el empaquetado produce una plantilla (D-21).
    - Crear `experiment/cost-rates.json` con las tarifas por hora de NAT Gateway, Aurora Serverless v2, RDS Proxy y los demás recursos con costo del plan, cada una con la fuente (URL de la página oficial de precios de AWS) y la fecha de consulta. Consultar la página oficial; no inventar valores. Si una tarifa no se puede verificar, marcarla `no verificada` y avisar a Luis.
    - Crear `experiment/scripts/tests/test_deploy_plan.py`: el orden de los stacks coincide con el de las guías y con `experiment/treatment-3/tests/test_stack_order.py`; cada plantilla del plan existe en la salida de la cadena y pasa cfn-lint; las tarifas tienen fuente y fecha.
    - _Requirements: 22.7, 22.10, 22.14, 22.15, 22.16, 22.17_
    - _Cláusula: MET-3 (recursos del template SAM que se despliegan); ETI (costos); ALC-X_

  - [ ] 25.3 (rojo) Protocolo del Medidor con `aws` y `sam` simulados
    - Crear `experiment/scripts/tests/test_measure_deployability.py` con ejecutables falsos `aws`, `sam` y `serverless` al inicio del `PATH` que registran cada llamada y devuelven respuestas de ejemplo (fixture en `skills/_test_support/fake_cli.py`): sin Autorización_Despliegue vigente, cero llamadas que creen, modifiquen o eliminen recursos y MET-3 queda "no medida", sin estimarla a partir de cfn-lint ni de `sam validate` (R22.2); sin SAM CLI o con una plantilla que no pasa `sam validate --lint`, termina sin desplegar con el motivo y las instrucciones de instalación (R22.4); cuenta o región distintas de 123677442970 y us-east-1, termina sin crear (R22.5); el simulacro precede a cualquier despliegue, no invoca la CLI de AWS y, si falla, no se despliega (R22.6); la lista de recursos con costo y la estimación por hora y total, con fuente y fecha de tarifas, se presentan antes de desplegar (R22.7); con total de hasta 10 USD despliega sin pedir autorización nueva y con más espera la confirmación (R22.8); la limpieza se ejecuta el mismo día aunque falle el despliegue y verifica que no quedan stacks `kiro-migration` ni bucket `kiro-lambda-code-*` (R22.9); el primer intento es una sola pasada en el orden del plan, sin editar archivos y con solo los parámetros declarados, y registra los valores suministrados (R22.10).
    - Reglas de conteo y de intento sobre el Baseline (R22.11 a R22.21): la unidad es el recurso lógico tras la transformación SAM; un recurso no creado por fallo previo o reversión cuenta como no desplegado; una causa externa (cuota, permisos, colisión de nombre) cuenta como no desplegado, se anota aparte y se informa la sensibilidad que la excluye; las plantillas con imagen de contenedor se validan de forma estática y su exclusión se declara con la tasa con y sin ella; las fases no desplegadas se declaran; el Baseline se intenta medir con el mismo protocolo sobre la Plantilla_Baseline_Empaquetada y suma su estimación de costo a la de T3 bajo el mismo tope de 10 USD (R22.17, R22.18, con `serverless`, `aws` y `sam` simulados); un intento no factible es `no aplicable` con motivo y evidencia, nunca 0 % (R22.20); el umbral de 80 % se aplica solo a la tasa de T3 (R22.21). Las pruebas del empaquetado propiamente dicho están en la tarea 25.9.
    - _Requirements: 22.2, 22.4, 22.5, 22.6, 22.7, 22.8, 22.9, 22.10, 22.11, 22.12, 22.13, 22.14, 22.15, 22.16, 22.17, 22.18, 22.20, 22.21_
    - _Cláusula: MET-3 (primer intento sin modificación manual); FAS-1 y sec. 6.5 (baseline con tasa de desplegabilidad y tabulación sin Skills frente a con Skills); ALC-X; ETI_

  - [ ]* 25.4 Prueba de propiedad: la contabilidad de despliegue nunca infla el éxito
    - **Property 36: La contabilidad de despliegue nunca cuenta dos veces ni infla el éxito**
    - Añadir `deployment_outcomes()` a `skills/_test_support/generators.py` y la prueba a `test_measure_deployability.py`: la tasa es desplegados entre total y está en [0, 1]; un recurso no creado por fallo previo o reversión cuenta como no desplegado; excluir fallas externas o plantillas con imagen nunca reduce la tasa informada respecto de la que se declara al lado; más recursos fallidos nunca elevan la tasa. Los ejemplos requeridos de R22.11 a R22.15 están en la tarea 25.3.
    - **Validates: Requirements 22.5, 22.6, 22.8, 22.11, 22.12, 22.13, 22.15**
    - _Cláusula: MET-3_

  - [ ]* 25.5 Prueba de propiedad: el despliegue solo se relaja con autorización explícita
    - **Property 37: El despliegue y el control de costo solo se relajan con autorización explícita**
    - En `test_measure_deployability.py`, con estados de autorización, cuenta, región y costos generados: no se crea ningún recurso sin autorización vigente para la cuenta y la región activas, y el despliegue continúa sin pedir confirmación solo si la estimación es menor o igual a 10 USD. Los ejemplos requeridos de R22.2 y R22.8 están en la tarea 25.3.
    - **Validates: Requirements 22.2, 22.8**
    - _Cláusula: MET-3; ETI_

  - [ ] 25.6 Medidor `measure_deployability.py` (E4)
    - Crear `experiment/scripts/measure_deployability.py` con el protocolo de `design.md`: leer la autorización, `sam --version` y `sam validate --lint` de cada plantilla, `aws sts get-caller-identity` (cuenta y región), simulacro (`--dry-run` propio y `experiment/treatment-3/redeploy_all.ps1 -DryRun`, sin llamadas a AWS), lista de recursos con costo con `cost-rates.json`, primera pasada con `sam deploy --template-file ... --stack-name ... --s3-bucket kiro-lambda-code-<cuenta>-<n> --capabilities CAPABILITY_IAM --no-confirm-changeset --parameter-overrides ...`, registro de eventos de cada stack (estado final e instante por recurso), limpieza con `experiment/treatment-3/cleanup_infrastructure.ps1`, verificación de que no quedan recursos, y cálculo de la Tasa_Desplegabilidad con sus variantes. Escribe `experiment/results/deployability.json` (formato de "Data Models"). Modos: `--dry-run` (no toca AWS) y `--deploy` (solo con la orden explícita de Luis). Añadir `--treatment baseline` (D-21, P-11 resuelta): lee `experiment/results/baseline-packaging.json` que escribe `package_baseline.py` (tarea 25.10) y aplica a la Plantilla_Baseline_Empaquetada el mismo protocolo que a T3 (autorización, `sam validate --lint`, cuenta y región, simulacro, estimación de costo sumada a la de T3 bajo el tope de 10 USD, primer intento en una sola pasada, eventos por recurso, nombre de stack con prefijo `kiro-migration-baseline` y limpieza el mismo día); escribe el bloque `baseline` de `deployability.json` (formato de "Data Models") con `status` `medido`, `no aplicable` (con `reason` y `attempt.evidence`, sin `rate`) o `no medido`. El umbral de 80 % se evalúa solo sobre la tasa de T3 (`threshold_applies_to: t3`).
    - Verificar: `python -m pytest experiment/scripts/tests/test_measure_deployability.py -q`.
    - _Requirements: 22.2, 22.4, 22.5, 22.6, 22.7, 22.8, 22.9, 22.10, 22.11, 22.12, 22.13, 22.17, 22.18, 22.20, 22.21_
    - _Cláusula: MET-3 (desplegabilidad con `sam deploy`); FAS-1 y sec. 6.5 (baseline con tasa de desplegabilidad); OE4_

  - [ ] 25.7 Comandos, permisos IAM, costo y limpieza de MET-3 en `REPRODUCIR.md`
    - Completar la sección de MET-3 de `experiment/REPRODUCIR.md`: instalación de SAM CLI y comprobación `sam --version` (R22.3), comandos exactos de `measure_deployability.py --dry-run` y `--deploy`, cuenta necesaria, permisos IAM, región, estimación de costo con la fuente y el procedimiento de limpieza (R27.4). Incluir el intento sobre el Baseline: instalación del CLI de Serverless compatible con `frameworkVersion: '3'` (con la advertencia de que puede exigir cuenta o licencia), los comandos exactos de `package_baseline.py` y de `measure_deployability.py --treatment baseline --dry-run` y `--deploy`, el tope de 10 USD compartido con T3 y el significado de `no aplicable`.
    - _Requirements: 22.3, 22.17, 22.18, 22.19, 22.20, 27.2, 27.4_
    - _Cláusula: OE4; ALC-S; sec. 1.2 (reproducible)_

  - [ ] 25.8 Simulacro local sin llamadas a AWS
    - Con el ejecutable `aws` falso en el `PATH` (registro de llamadas), ejecutar `python experiment/scripts/measure_deployability.py --dry-run` (y, si 25.10 produjo una plantilla, `--treatment baseline --dry-run`) y `powershell -File experiment/treatment-3/redeploy_all.ps1 -DryRun`; comprobar que terminan bien, que el registro de llamadas a `aws` está vacío y que se imprimen la lista de recursos con costo y la estimación por hora y total. Anotar la estimación en `experiment/results/deployability-dryrun.json` (no es la medición).
    - _Requirements: 22.6, 22.7_
    - _Cláusula: MET-3; ETI (costos)_

  - [ ] 25.9 (rojo) Intento sobre el Baseline: empaquetado sin modificar sus archivos, tiempo acotado y `no aplicable` con evidencia
    - Crear `experiment/scripts/tests/test_package_baseline.py` con un ejecutable `serverless` falso al inicio del `PATH` (fixture `skills/_test_support/fake_cli.py` de la tarea 25.3) y una copia sintética del árbol del Baseline: (a) el hash del árbol de `monolith/serverless_taller/` es el mismo antes y después, y la salida del empaquetado queda solo en la carpeta de trabajo (R22.17); (b) con un `serverless package` que produce una plantilla CloudFormation, `experiment/results/baseline-packaging.json` registra la ruta de la plantilla, el comando, la salida, el código de salida, la fecha y el tiempo empleado; (c) con el CLI de Serverless ausente, con un error de cuenta o de licencia, con un fallo de empaquetado por causas ajenas a las plantillas o con el tiempo agotado, el resultado es `no aplicable` con el motivo exacto y la evidencia (comando, salida y fecha), sin `percent` y nunca 0 % (R22.19, R22.20); (d) el tiempo máximo es un parámetro con valor por defecto de 4 horas y la prueba lo agota con un reloj simulado; (e) el empaquetado no crea, modifica ni elimina recursos de AWS (el `aws` falso no registra llamadas de escritura; las lecturas para resolver `${ssm:...}` se permiten y se registran).
    - **Property 33 (parte del intento sobre el Baseline)**: la prueba (c) verifica que ningún resultado `no aplicable` se expresa como 0 % ni lleva mejora relativa; el resto de la propiedad está en la tarea 24.1.
    - Rojo esperado: falla porque `experiment/scripts/package_baseline.py` no existe.
    - _Requirements: 22.17, 22.19, 22.20, 22.21_
    - _Cláusula: MET-3; FAS-1 (sec. 6.4: el baseline incluye la tasa de desplegabilidad); sec. 6.5 (tabular sin Skills frente a con Skills); decisión P-11_

  - [ ] 25.10 Empaquetar el Baseline en una copia de trabajo y registrar el resultado (`package_baseline.py`)
    - Crear `experiment/scripts/package_baseline.py` (solo biblioteca estándar) según D-21 y la tabla de E4 de `design.md`: copia `monolith/serverless_taller/` a `experiment/results/baseline-work/` (carpeta fuera del control de versiones: añadirla a `.gitignore`), registra el hash del árbol original antes y después, ejecuta `serverless package` (o el procedimiento equivalente que documente) con un tiempo máximo de 4 horas de trabajo y escribe `experiment/results/baseline-packaging.json` con la plantilla obtenida o, si no es factible, `no aplicable` con el motivo exacto y la evidencia (comando, salida, código de salida y fecha).
    - Ejecutarlo una vez sobre el Baseline real. Si el CLI de Serverless falta, el agente no lo instala: se detiene y pide a Luis (acción del usuario) que decida si instala el CLI compatible con `frameworkVersion: '3'`. Si Luis decide no instalarlo, si el CLI exige cuenta o licencia, o si el empaquetado obliga a editar archivos del Baseline, el resultado es `no aplicable` con ese motivo y la tarea termina. Si el empaquetado necesita valores para las variables `${ssm:...}`, se suministran como parámetros con valores de prueba registrados, y todo recurso que ello cree en la cuenta se borra en la limpieza de la tarea 27.3.
    - Si hay plantilla: añadir `baseline_stack` a `experiment/treatment-3/deploy-plan.json` (nombre con prefijo `kiro-migration-baseline`, ruta de la plantilla, `requires_container_image: false`), añadir a `experiment/cost-rates.json` las tarifas con fuente y fecha de los recursos con costo de la plantilla, y ampliar `experiment/scripts/tests/test_deploy_plan.py` (tarea 25.2): el stack del Baseline lleva el prefijo y su plantilla existe y pasa `sam validate --lint` o se registra por qué no.
    - Registrar en la respuesta el tiempo empleado y el resultado (plantilla obtenida o `no aplicable`). No editar ningún archivo del Baseline para que el empaquetado funcione.
    - Verificar: `python -m pytest experiment/scripts/tests/test_package_baseline.py experiment/scripts/tests/test_deploy_plan.py -q`; `git status` sin cambios bajo `monolith/serverless_taller/`.
    - _Requirements: 22.17, 22.18, 22.19, 22.20_
    - _Cláusula: MET-3; FAS-1 (sec. 6.4); sec. 6.5; ETI (costos); decisión P-11_

- [ ] 26. Checkpoint - Antes de medir MET-3
  - Con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes: `python -m pytest experiment -q` y `python -m pytest -q` completo sin fallos y con 1 `xfail` (contrato de revocación del Baseline).
  - `git diff --stat skills-freeze-v1.0 -- skills` vacío o explicado. Si cambió una plantilla, T3 y MET-3 se repiten con la etiqueta nueva y Luis debe saberlo ahora.
  - Comprobar: `experiment/DEPLOY_AUTHORIZATION.md` presente con fecha, `sam --version` y `aws --version` correctos, `aws sts get-caller-identity` y región activa coinciden con 123677442970 y `us-east-1` (solo lecturas), simulacro de la tarea 25.8 sin llamadas a AWS, estimación total conocida (hasta 10 USD se despliega sin nueva autorización; si supera 10 USD, Luis debe confirmar en la tarea 27.1), `deploy-plan.json` y `cost-rates.json` con fuente y fecha. Del intento sobre el Baseline (tarea 25.10): `experiment/results/baseline-packaging.json` presente, con la plantilla empaquetada o con `no aplicable` y su motivo y evidencia; `git status` sin cambios bajo `monolith/serverless_taller/`; y la estimación total que suma T3 y el Baseline bajo el tope de 10 USD.
  - Pedir a Luis que fije el día de la tarea 27. El despliegue y el borrado ocurren el mismo día: no empezar después de media tarde ni un día antes de un feriado, para poder borrar todo.
  - Preguntar a Luis si hay dudas antes de crear recursos con costo.
  - _Requirements: 22.1, 22.2, 22.3, 22.5, 22.6, 22.7, 22.8, 22.17, 22.18, 22.19, 22.20_
  - _Cláusula: MET-3; ALC-X; ETI (costos operativos no anticipados)_

- [ ] 27. Evaluación: medición de MET-3 con despliegue autorizado (el usuario inicia) (E4; MET-3, ALC-S; R22)
  - [ ] 27.1 (el usuario inicia) Confirmar el día, la estimación de costo y el simulacro
    - Luis elige el día (tarea 26) y pide al agente ejecutar `python experiment/scripts/measure_deployability.py --dry-run` (sin llamadas a AWS). El agente presenta la lista de recursos con costo (NAT Gateway, Aurora Serverless v2, RDS Proxy y los demás del plan), la estimación por hora y el total de la sesión (tarifa por hora multiplicada por la duración prevista, con fuente y fecha de las tarifas). Si la tarea 25.10 produjo una plantilla del Baseline, el simulacro incluye también `python experiment/scripts/measure_deployability.py --treatment baseline --dry-run` y el total suma el despliegue de T3 y el del Baseline (R22.18); si 25.10 terminó en `no aplicable`, el total es solo el de T3.
    - Si el total no supera 10 USD, se continúa sin nueva autorización. Si lo supera, el agente se detiene y espera la confirmación explícita de Luis; sin ella no hay despliegue.
    - Comprobar de nuevo, solo lectura: `sam --version`, `aws sts get-caller-identity` (cuenta 123677442970) y la región `us-east-1`. Si algo difiere, no se crea ningún recurso (R22.5).
    - _Requirements: 22.4, 22.5, 22.6, 22.7, 22.8, 22.18_
    - _Cláusula: MET-3; ETI (costos operativos no anticipados); ALC-X_

  - [ ] 27.2 (el usuario inicia) Primera pasada de despliegue con `sam deploy`
    - Solo con la orden explícita de Luis en esa sesión: `python experiment/scripts/measure_deployability.py --deploy`. Una sola pasada en el orden del plan, sin editar ningún archivo generado y con solo los parámetros que declaran las plantillas, registrando los valores suministrados (R22.10). Los eventos de cada stack se registran con su estado final y su instante (R22.12). El agente no corrige, reintenta ni edita plantillas para mejorar la tasa: un fallo se registra como no desplegado con su causa.
    - Las plantillas de Fargate y App Runner no aplican al Monolito_Referencia (todos sus endpoints son `lambda`) y la exclusión se declara en el informe (R22.14, R22.15). Las fases no desplegadas se declaran (R22.16). Esta tarea despliega solo T3; el intento sobre el Baseline es la tarea 27.5.
    - _Requirements: 22.10, 22.11, 22.12, 22.13, 22.14, 22.15, 22.16_
    - _Cláusula: MET-3 (recursos que se despliegan con `sam deploy` en el primer intento sin modificación manual); OE4_

  - [ ] 27.3 (el usuario inicia) Limpieza el mismo día y verificación de que no queda nada
    - Ese mismo día, aunque el despliegue haya fallado a medias: `powershell -File experiment/treatment-3/cleanup_infrastructure.ps1`. Verificar con lecturas que no quedan stacks cuyo nombre empieza por `kiro-migration` ni buckets `kiro-lambda-code-*` en la cuenta 123677442970 y la región `us-east-1` (`aws cloudformation list-stacks --region us-east-1 --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE ROLLBACK_COMPLETE CREATE_FAILED DELETE_FAILED` filtrando el prefijo; `aws s3 ls | Select-String kiro-lambda-code`). Si algo queda, borrarlo antes de terminar la sesión y anotarlo. La limpieza cubre también el stack del Baseline de la tarea 27.5 (prefijo `kiro-migration-baseline`) y cualquier recurso o parámetro de prueba que la tarea 25.10 haya creado en la cuenta (R22.18).
    - _Requirements: 22.9_
    - _Cláusula: ALC-X (entorno controlado); ETI (costos); MET-3_

  - [ ] 27.4 Registrar el resultado de MET-3 y regenerar el informe
    - Verificar que `experiment/results/deployability.json` tiene `status`, la tasa con y sin la exclusión de plantillas con imagen, la sensibilidad sin fallas externas, las fallas externas con su causa, las fases no desplegadas y el estado de la limpieza, y que el bloque `baseline` tiene `status` `medido` (con su tasa, calculada con la misma regla de conteo), `no aplicable` (con `reason` y la evidencia del intento, sin tasa y nunca 0 %) o `no medido`. Ejecutar `python experiment/scripts/build_report.py`. La tasa de T3 se informa tal como salió: si es de 80 % o menos, el umbral no se declara cumplido; el umbral se aplica solo a T3 (R22.21).
    - Si MET-3 no pudo medirse (sin SAM CLI, sin autorización vigente, cuenta o región distintas, costo no aprobado o falta de tiempo), `deployability.json` queda `no medido` con el motivo y el informe lo declara sin estimarla (R22.2, R23.2). Es el único recorte aceptado que deja una métrica sin cifra.
    - `git add experiment/results experiment/EVALUATION_REPORT.md; git commit -m "feat(experiment): resultados de MET-3 y limpieza verificada"`.
    - _Requirements: 22.2, 22.11, 22.13, 22.15, 22.20, 22.21, 23.2, 23.8, 23.14, 27.3_
    - _Cláusula: MET-3 (umbral superior al 80 %); OE4_

  - [ ] 27.5 (el usuario inicia) Primera pasada de despliegue del Baseline con `sam deploy`, solo si la tarea 25.10 produjo una plantilla
    - Se ejecuta el mismo día que 27.2, después de ella y antes de la limpieza de 27.3: el orden de ejecución lo fija el grafo de dependencias y no el número de la tarea. Si `experiment/results/baseline-packaging.json` indica `no aplicable`, esta tarea no despliega nada y confirma que el bloque `baseline` de `deployability.json` queda `no aplicable` con el motivo y la evidencia de 25.10, sin tasa y nunca como 0 %.
    - Con plantilla y solo con la orden explícita de Luis en esa sesión: `python experiment/scripts/measure_deployability.py --treatment baseline --deploy`. Mismo procedimiento que T3: una sola pasada, sin editar ningún archivo, con solo los parámetros que declara la plantilla (valores registrados), eventos de cada stack con estado final e instante (R22.10, R22.12), cuenta 123677442970, región us-east-1 y estimación de costo ya sumada a la de T3 en 27.1 bajo el tope de 10 USD (R22.18). Un fallo se registra como no desplegado con su causa; el agente no corrige, no reintenta y no edita la plantilla ni los archivos del Baseline para mejorar la tasa.
    - El nombre del stack lleva el prefijo `kiro-migration-baseline`, de modo que la limpieza de 27.3 y su verificación lo cubren el mismo día.
    - _Requirements: 22.10, 22.11, 22.12, 22.13, 22.17, 22.18, 22.20_
    - _Cláusula: MET-3 (sec. 6.5: `sam deploy` sobre el output de Kiro, con éxito o fallo por recurso); FAS-1 (sec. 6.4: el baseline incluye la tasa de desplegabilidad); OE4_

- [ ] 28. Informe final, trazabilidad y documentación (OE4-1; R23, R26, R27)
  - [ ] 28.1 Generar el informe final con las tres métricas
    - Ejecutar `python experiment/scripts/build_report.py` con los resultados de MET-1, MET-2 y MET-3 y revisar el informe completo: cada valor marcado `medido` o `no medido` (y `no aplicable` solo para MET-3 del Baseline, con su motivo y su evidencia); las ocho cifras de MET-1 en una sola tabla con la principal, la comparable y el control; Cifra_Principal y Cotas de MET-2; MET-3 con y sin exclusión y con la sensibilidad, y MET-3 del Baseline medido o `no aplicable` (nunca 0 % si no aplica); procedencia de T3 y procedencia de las cifras de Claude; limitaciones; versiones y hash del commit. Ningún umbral declarado cumplido sin medición.
    - Verificar: `python -m pytest experiment/scripts/tests/test_build_report.py -q`; `git add experiment/EVALUATION_REPORT.md; git commit -m "docs(experiment): informe de evaluacion final"`.
    - _Requirements: 19.6, 23.1, 23.2, 23.3, 23.5, 23.6, 23.7, 23.8, 23.9, 23.10, 23.11, 23.12, 23.13, 23.14, 23.15_
    - _Cláusula: OE4 (comparación cuantitativa Kiro sin Skills frente a Kiro con Skills); MET-1, MET-2, MET-3_

  - [ ] 28.2 Completar y verificar la matriz de trazabilidad
    - Completar `docs/TRAZABILIDAD.md` con los archivos y pruebas de la evaluación (R19 a R23, R27) y sus nombres reales; quitar las marcas `PENDIENTE` y ejecutar `$env:REQUIRE_EVAL_EVIDENCE="1"; python -m pytest skills/_test_support/test_traceability.py -q`: cada R1 a R29 figura en la matriz y cada prueba y archivo citados existen. Incluir en la matriz el resultado de la suite (cuántas pruebas pasan, omitidas y `xfail`) con la fecha.
    - _Requirements: 26.2, 26.3_
    - _Cláusula: todas (verificación objetivo a evidencia)_

  - [ ] 28.3 Actualizar README, `docs/CORRECCIONES_POST_VALIDACION.md` y steering
    - `README.md` (CRLF, en español): tabla de Skills con las salidas nuevas (patrón recomendado, modelos y Alembic, fases y rollback, evaluación de estrategias, observabilidad y operación), las dos vías de instalación, el comando de pruebas (con `requirements-dev.txt`, Docker para las pruebas de PostgreSQL y borrar `PYTHONIOENCODING` y `PYTHONUTF8` en PowerShell 5), el resumen de resultados de la evaluación con enlace a `experiment/EVALUATION_REPORT.md` y las restricciones de compatibilidad (solo Python con Flask y SQLAlchemy, solo AWS, sin refactorizar ni migrar datos de producción).
    - `docs/CORRECCIONES_POST_VALIDACION.md`: añadir las correcciones de esta iteración (numeradas a continuación de las existentes) con defecto, corrección, prueba y cláusula, tomadas de los `docs/ITERACION_SKILL_0N.md`.
    - `.kiro/steering/project-context.md`: sustituir "Por medir" de la desplegabilidad por el resultado de MET-3 (o "no medida" con el motivo) y actualizar el estado de los cinco Skills.
    - _Requirements: 24.7, 26.2, 29.1, 29.2_
    - _Cláusula: OE2; ETI (restricciones de compatibilidad); RES (Skills publicados como código abierto)_

  - [ ]* 28.4 Actualizar PROGRESS.md
    - Reescribir `PROGRESS.md` (hoy afirma 100 % completo, 8 pruebas y métricas "por medir") con el estado real: suite, resultados de MET-1, MET-2 y MET-3 y pendientes. Documentación de conveniencia: ningún objetivo depende de este archivo.
    - _Requirements: 26.2_
    - _Cláusula: apoyo_

  - [ ] 28.5 (acción del usuario) Subir los cambios y confirmar una ejecución verde de CI
    - Luis ejecuta `git push origin main --tags` y confirma que el flujo `Validate Skills` queda verde en GitHub (trabajos de Linux con servicio PostgreSQL, de Windows y por Skill). Entrega al agente el enlace de la ejecución verde.
    - El agente lo registra en `docs/TRAZABILIDAD.md` (R26.6) y ejecuta de nuevo `python -m pytest skills/_test_support/test_traceability.py -q`. Si CI falla, el agente corrige la causa sin tocar los Skills congelados salvo defecto real y lo documenta.
    - _Requirements: 26.6_
    - _Cláusula: OE3; sec. 6.3 (evaluación reproducible)_

- [ ] 29. Checkpoint - Punto de control final
  - Con `Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue` ejecutado antes, desde la raíz del repositorio y con Docker Desktop iniciado:
  - Suite completa: `python -m pytest -q -rs -rx`. Sin fallos; un solo `xfail` (el contrato de revocación del Baseline); omitidas solo con motivo explícito.
  - Evidencia del usuario: `$env:REQUIRE_USER_EVIDENCE="1"; python -m pytest skills/_test_support/test_kiro_sessions_record.py skills/_test_support/test_experiment_record.py -q`. Deben estar completas las cinco sesiones de Kiro por Skill (FAS-3), la sesión T3 y los datos del experimento preliminar (R19.5). Si falta alguna, avisar a Luis: es un hueco que el repositorio no puede cubrir por él.
  - Informe de evaluación E5 generado: `experiment/EVALUATION_REPORT.md` con MET-1 (ocho cifras), MET-2 (principal y Cotas) y MET-3 (cifra o `no medido`) y ningún umbral declarado sin medición; los JSON de `experiment/results/` con el hash del commit.
  - Trazabilidad verificada: `$env:REQUIRE_EVAL_EVIDENCE="1"; python -m pytest skills/_test_support/test_traceability.py -q` en verde y la tabla "Verificación objetivo a tareas" de este plan revisada: ninguna cláusula sin tarea completada.
  - README y `docs/CORRECCIONES_POST_VALIDACION.md` actualizados (tarea 28.3). `git diff --stat skills-freeze-v1.0 -- skills` vacío o explicado en los `docs/ITERACION_SKILL_0N.md`.
  - Restricciones del alcance, verificadas por las pruebas de las tareas 19.2 y 19.5: exactamente cinco Skills; IaC con AWS SAM; solo Python con Flask y SQLAlchemy; solo AWS; sin refactorizar la lógica de negocio ni migrar datos de producción; scripts de los Skills solo con biblioteca estándar.
  - Árbol de trabajo limpio (`git status` sin cambios sin confirmar ni secretos) y estado del repositorio entregado a Luis.
  - **Pendiente de la tesis fuera de este repositorio (no se escribe aquí):** los capítulos 3, 4 y 5 en LaTeX, que deberán incorporar las cifras y el procedimiento del informe E5; la revisión con el director; el material de la sustentación del 2027-01-19. El contenido de esos capítulos y su orden los decide Luis.
  - Preguntar a Luis si hay dudas.
  - _Requirements: 19.5, 23, 24, 25.4, 26, 27, 29_
  - _Cláusula: OG-1; OE1, OE2, OE3, OE4; MET-1, MET-2, MET-3; ALC-T, ALC-X_

## Notes

- Las tareas marcadas con `*` son opcionales y se pueden omitir; todas las demás, incluidas las pruebas que verifican criterios ligados a un objetivo, son requeridas. Cada tarea opcional nombra el ejemplo requerido que ya cubre su criterio.
- Cada tarea cita los requisitos (R-números y criterios de `requirements.md`) y la cláusula del anteproyecto que cumple. Las tareas "(acción del usuario)" solo las hace Luis; las "(el usuario inicia)" crean recursos AWS con costo y solo se ejecutan con su orden explícita, con simulacro previo, tope de 10 USD y borrado el mismo día.
- Orden de las tareas: sigue la regla del usuario de pruebas que fallan primero y luego implementación dentro de cada Skill. Por eso, en el grafo de dependencias, las pruebas ("rojo") van en oleadas anteriores a su implementación; es una elección deliberada frente a la costumbre de poner las pruebas después.
- Este plan no escribe código. Los Skills quedan congelados con la etiqueta `skills-freeze-v1.0` (tarea 20) antes de medir; MET-3 se mide al final (tarea 27) porque cualquier cambio de plantillas obligaría a repetirla.
- Los archivos del repositorio usan CRLF y UTF-8 sin BOM. No hay sexto Skill: `skills/_test_support/`, `experiment/` y `.kiro/specs/skill-0N-*` no son Skills.

### Verificación objetivo a tareas (anteproyecto)

Ninguna cláusula del anteproyecto queda sin tarea. "Cumple" lista las tareas que producen la evidencia; "Puerta" son los checkpoints que la comprueban.

| Cláusula | Qué exige | Cumple (tareas) | Puerta |
|----------|-----------|-----------------|--------|
| OG-1 | Diseñar, desarrollar y evaluar un conjunto de Agent Skills para Kiro IDE | 4 a 18 (cinco Skills), 19, 21 a 28 (evaluación) | 5, 8, 11, 14, 17, 20, 29 |
| OG-2 | Reducir brechas de la capa de persistencia | 2.2, 7.2 a 7.19; MET-1 ejercita el esquema generado: 22.5, 22.6, 22.9 | 8 |
| OG-3 | Reducir brechas de la capa de autenticación | 10.2 a 10.6, 10.15 | 11 |
| OG-4 | Reducir brechas de la capa de observabilidad | 16.11, 16.19; X-Ray: 10.7, 10.16, 13.4, 13.11 | 11, 14, 17 |
| OG-5 | Reducir brechas de la capa de operación | 10.8, 10.17, 16.12, 16.20 | 11, 17 |
| OG-6 | Migrar monolitos Flask a serverless en AWS | 19.1, 19.2 (cadena completa 01 a 05) | 20 |
| OE1 | Caracterizar brechas con experimentos con Claude y con Kiro; clasificar por capa, causa raíz y severidad | 1.4, 2.4, 2.5, 2.8, 2.11 (Tabla_Equivalencias de las 18 brechas de Claude), 4.9, 16.8, 16.18, 19.4 | 3, 17, 29 |
| OE2 | Arquitectura y especificación de cada Skill; estándar abierto; steering, hooks y Powers | 2.10, 4.11, 4.16, 4.17, 7.16 a 7.18, 10.20 a 10.22, 13.13 a 13.15, 16.22 a 16.24, 19.5 | 5, 8, 11, 14, 17, 20 |
| OE3 (análisis estático) | Análisis AST sin ejecutar el código | 4.7, 4.12 a 4.14, 19.2 | 5, 20 |
| OE3 (recomendación) | Servicio objetivo y patrón de diseño por endpoint | 4.4, 4.5, 4.12, 4.13 | 5 |
| OE3 (Lambda y API Gateway) | IaC de Lambda y API Gateway | 10.7, 10.15 a 10.19 | 11 |
| OE3 (Fargate) | IaC de Fargate (y App Runner por ALC-T) | 10.10, 10.18 | 11 |
| OE3 (Aurora Serverless) | IaC de Aurora Serverless | 7.2, 7.15, 7.16 | 8 |
| OE3 (S3) | IaC de S3 | 13.4, 13.11 a 13.13 | 14 |
| OE3 (CloudWatch) | IaC de CloudWatch | 16.11, 16.19, 16.22 | 17 |
| OE4-1 | Comparar Kiro sin Skills con Kiro con Skills sobre el mismo monolito | 21.1 a 21.4, 22.5, 24.1 a 24.3, 28.1 | 26, 29 |
| OE4-2 | Cobertura funcional, esfuerzo residual y desplegabilidad | 22 (MET-1), 23 (MET-2), 25 a 27 (MET-3) | 26, 29 |
| ALC-T-1 | Skills para Kiro IDE con estándar agentskills.io (`SKILL.md`, scripts Python, plantillas) | 2.10, 19.5 | 20 |
| ALC-T-2 | Monolito de referencia: al menos 5 módulos, 20 endpoints y 4 tablas | 19.2 | 20 |
| ALC-T-3 | Servicios AWS objetivo: Lambda, Fargate, App Runner, API Gateway, Aurora Serverless v2, RDS Proxy, S3, CloudWatch, X-Ray, SSM | 7.2, 10.7, 10.10, 13.4, 16.11 | 8, 11, 14, 17 |
| ALC-T-4 | IaC con AWS SAM | 2.7, 2.10, 19.1 | 20 |
| ALC-T-5 | Skill de análisis con recomendación de servicio y de patrón | 4.4, 4.5 | 5 |
| ALC-T-6 | Dentro de las 192 horas | Overview: calendario y orden de recorte; 19.8 y 19.9 y 28.4 son recortables | 29 |
| ALC-X-1 | Solo monolitos Python (Flask y SQLAlchemy) | 4.7, 4.14, 4.16, 19.2 | 5, 20 |
| ALC-X-2 | Sin proveedores distintos de AWS | 2.10, 7.17, 19.2 | 20 |
| ALC-X-3 | Sin refactorización automática de la lógica de negocio | 7.3, 7.13, 10.16, 16.19, 19.2 | 8, 20 |
| ALC-X-4 | Sin migración de datos en producción | 7.5, 7.14, 16.12, 16.20, 19.2 | 8, 17 |
| ALC-X-5 | Los Skills generan, el desarrollador ejecuta | 2.10, 19.2 | 20 |
| ALC-X-6 | Evaluación en entorno controlado | 25.1, 27.1 a 27.3, 27.5 | 26 |
| ALC-S-1 | Acceso a una cuenta de AWS | 1.3, 25.1, 27 | 26 |
| ALC-S-2 | Kiro compatible con Agent Skills | 6.1, 9.1, 12.1, 15.1, 18.1, 21.2 | 29 |
| ALC-S-3 | Monolito de referencia construido de antemano | 4.15, 22.4 | 5 |
| MET-1 | Cobertura funcional superior al 85 % | 2.2, 2.8, 7.7 a 7.9, 22.1 a 22.10 | 3, 29 |
| MET-2 | Reducción de al menos 60 % del esfuerzo residual con la rúbrica de la Fase 1 | 2.5, 2.8, 16.8, 16.9, 16.18, 23.1 a 23.3 | 3, 17, 29 |
| MET-3 | Desplegabilidad superior al 80 % con `sam deploy` en el primer intento (T3 y, con tiempo acotado, también el Baseline, o `no aplicable` con evidencia) | 1.3, 2.8, 25.1 a 25.10, 27.1 a 27.5 | 26, 29 |
| MET-4 | Tabular y calcular la mejora relativa; determinar los umbrales | 24.1 a 24.3, 28.1 | 29 |
| RES-1 a RES-5 | Cinco Skills (analizador, persistencia, Strangler Fig, uploads con evaluación de estrategias, validador) | 4, 7, 10, 13, 16 | 5, 8, 11, 14, 17 |
| RES-6 | Código abierto, instalable desde un repositorio de GitHub | 19.6, 28.3, 28.5 | 29 |
| FAS-1 | Formalizar el experimento preliminar con Claude y Kiro, producir la Matriz de Brechas y establecer el baseline cuantitativo (incluida la tasa de desplegabilidad) | 1.4, 2.4, 2.5, 2.8, 2.11; tasa de desplegabilidad del Baseline: 25.9, 25.10, 27.5 | 3, 26 |
| FAS-2 | Especificaciones funcionales de los cinco Skills | 4.17, 7.18, 10.22, 13.15, 16.24 | 20 |
| FAS-3 | Construcción iterativa en el orden (a) a (e) con una sesión de prueba en Kiro por iteración | 4 a 18 (en orden); sesiones: 6.1, 9.1, 12.1, 15.1, 18.1 | 5, 8, 11, 14, 17, 29 |
| FAS-4 | Experimento comparativo e Informe de Evaluación | 21 a 28 | 29 |
| PLA | Cuatro capas con brechas y cuatro causas raíz | 2.4, 7, 10, 13, 16 | 3, 17 |
| ETI-1 | Privacy by design: análisis local sin transmitir código | 4.7, 19.2 | 5, 20 |
| ETI-2 | Documentar restricciones de compatibilidad | 4.16, 7.17, 10.21, 13.14, 16.23, 19.1 | 20 |
| ETI-3 | Plantillas SAM con parámetros y advertencia de dependencia tecnológica | 2.7, 19.1 | 20 |
| ETI-4 | Advertencia de revisión profesional y mínimo privilegio | 2.7, 10.15, 13.4, 13.11, 19.1; costos: 25.1, 27.1 | 20, 26 |
| MAR-1 | Strangler Fig con API Gateway como capa de intercepción | 10.7, 10.16 | 11 |
| MAR-2 | Capas simples o arquitectura hexagonal según la complejidad | 4.4, 4.12 | 5 |
| MAR-3 | Criterios de elección del servicio objetivo | 4.5, 4.13 | 5 |

### Cobertura de las 43 propiedades de corrección

| Propiedad | Tarea(s) |
|-----------|----------|
| 1 | 4.2 |
| 2 | 4.3* |
| 3 | 4.5 |
| 4 | 4.6* |
| 5 | 4.4 |
| 6 | 4.7 (Analizador), 19.2 (cadena completa) |
| 7 | 7.2, 19.1 |
| 8 | 7.17, 10.21, 13.14, 16.23, 19.1 (con 2.10) |
| 9 | 19.3* (ejemplos requeridos en 7.2 y 10.5) |
| 10 | 7.3 |
| 11 | 7.4* |
| 12 | 7.8 |
| 13 | 7.9 |
| 14 | 7.5 (`--sql`), 7.7 (PostgreSQL) |
| 15 | 19.2 (con 2.10 y las puertas 8, 11, 14, 17) |
| 16 | 10.2 |
| 17 | 10.4* |
| 18 | 10.7 |
| 19 | 10.6 |
| 20 | 10.8 |
| 21 | 10.9* |
| 22 | 10.11* (iff de cómputo), 19.1 (IAM) |
| 23 | 13.3* |
| 24 | 13.5* |
| 25 | 13.7* |
| 26 | 16.2 |
| 27 | 16.5* |
| 28 | 16.7* |
| 29 | 16.10* |
| 30 | 16.9 |
| 31 | 16.11 |
| 32 | 16.13* |
| 33 | 24.1, 25.9 (parte del intento sobre el Baseline) |
| 34 | 22.2 (parte pura), 22.5 |
| 35 | 23.1 |
| 36 | 25.4* |
| 37 | 25.5* |
| 38 | 19.1 (con 2.10) |
| 39 | 19.1 (con 2.10) |
| 40 | 22.2 |
| 41 | 24.1 |
| 42 | 22.2, 24.1 |
| 43 | 22.5 |

### Verificación de las restricciones inviolables del alcance

| Restricción | Dónde se hace cumplir | Nota |
|-------------|----------------------|------|
| Exactamente cinco Skills (no hay sexto) | 19.5 (cuenta las carpetas `skills/skill-0N-*`), 2.10 | Ninguna tarea crea una sexta carpeta de Skill |
| IaC con AWS SAM | 2.7, 2.10, 19.1 (`Transform: AWS::Serverless-2016-10-31` en toda plantilla) | No hay tareas de CDK ni Terraform |
| Solo Python, Flask y SQLAlchemy | 4.7 (advertencia), 4.16, 19.2 | No hay tareas para Django, FastAPI ni otros lenguajes |
| Solo AWS | 2.10 (`test_docs_match_outputs.py`), 7.17, 19.2 | No hay tareas multi-cloud |
| Sin refactorizar la lógica de negocio ni migrar datos de producción | 7.3, 7.5, 7.13, 7.14, 16.12, 16.20, 19.2 (hash de `app/`) | El script de datos es de desarrollo, con confirmación, y nunca se ejecuta |
| Scripts de los Skills solo con biblioteca estándar | 2.1 (dependencias solo en `requirements-dev.txt`), 19.2 (análisis AST de importaciones) | `jsonschema`, SQLAlchemy, Alembic, Flask-JWT-Extended y psycopg2 solo en pruebas y Medidor |
| Sin pipeline de CI/CD generado, sin marketplace, sin T1 ni T2 re-ejecutados | 10.17 (P-13), 19.6, 2.8 (S-6) | Fuera del anteproyecto o decisión del usuario |

### Acciones del usuario, en orden

1.1 decisiones P-7 a P-14 (ya resueltas; P-16 y P-17 registradas en la actualización del 2026-12-13); 1.2 Docker Desktop; 1.3 SAM CLI y AWS CLI; 1.4 datos del experimento preliminar; 1.5 agenda; 6.1, 9.1, 12.1, 15.1 y 18.1 sesiones de Kiro por Skill; 3, 20 y 28.5 `git push` y CI; 21.2 sesión T3; 25.1 confirmar la autorización; 25.10 decidir si se instala el CLI de Serverless para el intento sobre el Baseline; 27.1 a 27.3 y 27.5 despliegue de MET-3 (T3 y, si hay plantilla, el Baseline) y borrado el mismo día; revisar las asignaciones de la Tabla_Equivalencias (2.11).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.3", "1.4", "1.5", "1.6"] },
    { "id": 1, "tasks": ["2.1", "2.4", "2.6", "2.7"] },
    { "id": 2, "tasks": ["2.2", "2.5", "2.11"] },
    { "id": 3, "tasks": ["2.3", "2.8", "2.9", "2.10"] },
    { "id": 4, "tasks": ["3"] },
    { "id": 5, "tasks": ["4.1"] },
    { "id": 6, "tasks": ["4.2", "4.7", "4.8", "4.9"] },
    { "id": 7, "tasks": ["4.3", "4.4", "4.5"] },
    { "id": 8, "tasks": ["4.6"] },
    { "id": 9, "tasks": ["4.10"] },
    { "id": 10, "tasks": ["4.11", "4.12"] },
    { "id": 11, "tasks": ["4.13"] },
    { "id": 12, "tasks": ["4.14"] },
    { "id": 13, "tasks": ["4.15", "4.16", "4.17"] },
    { "id": 14, "tasks": ["4.18"] },
    { "id": 15, "tasks": ["5"] },
    { "id": 16, "tasks": ["6.1", "7.1"] },
    { "id": 17, "tasks": ["7.2", "7.3", "7.5", "7.6", "7.7", "7.10"] },
    { "id": 18, "tasks": ["7.4", "7.8"] },
    { "id": 19, "tasks": ["7.9"] },
    { "id": 20, "tasks": ["7.11"] },
    { "id": 21, "tasks": ["7.12", "7.13", "7.14"] },
    { "id": 22, "tasks": ["7.15"] },
    { "id": 23, "tasks": ["7.16", "7.17", "7.18"] },
    { "id": 24, "tasks": ["7.19"] },
    { "id": 25, "tasks": ["8"] },
    { "id": 26, "tasks": ["9.1", "10.1"] },
    { "id": 27, "tasks": ["10.2", "10.5", "10.7", "10.8", "10.10", "10.12", "10.13"] },
    { "id": 28, "tasks": ["10.3", "10.9"] },
    { "id": 29, "tasks": ["10.6", "10.11"] },
    { "id": 30, "tasks": ["10.4"] },
    { "id": 31, "tasks": ["10.14"] },
    { "id": 32, "tasks": ["10.15", "10.16", "10.18"] },
    { "id": 33, "tasks": ["10.17"] },
    { "id": 34, "tasks": ["10.19"] },
    { "id": 35, "tasks": ["10.20", "10.21", "10.22"] },
    { "id": 36, "tasks": ["10.23"] },
    { "id": 37, "tasks": ["11"] },
    { "id": 38, "tasks": ["12.1", "13.1"] },
    { "id": 39, "tasks": ["13.2", "13.4", "13.6", "13.8"] },
    { "id": 40, "tasks": ["13.3", "13.5"] },
    { "id": 41, "tasks": ["13.7", "13.9"] },
    { "id": 42, "tasks": ["13.10", "13.11"] },
    { "id": 43, "tasks": ["13.12"] },
    { "id": 44, "tasks": ["13.13", "13.14", "13.15"] },
    { "id": 45, "tasks": ["13.16"] },
    { "id": 46, "tasks": ["14"] },
    { "id": 47, "tasks": ["15.1", "16.1"] },
    { "id": 48, "tasks": ["16.2", "16.3", "16.4", "16.6", "16.8", "16.11", "16.12"] },
    { "id": 49, "tasks": ["16.5", "16.7", "16.9", "16.13"] },
    { "id": 50, "tasks": ["16.10"] },
    { "id": 51, "tasks": ["16.14"] },
    { "id": 52, "tasks": ["16.15"] },
    { "id": 53, "tasks": ["16.16", "16.18", "16.19", "16.20"] },
    { "id": 54, "tasks": ["16.17"] },
    { "id": 55, "tasks": ["16.21"] },
    { "id": 56, "tasks": ["16.22", "16.23", "16.24"] },
    { "id": 57, "tasks": ["16.25"] },
    { "id": 58, "tasks": ["17"] },
    { "id": 59, "tasks": ["18.1", "19.1", "19.2", "19.3", "19.4", "19.5", "19.7", "19.8", "19.9"] },
    { "id": 60, "tasks": ["19.6"] },
    { "id": 61, "tasks": ["20"] },
    { "id": 62, "tasks": ["21.1"] },
    { "id": 63, "tasks": ["21.2", "22.1", "22.2", "22.3", "22.4"] },
    { "id": 64, "tasks": ["21.3", "22.5"] },
    { "id": 65, "tasks": ["21.4", "22.6", "22.7", "23.1"] },
    { "id": 66, "tasks": ["22.8", "23.2"] },
    { "id": 67, "tasks": ["22.9"] },
    { "id": 68, "tasks": ["22.10", "24.1", "25.1"] },
    { "id": 69, "tasks": ["23.3", "24.2"] },
    { "id": 70, "tasks": ["24.3"] },
    { "id": 71, "tasks": ["25.2", "25.3"] },
    { "id": 72, "tasks": ["25.4", "25.9"] },
    { "id": 73, "tasks": ["25.10"] },
    { "id": 74, "tasks": ["25.6"] },
    { "id": 75, "tasks": ["25.5", "25.7", "25.8"] },
    { "id": 76, "tasks": ["26"] },
    { "id": 77, "tasks": ["27.1"] },
    { "id": 78, "tasks": ["27.2"] },
    { "id": 79, "tasks": ["27.5"] },
    { "id": 80, "tasks": ["27.3"] },
    { "id": 81, "tasks": ["27.4"] },
    { "id": 82, "tasks": ["28.1", "28.2", "28.3", "28.4"] },
    { "id": 83, "tasks": ["28.5"] },
    { "id": 84, "tasks": ["29"] }
  ]
}
```
