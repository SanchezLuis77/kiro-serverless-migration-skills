# Kiro Serverless Migration Skills

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Skills](https://img.shields.io/badge/skills-5%2F5-brightgreen.svg)](#skills-desarrollados)
[![Estándar](https://img.shields.io/badge/agentskills.io-validado-blue.svg)](#cómo-instalarlos-en-otro-kiro)

**Trabajo de Grado — Maestría en Ingeniería de Software**  
Pontificia Universidad Javeriana Cali

---

## Descripción

Conjunto de cinco Agent Skills para Kiro IDE que reducen las brechas de automatización en la migración de
aplicaciones monolíticas Flask a arquitecturas serverless en AWS. Cada Skill es una carpeta con un `SKILL.md`
(estándar [agentskills.io](https://agentskills.io/specification)) y un script en Python que usa solo la
biblioteca estándar.

Los Skills **generan archivos** (plantillas CloudFormation/SAM, código de Lambdas, guías de despliegue y
reportes). **No despliegan nada en AWS ni modifican el código de la aplicación.**

## Motivación

Experimento empírico preliminar sobre un monolito Flask (5 módulos, 29 endpoints, 5 tablas SQLite):

| Herramienta | Cobertura funcional | Gaps documentados |
|---|---|---|
| Claude (Anthropic) | ~18 % | 78 gaps |
| Kiro sin Skills | ~62 % | 14 gaps (~37-40 días-persona) |
| **Kiro + Skills (objetivo)** | **> 85 %** | **Reducción ≥ 60 %** |

---

## Skills desarrollados

| # | Carpeta | Qué hace y qué genera | Script (líneas) | Pruebas |
|---|---|---|---|---|
| 1 | `skill-01-analyzer` | Analiza el monolito con AST y genera `migration-manifest.json`: destino de cómputo por endpoint, patrón de diseño recomendado (capas simples o arquitectura hexagonal), anti-patrones y secuencia de migración | 2.810 | 230 |
| 2 | `skill-02-persistence` | VPC, Aurora Serverless v2, RDS Proxy y parámetros SSM; copias adaptadas de los modelos SQLAlchemy (`db-layer/`), entorno Alembic con la revisión inicial del esquema (`alembic/`) e informe de funciones SQL no portables | 3.157 | 313 |
| 3 | `skill-03-strangler` | API Gateway, Lambda Authorizer JWT, tabla DynamoDB de revocación, plantillas por fases (`phases/`) y de rollback por módulo (`rollback/`), y reglas de enrutamiento | 3.071 | 591 |
| 4 | `skill-04-uploads` | Bucket S3 y Lambda de POST firmado para reemplazar el guardado en disco, guía de migración del cliente y evaluación de estrategias de almacenamiento (`STORAGE_STRATEGY_EVALUATION.md`) | 2.074 | 261 |
| 5 | `skill-05-validator` | Valida la salida de los Skills 2 a 4 (reporte, lista de verificación y cobertura de brechas) y, con `--generate`, la observabilidad (alarmas, tableros y filtros de métricas de CloudWatch) y la operación (eventos de prueba, datos de desarrollo, pruebas generadas y entorno local) | 4.696 | 488 |

Las líneas son las de los scripts de cada Skill; las pruebas son las que `pytest` recolecta en la carpeta de cada Skill. La suite completa tiene 3.156 (con las de `skills/_test_support/` y `experiment/`): 3.153 pasan, 2 se omiten con motivo y 1 es un `xfail` esperado.

Las pruebas (`python -m pytest`) validan las plantillas con `cfn-lint`, ejecutan el código Lambda generado y
comprueban el formato de los `SKILL.md` con el validador oficial del estándar.

Estado de los defectos conocidos y de lo corregido tras la revisión:
[`docs/CORRECCIONES_POST_VALIDACION.md`](docs/CORRECCIONES_POST_VALIDACION.md).
### Resultados de la evaluación

Informe completo: [`experiment/EVALUATION_REPORT.md`](experiment/EVALUATION_REPORT.md). Cómo reproducirlo: [`experiment/REPRODUCIR.md`](experiment/REPRODUCIR.md).

| Métrica | Umbral | Resultado de T3 (con Skills) | Veredicto |
|---|---|---|---|
| MET-1 cobertura funcional | más de 85 % (25 de 29 endpoints) | 23 de 29 (79,3 %) | no cumple |
| MET-2 esfuerzo residual | reducción de al menos 60 % | 67,0 % (12,125 días-persona frente a 36,75 del Baseline) | cumple |
| MET-3 desplegabilidad | más de 80 % | Medición 1: 45 de 169 recursos (26,6 %). Medición 2: 167 de 169 (98,8 %) | La medición 1 no cumple; la 2 cumple |

El Baseline entregado cubre 0 de 29 endpoints en MET-1 y, medido en un entorno común con la misma infraestructura, 23 de 29 igual que T3. En MET-3 el Baseline no tiene tasa medida (`no aplicable`): el Serverless Framework 3.40.0 no encontró el plugin `serverless-python-requirements` y no se modificó el Baseline para que empaquetara. Ningún Skill genera handlers de negocio: T3 usó los del Baseline sin editarlos. La medición 1 usó un plan de despliegue que no pasó `MonolithURL`, aunque la guía del Skill 03 lo pide; la medición 2 siguió la guía, sobre las mismas plantillas, y se hizo conociendo el resultado de la primera. El informe presenta las dos y no elige entre ellas. Las cifras y los umbrales del anteproyecto no se cambiaron para ajustar los resultados.

Informe de la ejecución preliminar del tratamiento 3: [`experiment/treatment-3/EXECUTION_REPORT.md`](experiment/treatment-3/EXECUTION_REPORT.md).

---

## Cómo ejecutarlos manualmente

Solo hace falta **Python 3.9 o superior**. Los scripts no tienen dependencias externas y no necesitan
credenciales de AWS.

```bash
git clone https://github.com/SanchezLuis77/kiro-serverless-migration-skills.git
cd kiro-serverless-migration-skills
```

Ejecuta los scripts **en este orden**, desde la raíz del proyecto donde está tu monolito Flask
(aquí, `monolith/`). El Skill 5 busca lo que generan los Skills 2 a 4, por eso van antes.

```bash
# 1. Analizar el monolito -> monolith/migration-manifest.json
python skills/skill-01-analyzer/scripts/analyze_monolith.py --path monolith

# 2-4. Generar la infraestructura -> serverless-output/<persistence|strangler|uploads>/
python skills/skill-02-persistence/scripts/generate_persistence.py --manifest monolith/migration-manifest.json --monolith monolith
python skills/skill-03-strangler/scripts/generate_strangler.py     --manifest monolith/migration-manifest.json
python skills/skill-04-uploads/scripts/generate_uploads.py         --manifest monolith/migration-manifest.json --bucket-name mi-bucket

# 5. Validar -> serverless-output/validation/ (con --generate all, también serverless-output/observability/ y serverless-output/operations/)
python skills/skill-05-validator/scripts/validate_infrastructure.py --manifest monolith/migration-manifest.json --generate all
```

Convenciones que debes respetar para que el Skill 5 encuentre los archivos: el manifiesto queda en
`<monolito>/migration-manifest.json` y las salidas en `serverless-output/`.

Cada script acepta `--help`. El Skill 4 sale con código 2 si el monolito no tiene subida de archivos a disco.

> **JWT secret.** El Skill 3 no genera ni escribe el secreto: debe ser el mismo `JWT_SECRET_KEY` del monolito y
> se entrega por SSM Parameter Store. La guía generada (`serverless-output/strangler/DEPLOYMENT_GUIDE.md`)
> explica cómo.

---

## Cómo instalarlos en otro Kiro

Un Skill es una carpeta con un `SKILL.md`. Kiro lo carga desde una de estas ubicaciones
([documentación oficial](https://kiro.dev/docs/skills/)):

| Ubicación | Alcance |
|---|---|
| `<tu-proyecto>/.kiro/skills/<skill>/` | Solo ese proyecto (se puede versionar con git para el equipo) |
| `~/.kiro/skills/<skill>/` | Todos tus proyectos |

### Opción A — Copiar las carpetas

```bash
# Dentro del proyecto donde quieres usarlos:
mkdir -p .kiro/skills
cp -r <ruta-a-este-repo>/skills/skill-0* .kiro/skills/
```

Copia las carpetas completas (`SKILL.md` y `scripts/`). No hace falta copiar nada más del repositorio.

### Opción B — Desde el panel de Kiro

*Agent Steering & Skills* → **+** → **Import a skill**, y elige **desde una carpeta** o **desde una URL de
repositorio**. La URL debe apuntar a la carpeta de **un** Skill (por ejemplo
`https://github.com/SanchezLuis77/kiro-serverless-migration-skills/tree/main/skills/skill-01-analyzer`),
no a la raíz del repositorio. Se importan uno por uno y quedan en la carpeta global `~/.kiro/skills/` del usuario, no en `.kiro/skills/` del proyecto (así quedaron en las cinco sesiones de prueba), por lo que no aparecen en el explorador de archivos del proyecto.

### Cómo se activan

- **Automáticamente:** Kiro compara tu petición con la `description` de cada Skill, que incluye las frases que
  lo activan, por ejemplo *"analizar monolito"* o *"migrar uploads"*.
- **Con un comando:** escribe `/skill-01-analyzer`, `/skill-02-persistence`, etc. en el chat.

Una petición razonable para empezar: *"Analiza el monolito Flask de `monolith/` con el Skill 01"*.

### Qué esperar y qué no

- El agente ejecuta los scripts con `python <carpeta-del-skill>/scripts/...` desde la raíz de tu proyecto.
  Necesita **Python 3.9+** instalado.
- Los Skills **no dependen de este repositorio**: se comprobó ejecutando la cadena completa desde
  `.kiro/skills/` en un proyecto vacío (`skills/_test_support/test_skill_format.py`).
- El formato de los cinco `SKILL.md` pasa el validador de referencia del estándar (`skills-ref`).
  Eso no sustituye probarlos en tu Kiro: la activación automática depende de cómo Kiro interprete la
  descripción. Se probaron en una instalación de Kiro distinta a la de desarrollo (Kiro 1.7.61, en otro equipo, con los cinco Skills instalados en la carpeta global): los cinco se activaron solos y generaron lo esperado. Las sesiones están en `docs/SESIONES_KIRO.md` y `docs/sesiones-kiro/`. Con otras versiones de Kiro no se ha probado.

---

## Estructura del proyecto

```
├── .kiro/
│   ├── steering/       # Contexto del agente para todo el proyecto
│   ├── hooks/          # Verificaciones automáticas (formato de SKILL.md, etc.)
│   └── specs/          # Especificaciones de cada artefacto
├── monolith/           # Aplicación Flask monolítica de referencia
├── skills/             # Los 5 Agent Skills
│   ├── skill-01-analyzer/      # SKILL.md + scripts/
│   ├── skill-02-persistence/
│   ├── skill-03-strangler/
│   ├── skill-04-uploads/
│   ├── skill-05-validator/
│   └── _test_support/          # Utilidades de prueba compartidas
├── experiment/         # Experimento comparativo (T3) y su despliegue
├── evaluation/         # Scripts y resultados del experimento comparativo
└── docs/               # Documentación académica y registro de correcciones
```

## Desarrollo y pruebas

Las pruebas usan **Python 3.11**. Las de PostgreSQL necesitan **Docker Desktop iniciado** (comprueba `docker ps`); con el motor apagado esas pruebas se omiten y lo dicen. En **PowerShell 5**, borra antes las variables de codificación en cada ventana nueva.

```powershell
python -m pip install -r requirements-dev.txt
Remove-Item Env:PYTHONIOENCODING,Env:PYTHONUTF8 -ErrorAction SilentlyContinue
python -m pytest
```

`requirements-dev.txt` solo se necesita para las pruebas; los Skills en sí no tienen dependencias. El flujo `Validate Skills` de GitHub Actions ejecuta la misma suite en Linux (con PostgreSQL), en Windows y por Skill.

### Restricciones de compatibilidad

- Solo monolitos **Python con Flask y SQLAlchemy**.
- Solo **AWS** (sin multi-nube).
- Los Skills **no refactorizan** la lógica de negocio ni **migran datos de producción**: generan archivos de infraestructura, guías y plantillas.

## Servicios AWS objetivo

Lambda · API Gateway · Aurora Serverless v2 · RDS Proxy · DynamoDB · S3 · CloudWatch · SSM Parameter Store ·
VPC. La infraestructura se genera como plantillas CloudFormation y SAM.

## Investigador

**Luis Gerardo Sánchez Ordóñez**  
Maestría en Ingeniería de Software — Pontificia Universidad Javeriana Cali  
Director: Juan Gabriel Quintero Barbosa (Head Solutions Architecture, AWS Colombia)

## Licencia

MIT — Publicado como código abierto para la comunidad de Kiro.
