# Sesión 12.1: Skill 03 en Kiro IDE

Registro de la sesión de prueba del Skill 03 (FAS-3, R25.4). La ejecutó el usuario en el mismo equipo y el mismo proyecto de las sesiones 6.1 y 9.1, sin los Skills ni el repositorio de desarrollo. Este archivo conserva lo que mostró Kiro. Las rutas locales se sustituyeron por `<proyecto>` (carpeta del proyecto) y `~` (carpeta del usuario), el eco repetido del terminal se omitió, y el formato (árbol de archivos, tablas y bloque de comandos de despliegue) que el documento de Word había perdido se restauró.

## Datos de la sesión

| Campo | Valor |
|-------|-------|
| Fecha | 2026-12-21 |
| Versión de Kiro | 1.7.61 (user setup), Kiro Agent 0.66.172. El usuario no informó ningún cambio respecto a las sesiones anteriores (datos completos en `docs/sesiones-kiro/sesion-6.1-skill-01.md`) |
| Prompt | `Genera la coexistencia Strangler Fig con el Skill 03` |
| Activación | automática: Kiro cargó el Skill (`Loaded skill: skill-03-strangler`) sin que el usuario escribiera `/skill-03-strangler` |
| Proyecto | el de las sesiones 6.1 y 9.1, con `monolith/migration-manifest.json` generado en la 6.1 |
| Ubicación del Skill | carpeta global `~\.kiro\skills\skill-03-strangler\` (la ruta que usó el comando), igual que los Skills de las sesiones anteriores |
| Versión de los Skills | rama `main`; el último commit del repositorio al momento de la sesión era `55c79d3` |
| Archivos producidos | 26 archivos bajo `serverless-output/strangler/`: `template-api-gateway.yaml`, `template-authorizer.yaml`, `routing-rules.json`, `DEPLOYMENT_GUIDE.md`, `authorizer/` (`lambda_function.py` y `requirements.txt`), `phases/` (`template-api-phase-1.yaml` a `template-api-phase-5.yaml`) y `rollback/` (15 plantillas `template-api-phase-<k>-without-<módulo>.yaml`). Se listaron los archivos modificados después del manifiesto de la sesión 6.1: aparecieron estos 26 y los 16 de la sesión 9.1, y ningún otro |
| Créditos y tiempo | 0.6 créditos y 56 s, según el propio Kiro al final de la respuesta |

## Verificación frente a la tarea 12.1

| Criterio | Resultado |
|----------|-----------|
| El Skill se activa | Sí, por activación automática. Antes de ejecutar, Kiro buscó el manifiesto en el espacio de trabajo |
| Tabla de fases | Sí: fases 0 a 5, con plantilla, módulo migrado, endpoints públicos y protegidos y destino |
| Plantilla de la fase 0 con el login público | Sí. Kiro la resumió como «5 públicos / 24 protegidos» y no nombró el login; en la plantilla generada el método del login lleva `AuthorizationType: NONE` |
| Plantillas de las fases 1 a N y de rollback | Sí: 5 plantillas de fase y 15 de rollback (1 + 2 + 3 + 4 + 5) |
| Declaración del modo de falla | Sí: fail-open por defecto y `RevocationFailMode=closed` para fail-closed |
| No se genera pipeline | Correcto: no hay ningún archivo de pipeline entre los 26. Kiro no lo declaró en su resumen; la guía generada sí lo dice |

El agente de desarrollo regeneró la salida del Skill 03 sobre el mismo manifiesto y comparó el resumen de Kiro con ella. Coinciden los 26 archivos, las 6 fases (0 a 5) con los módulos migrados en cada una y los endpoints públicos y protegidos por módulo (auth 2 y 3, clientes 0 y 6, servicios 3 y 3, reportes 0 y 5, transacciones 0 y 7; en total 5 y 24). También coinciden el contrato de la tabla de revocación (`token_jti`, `expires_at` y el TTL), el parámetro `RevocationFailMode`, el parámetro `AuthorizerResultTtlInSeconds` y la ausencia de una ruta `/health` en el monolito de referencia.

## Observaciones

1. **Orden de despliegue resumido.** El bloque de comandos de despliegue de Kiro es un resumen suyo de la guía. Los comandos completos están en `DEPLOYMENT_GUIDE.md` y no se cotejaron línea por línea.
2. **Dos puntos que Kiro no nombró.** No dijo de forma explícita que el login queda público en la fase 0 ni que el Skill no genera ningún pipeline. Ambos se cumplen en la salida generada.
3. **Avisos honestos.** Kiro señaló que el monolito de referencia no cumple el contrato de revocación (guarda los tokens en memoria), que no tiene la ruta `/health` que usa la comprobación del NLB, que el rollback elimina una salida exportada y que CORS no está incluido, y que GAP-03 y GAP-08 quedan en estado parcial. Todo coincide con la documentación del Skill.
4. **Eco del terminal.** El terminal repitió cada comando carácter a carácter mientras se escribía. Es un efecto del terminal y no del Skill.

## Transcripción

**Usuario:** Genera la coexistencia Strangler Fig con el Skill 03

**Kiro:** (1 tool call) Loaded skill: skill-03-strangler

**Kiro:** Ahora verifico el estado del workspace para asegurarme de que el migration-manifest.json del Skill 01 existe.

**Kiro:** (3 tool calls)

Buscar migration-manifest.json en el workspace:

```text
Get-ChildItem -Path "<proyecto>" -Recurse -Filter "migration-manifest.json" | Select-Object FullName

FullName
--------
<proyecto>\monolith\migration-ma...
```

Obtener la ruta completa del manifiesto:

```text
Get-ChildItem -Path "<proyecto>" -Recurse -Filter "migration-manifest.json" | Select-Object -ExpandProperty FullName

<proyecto>\monolith\migration-manifest.json
```

Listar la estructura del workspace:

```text
Get-ChildItem -Path "<proyecto>" -Directory | Select-Object Name

Name
----
monolith
serverless-output
```

**Kiro:** Manifiesto encontrado. Ejecuto el generador del Skill 03.

**Kiro:** (1 tool call) Generar infraestructura Strangler Fig desde el manifiesto:

```text
python "~\.kiro\skills\skill-03-strangler\scripts\generate_strangler.py" `
  --manifest "<proyecto>\monolith\migration-manifest.json" `
  --output "<proyecto>\serverless-output\strangler"

📖 Cargando manifest desde: <proyecto>\monolith\migration-manifest.json
✅ Manifest cargado exitosamente
   Total endpoints: 29
   Fases de migración: 5
📁 Directorio de salida: <proyecto>\serverless-output\strangler
🏗  Generando templates de infraestructura...
   ✅ template-api-gateway.yaml (fase 0: todo al monolito)
   ✅ phases/ (5 plantillas de API, fases 1 a 5)
   ✅ rollback/ (15 plantillas de rollback, una por fase y módulo migrado)
   ✅ template-authorizer.yaml
   ✅ authorizer/ (Lambda code)
   ℹ  Ningún endpoint del manifiesto requiere Fargate ni App Runner (0 endpoints con compute_target = fargate o app_runner): se omiten compute/template-fargate.yaml y compute/template-app-runner.yaml.
   ✅ routing-rules.json (6 fases, versión 1.1.0)
   ✅ DEPLOYMENT_GUIDE.md
✨ Generación completada exitosamente!
📦 Archivos generados:
   - template-api-gateway.yaml    (API Gateway de la fase 0 + VPC Link + NLB)
   - template-authorizer.yaml     (Lambda Authorizer + DynamoDB)
   - phases/                        (5 plantillas de API, fases 1 a 5)
   - rollback/                      (15 plantillas de rollback por módulo)
   - routing-rules.json           (6 fases de migración)
   - authorizer/                  (Código Lambda Authorizer)
   - DEPLOYMENT_GUIDE.md          (guía de despliegue)
🔐 IMPORTANTE:
   El JWT secret debe ser el MISMO del monolito (JWT_SECRET_KEY). La guía explica
   cómo guardarlo en SSM Parameter Store; este Skill no lo escribe en ningún archivo.
   El código de las funciones Lambda de los módulos lo aporta el desarrollador (el Skill no lo genera).
🚀 Siguiente paso:
   cd <proyecto>\serverless-output\strangler
   # Revisar templates y seguir DEPLOYMENT_GUIDE.md
```

**Kiro:** Generación exitosa. Leo el routing-rules.json y la guía para preparar el resumen.

**Kiro:** (2 tool calls) Read File: routing-rules.json, Read File: DEPLOYMENT_GUIDE.md

**Kiro:** Tengo toda la información. Aquí está el resumen estructurado de lo generado:

### ✅ Skill 03 — Orquestador Strangler Fig completado

Los archivos están en serverless-output/strangler/. Se generaron 26 archivos sin ningún error.

#### 📦 Archivos generados

```text
serverless-output/strangler/
├── template-api-gateway.yaml        ← Fase 0: todo al monolito (VPC Link + NLB)
├── template-authorizer.yaml         ← Lambda Authorizer + tabla DynamoDB de revocación
├── authorizer/
│   ├── lambda_function.py
│   └── requirements.txt
├── phases/
│   ├── template-api-phase-1.yaml    ← Fase 1: auth → Lambda
│   ├── template-api-phase-2.yaml    ← Fase 2: auth + clientes → Lambda
│   ├── template-api-phase-3.yaml    ← Fase 3: + servicios → Lambda
│   ├── template-api-phase-4.yaml    ← Fase 4: + reportes → Lambda
│   └── template-api-phase-5.yaml    ← Fase 5: + transacciones → Lambda
├── rollback/                        ← 15 plantillas (una por par fase/módulo)
├── routing-rules.json               ← Destino de cada endpoint en cada fase
└── DEPLOYMENT_GUIDE.md
```

No se generó compute/ porque ningún endpoint del manifiesto usa fargate ni app_runner.

#### 🔄 Fases de migración (29 endpoints, 5 públicos / 24 protegidos)

| Fase | Plantilla | Módulo que se migra | Públicos | Protegidos | Destino del módulo |
|------|-----------|---------------------|----------|------------|--------------------|
| 0 | template-api-gateway.yaml | ninguno (línea base) | 5 | 24 | monolito |
| 1 | template-api-phase-1.yaml | auth | 2 | 3 | 5 → Lambda |
| 2 | template-api-phase-2.yaml | clientes | 0 | 6 | 6 → Lambda |
| 3 | template-api-phase-3.yaml | servicios | 3 | 3 | 6 → Lambda |
| 4 | template-api-phase-4.yaml | reportes | 0 | 5 | 5 → Lambda |
| 5 | template-api-phase-5.yaml | transacciones | 0 | 7 | 7 → Lambda |

Avanzar de fase es un solo sam deploy sobre el mismo stack $ENVIRONMENT-api. La guía trae el comando completo para cada fase.

#### 🔐 Authorizer y contrato de revocación

El authorizer valida firma HS256, algoritmo y exp, luego consulta DynamoDB. Para que el logout revoque tokens, la aplicación debe escribir en la tabla <ENTORNO>-token-blacklist con estos atributos exactos:

| Atributo | Tipo | Rol | Contenido |
|----------|------|-----|-----------|
| token_jti | String | clave de partición | claim jti del token |
| expires_at | Number | TTL | expiración en segundos desde epoch |

⚠️ El monolito de referencia no cumple este contrato — guarda tokens revocados en memoria (_tokens_revocados). Adaptarlo es trabajo del desarrollador (GAP-03 queda en estado parcial).

#### ⚡ Modo de falla (fail-open por defecto)

Si DynamoDB no responde, el authorizer permite el token y registra el error. El riesgo es que se acepten tokens revocados con firma y expiración válidas durante una caída de DynamoDB. Para cambiar a fail-closed (negar todo el tráfico autenticado si DynamoDB no responde), despliega el authorizer con RevocationFailMode=closed.

La firma, el algoritmo y la expiración se validan siempre antes de consultar la tabla, en cualquier modo.

#### ⏱️ Retraso de revocación

La caché del authorizer tiene TTL de 300 segundos por defecto. Un token revocado sigue aceptándose durante ese tiempo. Con AuthorizerResultTtlInSeconds=0 la revocación es inmediata, pero cada petición llama a Lambda y a DynamoDB.

#### 🚀 Orden de despliegue

```bash
export AWS_REGION=<REGION>
export ENVIRONMENT=<ENTORNO>
export LAMBDA_CODE_BUCKET=<BUCKET>
```

1. Stacks del Skill 02 — VPC → RDS → SSM
2. Secreto JWT en SSM (el mismo JWT_SECRET_KEY del monolito, nunca en archivos):

```bash
aws ssm put-parameter --name "/$ENVIRONMENT/jwt-secret" \
  --value "$JWT_SECRET_KEY" --type SecureString --overwrite
```

3. Authorizer — sam deploy --template-file template-authorizer.yaml --stack-name $ENVIRONMENT-authorizer --resolve-s3
4. Fase 0 — sam deploy --template-file template-api-gateway.yaml --stack-name $ENVIRONMENT-api
5. Registrar IP del monolito en el grupo de destino <ENTORNO>-monolith-tg del NLB
6. Fases 1–5 cuando el código de cada módulo esté en S3

#### ⚠️ Tres puntos operativos a tener en cuenta

- Ruta /health del NLB: el monolito de referencia no la tiene. Hay que añadirla al monolito o ajustar la comprobación en la plantilla (a TCP, por ejemplo), o los destinos quedarán no saludables.
- Rollback y exportaciones: devolver un módulo al monolito elimina la salida exportada <ENTORNO>-<Modulo>FunctionName. CloudFormation impide eso si otro stack la importa (por ejemplo el futuro stack del Skill 05).
- CORS no incluido: si el frontend corre en un origen distinto, hay que añadir los encabezados CORS manualmente (GAP-08 queda parcial).

Advertencia de revisión profesional: un profesional debe revisar los permisos de IAM, los costos, la configuración de CORS y los mecanismos de autenticación antes de aplicar estas plantillas en producción.

Est. Credits Used: 0.6
Elapsed time: 56s