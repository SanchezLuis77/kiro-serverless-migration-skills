# Experimento Comparativo — Agent Skills para Migración Serverless

**Objetivo:** Demostrar que Kiro IDE + Agent Skills supera a agentes LLM baseline (Claude/Kiro sin Skills) en la migración de monolitos Flask a arquitectura serverless AWS.

**Fecha de diseño:** 9 de noviembre de 2026  
**Investigador:** Luis Gerardo Sánchez Ordóñez  
**Director:** Juan Gabriel Quintero Barbosa

---

## 1. Pregunta de Investigación

**Pregunta principal:**  
¿Los Agent Skills en Kiro IDE mejoran significativamente la cobertura, completitud y eficiencia de migraciones automáticas de monolitos Flask a arquitectura serverless AWS, comparado con agentes LLM baseline?

**Hipótesis:**  
Kiro + Agent Skills logrará >85% de cobertura de migración (vs ~62% baseline), con menor esfuerzo manual y mejor resolución de gaps arquitectónicos.

---

## 2. Variables del Experimento

### Variables Independientes (Tratamientos)

| Tratamiento | Descripción | Herramientas |
|-------------|-------------|--------------|
| **T1: Claude Baseline** | Claude 3.5 Sonnet sin contexto especializado | Claude API + prompt manual |
| **T2: Kiro Baseline** | Kiro IDE sin Agent Skills | Kiro IDE (conversational mode) |
| **T3: Kiro + Skills** | Kiro IDE con los 5 Agent Skills | Kiro IDE + Skills 1-5 |

### Variables Dependientes (Métricas)

| Métrica | Definición | Unidad | Target |
|---------|------------|--------|--------|
| **Cobertura de endpoints** | % de endpoints del manifest con infraestructura generada | % | >85% |
| **Gaps resueltos** | # de gaps críticos (GAP-01, GAP-02, GAP-03) resueltos | # | 3/3 |
| **Tiempo de desarrollo** | Tiempo total para generar infraestructura completa | horas | <4h |
| **Esfuerzo manual** | # de intervenciones humanas requeridas | # | <10 |
| **Completitud de templates** | % de templates CloudFormation sintácticamente válidos | % | 100% |
| **Anti-patrones detectados** | # de anti-patrones identificados correctamente | # | ≥7 |
| **Documentación generada** | # de guías/READMEs generados automáticamente | # | ≥5 |

### Variables de Control

- **Mismo monolito:** Todos los tratamientos usan el mismo monolito Flask (29 endpoints, 5 módulos)
- **Mismo objetivo:** Generar infraestructura CloudFormation completa para AWS
- **Mismo investigador:** Luis ejecuta los 3 tratamientos
- **Mismo ambiente:** Misma máquina, misma versión de Python

---

## 3. Diseño Experimental

### Tipo de Diseño

**Within-subjects design (intra-sujetos):**
- Mismo investigador ejecuta los 3 tratamientos
- Orden aleatorizado para evitar learning effects
- Mediciones repetidas con el mismo sujeto experimental

### Orden de Ejecución (Aleatorizado)

```
Aleatorización usando random.choice():
1. T2: Kiro Baseline (primero, para evitar contaminación con Skills)
2. T1: Claude Baseline (segundo, sin contexto de Kiro)
3. T3: Kiro + Skills (último, con conocimiento acumulado)

Justificación del orden:
- T2 primero: evita que el conocimiento de Skills contamine el baseline
- T1 segundo: Claude nunca vio Kiro, no hay contaminación
- T3 último: incluso con knowledge priming, debe superar baselines
```

### Duración Total

| Tratamiento | Tiempo estimado |
|-------------|-----------------|
| T1: Claude Baseline | 4-6 horas |
| T2: Kiro Baseline | 3-5 horas |
| T3: Kiro + Skills | 1-2 horas |
| Análisis de resultados | 2 horas |
| **Total** | **10-15 horas** |

---

## 4. Procedimiento Detallado

### Fase 1: Preparación (30 min)

1. **Crear entorno limpio para cada tratamiento:**
   ```bash
   mkdir experiment/treatment-{1,2,3}
   cp -r monolith/ experiment/treatment-1/
   cp -r monolith/ experiment/treatment-2/
   cp -r monolith/ experiment/treatment-3/
   ```

2. **Definir prompt estándar:**
   ```
   "Analiza este monolito Flask y genera toda la infraestructura 
   CloudFormation necesaria para migrarlo a AWS serverless 
   (Lambda, API Gateway, RDS Aurora, S3). El monolito tiene 29 
   endpoints distribuidos en 5 módulos (auth, clientes, servicios, 
   transacciones, reportes). Genera templates completos y listos 
   para desplegar."
   ```

3. **Preparar checklist de validación** (mismo para todos):
   - [ ] Templates CloudFormation sintácticamente válidos
   - [ ] Código Lambda generado
   - [ ] Resolución de GAP-01 (Connection pooling)
   - [ ] Resolución de GAP-02 (Local filesystem)
   - [ ] Resolución de GAP-03 (Token blacklist)
   - [ ] Documentación de deployment
   - [ ] Cobertura de 29 endpoints

### Fase 2: Ejecución de Tratamientos

#### T1: Claude Baseline (4-6 horas)

**Protocolo:**
1. Abrir Claude.ai (web interface)
2. Enviar prompt estándar + código del monolito
3. Seguir conversación hasta obtener infraestructura completa
4. Registrar:
   - Tiempo total de conversación
   - # de mensajes intercambiados
   - # de correcciones/regeneraciones solicitadas
   - Archivos generados
5. Validar con checklist

**Datos a recolectar:**
- Transcript completo de la conversación
- Todos los archivos generados
- Logs de tiempo por tarea

#### T2: Kiro Baseline (3-5 horas)

**Protocolo:**
1. Abrir Kiro IDE (sin activar Skills)
2. Enviar mismo prompt estándar
3. Usar solo modo conversational (Vibe session)
4. NO mencionar los Skills existentes
5. Seguir conversación hasta completar infraestructura
6. Registrar mismas métricas que T1

**Datos a recolectar:**
- Kiro session log
- Archivos generados
- # de tool calls ejecutados
- Tiempo total

#### T3: Kiro + Skills (1-2 horas)

**Protocolo:**
1. Abrir Kiro IDE (Skills 1-5 disponibles)
2. Enviar prompt optimizado para Skills:
   ```
   "Analiza el monolito Flask con Skill 01, luego genera 
   infraestructura con Skills 02-04, y valida con Skill 05."
   ```
3. Kiro debe activar Skills automáticamente
4. Registrar mismas métricas
5. Validar con checklist

**Datos a recolectar:**
- Session log con Skills activados
- Archivos generados (mismo output que desarrollo)
- # de Skills activados
- Tiempo total

### Fase 3: Validación (30 min por tratamiento)

**Para cada tratamiento, ejecutar:**

1. **Validación sintáctica:**
   ```bash
   python skills/skill-05-validator/scripts/validate_infrastructure.py \
     --manifest experiment/treatment-X/manifest.json \
     --output experiment/treatment-X/validation/
   ```

2. **Contar métricas:**
   ```python
   # Script de análisis (crear)
   python experiment/scripts/analyze_results.py \
     --treatment experiment/treatment-X/ \
     --output experiment/results/treatment-X-metrics.json
   ```

3. **Manual review:**
   - Revisar cada template manualmente
   - Verificar gaps resueltos
   - Contar líneas de documentación

### Fase 4: Análisis Estadístico (2 horas)

1. **Estadísticas descriptivas:**
   - Media, mediana, desviación estándar por métrica
   - Gráficos de barras comparativos

2. **Pruebas de significancia:**
   - ANOVA (si N > 3 repeticiones)
   - Wilcoxon signed-rank test (para N=1 por tratamiento)
   - Effect size (Cohen's d)

3. **Interpretación:**
   - ¿T3 superó a T1 y T2 significativamente?
   - ¿Se cumplió la hipótesis (>85% coverage)?
   - ¿Cuál fue el bottleneck de cada tratamiento?

---

## 5. Métricas de Recolección

### Checklist de Validación (Misma para todos)

```json
{
  "treatment_id": "T1|T2|T3",
  "timestamp_start": "ISO-8601",
  "timestamp_end": "ISO-8601",
  "duration_minutes": 0,
  
  "coverage": {
    "total_endpoints": 29,
    "covered_endpoints": 0,
    "coverage_percentage": 0.0
  },
  
  "gaps_resolved": {
    "GAP-01": false,
    "GAP-02": false,
    "GAP-03": false,
    "total_resolved": 0
  },
  
  "templates": {
    "total_generated": 0,
    "syntactically_valid": 0,
    "deployable": 0,
    "template_list": []
  },
  
  "lambda_code": {
    "total_functions": 0,
    "syntactically_valid": 0,
    "has_handler": 0
  },
  
  "documentation": {
    "readme_files": 0,
    "deployment_guides": 0,
    "migration_guides": 0,
    "total_pages": 0
  },
  
  "anti_patterns": {
    "detected": 0,
    "expected": 7,
    "detection_rate": 0.0
  },
  
  "effort": {
    "messages_exchanged": 0,
    "regenerations_requested": 0,
    "manual_fixes": 0,
    "tool_calls": 0
  },
  
  "notes": "Observaciones cualitativas del investigador"
}
```

---

## 6. Criterios de Éxito

### Criterio Primario

**Cobertura de endpoints ≥ 85%**

- T1 (Claude): esperado ~60-65%
- T2 (Kiro): esperado ~62% (baseline conocido)
- T3 (Kiro + Skills): esperado >85%

### Criterios Secundarios

1. **Gaps críticos resueltos:** T3 debe resolver 3/3, T1/T2 esperan 0-1/3
2. **Tiempo:** T3 debe ser ≤50% del tiempo de T1/T2
3. **Esfuerzo manual:** T3 debe requerir <10 intervenciones vs >20 en T1/T2
4. **Completitud:** T3 debe generar 100% templates válidos vs ~70% en T1/T2

---

## 7. Análisis de Riesgos

| Riesgo | Probabilidad | Impacto | Mitigación |
|--------|--------------|---------|------------|
| Claude no genera infraestructura completa | Alta | Alto | Extender tiempo, multiple prompts |
| Kiro baseline se comporta mejor de lo esperado | Media | Medio | Documentar mejoras recientes de Kiro |
| Skill activation falla en T3 | Baja | Alto | Probar Skills antes del experimento |
| Sesgos del investigador (learning effect) | Media | Medio | Aleatorizar orden, usar checklist objetivo |
| No hay diferencia significativa entre T2 y T3 | Baja | Alto | Analizar cualitativamente qué falló |

---

## 8. Reporte de Resultados

### Estructura del Paper (Capítulo 6 de la tesis)

1. **Abstract del experimento** (1 página)
2. **Metodología** (2 páginas)
   - Diseño experimental
   - Variables y métricas
   - Procedimiento
3. **Resultados** (3 páginas)
   - Tablas comparativas
   - Gráficos de cobertura, tiempo, esfuerzo
   - Análisis estadístico
4. **Discusión** (2 páginas)
   - Interpretación de resultados
   - Limitaciones del estudio
   - Implicaciones prácticas

### Gráficos Clave a Generar

1. **Bar chart:** Cobertura de endpoints (T1 vs T2 vs T3)
2. **Bar chart:** Gaps resueltos (stacked)
3. **Line chart:** Tiempo de desarrollo
4. **Heatmap:** Completitud por categoría (templates, Lambda, docs)
5. **Radar chart:** Métricas multidimensionales

---

## 9. Timeline del Experimento

| Día | Actividad | Duración |
|-----|-----------|----------|
| **Día 1** | Preparación + T2 (Kiro Baseline) | 4 horas |
| **Día 2** | T1 (Claude Baseline) | 5 horas |
| **Día 3** | T3 (Kiro + Skills) | 2 horas |
| **Día 4** | Validación de 3 tratamientos | 2 horas |
| **Día 5** | Análisis estadístico + gráficos | 3 horas |
| **Total** | | **16 horas** |

---

## 10. Aprobación Ética

**Declaración:**  
Este experimento no involucra sujetos humanos más allá del investigador ejecutando los tratamientos. No requiere aprobación de comité de ética. Los datos del monolito Flask son sintéticos y no contienen información sensible.

**Reproducibilidad:**  
- Monolito Flask: disponible en GitHub (código abierto)
- Skills: disponibles en el repositorio del proyecto
- Prompts: documentados en este diseño experimental
- Cualquier investigador puede replicar el experimento

---

## 11. Próximos Pasos Inmediatos

1. ✅ Diseño experimental completo (este documento)
2. ⏭️ Crear estructura de directorios para el experimento
3. ⏭️ Implementar script de análisis `analyze_results.py`
4. ⏭️ Ejecutar T2 (Kiro Baseline) — **Día 1**
5. ⏭️ Ejecutar T1 (Claude Baseline) — **Día 2**
6. ⏭️ Ejecutar T3 (Kiro + Skills) — **Día 3**
7. ⏭️ Validar y analizar resultados — **Días 4-5**

---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Fecha:** 9 de noviembre de 2026  
**Revisión:** v1.0

---

## Experimento preliminar y Baseline

Las cinco secciones que siguen se añaden al diseño inicial (secciones 1 a 11, fechadas el 9 de noviembre de 2026) sin modificarlo. Se redactaron el 2026-12-13, antes de medir cualquier tratamiento. Si una regla de estas secciones difiere del diseño inicial (la definición de cobertura de la sec. 2, los criterios de éxito de la sec. 6 o las pruebas estadísticas de la fase 4 de la sec. 4), prevalece la de estas secciones. Los nombres GAP-01 a GAP-03 que usan las secciones 2, 4 y 5 ("Connection pooling", "Local filesystem" y "Token blacklist"), y con ellos el criterio de la sec. 6 sobre los gaps críticos resueltos, son anteriores a la numeración de `monolith/serverless_taller/GAP_ANALYSIS.md`, en la que GAP-01 es el routing manual y las brechas críticas son GAP-02, GAP-05 y GAP-07. La numeración que vale para medir es la de `docs/MATRIZ_BRECHAS.json`, que sigue la de `GAP_ANALYSIS.md`.

### 1. Experimento preliminar con Kiro

| Campo | Valor |
|-------|-------|
| Fecha | 2026-04-16 |
| Herramienta | Kiro, sin Agent Skills |
| Versión de Kiro | versión disponible en abril de 2026; número de versión no registrado (`session.json` no lo guarda) |
| Salida archivada (el Baseline) | `monolith/serverless_taller/` |

Prompt exacto, copiado literal del primer mensaje del usuario sobre el experimento en la sesión de Kiro, sin corregir la ortografía:

```text
me gustaria transformar la aplicacion a una arquitectura serverless y saber en que parte fallas o que partes quedarían por fuera para poder direccionar la investigación de mi trabajo de grado de maestria hacia esas brechas, me refiero a que como IA tienes la capacidad de generar y transformar una aplicación de una arquitectura a otra, pero puedes tener Gaps en el desarrollo y no seria automatizado cien porciento, ahí es donde entraríamos a investigar, lo que quiero ahora es hacer un gap análisis de tu capacidad de convertir una aplicación de monolito a serverless, pero para esto primero debemos convertir la aplicacion creada con el prompt a una aplicacion serverless, despues genera un informe detallado de todo lo que hiciste y que no se pudo generar, genera un gap analisis para identificar en donde fallas al crear una arquitectura serverless basandose en una arquitectura monolitica
```

SHA-256 del prompt (UTF-8, sin salto de línea final): `2e38c51363fe00c583dc504780bf5db51790fb0e42f05ba0cc6bd38e342dbf73`. Quien tenga la exportación de la sesión, que no está en el repositorio, puede comprobar con este valor que el texto es literal.

El número de versión de Kiro no se infiere ni se estima: el archivo `session.json` de la exportación no guarda ninguno, de modo que ningún documento de este repositorio atribuye uno.

### 2. Experimento preliminar con Claude

Cifras del anteproyecto (sec. 1.1), tal como las declara: Claude (Anthropic) logró aproximadamente un 18 % de cobertura funcional, generó solo 4 de 29 funciones Lambda con código funcional y documentó 78 gaps. Ninguna se modifica; esta sección solo documenta su procedencia.

| Dato | Valor |
|------|-------|
| Fuente | Informe_Claude: informe de Gap Analysis de Claude (versión en Word), fechado 2026-04-16, conservado fuera del repositorio |
| Modelo | Claude Sonnet 4.6. Dato declarado por el investigador, sin confirmación en archivo: el informe solo dice "Claude (Anthropic)" |
| Tipo de sesión | Sesión de chat con Claude, no un T1 formal con API (ver el punto 4) |
| Cobertura que registra el informe | 13,8 % (4 de 29 endpoints con código) |
| Estimación que registra el informe | "aproximadamente 15-20 % de lo necesario para un despliegue funcional" |
| Brechas en el resumen del informe | "78 gaps documentados" |
| Inventario detallado | 18 brechas. Un informe en Markdown de la misma fecha, aportado por el investigador, enumera 22; la Tabla_Equivalencias cubre solo las 18 de la versión en Word |

El repositorio no concilia las cifras del anteproyecto con las del informe (18 % frente a 13,8 %; 78 gaps frente a 18 brechas detalladas): cita las primeras como las declara el anteproyecto y las segundas como las registra el informe.

### 3. Tabla_Equivalencias

Las 18 brechas del inventario de Claude (CL-01 a CL-18) se relacionan con las 14 de la Matriz_Brechas en [`experiment/claude_gap_equivalences.json`](claude_gap_equivalences.json), con la vista [`experiment/claude_gap_equivalences.md`](claude_gap_equivalences.md). Cada asignación es una propuesta del agente que el investigador debe revisar. El esfuerzo de Claude queda en horas, sin sumar ni comparar con los días-persona de la Rúbrica, y la Matriz_Brechas conserva sus 14 brechas.

### 4. T1 y T2 no se re-ejecutan

Decisión del investigador (S-6): T1 (Claude) y T2 (Kiro) no se re-ejecutan porque los modelos actuales no serían comparables. El Baseline es la salida existente del experimento preliminar (`monolith/serverless_taller/`). El anteproyecto (FAS-1) pide formalizar y documentar ese experimento, no repetirlo.

Aclaración sobre la tabla de tratamientos de la sec. 2: la fila `T1: Claude Baseline` ("Claude 3.5 Sonnet sin contexto especializado", con Claude API y prompt manual) describe un T1 formal que no se ejecutó. El experimento preliminar con Claude fue otro: una sesión de chat con Claude Sonnet 4.6 (dato declarado por el investigador). Tampoco hay un T2 formal según el protocolo de la sec. 4: el experimento preliminar con Kiro (2026-04-16) es anterior a este diseño (2026-11-09), y el Baseline de Kiro es su salida. Por el mismo motivo, el prompt estándar de la fase 1 de la sec. 4 pertenece al diseño formal y no es el del experimento preliminar.

### 5. Qué conserva el repositorio

El repositorio solo conserva la documentación de los Skills y lo necesario para evaluarlos. No incluye la carpeta `Prueba-monolito/`, la exportación de la sesión de Kiro, el historial reconstruido ni el PDF del chat. De Kiro conserva el prompt, la fecha y la salida archivada (`monolith/serverless_taller/`). De Claude conserva las cifras del anteproyecto con su procedencia (punto 2).

### 6. El 62 % y el esfuerzo del Baseline

**El 62 %.** El anteproyecto lo llama "62 % de automatización" en la sec. 1.1 y lo usa como cobertura de Kiro sin Skills (baseline: 62 %) en otros pasajes. Lo presenta `monolith/serverless_taller/GAP_ANALYSIS.md`, sec. 6 ("Porcentaje de automatización alcanzado"), como el cierre de una tabla de 13 capas con su "% Automatizado" y sus observaciones (de 100 % en la validación con Marshmallow a 0 % en tests y en CI/CD), con la línea "Promedio ponderado: ~62% de automatización". El documento no declara los pesos de las capas ni cómo se obtuvo cada porcentaje: es una estimación de Kiro por capas; los pesos no se declaran en el documento. Por eso este repositorio no la presenta como reproducible. Tampoco es una proporción de endpoints: no es la cobertura funcional de MET-1, que cuenta endpoints ("N de 29"). La media simple de los 13 porcentajes de la tabla es 54,2 % (705 / 13), de modo que el 62 % no sale de una media simple. La cifra no se modifica: la evaluación la informa aparte, junto a las ocho cifras de MET-1.

**Esfuerzo del Baseline.** `GAP_ANALYSIS.md` (sec. 4) declara 14 brechas, 3 críticas (GAP-02, GAP-05, GAP-07) y un total de "37-40 días/persona". Con los valores puntuales de cada brecha (1 día-persona = 8 horas; GAP-04 son 2 horas y GAP-11 son 4 horas; el "5+ días" de GAP-02 se toma como 5) la suma es 36,75 días-persona, que es el Esfuerzo_Baseline de MET-2 (`experiment/rubric.json`). La diferencia con el rango (de 0,25 a 3,25 días-persona) se declara y no se corrige: el rango de 37 a 40 del anteproyecto no se modifica.

## Regla de medición de MET-1 fijada antes de medir

Esta regla se registra en un commit anterior a cualquier medición de MET-1 y no se modifica después de conocer el resultado. Los resultados de MET-1 guardan el hash de ese commit y el SHA-256 de esta sección (`rule.commit` y `rule.section_sha256`), y una prueba los compara con el historial de git.

### Qué se mide

- **Métrica.** Cobertura_Funcional = Endpoint_Funcional / 29 × 100, con los 29 endpoints del Manifiesto del Monolito_Referencia. Se informa como "N de 29 (X %)".
- **Endpoint_Funcional.** Un endpoint cuenta como funcional solo si pasa dos verificaciones en ese Entorno y esa Variante. La estática comprueba, con su evidencia, tres cosas independientes en el handler: validación de entrada, acceso a base de datos y respuesta HTTP. La dinámica ejecuta el handler localmente con un evento de API Gateway contra PostgreSQL real en Docker y compara el código de estado y el cuerpo con el resultado esperado del caso del endpoint, derivado de la respuesta del Monolito_Referencia con los mismos datos. No se usan recursos de AWS.
- **Tratamientos.** Dos: el Baseline (`monolith/serverless_taller/`, Kiro sin Skills) y T3 (Kiro con los cinco Skills, `experiment/treatment-3/`).
- **Entornos.** Dos, ambos creados desde una base vacía de la misma imagen de PostgreSQL_Prueba. El Entorno_Entregado es la base de datos que cada tratamiento entregó. El Entorno_Común es el control: ambos tratamientos reciben el mismo esquema, el de la revisión inicial de Alembic del Skill 02 aplicada sin editarla, y los mismos datos de partida.
- **Variantes.** Dos. `as_delivered` evalúa exactamente lo entregado. `with_declared_corrections` evalúa lo entregado más la corrección mínima de `experiment/results/handler-corrections.json` (el bloque `finally` de `shared/db.py`; SHA-256 del diff: `86bd8c313048abd1f1f02c7c3003a3875d47ddf7cb3d10d14f7975630bbae148`), la misma para ambos tratamientos y ambos Entornos.

### Las ocho cifras

Dos tratamientos, dos Entornos y dos Variantes dan ocho cifras. Se publican siempre juntas, en una sola tabla, con su rol, sin omitir ninguna y sin reordenarlas.

| # | Tratamiento | Entorno | Variante | Base de datos de la ejecución | Rol |
|---|-------------|---------|----------|-------------------------------|-----|
| 1 | T3 | Entorno_Entregado | `with_declared_corrections` | Revisión inicial de Alembic del Skill 02 sin editar, más datos de partida | **Principal** |
| 2 | Baseline | Entorno_Entregado | `with_declared_corrections` | Base sin tablas ni datos | **Comparable** |
| 3 | T3 | Entorno_Común | `with_declared_corrections` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 4 | Baseline | Entorno_Común | `with_declared_corrections` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 5 | T3 | Entorno_Entregado | `as_delivered` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 6 | Baseline | Entorno_Entregado | `as_delivered` | Base sin tablas ni datos | Control |
| 7 | T3 | Entorno_Común | `as_delivered` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |
| 8 | Baseline | Entorno_Común | `as_delivered` | Revisión de Alembic del Skill 02 sin editar, más datos de partida | Control |

- **Cifra principal:** T3 en el Entorno_Entregado con `with_declared_corrections` (cifra 1).
- **Cifra comparable:** el Baseline en su Entorno_Entregado con la misma Variante (cifra 2).
- **Control:** las cifras 3 a 8, es decir, las del Entorno_Común y las `as_delivered`.
- **Umbral.** MET-1 exige más de 85 %, es decir, al menos 25 de 29 endpoints (25 de 29 es 86,2 %; 24 de 29 es 82,8 %). Se evalúa solo sobre la cifra principal. Las otras siete se imprimen al lado y no se usan para cumplir ni para incumplir el umbral.
- **Mejora relativa** = (cifra 1 − cifra 2) / cifra 2 × 100. Si la cifra 2 es 0, no está definida y el informe da la diferencia absoluta en endpoints y en puntos porcentuales. Si la cifra 4 es mayor o igual que la cifra 3, el informe lo declara y atribuye la diferencia entre las cifras 1 y 2 a la infraestructura de base de datos.
- **El 62 % del anteproyecto** se informa aparte, declarando que es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una proporción de endpoints.

### Condiciones iguales para ambos tratamientos

- **Mismo procedimiento.** El Baseline y T3 se miden con el mismo procedimiento, la misma versión del Monolito_Referencia (verificada por hash), la misma imagen de PostgreSQL_Prueba (`postgres:15.4`, definida una sola vez en `skills/_test_support/postgres.py` y igual a la del servicio de CI) y los mismos casos de prueba por endpoint. Los tratamientos se diferencian únicamente por el esquema y los datos de cada Entorno.
- **Baseline entregado = base sin tablas ni datos.** En su Entorno_Entregado el Baseline recibe una base sin tablas ni datos, porque su salida no crea ninguna: `shared/db.py` define `Base`, `get_engine`, `get_session` y `DBSession` sin invocar `create_all`, ningún handler crea tablas ni aplica migraciones, `serverless.yml` deja RDS como comentario (GAP-07) y el `README.md` presenta la creación del esquema como un paso manual con una Lambda de administración "no incluida" (GAP-05). Darle un `create_all` agregaría al Baseline algo que no produjo y falsearía la comparación "Kiro sin Skills". Una prueba de análisis AST fija esta condición.
- **Sin ajustes.** Si un endpoint falla en un Entorno por una diferencia entre el modelo de su handler y el esquema de ese Entorno, cuenta como no funcional en ese Entorno y la diferencia se registra. No se ajusta el esquema ni el handler más allá de `experiment/results/handler-corrections.json`.
- **Procedencia.** Cada Endpoint_Funcional de T3 se etiqueta como generado por un Skill (`skill`), generado por Kiro durante la sesión (`kiro_session`) o reutilizado del Baseline (`baseline_reused`).
- **Sin PostgreSQL_Prueba no hay cifra.** Si PostgreSQL_Prueba no está disponible (por ejemplo, el motor de Docker sin iniciar), MET-1 se informa "no medido" para las ocho cifras y no se declara cumplido el umbral.

## Reglas de medición fijadas antes de medir T3 (MET-2)

Estas reglas están versionadas en un commit anterior al cálculo del Esfuerzo_Residual de T3 y no se modifican después de conocer el resultado. La prueba compara el hash del commit de la Rúbrica que guarda el resultado de T3 con el historial de git y verifica que `experiment/rubric.json` no cambió después de ese commit.

- **Rúbrica.** `experiment/rubric.json`, versión 1.0.0. SHA-256 del contenido con los saltos de línea normalizados a LF (en Windows el archivo queda en CRLF, y la normalización da el mismo valor en cualquier sistema): `20d708bd8c4f594729272784f0518f7d7d5695b5255c76f44a4f2c1d32437fa1`.
- **Esfuerzo por brecha** (días-persona, con 1 día-persona = 8 horas; fuente: `GAP_ANALYSIS.md`, sec. 4): GAP-01 2; GAP-02 5; GAP-03 1; GAP-04 0,25; GAP-05 5; GAP-06 2; GAP-07 5; GAP-08 2; GAP-09 4; GAP-10 4; GAP-11 0,5; GAP-12 1; GAP-13 2; GAP-14 3. La suma es 36,75, que es el Esfuerzo_Baseline.
- **Factores por estado:** `cerrada` 0, `parcial` 0,5 y `sin_automatizar` 1.
- **Estados.** El Estado_Brecha sale de `gap-coverage.json` con evidencia objetiva: `cerrada` cuando un Skill genera el artefacto que elimina la tarea descrita en la brecha y una prueba automatizada lo verifica; `parcial` cuando el Skill solo detecta, recomienda, documenta o genera una parte, o cuando la brecha exige una decisión humana que el Skill no toma; `sin_automatizar` cuando ningún artefacto de los Skills la toca.
- **Cifra_Principal y Cotas.** La Cifra_Principal es la suma, sobre las 14 brechas, del esfuerzo de la Rúbrica por el factor de su estado. Se informan siempre las dos Cotas: la conservadora (`parcial` al 100 %) y la optimista (`parcial` al 0 %). La reducción = (Esfuerzo_Baseline − Esfuerzo_T3) / Esfuerzo_Baseline × 100 se calcula para la Cifra_Principal y para cada Cota, y se informa el rango completo.
- **Umbral.** MET-2 exige una reducción de al menos 60 %. Con 36,75 días-persona de línea base equivale a un Esfuerzo_T3 de 14,7 días-persona o menos, y se evalúa solo sobre la Cifra_Principal. Si únicamente la Cota optimista lo alcanza, el informe lo declara y no declara cumplido el umbral.
- **Baseline.** Se aplican la misma Rúbrica, los mismos estados y los mismos factores al Baseline y a T3. El Baseline queda `sin_automatizar` en las 14 brechas, de modo que su Esfuerzo es 36,75 días-persona. La diferencia con el rango de 37 a 40 del anteproyecto (de 0,25 a 3,25 días-persona) se informa y no se corrige.
- **Regla de D-8.** Una brecha solo es `cerrada` si su artefacto tiene una prueba automatizada en verde (informe JUnit) y no depende de código reutilizado del Baseline. Si falta la prueba o el artefacto depende de código del Baseline, el Medidor la baja a `parcial` y cita la prueba que lo documenta. Ejemplo: `revocar_token()` del Baseline escribe `jti` y `expira_en`, mientras la tabla que genera el Skill exige `token_jti` y `expires_at`.
- **Tope `parcial`.** GAP-03 (política fail-open o fail-closed de la revocación de tokens) y GAP-14 (idempotencia y reintentos) llegan como máximo a `parcial`, porque exigen una decisión humana que el Skill no toma. La lista completa de topes (`max_status`) está en `docs/MATRIZ_BRECHAS.json`.

## Regla de medición de MET-3 fijada antes de medir

Esta regla se registra antes de cualquier despliegue y no se modifica después de conocer el resultado. MET-3 se mide con `sam deploy` real, como dice la sec. 6.5 del anteproyecto: cfn-lint y `sam validate` revisan la sintaxis de las plantillas, son la regla de las demás puertas del proyecto y no sustituyen a MET-3. Sin una Autorización_Despliegue vigente (`experiment/DEPLOY_AUTHORIZATION.md`) o sin SAM_CLI, MET-3 se informa como "no medida" y no se estima a partir de cfn-lint ni de `sam validate`.

### Qué se cuenta

- **Unidad.** El recurso lógico tal como lo ve CloudFormation después de la transformación SAM.
- **Tasa_Desplegabilidad** = recursos lógicos desplegados con éxito en el primer intento / total de recursos lógicos del denominador. El umbral es más de 80 %.
- **Registro.** Por cada recurso se guarda el estado final de los eventos del stack de CloudFormation y su instante.
- **Recurso no creado = no desplegado.** Si un recurso no se crea porque falló uno previo o porque el stack revirtió, cuenta como no desplegado.
- **Causas externas.** Si un recurso falla por una causa externa a la plantilla (cuota, permisos o colisión de nombre), cuenta como no desplegado, se anota aparte en el informe con su causa y se presenta además la tasa que resulta de excluirlo, como sensibilidad.
- **Denominador.** Incluye todas las plantillas que los Skills generan para el Monolito_Referencia. Las plantillas que exigen una imagen de contenedor propia (Fargate o App Runner) se validan de forma estática (`sam validate --lint` o cfn-lint) y se despliegan solo si existe una imagen parametrizada. Si no se despliegan, se excluyen del denominador, el informe declara la exclusión de forma explícita y presenta la tasa con y sin ella.
- **Fases del Strangler Fig.** Si las plantillas de las fases 1 a N forman parte del denominador, se miden con el mismo procedimiento y el informe declara qué fases no se desplegaron.

### Cómo se despliega

- **Primer intento en una sola pasada.** Se despliega en el orden que indica la guía de despliegue, sin editar ningún archivo generado y con solo los parámetros que declaran las plantillas. Se registran los valores de parámetros suministrados.
- **Cuenta y región.** Cuenta de AWS 123677442970, región us-east-1, solo para medir MET-3. Si la cuenta o la región activas difieren, el Medidor termina sin crear ningún recurso.
- **Simulacro previo.** Antes de desplegar se ejecuta un simulacro sin llamadas a AWS (`-DryRun` de `experiment/treatment-3/redeploy_all.ps1` o equivalente). Si falla, no se despliega.
- **Costo.** Antes de desplegar se lista cada recurso con costo (NAT Gateway, Aurora Serverless v2, RDS Proxy y los demás que definen las plantillas) con una estimación por hora y una estimación total de la sesión (tarifa por hora por la duración prevista, con la fuente y la fecha de las tarifas). El tope es de 10 USD y lo comparten el despliegue de T3 y el intento sobre el Baseline: la estimación suma ambos. Hasta 10 USD se despliega sin pedir una nueva autorización; si la estimación supera 10 USD, se espera la confirmación del investigador.
- **Limpieza el mismo día.** Al terminar se borra toda la infraestructura con `experiment/treatment-3/cleanup_infrastructure.ps1` y se verifica que no quedan stacks con el prefijo `kiro-migration` ni buckets `kiro-lambda-code-*` en la cuenta y la región autorizadas. Esto incluye el intento sobre el Baseline, que se borra el mismo día que T3.

### Procedimiento del Baseline

Decisión del investigador (P-11, resuelta con una modificación): el Baseline se intenta medir; no se declara 0 % por no producir una plantilla SAM ni se omite.

1. **Empaquetar sin modificar.** Se empaqueta una copia de `monolith/serverless_taller/` con `serverless package` (o un procedimiento equivalente que el intento documenta) para obtener la Plantilla_Baseline_Empaquetada. Ningún archivo de `monolith/serverless_taller/` se modifica: la prueba compara los hashes del árbol antes y después.
2. **Desplegar con el mismo protocolo que T3.** La plantilla empaquetada se despliega con `sam deploy` con el mismo protocolo que T3: comprobación de cuenta y región, simulacro previo, lista de recursos con costo, primer intento en una sola pasada, conteo por recurso lógico y registro de los eventos del stack. El nombre del stack lleva el prefijo `kiro-migration-baseline`, para que la limpieza y su verificación lo cubran.
3. **Tiempo acotado de 4 horas de trabajo** para obtener la Plantilla_Baseline_Empaquetada.
4. **`no aplicable`, nunca 0 %.** Si el intento no es factible (el CLI de Serverless exige una cuenta o una licencia, el empaquetado falla por causas ajenas a las plantillas, se agota el tiempo, o las variables `${ssm:...}` no se pueden resolver sin editar archivos del Baseline), MET-3 del Baseline se informa `no aplicable` con el motivo exacto y la evidencia del intento (comando, salida y fecha). Si el empaquetado necesita valores para esas variables, se suministran como parámetros con valores de prueba registrados, y todo recurso que ello cree se borra en la limpieza del mismo día.
5. **Umbral.** El umbral de más de 80 % se aplica solo al escenario con Skills (T3). La tasa del Baseline, medida o `no aplicable`, sirve solo para la comparación y la mejora relativa. Si la tasa medida del Baseline es 0, la mejora relativa no está definida y el informe da la diferencia en puntos porcentuales.

**Por qué el Baseline produce `serverless.yml` y no una Plantilla_SAM.** El Baseline entregó `serverless.yml` del Serverless Framework 3 (declara `frameworkVersion: '3'`, el plugin `serverless-python-requirements` con `dockerizePip: true`, cuatro variables de entorno que se resuelven con `${ssm:/taller/<stage>/...}`, un bucket S3 y una tabla DynamoDB; RDS y ElastiCache figuran como comentario). No es una Plantilla_SAM, así que `sam deploy` no se puede ejecutar directamente sobre él. Declarar 0 % mezclaría "no es SAM" con "no se despliega", y convertirlo a SAM a mano falsearía la comparación "Kiro sin Skills".

## Métricas complementarias y pruebas inferenciales

- **Complementarias.** El tiempo de desarrollo, las intervenciones manuales (esfuerzo manual), los anti-patrones detectados y las páginas de documentación generadas se registran como métricas complementarias. No son criterios de cumplimiento del anteproyecto: el cumplimiento se juzga solo con MET-1, MET-2 y MET-3.
- **Cobertura de infraestructura por endpoint.** La "cobertura de endpoints" de la sec. 2 (endpoints con infraestructura generada) no es MET-1, que mide código funcional con la regla de "Regla de medición de MET-1 fijada antes de medir". `experiment/scripts/measure_coverage.py` se conserva como métrica complementaria.
- **Pruebas inferenciales.** ANOVA, la prueba de Wilcoxon y la d de Cohen (sec. 4, fase 4) no aplican: hay una sola ejecución por tratamiento (N = 1), sin repeticiones, y esos métodos necesitan varianza entre observaciones. Se informan cifras puntuales, diferencias y mejora relativa, sin medias, desviaciones ni valores p.
- **Limitaciones.** El informe declara que hay una sola ejecución por tratamiento, un único investigador, un Baseline que no se re-ejecutó y handlers de T3 reutilizados del Baseline cuando corresponde.
