# Sesión 6.1: Skill 01 en Kiro IDE

Registro de la sesión de prueba del Skill 01 (FAS-3, R25.4). La ejecutó el usuario en un equipo distinto al de desarrollo, sin los Skills ni el repositorio. Este archivo conserva lo que mostró Kiro. Las rutas locales del equipo se sustituyeron por `<proyecto>` (carpeta del proyecto de la sesión) y `~` (carpeta del usuario), y el eco repetido del terminal se omitió donde se indica.

## Datos de la sesión

| Campo | Valor |
|-------|-------|
| Fecha | 2026-12-21 |
| Prompt | `Analiza el monolito Flask de monolith/ con el Skill 01` |
| Activación | automática: Kiro cargó el Skill (`Loaded skill: skill-01-analyzer`) sin que el usuario escribiera `/skill-01-analyzer` |
| Proyecto | carpeta creada a mano con los archivos de `monolith-limpio.zip` (37 archivos bajo `monolith/`, sin `serverless_taller/` ni manifiestos; SHA-256 del zip `7B913769AAC6C9BAAAD8147BBE8E99BDB7564CC373DEC322488440159C9FFE5C`) |
| Importación del Skill | por la URL del repositorio en GitHub: `https://github.com/SanchezLuis77/kiro-serverless-migration-skills/tree/main/skills/skill-01-analyzer` |
| Ubicación del Skill | carpeta global `~\.kiro\skills\skill-01-analyzer\` (la ruta que usó el comando) |
| Versión de los Skills | rama `main`; el último commit del repositorio al momento de la sesión era `55c79d3` |
| Archivos producidos | `monolith/migration-manifest.json`. Al listar los archivos modificados desde 10 minutos antes de su creación solo apareció ese |
| Manifiesto producido | 30 775 bytes, generado el 2026-12-21 a las 13:36:11 (hora local del equipo); SHA-256 `0D540BAC4B0B052EF2717E037668835D6667A9D2B8ABC7189B8DCCDDE184DC1A`. Su tamaño difiere del manifiesto versionado porque guarda la ruta del monolito tal como se la pasó Kiro |
| Herramientas del equipo | Python 3.11.9, cfn-lint 1.64.0, SAM CLI 1.175.0 (medidas con `python --version`, `cfn-lint --version` y `sam --version`) |
| Créditos y tiempo | 0.36 créditos y 42 s, según el propio Kiro al final de la respuesta |

Datos de Kiro, tal como los muestra el IDE:

```text
Version: 1.7.61 (user setup)
VSCode Version: 1.145.0
Commit: c0351ff91dec75b167d68e2729269c8bb2ba6797
Date: 2026-12-18T18:17:01Z
Kiro Agent: 0.66.172
Electron: 44.11.4
Chromium: 152.0.7977.169
Node.js: 24.22.3
V8: 15.2.124.45-electron.0
@github/copilot: 1.0.103.r41379698026.g3219c66
@github/copilot-sdk: 1.0.27.41379698026.g3219c66
OS: Windows_NT x64 10.0.26200
```

## Verificación frente a la tarea 6.1

| Criterio | Resultado |
|----------|-----------|
| El Skill se activa | Sí, por activación automática |
| El manifiesto se genera | Sí: el script terminó correctamente y escribió `monolith/migration-manifest.json` |
| Tabla de patrón por módulo | Sí, en la consola del script y en el resumen de Kiro |
| Advertencia de revisión profesional | Sí, al inicio del resumen |
| Restricción de compatibilidad | No se presentó (ver la observación 1) |

Las cifras coinciden con las del Monolito_Referencia: 29 endpoints, 28 a Lambda, 0 a Fargate, 0 a App Runner, 1 con transformación, 1 bloqueador crítico y patrones 6 `capas_simples` y 23 `hexagonal`. El agente de desarrollo regeneró el manifiesto con el Skill 01 sobre el mismo monolito y comparó el resumen de Kiro con él: coinciden la tabla de módulos (endpoints, cohesión y aislamiento), los siete anti-patrones con su severidad y sus brechas, las tres capas Lambda, el bloqueador y el 79 % de endpoints hexagonales (79,3 %).

## Observaciones

1. **Restricción de compatibilidad.** La tarea 6.1 esperaba que la salida presentara la restricción de compatibilidad. El `SKILL.md` del Skill 01 no pide presentarla cuando el análisis termina bien; solo la nombra cuando el directorio no tiene endpoints Flask (código de salida 2, R4.4), y la declara en su sección «Restricciones de compatibilidad» (R29.2). Se mantiene el Skill sin cambios: no es un defecto frente a los requisitos. Para la tesis, la restricción está documentada en el Skill, pero el agente no la repite en la salida de un análisis exitoso.
2. **Secuencia de migración.** Kiro parafraseó las justificaciones de las fases 2 y 3: escribió «isolation=high, sin dependencias externas» donde el manifiesto dice «Complejidad alta por anti-patrones detectados.», y en la fase 3 (servicios) omitió el prerrequisito «Completar Fase 2». Los demás prerrequisitos coinciden con el manifiesto. Es una paráfrasis del agente, no un fallo del Skill.
3. **Ubicación y marcador.** La importación por URL dejó el Skill en la carpeta global `~\.kiro\skills\skill-01-analyzer\` y no en `.kiro/skills/` del proyecto, y el comando corrió desde ahí. El marcador `<SKILL_DIR>` del `SKILL.md` se resolvió bien en un Kiro real.
4. **Eco del terminal.** El terminal repitió el comando carácter a carácter mientras se escribía. Es un efecto del terminal y no del Skill; la transcripción conserva solo la línea final.

## Transcripción

**Usuario:** Analiza el monolito Flask de monolith/ con el Skill 01

**Kiro:** (1 tool call) Loaded skill: skill-01-analyzer

**Kiro:** Ahora ejecuto el analizador sobre monolith/.

**Kiro:** (1 tool call) Ejecutar el analizador de monolito Flask, en `<proyecto>`:

```text
python "~\.kiro\skills\skill-01-analyzer\scripts\analyze_monolith.py" --path "<proyecto>\monolith"
```

Salida de la terminal (se omite el eco repetido del comando):

```text
PS <proyecto>> python "~\.kiro\skills\skill-01-analyzer\scripts\analyze_monolith.py" --path "<proyecto>\monolith"
📂 Analizando monolito en: <proyecto>\monolith
🔍 Descubriendo blueprints Flask...
  ✓ 5 blueprint(s) descubierto(s): auth_bp, clientes_bp, servicios_bp, transacciones_bp, reportes_bp
📝 Extrayendo endpoints...
  ✓ auth: 5 endpoint(s)
  ✓ clientes: 6 endpoint(s)
  ✓ servicios: 6 endpoint(s)
  ✓ transacciones: 7 endpoint(s)
  ✓ reportes: 5 endpoint(s)
  Total: 29 endpoint(s) extraídos
🔬 Analizando anti-patrones...
  ⚠ auth: 5 anti-patrón(es) detectado(s)
  ⚠ transacciones: 10 anti-patrón(es) detectado(s)
  ⚠ reportes: 8 anti-patrón(es) detectado(s)
🔬 Analizando módulos de servicio...
  Encontrados 2 módulo(s) de servicio
  ⚠ cache_service: 1 anti-patrón(es) detectado(s)
  ⚠ notificacion_service: 1 anti-patrón(es) detectado(s)
📦 Construyendo migration-manifest.json...
💾 Escribiendo manifiesto en: <proyecto>\monolith\migration-manifest.json
✓ Manifiesto escrito en: <proyecto>\monolith\migration-manifest.json
======================================================================
✅ Análisis completado exitosamente
======================================================================
Total de endpoints:          29
  → Lambda:                  28
  → Fargate:                 0
  → App Runner:              0
  → Requiere transformación: 1
Bloqueadores críticos:       1
Anti-patrones detectados:
  • AP-token-blacklist: 5
  • AP-session-flask: 2
  • AP-cross-blueprint: 12
  • AP-order-num-ts: 2
  • AP-local-filesystem: 1
  • AP-strftime-sqlite: 1
  • AP-in-memory-singleton: 2
Patrón de diseño recomendado por módulo:
  Módulo        | capas_simples | hexagonal
  --------------+---------------+----------
  auth          |             3 |         2
  clientes      |             2 |         4
  servicios     |             1 |         5
  transacciones |             0 |         7
  reportes      |             0 |         5
======================================================================
PS <proyecto>
```

**Kiro:** El script terminó correctamente y generó el manifiesto. Lo leo ahora.

**Kiro:** (1 tool call) Read File: migration-manifest.json

**Kiro:** Tengo toda la información necesaria. Aquí está el resumen completo del análisis.

⚠️ Revisión requerida: este manifiesto fue generado automáticamente. Antes de aplicarlo en producción, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.

### Resultado del análisis — Monolito Flask

29 endpoints descubiertos en 5 módulos.

#### Distribución por módulo

| Módulo | Endpoints | Cohesión | Aislamiento |
|--------|-----------|----------|-------------|
| auth | 5 | low | high |
| clientes | 6 | low | high |
| servicios | 6 | low | high |
| transacciones | 7 | low | medium |
| reportes | 5 | low | medium |

La cohesión low generalizada indica que los verbos de las funciones de ruta son demasiado heterogéneos dentro de cada módulo.

#### Anti-patrones detectados

| Código | Ocurrencias | Severidad | Brecha | Descripción |
|--------|-------------|-----------|--------|-------------|
| AP-cross-blueprint | 12 | high | — | Importaciones directas entre blueprints; incompatibles con funciones Lambda independientes. Deben resolverse con una Lambda Layer compartida. |
| AP-token-blacklist | 5 | high | GAP-03 | set() en memoria para lista negra de tokens JWT. Con semántica fail-open en modelo multi-instancia. Debe externalizarse a DynamoDB con TTL. |
| AP-local-filesystem | 1 | critical | GAP-02 | Escritura de archivos en disco local. Incompatible con el almacenamiento efímero de Lambda. Requiere migración a S3 con presigned URL. |
| AP-strftime-sqlite | 1 | high | GAP-04 | func.strftime() es dialecto SQLite; incompatible con Aurora/PostgreSQL. Debe reemplazarse con func.to_char() o func.date_trunc(). |
| AP-in-memory-singleton | 2 | medium | — | Singleton en memoria en cache_service y notificacion_service. Incompatible con modelo multi-instancia. Externalizar a ElastiCache/DynamoDB. |
| AP-session-flask | 2 | medium | — | Uso de session[...] de Flask junto con JWT. Debe eliminarse; sin brecha asociada en la Matriz. |
| AP-order-num-ts | 2 | medium | GAP-14 | Generación de IDs con datetime.utcnow(). Susceptible a colisiones en concurrencia. Reemplazar con uuid.uuid4(). |

#### Distribución de destino de cómputo

| Lambda (directos) | Lambda (requieren transformación) | Fargate | App Runner |
|-------------------|-----------------------------------|---------|------------|
| 28 | 1 | 0 | 0 |

El único endpoint con transformación requerida es POST /api/transacciones/{orden_id}/adjunto (AP-local-filesystem, GAP-02).

#### Patrón de diseño recomendado por módulo

| Módulo | capas_simples | hexagonal |
|--------|---------------|-----------|
| auth | 3 | 2 |
| clientes | 2 | 4 |
| servicios | 1 | 5 |
| transacciones | 0 | 7 |
| reportes | 0 | 5 |
| Total | 6 | 23 |

El 79% de los endpoints (23 de 29) requieren arquitectura hexagonal (puertos y adaptadores) por su complejidad de migración medium, high o very_high.

#### Secuencia de migración Strangler Fig

1. auth — Menor acoplamiento (isolation=high). Migración de bajo riesgo.
2. clientes — isolation=high, sin dependencias externas. Prerequisito: Fase 1 completada.
3. servicios — isolation=high, sin dependencias externas. Prerequisito: Autorizador Lambda (Fase 2).
4. reportes — Acoplamiento medio; depende de servicios. Prerequisito: Fases 3 y autorizador.
5. transacciones — Acoplamiento medio; depende de clientes. Prerequisito: Fase 4 y autorizador.

#### 🚨 Bloqueador crítico (1)

POST /api/transacciones/{orden_id}/adjunto tiene requires_architectural_transformation: true. Escribe archivos en disco local (AP-local-filesystem, GAP-02). Debe transformarse al flujo de presigned URL con S3 antes del despliegue (Skill 04).

#### Lambda Layers sugeridas

- db-layer — Modelos SQLAlchemy, RDS Proxy, lógica de persistencia → consumida por todos los módulos.
- auth-layer — Validación JWT, blacklist en DynamoDB → consumida por auth y el autorizador de API Gateway.
- utils-layer — Funciones auxiliares sin dependencias Flask → consumida por todos los módulos.

El archivo migration-manifest.json está en migration-manifest.json y está listo para los pasos siguientes:

- Skill 02 (Migrador de Persistencia): genera templates SAM con RDS Aurora Serverless v2
- Skill 03 (Orquestador Strangler Fig): genera API Gateway + Lambda Authorizer
- Skill 04 (Migrador de Uploads): genera el flujo S3 presigned URL para el endpoint bloqueador
- Skill 05 (Validador Post-Generación): valida la completitud del output generado

Est. Credits Used: 0.36
Elapsed time: 42s