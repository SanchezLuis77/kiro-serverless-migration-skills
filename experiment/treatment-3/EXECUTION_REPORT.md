# Treatment 3 — Kiro + Agent Skills
## Informe de ejecución (regenerado con los Skills corregidos)

**Tratamiento:** T3 — Kiro IDE + Agent Skills (Skills 1-5)
**Investigador:** Luis Gerardo Sánchez Ordóñez
**Ejecución original:** 17 de noviembre de 2026 (commit `8e21ac6`)
**Regeneración:** 3 de diciembre de 2026, con los Skills corregidos (ver `docs/CORRECCIONES_POST_VALIDACION.md`)
**Monolito:** Flask, 29 endpoints, 5 módulos, 5 modelos (el mismo de la ejecución original; verificado archivo por archivo)

> **Cómo leer este informe.** La ejecución original de T3 reportó cifras que la revisión posterior no
> pudo sostener. Este informe reemplaza esas cifras por las que salen de regenerar T3 con los Skills
> corregidos y de medir cada endpoint. La versión original sigue disponible en el historial de git.
> La sección 6 lista cada cambio y por qué.

---

## 1. Resumen

La cadena de Skills 01 a 05 genera, sin intervención manual, la infraestructura de persistencia,
enrutamiento Strangler Fig, autenticación y uploads para los 29 endpoints del monolito. Cada
plantilla generada es válida según `cfn-lint`, y el código Lambda generado se ejecuta y se prueba.

| Métrica | Resultado |
|---|---|
| Endpoints con infraestructura generada (definición del diseño) | **29 / 29 = 100 %** |
| Endpoints desplegables directamente (definición estricta) | **28 / 29 = 96,55 %** |
| Endpoints que requieren transformación arquitectónica | 1 (`POST /api/transacciones/{orden_id}/adjunto`) |
| Plantillas generadas válidas según `cfn-lint` | **6 / 6** |
| Gaps críticos con infraestructura generada que los resuelve | 3 / 3 (GAP-01, GAP-02, GAP-03) |
| Correcciones manuales a la salida de los Skills | **0** |
| Supera la meta del anteproyecto (> 85 %) | Sí, con cualquiera de las dos definiciones |

**La cobertura es una medida de infraestructura generada, no de endpoints probados en AWS.** Ver las
limitaciones de la sección 5.

---

## 2. Configuración

- **Skills:** 01 a 05, versión corregida (commits `567a4d3`, `afd1274`, `664032b`, `8b5cba4`, `75d70f4`).
- **Parámetros:** idénticos a la ejecución original: bucket `taller-uploads-0ae08399`, base `taller_db`,
  stage `prod`, CIDR `10.0.0.0/16`.
- **Orden:** `01 analizador → 02 persistencia → 03 Strangler Fig → 04 uploads → 05 validador`.
- **Reproducción:**
  ```
  python -m pip install -r requirements-dev.txt
  python -m pytest                                   # 231 pasan + 4 xfail documentadas
  python experiment/scripts/measure_coverage.py \
      --treatment experiment/treatment-3 --output experiment/treatment-3/coverage.json
  ```

---

## 3. Cómo se midió la cobertura

`EXPERIMENT_DESIGN.md` define la cobertura como "% de endpoints del manifest con infraestructura
generada". El script que produjo el `metrics.json` original (`analyze_results.py`) no mide eso: estima
`endpoints × (plantillas .yaml encontradas / 7)`. Cuenta cualquier archivo `.yaml`, incluidas las
plantillas escritas a mano de `deploy/` y la `serverless.yml` del código base sin Skills.

Por eso esa cifra no discriminaba nada. Comprobado:

| Caso | `analyze_results.py` (heurístico) | `measure_coverage.py` (por endpoint) |
|---|---|---|
| T3 regenerado | 100 % | 100 % (28 directos) |
| Código base sin Skills (`serverless_taller/`) | 13,79 % | — |
| Sin rutas Lambda en la última fase | no cambia | **0 / 29** |
| Se borra `template-s3.yaml` | no cambia | **28 / 29** (el endpoint de adjuntos deja de estar cubierto) |

`measure_coverage.py` comprueba para cada endpoint: (1) que tenga ruta Lambda en la última fase de
`routing-rules.json`; (2) que cada anti-patrón bloqueante tenga una plantilla generada, válida según
`cfn-lint`, que lo resuelva. `analyze_results.py` se conserva sin cambios de lógica para poder comparar.

---

## 4. Resultados

### 4.1 Cobertura por módulo

| Módulo | Endpoints | Con ruta Lambda | Directos |
|---|---|---|---|
| auth | 5 | 5 | 5 |
| clientes | 6 | 6 | 6 |
| servicios | 6 | 6 | 6 |
| transacciones | 7 | 7 | 6 |
| reportes | 5 | 5 | 5 |
| **Total** | **29** | **29** | **28** |

El endpoint no directo es `POST /api/transacciones/{orden_id}/adjunto` (complejidad `very_high`): guarda
archivos en el disco local (`AP-local-filesystem`). El Skill 04 genera la infraestructura de S3, pero el
cliente debe cambiar su flujo de subida (de 1 a 3 pasos): es un cambio incompatible documentado en
`MIGRATION_GUIDE.md`.

### 4.2 Anti-patrones detectados en el manifiesto

| Anti-patrón | Cantidad | ¿Lo resuelve infraestructura generada? |
|---|---|---|
| `AP-token-blacklist` | 5 | Sí: DynamoDB con TTL (`template-authorizer.yaml`) |
| `AP-local-filesystem` | 1 | Sí: bucket S3 + POST firmado (`template-s3.yaml`) |
| `AP-cross-blueprint` | 12 | No: requiere una Lambda Layer compartida |
| `AP-in-memory-singleton` | 2 | No: requiere externalizar el estado |
| `AP-session-flask` | 2 | No: requiere cambio de código |
| `AP-order-num-ts` | 2 | No: requiere cambio de código |
| `AP-strftime-sqlite` | 1 | No: el Skill 02 lo **reporta** (`reportes/routes.py:149`); la consulta debe reescribirse |

### 4.3 Artefactos generados

| Skill | Archivos | Contenido |
|---|---|---|
| 02 | `template-vpc.yaml`, `template-rds.yaml`, `DEPLOYMENT_GUIDE.md` | VPC, Aurora Serverless v2, RDS Proxy |
| 03 | `template-api-gateway.yaml`, `template-authorizer.yaml`, `routing-rules.json`, `authorizer/`, guía | API Gateway, authorizer JWT, DynamoDB, 6 fases Strangler Fig |
| 04 | `template-s3.yaml`, `template-presigned-lambda.yaml`, `presigned-function/`, 2 guías | Bucket, Lambda de POST firmado |
| 05 | `validation/` (4 informes) | Validación y lista de verificación de despliegue |

Código Lambda generado: 2 funciones (authorizer, 126 líneas; presigned POST, 130 líneas), ambas ejecutadas y
probadas. Documentación generada por los Skills: ~3.100 palabras (~13 páginas a 250 palabras por página).

### 4.4 Validación

- **`cfn-lint`:** las 6 plantillas generadas no tienen errores.
- **Skill 05:** `Validación EXITOSA`, `deployment_ready: true`, 3/3 gaps críticos.
- **Pruebas:** 231 pruebas automáticas pasan y 4 más (xfail estrictas) documentan defectos conocidos; incluida la cadena completa 01→05 con la disposición por defecto.
  Las pruebas ejecutan el authorizer generado con JWT reales (firma inválida, `alg=none`, expirado,
  revocado) y firman presigned POST con boto3 sin red, decodificando la política que recibiría S3.

---

## 5. Limitaciones

1. **No se probó en AWS ningún Lambda de negocio generado por los Skills.** Los 5 handlers de los 29
   endpoints (`monolith/serverless_taller/functions/`) son la salida de Kiro **sin** Skills (el
   baseline), anterior a los Skills. Los Skills generan la infraestructura alrededor de ese código y
   dos funciones (authorizer y URLs firmadas). La cobertura mide infraestructura generada, no
   endpoints funcionando.
2. **El despliegue en AWS de noviembre no usó la salida completa de los Skills.** El API Gateway y las
   Lambdas se desplegaron con `deploy/template-api-complete.yaml` y `deploy/template-authorizer-cf.yaml`,
   escritas a mano, con `AuthorizationType: NONE` en todos los métodos: el authorizer del Skill 03 se
   desplegó pero no se conectó al API. De la salida de los Skills sí se desplegaron la VPC (Skill 02)
   y el bucket (Skill 04).
3. **GAP-01 (RDS Proxy) solo tiene evidencia de plantilla válida.** `template-rds.yaml` pasa `cfn-lint`,
   pero nunca se desplegó (se omitió Aurora por costo).
4. **El Skill 05 no habría detectado los dos defectos de la ejecución original.** Valida buscando texto
   (`AWSTemplateFormatVersion`) y estructura YAML básica. Con las plantillas rotas del 17 de noviembre
   declaraba "Validación EXITOSA" mientras `cfn-lint` encontraba errores en ambas. Una prueba
   `xfail` estricta lo documenta (`test_s05_validation_depth.py`).
5. **Defectos conocidos de los Skills, registrados como `xfail` estrictos:** en la Fase 0 el login queda
   detrás del authorizer; la política `Allow` del authorizer nombra una sola ruta aunque el API cachea el
   resultado 300 s; el endpoint `/upload-url` es público.
6. **`deployment_results.json`** registra un intento fallido de la VPC y no los 4 stacks que se desplegaron
   después. Se conserva como evidencia de lo ocurrido.
7. **Esfuerzo:** el informe original citaba 11,5 horas de desarrollo de los Skills y 0,5 h de ejecución.
   Esas cifras no se pudieron verificar con los datos del repositorio y no se repiten aquí. Lo que sí es
   medible es que la cadena completa se regenera en segundos.

---

## 6. Cambios respecto al informe original (17-nov-2026)

| Afirmación del informe original | Hallazgo | Ahora |
|---|---|---|
| Cobertura 100 %, medida | El script la estimaba contando archivos `.yaml`. | 100 % (diseño) y 96,55 % (directa), medida por endpoint |
| 7 plantillas válidas | Incluía la `serverless.yml` del baseline; las generadas eran 6 y una era inválida. | 6 de 6 válidas según `cfn-lint` |
| **0 correcciones manuales** | `template-s3.yaml` se editó a mano en el despliegue (commit `7a891f4`). | 0, porque el Skill 04 genera hoy esa plantilla sin errores y es idéntica a la corregida a mano |
| `template-api-gateway.yaml` válida | Referenciaba un recurso de otra plantilla (`cfn-lint` E1019/E1010). | Importa el ARN del authorizer |
| 3/3 gaps resueltos | GAP-01 se daba por resuelto al encontrar la palabra `DBProxy`. | 3/3 con infraestructura generada y válida; GAP-01 sin despliegue |
| Lambda de URLs firmadas funcional | Toda petición válida devolvía 500 (`ContentLengthRange` no existe en `generate_presigned_url`). | POST firmado con `content-length-range` impuesto por S3 |
| Guía con el JWT secret generado | El secreto aleatorio quedaba escrito en `DEPLOYMENT_GUIDE.md`. | La guía lo toma de SSM; el Skill no lo escribe |
| 18 páginas generadas | Contaba también `IMPLEMENTATION_SUMMARY.md` escritos a mano. | ~13 páginas generadas por los Skills |
| 100 % de gaps/anti-patrones detectados (7/7) | El manifiesto descartaba los anti-patrones de nivel función (error de claves). | Se conservan: 7 tipos de anti-patrón, 25 hallazgos |

**Sin cambios:** las plantillas VPC, RDS y del authorizer, `routing-rules.json` y el código del authorizer
salen idénticos antes y después de las correcciones.

---

**Investigador:** Luis Gerardo Sánchez Ordóñez
**Estado:** regenerado y verificado. Pendiente de decisión del autor: definición de cobertura que adopta la tesis.
