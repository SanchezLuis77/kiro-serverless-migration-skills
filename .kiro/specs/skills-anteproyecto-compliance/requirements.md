# Requirements Document

## Introduction

Este documento fija los requisitos para que los cinco Agent Skills del repositorio `kiro-serverless-migration-skills` cumplan cada objetivo del anteproyecto *Diseño y Evaluación de Agent Skills para Kiro IDE Orientados a la Migración de Aplicaciones Monolíticas a Arquitecturas Serverless en AWS* (`Anteproyecto_MIS_KIRO.md`, 24 de junio de 2026). Según la calificación de la universidad, ningún objetivo (general o específico) puede quedar sin cumplirse; la sustentación está prevista para el 19 de enero de 2027.

Reglas que gobiernan este spec:

- **Fuente de verdad:** el anteproyecto. Cada requisito cita la cláusula de la que proviene (ver Glosario, "Cláusulas"). Lo que el anteproyecto no pide no entra, y lo que pide no se omite ("ni más, ni menos").
- **Una iteración por Skill:** los requisitos se agrupan en el orden Skill 01, 02, 03, 04, 05, evaluación (OE1 y OE4) y transversales. Cada Skill se puede revisar, corregir y probar sin depender de que otro Skill esté terminado.
- **Verificabilidad:** cada criterio de aceptación se comprueba con una prueba automatizada o con una evidencia concreta (archivo versionado, informe, registro de sesión). La Matriz de trazabilidad al final enlaza objetivo, Skill, requisito y evidencia.
- **Decisiones del usuario:** las preguntas P-1 a P-17 están resueltas y su decisión es un requisito firme, sin cláusula de confirmación pendiente (P-4 y P-5 se resolvieron por criterio delegado en este documento). P-7, P-8, P-10, P-12, P-13 y P-14 se resolvieron con el valor por defecto que el documento proponía, confirmado por el usuario. P-11 se resolvió con una modificación: el procedimiento con que se mide MET-3 del Baseline (R22.17 a R22.21). P-16 y P-17 registran los datos del experimento preliminar, el contenido del repositorio y la tabla de equivalencias entre las brechas de Claude y de Kiro (R19). Ninguna pregunta queda pendiente de confirmación. Las Suposiciones (S-n) registran lo que se asumió sin pregunta.
- **Alcance de esta fase:** solo requisitos. No se modifica código. El estado del repositorio se verificó el 2026-12-03 (Anexo A; las verificaciones posteriores llevan su fecha en la fila correspondiente).

## Glossary

- **Anteproyecto**: documento `Anteproyecto_MIS_KIRO.md`, fuente de verdad de los objetivos.
- **Cláusulas**: abreviaturas con las que se cita el anteproyecto. **OG**: objetivo general (sec. 2.1). **OE1 a OE4**: objetivos específicos (sec. 2.2). **ALC-T**: alcance técnico y funcional (sec. 3). **ALC-X**: limitaciones y exclusiones (sec. 3). **ALC-S**: supuestos (sec. 3). **PLA**: planteamiento del problema y capas con brechas (sec. 1.1). **RES**: descripción de los cinco Skills en la ficha resumen (punto 16). **MAR**: marco teórico, patrones arquitectónicos (sec. 4.1). **ETI**: riesgos éticos y mitigaciones (sec. 5). **FAS-1 a FAS-4**: fases del trabajo (sec. 6.4). **MET-1, MET-2, MET-3**: métricas de la sec. 6.5.
- **Conjunto_Skills**: los cinco Skills en `skills/skill-01-analyzer` a `skills/skill-05-validator`.
- **Analizador**: Skill 01 (`skill-01-analyzer`, `analyze_monolith.py`).
- **Generador_Persistencia**: Skill 02 (`skill-02-persistence`, `generate_persistence.py`).
- **Generador_Strangler**: Skill 03 (`skill-03-strangler`, `generate_strangler.py`).
- **Generador_Uploads**: Skill 04 (`skill-04-uploads`, `generate_uploads.py`).
- **Validador**: Skill 05 (`skill-05-validator`, `validate_infrastructure.py`). Por la decisión P-1 (suposición S-1) conserva su función de validación y además genera las plantillas de observabilidad y los artefactos de operación.
- **Medidor**: conjunto de scripts bajo `experiment/` que calcula las tres métricas del anteproyecto (MET-1, MET-2, MET-3) para el Baseline y para T3.
- **Suite_Pruebas**: el comando `python -m pytest` ejecutado desde la raíz del repositorio con `requirements-dev.txt` instalado.
- **Monolito_Referencia**: la aplicación Flask en `monolith/` (5 módulos, 29 endpoints).
- **Manifiesto**: archivo `migration-manifest.json` producido por el Analizador y consumido por los Skills 02 a 05.
- **Capa**: cada una de las cuatro capas del OG: persistencia, autenticación, observabilidad y operación.
- **Brecha** (GAP): problema catalogado en la Matriz_Brechas que exige intervención manual si ningún Skill lo resuelve.
- **Matriz_Brechas**: catálogo legible por máquina de las brechas, clasificadas por Capa, causa raíz y severidad (OE1, FAS-1). Su punto de partida es `monolith/serverless_taller/GAP_ANALYSIS.md` (S-9).
- **Baseline**: salida de Kiro sin Skills en `monolith/serverless_taller/` y su análisis `GAP_ANALYSIS.md`. Las cifras del anteproyecto (62 %, 14 brechas, 37 a 40 días-persona) provienen de él.
- **Informe_Claude**: informe "Gap Analysis" de Claude, fechado 2026-04-16 y conservado fuera del repositorio (R19.6). De él provienen las cifras de Claude que cita el anteproyecto (aproximadamente 18 % de cobertura funcional, 4 de 29 funciones Lambda con código funcional y 78 gaps). Las cifras del anteproyecto se citan tal como están; este documento solo registra su procedencia.
- **Inventario_Claude**: las 18 brechas del inventario detallado del Informe_Claude (versión en Word). Se identifican como CL-01 a CL-18 para no colisionar con los GAP-NN de la Matriz_Brechas (R19.9).
- **Tabla_Equivalencias**: archivo legible por máquina (`experiment/claude_gap_equivalences.json`, con la vista `experiment/claude_gap_equivalences.md`) que asigna cada brecha del Inventario_Claude a exactamente una de las brechas GAP-01 a GAP-14 de la Matriz_Brechas o a `sin_equivalente` (R19.8).
- **Plantilla_Baseline_Empaquetada**: plantilla CloudFormation que `serverless package` (o un procedimiento equivalente) produce, sobre una copia de trabajo, a partir de `monolith/serverless_taller/serverless.yml` (R22.17).
- **T3**: tratamiento "Kiro con los cinco Skills instalados", ejecutado sobre una copia limpia del Monolito_Referencia en `experiment/treatment-3/`.
- **Endpoint_Funcional**: endpoint cuyo handler cumple la definición operativa de MET-1 resuelta en P-3: pasa la verificación estática (handler completo con validación de entrada, acceso a base de datos y respuesta HTTP según el AST) y, ejecutado localmente con un evento de API Gateway contra el PostgreSQL_Prueba del Entorno y la Variante que se miden, devuelve el estado y el cuerpo esperados.
- **PostgreSQL_Prueba**: base de datos PostgreSQL real que usan solo las pruebas y el Medidor, ya sea un contenedor Docker desechable (que exige el motor de Docker en ejecución) con una imagen `postgres` de versión exacta fijada (no `latest`; misma versión mayor que `EngineVersion` de la plantilla de Aurora que genera el Generador_Persistencia, hoy 15.4) o un servicio PostgreSQL de la integración continua con esa misma imagen. Ningún generador se conecta a ella (ALC-X, R7.4).
- **Cobertura_Funcional**: proporción de Endpoint_Funcional sobre el total de endpoints del Manifiesto (MET-1), calculada por tratamiento, Entorno y Variante.
- **Entorno_Entregado**: configuración de PostgreSQL_Prueba que reproduce la infraestructura de base de datos que cada tratamiento entregó. Para T3, una base vacía con el esquema que crea la revisión inicial de Alembic del Generador_Persistencia (R7). Para el Baseline, una base sin tablas ni datos, porque su salida no creó ninguna tabla, ni RDS ni migraciones (GAP-05, GAP-07; R20.13).
- **Entorno_Común**: configuración de control de PostgreSQL_Prueba en la que ambos tratamientos reciben el mismo esquema (el de la revisión inicial de Alembic del Generador_Persistencia) y los mismos datos de partida, para aislar la calidad del código de los handlers de la contribución de la infraestructura de base de datos.
- **Entorno**: uno de los dos valores Entorno_Entregado o Entorno_Común.
- **Variante**: modo de medir el código de los handlers, con dos valores. `as_delivered`: el código exactamente como se entregó, sin tocar. `with_declared_corrections`: el código entregado más el conjunto mínimo de correcciones declaradas en `experiment/results/handler-corrections.json` con el hash de su diff, aplicado igual a ambos tratamientos.
- **Esfuerzo_Residual**: días-persona necesarios para cerrar las brechas que un tratamiento no cerró, calculados con la Rúbrica (MET-2). Se informa como Cifra_Principal y como Cotas (R21).
- **Rúbrica**: tabla versionada que asigna un esfuerzo estándar en días-persona a cada brecha, con los valores puntuales de `monolith/serverless_taller/GAP_ANALYSIS.md`, sec. 4, y las reglas de estado y de ponderación de R21 (FAS-1, MET-2).
- **Estado_Brecha**: valor `cerrada`, `parcial` o `sin_automatizar` que se asigna a cada brecha según evidencia objetiva (R21.2). `cerrada`: un Skill genera el artefacto que elimina la tarea que describe la brecha y una prueba automatizada lo verifica. `parcial`: el Skill solo detecta, recomienda, documenta o genera una parte, o la brecha exige una decisión humana que el Skill no toma. `sin_automatizar`: ningún artefacto de los Skills la toca.
- **Cifra_Principal**: Esfuerzo_Residual con la brecha `parcial` ponderada al 50 % de su esfuerzo estándar, `cerrada` al 0 % y `sin_automatizar` al 100 % (R21.3).
- **Cotas**: Esfuerzo_Residual con la brecha `parcial` ponderada al 100 % (cota conservadora) y al 0 % (cota optimista) (R21.3).
- **Tasa_Desplegabilidad**: proporción de recursos lógicos, tal como los ve CloudFormation tras la transformación SAM, que se despliegan con `sam deploy` en el primer intento sin modificación manual (MET-3, regla de conteo de R22).
- **Plantilla_SAM**: plantilla con `Transform: AWS::Serverless-2016-10-31` que acepta `sam validate --lint` y `sam deploy`, y que puede contener recursos nativos de CloudFormation (S-3).
- **Plantilla_Referencia**: ejemplo de salida versionado en la carpeta `templates/` de un Skill (S-5).
- **Patrón_Diseño**: valor `capas_simples` o `hexagonal` que el Analizador recomienda para un endpoint (MAR sec. 4.1).
- **Destino_Computo**: valor `lambda`, `fargate` o `app_runner` asignado a un endpoint por el Analizador.
- **Authorizer_Generado**: la función Lambda de autorización JWT que genera el Generador_Strangler.
- **Lambda_Presigned_Generada**: la función Lambda que genera el Generador_Uploads para emitir POST prefirmados de S3.
- **Fase_Strangler**: cada estado de enrutamiento 0 a N del patrón Strangler Fig. La fase 0 enruta todo al monolito; la fase k enruta a Lambda los módulos migrados hasta k.
- **Autorización_Despliegue**: autorización vigente del usuario (pregunta P-6, resuelta), registrada en `experiment/DEPLOY_AUTHORIZATION.md` (R22.1), que permite crear y borrar recursos con costo en la cuenta de AWS 123677442970, región us-east-1, solo para medir la Métrica 3 (en T3 y en el intento sobre el Baseline, R22.17) y bajo las condiciones de R22.
- **repositorio**: el repositorio git `kiro-serverless-migration-skills`.
- **informe de evaluación**: el archivo `experiment/EVALUATION_REPORT.md` que consolida las tres métricas (R23).
- **guía**: el archivo `DEPLOYMENT_GUIDE.md` que genera cada Skill generador.
- **documento de evaluación de almacenamiento**: el archivo que genera el Generador_Uploads para comparar estrategias de almacenamiento (R13).
- **Registro_Iteración**: archivo versionado por Skill que lista defectos hallados, corrección, prueba que falla antes y pasa después, y la cláusula del anteproyecto que motivó cada cambio.
- **cfn-lint**: validador de plantillas CloudFormation instalado desde `requirements-dev.txt`.
- **SAM_CLI**: la herramienta `sam`, que no está instalada en el equipo del usuario a fecha 2026-12-03 (AWS CLI v2 sí está instalado; el CLI de Docker también lo está, pero su motor no estaba corriendo, ver V10). Su instalación documentada es precondición de la medición de la Métrica 3 (R22.3).

## Requirements

### Requirement 1: Skill 01 — Manifiesto del monolito de referencia como contrato estable

**User Story:** Como investigador que defiende el OE3, quiero que el Analizador produzca un Manifiesto verificable y estable del Monolito_Referencia, para que los Skills 02 a 05 consuman un análisis estático confiable.

**Fuente:** OE3 (análisis estático de código fuente); ALC-T (Skill de análisis); RES (Skill 1, manifiesto de migración); FAS-3 (a).

#### Acceptance Criteria

1. WHEN el Analizador procesa el Monolito_Referencia, THE Analizador SHALL producir un Manifiesto con 29 endpoints en 5 módulos y con los conteos de `summary.anti_pattern_summary` registrados en `docs/CORRECCIONES_POST_VALIDACION.md` (token-blacklist 5, cross-blueprint 12, session-flask 2, order-num-ts 2, local-filesystem 1, strftime-sqlite 1, in-memory-singleton 2).
2. THE repositorio SHALL contener un esquema JSON del Manifiesto, y THE Suite_Pruebas SHALL verificar que el Manifiesto del Monolito_Referencia valida contra ese esquema.
3. FOR ALL Manifiestos que validan contra el esquema, THE Generador_Persistencia, THE Generador_Strangler, THE Generador_Uploads y THE Validador SHALL cargar el Manifiesto sin error, con o sin marca BOM UTF-8 (prueba de propiedades con Manifiestos generados).
4. FOR ALL Manifiestos válidos, serializar el Manifiesto a JSON y volver a cargarlo SHALL producir un objeto equivalente al original (propiedad de ida y vuelta).
5. WHEN dos módulos obtienen la misma puntuación de acoplamiento, THE Analizador SHALL ordenarlos con un desempate documentado en `SKILL.md`, y FOR ALL ejecuciones repetidas sobre la misma entrada THE Analizador SHALL producir la misma `migration_sequence`.
6. THE `SKILL.md` del Analizador SHALL declarar el criterio con el que ordena la `migration_sequence` y su relación con la expresión "de menor a mayor complejidad" de FAS-3 (decisión P-14, resuelta: el usuario confirmó la puntuación de acoplamiento como criterio de orden, con desempate por nombre de módulo).
7. THE Suite_Pruebas SHALL conservar en verde todas las pruebas existentes del Analizador sin debilitar sus aserciones; solo se admiten cambios para cubrir campos nuevos o identificadores de brecha corregidos (R19).

### Requirement 2: Skill 01 — Recomendación del Destino_Computo con evidencia para Lambda, Fargate y App Runner

**User Story:** Como arquitecto que revisa el Manifiesto, quiero que la recomendación de Lambda, Fargate o App Runner por endpoint esté respaldada por pruebas con casos reales de los tres destinos, para confiar en una recomendación que el Monolito_Referencia por sí solo no ejercita.

**Fuente:** OE3 ("lógica de recomendación arquitectónica por endpoint (servicio objetivo y patrón de diseño)"); ALC-T ("recomendación de servicio objetivo por endpoint (Lambda, Fargate o App Runner)"); RES (Skill 1); MAR sec. 4.1 (criterios de elección del servicio).

#### Acceptance Criteria

1. FOR ALL endpoints de cualquier monolito Flask válido, THE Analizador SHALL asignar al campo `compute_target` exactamente un valor del conjunto {`lambda`, `fargate`, `app_runner`}.
2. WHEN el Analizador procesa un monolito de prueba que contiene un endpoint con un bucle sin paginar sobre una consulta completa, THE Analizador SHALL asignar `fargate` a ese endpoint.
3. WHEN el Analizador procesa un monolito de prueba cuyo módulo expone únicamente endpoints GET sin autenticación y sin efectos secundarios, THE Analizador SHALL asignar `app_runner` a los endpoints de ese módulo.
4. WHEN el Analizador asigna un `compute_target` distinto de `lambda`, THE Analizador SHALL registrar en el endpoint la regla que produjo la asignación.
5. WHEN el Analizador procesa un monolito de prueba con endpoints de los tres destinos, THE Analizador SHALL cumplir el invariante `lambda_candidates + fargate_candidates + app_runner_candidates + requires_transformation = total_endpoints` en `summary`.
6. WHEN el Analizador procesa el Monolito_Referencia, THE Analizador SHALL asignar `lambda` a los 29 endpoints y `requires_architectural_transformation = true` únicamente a `transacciones.subir_adjunto`.
7. THE `SKILL.md` y el `README.md` del Analizador SHALL describir las heurísticas de clasificación de Fargate, App Runner y cohesión, y sus limitaciones conocidas, de modo que cada limitación declarada tenga al menos una prueba que la ejercite.

### Requirement 3: Skill 01 — Patrón de diseño recomendado por endpoint

**User Story:** Como desarrollador que ejecuta la migración, quiero que el Manifiesto recomiende un Patrón_Diseño por endpoint según su complejidad, para decidir entre capas simples y arquitectura hexagonal sin análisis manual.

**Fuente:** OE3 (recomendación de "servicio objetivo y patrón de diseño"); ALC-T ("recomendación de patrón arquitectónico según la complejidad del componente"); MAR sec. 4.1 (capas simples para endpoints CRUD, puertos y adaptadores para lógica compleja o varias dependencias externas); RES (Skill 1). Decisión P-2 (a), resuelta: la regla usa solo `migration_complexity`, porque `ComplexityScorer` ya asigna `medium` o superior a los endpoints que usan caché, modelos de varios dominios, notificaciones o acceso entre blueprints, es decir, las dependencias externas que MAR sec. 4.1 asocia con puertos y adaptadores.

#### Acceptance Criteria

1. THE Analizador SHALL registrar en cada endpoint del Manifiesto el campo `recommended_pattern` con un valor del conjunto {`capas_simples`, `hexagonal`}.
2. THE Analizador SHALL derivar `recommended_pattern` únicamente de `migration_complexity` con esta regla: `low` produce `capas_simples`; `medium`, `high` y `very_high` producen `hexagonal`.
3. FOR ALL pares de endpoints con el mismo `migration_complexity`, THE Analizador SHALL asignar el mismo `recommended_pattern` (prueba de propiedades de determinismo).
4. FOR ALL pares de endpoints (A, B) con `migration_complexity` de B mayor o igual que el de A, IF A recibe `hexagonal`, THEN THE Analizador SHALL asignar `hexagonal` a B (prueba de propiedades de monotonía).
5. THE Analizador SHALL incluir en `summary` el número de endpoints por Patrón_Diseño, y la suma de ambos conteos SHALL ser igual a `total_endpoints`.
6. WHEN el Analizador procesa el Monolito_Referencia, THE Analizador SHALL producir 6 endpoints `capas_simples` y 23 endpoints `hexagonal`, fijados en una prueba de regresión (distribución de complejidad verificada en `monolith/migration-manifest.json`: 6 `low`, 11 `medium`, 11 `high` y 1 `very_high`).
7. THE `SKILL.md` del Analizador SHALL instruir al agente a presentar al desarrollador la tabla de Patrón_Diseño recomendado por módulo, y THE Suite_Pruebas SHALL verificar que la instrucción existe en el `SKILL.md`.

### Requirement 4: Skill 01 — Privacidad del análisis y restricciones de alcance

**User Story:** Como organización que podría analizar código propietario, quiero que el Analizador opere solo en local y sin ejecutar el código analizado, para que el análisis estático respete el principio de privacidad por diseño del anteproyecto.

**Fuente:** ETI (privacy by design: análisis estático en memoria local sin transmitir código fuente; documentar restricciones de compatibilidad); ALC-X (solo monolitos Python; sin refactorización automática).

#### Acceptance Criteria

1. WHILE el Analizador ejecuta un análisis, THE Analizador SHALL completar el análisis con las conexiones de red bloqueadas en el proceso de prueba (la prueba sustituye `socket.socket` por una función que falla).
2. WHEN el Analizador analiza un monolito de prueba cuyos módulos escriben un archivo centinela al importarse, THE Analizador SHALL terminar sin que exista el archivo centinela (el análisis no ejecuta el código analizado).
3. WHEN el Analizador termina, THE Analizador SHALL dejar sin cambios todos los archivos del monolito analizado, salvo el Manifiesto en la ruta de salida indicada (comparación de hashes antes y después).
4. IF el directorio analizado no contiene ningún endpoint Flask, THEN THE Analizador SHALL emitir una advertencia que nombre la restricción "solo monolitos Python con Flask y SQLAlchemy".

### Requirement 5: Skill 02 — Plantillas de persistencia verificadas y salidas declaradas igual a salidas producidas

**User Story:** Como desarrollador que migra la base de datos, quiero que el Generador_Persistencia produzca las plantillas de VPC, Aurora Serverless v2, RDS Proxy y parámetros SSM validadas con herramientas reales, para que la capa de persistencia se despliegue sin reescribir las plantillas.

**Fuente:** OG (capa de persistencia); OE3 (IaC de Aurora Serverless); ALC-T (Aurora Serverless v2, RDS Proxy, SSM Parameter Store); PLA (la capa de persistencia carecía de RDS, VPC, subredes, grupos de seguridad y RDS Proxy); RES (Skill 2, "genera la infraestructura de base de datos"). Decisión P-9 (incluir), resuelta: la salida del Skill 02 incluye los modelos adaptados (R6) y el entorno Alembic (R7), y el `SKILL.md` debe coincidir con ella.

#### Acceptance Criteria

1. WHEN el Generador_Persistencia procesa el Manifiesto del Monolito_Referencia, THE Generador_Persistencia SHALL generar plantillas para la VPC (subredes públicas y privadas, grupos de seguridad), el clúster Aurora Serverless v2, el RDS Proxy y los parámetros de SSM Parameter Store con la configuración de conexión.
2. FOR ALL plantillas generadas por el Generador_Persistencia, THE Suite_Pruebas SHALL verificar con cfn-lint que el número de hallazgos de nivel Error es cero (hoy ninguna prueba de la suite valida `template-rds.yaml`).
3. WHEN el Generador_Persistencia termina, THE conjunto de rutas que el `SKILL.md` declara como salida SHALL ser igual al conjunto de rutas que el Generador_Persistencia crea: toda ruta declarada existe tras la ejecución y toda ruta creada figura en el `SKILL.md` (la prueba compara ambos conjuntos). Hoy el `SKILL.md` declara `db-layer/`, `alembic/` y `config-ssm.yaml` y el script escribe solo `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md`; con la decisión P-9, los parámetros SSM de R5.1, los modelos adaptados de R6.1 y el entorno Alembic de R7.1 forman parte de la salida declarada y creada.
4. THE parámetros SSM generados SHALL incluir el punto de enlace del RDS Proxy, el nombre de la base de datos y la referencia al secreto de credenciales, sin escribir ningún valor secreto en los archivos generados.
5. THE Suite_Pruebas SHALL ejecutar el Generador_Persistencia sobre el Manifiesto del Monolito_Referencia sin depender de la salida de otro Skill generada en disco.

### Requirement 6: Skill 02 — Adaptación de modelos ORM y de funciones SQL no portables

**User Story:** Como desarrollador que pasa de SQLite a PostgreSQL, quiero que el Generador_Persistencia entregue copias adaptadas de los modelos y un informe de funciones SQL no portables, para usar los modelos en las funciones Lambda sin tocar el código del monolito.

**Fuente:** RES (Skill 2, "adapta los modelos ORM"); PLA (adaptación de funciones SQL no portables entre motores); OG (capa de persistencia); ALC-X (sin refactorización automática de la lógica de negocio). Decisión P-9 (incluir), resuelta. Decisión P-3, resuelta: las pruebas de los criterios 6 y 7 usan un PostgreSQL_Prueba para probar la capa de persistencia.

#### Acceptance Criteria

1. WHEN el Generador_Persistencia analiza los modelos SQLAlchemy del monolito, THE Generador_Persistencia SHALL escribir en el directorio de salida una copia adaptada de cada modelo con tipos y valores por defecto compatibles con PostgreSQL.
2. THE copias adaptadas SHALL importarse en un proceso donde Flask y Flask-SQLAlchemy no están disponibles (la prueba bloquea esos módulos).
3. FOR ALL tablas de los modelos adaptados, THE Suite_Pruebas SHALL verificar que la sentencia CREATE TABLE se compila con el dialecto PostgreSQL de SQLAlchemy sin servidor de base de datos, y que el número de tablas compiladas es igual al número de modelos detectados.
4. WHEN el Generador_Persistencia detecta una función SQLite no portable en el código del monolito, THE Generador_Persistencia SHALL informar archivo, línea, función y reemplazo PostgreSQL, y SHALL dejar sin cambios el código del monolito (comparación de hashes).
5. WHEN el Generador_Persistencia procesa el Monolito_Referencia, THE Generador_Persistencia SHALL listar en su informe exactamente un uso de función SQLite (`func.strftime` en `app/blueprints/reportes/routes.py`, línea 149) y SHALL detectar 5 modelos.
6. WHEN PostgreSQL_Prueba está disponible, FOR ALL modelos adaptados, THE Suite_Pruebas SHALL insertar al menos una fila por modelo en la base creada con la revisión inicial de R7 (con valores válidos para cada tipo de columna y respetando las claves foráneas), consultarla con el modelo adaptado y comprobar que los valores leídos son iguales a los insertados (propiedad de ida y vuelta, con un número de ejemplos acotado por el costo de la base real).
7. WHEN PostgreSQL_Prueba está disponible, THE Suite_Pruebas SHALL ejecutar el reemplazo PostgreSQL (`to_char` o `date_trunc`) que el informe del Generador_Persistencia indica para `func.strftime` sobre filas de `OrdenTrabajo` con fechas conocidas, y SHALL comprobar que devuelve los mismos períodos, conteos y sumas que la consulta original con `func.strftime` ejecutada sobre SQLite en memoria con las mismas filas, para cada uno de los tres formatos de `app/blueprints/reportes/routes.py` (`%Y-%m`, `%Y-%W` y `%Y-%m-%d`), con fechas que incluyan los primeros días de enero (donde la numeración de `%W` de SQLite y la de `WW` de PostgreSQL difieren).
8. THE pruebas de los criterios 6 y 7 SHALL seguir la política de disponibilidad de PostgreSQL_Prueba de R7.9 (omisión con motivo explícito).

### Requirement 7: Skill 02 — Scripts de migración de esquema

**User Story:** Como desarrollador que crea el esquema en Aurora, quiero que el Generador_Persistencia entregue un entorno Alembic con la revisión inicial del esquema, para crear y revertir las tablas sin escribir el esquema a mano.

**Fuente:** PLA (la capa de persistencia carecía de "scripts de migración de esquema de SQLite a PostgreSQL"); OG (capa de persistencia); ALC-X (sin migración de datos en producción). Decisión P-9 (incluir), resuelta: PLA nombra los scripts de migración de esquema y RES la adaptación de los modelos ORM, de modo que el anteproyecto prevalece sobre la tesis, que los lista como trabajo futuro; sigue excluida cualquier migración de datos de producción. Decisión P-3, resuelta: la prueba de la revisión inicial usa un PostgreSQL_Prueba (criterios 6 a 10).

#### Acceptance Criteria

1. WHEN el Generador_Persistencia procesa los modelos, THE Generador_Persistencia SHALL generar un entorno Alembic con una revisión inicial que crea todas las tablas de los modelos adaptados, sus claves primarias y sus claves foráneas.
2. FOR ALL modelos detectados, THE revisión inicial generada SHALL producir, en modo `--sql` (sin base de datos), una sentencia CREATE TABLE por modelo en el orden que respeta las dependencias de claves foráneas.
3. THE revisión inicial generada SHALL incluir una función `downgrade` que elimina las tablas en el orden inverso, verificada en modo `--sql`.
4. THE Generador_Persistencia SHALL generar los scripts sin conectarse a ninguna base de datos, sin ejecutar Alembic contra ninguna base de datos y sin copiar datos (ALC-X); la prueba ejecuta el generador sin cadena de conexión y con la red bloqueada.
5. THE `DEPLOYMENT_GUIDE.md` del Generador_Persistencia SHALL documentar cómo aplicar y revertir la revisión inicial, desde un equipo con acceso a la VPC de la base de datos.
6. WHEN PostgreSQL_Prueba está disponible, THE Suite_Pruebas SHALL ejecutar `upgrade` de la revisión inicial generada sobre una base vacía y SHALL comprobar, consultando el catálogo de PostgreSQL, que existen tantas tablas como modelos detectados (5 para el Monolito_Referencia), y que sus claves primarias y sus claves foráneas (columna, tabla y columna referenciadas) son iguales a las de los modelos adaptados.
7. WHEN PostgreSQL_Prueba está disponible, THE Suite_Pruebas SHALL ejecutar `downgrade` después de `upgrade` y SHALL comprobar que no queda ninguna tabla de los modelos, y FOR ALL secuencias `upgrade`, `downgrade`, `upgrade`, THE esquema resultante SHALL ser igual al del primer `upgrade` (propiedad de ida y vuelta).
8. THE Suite_Pruebas SHALL usar como PostgreSQL_Prueba un contenedor Docker desechable con imagen de versión exacta fijada, que la propia prueba crea y elimina, o un servicio PostgreSQL de la integración continua con esa misma imagen, y SHALL usar la conexión solo en la prueba: el Generador_Persistencia no participa de ella (criterio 4).
9. IF no hay un motor de Docker en ejecución ni un servicio PostgreSQL con la imagen fijada, THEN THE Suite_Pruebas SHALL omitir las pruebas que usan PostgreSQL_Prueba (R6.6, R6.7, R7.6, R7.7 y las verificaciones dinámicas de R20) con un motivo explícito que nombra la causa (por ejemplo, que el CLI de Docker está instalado pero el motor no está iniciado), SHALL abstenerse de contarlas como aprobadas y SHALL informar en su salida cuántas se omitieron.
10. THE flujo `.github/workflows/validate.yml` SHALL declarar un servicio PostgreSQL con la imagen fijada, de modo que las pruebas con PostgreSQL_Prueba se ejecuten en la integración continua, y THE Suite_Pruebas SHALL verificar que la imagen declarada en el flujo coincide con la imagen que usan las pruebas.

### Requirement 8: Skill 03 — Autenticación compatible con el JWT del monolito y revocación de tokens

**User Story:** Como desarrollador que opera monolito y funciones Lambda en coexistencia, quiero que el Authorizer_Generado acepte los tokens que emite el monolito y respete la revocación de tokens, para que un usuario autenticado en el monolito acceda a las rutas migradas sin volver a iniciar sesión.

**Fuente:** OG (capa de autenticación); PLA (los tokens JWT del monolito y de Lambda eran incompatibles durante la coexistencia, y la lista negra en memoria no tenía equivalente serverless); RES (Skill 3); FAS-3 (c).

#### Acceptance Criteria

1. WHEN el Authorizer_Generado recibe un token emitido por el mecanismo de emisión del Monolito_Referencia (Flask-JWT-Extended configurado con la misma clave), THE Authorizer_Generado SHALL devolver una política Allow que incluye el identificador de usuario y el rol del token (la prueba emite el token con la biblioteca real, que se añade a `requirements-dev.txt`).
2. IF el token está vencido, tiene la firma alterada o usa el algoritmo `none`, THEN THE Authorizer_Generado SHALL devolver una política Deny.
3. WHEN el `jti` de un token figura en la tabla de revocación, THE Authorizer_Generado SHALL devolver una política Deny.
4. THE tabla de revocación generada SHALL usar los atributos `token_jti` (clave) y `expires_at` (TTL), y THE `DEPLOYMENT_GUIDE.md` SHALL documentar ese contrato de escritura para la aplicación.
5. IF DynamoDB falla al consultar la revocación, THEN THE Authorizer_Generado SHALL aplicar el modo de falla fail-open por defecto (decisión P-12, resuelta: el usuario confirmó fail-open), THE `DEPLOYMENT_GUIDE.md` SHALL declarar ese modo y su riesgo, y THE prueba de caracterización SHALL reflejar ese modo.
6. FOR ALL archivos generados por el Generador_Strangler, THE Suite_Pruebas SHALL verificar que ninguno contiene el valor del secreto JWT (la prueba define un secreto centinela en el entorno y busca el valor en la salida).

### Requirement 9: Skill 03 — Fase 0 operativa: login público y políticas coherentes con la caché del authorizer

**User Story:** Como desarrollador que activa la fase 0 del Strangler Fig, quiero que el login sea accesible sin token y que la caché del authorizer no bloquee rutas legítimas, para que la coexistencia funcione desde la primera fase.

**Fuente:** OG (capa de autenticación); PLA (autenticación durante la coexistencia); RES (Skill 3, orquestador de coexistencia); FAS-3 (c). Convierte en pruebas normales dos pruebas `xfail` estrictas del Generador_Strangler.

#### Acceptance Criteria

1. FOR ALL fases 0 a N, THE plantilla del API generada SHALL declarar sin autorización los endpoints del Manifiesto con `auth_required = false` y con autorización del Authorizer_Generado los endpoints con `auth_required = true`.
2. WHEN el Generador_Strangler genera la fase 0, THE plantilla del API SHALL permitir invocar `/api/auth/login` sin token y SHALL exigir token en el resto de rutas del monolito.
3. FOR ALL pares de peticiones (método, ruta) presentadas con el mismo token dentro del TTL de la caché del authorizer, THE decisión efectiva de acceso SHALL ser igual a la decisión que se obtendría con la caché desactivada (la prueba simula la caché de API Gateway sobre la política devuelta).
4. THE Suite_Pruebas SHALL contener las pruebas de la fase 0 (login detrás del authorizer) y de la política con caché sin marca `xfail` y en verde.

### Requirement 10: Skill 03 — Fases 1 a N del Strangler Fig realizadas por plantillas, con funciones Lambda por módulo y trazado X-Ray

**User Story:** Como desarrollador que migra módulo por módulo, quiero que el Generador_Strangler produzca la configuración de API y las funciones Lambda para cada fase, para pasar de una fase a la siguiente sin escribir plantillas a mano.

**Fuente:** OE3 (IaC para Lambda y API Gateway); RES (Skill 3, orquestador de coexistencia Strangler Fig); ALC-T (API Gateway, Lambda, X-Ray); MAR sec. 4.1 (Strangler Fig con API Gateway como capa de intercepción); FAS-3 (c). Sujeto a la suposición S-2. Decisión P-8, resuelta: el usuario confirmó que el Generador_Strangler genera las funciones por módulo, Fargate y App Runner, y que el monolito no se aloja en Fargate ni en App Runner.

#### Acceptance Criteria

1. WHEN el Generador_Strangler procesa el Manifiesto, THE Generador_Strangler SHALL generar, para cada módulo con endpoints de `compute_target = lambda`, una definición de función Lambda (recurso `AWS::Serverless::Function`) con runtime, memoria, tiempo máximo, variables de entorno tomadas de parámetros SSM, rol con permisos mínimos y `Tracing: Active`.
2. FOR ALL fases k de 0 a N, THE Generador_Strangler SHALL producir la configuración de API de la fase k de modo que cfn-lint reporte cero errores, los módulos migrados hasta la fase k resuelvan a su función Lambda y los demás módulos resuelvan al monolito.
3. FOR ALL endpoints del Manifiesto y FOR ALL fases k de 0 a N, THE Generador_Strangler SHALL resolver la ruta del endpoint a exactamente un destino (monolito, función de módulo o función del Generador_Uploads), verificado por una prueba de propiedades sobre `routing-rules.json` y la plantilla de la fase.
4. WHEN el desarrollador avanza de la fase k a la fase k+1, THE Generador_Strangler SHALL requerir como único cambio el despliegue de la plantilla de la fase k+1 o el cambio de un parámetro declarado, y THE diferencia entre las plantillas de las fases k y k+1 SHALL limitarse a las rutas e integraciones del módulo que se migra.
5. FOR ALL recursos `AWS::Serverless::Function` y etapas de API definidos en las plantillas del Generador_Strangler, THE plantillas SHALL activar el trazado X-Ray (`Tracing: Active` en funciones y `TracingEnabled: true` en etapas).
6. THE Suite_Pruebas SHALL ejercitar las fases 0 a N del Monolito_Referencia con cfn-lint y con la prueba de propiedades del criterio 3, y THE informe de evaluación SHALL registrar si las fases 1 a N se desplegaron en AWS (R22).

### Requirement 11: Skill 03 — Rollback granular por módulo

**User Story:** Como responsable de operar la migración, quiero revertir un módulo migrado al monolito sin afectar a los demás módulos migrados, para limitar el impacto de un fallo en producción.

**Fuente:** PLA (la capa de operación carecía de "mecanismos de rollback granular por módulo en los pipelines de CI/CD"); OG (capa de operación); FAS-3 (c). Decisión P-13, resuelta: el usuario confirmó el valor por defecto, es decir, el rollback por módulo se genera como artefacto y no se genera ninguna definición de pipeline de CI/CD.

#### Acceptance Criteria

1. FOR ALL fases k y FOR ALL módulos m migrados en la fase k, THE Generador_Strangler SHALL generar un artefacto de rollback del módulo m que devuelve las rutas de m al monolito y mantiene las rutas de los demás módulos migrados (prueba de propiedades: el resultado del rollback es igual a la fase k sin el módulo m).
2. WHEN se aplica el rollback de un módulo, THE rutas de los demás módulos migrados SHALL permanecer sin cambio.
3. FOR ALL fases k y módulos m, aplicar el rollback de m dos veces SHALL producir el mismo resultado que aplicarlo una vez (idempotencia).
4. THE `DEPLOYMENT_GUIDE.md` SHALL documentar el paso de rollback por módulo y la forma de invocarlo desde un pipeline de CI/CD, y THE Generador_Strangler SHALL abstenerse de generar la definición de un pipeline de CI/CD (decisión P-13, resuelta: el usuario confirmó no generarla).

### Requirement 12: Skill 03 — IaC de Fargate y App Runner

**User Story:** Como arquitecto que recibe una recomendación de Fargate o App Runner, quiero que el Conjunto_Skills genere la infraestructura de ese servicio, para que la recomendación del Analizador sea ejecutable.

**Fuente:** OE3 (IaC para Fargate); ALC-T (servicios objetivo: Lambda, Fargate, App Runner); RES (Skill 1, recomendación de servicio objetivo). Sujeto a la suposición S-2. Decisión P-8, resuelta: el usuario confirmó el valor por defecto, es decir, el Generador_Strangler genera Fargate (OE3) y App Runner (ALC-T lista ambos servicios, aunque OE3 solo nombra Fargate), y no aloja el monolito.

#### Acceptance Criteria

1. WHERE el Manifiesto contiene endpoints con `compute_target = fargate`, THE Generador_Strangler SHALL generar una Plantilla_SAM con clúster ECS, definición de tarea, servicio Fargate, grupo de destino y grupo de logs, con subredes y grupos de seguridad recibidos como parámetros que coinciden con las salidas de la plantilla de VPC del Generador_Persistencia.
2. WHERE el Manifiesto contiene endpoints con `compute_target = app_runner`, THE Generador_Strangler SHALL generar una Plantilla_SAM con un recurso `AWS::AppRunner::Service` y su configuración de observabilidad.
3. WHEN el Manifiesto no contiene endpoints de `fargate` ni de `app_runner`, THE Generador_Strangler SHALL omitir esas plantillas y SHALL informar en la consola y en la guía que ningún endpoint las requiere.
4. THE Suite_Pruebas SHALL ejercitar el criterio 1 y el criterio 2 con un Manifiesto de prueba que contiene al menos un endpoint de cada destino, y SHALL validar las plantillas resultantes con cfn-lint.
5. FOR ALL plantillas de Fargate y App Runner generadas, THE rol de ejecución SHALL conceder únicamente los permisos de extracción de imagen, escritura de logs y lectura de los parámetros SSM que la plantilla declara.

### Requirement 13: Skill 04 — Evaluación de estrategias de almacenamiento

**User Story:** Como arquitecto que decide cómo reemplazar el guardado de archivos en disco, quiero que el Generador_Uploads compare las estrategias de almacenamiento con sus costos y restricciones, para elegir con criterios explícitos y no por defecto.

**Fuente:** RES (Skill 4, "migrador de uploads con evaluación de estrategias de almacenamiento"); PLA (decisiones arquitectónicas con tradeoffs, por ejemplo pre-signed URLs frente a CloudFront); OE3 (lógica de recomendación). Decisión P-10, resuelta: el usuario confirmó el conjunto de estrategias por defecto.

#### Acceptance Criteria

1. WHEN el Generador_Uploads detecta endpoints con el anti-patrón `AP-local-filesystem`, THE Generador_Uploads SHALL generar un documento de evaluación que compara las estrategias de la decisión P-10, resuelta: POST prefirmado a S3, carga a través de API Gateway y Lambda, sistema de archivos EFS y distribución con CloudFront.
2. FOR ALL estrategias evaluadas, THE documento SHALL completar las dimensiones límite de tamaño de carga, costo, latencia, cambio de contrato para el cliente, seguridad y complejidad operativa (la prueba verifica que ninguna celda de la tabla está vacía).
3. FOR ALL endpoints detectados, THE documento SHALL indicar la estrategia recomendada y justificarla con al menos un dato tomado del Manifiesto o de las opciones `--max-file-size` y `--allowed-extensions`.
4. THE Generador_Uploads SHALL generar IaC únicamente para la estrategia seleccionada, y THE documento SHALL indicar qué estrategias evaluadas quedan sin IaC.
5. WHEN el Manifiesto no contiene endpoints con `AP-local-filesystem`, THE Generador_Uploads SHALL terminar con el código de salida 2 y un mensaje que indica que no hay subida de archivos a disco (comportamiento actual documentado en el `README.md`).

### Requirement 14: Skill 04 — Bucket S3 y POST prefirmado seguros, con trazado X-Ray y contrato documentado

**User Story:** Como desarrollador que migra la subida de archivos, quiero un bucket S3 privado y una función de POST prefirmado que exija autenticación, para que la carga directa a S3 no exponga el bucket.

**Fuente:** OE3 (IaC para S3 y Lambda); PLA (cambios de contrato externo, ruptura de la API al migrar uploads); ETI (endpoints sin autenticación, buckets S3 públicos, mínimo privilegio); ALC-T (X-Ray). Convierte en prueba normal una prueba `xfail` estricta del Generador_Uploads.

#### Acceptance Criteria

1. THE plantilla del bucket generada SHALL bloquear todo acceso público, cifrar los objetos en reposo y restringir CORS a los orígenes indicados.
2. WHEN el Generador_Uploads publica el endpoint `/upload-url`, THE plantilla SHALL asociar un authorizer al método, de modo que una petición sin token no invoque la Lambda_Presigned_Generada; el mecanismo concreto de asociación se define en el diseño.
3. IF las opciones del generador resultan en un origen CORS con comodín `*`, THEN THE Generador_Uploads SHALL emitir una advertencia en la consola y en la guía.
4. THE rol de la Lambda_Presigned_Generada SHALL conceder únicamente `s3:PutObject` sobre el prefijo de subida del bucket.
5. THE Lambda_Presigned_Generada SHALL emitir un POST prefirmado con la condición `content-length-range`, la clave exacta del objeto y el `Content-Type`, y SHALL sanear el nombre de archivo del cliente.
6. THE Lambda_Presigned_Generada SHALL declarar `Tracing: Active` y THE etapa del API SHALL declarar `TracingEnabled: true`.
7. THE guía del Generador_Uploads SHALL documentar el cambio de contrato (de `multipart/form-data` a dos pasos) y el procedimiento para actualizar el cliente.
8. THE Suite_Pruebas SHALL contener la prueba de `/upload-url` autenticado sin marca `xfail` y en verde.

### Requirement 15: Skill 05 — Validación real de plantillas y código generados

**User Story:** Como desarrollador que recibe la salida de los Skills 02 a 04, quiero que el Validador detecte plantillas inválidas con herramientas reales, para no recibir un "Validación EXITOSA" sobre una plantilla que no se despliega.

**Fuente:** RES (Skill 5, "validador post-generación que verifica la completitud del output"); FAS-3 (e); MET-3 (una plantilla inválida no puede desplegarse). Convierte en prueba normal la prueba `xfail` estricta del Validador.

#### Acceptance Criteria

1. WHEN el Validador valida una plantilla, THE Validador SHALL ejecutar cfn-lint, informar cada hallazgo de nivel Error con regla, línea y mensaje, y declarar inválida la plantilla que tenga al menos un hallazgo.
2. WHERE SAM_CLI está instalado, THE Validador SHALL ejecutar además `sam validate --lint` e informar su resultado.
3. WHILE SAM_CLI no está instalado, THE Validador SHALL informar `sam validate` como "no ejecutado" y SHALL abstenerse de contarlo como aprobado.
4. IF cfn-lint no está disponible, THEN THE Validador SHALL terminar con un mensaje que indica cómo instalarlo y con el estado `no verificado`, y SHALL abstenerse de emitir "Validación EXITOSA".
5. FOR ALL archivos de código Lambda generados, THE Validador SHALL verificar la sintaxis Python con `ast`, la presencia de `lambda_handler` y la declaración de las dependencias de terceros en el `requirements.txt` del paquete.
6. THE reporte del Validador SHALL declarar `deployment_ready = true` únicamente cuando todos los pasos de validación ejecutados pasan, y SHALL listar los pasos no ejecutados.
7. THE Suite_Pruebas SHALL contener la prueba de rechazo de la plantilla S3 inválida sin marca `xfail` y en verde.

### Requirement 16: Skill 05 — Completitud por endpoint y seguimiento de las 14 brechas

**User Story:** Como investigador que calcula el esfuerzo residual, quiero que el Validador informe la completitud endpoint por endpoint y el estado real de cada brecha, para alimentar la evaluación con datos y no con constantes.

**Fuente:** RES (Skill 5, verifica la completitud del output); OE1 (Matriz_Brechas); MET-2 (el Esfuerzo_Residual depende del Estado_Brecha de cada brecha); OE4.

#### Acceptance Criteria

1. FOR ALL endpoints del Manifiesto, THE Validador SHALL informar cuatro verificaciones separadas: ruta en la fase final, definición de cómputo, autorización conforme a `auth_required` y resolución de sus anti-patrones bloqueantes.
2. WHEN un endpoint tiene `requires_architectural_transformation = true`, THE Validador SHALL contarlo aparte de los endpoints de despliegue directo e informar ambas cifras (para el Monolito_Referencia: 28 directos y 1 con transformación), y SHALL abstenerse de contarlo como directo.
3. FOR ALL brechas de la Matriz_Brechas, THE Validador SHALL informar el Estado_Brecha (`cerrada`, `parcial` o `sin_automatizar`, con las definiciones de R21.2) y la evidencia que lo motiva: archivo y texto o recurso hallado y, para `cerrada`, el identificador de la prueba automatizada que verifica el artefacto.
4. THE Validador SHALL derivar el número total de brechas de la Matriz_Brechas, y SHALL abstenerse de usar una constante (hoy `total_gaps_in_manifest = 14` en `validate_infrastructure.py`, línea 405, y solo 3 brechas verificadas).
5. WHEN la prueba de mutación elimina de la salida un recurso que cierra una brecha (por ejemplo `DBProxy` o una alarma de CloudWatch), THE Validador SHALL cambiar el estado de esa brecha a uno de menor cierre, en el orden `cerrada`, `parcial`, `sin_automatizar`.
6. THE Validador SHALL escribir `gap-coverage.json` con el Estado_Brecha y la evidencia de cada brecha, en un formato que el Medidor consume sin transformación manual (R21).
7. FOR ALL brechas que exigen una decisión humana inevitable (GAP-03, fail-open frente a fail-closed, y GAP-14, idempotencia y reintentos), THE Validador SHALL informar como máximo el estado `parcial`.

### Requirement 17: Skill 05 — Observabilidad en CloudWatch y X-Ray

**User Story:** Como responsable de operar la aplicación migrada, quiero alarmas, tableros y filtros de métricas generados a partir del Manifiesto, para detectar fallos de las funciones, del API y de la base de datos sin construir la observabilidad a mano.

**Fuente:** OG (capa de observabilidad); PLA (ninguna herramienta configuró alarmas, tableros ni métricas personalizadas de CloudWatch); OE3 (IaC para CloudWatch); ALC-T (CloudWatch, X-Ray); ALC-X (sin modificar la lógica de negocio). Decisión P-1 (a), resuelta: la observabilidad vive en el Skill 05, como indica la tesis, y el Skill 05 conserva además su función de validación (suposición S-1).

#### Acceptance Criteria

1. WHEN el Validador procesa el Manifiesto y las plantillas de los demás Skills, THE Validador SHALL generar una Plantilla_SAM de observabilidad con alarmas de CloudWatch por función Lambda (errores, limitaciones de concurrencia y duración), alarmas del API (respuestas 5XX y latencia), alarmas de la capa de datos (conexiones del RDS Proxy y capacidad de Aurora), un tablero de CloudWatch por módulo y un tema SNS como destino de las alarmas.
2. THE Plantilla_SAM de observabilidad SHALL definir filtros de métricas sobre los grupos de logs de las funciones para producir métricas personalizadas a partir de los logs, y SHALL abstenerse de instrumentar el código de los handlers (ALC-X).
3. THE umbrales de alarma y la retención de logs SHALL ser parámetros con valores por defecto documentados en la guía, porque los acuerdos de nivel de servicio del negocio no están en el código fuente.
4. FOR ALL funciones definidas en las plantillas generadas por el Conjunto_Skills, THE Plantilla_SAM de observabilidad SHALL incluir al menos una alarma y un grupo de logs con retención definida (prueba de propiedades: al añadir una función a una plantilla de prueba, el Validador informa la alarma faltante).
5. THE Validador SHALL informar GAP-09 como `cerrada` únicamente WHEN cfn-lint reporta cero errores y la salida contiene alarma, tablero, filtro de métricas y trazado X-Ray para cada función.
6. THE Suite_Pruebas SHALL validar la Plantilla_SAM de observabilidad del Monolito_Referencia con cfn-lint.

### Requirement 18: Skill 05 — Operación: pruebas, datos de desarrollo y entorno local

**User Story:** Como desarrollador que opera la migración, quiero pruebas generadas para los handlers, un script de datos de desarrollo y la configuración para ejecutar localmente, para cerrar las brechas del plano operacional sin escribirlas a mano.

**Fuente:** OG (capa de operación); PLA (la capa de operación carecía de tests unitarios y de integración y de scripts de datos); Matriz_Brechas (GAP-10, GAP-11, GAP-13, asignadas al Skill 05 según la tesis); ALC-X (sin migración de datos en producción). Decisión P-1 (a) y decisión P-9 (incluir), resueltas: la operación vive en el Skill 05 (suposición S-1) y el script de datos de desarrollo se mantiene; sigue excluida cualquier migración de datos de producción.

#### Acceptance Criteria

1. WHEN el Validador procesa el Manifiesto, THE Validador SHALL generar, para cada endpoint de despliegue directo, un evento de ejemplo de API Gateway y una prueba `pytest` que invoca el handler con ese evento y verifica el código de estado y el formato de la respuesta (la ruta del handler es un parámetro; si el archivo no existe, la prueba se omite con un mensaje explícito).
2. THE pruebas generadas para el Authorizer_Generado y para la Lambda_Presigned_Generada SHALL ejecutarse en la Suite_Pruebas y pasar, con casos de éxito y de error.
3. THE Validador SHALL generar un script de datos de desarrollo a partir de los modelos adaptados, parametrizado por la URL de la base de datos, que requiere una confirmación explícita del destino antes de escribir y que el Validador nunca ejecuta.
4. THE Validador SHALL generar la configuración de ejecución local (archivo de variables de entorno y comando `sam local start-api`), y FOR ALL funciones de las plantillas generadas, las claves del archivo de variables SHALL ser iguales a las variables de entorno que la función declara.
5. THE Validador SHALL abstenerse de ejecutar las pruebas generadas, el script de datos y `sam local` durante la generación.
6. THE Validador SHALL informar GAP-10, GAP-11 y GAP-13 como `cerrada` únicamente WHEN los artefactos correspondientes existen y la prueba del criterio 2 pasa.

### Requirement 19: Evaluación (OE1) — Matriz de Brechas y línea base reproducibles

**User Story:** Como investigador que defiende el OE1, quiero una Matriz_Brechas legible por máquina con identificadores consistentes y la evidencia del experimento preliminar, para que los cinco Skills y el Medidor usen el mismo catálogo de brechas.

**Fuente:** OE1 (clasificar los gaps por capa arquitectónica, causa raíz y severidad); FAS-1 (formalizar y documentar el experimento preliminar y producir la Matriz de Brechas); PLA (cuatro causas raíz). Criterios 5, 6 y 15: FAS-1 (sec. 6.4, "se formaliza y documenta el experimento empírico preliminar realizado con Claude y Kiro") y PLA (sec. 1.1, cifras de ambas herramientas). Criterios 8 a 14: OE1 (sec. 2.2, "mediante la ejecución de experimentos controlados con Claude y Kiro sobre un monolito de referencia, clasificando los gaps por capa arquitectónica, causa raíz y severidad"), porque hoy la Matriz_Brechas solo contiene las 14 brechas de Kiro, y PLA (sec. 1.1, "ambas herramientas fallaron sistemáticamente en las mismas áreas"). Decisiones P-16 y P-17, resueltas por el usuario.

#### Acceptance Criteria

1. THE repositorio SHALL contener la Matriz_Brechas en un archivo JSON o YAML que registra, por cada brecha, identificador, descripción, Capa, causa raíz, severidad, esfuerzo en días-persona según la Rúbrica y Skill responsable (o `ninguno`).
2. THE Matriz_Brechas SHALL clasificar cada brecha en exactamente una Capa (persistencia, autenticación, observabilidad, operación u `otra` con justificación) y en exactamente una de las cuatro causas raíz de PLA (falta de contexto del entorno, decisión arquitectónica con tradeoffs, cambio de contrato externo, ausencia de código de infraestructura y operaciones).
3. FOR ALL identificadores de brecha que usan los cinco Skills, su documentación y el Medidor, THE Suite_Pruebas SHALL verificar que el identificador existe en la Matriz_Brechas y que la descripción asociada no la contradice (hoy GAP-01 significa "routing manual" en `GAP_ANALYSIS.md` y "connection pooling" en el Validador, y GAP-06 significa "VPC y cold start" en `GAP_ANALYSIS.md` y `AP-session-flask` en el Analizador; decisión P-7, resuelta: el usuario confirmó que la numeración canónica es la de `GAP_ANALYSIS.md` y que el catálogo no se amplía).
4. THE Matriz_Brechas SHALL reproducir las cifras del Baseline: 14 brechas, 3 críticas (GAP-02, GAP-05, GAP-07) y una suma de esfuerzo que la prueba calcula en 36,75 días-persona con los valores puntuales de `GAP_ANALYSIS.md`, con la diferencia respecto del rango de 37 a 40 días-persona del anteproyecto declarada en el mismo archivo.
5. THE repositorio SHALL conservar, para el experimento preliminar con Kiro, el prompt exacto, la fecha (2026-04-16) y la salida archivada (`monolith/serverless_taller/`), y SHALL registrar la versión de Kiro como "versión disponible en abril de 2026; número de versión no registrado (`session.json` no lo guarda)", sin atribuir un número de versión. La exportación completa de la sesión y la carpeta `Prueba-monolito/` no forman parte del repositorio, que solo conserva la documentación de los Skills y lo necesario para evaluarlos (decisión P-16).
6. THE informe de evaluación SHALL citar las cifras de Claude tal como las declara el anteproyecto (aproximadamente 18 % de cobertura funcional, 4 de 29 funciones Lambda con código funcional y 78 gaps; sec. 1.1), sin modificarlas, y SHALL registrar su procedencia: el Informe_Claude, fechado 2026-04-16 y conservado fuera del repositorio, generado con el modelo Claude Sonnet 4.6 (dato declarado por el usuario, sin confirmación en archivo; el informe solo dice "Claude (Anthropic)"). El Informe_Claude registra una cobertura de 13,8 % (4 de 29 endpoints con código), "aproximadamente 15-20 % de lo necesario para un despliegue funcional" y "78 gaps documentados" en su resumen, y un inventario detallado de 18 brechas (un informe en Markdown de la misma fecha, aportado por el usuario, enumera 22; la Tabla_Equivalencias de los criterios 8 a 14 cubre solo el inventario de 18 de la versión en Word).
7. THE `EXPERIMENT_DESIGN.md` SHALL registrar la decisión de no re-ejecutar T1 (Claude) ni T2 (Kiro) y su motivo (S-6).
8. THE repositorio SHALL contener la Tabla_Equivalencias, un archivo legible por máquina (`experiment/claude_gap_equivalences.json`, con la vista `experiment/claude_gap_equivalences.md`) que asigne cada una de las 18 brechas del Inventario_Claude a exactamente una de las 14 brechas GAP-01 a GAP-14 de la Matriz_Brechas o a `sin_equivalente` con justificación.
9. THE Tabla_Equivalencias SHALL identificar las brechas del Inventario_Claude con el prefijo `CL-` (CL-01 a CL-18), porque las numeraciones GAP-NN del informe de Claude en Word, del informe de Claude en Markdown y de la Matriz_Brechas de Kiro coinciden con significados distintos.
10. THE Tabla_Equivalencias SHALL asignar una equivalencia únicamente cuando la descripción de la brecha de Claude coincide con claridad con la de la brecha de Kiro, SHALL asignar `sin_equivalente` ante cualquier duda y SHALL registrar en cada fila la justificación de la decisión.
11. FOR ALL brechas CL- con equivalencia, THE Tabla_Equivalencias SHALL registrar la Capa y la causa raíz de la brecha de Kiro asignada, y FOR ALL brechas `sin_equivalente`, THE Tabla_Equivalencias SHALL clasificarlas en exactamente una Capa y en exactamente una de las cuatro causas raíz de PLA.
12. THE Tabla_Equivalencias SHALL abstenerse de introducir cifras nuevas y de alterar las del anteproyecto: conserva el esfuerzo de cada brecha de Claude en horas, tal como lo declara el Informe_Claude, sin sumarlo ni compararlo con los días-persona de la Rúbrica, y la Rúbrica de MET-2 sigue siendo solo la de `GAP_ANALYSIS.md` (36,75 días-persona, R21.1).
13. FOR ALL filas de la Tabla_Equivalencias, THE campo `revision` SHALL contener el texto "propuesta del agente, pendiente de revisión del investigador".
14. THE Suite_Pruebas SHALL verificar de forma estructural que cada identificador CL-01 a CL-18 aparece exactamente una vez, que todo destino distinto de `sin_equivalente` existe en la Matriz_Brechas, que cada fila lleva una justificación, que la Capa y la causa raíz de las filas con equivalencia son iguales a las de su destino, que la tabla no contiene ninguna suma ni total de esfuerzo y que la vista `.md` coincide con el archivo JSON.
15. THE `EXPERIMENT_DESIGN.md` SHALL aclarar que la fila T1 de su tabla de tratamientos ("Claude 3.5 Sonnet sin contexto especializado", con API y prompt manual) describe un T1 formal que no se ejecutó (criterio 7), y que el experimento preliminar con Claude fue otro: una sesión de chat con Claude Sonnet 4.6 (dato declarado por el usuario).

### Requirement 20: Evaluación (OE4) — Métrica 1, cobertura funcional

**User Story:** Como investigador que defiende el OE4, quiero medir la cobertura funcional con la definición del anteproyecto, con el mismo procedimiento para el Baseline y T3 y en dos entornos de base de datos fijados antes de medir, para que la comparación sea válida y para separar la contribución de la infraestructura entregada de la calidad del código de los handlers.

**Fuente:** MET-1 (endpoints con función Lambda o contenedor Fargate con código funcional: handler completo, validación de entrada, acceso a base de datos, respuesta HTTP); OE4 (mismo monolito de referencia, umbral superior a 85 %). Decisión P-3 = B con A como precondición, resuelta: "funcional" se mide ejecutando el handler localmente con un evento de API Gateway contra PostgreSQL real en Docker y comprobando estado y cuerpo, con el análisis estático como precondición. La medición sirve sobre todo para probar la capa de persistencia (R6 y R7). Decisión P-15, resuelta: MET-1 se mide en dos entornos por tratamiento (Entorno_Entregado y Entorno_Común), con la regla fijada antes de medir. Motivo: los cinco handlers de T3 son los del Baseline, de modo que con un esquema único para ambos las dos cifras serían iguales y MET-1 no mostraría contribución alguna de los Skills. Verificación en el código del Baseline: V11.

#### Acceptance Criteria

1. THE Medidor SHALL calcular la Cobertura_Funcional como el número de Endpoint_Funcional dividido por `total_endpoints` del Manifiesto, multiplicado por 100, y SHALL informarla como "N de 29 (X %)" para cada combinación de tratamiento, Entorno y Variante (R20.17).
2. FOR ALL endpoints, THE Medidor SHALL ejecutar primero la verificación estática (precondición) y registrar con su evidencia tres comprobaciones independientes sobre el handler: validación de entrada, acceso a base de datos y respuesta HTTP, y SHALL pasar a la verificación dinámica solo los endpoints cuyas tres comprobaciones pasan.
3. FOR ALL endpoints que pasan la verificación estática, THE Medidor SHALL ejecutar el handler localmente con un evento de API Gateway contra PostgreSQL_Prueba, en cada Entorno (R20.12), y SHALL comprobar el código de estado y el cuerpo de la respuesta contra el resultado esperado del caso de prueba del endpoint, derivado de la respuesta del Monolito_Referencia con los mismos datos.
4. THE Medidor SHALL clasificar un endpoint como Endpoint_Funcional únicamente cuando pasa la verificación estática y la verificación dinámica.
5. WHEN el Medidor evalúa el Baseline y T3, THE Medidor SHALL aplicar a ambos tratamientos el mismo procedimiento, la misma versión del Monolito_Referencia (verificada por hash), la misma imagen de PostgreSQL_Prueba y los mismos casos de prueba por endpoint, y SHALL diferenciar a los tratamientos únicamente por el esquema y los datos de cada Entorno (R20.6, R20.13).
6. THE Medidor SHALL crear el esquema de PostgreSQL_Prueba de T3 en el Entorno_Entregado, y el de ambos tratamientos en el Entorno_Común, aplicando sin editarla la revisión inicial de Alembic que genera el Generador_Persistencia (R7) sobre una base vacía, y SHALL cargar los mismos datos de partida en todo Entorno que tenga esquema, de modo que la verificación dinámica ejerza también la capa de persistencia.
7. THE Medidor SHALL comparar la cifra principal de T3 (R20.16) con el umbral de MET-1 (más de 85 %, es decir, al menos 25 de 29 endpoints), SHALL informar la cifra comparable del Baseline junto con la cifra de 62 % del anteproyecto y SHALL declarar que el 62 % es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una proporción de endpoints.
8. THE Medidor SHALL ejecutar las verificaciones de MET-1 contra PostgreSQL_Prueba y sin usar recursos de AWS, porque la evaluación sobre infraestructura desplegada (opción C de P-3) no es necesaria para medir MET-1.
9. IF PostgreSQL_Prueba no está disponible (R7.9), THEN THE Medidor SHALL informar MET-1 como `no medido` para ambos tratamientos, Entornos y Variantes, y THE informe de evaluación SHALL abstenerse de declarar medida la Métrica 1 y de declarar cumplido su umbral.
10. FOR ALL Endpoint_Funcional de T3, THE informe SHALL indicar si el handler lo generó un Skill, lo generó Kiro durante la sesión o se reutilizó del Baseline (R23).
11. FOR ALL ejecuciones repetidas del Medidor sobre la misma entrada, THE Medidor SHALL producir los mismos conteos en cada tratamiento, Entorno y Variante (prueba de determinismo).
12. THE Medidor SHALL medir cada tratamiento (Baseline y T3) en dos Entornos, el Entorno_Entregado y el Entorno_Común, ambos creados desde una base vacía de la misma imagen de PostgreSQL_Prueba.
13. WHEN el Medidor prepara el Entorno_Entregado del Baseline, THE Medidor SHALL dejar PostgreSQL_Prueba sin tablas y sin datos, porque la salida del Baseline no crea ninguna tabla: `shared/db.py` define `Base`, `get_engine`, `get_session` y `DBSession` sin invocar `create_all`, ningún handler crea tablas ni aplica migraciones, `serverless.yml` deja RDS como comentario (GAP-07) y el `README.md` del Baseline presenta la creación del esquema como paso manual, con la Lambda de administración que ejecutaría `create_all` declarada "no incluida" (GAP-05).
14. THE Suite_Pruebas SHALL verificar mediante análisis AST que los archivos Python de `monolith/serverless_taller/functions/` y `monolith/serverless_taller/shared/` no contienen llamadas a `create_all`, `create_table`, `drop_all` ni a Alembic, de modo que el criterio 13 siga reflejando lo que el Baseline entregó; si esa verificación falla, la regla del criterio 18 se revisa antes de medir.
15. IF un endpoint falla en un Entorno por una diferencia entre el modelo de su handler y el esquema de ese Entorno, THEN THE Medidor SHALL contarlo como no funcional en ese Entorno y SHALL registrar la diferencia, sin modificar el esquema ni el handler más allá de las correcciones de la Variante `with_declared_corrections`.
16. THE Medidor SHALL tomar como cifra principal de MET-1 la de T3 en el Entorno_Entregado con la Variante `with_declared_corrections`, como cifra comparable la del Baseline en su Entorno_Entregado con la misma Variante, y como control las cifras de ambos tratamientos en el Entorno_Común.
17. THE Medidor SHALL informar, una junto a otra y sin omitir ninguna, las ocho cifras "N de 29 (X %)" que resultan de combinar los dos tratamientos, los dos Entornos y las dos Variantes (`as_delivered` y `with_declared_corrections`), marcando cuál es la principal, cuál la comparable y cuáles son de control.
18. THE regla de medición de MET-1 (Entornos, Variantes, cifra principal, cifra comparable y control) SHALL registrarse en `experiment/EXPERIMENT_DESIGN.md` en un commit anterior a la medición y SHALL permanecer sin modificación después de conocer el resultado (la prueba compara el hash del commit de la regla, registrado en los resultados de MET-1, con el historial de git y verifica que la sección de la regla no cambió después de ese commit).
19. THE documentación de la medición (`experiment/REPRODUCIR.md`) SHALL incluir, como precondición de MET-1, iniciar Docker Desktop y comprobar que `docker ps` responde sin error, porque el CLI de Docker 29.1.3 está instalado en el equipo del usuario pero su motor no estaba corriendo el 2026-12-03 ni el 2026-12-11 (V10).

### Requirement 21: Evaluación (OE4) — Métrica 2, esfuerzo residual

**User Story:** Como investigador que defiende el OE4, quiero calcular el esfuerzo residual con una rúbrica versionada antes de medir T3, para demostrar la reducción de al menos 60 % sin ajustar la rúbrica a los resultados.

**Fuente:** MET-2 (días-persona según la rúbrica de la Fase 1; reducción de al menos 60 % frente al Baseline); FAS-1 (la rúbrica asigna un esfuerzo estándar por tipo de gap); OE4. Decisión P-4, resuelta por criterio delegado por el usuario (suposición S-4): una Rúbrica por brecha con los valores de `GAP_ANALYSIS.md`, sec. 4, y Estado_Brecha determinado por evidencia objetiva.

#### Acceptance Criteria

1. THE repositorio SHALL contener la Rúbrica versionada (`experiment/rubric.json`), con el esfuerzo estándar de cada brecha tomado de `monolith/serverless_taller/GAP_ANALYSIS.md`, sec. 4, con 1 día-persona igual a 8 horas y estos valores puntuales en días-persona: GAP-01 2; GAP-02 5 (el "5+" de la fuente se toma como 5); GAP-03 1; GAP-04 0,25; GAP-05 5; GAP-06 2; GAP-07 5; GAP-08 2; GAP-09 4; GAP-10 4; GAP-11 0,5; GAP-12 1; GAP-13 2; GAP-14 3; suma 36,75.
2. FOR ALL brechas, THE Medidor SHALL tomar el Estado_Brecha de `gap-coverage.json` (R16) con estas definiciones, determinadas por evidencia objetiva: `cerrada` cuando un Skill genera el artefacto que elimina la tarea descrita en la brecha y una prueba automatizada lo verifica; `parcial` cuando el Skill solo detecta, recomienda, documenta o genera una parte, o cuando la brecha exige una decisión humana que el Skill no toma; `sin_automatizar` cuando ningún artefacto de los Skills la toca. Las brechas que exigen una decisión humana inevitable (GAP-03, fail-open frente a fail-closed, y GAP-14, idempotencia y reintentos) llegan como máximo a `parcial`.
3. THE Medidor SHALL calcular la Cifra_Principal del Esfuerzo_Residual como la suma, sobre las 14 brechas, del esfuerzo de la Rúbrica multiplicado por el factor de su estado: `cerrada` 0 %, `parcial` 50 % y `sin_automatizar` 100 %.
4. THE Medidor SHALL informar siempre, junto con la Cifra_Principal, las dos Cotas: `parcial` al 100 % (cota conservadora) y `parcial` al 0 % (cota optimista).
5. THE Medidor SHALL calcular la reducción como (Esfuerzo_Baseline − Esfuerzo_T3) / Esfuerzo_Baseline × 100 para la Cifra_Principal y para cada Cota, SHALL evaluar el umbral de MET-2 (al menos 60 %; con 36,75 días-persona de línea base, un Esfuerzo_T3 de 14,7 días-persona o menos) sobre la Cifra_Principal, y SHALL informar el rango completo.
6. IF solo la Cota optimista alcanza el umbral de MET-2, THEN THE informe de evaluación SHALL declararlo y SHALL abstenerse de declarar cumplido el umbral, que se evalúa sobre la Cifra_Principal.
7. THE Medidor SHALL aplicar la misma Rúbrica, los mismos estados y las mismas ponderaciones al Baseline y a T3, y SHALL asignar al Baseline el estado `sin_automatizar` en las 14 brechas de `GAP_ANALYSIS.md`, de modo que el Esfuerzo_Baseline sea 36,75 días-persona (la suma de la Rúbrica) y el umbral de reducción se calcule sobre esa suma.
8. THE Medidor SHALL informar la diferencia entre el Esfuerzo_Baseline de 36,75 días-persona y el rango de 37 a 40 días-persona del anteproyecto.
9. THE Rúbrica y la regla de la Cifra_Principal SHALL estar versionadas en un commit anterior al cálculo del Esfuerzo_Residual de T3 y SHALL permanecer sin modificación después de conocer el resultado (la prueba compara el hash del commit de la Rúbrica registrado en el resultado de T3 con el historial de git y verifica que el archivo de la Rúbrica no cambió después de ese commit).
10. IF una brecha de T3 depende de código reutilizado del Baseline (por ejemplo `revocar_token()`, que escribe `jti` y `expira_en` mientras la tabla generada exige `token_jti` y `expires_at`), THEN THE Medidor SHALL abstenerse de asignarle el estado `cerrada` y SHALL citar la prueba que la documenta.
11. FOR ALL asignaciones de Estado_Brecha, THE Medidor SHALL calcular una Cifra_Principal igual a 0 cuando todas las brechas están `cerrada`, igual al Esfuerzo_Baseline cuando todas están `sin_automatizar` y no mayor cuando una brecha pasa de `sin_automatizar` a `parcial` o a `cerrada` o de `parcial` a `cerrada`, y la Cota optimista SHALL ser menor o igual que la Cifra_Principal y esta menor o igual que la Cota conservadora (prueba de propiedades).

### Requirement 22: Evaluación (OE4) — Métrica 3, tasa de desplegabilidad con autorización explícita

**User Story:** Como investigador que defiende el OE4, quiero medir la desplegabilidad con `sam deploy` en un primer intento y solo con mi autorización escrita, para obtener una cifra defendible sin incurrir en costos que no autoricé.

**Fuente:** MET-3 (recursos del template SAM que se despliegan con `sam deploy` en el primer intento sin modificación manual; umbral superior a 80 %); ALC-S (acceso a una cuenta de AWS para validar la desplegabilidad); ALC-X (evaluación en entorno de pruebas); ETI (costos operativos no anticipados). Decisiones P-5 (criterio delegado por el usuario), P-6 y P-11, resueltas. P-11 se resolvió con una modificación: el Baseline se mide con el procedimiento de los criterios 17 a 21, que se apoya en FAS-1 (sec. 6.4: el baseline establece, entre otras, la "tasa de desplegabilidad") y en la sec. 6.5 (cada métrica se tabula sin Skills frente a con Skills, y la desplegabilidad "se mide ejecutando sam deploy sobre el output de Kiro y registrando el resultado (éxito/fallo) por recurso"). Por decisión firme del usuario, MET-3 se mide con `sam deploy` real, como dice el anteproyecto; la validación de sintaxis (cfn-lint, `sam validate`) sigue siendo la regla de las demás puertas y no sustituye a MET-3.

#### Acceptance Criteria

1. THE repositorio SHALL contener `experiment/DEPLOY_AUTHORIZATION.md`, que registra la Autorización_Despliegue del usuario con sus términos: cuenta de AWS 123677442970, región us-east-1, uso exclusivo para medir la Métrica 3, las condiciones de los criterios 5 a 9 y la fecha de registro, que el documento anota al crearse.
2. WHILE no exista una Autorización_Despliegue vigente registrada en `experiment/DEPLOY_AUTHORIZATION.md`, THE Medidor SHALL abstenerse de crear, modificar o eliminar recursos en AWS e informar la Métrica 3 como "no medida", sin estimarla a partir de cfn-lint ni de `sam validate`.
3. THE documentación de la medición (`experiment/REPRODUCIR.md`) SHALL incluir los pasos de instalación de SAM_CLI en el equipo del usuario y la comprobación de su versión (`sam --version`) como precondición de la medición, junto con la comprobación de AWS CLI v2 y de que el motor de Docker responde (`docker ps` sin error; si falla, iniciar Docker Desktop, R20.19).
4. IF SAM_CLI no está instalado o una plantilla no pasa `sam validate --lint`, THEN THE Medidor SHALL terminar sin desplegar e informar el motivo y las instrucciones de instalación.
5. IF la cuenta o la región activas de AWS CLI difieren de las que registra la Autorización_Despliegue (123677442970 y us-east-1), THEN THE Medidor SHALL terminar sin crear ningún recurso.
6. WHEN existe una Autorización_Despliegue vigente, THE Medidor SHALL ejecutar antes de cualquier despliegue un simulacro sin llamadas a AWS (`-DryRun` de `experiment/treatment-3/redeploy_all.ps1` o equivalente) y SHALL abstenerse de desplegar si el simulacro falla; la prueba comprueba que el simulacro no invoca la CLI de AWS.
7. WHEN existe una Autorización_Despliegue vigente, THE Medidor SHALL presentar antes de desplegar la lista de recursos con costo (NAT Gateway, Aurora Serverless v2, RDS Proxy y los demás que las plantillas definen) con una estimación por hora y una estimación total de la sesión (tarifa por hora multiplicada por la duración prevista, con la fuente y la fecha de las tarifas).
8. WHILE la estimación total no supere 10 USD, THE Medidor SHALL desplegar sin solicitar una nueva autorización, y IF la estimación total supera 10 USD, THEN THE Medidor SHALL esperar la confirmación del usuario antes de desplegar.
9. WHEN termina la medición, THE Medidor SHALL borrar el mismo día toda la infraestructura creada con el script de limpieza (`experiment/treatment-3/cleanup_infrastructure.ps1`) y SHALL verificar que no quedan stacks del experimento (prefijo `kiro-migration`) ni bucket `kiro-lambda-code-*` en la cuenta 123677442970 y la región us-east-1.
10. WHEN el Medidor despliega, THE Medidor SHALL ejecutar el primer intento como una sola pasada en el orden que indica la guía de despliegue, sin editar ningún archivo generado y con solo los parámetros que declaran las plantillas, y SHALL registrar los valores de parámetros suministrados.
11. THE Medidor SHALL calcular la Tasa_Desplegabilidad como el número de recursos lógicos desplegados con éxito en el primer intento dividido por el total de recursos lógicos del denominador (criterio 14), contando cada recurso tal como lo ve CloudFormation tras la transformación SAM, y SHALL compararla con el umbral de MET-3 (más de 80 %).
12. FOR ALL recursos de las plantillas, THE Medidor SHALL registrar el estado final de los eventos del stack de CloudFormation y su instante; IF un recurso no se crea porque falla un recurso previo o porque el stack revierte, THEN THE Medidor SHALL contarlo como no desplegado.
13. IF un recurso falla por una causa externa a la plantilla (cuota, permisos o colisión de nombre), THEN THE Medidor SHALL contarlo como no desplegado, SHALL anotarlo aparte en el informe con su causa y SHALL presentar además la Tasa_Desplegabilidad que resulta de excluirlo, como sensibilidad.
14. THE denominador de la Tasa_Desplegabilidad SHALL incluir todas las plantillas que los Skills generan para el Monolito_Referencia, y THE Medidor SHALL validar de forma estática (`sam validate --lint` o cfn-lint) las plantillas que exigen una imagen de contenedor propia (Fargate o App Runner) y SHALL desplegarlas solo si existe una imagen parametrizada.
15. IF las plantillas de Fargate o App Runner no se despliegan por falta de una imagen parametrizada, THEN THE Medidor SHALL excluirlas del denominador, y THE informe SHALL declarar la exclusión de forma explícita y presentar la Tasa_Desplegabilidad con y sin esa exclusión.
16. WHERE las plantillas de las fases 1 a N del Strangler Fig forman parte del denominador (R10), THE Medidor SHALL medirlas con el mismo procedimiento, y THE informe SHALL declarar qué fases no se desplegaron.
17. THE Medidor SHALL intentar medir MET-3 del Baseline sin modificar ninguno de los archivos de `monolith/serverless_taller/` (la prueba compara los hashes del árbol antes y después): SHALL empaquetar una copia de trabajo con `serverless package` (o un procedimiento equivalente) para obtener la Plantilla_Baseline_Empaquetada, SHALL desplegarla con `sam deploy` con el mismo procedimiento que T3 (criterios 5 a 13: comprobación de cuenta y región, simulacro previo, lista de recursos con costo, primer intento en una sola pasada, conteo por recurso lógico y registro de los eventos del stack) y SHALL declarar que el Baseline produce `serverless.yml` del Serverless Framework y no una Plantilla_SAM, junto con el procedimiento de empaquetado usado.
18. THE intento sobre el Baseline SHALL compartir con el despliegue de T3 el tope de 10 USD (la estimación total del criterio 8 suma ambos despliegues), SHALL borrarse el mismo día que el de T3 con el script de limpieza y la verificación del criterio 9, y SHALL ejecutarse en la cuenta 123677442970 y la región us-east-1 de la Autorización_Despliegue.
19. THE intento de obtener la Plantilla_Baseline_Empaquetada SHALL tener un tiempo acotado de 4 horas de trabajo.
20. IF el intento sobre el Baseline no es factible (por ejemplo, porque el CLI de Serverless exige una cuenta o una licencia, porque el empaquetado falla por causas ajenas a las plantillas o porque se agota el tiempo del criterio 19), THEN THE Medidor SHALL informar MET-3 del Baseline como `no aplicable` con el motivo exacto y la evidencia del intento (comando, salida y fecha), y SHALL abstenerse de informarlo como 0 %.
21. THE umbral de MET-3 (más de 80 %) SHALL aplicarse al escenario con Skills (T3); la tasa del Baseline, medida o `no aplicable`, SHALL servir solo para la comparación y la mejora relativa de R23.

### Requirement 23: Evaluación (OE4) — Informe comparativo con procedencia de T3

**User Story:** Como investigador que defiende el OE4, quiero un informe que compare el Baseline con T3 en las tres métricas y declare la procedencia de cada artefacto, para que el jurado distinga qué lo produjeron los Skills y qué se reutilizó.

**Fuente:** OE4 (comparación cuantitativa entre Kiro sin Skills y Kiro con Skills sobre el mismo monolito); sec. 6.5 (tabular las métricas y calcular la mejora relativa); FAS-3 y FAS-4 (sesión de prueba con Kiro; informe de evaluación). Decisión P-11, resuelta con una modificación: T3 se produce con una sesión real de Kiro y MET-3 del Baseline se mide con el procedimiento de R22.17 a R22.21 (criterios 14 y 15 de este requisito).

#### Acceptance Criteria

1. THE informe de evaluación SHALL tabular, para el Baseline y T3, las tres métricas con su valor, el umbral del anteproyecto y la mejora relativa (la Métrica 1 con las ocho cifras de R20.17), y SHALL marcar cada valor como `medido`, `estimado` o `no medido` y, solo para MET-3 del Baseline cuando el intento de R22.17 no es factible, como `no aplicable` (R22.20).
2. IF una métrica está `no medido`, THEN THE informe SHALL abstenerse de declarar cumplido el umbral asociado y SHALL listar qué falta para medirla (por ejemplo, PostgreSQL_Prueba con el motor de Docker en ejecución para la Métrica 1, R20.9, o una Autorización_Despliegue vigente para la Métrica 3, R22.2).
3. THE informe SHALL registrar, por cada artefacto de T3, su procedencia: salida de un script de Skill, código generado por Kiro durante la sesión, reutilizado del Baseline o editado a mano (con la diferencia).
4. THE sesión de T3 SHALL ejecutarse en Kiro IDE con los cinco Skills instalados en `.kiro/skills/` de una copia limpia del Monolito_Referencia, y THE repositorio SHALL archivar su registro (versión de Kiro, fecha, prompt, Skills activados y archivos producidos).
5. THE informe SHALL declarar las limitaciones del estudio: una sola ejecución por tratamiento, un único investigador, Baseline no re-ejecutado y handlers de T3 reutilizados del Baseline cuando corresponda.
6. THE informe SHALL clasificar como complementarias, y no como criterios de cumplimiento del anteproyecto, las métricas de `EXPERIMENT_DESIGN.md` que MET-1, MET-2 y MET-3 no incluyen (tiempo, intervenciones manuales, anti-patrones detectados, páginas de documentación).
7. THE informe SHALL registrar las versiones de Python, cfn-lint, SAM_CLI, AWS CLI, Docker (cliente y motor), la imagen de PostgreSQL_Prueba y Kiro IDE usadas en la medición, y el hash del commit evaluado.
8. THE informe SHALL presentar la Métrica 2 como Cifra_Principal con las dos Cotas (R21.4), y la Métrica 3 con y sin la exclusión de las plantillas que exigen una imagen de contenedor propia (R22.15) y con la sensibilidad que excluye las fallas por causa externa a la plantilla (R22.13).
9. THE informe SHALL presentar las ocho cifras de la Métrica 1 (R20.17) en una sola tabla, una junto a otra, identificando la cifra principal (T3 en el Entorno_Entregado con la Variante `with_declared_corrections`), la cifra comparable del Baseline (su Entorno_Entregado con la misma Variante) y las cifras de control (Entorno_Común), sin omitir ni reordenar cifras para ocultar la menos favorable.
10. THE informe SHALL explicar qué mide cada Entorno: el Entorno_Entregado mide el conjunto de handlers más la infraestructura de base de datos que cada tratamiento entregó, y el Entorno_Común mide solo la calidad del código de los handlers con la misma infraestructura para ambos.
11. THE informe SHALL declarar que la cifra del Baseline en el Entorno_Común puede igualar la de T3.
12. WHEN la cifra del Baseline en el Entorno_Común iguala o supera la de T3 en la misma Variante, THE informe SHALL declararlo de forma expresa y atribuir la diferencia entre las cifras de ambos tratamientos en el Entorno_Entregado a la infraestructura de base de datos y no al código de los handlers.
13. IF la cifra comparable del Baseline es 0, THEN THE informe SHALL expresar la mejora de la Métrica 1 como diferencia absoluta en endpoints y en puntos porcentuales y SHALL declarar la mejora relativa como no definida.
14. IF MET-3 del Baseline es `no aplicable`, THEN THE informe SHALL presentar su valor como `no aplicable` con el motivo exacto y la evidencia del intento (R22.20), SHALL abstenerse de expresarlo como 0 % y de calcular la mejora relativa de la Métrica 3, y SHALL aplicar el umbral de la Métrica 3 solo al escenario con Skills (R22.21).
15. IF la tasa de desplegabilidad medida del Baseline es 0, THEN THE informe SHALL expresar la mejora de la Métrica 3 como diferencia absoluta en puntos porcentuales y SHALL declarar la mejora relativa como no definida.

### Requirement 24: Transversal — Estándar agentskills.io y especificación funcional de cada Skill (OE2)

**User Story:** Como investigador que defiende el OE2, quiero que cada Skill cumpla el estándar abierto y tenga su especificación funcional, plantillas de referencia y relación con steering, hooks y Powers, para demostrar el diseño que exige el anteproyecto.

**Fuente:** OE2 (alcance, instrucciones de dominio, scripts de análisis y plantillas de referencia; alineación con agentskills.io y con steering, hooks y Powers); ALC-T (cinco Skills con `SKILL.md`, scripts en Python y plantillas); FAS-2 (especificaciones funcionales de los cinco Skills); MAR sec. 4.1 (Powers); sec. 1.2 (instalación desde un repositorio de GitHub). Sujeto a la suposición S-5.

#### Acceptance Criteria

1. FOR ALL Skills, THE Suite_Pruebas SHALL ejecutar el validador de referencia `skills-ref` sobre el `SKILL.md` y verificar que los comandos usan `<SKILL_DIR>` y no rutas de este repositorio.
2. FOR ALL Skills, THE `SKILL.md` SHALL declarar el alcance (qué hace y qué no hace), las instrucciones de dominio, los scripts que invoca y las Plantillas_Referencia que acompañan al Skill.
3. FOR ALL Skills que generan IaC, THE carpeta `templates/` del Skill SHALL contener al menos una Plantilla_Referencia por tipo de artefacto IaC que el Skill genera, y THE Suite_Pruebas SHALL validarla con cfn-lint (hoy solo existe `skills/skill-01-analyzer/templates/.gitkeep`, vacío, aunque el steering `skills-development.md` prevé `templates/`).
4. FOR ALL Skills, THE repositorio SHALL contener una especificación funcional (requisitos y diseño) en `.kiro/specs/<skill>/` (hoy solo existe `skill-01-analyzer`).
5. FOR ALL Skills, THE especificación funcional SHALL documentar su relación con steering, hooks y Powers de Kiro: qué archivo de steering y qué hook acompañan al Skill, y si se empaqueta como Power, con el motivo cuando no se empaqueta.
6. THE Conjunto_Skills SHALL contener exactamente cinco Skills (la prueba cuenta las carpetas `skills/skill-0N-*`).
7. THE `README.md` SHALL describir dos vías de instalación (copiar la carpeta a `.kiro/skills/` o importar desde el repositorio), y THE Suite_Pruebas SHALL ejecutar la cadena 01 a 05 desde `.kiro/skills/` en un proyecto vacío (prueba existente en `test_skill_format.py`).

### Requirement 25: Transversal — Revisión, corrección y prueba independientes por Skill

**User Story:** Como investigador que itera Skill por Skill, quiero poder revisar, corregir y probar cada Skill por separado y dejar registro, para cerrar un Skill sin esperar al siguiente.

**Fuente:** petición del usuario (iteración por Skill, "ni más, ni menos"); FAS-3 (cada iteración incluye una sesión de prueba con Kiro que verifica la activación del Skill y la mejora del output); OE3.

#### Acceptance Criteria

1. FOR ALL Skills, THE Suite_Pruebas SHALL permitir ejecutar solo las pruebas de ese Skill (`python -m pytest -m skillNN` o la ruta del Skill), y THE ejecución aislada SHALL pasar sin depender de archivos que otro Skill haya generado en disco (se usan Manifiestos de prueba versionados).
2. FOR ALL scripts ejecutables de los Skills, THE Suite_Pruebas SHALL verificar mediante análisis AST que el script no importa módulos de otro Skill.
3. FOR ALL Skills, THE repositorio SHALL contener un Registro_Iteración con cada defecto hallado, la corrección, la prueba que falla con el código anterior y pasa con el corregido, y la cláusula del anteproyecto que motivó el cambio.
4. FOR ALL Skills, THE repositorio SHALL contener la evidencia de una sesión de prueba en Kiro IDE (fecha, versión de Kiro, prompt, activación automática o con `/<skill>`, y salida producida), aportada por el usuario porque solo él ejecuta Kiro (S-8).
5. WHEN una corrección resuelve un defecto cubierto por una prueba `xfail` estricta de un Skill, THE mismo cambio SHALL convertir esa prueba en prueba normal.
6. FOR ALL cambios al repositorio posteriores a este spec, THE Registro_Iteración SHALL citar la cláusula del anteproyecto o el requisito de este documento que lo motiva.

### Requirement 26: Transversal — Pruebas ejecutables y trazabilidad verificable

**User Story:** Como investigador que presenta evidencia al jurado, quiero que la Suite_Pruebas sea reproducible en Windows y Linux y que la matriz de trazabilidad se compruebe automáticamente, para que cada objetivo tenga evidencia verificable.

**Fuente:** OE3 (construir los Skills); OE4 (evaluación reproducible); sec. 6.1 y 6.3 (rigor técnico y evaluación experimental); petición del usuario (criterios verificables).

#### Acceptance Criteria

1. THE Suite_Pruebas SHALL ejecutarse con `python -m pytest` desde la raíz del repositorio, en Windows y en Linux (CI), sin definir `PYTHONIOENCODING`, `PYTHONUTF8` ni `JWT_SECRET_KEY`.
2. THE Suite_Pruebas SHALL conservar el resultado de la línea base del 2026-12-03 (379 pruebas pasan, 1 omitida) y los `xfail` que corresponden a defectos de los Skills SHALL pasar a ser pruebas normales; los `xfail` que documentan código reutilizado del Baseline pueden permanecer con su motivo, y las pruebas con PostgreSQL_Prueba pueden figurar como omitidas únicamente con el motivo explícito de R7.9.
3. THE repositorio SHALL contener la Matriz de trazabilidad en `docs/TRAZABILIDAD.md` (o en un archivo equivalente versionado) y THE Suite_Pruebas SHALL verificar que cada prueba o archivo de evidencia que la matriz cita existe.
4. THE Suite_Pruebas SHALL incluir pruebas de propiedades (Hypothesis) para los invariantes del Manifiesto, la ida y vuelta del Manifiesto, la partición de destinos de cómputo, la monotonía del patrón recomendado, las rutas por fase, el rollback por módulo, la ida y vuelta de filas en los modelos adaptados (R6.6), el ciclo `upgrade`, `downgrade`, `upgrade` (R7.7), el determinismo del Medidor y la monotonía del Esfuerzo_Residual.
5. FOR ALL plantillas generadas por la cadena completa 01 a 05 con la disposición de carpetas por defecto, THE Suite_Pruebas SHALL verificarlas con cfn-lint.
6. WHEN se publica un cambio en la rama principal, THE integración continua de `.github/workflows/validate.yml` SHALL ejecutar la Suite_Pruebas, y THE repositorio SHALL conservar la referencia a una ejecución verde (hoy los flujos no se han observado ejecutándose en GitHub).

### Requirement 27: Transversal — Reproducibilidad de la generación y de la evaluación

**User Story:** Como investigador que publica los Skills como código abierto, quiero que cualquier persona reproduzca la salida de los Skills y las tres métricas desde un clon limpio, para que los resultados sean verificables por la comunidad académica.

**Fuente:** sec. 1.2 (resultados reproducibles y extensibles; publicación como código abierto); OE4; ALC-S (cuenta de AWS para validar la desplegabilidad).

#### Acceptance Criteria

1. FOR ALL Skills, THE Skill SHALL producir archivos idénticos al ejecutarse dos veces con el mismo Manifiesto y las mismas opciones, excepto las líneas de marca de tiempo (prueba que compara las dos salidas).
2. THE documentación de evaluación SHALL contener los comandos exactos, ejecutables desde un clon limpio, que reproducen la Métrica 1 (con el motor de Docker en ejecución, R20), la Métrica 2 y, con una Autorización_Despliegue vigente y SAM_CLI instalado (R22.3), la Métrica 3.
3. THE resultados de cada medición SHALL guardarse como archivos JSON versionados con el hash del commit evaluado.
4. WHERE la reproducción requiere AWS, THE documentación SHALL declarar la cuenta necesaria, los permisos IAM, la región, la estimación de costo y el procedimiento de limpieza.

### Requirement 28: Transversal — Plantillas AWS SAM con parámetros y advertencias de dependencia tecnológica

**User Story:** Como organización que adopta los Skills, quiero plantillas SAM parametrizables, con mínimo privilegio y con advertencias explícitas, para revisar y adaptar la infraestructura antes de aplicarla en producción.

**Fuente:** ALC-T (la generación de IaC se realiza con AWS SAM); ETI (plantillas SAM con parámetros configurables, mínimo privilegio, advertencia de revisión profesional y advertencia sobre vendor lock-in). Sujeto a la suposición S-3.

#### Acceptance Criteria

1. FOR ALL plantillas generadas por los Skills 02 a 05, THE plantilla SHALL declarar `Transform: AWS::Serverless-2016-10-31` y SHALL pasar `sam validate --lint` WHERE SAM_CLI está instalado (hoy las plantillas de VPC, RDS y API Gateway no declaran la transformación).
2. FOR ALL plantillas generadas, THE plantilla SHALL recibir nombres de entorno, CIDR y orígenes permitidos como parámetros, y SHALL abstenerse de escribir identificadores fijos de cuenta o región.
3. FOR ALL roles IAM definidos en plantillas o guías generadas, THE Skills SHALL limitar `Resource` a ARNs concretos, salvo las acciones sin soporte de permisos a nivel de recurso que una lista versionada nombra (por ejemplo `ec2:CreateNetworkInterface`); hoy la guía del Generador_Persistencia usa `Resource: '*'` para `rds-db:connect`.
4. FOR ALL archivos generados que son plantillas, guías o reportes, THE Skills SHALL incluir la advertencia de que un profesional debe revisar el contenido antes de aplicarlo en un entorno productivo (la prueba busca la advertencia en cada archivo de la salida de la cadena 01 a 05).
5. FOR ALL guías de despliegue generadas, THE guía SHALL incluir una nota sobre la dependencia de servicios propietarios de AWS y sus implicaciones.

### Requirement 29: Transversal — Documentación fiel al comportamiento y límites de alcance

**User Story:** Como evaluador del anteproyecto, quiero que la documentación de cada Skill describa lo que el Skill hace y no hace, y que los Skills respeten las exclusiones del alcance, para que ningún compromiso quede sin cumplir ni se prometa más de lo entregado.

**Fuente:** ALC-X (solo Python, solo AWS, sin refactorización automática de la lógica de negocio, sin migración de datos en producción, evaluación en entorno controlado); ETI (documentar restricciones de compatibilidad); OG.

#### Acceptance Criteria

1. FOR ALL Skills, THE `SKILL.md` y el `README.md` SHALL declarar como salidas únicamente los archivos que el script crea y como capacidades únicamente comportamientos cubiertos por una prueba (el Generador_Persistencia incumple hoy este criterio; R5.3).
2. FOR ALL Skills, THE documentación SHALL declarar las restricciones de compatibilidad: solo monolitos Python con Flask y SQLAlchemy, solo AWS, sin refactorización de la lógica de negocio y sin migración de datos en producción.
3. WHILE se ejecuta la cadena 01 a 05 sobre una copia del Monolito_Referencia, THE Conjunto_Skills SHALL dejar sin cambios todos los archivos bajo `app/` del monolito (comparación de hashes antes y después).
4. WHILE se ejecuta la generación de cualquier Skill, THE Conjunto_Skills SHALL completar la generación con las conexiones de red bloqueadas y sin invocar la CLI de AWS (los Skills generan archivos y no despliegan).
5. THE Suite_Pruebas SHALL verificar que el Monolito_Referencia cumple el mínimo del anteproyecto (ALC-T): al menos 5 módulos, 20 endpoints y 4 tablas relacionadas.

## Anexo A — Verificación de las brechas en el código (2026-12-03)

Cada brecha que el usuario reportó se comprobó contra el código. La columna "Resultado" indica si se confirmó y qué matiz o hallazgo adicional apareció. Las referencias `archivo:línea` corresponden al árbol de trabajo del 2026-12-03. Línea base de pruebas: 379 pasan, 1 omitida, 5 `xfail` (76 s).

| # | Brecha reportada | Resultado de la verificación | Requisitos |
|---|------------------|------------------------------|------------|
| V1 | Observabilidad: sin alarmas, tableros, métricas ni X-Ray; solo 2 LogGroup | Confirmada con un matiz. Hay 2 `AWS::Logs::LogGroup` (`generate_strangler.py:353` y `:476`) y ninguna alarma, tablero, filtro de métricas ni tema SNS. La etapa del API sí declara `TracingEnabled: true` (`generate_strangler.py:340`); ninguna función generada declara `Tracing`. El checklist del Validador deja el tablero y X-Ray como casillas manuales (`validate_infrastructure.py:674-676`). | R10, R14, R17 |
| V2 | Operación: el Skill 02 menciona Alembic solo como guía | Confirmada y más grave. El `SKILL.md` del Skill 02 declara como salidas `db-layer/`, `alembic/` y `config-ssm.yaml` (`SKILL.md:65-67` y el árbol en `:216-228`), pero `main()` solo escribe `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md` (se ejecutó el generador sobre el Monolito_Referencia y produjo esos 3 archivos). Ninguna prueba de la suite aplica cfn-lint a `template-rds.yaml`. | R5, R6, R7, R29 |
| V3 | Patrón de diseño por endpoint ausente | Confirmada. No hay ninguna coincidencia de `recommended_pattern`, `design_pattern` o `hexagonal` en `skills/`. Campos actuales por endpoint: `id`, `method`, `path`, `auth_required`, `admin_required`, `compute_target`, `migration_complexity`, `requires_architectural_transformation`, `anti_patterns`. Distribución de complejidad: 6 low, 11 medium, 11 high, 1 very_high. | R3 |
| V4 | Fargate y App Runner clasificados pero sin IaC | Confirmada y ampliada. Las reglas están en `ComputeTargetClassifier` (`analyze_monolith.py:1850-1990`); ningún Skill genera `AWS::ECS::*` ni `AWS::AppRunner::*`. Hallazgos nuevos: (a) la plantilla del API del Skill 03 solo realiza la fase 0 (`ProxyMethod` ANY hacia el monolito, `generate_strangler.py:303-309`) y las fases 1 a N existen solo en `routing-rules.json`; (b) ningún Skill genera funciones Lambda por módulo: el API completo de T3 lo produce `experiment/treatment-3/build_api_template.py`, una herramienta del experimento; (c) ningún recurso aloja el cómputo del monolito detrás del NLB. | R10, R12 |
| V5 | Skill 05 cuenta `compute_target == "lambda"` y valida por texto | Confirmada. `validate_infrastructure.py:331` cuenta por `compute_target`; la validación de plantillas busca el texto `AWSTemplateFormatVersion` (`:211-212`). Hallazgo nuevo: `total_gaps_in_manifest = 14` es una constante (`:405`) y solo se verifican 3 brechas (`CRITICAL_GAPS`). Hay un `xfail` estricto en `test_s05_validation_depth.py:64`. | R15, R16 |
| V6 | Evaluación no mide las tres métricas del anteproyecto | Confirmada. `measure_coverage.py` mide infraestructura por endpoint (29/29 y 28/29), no cobertura funcional; no existe cálculo de esfuerzo; `sam` no está instalado (sí `aws`, `cfn-lint` y Python 3.11.9; el CLI de `docker` está instalado pero su motor no estaba corriendo, ver V10). Hallazgos nuevos: `experiment/treatment-1/` y `treatment-2/` están vacíos; el Baseline entrega `serverless.yml` del Serverless Framework, no una plantilla SAM; el steering `project-context.md:59` declara la desplegabilidad "Por medir"; el 62 % es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6), no una proporción de endpoints. | R19 a R23 |
| V7 | `datetime.utcnow()` en 4 scripts (18 apariciones) | Confirmada con precisión. Las 18 apariciones están en 4 archivos, pero solo 5 son llamadas: `generate_persistence.py:901`, `generate_strangler.py:820` y `validate_infrastructure.py:456`, `:488`, `:576`. Las 13 de `analyze_monolith.py` son documentación y patrón del detector. El anteproyecto no exige corregirlo (ver "Elementos excluidos"). | ninguno |
| V8 | Defectos con `xfail` estricto y decisión fail-open | Confirmados 5 `xfail`: Skill 05 por texto (`test_s05_validation_depth.py`), Skill 03 login detrás del authorizer (`test_s03_templates.py`) y política con caché (`test_s03_authorizer_handler.py`), Skill 04 `/upload-url` público (`test_s04_templates.py`) y contrato de revocación del Baseline (`experiment/treatment-3/tests/test_blacklist_contract.py`). La prueba de caracterización fail-open está en `test_s03_authorizer_handler.py:137-146` y la decisión en `generate_strangler.py:643`. | R8, R9, R14, R15, R21 |
| V9 | Hallazgos nuevos que el usuario no listó | (a) Identificadores GAP contradictorios: GAP-01 y GAP-06 significan cosas distintas en `GAP_ANALYSIS.md`, en el Validador y en el Analizador. (b) `.kiro/specs/` solo contiene `skill-01-analyzer`; OE2 pide la especificación funcional de los cinco Skills. (c) `templates/` solo existe en el Skill 01 y está vacío. (d) El Skill 04 implementa POST prefirmado pero no evalúa estrategias; su `SKILL.md` menciona CloudFront como "opcional, no incluido". (e) Ninguna salida lleva la advertencia de revisión profesional de ETI, y la guía del Skill 02 usa `Resource: '*'` para `rds-db:connect`. (f) Las plantillas de VPC, RDS y API no declaran `Transform` SAM; el steering y el hook `validate-sam-templates` lo exigen. (g) No hay evidencia de una sesión de prueba en Kiro por Skill (FAS-3); el `README.md` declara que no se probó en otra instalación. (h) El Skill 04 publica `/upload-url` con CORS `*` y sin autorizador (`generate_uploads.py:370-374`). | R5, R13, R14, R19, R24, R25, R28 |
| V10 | Despliegue, SAM CLI y PostgreSQL de prueba (decisiones P-2, P-3, P-5 y P-6) | Verificado al incorporar las respuestas del usuario. `sam` sigue sin estar instalado; `aws` (CLI v2) y `cfn-lint` sí lo están. El CLI de `docker` está instalado (versión 29.1.3, `C:\Program Files\Docker\Docker\resources\bin\docker.exe`), pero el motor no estaba corriendo: `docker ps` falla con "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine". Verificado el 2026-12-03 y reconfirmado el 2026-12-11. La precondición de MET-1 y de las pruebas con PostgreSQL_Prueba es iniciar Docker Desktop (R7.9, R20.19, R22.3). `experiment/DEPLOY_AUTHORIZATION.md` y `docs/MATRIZ_BRECHAS.json` no existen todavía. `experiment/treatment-3/redeploy_all.ps1` acepta `-DryRun` (sin llamadas a AWS), usa `us-east-1` por defecto y crea el bucket `kiro-lambda-code-<cuenta>-<n>`; `experiment/treatment-3/cleanup_infrastructure.ps1` borra los stacks del prefijo `kiro-migration` y los buckets `kiro-lambda-code-*`. La plantilla de Aurora que genera el Skill 02 declara `Engine: aurora-postgresql` y `EngineVersion: '15.4'` (`generate_persistence.py:626-628`), referencia para fijar la imagen de PostgreSQL_Prueba. La distribución de complejidad de `monolith/migration-manifest.json` es 6 `low`, 11 `medium`, 11 `high` y 1 `very_high` (29 endpoints), que con la regla de P-2 produce 6 `capas_simples` y 23 `hexagonal`. La suma de la Rúbrica de R21 es 36,75 días-persona, y la reducción de 60 % exige un Esfuerzo_T3 de 14,7 días-persona o menos. | R3, R7, R20, R21, R22 |
| V11 | Base de datos que entregó el Baseline (decisión P-15) | Verificado el 2026-12-11 en `monolith/serverless_taller/`. El código no crea tablas. `shared/db.py` define `Base`, `get_engine`, `get_session` y `DBSession` y no invoca `create_all`; `shared/models.py` solo declara los cinco modelos (`usuarios`, `clientes`, `servicios`, `ordenes_trabajo`, `detalles_orden`); ningún handler de `functions/` (`auth`, `clientes`, `servicios`, `transacciones`, `reportes`) crea tablas ni aplica migraciones. La búsqueda de `create_all`, `create_table`, `drop_all`, `Base.metadata`, `CREATE TABLE` y `alembic` no devuelve coincidencias en ningún archivo `.py`. `serverless.yml` define solo el bucket S3 y la tabla DynamoDB de tokens; RDS y ElastiCache figuran como comentario (GAP-07). El `README.md` (Paso 6, "MANUAL") ofrece dos vías: Alembic desde una instancia con acceso a la VPC, o una Lambda de administración con `Base.metadata.create_all(get_engine())` que el propio texto marca "no incluida" (GAP-05); ninguna de las dos entrega una migración ni una función que cree el esquema. Consecuencia: el Entorno_Entregado del Baseline es una base sin tablas ni datos (R20.13), y el Entorno_Común existe para que el Baseline también se mida con un esquema (R20.12). Matiz: `shared/db.py` no compila tal como llega (el bloque `finally` de `DBSession.__exit__` queda fuera de un `try`; `ast.parse` falla en la línea 90) y los demás archivos de `functions/` y `shared/` sí compilan, por lo que la Variante `as_delivered` del Baseline no importa ningún handler. | R20, R23 |
| V12 | Informe_Claude y datos del experimento preliminar (decisiones P-16 y P-17) | Verificado el 2026-12-13 contra la versión en Word del Informe_Claude, que se conserva fuera del repositorio. El informe lleva fecha del 16 de abril de 2026, nombra como sujeto de estudio "Claude (Anthropic)" sin versión de modelo y registra en su resumen 4 Lambdas generadas, cobertura funcional de 13,8 % y 78 gaps documentados, con el veredicto "aproximadamente el 15-20 % de lo necesario para un despliegue funcional". Su sección 3 inventaría 18 brechas (identificadas GAP-01 a GAP-18, con severidades CRÍTICO, ALTO, MEDIO y MENOR y esfuerzo en horas); las descripciones coinciden con las que el usuario aportó para la Tabla_Equivalencias (diseño D-20). Esa numeración GAP-NN colisiona con la de la Matriz_Brechas de Kiro y con la del informe en Markdown (22 brechas, aportado por el usuario; este spec no lo leyó). El modelo Claude Sonnet 4.6 y la versión de Kiro "disponible en abril de 2026, sin número" son datos declarados por el usuario. Las cifras del anteproyecto (aproximadamente 18 %, 4 de 29 y 78 gaps de Claude; 62 %, 14 gaps y 37 a 40 días-persona de Kiro) no se modifican. | R19 |
| V13 | Procedimiento de MET-3 del Baseline (decisión P-11) | Verificado el 2026-12-13 en `monolith/serverless_taller/serverless.yml`. Declara `frameworkVersion: '3'`, el plugin `serverless-python-requirements` con `dockerizePip: true`, cuatro variables de entorno que se resuelven con `${ssm:/taller/<stage>/...}` (`database_url`, `jwt_secret`, `redis_url` y `ses_sender`) y los recursos `AWS::S3::Bucket` y `AWS::DynamoDB::Table`; RDS y ElastiCache figuran como comentario. No es una Plantilla_SAM, de modo que `sam deploy` no se ejecuta directamente sobre él. Estado del equipo del usuario: Node.js v24.13.0 y npm instalados, SAM CLI 1.175.0 y AWS CLI 2.43.7 instalados, el CLI de Docker instalado y el CLI de Serverless no instalado. La factibilidad de `serverless package` no se verificó: necesita el CLI de Serverless, el plugin, Docker para `dockerizePip` y credenciales con los parámetros SSM existentes (GAP-12); lo decide el intento de R22.17 a R22.20, con su tiempo acotado. | R22 |

## Suposiciones

Estas suposiciones se adoptaron para poder redactar criterios verificables. Si el usuario las rechaza, los requisitos indicados se ajustan sin cambiar los criterios restantes.

- **S-1:** La observabilidad (R17) y la operación (R18) viven en el Skill 05, porque la tesis (Tabla 3.2 y sec. 3.5.2, según informó el usuario) le asigna GAP-09, GAP-10, GAP-11 y GAP-13. El anteproyecto define el Skill 5 como "validador post-generación que verifica la completitud del output", de modo que generar artefactos amplía esa definición; el usuario confirmó este reparto en P-1 (a) y el Skill 05 conserva su función de validación.
- **S-2:** El IaC de cómputo (funciones Lambda por módulo, Fargate y App Runner) vive en el Skill 03, porque ese Skill ya consume `migration_sequence` y enruta a los destinos (ver P-8).
- **S-3:** "Plantilla SAM" significa una plantilla con `Transform: AWS::Serverless-2016-10-31` que acepta `sam validate --lint` y `sam deploy`, y que puede incluir recursos nativos de CloudFormation. Fundamento: ALC-T, el steering `project-context.md` ("AWS SAM exclusivamente") y el hook `validate-sam-templates`.
- **S-4:** Un día-persona equivale a 8 horas. `GAP_ANALYSIS.md` mezcla horas y días (2 horas = 0,25 días; 4 horas = 0,5 días), y la suma de su tabla con esos valores es 36,75 días-persona (valores puntuales fijados en R21.1 por la decisión P-4).
- **S-5:** "Plantillas de referencia" (OE2) son ejemplos de salida versionados en la carpeta `templates/` de cada Skill, que el steering `skills-development.md` ya prevé.
- **S-6:** T1 (Claude) y T2 (Kiro) no se re-ejecutan, por decisión del usuario: los modelos actuales no serían comparables. El Baseline es la salida existente del experimento preliminar. FAS-1 pide formalizar y documentar ese experimento, no repetirlo. Cobertura de OE1: su texto dice "mediante la ejecución de experimentos controlados con Claude y Kiro"; el Informe_Claude se conserva fuera del repositorio y sus cifras se citan con su procedencia (R19.6), y la Tabla_Equivalencias relaciona sus 18 brechas con las 14 de la Matriz_Brechas (R19.8 a R19.14).
- **S-7:** Este spec no leyó el documento de la tesis. Las referencias a la tesis (Tabla 3.2, sec. 2.1.6, sec. 3.5.2 y la limitación de las fases 1 a 4) provienen del usuario y no son fuente de verdad frente al anteproyecto.
- **S-8:** Solo el usuario ejecuta Kiro IDE. Las sesiones de prueba por Skill (R25.4) y la sesión de T3 (R23.4) las ejecuta él y aporta el registro, igual que los datos del experimento preliminar que provienen de él (prompt, fecha y versión de Kiro, R19.5, y modelo de Claude, R19.6).
- **S-9:** La Matriz_Brechas parte de las 14 brechas de `monolith/serverless_taller/GAP_ANALYSIS.md`, cuya clasificación por causa raíz (sec. 5) coincide con las cuatro causas de PLA.

## Preguntas abiertas y resueltas

Las preguntas con estado "Resuelta" registran la decisión del usuario, que pasó a ser requisito firme en los criterios afectados (sin cláusula de confirmación pendiente). Ninguna pregunta queda pendiente de confirmación: el usuario (Luis Sánchez) confirmó el valor por defecto de P-7, P-8, P-10, P-12, P-13 y P-14, resolvió P-11 con una modificación y registró las decisiones P-16 y P-17 (actualización del 2026-12-13). Cada fila conserva las opciones originales y anota la decisión en la columna "Decisión o propuesta por defecto".

| # | Estado | Pregunta | Opciones y consecuencias | Decisión o propuesta por defecto | Afecta |
|---|--------|----------|--------------------------|----------------------------------|--------|
| P-1 | Resuelta | ¿En qué Skill viven la observabilidad y la operación? | (a) Skill 05, como indica la tesis; amplía su definición del anteproyecto. (b) Cada Skill generador (02, 03, 04) genera su parte y el Skill 05 solo verifica. (c) Reparto mixto. | **Decisión: (a).** La observabilidad y la operación viven en el Skill 05, como indica la tesis, y el Skill 05 conserva además su función de validación. Los criterios de R17 y R18 son firmes. | R17, R18 |
| P-2 | Resuelta | ¿Qué patrón se recomienda para cada nivel de complejidad y qué cuenta como "dependencias externas"? | (a) `low` → `capas_simples`; `medium`, `high` y `very_high` → `hexagonal` (6 y 23 endpoints en el Monolito_Referencia). (b) `low` y `medium` → `capas_simples`; `high` y `very_high` → `hexagonal` (17 y 12). (c) Regla mixta: `hexagonal` si la complejidad es `high` o superior, o si el endpoint usa 2 o más tipos de dependencia externa. | **Decisión: (a).** La regla usa solo `migration_complexity` (R3.2). Cifras verificadas en `monolith/migration-manifest.json`: 6 `low`, 11 `medium`, 11 `high` y 1 `very_high`, es decir, 6 `capas_simples` y 23 `hexagonal` (R3.6). El término Dependencia_Externa se retiró del Glosario porque ya no interviene. | R3 |
| P-3 | Resuelta | ¿Cómo se define operativamente "funcional" (MET-1)? | (A) Estático: el handler existe y contiene validación, acceso a BD y respuesta HTTP según el AST. (B) Dinámico local: se ejecuta el handler con un evento de API Gateway contra PostgreSQL local (el CLI de Docker está instalado; falta iniciar el motor, ver V10) y se comprueba estado y cuerpo. (C) Dinámico sobre AWS desplegado. | **Decisión: B con A como precondición** (R20.2 a R20.4). La prueba dinámica ejecuta el handler contra PostgreSQL real en Docker (PostgreSQL_Prueba) y sirve sobre todo para probar la capa de persistencia (R6.6, R6.7, R7.6, R7.7 y R20.6). El generador no se conecta a ninguna base; solo la prueba usa el contenedor desechable con imagen fijada, que debe poder ejecutarse en CI (R7.8, R7.10). Sin Docker ni servicio PostgreSQL, las pruebas se omiten con motivo explícito y MET-1 queda `no medido` (R7.9, R20.9). La opción C no es necesaria para MET-1. Advertencia: los cinco handlers de T3 son los del Baseline, así que la cifra de T3 solo difiere de la del Baseline si los Skills o la sesión aportan handlers o acceso a BD distintos; P-15 resuelve ese riesgo midiendo MET-1 en dos entornos. | R5, R6, R7, R20 |
| P-4 | Resuelta (criterio delegado por el usuario) | ¿Cómo es la Rúbrica y cómo se cuenta una brecha `parcial`? | La Rúbrica del anteproyecto asigna esfuerzo "por tipo de gap"; `GAP_ANALYSIS.md` lo da por brecha. `parcial` puede contar 100 %, 50 % o según subtareas. | **Decisión:** Rúbrica por brecha de `GAP_ANALYSIS.md`, sec. 4 (1 día-persona = 8 horas; GAP-02 "5+" = 5; suma 36,75; diferencia con el rango de 37 a 40 informada). Estados `cerrada`, `parcial` y `sin_automatizar` por evidencia objetiva; GAP-03 y GAP-14 llegan como máximo a `parcial`. La Cifra_Principal cuenta `parcial` al 50 % y se informan siempre las Cotas con `parcial` al 100 % y al 0 %. El umbral de MET-2 se evalúa sobre la Cifra_Principal. La misma Rúbrica se aplica al Baseline y a T3 y se versiona antes de calcular T3 (R21). | R16, R21 |
| P-5 | Resuelta (criterio delegado por el usuario) | ¿Cuántos recursos cuentan en la Métrica 3 y cómo se cuentan los no creados por un fallo previo? | Unidad: (a) recurso lógico de las plantillas tal como las ve CloudFormation tras la transformación SAM, o (b) recurso declarado en las plantillas antes de la transformación. Los no creados, ¿no desplegados o excluidos? | **Decisión: (a).** Un recurso no creado por fallo previo o por reversión del stack cuenta como no desplegado; un fallo por causa externa a la plantilla (cuota, permisos, colisión de nombre) también, anotado aparte con la cifra de sensibilidad que lo excluye. "Primer intento" es una sola pasada en el orden de la guía, sin editar archivos y con solo los parámetros declarados. El denominador incluye todas las plantillas que los Skills generan para el Monolito_Referencia; las que exigen imagen de contenedor propia (Fargate o App Runner) se validan de forma estática y se despliegan solo si hay imagen parametrizada, y si no se despliegan se excluyen con declaración explícita y cifra con y sin esa exclusión. La instalación documentada de SAM_CLI es precondición (R22.3). | R22, R23 |
| P-6 | Resuelta | ¿Autoriza el usuario el despliegue en AWS con costo, y en qué términos? | Sin autorización, la Métrica 3 queda `no medida` y el objetivo MET-3 no puede declararse cumplido. NAT Gateway, Aurora Serverless v2 y RDS Proxy generan costo por hora. | **Decisión:** el usuario ya autorizó el despliegue en AWS y ya se hizo una prueba de despliegue previa. Autorización vigente: cuenta 123677442970, región us-east-1, solo para medir la Métrica 3. Condiciones: simulacro previo sin llamadas a AWS (R22.6); lista de recursos con costo y estimación por hora y total, con despliegue sin nueva autorización mientras el total no supere 10 USD y espera de confirmación si lo supera (R22.7, R22.8); borrado de toda la infraestructura el mismo día con el script de limpieza y verificación de que no quedan stacks ni el bucket `kiro-lambda-code-*` (R22.9); registro en `experiment/DEPLOY_AUTHORIZATION.md`, que anota la fecha al crearse (R22.1). Sin autorización vigente registrada, la Métrica 3 se informa "no medida" (R22.2). | R20, R22 |
| P-7 | Resuelta (valor por defecto confirmado por el usuario) | ¿Qué numeración de brechas es canónica y qué se hace con los anti-patrones sin brecha en la Matriz? | `GAP_ANALYSIS.md` numera GAP-01 como "routing manual" y GAP-06 como "VPC y cold start"; el Analizador usa GAP-06 para `AP-session-flask` y el Validador usa GAP-01 para "connection pooling". Ampliar el catálogo cambiaría la cifra de 14 brechas del anteproyecto. | **Decisión (valor por defecto confirmado por el usuario):** canónica: `GAP_ANALYSIS.md`. `AP-session-flask` y "connection pooling" pasan a `gap_ids` vacío o al GAP más cercano (para "connection pooling", GAP-07); el catálogo no se amplía y conserva las 14 brechas del anteproyecto. | R1, R19 |
| P-8 | Resuelta (valor por defecto confirmado por el usuario) | ¿Qué Skill genera el IaC de cómputo, se incluye App Runner y se aloja el monolito en Fargate? | OE3 lista Fargate y no App Runner; ALC-T lista ambos como servicios objetivo. El usuario sugirió alojar el monolito en Fargate o App Runner durante la fase 0; el anteproyecto no lo pide. | **Decisión (valor por defecto confirmado por el usuario):** Skill 03 genera funciones Lambda por módulo y Fargate (OE3) y App Runner (ALC-T). El alojamiento del monolito en Fargate o App Runner no entra, porque el anteproyecto no lo pide. | R10, R12 |
| P-9 | Resuelta | ¿Qué hacer con la migración de esquema y de datos, si la tesis la lista como trabajo futuro? | El anteproyecto (PLA y RES) incluye las migraciones de esquema y la adaptación de modelos en la capa de persistencia. ALC-X excluye la migración de datos en producción. Mantenerlas como trabajo futuro deja sin cubrir la brecha de persistencia que PLA nombra. | **Decisión: incluir.** El Skill 02 genera copias adaptadas de los modelos (R6) y un entorno Alembic con la revisión inicial que crea y revierte las tablas (R7), sin que el generador se conecte a ninguna base, ejecute Alembic ni copie datos; sigue excluida cualquier migración de datos de producción y se mantiene el script de datos de desarrollo de R18. El `SKILL.md` del Skill 02 y lo que el script genera deben coincidir exactamente (R5.3), porque hoy el `SKILL.md` promete `db-layer/`, `alembic/` y `config-ssm.yaml` sin generarlos. R6 y R7 son firmes. | R5, R6, R7, R18 |
| P-10 | Resuelta (valor por defecto confirmado por el usuario) | ¿Qué estrategias de almacenamiento evalúa el Skill 04? | El anteproyecto no las enumera; PLA menciona pre-signed URLs frente a CloudFront. | **Decisión (valor por defecto confirmado por el usuario):** POST prefirmado a S3 (implementada), carga a través de API Gateway y Lambda, sistema de archivos EFS y distribución con CloudFront. | R13 |
| P-11 | Resuelta (con modificación del usuario) | ¿Cómo se produce T3 y cómo se mide la desplegabilidad del Baseline? | T3: (a) sesión real de Kiro con los Skills en `.kiro/skills/`, o (b) ejecución manual de los scripts. Baseline M3: (i) `serverless package` y despliegue de la plantilla resultante (requiere Node y Serverless CLI); (ii) declarar 0 % por no producir plantilla SAM; (iii) no medirlo y comparar solo con el umbral de MET-3. | **Decisión (con modificación del usuario):** T3 con (a), sesión real de Kiro con los Skills en `.kiro/skills/`. MET-3 del Baseline: no se elige la opción (iii) de la propuesta por defecto ni la (ii). El Medidor intenta medirlo según la opción (i), sin modificar los archivos del Baseline: empaqueta una copia con `serverless package` (o un procedimiento equivalente) para obtener una plantilla CloudFormation y la despliega con `sam deploy` con el mismo procedimiento que T3 (simulacro previo, tope de 10 USD compartido con T3, borrado el mismo día que T3, cuenta 123677442970, región us-east-1, Autorización_Despliegue). Hecho comprobado que motiva el cambio: el Baseline (abril de 2026) entregó `monolith/serverless_taller/serverless.yml` (Serverless Framework) y no una Plantilla_SAM, de modo que `sam deploy` no se puede ejecutar directamente sobre él; y la sec. 6.4 (FAS-1) dice que el baseline establece, entre otras, la tasa de desplegabilidad, mientras que la sec. 6.5 dice que cada métrica se tabula sin Skills frente a con Skills. El intento tiene un tiempo acotado de 4 horas de trabajo. Si no es factible (por ejemplo, el CLI de Serverless exige una cuenta o una licencia, o el empaquetado falla por causas ajenas), el informe declara MET-3 del Baseline `no aplicable` con el motivo exacto y la evidencia del intento, y nunca como 0 %. El umbral de más de 80 % de MET-3 se aplica al escenario con Skills. Decisión firme adicional: MET-3 se mide con `sam deploy` real, como dice la sec. 6.5; la regla de validar solo sintaxis rige para las demás puertas (cfn-lint, `sam validate`) y no sustituye a MET-3. T1 y T2 formales siguen sin ejecutarse (S-6). | R22.17 a R22.21, R23.1, R23.14, R23.15 |
| P-12 | Resuelta (valor por defecto confirmado por el usuario) | ¿El authorizer falla abierto o cerrado cuando DynamoDB no responde? | `GAP_ANALYSIS.md` clasifica la decisión como de seguridad. Fail-open acepta tokens revocados durante la caída; fail-closed rechaza todo el tráfico autenticado. | **Decisión (valor por defecto confirmado por el usuario):** mantener fail-open y declararlo en la guía con su riesgo. | R8 |
| P-13 | Resuelta (valor por defecto confirmado por el usuario) | ¿Se genera una definición de pipeline de CI/CD? | PLA menciona el rollback granular "en los pipelines de CI/CD". Generar un pipeline (GitHub Actions o CodePipeline) añade alcance. | **Decisión (valor por defecto confirmado por el usuario):** no generar pipeline. Generar el artefacto de rollback por módulo y documentar cómo invocarlo desde un pipeline. | R11 |
| P-14 | Resuelta (valor por defecto confirmado por el usuario) | ¿"De menor a mayor complejidad" (FAS-3) significa orden por acoplamiento o por `migration_complexity`? | Hoy la secuencia se ordena por puntuación de acoplamiento (`analyze_monolith.py:2385-2402`, orden estable). | **Decisión (valor por defecto confirmado por el usuario):** mantener el acoplamiento como criterio, documentarlo y definir el desempate por nombre de módulo. | R1 |
| P-15 | Resuelta | ¿Con qué base de datos se mide MET-1 en el Baseline y en T3? | (a) Un único esquema para ambos, el de la revisión de Alembic del Skill 02 (redacción anterior de R20.5 y R20.6): como los cinco handlers de T3 son los del Baseline, las dos cifras serían iguales y MET-1 no mostraría contribución de los Skills. (b) Dos Entornos por tratamiento: Entorno_Entregado (la base que cada tratamiento entregó) y Entorno_Común (control con el mismo esquema). (c) Solo el Entorno_Entregado. | **Decisión del usuario (Luis Sánchez): (b).** Cifra principal: T3 en el Entorno_Entregado con la Variante `with_declared_corrections`; cifra comparable: el Baseline en su Entorno_Entregado con la misma Variante; control: ambos en el Entorno_Común. La regla se registra en `experiment/EXPERIMENT_DESIGN.md` en un commit anterior a la medición, igual que la Rúbrica de R21 (R20.18). Verificación en el código (V11): el Baseline no crea tablas, de modo que su Entorno_Entregado es una base sin tablas ni datos (R20.13). El informe publica las ocho cifras, explica qué mide cada Entorno y declara que el Baseline en el Entorno_Común puede igualar a T3 (R23.9 a R23.13). Advertencia: la cifra del Baseline en su Entorno_Entregado mide sobre todo la infraestructura que no entregó (GAP-05, GAP-07) y no la calidad de sus handlers; esa separación la aporta el Entorno_Común. | R20, R23 |
| P-16 | Resuelta | ¿Qué datos del experimento preliminar se registran y qué conserva el repositorio? | (a) Registrar solo lo comprobable: del experimento con Kiro, el prompt, la fecha y la salida archivada, con la versión de Kiro tal como consta, y de Claude, las cifras del anteproyecto con su procedencia. (b) Subir además al repositorio la exportación de la sesión de Kiro, la carpeta `Prueba-monolito/`, el historial reconstruido y el PDF del chat. (c) Atribuir un número de versión de Kiro que no consta en ningún archivo. | **Decisión del usuario: (a).** Kiro: prompt exacto, fecha 2026-04-16 y salida archivada en `monolith/serverless_taller/`; versión registrada como "versión disponible en abril de 2026; número de versión no registrado (`session.json` no lo guarda)", sin inventar un número (R19.5). Claude: las cifras del anteproyecto se citan tal como están (aproximadamente 18 %, 4 de 29, 78 gaps) y se registra su procedencia: Informe_Claude fechado 2026-04-16, conservado fuera del repositorio; modelo Claude Sonnet 4.6, dato declarado por el usuario sin confirmación en archivo (el informe solo dice "Claude (Anthropic)"); el informe registra 13,8 % (4 de 29), "aproximadamente 15-20 %" y "78 gaps documentados" en su resumen, y un inventario de 18 brechas (R19.6). La fila T1 de `EXPERIMENT_DESIGN.md` ("Claude 3.5 Sonnet", con API) describe un T1 formal que no se ejecutó; el experimento preliminar con Claude fue una sesión de chat con Claude Sonnet 4.6 (R19.15). El repositorio solo conserva la documentación de los Skills y lo necesario para evaluarlos: la carpeta `Prueba-monolito/`, la exportación de la sesión de Kiro, el historial reconstruido y el PDF del chat no se suben, y `.git/info/exclude` ya los excluye. | R19.5, R19.6, R19.15 |
| P-17 | Resuelta | ¿Cómo se caracterizan las brechas de Claude, si OE1 pide experimentos con Claude y con Kiro y la Matriz_Brechas solo contiene las 14 brechas de Kiro? | (a) Una Tabla_Equivalencias que asigna cada una de las 18 brechas del Inventario_Claude a una de las 14 de Kiro o a `sin_equivalente`. (b) Ampliar la Matriz_Brechas con las brechas de Claude: cambiaría la suma de la Rúbrica (36,75), el umbral (14,7) y la cifra de 14 brechas del anteproyecto. (c) No relacionarlas. | **Decisión del usuario: (a).** Reglas: identificadores `CL-01` a `CL-18` (los tres juegos de numeración chocan); equivalencia solo si la descripción coincide con claridad y, ante duda, `sin_equivalente`; Capa y causa raíz heredadas de la brecha de Kiro asignada o clasificadas con las cuatro causas de PLA si es `sin_equivalente`; ninguna cifra nueva ni alterada (el esfuerzo de Claude está en horas y no se suma ni se compara con los días-persona de la Rúbrica); campo `revision` con el texto "propuesta del agente, pendiente de revisión del investigador"; prueba estructural (R19.8 a R19.14). La Matriz_Brechas conserva sus 14 brechas. | R19.8 a R19.14 |

## Elementos considerados y excluidos de este spec

Estos elementos no tienen cláusula en el anteproyecto. Se excluyen para respetar "ni más, ni menos"; el usuario puede incorporarlos de forma explícita.

- Sustituir `datetime.utcnow()` en las 5 llamadas listadas en V7: mantenimiento de código sin cláusula asociada.
- Elegir una licencia (`LICENSE`), reescribir el historial de git por el secreto JWT del commit `8e21ac6` y corregir el secreto predecible de `deploy_infrastructure.ps1`: decisiones del autor registradas en `docs/CORRECCIONES_POST_VALIDACION.md`; no afectan a ningún objetivo.
- Las métricas de `EXPERIMENT_DESIGN.md` que MET-1, MET-2 y MET-3 no incluyen (tiempo inferior a 4 horas, menos de 10 intervenciones manuales, 7 anti-patrones, 5 documentos) y las pruebas ANOVA, Wilcoxon y d de Cohen: el anteproyecto pide tabular las métricas y calcular la mejora relativa, y con una sola ejecución por tratamiento las pruebas inferenciales no aplican. R23.6 las trata como complementarias.
- Re-ejecutar T1 y T2 (S-6).
- Un sexto Skill, soporte para Django, FastAPI u otros lenguajes, y soporte multi-cloud (ALC-X).
- Instrumentar el código de los handlers con métricas personalizadas (ALC-X, ya reflejado en R17.2).
- Generar un pipeline de CI/CD completo y alojar el monolito en Fargate o App Runner (decisiones P-13 y P-8: el usuario confirmó no hacerlo).
- Ampliar la Matriz_Brechas con las brechas de Claude, o comparar sus esfuerzos en horas con los días-persona de la Rúbrica (decisión P-17: la Tabla_Equivalencias relaciona las brechas sin añadir cifras).
- Subir al repositorio la carpeta `Prueba-monolito/`, la exportación completa de la sesión de Kiro, el historial reconstruido o el PDF del chat, y atribuir un número de versión a Kiro que no consta en ningún archivo (decisión P-16).
- Publicar los Skills en el marketplace de Kiro: la sec. 1.2 ofrece el marketplace o un repositorio de GitHub como vías alternativas, y el repositorio cumple la segunda (R24.7).

## Matriz de trazabilidad

### Por requisito

La columna "Prueba o evidencia prevista" nombra archivos previstos; el diseño puede ajustar sus nombres sin cambiar el requisito. Los archivos existentes se indican como "existente".

| Req. | Skill o grupo | Cláusulas | Prueba o evidencia prevista |
|------|---------------|-----------|-----------------------------|
| R1 | Skill 01 | OE3, ALC-T, RES, FAS-3 | `skills/skill-01-analyzer/scripts/tests/test_s01_manifest_contract.py` (esquema, BOM, ida y vuelta, desempate); `test_integration.py` (existente); CI "Versioned manifest is up to date" (existente) |
| R2 | Skill 01 | OE3, ALC-T, RES, MAR | `test_s01_compute_target_fixtures.py` con monolitos de prueba para Fargate, App Runner y mixto; `test_endpoint_extractor.py` (existente) |
| R3 | Skill 01 | OE3, ALC-T, MAR, RES | `test_s01_recommended_pattern.py` (propiedades de determinismo y monotonía sobre `migration_complexity`, regresión del Monolito_Referencia con 6 `capas_simples` y 23 `hexagonal`); `test_skill_format.py` (instrucción en `SKILL.md`) |
| R4 | Skill 01 | ETI, ALC-X | `test_s01_privacy.py` (red bloqueada, archivo centinela, hashes de monolito) |
| R5 | Skill 02 | OG, OE3, ALC-T, PLA, RES | `skills/skill-02-persistence/scripts/tests/test_s02_templates.py` (cfn-lint de VPC, RDS y SSM; conjunto de rutas declaradas en el `SKILL.md` igual al conjunto creado por el script) |
| R6 | Skill 02 | RES, PLA, OG, ALC-X | `test_s02_models.py` (importación sin Flask, DDL PostgreSQL, hashes); `test_s02_postgres.py` (con PostgreSQL_Prueba: ida y vuelta de filas por modelo y reemplazo de `func.strftime` comparado con SQLite en memoria); `test_sqlite_detection.py` (existente) |
| R7 | Skill 02 | PLA, OG, ALC-X | `test_s02_alembic.py` (`--sql` de `upgrade` y `downgrade`, generación sin base de datos); `test_s02_postgres.py` (con PostgreSQL_Prueba: `upgrade`, catálogo de tablas, claves primarias y foráneas, `downgrade`, ciclo `upgrade`, `downgrade`, `upgrade`, y omisión con motivo explícito sin motor de Docker en ejecución); `.github/workflows/validate.yml` (existente, con el servicio PostgreSQL de la imagen fijada) |
| R8 | Skill 03 | OG, PLA, RES, FAS-3 | `skills/skill-03-strangler/scripts/tests/test_s03_authorizer_handler.py` (token de Flask-JWT-Extended, revocación, modo de falla); `test_s03_cli_and_guide.py` (secreto centinela, contrato de tabla) |
| R9 | Skill 03 | OG, PLA, RES, FAS-3 | `test_s03_templates.py` y `test_s03_authorizer_handler.py` (los dos `xfail` pasan a pruebas normales) |
| R10 | Skill 03 | OE3, RES, ALC-T, MAR, FAS-3 | `test_s03_phases.py` (cfn-lint por fase, ruta única, diferencia entre fases, `Tracing: Active`); informe de despliegue de fases (R22.16) |
| R11 | Skill 03 | PLA, OG, FAS-3 | `test_s03_rollback.py` (propiedades de rollback e idempotencia) |
| R12 | Skill 03 | OE3, ALC-T, RES | `test_s03_compute_templates.py` con `fixtures/manifest-three-targets.json` y cfn-lint |
| R13 | Skill 04 | RES, PLA, OE3 | `skills/skill-04-uploads/scripts/tests/test_s04_strategy_evaluation.py` (tabla completa de estrategias y dimensiones) |
| R14 | Skill 04 | OE3, PLA, ETI, ALC-T | `test_s04_templates.py` (el `xfail` de `/upload-url` pasa a prueba normal); `test_s04_presigned_handler.py` (existente) |
| R15 | Skill 05 | RES, FAS-3, MET-3 | `skills/skill-05-validator/scripts/tests/test_s05_validation_depth.py` (el `xfail` pasa a prueba normal); `test_s05_sam_validate.py` |
| R16 | Skill 05 | RES, OE1, MET-2, OE4 | `test_s05_gap_tracking.py` (mutaciones sobre la salida, estados `cerrada`, `parcial` y `sin_automatizar`, tope `parcial` de GAP-03 y GAP-14); `test_chain_default_layout.py` (existente) |
| R17 | Skill 05 | OG, PLA, OE3, ALC-T, ALC-X | `test_s05_observability.py` (cfn-lint, una alarma por función, parámetros de umbral) |
| R18 | Skill 05 | OG, PLA, ALC-X | `test_s05_operations.py` (pruebas generadas que se ejecutan, claves del archivo de variables, confirmación del destino de datos) |
| R19 | Evaluación | OE1, FAS-1, PLA | `docs/MATRIZ_BRECHAS.json`; `skills/_test_support/test_gap_matrix.py`; `experiment/EXPERIMENT_DESIGN.md` (datos del experimento preliminar, procedencia de las cifras de Claude y aclaración de la fila T1); `experiment/claude_gap_equivalences.json` y `.md`, `experiment/scripts/render_claude_equivalences.py` y `skills/_test_support/test_claude_gap_equivalences.py` (Tabla_Equivalencias, R19.8 a R19.14) |
| R20 | Evaluación | MET-1, OE4 | `experiment/scripts/measure_functional_coverage.py` y su prueba (verificación estática y dinámica contra PostgreSQL_Prueba en el Entorno_Entregado y en el Entorno_Común, esquema creado con la revisión de R7, omisión con motivo explícito sin motor de Docker en ejecución); prueba de análisis AST de que `monolith/serverless_taller/` no crea tablas (R20.14); `experiment/EXPERIMENT_DESIGN.md` (regla de MET-1 versionada antes de medir, R20.18); `experiment/REPRODUCIR.md` (inicio de Docker Desktop, R20.19); `experiment/results/functional-coverage-baseline.json` y `-t3.json` (cada uno con sus cuatro cifras: dos Entornos por dos Variantes) |
| R21 | Evaluación | MET-2, FAS-1, OE4 | `experiment/rubric.json` (versionado antes de calcular T3); `experiment/scripts/measure_residual_effort.py` y su prueba de propiedades (Cifra_Principal y Cotas); `experiment/results/residual-effort.json` |
| R22 | Evaluación | MET-3, ALC-S, ALC-X, ETI | `experiment/scripts/measure_deployability.py` y pruebas con AWS simulado (simulacro sin llamadas, cuenta y región, tope de 10 USD, limpieza); `experiment/DEPLOY_AUTHORIZATION.md` (por crear; anota la fecha al crearse); `experiment/REPRODUCIR.md` (instalación de SAM_CLI y comprobación del motor de Docker, y empaquetado del Baseline); `experiment/scripts/package_baseline.py` y su prueba con `serverless`, `aws` y `sam` simulados (intento sobre el Baseline, R22.17 a R22.21: árbol sin modificar, tiempo acotado, `no aplicable` con motivo y evidencia); `experiment/results/deployability.json` (con el bloque `baseline`) |
| R23 | Evaluación | OE4, FAS-3, FAS-4 | `experiment/EVALUATION_REPORT.md` (Métrica 1 con las ocho cifras de dos Entornos y dos Variantes, explicación de cada Entorno y declaración sobre el Baseline en el Entorno_Común; Cifra_Principal y Cotas de la Métrica 2; Métrica 3 con y sin exclusión, y MET-3 del Baseline medido o `no aplicable` con su motivo y su evidencia, R23.14 y R23.15); `experiment/treatment-3/SESSION_RECORD.md`; `experiment/treatment-3/provenance.json` |
| R24 | Transversal | OE2, ALC-T, FAS-2, MAR | `skills/_test_support/test_skill_format.py` (existente, ampliada); `.kiro/specs/skill-0N-*/`; `skills/skill-0N-*/templates/` |
| R25 | Transversal | FAS-3, OE3 | `skills/_test_support/test_independence.py`; `docs/ITERACION_SKILL_0N.md`; `docs/SESIONES_KIRO.md` |
| R26 | Transversal | OE3, OE4 | `docs/TRAZABILIDAD.md`; `skills/_test_support/test_traceability.py`; `.github/workflows/validate.yml` (existente) |
| R27 | Transversal | OE4, sec. 1.2, ALC-S | `skills/_test_support/test_determinism.py`; `experiment/REPRODUCIR.md` |
| R28 | Transversal | ALC-T, ETI | `skills/_test_support/test_generated_output_policy.py` (transformación SAM, parámetros, IAM, advertencias) |
| R29 | Transversal | ALC-X, ETI, OG | `skills/_test_support/test_docs_match_outputs.py`; `test_scope_guardrails.py` (hashes de `app/`, red bloqueada) |

### Por objetivo del anteproyecto

| Objetivo | Cómo se cumple | Requisitos |
|----------|----------------|------------|
| OG, capa de persistencia | Skill 02 genera VPC, Aurora, RDS Proxy, parámetros SSM, modelos adaptados y migración de esquema, y las pruebas ejercitan los modelos y la revisión de Alembic contra PostgreSQL_Prueba | R5, R6, R7, R20 |
| OG, capa de autenticación | Skill 03 acepta el JWT del monolito, revoca tokens y deja el login público en la fase 0 | R8, R9 |
| OG, capa de observabilidad | Alarmas, tableros, filtros de métricas y X-Ray en las funciones y etapas generadas | R17, R10, R14 |
| OG, capa de operación | Rollback por módulo, pruebas generadas, datos de desarrollo y entorno local | R11, R18 |
| OE1 | Matriz_Brechas con Capa, causa raíz y severidad; línea base reproducible; Tabla_Equivalencias que relaciona las 18 brechas de Claude con las 14 de Kiro; procedencia de las cifras de Claude | R19 |
| OE2 | Especificación funcional, plantillas de referencia, estándar y relación con steering, hooks y Powers por Skill | R24, R25 |
| OE3, Skill 01 | Análisis estático, destino de cómputo y patrón de diseño por endpoint | R1, R2, R3, R4 |
| OE3, Skill 02 | IaC de Aurora, VPC y RDS Proxy; modelos y esquema; salida declarada igual a salida producida | R5, R6, R7 |
| OE3, Skill 03 | IaC de API Gateway, Lambda, Fargate y App Runner; coexistencia y rollback | R8, R9, R10, R11, R12 |
| OE3, Skill 04 | IaC de S3 y Lambda; evaluación de estrategias de almacenamiento | R13, R14 |
| OE3, Skill 05 | Validación real, completitud, observabilidad (CloudWatch) y operación | R15, R16, R17, R18 |
| OE3, calidad transversal | SAM, mínimo privilegio, advertencias, fidelidad de la documentación, límites de alcance | R28, R29 |
| OE4, MET-1 | Cobertura funcional medida ejecutando los handlers contra PostgreSQL_Prueba, con el mismo procedimiento para Baseline y T3, en el Entorno_Entregado de cada tratamiento (cifra principal) y en un Entorno_Común de control | R20, R23, R6, R7 |
| OE4, MET-2 | Esfuerzo residual con Rúbrica versionada, Cifra_Principal y Cotas; reducción de al menos 60 % sobre la Cifra_Principal | R21, R16 |
| OE4, MET-3 | Desplegabilidad con `sam deploy`, solo con Autorización_Despliegue vigente (cuenta 123677442970, región us-east-1), con tope de costo y limpieza el mismo día; intento de medir también el Baseline (empaquetado con `serverless package` y `sam deploy`), o `no aplicable` con motivo y evidencia, nunca 0 %; umbral aplicado al escenario con Skills | R22 |
| OE4, informe | Comparación tabulada (MET-1 con sus ocho cifras; MET-3 del Baseline medido o `no aplicable`), procedencia de T3 y limitaciones | R23, R27 |
| ALC-X (exclusiones) | Sin refactorización, sin migración de datos en producción, solo Python y AWS, sin despliegue por los Skills | R4, R6, R7, R17, R18, R29 |
| ETI | Privacidad, mínimo privilegio, advertencias de revisión y de dependencia tecnológica | R4, R14, R28, R29 |
