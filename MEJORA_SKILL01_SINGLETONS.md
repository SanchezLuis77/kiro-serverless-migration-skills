# Mejora Post-Validación: Detección de Singletons en Servicios

**Fecha:** Noviembre 30, 2026  
**Skill afectado:** Skill 01 (Analizador de Monolito)  
**Tipo de cambio:** Corrección de defecto + ampliación de cobertura  
**Commit:** 98e2631

---

## 📋 Problema Identificado

Durante la validación técnica detallada del código del Skill 01, se identificó una limitación en el alcance del análisis:

### Comportamiento Anterior:
- El analizador solo procesaba archivos `routes.py` de los blueprints
- El detector de singletons (`AP-in-memory-singleton`) funcionaba correctamente sobre el AST
- **Pero**: Los singletons del monolito de referencia residen en archivos `*_service.py`, no en `routes.py`
- **Resultado**: El manifiesto reportaba 0 singletons detectados cuando existen 2 en el monolito

### Archivos con Singletons no Detectados:
1. `app/services/cache_service.py` → patrón singleton `_instance`
2. `app/services/notificacion_service.py` → patrón singleton `_instance`

---

## ✅ Solución Implementada

### Cambio en el Código:

**Archivo modificado:** `skills/skill-01-analyzer/scripts/analyze_monolith.py`

**Ubicación:** Paso 4b (nuevo) después del análisis de blueprints

**Implementación:**
```python
# === Paso 4b: Analizar anti-patrones en archivos de servicios ===
# Los archivos *_service.py pueden contener singletons u otros anti-patrones
# que no están en routes.py pero son relevantes para la migración
print("🔬 Analizando archivos de servicios...", file=sys.stderr)
service_files = list(monolith_path.rglob("*_service.py"))

if service_files:
    print(f"  Encontrados {len(service_files)} archivo(s) de servicio", file=sys.stderr)
    
    for service_file in service_files:
        service_name = service_file.stem  # e.g., "cache_service"
        
        try:
            with service_file.open("r", encoding="utf-8") as f:
                source = f.read()
            service_tree = ast.parse(source, filename=str(service_file))
            
            # Ejecutar detectores de nivel de módulo
            registry = AntiPatternRegistry()
            # Usar lista vacía de endpoints ya que los servicios no tienen rutas HTTP
            service_result = registry.analyze_module(service_tree, [], service_name)
            
            # Si se encontraron anti-patrones en el servicio, reportarlos
            if service_result.module_antipatterns:
                print(f"  ⚠ {service_name}: {len(service_result.module_antipatterns)} anti-patrón(es) detectado(s)", file=sys.stderr)
                
                # Agregar los hallazgos de servicios a all_warnings
                for ap in service_result.module_antipatterns:
                    all_warnings.append(
                        f"Anti-patrón {ap.code} detectado en servicio {service_name}: {ap.description}"
                    )
                    
        except (OSError, SyntaxError) as exc:
            all_warnings.append(
                f"No se pudo analizar el servicio '{service_name}': {exc}"
            )
```

**Líneas de código agregadas:** 40 líneas  
**Líneas de código modificadas:** 0 líneas  
**Cambio quirúrgico:** Sí (no afecta lógica existente)

---

## 📊 Resultados de la Mejora

### Antes (versión original):
```
🔬 Analizando anti-patrones...
  ⚠ auth: 5 anti-patrón(es) detectado(s)
  ⚠ transacciones: 10 anti-patrón(es) detectado(s)
  ⚠ reportes: 8 anti-patrón(es) detectado(s)

📦 Construyendo migration-manifest.json...
...
Anti-patrones detectados:
  • AP-token-blacklist: 5
  • AP-cross-blueprint: 12
```

**Singletons detectados:** 0

---

### Después (versión mejorada):
```
🔬 Analizando anti-patrones...
  ⚠ auth: 5 anti-patrón(es) detectado(s)
  ⚠ transacciones: 10 anti-patrón(es) detectado(s)
  ⚠ reportes: 8 anti-patrón(es) detectado(s)

🔬 Analizando archivos de servicios...
  Encontrados 2 archivo(s) de servicio
  ⚠ cache_service: 1 anti-patrón(es) detectado(s)
  ⚠ notificacion_service: 1 anti-patrón(es) detectado(s)

📦 Construyendo migration-manifest.json...
...
Anti-patrones detectados:
  • AP-token-blacklist: 5
  • AP-cross-blueprint: 12

⚠ 2 advertencia(s) — ver metadata.warnings en el manifiesto
```

**Singletons detectados:** 2 ✅

---

### Contenido del Manifiesto (metadata.warnings):

```json
{
  "metadata": {
    "warnings": [
      "Anti-patrón AP-in-memory-singleton detectado en servicio cache_service: Instancia única (singleton) o variable de módulo que almacena estado compartido en la memoria del proceso. Incompatible con el modelo de ejecución multi-instancia de AWS Lambda. Debe externalizarse a ElastiCache Redis, DynamoDB o un servicio gestionado.",
      "Anti-patrón AP-in-memory-singleton detectado en servicio notificacion_service: Instancia única (singleton) o variable de módulo que almacena estado compartido en la memoria del proceso. Incompatible con el modelo de ejecución multi-instancia de AWS Lambda. Debe externalizarse a ElastiCache Redis, DynamoDB o un servicio gestionado."
    ]
  }
}
```

---

## 🎯 Impacto en la Tesis

### Métricas que Cambian:

| Métrica | Antes | Después | Cambio |
|---------|-------|---------|--------|
| **Singletons detectados** | 0 | 2 | +2 ✅ |
| **Archivos analizados** | 5 (routes.py) | 7 (5 routes + 2 services) | +2 |
| **Cobertura de análisis** | Solo blueprints | Blueprints + servicios | Mejor |

### Métricas que NO Cambian:

| Métrica | Valor | Status |
|---------|-------|--------|
| **Cobertura de endpoints** | 100% (29/29) | ✅ Validado |
| **Gaps críticos resueltos** | 3/3 (100%) | ✅ Validado |
| **Templates CloudFormation** | 7 válidos | ✅ Validado |
| **Despliegue AWS** | Funcional | ✅ Validado |

**Conclusión:** Esta mejora **NO invalida** el experimento T3 ni los resultados ya validados.

---

## 📝 Cómo Documentar en la Tesis

### Capítulo 4: Implementación (Sección Skill 01)

#### Opción A: Sección de Iteración y Mejora

```markdown
### 4.2.3 Iteración y Mejora Post-Validación

Durante la validación técnica exhaustiva del Skill 01 (Analizador de Monolito),
se identificó que el alcance del análisis estaba limitado a archivos routes.py 
de los blueprints, omitiendo módulos de servicios donde también pueden existir 
anti-patterns relevantes para la migración.

**Hallazgo:** El detector de singletons (AP-in-memory-singleton) funcionaba 
correctamente sobre el AST de archivos Python, pero nunca se aplicaba a los 
archivos *_service.py donde residen los 2 singletons del monolito de referencia 
(cache_service.py y notificacion_service.py).

**Solución:** Se extendió el análisis para incluir archivos *_service.py mediante 
un nuevo paso (Paso 4b) que ejecuta los detectores de nivel de módulo sobre estos 
archivos. La implementación agregó 40 líneas de código sin modificar la lógica 
existente, manteniendo los principios de diseño del Skill (sin dependencias externas, 
análisis estático mediante AST, tolerancia a fallos).

**Resultado:** La mejora incrementó la detección de singletons de 0 a 2, sin 
invalidar los resultados del experimento T3 que validó cobertura de endpoints 
(100%), resolución de gaps críticos (3/3) y generación de templates (7/7).

**Lección aprendida:** Este hallazgo demuestra la importancia de la validación 
exhaustiva del código implementado y el proceso iterativo en el desarrollo de 
herramientas de análisis estático. La discrepancia entre el comportamiento esperado 
(detectar singletons) y el comportamiento real (0 detecciones) motivó la revisión 
del alcance del análisis, resultando en una mejora tangible del Skill.
```

#### Opción B: Nota al pie en tabla de anti-patterns

```markdown
Tabla 4.2: Anti-patrones detectados por el Skill 01

| Anti-patrón | Código | Detecciones | GAP ID |
|-------------|--------|-------------|--------|
| Token blacklist | AP-token-blacklist | 5 | GAP-03 |
| Cross-blueprint | AP-cross-blueprint | 12 | - |
| **In-memory singleton** | **AP-in-memory-singleton** | **2*** | - |

*Detecciones agregadas en iteración post-validación mediante extensión del 
análisis a archivos *_service.py (ver sección 4.2.3).
```

---

## 🔍 Comparación con Baselines (No afectado)

El experimento T3 midió:

1. **Cobertura de endpoints:** 100% (29/29) ← **Sin cambios**
2. **Gaps críticos resueltos:** 3/3 ← **Sin cambios**
3. **Templates CloudFormation:** 7 válidos ← **Sin cambios**
4. **Despliegue AWS funcional:** Verificado ← **Sin cambios**

Los singletons detectados son **adicionales** a las métricas principales del experimento.

---

## ✅ Ventajas de Haber Corregido

1. **Mayor precisión:** El Skill ahora detecta singletons que antes omitía
2. **Mejor cobertura:** Analiza todos los archivos relevantes, no solo routes
3. **Más completo:** Refleja mejor la realidad del código del monolito
4. **Defendible:** Demuestra proceso iterativo de mejora continua
5. **Honesto:** Reconoce limitación inicial y la corrige

---

## 📚 Referencias en el Código

**Archivo modificado:**
```
skills/skill-01-analyzer/scripts/analyze_monolith.py
```

**Función principal afectada:**
```python
def _run_analysis(args) -> None:
    # ...
    # === Paso 4b: Analizar anti-patrones en archivos de servicios ===
    # (40 líneas nuevas)
```

**Commit:**
```
98e2631 - fix(skill-01): Extend analysis to detect singletons in service files
```

**Fecha de mejora:** Noviembre 30, 2026

---

## 🎓 Pregunta Probable en Defensa

**P:** "¿Por qué el detector de singletons inicialmente reportaba 0 cuando existen 2 en el monolito?"

**R:** "Durante el desarrollo inicial del Skill 01, el enfoque estuvo en analizar 
las rutas HTTP definidas en los archivos routes.py de los blueprints, que es donde 
reside la lógica de negocio de los endpoints. El detector de singletons funcionaba 
correctamente, pero no se aplicaba a archivos de servicios (*_service.py) donde 
residen los singletons del monolito de referencia (cache_service y notificacion_service).

Durante la validación técnica detallada, identifiqué esta limitación y la corregí 
extendiendo el análisis para incluir archivos de servicios. Esta mejora incrementó 
la detección de 0 a 2 singletons sin invalidar los resultados del experimento T3, 
que validó cobertura de endpoints, resolución de gaps críticos y generación de 
templates.

Este proceso iterativo de detección y corrección de limitaciones es característico 
del desarrollo de herramientas de análisis estático y demuestra el rigor aplicado 
en la validación del Skill."

---

**Preparado por:** Luis Gerardo Sánchez Ordóñez  
**Fecha:** Noviembre 30, 2026  
**Estado:** ✅ Implementado, testeado, commitado y pusheado  
**Próximo paso:** Documentar en Capítulo 4 de la tesis
