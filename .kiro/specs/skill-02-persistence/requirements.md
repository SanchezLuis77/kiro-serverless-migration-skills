# Requirements Document

## Introduction

El Skill 02 — Migrador de Persistencia (`skill-02-persistence`) genera la capa de persistencia de una aplicación Flask monolítica que migra a AWS. A partir del manifiesto de migración del Skill 01 y del código del monolito, que solo lee, produce cuatro cosas: la infraestructura de base de datos como plantillas AWS SAM (VPC, clúster Aurora PostgreSQL Serverless v2, RDS Proxy y parámetros de SSM Parameter Store), copias de los modelos SQLAlchemy que una función Lambda importa sin Flask, un informe de las funciones SQL de SQLite que no existen en PostgreSQL y un entorno Alembic con la revisión inicial del esquema.

El Skill recomienda y no refactoriza. No reescribe consultas ni lógica de negocio (ALC-X), no se conecta a ninguna base de datos, no ejecuta Alembic, no despliega nada y no migra datos de producción. Quien aplica la infraestructura, crea el esquema y corrige las consultas es el desarrollador, desde un equipo con acceso a la VPC de la base de datos, siguiendo la guía de despliegue que el Skill genera.

El Skill se implementa como un paquete instalable en Kiro IDE siguiendo el estándar agentskills.io, con un script de entrada (`scripts/generate_persistence.py`) y tres módulos hermanos (`model_adapter.py`, `sql_portability.py` y `alembic_scaffold.py`) que usan solo la biblioteca estándar de Python 3.9 o superior. Este documento especifica el Skill en su versión 1.1.0. Sus tres requisitos tienen origen en los requisitos R5, R6 y R7 de la especificación `skills-anteproyecto-compliance`, reformulados para que este spec se lea sin ella; la tabla «Trazabilidad con skills-anteproyecto-compliance» del final relaciona cada criterio con su origen.

---

## Glossary

- **Generador**: El script `generate_persistence.py` y los módulos que importa, que producen todos los archivos del Skill.
- **Manifiesto**: El archivo `migration-manifest.json` que produce el Skill 01 y que el Generador recibe en `--manifest`.
- **Monolito de referencia**: La aplicación Flask *Taller PyME* ubicada en `monolith/` del repositorio: 29 endpoints y 5 modelos repartidos en 4 archivos de `app/models/` (`usuario.py`, `cliente.py`, `servicio.py` y `orden_trabajo.py`, que define `OrdenTrabajo` y `DetalleOrden`).
- **Modelo**: Una clase del monolito que hereda de `db.Model` (Flask-SQLAlchemy).
- **Modelos adaptados**: Las copias de los modelos en SQLAlchemy puro que el Generador escribe en `db-layer/models/`, sin dependencia de Flask ni de Flask-SQLAlchemy.
- **Informe de portabilidad**: El archivo `sql-portability-report.json`, que lista los usos de funciones SQLite no portables a PostgreSQL con su reemplazo y la lista `adaptation_warnings`.
- **Revisión inicial**: El archivo `alembic/versions/0001_initial.py`, que crea las tablas de los modelos adaptados y las elimina en `downgrade`.
- **Plantilla SAM**: Una plantilla de CloudFormation con `Transform: AWS::Serverless-2016-10-31`, que acepta `sam validate --lint` y `sam deploy`.
- **Plantilla de referencia**: Un ejemplo de salida versionado en la carpeta `templates/` del Skill, con nombre `<tipo>.reference.yaml`.
- **PostgreSQL_Prueba**: Una base de datos PostgreSQL real que usan solo las pruebas: un contenedor Docker desechable con la imagen `postgres:15.4`, o un servicio PostgreSQL de la integración continua con esa misma imagen. Tiene la misma versión mayor (15) que el `EngineVersion` de la plantilla de Aurora. Ningún generador se conecta a ella.
- **Suite de pruebas**: El comando `python -m pytest` ejecutado desde la raíz del repositorio con `requirements-dev.txt` instalado.
- **cfn-lint**: El validador de plantillas CloudFormation que se instala desde `requirements-dev.txt`.
- **SAM_CLI**: La herramienta `sam`, cuya validación (`sam validate --lint`) se ejecuta solo donde está instalada.
- **Cláusulas del anteproyecto**: Abreviaturas con las que se cita el anteproyecto *Diseño y Evaluación de Agent Skills para Kiro IDE Orientados a la Migración de Aplicaciones Monolíticas a Arquitecturas Serverless en AWS*. **OG**: objetivo general (sec. 2.1). **OE2**, **OE3** y **OE4**: objetivos específicos (sec. 2.2). **ALC-T**: alcance técnico y funcional (sec. 3). **ALC-X**: limitaciones y exclusiones (sec. 3). **PLA**: planteamiento del problema y capas con brechas (sec. 1.1). **RES**: descripción de los cinco Skills en la ficha resumen (punto 16). **ETI**: riesgos éticos y mitigaciones (sec. 5). **FAS**: fases del trabajo (sec. 6.4).
- **Decisiones P-n**: Las decisiones del investigador que registra la especificación `skills-anteproyecto-compliance`. Este spec cita P-3 y P-9, con el valor que Luis confirmó.
- **Skill**: Paquete instalable en Kiro IDE que automatiza una etapa del pipeline de migración, siguiendo el estándar agentskills.io.

---

## Requirements

### Requirement 1: Plantillas de infraestructura de persistencia

**User Story:** Como desarrollador que migra la base de datos, quiero que el Generador produzca las plantillas de VPC, Aurora Serverless v2, RDS Proxy y parámetros de SSM validadas con herramientas reales, para que la capa de persistencia se despliegue sin reescribir las plantillas.

**Cláusulas del anteproyecto:** OG (capa de persistencia); OE2 (plantillas de referencia por Skill); OE3 (IaC de Aurora Serverless); ALC-T (AWS SAM, Aurora Serverless v2, RDS Proxy, SSM Parameter Store); PLA (la capa de persistencia carecía de RDS, VPC, subredes, grupos de seguridad y RDS Proxy); RES (Skill 2, «genera la infraestructura de base de datos»); ETI (plantillas con parámetros, mínimo privilegio, advertencia de revisión profesional y nota de dependencia de servicios propietarios); OE4 y sec. 1.2 (resultados reproducibles). **Decisión P-9** (valor confirmado por Luis: incluir): la salida del Skill incluye los modelos adaptados (Requisito 2) y el entorno Alembic (Requisito 3), y el `SKILL.md` coincide con ella.

#### Acceptance Criteria

1. WHEN el Generador procesa el Manifiesto del monolito de referencia, THE Generador SHALL generar `template-vpc.yaml` (VPC, subredes públicas y privadas, NAT Gateway y grupos de seguridad), `template-rds.yaml` (clúster Aurora Serverless v2, RDS Proxy y secreto de credenciales) y `template-ssm.yaml` (parámetros de SSM Parameter Store con la configuración de conexión).

2. FOR ALL plantillas generadas por el Generador, con las opciones por defecto y con valores válidos de `--db-name` y `--vpc-cidr`, THE Suite de pruebas SHALL verificar con cfn-lint que el número de hallazgos de nivel Error es cero, y SHALL verificar con `sam validate --lint` que la plantilla es válida WHERE SAM_CLI está instalado.

3. WHEN el Generador termina, THE conjunto de rutas que el `SKILL.md` declara como salida SHALL ser igual al conjunto de rutas que el Generador crea: toda ruta declarada existe tras la ejecución y toda ruta creada figura en el `SKILL.md` (la prueba compara ambos conjuntos). El conjunto son doce rutas fijas (`template-vpc.yaml`, `template-rds.yaml`, `template-ssm.yaml`, `DEPLOYMENT_GUIDE.md`, `sql-portability-report.json`, `db-layer/models/__init__.py`, `db-layer/models/base.py`, `db-layer/connection.py`, `alembic/alembic.ini`, `alembic/env.py`, `alembic/script.py.mako` y `alembic/versions/0001_initial.py`) más un módulo `db-layer/models/<módulo>.py` por cada archivo de modelos del monolito.

4. THE parámetros de SSM generados SHALL incluir el punto de enlace del RDS Proxy, el nombre de la base de datos, la referencia (ARN) al secreto de credenciales y el puerto, y SHALL ser solo referencias: ningún valor secreto se escribe en los archivos generados.

5. THE Suite de pruebas SHALL ejecutar el Generador sobre el Manifiesto del monolito de referencia sin depender de la salida de otro Skill generada en disco.

6. THE plantilla `template-rds.yaml` SHALL generar el secreto de credenciales en Secrets Manager (`GenerateSecretString`, con el usuario `dbadmin`), leerlo en el clúster con referencias dinámicas `{{resolve:secretsmanager:...}}` y enlazarlo al clúster con `AWS::SecretsManager::SecretTargetAttachment`, y SHALL abstenerse de declarar parámetros de usuario o de contraseña, de modo que ninguna contraseña viaja por parámetros, por la línea de comandos ni por archivos.

7. FOR ALL plantillas generadas, THE plantilla SHALL declarar `Transform: AWS::Serverless-2016-10-31`, SHALL recibir el nombre del entorno y el CIDR de la VPC como parámetros (el valor de `--vpc-cidr` es el valor por defecto del parámetro `VpcCidr` y las cuatro subredes se derivan de él con `Fn::Cidr`) y SHALL abstenerse de escribir identificadores fijos de cuenta o de región.

8. THE plantilla `template-rds.yaml` SHALL fijar `EngineVersion` en una versión menor de Aurora PostgreSQL 15 que AWS ofrezca, y THE Suite de pruebas SHALL verificar que la versión mayor de la imagen de PostgreSQL_Prueba es igual a la de `EngineVersion`.

9. IF el valor de `--db-name` no cumple `^[A-Za-z][A-Za-z0-9_]{0,62}$` o el de `--vpc-cidr` no es un CIDR IPv4 /16 en su forma canónica, THEN THE Generador SHALL terminar con código de salida 4, escribir el motivo en la salida de error y no escribir ningún archivo.

10. IF el archivo del Manifiesto no existe o no es válido, THEN THE Generador SHALL terminar con código de salida 1, y IF el directorio del monolito no existe, THEN THE Generador SHALL terminar con código de salida 2; en ambos casos SHALL escribir el motivo en la salida de error y no escribir ningún archivo.

11. FOR ALL roles IAM definidos en las plantillas o en la guía generadas, THE Generador SHALL limitar `Resource` a ARNs concretos, salvo las acciones sin permisos a nivel de recurso que una lista versionada de las pruebas nombra (las de interfaces de red de EC2), y THE guía SHALL abstenerse de conceder `rds-db:connect`, porque el RDS Proxy se crea con `IAMAuth: DISABLED` y las credenciales llegan por Secrets Manager.

12. FOR ALL plantillas, guías e informes generados, THE archivo SHALL incluir la advertencia de que un profesional debe revisar el contenido antes de aplicarlo en un entorno productivo, y THE `DEPLOYMENT_GUIDE.md` SHALL incluir una nota sobre la dependencia de servicios propietarios de AWS y sus implicaciones.

13. WHEN el Generador se ejecuta dos veces con el mismo Manifiesto, el mismo monolito y las mismas opciones, THE archivos generados SHALL ser idénticos byte a byte, excepto las líneas que empiezan por `Fecha de generación:`, y THE Generador SHALL escribirlos en UTF-8 sin BOM y con finales de línea LF en cualquier sistema.

14. THE carpeta `templates/` del Skill SHALL contener `template-vpc.reference.yaml`, `template-rds.reference.yaml` y `template-ssm.reference.yaml`, que son la salida del Generador para el monolito de referencia con las opciones por defecto, y THE Suite de pruebas SHALL validarlas con cfn-lint.

---

### Requirement 2: Adaptación de modelos ORM y portabilidad de funciones SQL

**User Story:** Como desarrollador que pasa de SQLite a PostgreSQL, quiero que el Generador entregue copias adaptadas de los modelos y un informe de funciones SQL no portables, para usar los modelos en las funciones Lambda sin tocar el código del monolito.

**Cláusulas del anteproyecto:** RES (Skill 2, «adapta los modelos ORM»); PLA (adaptación de funciones SQL no portables entre motores); OG (capa de persistencia); OE3 (análisis estático del código por AST); ALC-X (sin refactorización automática de la lógica de negocio). **Decisión P-9** (valor confirmado por Luis: incluir). **Decisión P-3** (valor confirmado por Luis: opción B con A como precondición): lo «funcional» se comprueba ejecutando contra un PostgreSQL real en Docker, con el análisis estático como precondición; por eso las pruebas de los criterios 6 y 7 usan PostgreSQL_Prueba para probar la capa de persistencia.

#### Acceptance Criteria

1. WHEN el Generador analiza los modelos del monolito, THE Generador SHALL escribir en `db-layer/models/` una copia adaptada de cada archivo de modelos, en SQLAlchemy puro y con tipos y valores por defecto del servidor compatibles con PostgreSQL, y SHALL escribir además `db-layer/models/base.py`, `db-layer/models/__init__.py` y `db-layer/connection.py`.

2. THE copias adaptadas SHALL importarse en un proceso donde Flask y Flask-SQLAlchemy no están disponibles (la prueba bloquea esos módulos).

3. FOR ALL tablas de los modelos adaptados, THE Suite de pruebas SHALL verificar que la sentencia CREATE TABLE se compila con el dialecto PostgreSQL de SQLAlchemy sin servidor de base de datos, y que el número de tablas compiladas es igual al número de modelos detectados.

4. WHEN el Generador detecta una función SQLite no portable en el código del monolito, THE Generador SHALL informar en el Informe de portabilidad el archivo, la línea, la función y el reemplazo PostgreSQL, y SHALL dejar sin cambios el código del monolito (comparación de hashes).

5. WHEN el Generador procesa el monolito de referencia, THE Generador SHALL listar en el Informe de portabilidad exactamente un uso de función SQLite (`func.strftime` en `app/blueprints/reportes/routes.py`, línea 149, con los tres formatos `%Y-%m`, `%Y-%W` y `%Y-%m-%d`) y SHALL detectar 5 modelos.

6. WHEN PostgreSQL_Prueba está disponible, FOR ALL modelos adaptados, THE Suite de pruebas SHALL insertar al menos una fila por modelo en la base creada con la Revisión inicial del Requisito 3 (con valores válidos para cada tipo de columna y respetando las claves foráneas), consultarla con el modelo adaptado y comprobar que los valores leídos son iguales a los insertados (propiedad de ida y vuelta, con un número de ejemplos acotado por el costo de la base real).

7. WHEN PostgreSQL_Prueba está disponible, THE Suite de pruebas SHALL ejecutar el reemplazo PostgreSQL que el Informe de portabilidad indica para `func.strftime` sobre filas de `OrdenTrabajo` con fechas conocidas, y SHALL comprobar que devuelve los mismos períodos, conteos y sumas que la consulta original con `func.strftime` ejecutada sobre SQLite en memoria con las mismas filas, para cada uno de los tres formatos de `app/blueprints/reportes/routes.py` (`%Y-%m`, `%Y-%W` y `%Y-%m-%d`), con fechas que incluyan los primeros días de enero (donde la numeración de `%W` de SQLite y la de `WW` de PostgreSQL difieren).

8. THE pruebas de los criterios 6 y 7 SHALL seguir la política de disponibilidad de PostgreSQL_Prueba del criterio 3.9 (omisión con motivo explícito).

9. THE Generador SHALL aplicar a cada archivo de modelos las reglas de adaptación A1 a A6 del diseño (importaciones, base declarativa, tipos, claves foráneas, valores por defecto del servidor y usos de `db.` en métodos), SHALL copiar sin cambios los métodos de las clases y los valores `default=` del lado Python, y SHALL dejar sin cambios, con su archivo y su línea en la lista `adaptation_warnings`, todo uso de `db.` o de Flask que no puede traducir.

10. THE expresión PostgreSQL que el Informe de portabilidad da para el formato `%Y-%W` SHALL reproducir la numeración de semana de SQLite (semanas desde el primer lunes del año, con relleno a dos dígitos) mediante una expresión explícita, y SHALL abstenerse de usar `WW` o `IW` de `to_char`.

11. IF el formato de `func.strftime` no es una constante resoluble en la misma función o contiene un código que la tabla de traducción no soporta, THEN THE Generador SHALL registrar el uso con `resolved: false`, `manual_review: true` y `manual_review_reason`, y SHALL abstenerse de proponer una expresión PostgreSQL para el formato que no puede traducir.

---

### Requirement 3: Migración de esquema con Alembic

**User Story:** Como desarrollador que crea el esquema en Aurora, quiero que el Generador entregue un entorno Alembic con la revisión inicial del esquema, para crear y revertir las tablas sin escribir el esquema a mano.

**Cláusulas del anteproyecto:** PLA (la capa de persistencia carecía de «scripts de migración de esquema de SQLite a PostgreSQL»); OG (capa de persistencia); OE3 (análisis estático por AST); ALC-X (sin migración de datos en producción). **Decisión P-9** (valor confirmado por Luis: incluir): PLA nombra los scripts de migración de esquema y RES la adaptación de los modelos ORM, de modo que el anteproyecto prevalece sobre la tesis, que los lista como trabajo futuro; sigue excluida cualquier migración de datos de producción. **Decisión P-3** (valor confirmado por Luis: opción B con A como precondición): la prueba de la Revisión inicial usa PostgreSQL_Prueba (criterios 6 a 10).

#### Acceptance Criteria

1. WHEN el Generador procesa los modelos, THE Generador SHALL generar un entorno Alembic (`alembic.ini`, `env.py`, `script.py.mako` y la Revisión inicial) y SHALL escribir la Revisión inicial de forma estática, sin `autogenerate`, de modo que cree todas las tablas de los modelos adaptados con sus claves primarias y sus claves foráneas.

2. FOR ALL modelos detectados, THE Revisión inicial generada SHALL producir, en modo `--sql` (sin base de datos), una sentencia CREATE TABLE por modelo en un orden que respeta las dependencias de claves foráneas: la tabla referenciada se crea antes que quien la referencia y, entre las tablas listas para crearse, la de menor nombre va primero.

3. THE Revisión inicial generada SHALL incluir una función `downgrade` que elimina las tablas en el orden inverso, verificada en modo `--sql`.

4. THE Generador SHALL generar los scripts sin conectarse a ninguna base de datos, sin ejecutar Alembic, sin leer `DATABASE_URL` y sin copiar datos (ALC-X); la prueba ejecuta el Generador sin cadena de conexión y con la red bloqueada.

5. THE `DEPLOYMENT_GUIDE.md` SHALL documentar cómo aplicar (`alembic upgrade head`) y revertir (`alembic downgrade -1`) la Revisión inicial desde un equipo con acceso a la VPC de la base de datos, y SHALL declarar que en modo `--sql` el comando `downgrade` exige el rango `head:base`, porque `-1` solo funciona en línea.

6. WHEN PostgreSQL_Prueba está disponible, THE Suite de pruebas SHALL ejecutar `upgrade` de la Revisión inicial generada sobre una base vacía y SHALL comprobar, consultando el catálogo de PostgreSQL, que existen tantas tablas como modelos detectados (5 para el monolito de referencia) y que sus claves primarias y sus claves foráneas (columna, tabla y columna referenciadas) son iguales a las de los modelos adaptados.

7. WHEN PostgreSQL_Prueba está disponible, THE Suite de pruebas SHALL ejecutar `downgrade` después de `upgrade` y SHALL comprobar que no queda ninguna tabla de los modelos, y FOR ALL secuencias `upgrade`, `downgrade`, `upgrade`, THE esquema resultante SHALL ser igual al del primer `upgrade` (propiedad de ida y vuelta).

8. THE Suite de pruebas SHALL usar como PostgreSQL_Prueba un contenedor Docker desechable con imagen de versión exacta fijada, que la propia prueba crea y elimina, o un servicio PostgreSQL de la integración continua con esa misma imagen, y SHALL usar la conexión solo en la prueba: el Generador no participa de ella (criterio 4).

9. IF no hay un motor de Docker en ejecución ni un servicio PostgreSQL con la imagen fijada, THEN THE Suite de pruebas SHALL omitir las pruebas que usan PostgreSQL_Prueba (criterios 2.6, 2.7, 3.6 y 3.7) con un motivo explícito que nombra la causa (por ejemplo, que el CLI de Docker está instalado pero el motor no está iniciado), SHALL abstenerse de contarlas como aprobadas y SHALL informar en su salida cuántas se omitieron.

10. THE flujo `.github/workflows/validate.yml` SHALL declarar un servicio PostgreSQL con la imagen fijada, de modo que las pruebas con PostgreSQL_Prueba se ejecuten en la integración continua, y THE Suite de pruebas SHALL verificar que la imagen declarada en el flujo coincide con la imagen que usan las pruebas.

11. THE Generador SHALL tratar una tabla que se referencia a sí misma como una tabla sin dependencias de orden: su clave foránea propia se escribe dentro del `op.create_table` de esa tabla y la generación no se detiene.

12. IF las claves foráneas de los modelos forman un ciclo entre dos o más tablas, THEN THE Generador SHALL detener la generación antes de escribir ningún archivo, terminar con código de salida 3 y escribir en la salida de error un mensaje que nombra las tablas del ciclo.

---

## Trazabilidad con skills-anteproyecto-compliance

Cada criterio de este spec tiene su origen en un requisito de la especificación `skills-anteproyecto-compliance`. Los docstrings de las pruebas del Skill citan los números de esa especificación (por ejemplo, `Validates: Requirements 6.4`); esta tabla los traduce a los de este documento. Los criterios «nuevo en 1.1.0» describen comportamientos que el diseño de esa especificación fija y que la iteración 1.1.0 del Skill completó.

| Criterio de este spec | Origen en skills-anteproyecto-compliance |
|---|---|
| 1.1 a 1.5 | R5.1 a R5.5 |
| 1.6 | R5.4 (credenciales: el secreto lo genera la plantilla); nuevo en 1.1.0 |
| 1.7 | R28.1 y R28.2 (SAM, parámetros de entorno y CIDR) |
| 1.8 | R7.10 y decisión de diseño D-10 (versión mayor de la imagen y de Aurora); nuevo en 1.1.0 |
| 1.9 y 1.10 | Contrato de salida del Skill 02 (códigos de salida); nuevo en 1.1.0 |
| 1.11 | R28.3 (mínimo privilegio) |
| 1.12 | R28.4 y R28.5 (advertencia de revisión y nota de servicios propietarios) |
| 1.13 | R27.1 (reproducibilidad) y D-16 (marcas de tiempo) |
| 1.14 | R24.3 (plantillas de referencia) |
| 2.1 a 2.8 | R6.1 a R6.8 |
| 2.9 a 2.11 | R6.1, R6.4 y R6.5; reglas A1 a A6 y decisión D-12 del diseño; nuevo en 1.1.0 |
| 3.1 a 3.10 | R7.1 a R7.10 |
| 3.11 y 3.12 | R7.1 a R7.3 y decisión D-15 (orden de creación y ciclos); nuevo en 1.1.0 |
