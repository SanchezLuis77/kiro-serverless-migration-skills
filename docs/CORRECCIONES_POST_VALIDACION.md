# Correcciones post-validación (Skills 01, 02 y 05)

Registro de los defectos encontrados al revisar el código contra la documentación y contra
la salida real sobre el monolito de referencia, y de cómo se corrigieron. Cada defecto tiene
una prueba que falla con el código anterior y pasa con el corregido.

## Defectos corregidos

| # | Skill | Defecto | Efecto observado | Corrección |
|---|-------|---------|------------------|------------|
| 1 | 01 | `ManifestBuilder` buscaba los hallazgos de cada endpoint por `endpoint_id` (`reportes.reporte_ingresos`), pero `AntiPatternRegistry` los guarda por `func_name` (`reporte_ingresos`). Las claves nunca coincidían. | El manifiesto descartaba en silencio todos los anti-patrones de nivel función: `AP-local-filesystem`, `AP-strftime-sqlite`, `AP-session-flask`, `AP-order-num-ts`. Los Skills 02 a 05 no los veían. | Buscar por `func_name` y deduplicar los hallazgos de módulo que ya se propagan a cada endpoint. |
| 2 | 01 | Los módulos `*_service.py` nunca se analizaban, aunque el detector de singletons existía. | `cache_service` y `notificacion_service` (singletons con estado en memoria) no aparecían. | Nueva sección `services` en el manifiesto, contada en `summary.anti_pattern_summary`. |
| 3 | 02 | La detección de funciones SQLite solo miraba `app/models/` y usaba una regex sobre texto. | La consulta `func.strftime` de `reportes/routes.py:149` no se reportaba (0 hallazgos). La regex tampoco distinguía `func.strftime` de SQLAlchemy del `strftime` de Python. | Detección por AST sobre todo `app/`, más SQL crudo en `text()` / `execute()`. Excluye tests, entornos virtuales y `serverless_taller/`. |
| 4 | 02 | `generate_deployment_guide` hacía `return` antes de armar la tabla de patrones SQLite. | La guía terminaba en "Los siguientes archivos usan funciones SQLite…" sin tabla, sin "Acción requerida" y sin "Referencias". | La guía se acumula y la tabla se renderiza al final. |
| 5 | 05 | El validador esperaba `strangler/template-dynamodb.yaml` y `strangler/authorizer-function/`. El Skill 03 genera `template-authorizer.yaml` y `authorizer/`. | Con la disposición por defecto, la cadena 01→05 fallaba: 2 errores y 2 de 3 gaps críticos. | Rutas corregidas en código, lista de verificación y documentación. |
| 6 | 01 (tests) | 6 tests de propiedades usaban el plazo por defecto de Hypothesis (200 ms) pero lanzan el analizador como subproceso. | Fallo intermitente por tiempo (1 de 3 corridas). | `deadline=None` en esos tests. No cambia lo que verifican. |

## Cifras que cambian en el manifiesto

| Campo | Antes | Después |
|-------|-------|---------|
| `lambda_candidates` | 29 | 28 |
| `requires_transformation` | 0 | 1 (`transacciones.subir_adjunto`) |
| `critical_blockers` | 0 | 1 |
| `anti_pattern_summary` | `token-blacklist` 5, `cross-blueprint` 12 | además `session-flask` 2, `order-num-ts` 2, `local-filesystem` 1, `strftime-sqlite` 1, `in-memory-singleton` 2 |

Los totales de `AP-token-blacklist` (5) y `AP-cross-blueprint` (12) no cambian.

## Qué no cambia

- Con el manifiesto anterior y el corregido, los Skills 03 y 04 producen archivos idénticos.
- Skill 05 sigue calculando 29/29 endpoints (100 %) porque cuenta `compute_target == "lambda"`.

## Pendiente de decisión

**Definición de cobertura.** El objetivo general habla de "endpoints desplegables directamente".
El manifiesto corregido marca 28 endpoints como Lambda directa y 1 (`subir_adjunto`) como
"requiere transformación arquitectónica". Skill 05 reporta 29/29 porque no distingue ambos casos.
Con la definición estricta la cifra es 28/29 (96,6 %); sigue superando el 85 % de la meta, pero
la tesis debe declarar cuál definición usa.

**Evidencia de GAP-01.** La resolución de GAP-01 (RDS Proxy) se verifica buscando `DBProxy` en
`template-rds.yaml`. Esa plantilla nunca se desplegó. Solo hay evidencia de sintaxis.

## Cómo reproducir

```
python -m pytest skills/skill-01-analyzer/scripts/tests skills/skill-02-persistence/scripts/tests skills/skill-05-validator/scripts/tests
```
