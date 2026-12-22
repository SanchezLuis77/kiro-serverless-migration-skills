---
name: skill-05-validator
description: "Valida la completitud y correctitud de la infraestructura serverless generada por Skills 1-4. Genera reportes de validación, checklists de deployment readiness, y detecta gaps de cobertura antes del despliegue en AWS. Úsalo cuando el usuario pida: \"validar infraestructura\", \"verificar templates\", \"deployment readiness\", \"gap coverage\", \"validate infrastructure\", \"check templates\"."
metadata:
  version: "1.1.0"
  author: "Luis Gerardo Sánchez Ordóñez"
  tags: "aws, validation, cloudformation, testing, deployment-readiness, gap-analysis"
---

# Skill 05 — Validador de Infraestructura

## Cuándo activar este Skill

Activa este Skill cuando el desarrollador necesite alguna de las siguientes acciones:

- Validar que todos los templates CloudFormation fueron generados correctamente
- Verificar la completitud de la migración (coverage de endpoints)
- Detectar gaps de cobertura antes del despliegue
- Generar checklist de deployment readiness
- Probar sintaxis de templates CloudFormation/SAM
- Generar reporte de validación pre-deployment

**Palabras clave que activan este Skill:** "validar", "verificar", "deployment readiness", "gap coverage", "validate", "check", "review infrastructure"

---

## Instrucciones para el agente

> **Rutas:** `<SKILL_DIR>` es la carpeta donde está instalado este Skill (`.kiro/skills/skill-05-validator/` en el workspace, o `~/.kiro/skills/skill-05-validator/` si es global); `<SKILLS_DIR>` es la carpeta que contiene todos los Skills (el directorio padre de `<SKILL_DIR>`). Los comandos se ejecutan desde la raíz del proyecto del usuario.

Sigue estos pasos en orden cuando se active el Skill:

### Paso 1 — Validar prerrequisitos

Verifica que existen los siguientes archivos:

1. **migration-manifest.json** — Generado por Skill 01
2. **Directorio serverless-output/** — Generado por Skills 2-4

Si faltan archivos, informa al usuario:
```
❌ No se encontró serverless-output/
   Ejecuta primero: python <SKILLS_DIR>/skill-02-persistence/scripts/generate_persistence.py
                    python <SKILLS_DIR>/skill-03-strangler/scripts/generate_strangler.py
                    python <SKILLS_DIR>/skill-04-uploads/scripts/generate_uploads.py
```

### Paso 2 — Ejecutar el validador

Ejecuta el script desde la raíz del workspace:

```bash
python <SKILL_DIR>/scripts/validate_infrastructure.py --manifest <ruta_manifest> --generate all
```

Opciones:
- `--output <directorio>`: carpeta de los reportes (por defecto `<workspace>/serverless-output/validation/`).
- `--workspace <directorio>`: raíz del workspace, la carpeta que contiene `serverless-output/` (por defecto, la carpeta que contiene a la del manifiesto, como en `monolith/migration-manifest.json`).
- `--generate {observability,operations,all}`: antes de validar, y en la misma ejecución, genera la observabilidad (`observability`), la operación (`operations`) o las dos (`all`) bajo `serverless-output/`. Sin esta opción solo valida.
- `--verbose`: muestra el detalle de cada validación.

Programas externos (se buscan en el `PATH`): `cfn-lint` es obligatorio y `sam` es opcional.

Códigos de salida:

| Código | Significado |
|---|---|
| 0 | Sin errores. Las advertencias de cfn-lint se informan pero no cambian el código |
| 1 | Manifiesto inexistente, ilegible o incompleto |
| 2 | Validación con errores: no desplegar |
| 3 | No verificado: falta cfn-lint |

El script escribe en `validation/` el reporte JSON, el reporte Markdown, el checklist de despliegue y el análisis de brechas (`gap-coverage.json`), y con `--generate` crea además `observability/` y `operations/`. La lista exacta está en «Output generado».


**Duración.** La validación ejecuta `cfn-lint` sobre todas las plantillas y `sam validate --lint` sobre las plantillas SAM, y el script no escribe nada en la consola mientras lo hace: tarda unos minutos (`cfn-lint` tiene un límite de 900 s). Ejecuta el validador **una sola vez** y espera a que termine. No lo relances ni abras otra ejecución mientras corre: varias ejecuciones a la vez escriben en las mismas carpetas de salida y pueden dejar la terminal sin responder.

### Paso 3 — Presentar el resumen al desarrollador

Presenta la siguiente información de forma estructurada, tomada de `validation/validation-report.json` y `validation/gap-coverage.json`:

1. **Estado general:** `deployment_ready` y el código de salida. `deployment_ready` es verdadero solo si todos los pasos de validación ejecutados pasaron; no depende del estado de las brechas.
2. **Pasos de validación** (`steps`), cada uno `aprobado`, `no ejecutado`, `no verificado` o `inválido`:
   - las seis plantillas esperadas: `template-vpc.yaml`, `template-rds.yaml`, `template-api-gateway.yaml`, `template-authorizer.yaml`, `template-s3.yaml` y `template-presigned-lambda.yaml`;
   - `cfn-lint` sobre todas las plantillas YAML de `serverless-output/`, con cada Error (regla, línea y mensaje);
   - `sam validate --lint`, o «no ejecutado» si no está `sam`;
   - el código Lambda generado (`lambda_handler`, sintaxis y dependencias declaradas).
   Lista también los pasos no ejecutados (`not_executed`).
3. **Cobertura por endpoint:** cuatro verificaciones separadas (ruta en la fase final, función de cómputo definida, autorización conforme a `auth_required` y anti-patrones críticos resueltos). Los endpoints con transformación arquitectónica se cuentan aparte: en el monolito de referencia son 28 directos y 1 con transformación.
4. **Estado de las 14 brechas** (el de `gap-coverage.json`, sin cambiarlo), con su evidencia:
   - GAP-02 (Upload de archivos, cambio de contrato de la API): `parcial` (cobertura prevista)
   - GAP-03 (Revocación de tokens, seguridad fail-open): `parcial` (cobertura prevista; exige una decisión humana)
   - GAP-07 (Infraestructura stateful: RDS y Redis; el connection pooling es RDS Proxy): `parcial` (cobertura prevista)
   - GAP-03 y GAP-14 llegan como máximo a `parcial`; las demás, con el estado que informe el script.
5. **Observabilidad y operación** (si se usó `--generate`): los umbrales de alarma y la retención de logs son parámetros de `observability/template-observability.yaml`, con sus valores por defecto en `observability/OBSERVABILITY_GUIDE.md`. Advierte que el Validador no ejecuta las pruebas de `operations/tests/`, ni `operations/seed_dev_data.py`, ni `sam local`: los ejecuta el desarrollador.
6. **Checklist:** `validation/deployment-checklist.md` lleva los comandos de despliegue con su plantilla y `--capabilities CAPABILITY_IAM`, y prueba `GET /upload-url`.


### Paso 4 — Guiar próximos pasos

Informa al usuario sobre las acciones recomendadas:

```markdown
## 🚀 Próximos Pasos

### Si la validación fue exitosa (✅):

1. **Revisar deployment-checklist.md**
   - Verificar cada item antes de desplegar

2. **Desplegar en el orden de `validation/deployment-checklist.md`:** persistencia (VPC y RDS), después el authorizer y el API Gateway del Skill 03 y por último el bucket y la función de uploads del Skill 04. Cada comando del checklist indica su plantilla y sus capacidades.


3. **Probar endpoints migrados:**
   - Usa Postman/Insomnia para tests E2E
   - Verifica logs en CloudWatch

### Si hubo warnings (⚠️):

1. **Revisar validation-report.md** para ver los warnings
2. **Decidir si son bloqueantes** o pueden ignorarse
3. **Regenerar templates si es necesario**

### Si hubo errores (❌):

1. **Leer validation-report.md** para ver los errores específicos
2. **Regenerar el template problemático:**
   ```bash
   python <SKILLS_DIR>/skill-0X-<nombre>/scripts/generate_<nombre>.py --manifest <manifest>
   ```
3. **Volver a validar**
```

---

## Prerrequisitos

- Python 3.9 o superior; el Validador usa únicamente módulos de la biblioteca estándar de Python
- **cfn-lint** instalado y en el `PATH` (obligatorio; sin él el resultado es «no verificado» y el código de salida es 3)
- **AWS SAM CLI** (`sam`) en el `PATH` (opcional; sin él `sam validate --lint` queda «no ejecutado»)
- **migration-manifest.json** generado por el Skill 01
- **serverless-output/** con las plantillas generadas por los Skills 02 a 04


---

## Output generado

### Estructura de directorios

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

## Integración con otros Skills

### ⬅️ Consume desde Skill 01:
- `migration-manifest.json`: total de endpoints, anti-patterns, gaps

### ⬅️ Consume desde Skill 02:
- Las plantillas de `persistence/` (VPC, RDS y SSM) y los modelos adaptados, que usa `operations/seed_dev_data.py`

### ⬅️ Consume desde Skill 03:
- Las plantillas de `strangler/` (`template-api-gateway.yaml`, `template-authorizer.yaml`, `phases/` y `rollback/`) y el código del authorizer

### ⬅️ Consume desde Skill 04:
- Las plantillas de `uploads/` (`template-s3.yaml` y `template-presigned-lambda.yaml`) y el código de la función prefirmada

### ➡️ Produce para:
- **CI/CD Pipelines:** `validation-report.json` y el código de salida (0 a 3)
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

## Referencias

- [CloudFormation Template Anatomy](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/template-anatomy.html)
- [SAM CLI Validate](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-validate.html)
- [CFN-Lint](https://github.com/aws-cloudformation/cfn-lint) — Linter de plantillas de CloudFormation; el Validador lo ejecuta como programa externo


---

**Autor:** Luis Gerardo Sánchez Ordóñez  
**Proyecto:** Trabajo de Grado — Maestría en Ingeniería de Software  
**Institución:** Pontificia Universidad Javeriana Cali  
**Director:** Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
