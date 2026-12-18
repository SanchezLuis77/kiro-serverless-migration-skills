# Skill 05 — Validador de Infraestructura

**Versión:** 1.1.0

---

## Descripción

Valida la infraestructura serverless que generan los Skills 02 a 04 antes de desplegarla en AWS. Ejecuta `cfn-lint` y `sam validate --lint` sobre las plantillas, revisa el código Lambda generado, comprueba la cobertura de cada endpoint del manifiesto y lleva el estado de las 14 brechas de la Matriz de Brechas. Con `--generate` crea además la plantilla de observabilidad (CloudWatch y X-Ray) y los archivos de operación (pruebas de handler, datos de desarrollo y entorno local).

El Validador solo lee las plantillas y escribe reportes. No despliega nada, no ejecuta lo que genera y no modifica el código del monolito.

### ¿Qué valida este Skill?

1. **Plantillas esperadas.** Las seis plantillas que producen los Skills 02 a 04 deben existir: `template-vpc.yaml`, `template-rds.yaml`, `template-api-gateway.yaml`, `template-authorizer.yaml`, `template-s3.yaml` y `template-presigned-lambda.yaml`. Si falta una, el paso queda `inválido`.
2. **`cfn-lint`.** Se ejecuta una vez sobre todas las plantillas YAML de `serverless-output/` y sobre la de observabilidad si existe. Cada Error se informa con su regla, su línea y su mensaje. Las advertencias se informan pero no cambian el código de salida.
3. **`sam validate --lint`.** Se ejecuta sobre las seis plantillas esperadas y sobre la de observabilidad. Si no está `sam`, el paso queda «no ejecutado» y no cuenta como aprobado.
4. **Código Lambda generado.** Sintaxis con `ast`, presencia de `lambda_handler` y dependencias de terceros declaradas en el `requirements.txt` del paquete.
5. **Cobertura por endpoint.** Cuatro verificaciones separadas por endpoint: ruta en la fase final, función de cómputo definida, autorización conforme a `auth_required` y anti-patrones críticos resueltos. Los endpoints con transformación arquitectónica se cuentan aparte (en el monolito de referencia, 28 directos y 1 con transformación).
6. **Las 14 brechas.** Cada brecha se informa como `cerrada`, `parcial` o `sin_automatizar`, con su evidencia y sin superar nunca su estado máximo. GAP-03 y GAP-14 llegan como máximo a `parcial`; GAP-01, GAP-02, GAP-03 y GAP-08 son «cobertura prevista», nunca «cerrada».

`deployment_ready` es verdadero solo si todos los pasos de validación ejecutados pasaron. No depende del estado de las brechas.

---

## Uso

### Prerrequisitos

- Python 3.9 o superior; el Validador usa únicamente módulos de la biblioteca estándar de Python
- **cfn-lint** instalado y en el `PATH` (obligatorio; sin él el resultado es «no verificado» y el código de salida es 3)
- **AWS SAM CLI** (`sam`) en el `PATH` (opcional; sin él `sam validate --lint` queda «no ejecutado»)
- **migration-manifest.json** generado por el Skill 01
- **serverless-output/** con las plantillas generadas por los Skills 02 a 04

### Ejecución

```bash
# Desde la raíz del workspace: validar y generar observabilidad y operación
python skills/skill-05-validator/scripts/validate_infrastructure.py \
  --manifest monolith/migration-manifest.json \
  --generate all

# Solo validar
python skills/skill-05-validator/scripts/validate_infrastructure.py \
  --manifest monolith/migration-manifest.json

# Con detalle de cada validación y carpeta de reportes propia
python skills/skill-05-validator/scripts/validate_infrastructure.py \
  --manifest monolith/migration-manifest.json \
  --verbose \
  --output ./validation-reports
```

### Parámetros

| Parámetro | Descripción | Valor por defecto |
|-----------|-------------|-------------------|
| `--manifest` | Ruta al `migration-manifest.json` | (requerido) |
| `--output` | Carpeta de los reportes de validación | `<workspace>/serverless-output/validation/` |
| `--workspace` | Raíz del workspace, la carpeta que contiene `serverless-output/` | La carpeta que contiene a la del manifiesto, como en `monolith/migration-manifest.json` |
| `--generate` | `observability`, `operations` o `all`: genera antes de validar, en la misma ejecución, bajo `serverless-output/` | Sin la opción solo valida |
| `--verbose` | Muestra el detalle de cada validación | Desactivado |

---

## Output generado

```
<output_dir>/
├── validation/
│   ├── validation-report.json
│   ├── validation-report.md
│   ├── deployment-checklist.md
│   └── gap-coverage.json
├── observability/                  # solo con --generate observability o all
│   ├── template-observability.yaml
│   └── OBSERVABILITY_GUIDE.md
└── operations/                     # solo con --generate operations o all
    ├── events/<id>.json
    ├── tests/test_handlers_<modulo>.py
    ├── tests/test_authorizer.py
    ├── tests/test_presigned_upload.py
    ├── seed_dev_data.py
    ├── env.json
    └── LOCAL_DEV.md
```

---

## Exit Codes

| Exit Code | Significado | Acción recomendada |
|-----------|-------------|--------------------|
| **0** | Sin errores. Las advertencias de cfn-lint se informan pero no cambian el código | Revisar el checklist y desplegar |
| **1** | Manifiesto inexistente, ilegible o incompleto | Corregir la ruta o regenerar el manifiesto con el Skill 01 |
| **2** | Validación con errores | No desplegar: regenerar las plantillas afectadas |
| **3** | No verificado: falta `cfn-lint` | Instalarlo con `pip install cfn-lint` y repetir |

---

## Reportes

- **`validation-report.json`** lleva `_warning` como primera clave y no lleva marca de tiempo. Sus campos principales son `steps` (cada paso con su estado: `aprobado`, `no ejecutado`, `no verificado` o `inválido`), `not_executed` (los pasos no ejecutados), `templates`, `lambda_code`, `coverage` y `deployment_ready`.
- **`gap-coverage.json`** lleva `_warning` como primera clave, `total_gaps` (sale de la matriz, no de una constante), `gaps` (una entrada por brecha con su estado, su estado máximo, su evidencia, lo que falta y las pruebas que la verifican) y `endpoint_completeness` (las cuatro verificaciones por endpoint y el conteo aparte de los endpoints con transformación).
- **`validation-report.md`** y **`deployment-checklist.md`** son la versión legible. Llevan la advertencia de revisión profesional y una línea `Fecha de generación: AAAA-MM-DD`; es la única parte que cambia entre dos ejecuciones con el mismo manifiesto.

Ejemplo del encabezado de la consola:

```
$ python skills/skill-05-validator/scripts/validate_infrastructure.py \
    --manifest monolith/migration-manifest.json --generate all

======================================================================
Skill 05 — Validador de Infraestructura
Versión: 1.1.0
======================================================================
...
Cobertura: 28/28 endpoints directos completos (100.0%); 1 con transformación arquitectónica (contados aparte)
...
```

---

## Deployment Checklist

`validation/deployment-checklist.md` incluye:

- **Validación previa:** las plantillas pasan `cfn-lint`, las brechas `sin_automatizar` están listadas con su motivo (GAP-14 y GAP-03 requieren decisión humana) y la cobertura de los endpoints de despliegue directo es del 100 %.
- **Secuencia de despliegue:** persistencia (VPC y RDS), después el authorizer y el API Gateway del Skill 03 y por último el bucket y la función de uploads del Skill 04. Cada comando indica su plantilla y `--capabilities CAPABILITY_IAM`.
- **Pruebas posteriores:** entre ellas `GET /upload-url` con el JWT en la cabecera `Authorization`.

---

## Observabilidad y operación

Con `--generate` el Validador crea, además de los reportes:

- **Observabilidad:** una plantilla con alarmas por función (errores, limitación de concurrencia y duración), alarmas del API (5XX y latencia), alarmas de la capa de datos (conexiones del RDS Proxy y capacidad de Aurora), un tablero por módulo, filtros de métricas, grupos de logs con retención y un tema SNS. Los umbrales y la retención son parámetros con valores por defecto, documentados en `OBSERVABILITY_GUIDE.md`. Despliega esta plantilla antes de la primera invocación de las funciones.
- **Operación:** un evento de ejemplo y una prueba por endpoint de despliegue directo, pruebas para el authorizer y la función prefirmada, un script de datos de desarrollo que exige confirmar el destino, `env.json` y `LOCAL_DEV.md`.

El Validador nunca ejecuta las pruebas generadas, `seed_dev_data.py` ni `sam local`. Los ejecuta el desarrollador.

---

## Integración con CI/CD

```yaml
name: Validate Infrastructure

on: [push, pull_request]

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Install cfn-lint
        run: pip install cfn-lint

      # Antes de este paso hay que generar las plantillas con los Skills 02 a 04
      # (consulta el README de cada Skill para sus opciones).
      - name: Validate infrastructure
        run: |
          python skills/skill-05-validator/scripts/validate_infrastructure.py \
            --manifest monolith/migration-manifest.json
```

El código de salida del Validador (0 a 3) decide si el paso del pipeline pasa o falla.

---

## Integración con otros Skills

### ⬅️ Consume desde Skill 01:
- `migration-manifest.json`: endpoints, anti-patrones y módulos

### ⬅️ Consume desde Skill 02:
- Las plantillas de `persistence/` (VPC, RDS y SSM) y los modelos adaptados, que usa `operations/seed_dev_data.py`

### ⬅️ Consume desde Skill 03:
- Las plantillas de `strangler/` (`template-api-gateway.yaml`, `template-authorizer.yaml`, `phases/` y `rollback/`) y el código del authorizer

### ⬅️ Consume desde Skill 04:
- Las plantillas de `uploads/` (`template-s3.yaml` y `template-presigned-lambda.yaml`) y el código de la función prefirmada

### ➡️ Produce para:
- **CI/CD Pipelines:** `validation-report.json` y el código de salida
- **Deployment Scripts:** `deployment-checklist.md`
- **Project Management:** `gap-coverage.json` para el seguimiento de las 14 brechas

## Restricciones de compatibilidad

- Solo valida infraestructura generada para monolitos Python con Flask y SQLAlchemy.
- Solo genera y valida plantillas para AWS (CloudFormation y AWS SAM).
- No refactoriza la lógica de negocio del monolito ni de los handlers.
- No migra datos de producción: `seed_dev_data.py` es solo para bases de desarrollo.

---

## Limitaciones conocidas

1. **No despliega ni ejecuta lo generado.** El Validador solo lee, ejecuta `cfn-lint` y `sam validate --lint` y escribe reportes. No despliega, no ejecuta las pruebas generadas, `seed_dev_data.py` ni `sam local`, y no instrumenta los handlers.
2. **Validación de IAM limitada.** No verifica que las políticas sean suficientes para el despliegue real.
3. **No valida el comportamiento en ejecución.** No prueba que una Lambda funcione, solo que el código compile y declare sus dependencias.
4. **Dependencias entre stacks.** No valida el orden de despliegue; debe seguirse `deployment-checklist.md`.
5. **Decisión humana.** GAP-03 (revocación y modo de falla) y GAP-14 exigen una decisión humana y llegan como máximo a `parcial`.
6. **Sin registro del API.** La etapa del API no tiene logging de ejecución ni de acceso porque la cuenta no tiene un rol de CloudWatch Logs de API Gateway (`cloudwatchRoleArn`); el trazado X-Ray sí está activo.
7. **`sam local` sin comprobar de punta a punta.** Las plantillas usan `CodeUri` que `sam local` puede no resolver sin el paquete local.
8. **Handlers de las pruebas generadas.** La ruta por defecto es una suposición (`functions/<modulo>/handler.py`); se cambia con `HANDLER_PATH_<MODULO>`.

---

## Pruebas del Skill

```bash
python -m pytest skills/skill-05-validator -q
```

La carpeta completa tarda unos 12 minutos porque cada prueba que ejecuta el Validador corre `cfn-lint`.

---

## Troubleshooting

### Código de salida 3: «no verificado»

**Causa:** `cfn-lint` no está instalado o no está en el `PATH`.

**Solución:**
```bash
pip install cfn-lint
```

### Plantilla esperada no encontrada

**Causa:** un Skill previo (2, 3 o 4) no se ejecutó o escribió en otra carpeta.

**Solución:**
```bash
# Regenerar las plantillas con los Skills 02 a 04 (ver el README de cada uno) y volver a validar
python skills/skill-05-validator/scripts/validate_infrastructure.py --manifest <manifest>
```

### `sam validate --lint`: «no ejecutado»

**Causa:** `sam` no está en el `PATH`. No es un error: ese paso no cuenta como aprobado y `deployment_ready` solo depende de los pasos ejecutados.

**Solución:** instalar AWS SAM CLI si quieres que se ejecute.

### Error de sintaxis en el código Lambda

**Causa:** el código generado tiene un error de sintaxis Python.

**Solución:**
```bash
python -m py_compile serverless-output/uploads/presigned-function/lambda_function.py
```
Regenera el Skill correspondiente si el error está en el código generado.

---

## Referencias

- [CloudFormation Template Anatomy](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/template-anatomy.html)
- [SAM CLI Validate](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-validate.html)
- [CFN-Lint](https://github.com/aws-cloudformation/cfn-lint)

---

**Autor:** Luis Gerardo Sánchez Ordóñez
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software
**Institución:** Pontificia Universidad Javeriana Cali
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
