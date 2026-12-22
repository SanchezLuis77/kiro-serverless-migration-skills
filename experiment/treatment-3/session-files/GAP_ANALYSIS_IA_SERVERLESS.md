# Gap Analysis — Capacidad de IA para Convertir Monolito Flask a Serverless AWS
## Trabajo de Grado de Maestría — Pontificia Universidad Javeriana Cali

**Caso de estudio:** Aplicación Taller Automotriz (Flask + SQLAlchemy + SQLite → AWS Lambda)  
**Fecha:** Diciembre 2026  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia

---

## Resumen del Gap Analysis

Este análisis evalúa qué tan lejos llega la automatización mediante IA (el pipeline de Skills 01–05) en la conversión de un monolito Flask a arquitectura serverless en AWS, y dónde se detiene. Los gaps se clasifican según la causa raíz del límite: análisis estático, lógica de negocio, infraestructura operacional, o decisiones que requieren contexto humano.

**Resultado global:** La IA automatizó el ~60 % del trabajo total de conversión, medido en artefactos necesarios para un despliegue productivo. El 40 % restante requiere intervención humana, y esa brecha no es aleatoria — sigue un patrón claro que se describe en la Sección 3.

---

## 1. Mapa de Cobertura

### 1.1 Lo que la IA automatizó completamente

| Capacidad | Cobertura | Evidencia |
|-----------|:---------:|-----------|
| Análisis estático AST de endpoints Flask | ✅ 100% | 29/29 endpoints clasificados |
| Detección de anti-patrones serverless | ✅ 100% | 7 tipos, 25 instancias |
| Generación de IaC para red (VPC, subredes, NAT, SG) | ✅ 100% | `template-vpc.yaml` sin errores cfn-lint |
| Generación de IaC para base de datos (Aurora Serverless v2, RDS Proxy) | ✅ 100% | `template-rds.yaml` sin errores cfn-lint |
| Adaptación de modelos SQLAlchemy a PostgreSQL puro | ✅ 100% | 5 modelos adaptados, 0 adaptation_warnings |
| Generación de migraciones Alembic (esquema inicial) | ✅ 100% | `0001_initial.py` con orden correcto de FK |
| Traducción de funciones SQLite a PostgreSQL | ✅ 100% | 3 formatos de `strftime` resueltos |
| IaC de API Gateway con enrutamiento por endpoint y por fase | ✅ 100% | 6 fases + 15 plantillas rollback generadas |
| Código del Lambda Authorizer JWT + DynamoDB blacklist | ✅ 100% | `authorizer/lambda_function.py` completo |
| IaC de uploads a S3 con POST prefirmado | ✅ 100% | `template-s3.yaml` + `template-presigned-lambda.yaml` |
| Código de la función presigned POST | ✅ 100% | `presigned-function/lambda_function.py` completo |
| Generación de eventos de prueba por endpoint | ✅ 100% | 29 JSONs en `operations/events/` |
| Generación de tests unitarios por módulo | ✅ 100% | 7 archivos en `operations/tests/` |
| Plantillas de observabilidad (CloudWatch) | ✅ 100% | `template-observability.yaml` |
| Parámetros SSM para conexión a BD | ✅ 100% | `template-ssm.yaml` |

### 1.2 Lo que la IA automatizó parcialmente

| Capacidad | Cobertura | Qué falta |
|-----------|:---------:|-----------|
| Resolución del anti-patrón `AP-token-blacklist` | 🟡 50% | IaC y authorizer generados; el monolito no fue modificado para escribir en la tabla DynamoDB |
| Resolución del anti-patrón `AP-local-filesystem` | 🟡 60% | IaC S3 + Lambda generadas; el cliente y el endpoint de registro no se actualizaron |
| Resolución del anti-patrón `AP-strftime-sqlite` | 🟡 70% | Expresión PostgreSQL calculada; el desarrollador la aplica en el código |
| Resolución del anti-patrón `AP-cross-blueprint` | 🟡 40% | Lambda Layers definidas en el manifiesto; el código refactorizado sin importaciones cruzadas no se generó |
| CORS del API principal | 🟡 30% | CORS del bucket S3 y función uploads parametrizado; el API Gateway principal no tiene `OPTIONS` ni cabeceras CORS |
| Gestión de secretos (JWT + BD) | 🟡 70% | Secreto de BD autogenerado por Secrets Manager; JWT secret requiere `aws ssm put-parameter` manual |

### 1.3 Lo que la IA NO automatizó

| Capacidad | Cobertura | Causa raíz del gap |
|-----------|:---------:|-------------------|
| Código de handlers Lambda de los 5 módulos | ❌ 0% | Requiere reescritura de lógica de negocio |
| Corrección de `AP-session-flask` | ❌ 0% | Requiere modificar lógica de autenticación del monolito |
| Corrección de `AP-order-num-ts` | ❌ 0% | Requiere reescribir generación de IDs en el código |
| Corrección de `AP-in-memory-singleton` | ❌ 0% | Requiere decidir qué servicio externo reemplaza el singleton (ElastiCache, DynamoDB, etc.) |
| Infraestructura de caché (ElastiCache / Redis) | ❌ 0% | No hay equivalente automático generado para el singleton en memoria |
| Migración de datos SQLite → Aurora PostgreSQL | ❌ 0% | Requiere acceso a datos de producción, que el Skill nunca toca |
| Pipeline CI/CD | ❌ 0% | Decisión organizacional (CodePipeline, GitHub Actions, Jenkins, etc.) |
| Endpoint `/health` en el monolito | ❌ 0% | Requiere modificar el código del monolito |
| Logging de ejecución en API Gateway | ❌ 0% | Requiere rol `AWS::ApiGateway::Account` a nivel de cuenta (decisión de infraestructura compartida) |
| Réplica de lectura Aurora y rotación de secretos | ❌ 0% | Decisión de disponibilidad y seguridad operacional |
| Alojamiento del monolito durante la coexistencia | ❌ 0% | El NLB apunta al monolito pero el Skill no lo despliega |
| Testing E2E entre fases | ❌ 0% | Requiere entorno desplegado y datos reales |

---

## 2. Los 14 Gaps del Modelo de Brechas

La siguiente tabla consolida los gaps identificados por el pipeline, su estado al finalizar la generación automática, y la naturaleza de la brecha de investigación.

| ID | Nombre del Gap | Estado automático | Causa del límite |
|----|----------------|:-----------------:|-----------------|
| **GAP-01** | Enrutamiento manual por endpoint en API Gateway | `parcial` | El Skill genera un método REST por endpoint, pero no puede inferir dinámicamente rutas nuevas o renombradas sin volver a correr el análisis |
| **GAP-02** | Upload de archivos — cambio de contrato de API | `parcial` | El contrato cambia de 1 a 2 pasos; el cliente web no fue modificado y el endpoint de registro del monolito tampoco |
| **GAP-03** | Revocación de tokens JWT — semántica fail-open | `parcial` | El authorizer y la tabla DynamoDB existen; el monolito no escribe en la tabla; la decisión de fail-open vs fail-closed es de seguridad, no de código |
| **GAP-04** | `func.strftime()` SQLite → PostgreSQL | `parcial` | La traducción fue calculada; la aplicación manual en el código la hace el desarrollador |
| **GAP-05** | Empaquetado de Lambda Layers | `no iniciado` | El Skill define qué va en cada capa pero no genera el `requirements.txt` consolidado ni el script de empaquetado (`pip install -t`) |
| **GAP-06** | Cold start de Lambda en VPC | `no iniciado` | El Skill genera VPC pero no analiza el impacto de latencia por cold start, no configura Provisioned Concurrency ni sugiere warm-up |
| **GAP-07** | Estado en servicios: RDS Proxy y ElastiCache | `parcial` | RDS Proxy generado; ElastiCache para `cache_service` no generado; el singleton en memoria no tiene reemplazo IaC |
| **GAP-08** | CORS y seguridad del API principal | `parcial` | Orígenes configurados en S3 y función de uploads; el API REST principal no tiene cabeceras CORS ni respuestas `OPTIONS` |
| **GAP-09** | Idempotencia de las funciones Lambda | `no iniciado` | El Skill no analiza si los handlers son idempotentes, ni genera lógica de deduplicación para retries de Lambda o API Gateway |
| **GAP-10** | Paginación de consultas sin límite | `parcial` | El Skill detecta `for x in Modelo.query.all()` (L1), pero no detecta variantes materializadas (`ordenes = Orden.query.all(); for o in ordenes`), y no genera código de paginación |
| **GAP-11** | Estrategia multi-cuenta y multi-región | `no iniciado` | Las plantillas no tienen ningún parámetro de región o cuenta condicional; el despliegue multi-región requiere replicación de DynamoDB, Aurora Global Database y Route 53 |
| **GAP-12** | Gestión de secretos y rotación | `parcial` | Secreto de BD con Secrets Manager generado pero sin `RotationSchedule`; JWT secret requiere `ssm put-parameter` manual |
| **GAP-13** | Backpressure y throttling de Lambda | `no iniciado` | No se generaron reservas de concurrencia (`ReservedConcurrentExecutions`), DLQs, ni configuración de throttling en API Gateway por plan de uso |
| **GAP-14** | Generación de IDs únicos bajo concurrencia | `parcial` | Anti-patrón detectado; `datetime.utcnow()` como ID no fue reemplazado por `uuid.uuid4()` en el código |

---

## 3. Patrón de los Gaps — Dónde Falla la IA de Forma Sistemática

Analizando los 14 gaps, se identifican **4 causas raíz recurrentes**. Cada una representa una dirección de investigación diferente para la maestría.

### Causa Raíz 1 — Límite del Análisis Estático (AST)
**Gaps afectados:** GAP-01, GAP-10, GAP-14

La IA analiza la forma del código (el árbol sintáctico) pero no su semántica ni su comportamiento en tiempo de ejecución. No puede detectar:
- Un bucle sobre una colección ya materializada en una variable (`ordenes = Orden.query.all(); for o in ordenes`).
- Alias de objetos (`s = db.session; s.add(...)`).
- Efectos secundarios a través de múltiples niveles de llamadas (call graphs).
- Rutas de API creadas dinámicamente (decoradores con variables).

**Brecha de investigación:** ¿Puede el análisis dinámico (tracing en tiempo de ejecución con datos de producción) complementar el análisis estático para detectar estos anti-patrones? ¿Qué porcentaje de los gaps de detección se cierra con un análisis combinado estático + dinámico?

### Causa Raíz 2 — Reescritura de Lógica de Negocio
**Gaps afectados:** GAP-02 (parcial), GAP-03 (parcial), GAP-05, GAP-09, GAP-13, GAP-14

El pipeline detecta anti-patrones y genera la infraestructura alternativa, pero **no reescribe el código del monolito** ni genera el código de las nuevas funciones Lambda. Esta decisión fue deliberada (principio de no modificar la lógica de negocio), pero crea la brecha más grande: el desarrollador recibe plantillas IaC completas y un diagnóstico detallado, pero debe escribir todos los handlers desde cero.

**Brecha de investigación:** ¿Puede un modelo de lenguaje grande (LLM) generar handlers Lambda correctos a partir del código Flask existente, usando el manifiesto de migración como contexto? ¿Cuál es la tasa de error en endpoints con complejidad `very_high` vs `low`? ¿Qué prompts o técnicas de few-shot producen código más confiable?

### Causa Raíz 3 — Decisiones que Requieren Contexto Organizacional
**Gaps afectados:** GAP-03 (fail-open vs fail-closed), GAP-06 (cold start SLA), GAP-07 (ElastiCache vs DynamoDB), GAP-08 (orígenes CORS), GAP-11 (multi-región), GAP-12 (rotación de secretos)

Estas no son brechas técnicas puras: son decisiones que dependen del contexto del negocio (SLA de disponibilidad, presupuesto, política de seguridad, regulación de datos). La IA genera valores por defecto razonables pero no puede inferir:
- Si el sistema tolera tokens revocados durante una caída de DynamoDB (negocio de pagos vs app de gestión de taller).
- Si el 99.9 % de SLA justifica el costo de Provisioned Concurrency.
- En qué regiones AWS deben replicarse los datos según regulación (GDPR, Ley 1581 en Colombia).

**Brecha de investigación:** ¿Qué formato de "cuestionario de contexto organizacional" previo al análisis reduce el número de gaps de tipo 3? ¿Pueden estas decisiones codificarse como reglas de negocio configurables en el pipeline, o su variabilidad es demasiado alta para parametrizarlas?

### Causa Raíz 4 — Infraestructura que Requiere Estado Externo
**Gaps afectados:** GAP-05 (Lambda Layers empaquetadas), GAP-06 (cold start real), GAP-07 (ElastiCache), GAP-13 (throttling real)

El pipeline genera IaC correcta según las mejores prácticas, pero algunas decisiones de infraestructura solo pueden tomarse correctamente con datos de carga real (p. ej., la capacidad mínima y máxima de ACU de Aurora, el TTL de caché del authorizer, los límites de concurrencia de Lambda). El Skill genera valores por defecto que pueden estar fuera del rango óptimo para la carga real de la aplicación.

**Brecha de investigación:** ¿Puede un análisis de trazas de producción del monolito (APM, logs de acceso) alimentar al pipeline para parametrizar automáticamente los valores de capacidad, timeouts y concurrencia? ¿Qué métricas del monolito son predictivas de los parámetros serverless óptimos?

---

## 4. Tabla Consolidada de Gaps para la Investigación

| Gap | Causa raíz | Automatizable con IA | Dificultad estimada | Dirección de investigación |
|-----|-----------|:--------------------:|:-------------------:|---------------------------|
| GAP-01 | Límite AST | Sí (análisis dinámico) | Media | Combinación AST + tracing |
| GAP-02 | Reescritura de código | Parcial (LLM) | Alta | Generación de código con LLM + contratos OpenAPI |
| GAP-03 | Decisión organizacional | No completamente | Alta | Cuestionario de contexto + reglas de negocio |
| GAP-04 | Límite AST (ya resuelto en traducción, pendiente en aplicación) | Sí (patch automático) | Media | Transformación de código (codemod) |
| GAP-05 | Infraestructura operacional | Sí | Baja | Generación de `Makefile` / scripts de empaquetado |
| GAP-06 | Estado externo (carga real) | Parcial | Alta | APM del monolito → parámetros Lambda |
| GAP-07 | Decisión técnica + estado externo | Parcial (ElastiCache IaC) | Media | Generar template ElastiCache condicional |
| GAP-08 | Configuración incompleta | Sí | Baja | Agregar recursos `AWS::ApiGateway::GatewayResponse` y `OPTIONS` automáticamente |
| GAP-09 | Reescritura de código | Parcial (LLM) | Alta | Análisis de idempotencia + generación de wrappers |
| GAP-10 | Límite AST | Parcial (análisis dinámico) | Alta | Profiling de consultas + detección dinámica |
| GAP-11 | Decisión organizacional | No | Muy alta | Fuera del scope de migración automática |
| GAP-12 | Configuración incompleta | Sí | Baja | Agregar `RotationSchedule` y flujo `ssm put-parameter` al pipeline |
| GAP-13 | Estado externo (carga real) | Parcial | Alta | Análisis de concurrencia del monolito → reservas Lambda |
| GAP-14 | Límite AST (ya detectado, no corregido) | Sí (codemod) | Media | Transformación automática de código con `ast.NodeTransformer` |

---

## 5. Gaps Prioritarios para la Investigación de Maestría

Considerando el criterio de **impacto en la automatización vs viabilidad de investigación en un trabajo de grado**, los gaps más pertinentes son:

### Prioridad Alta — Mayor impacto, abordable en maestría

**GAP-02 / GAP-09: Generación automática de handlers Lambda**
El pipeline genera todo el andamiaje (IaC, authorizer, conexión a BD) pero no el código de las funciones. Este es el gap de mayor impacto y el más directamente investigable con LLMs. Una hipótesis de investigación: *"Un LLM con acceso al manifiesto de migración, al código Flask del endpoint y a las plantillas de los modelos adaptados puede generar un handler Lambda funcionalmente equivalente con una tasa de corrección > X % para endpoints de complejidad `low` y `medium`."*

**GAP-04 / GAP-14: Codemods automáticos para anti-patrones**
Los anti-patrones `AP-strftime-sqlite` y `AP-order-num-ts` fueron detectados y se conoce su corrección, pero el pipeline no aplica el cambio en el código. Un codemod basado en `ast.NodeTransformer` podría aplicarlo automáticamente con alta confianza. Esta es una investigación acotada y medible.

### Prioridad Media — Valiosos, mayor complejidad

**GAP-05 / GAP-08 / GAP-12: Gaps de completitud de IaC**
Tres gaps donde la automatización está a un paso de ser completa: falta generar el script de empaquetado de Lambda Layers, agregar CORS al API principal, y agregar rotación de secretos. Estos son demostrables como mejoras incrementales al pipeline actual.

**GAP-10: Detección dinámica de anti-patrones**
El análisis estático tiene limitaciones documentadas (L1: bucle materializado no detectado). Instrumentar el monolito con un profiler liviano para validar los hallazgos del AST es una investigación metodológica con valor para el campo.

### Prioridad Baja — Alta complejidad, fuera del alcance de maestría

**GAP-06, GAP-11, GAP-13:** Requieren datos de producción, decisiones organizacionales complejas o investigación de infraestructura avanzada. Son más adecuados para investigación doctoral o proyectos industriales.

---

## 6. Propuesta de Métricas para Medir el Cierre de los Gaps

| Métrica | Gap que mide | Objetivo |
|---------|-------------|---------|
| Tasa de handlers generables sin modificación manual | GAP-02, GAP-09 | > 70 % para complejidad `low`; > 40 % para `medium` |
| Tasa de detección de anti-patrones (AST vs dinámico) | GAP-01, GAP-10 | Δ detección > 15 % con análisis dinámico |
| Cobertura de CORS en plantillas generadas | GAP-08 | 100 % de endpoints con `auth_required=false` |
| Scripts de empaquetado Lambda Layer generados | GAP-05 | 1 script por Layer definida en el manifiesto |
| Codemods aplicados correctamente sobre anti-patrones | GAP-04, GAP-14 | > 95 % en un corpus de 10 monolitos sintéticos |
| Tiempo total de conversión (humano + IA) vs conversión manual | Global | Reducción > 50 % del tiempo del desarrollador |

---

*Este gap analysis es un artefacto de investigación del Trabajo de Grado de Maestría en Ingeniería de Software — Pontificia Universidad Javeriana Cali.*  
*Generado sobre la base de la ejecución real del pipeline de Skills 01–05 sobre el Monolito_Referencia (Taller Automotriz).*
