# Correcciones post-validación (Skills 01 a 05)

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
| 7 | 04 | `generate_presigned_url('put_object', ContentLengthRange=...)`: boto3 no acepta ese parámetro. | Toda petición válida a la Lambda de presigned URLs devolvía 500. | `generate_presigned_post` con condición `content-length-range` (S3 rechaza archivos grandes), más bucket, clave exacta y `Content-Type`. Las guías pasan de PUT a POST `multipart/form-data`. |
| 8 | 04 | `template-s3.yaml` no era YAML válido con los orígenes CORS por defecto (el primero quedaba sin sangría). | `cfn-lint` E0000. El `template-s3.yaml` de T3 se corrigió a mano durante el despliegue (commit `7a891f4`), aunque el reporte de T3 dice 0 correcciones manuales. | Generación con la sangría correcta; orígenes y extensiones se recortan y deduplican. |
| 9 | 04 | El nombre del archivo del cliente se concatenaba tal cual a la clave de S3. | Claves con rutas (`../`, `\`), saltos de línea o caracteres especiales. | Saneamiento del nombre: sin rutas ni caracteres de control. |
| 10 | 04 | Las guías documentaban una ruta (`/adjunto/upload-url`) y límites (16 MB, extensiones fijas) distintos de lo generado. | La documentación no coincidía con la infraestructura. | La guía usa la ruta real (`/upload-url`) y los límites configurados con `--max-file-size` y `--allowed-extensions`. |
| 11 | 04 | La Lambda tenía `s3:GetObject` además de `s3:PutObject`. | Permiso innecesario. | Solo `s3:PutObject`. |
| 12 | 03 | `template-api-gateway.yaml` referenciaba `AuthorizerFunction`, definida en otra plantilla. | `cfn-lint` E1019 y E1010: no podía desplegarse tal cual. | Se importa el ARN con el `Export` que ya publicaba `template-authorizer.yaml`. |
| 13 | 03 | El JWT secret se escribía en texto plano en `DEPLOYMENT_GUIDE.md` y, sin `--jwt-secret`, se generaba uno aleatorio que nunca coincidiría con el del monolito. | Filtración del secreto y un authorizer que rechazaría todos los tokens del monolito. | El Skill ya no genera ni escribe el secreto: la guía lo toma del entorno y de SSM. `--jwt-secret` queda obsoleto. |
| 14 | 03 | La guía no explicaba cómo debe escribir la aplicación en la lista negra (`token_jti`, `expires_at`). | El `auth_utils.py` del código base escribe `jti` y `expira_en`, nombres que la tabla generada rechazaría. | La guía documenta el contrato de la tabla. |
| 15 | 02 a 05 | Los Skills imprimían emojis por `stdout` sin proteger la codificación. | Con la consola de Windows (cp1252) o una tubería, `print` lanzaba `UnicodeEncodeError` y el Skill abortaba sin generar nada. Las 225 pruebas verdes de la ronda anterior solo pasaban porque el entorno tenía `PYTHONIOENCODING=utf-8`. | `stdout`/`stderr` se reconfiguran con `errors='replace'` al iniciar. Una prueba fuerza cp1252. |
| 16 | experimento | `analyze_results.py` estimaba la cobertura como `endpoints × (plantillas .yaml / 7)`: contaba cualquier archivo `.yaml`, también los escritos a mano y la `serverless.yml` del baseline. | El 100 % de T3 no medía ningún endpoint. | `measure_coverage.py` mide endpoint por endpoint y reporta 29/29 (diseño) y 28/29 (directa). `analyze_results.py` se conserva. |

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

**Defectos conocidos que quedan registrados como `xfail` estricto** (la prueba falla si alguien los
corrige sin actualizarla):

- Skill 03: el método `{proxy+}` de la Fase 0 exige el authorizer, así que el login tampoco puede ser público.
- Skill 03: con caché del authorizer activa (300 s), la política `Allow` nombra solo el `methodArn` de la petición.
- Skill 04: el endpoint `/upload-url` se publica sin autorizador y con CORS `*`.

**Decisión de diseño sin cambiar:** si DynamoDB falla, el authorizer permite el token (fail-open), incluso uno
revocado. Una prueba de caracterización lo documenta.

**Fuera del alcance de los Skills, pero relevante para T3:** el API desplegado usa `AuthorizationType: NONE`,
no conecta el authorizer del Skill 03, y `redeploy_all.ps1` empaqueta el authorizer sin instalar PyJWT.

## Regeneración de T3 (3-dic-2026)

T3 se regeneró con los Skills corregidos y los mismos parámetros de la ejecución original. Resultado:

| | T3 original | T3 regenerado |
|---|---|---|
| Plantillas generadas válidas (`cfn-lint`) | 5 de 6 | 6 de 6 |
| Cobertura según el diseño | 29/29 | 29/29 |
| Cobertura directa | 29/29 | 28/29 |
| Correcciones manuales a la salida | 1 (`template-s3.yaml`) | 0 |
| JWT secret en archivos generados | sí | no |

Sin cambios: plantillas VPC, RDS y del authorizer, `routing-rules.json` y el código del authorizer.
Detalle completo, limitaciones y tabla de cambios: `experiment/treatment-3/EXECUTION_REPORT.md`.

**El Skill 05 no habría detectado los defectos originales.** Con la plantilla S3 inválida y la plantilla del API con
la referencia rota declaraba "Validación EXITOSA", 100 % y 3/3 gaps, porque valida buscando el texto
`AWSTemplateFormatVersion`. `cfn-lint` sí los detecta. Queda como `xfail` estricto.

**Secreto en el historial de git.** La guía de T3 del commit `8e21ac6` (publicado) contiene un JWT secret de 43
caracteres que el Skill generaba al azar. Ya no está en el árbol de trabajo. Se puede eliminar del historial,
pero reescribirlo en un repositorio publicado es irreversible: queda como decisión del autor.

## Cómo reproducir

```
python -m pip install -r requirements-dev.txt
python -m pytest
```
