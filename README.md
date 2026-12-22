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

| # | Carpeta | Qué hace | Script (líneas) | Pruebas |
|---|---|---|---|---|
| 1 | `skill-01-analyzer` | Analiza el monolito con AST y genera `migration-manifest.json` | 2.388 | 74 |
| 2 | `skill-02-persistence` | VPC, Aurora Serverless v2, RDS Proxy; avisa de funciones SQLite no portables | 1.107 | 14 |
| 3 | `skill-03-strangler` | API Gateway, Lambda Authorizer JWT, tabla DynamoDB de revocación, plan por fases | 992 | 50 |
| 4 | `skill-04-uploads` | Bucket S3 y Lambda de POST firmado para reemplazar el guardado en disco | 1.073 | 52 |
| 5 | `skill-05-validator` | Valida la salida de los Skills 2 a 4 y genera la lista de verificación | 740 | 6 |

Las pruebas (`python -m pytest`) validan las plantillas con `cfn-lint`, ejecutan el código Lambda generado y
comprueban el formato de los `SKILL.md` con el validador oficial del estándar.

Estado de los defectos conocidos y de lo corregido tras la revisión:
[`docs/CORRECCIONES_POST_VALIDACION.md`](docs/CORRECCIONES_POST_VALIDACION.md).
Resultados del experimento: [`experiment/treatment-3/EXECUTION_REPORT.md`](experiment/treatment-3/EXECUTION_REPORT.md).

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

# 5. Validar -> serverless-output/validation/
python skills/skill-05-validator/scripts/validate_infrastructure.py --manifest monolith/migration-manifest.json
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

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

`requirements-dev.txt` solo se necesita para las pruebas; los Skills en sí no tienen dependencias.

## Servicios AWS objetivo

Lambda · API Gateway · Aurora Serverless v2 · RDS Proxy · DynamoDB · S3 · CloudWatch · SSM Parameter Store ·
VPC. La infraestructura se genera como plantillas CloudFormation y SAM.

## Investigador

**Luis Gerardo Sánchez Ordóñez**  
Maestría en Ingeniería de Software — Pontificia Universidad Javeriana Cali  
Director: Juan Gabriel Quintero Barbosa (Head Solutions Architecture, AWS Colombia)

## Licencia

MIT — Publicado como código abierto para la comunidad de Kiro.
