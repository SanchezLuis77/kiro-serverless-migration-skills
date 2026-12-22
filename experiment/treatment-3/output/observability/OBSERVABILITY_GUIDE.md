# Guía de observabilidad (Skill 05)

ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.

NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.

Esta guía acompaña a `template-observability.yaml`, la plantilla AWS SAM que el Skill 05 genera con `--generate observability` a partir de las plantillas de los Skills 02 a 04: alarmas de CloudWatch, grupos de logs con retención, filtros de métricas, tableros y un tema SNS para las alarmas (R17). Esta plantilla no modifica el código de los handlers ni las plantillas de las funciones (ALC-X) y no crea roles IAM.

## Qué crea la plantilla

- Por función Lambda: tres alarmas de `AWS/Lambda` (`Errors`, `Throttles` y `Duration` p95), un grupo de logs `/aws/lambda/<función>` con retención y un filtro de métricas que cuenta las líneas de error (`?ERROR ?CRITICAL ?Traceback`) en el espacio de nombres `LogMetricsNamespace`.
- Del API: alarmas `5XXError` y `Latency` p95 de `AWS/ApiGateway` con las dimensiones `ApiName` y etapa. Las métricas de un REST API no usan `ApiId`: el export `ApiId` se importa con `Fn::ImportValue` y se cita en la descripción de las alarmas.
- De la capa de datos: `DatabaseConnections` del RDS Proxy (`ProxyName`) y `ServerlessDatabaseCapacity` de Aurora (`DBClusterIdentifier`); ambos nombres son el primer segmento de los exports `DBProxyEndpoint` y `DBClusterEndpoint`.
- Un tablero por módulo (`<Módulo>Dashboard`) y un tablero de plataforma (`PlatformDashboard`) con el API, la base de datos y las funciones de apoyo.
- Un tema SNS (`AlertTopic`) que recibe todas las alarmas y una suscripción de correo que solo se crea si `AlertEmail` no está vacío.

## Cobertura

| Función | Plantilla de origen | Nombre de la función | Tablero | Grupo de logs |
| --- | --- | --- | --- | --- |
| `AuthFunction` | `strangler/phases/template-api-phase-5.yaml` | export `${EnvironmentName}-AuthFunctionName` | `AuthDashboard` | `AuthLogGroup` |
| `ClientesFunction` | `strangler/phases/template-api-phase-5.yaml` | export `${EnvironmentName}-ClientesFunctionName` | `ClientesDashboard` | `ClientesLogGroup` |
| `ReportesFunction` | `strangler/phases/template-api-phase-5.yaml` | export `${EnvironmentName}-ReportesFunctionName` | `ReportesDashboard` | `ReportesLogGroup` |
| `ServiciosFunction` | `strangler/phases/template-api-phase-5.yaml` | export `${EnvironmentName}-ServiciosFunctionName` | `ServiciosDashboard` | `ServiciosLogGroup` |
| `TransaccionesFunction` | `strangler/phases/template-api-phase-5.yaml` | export `${EnvironmentName}-TransaccionesFunctionName` | `TransaccionesDashboard` | `TransaccionesLogGroup` |
| `AuthorizerFunction` | `strangler/template-authorizer.yaml` | `${EnvironmentName}-jwt-authorizer` | `PlatformDashboard` | `AuthorizerLogGroup` (en su plantilla) |
| `PresignedUrlFunction` | `uploads/template-presigned-lambda.yaml` | `upload-presigned-url-${PresignedUrlEnvironment}` | `PlatformDashboard` | `PresignedUrlLogGroup` |

## Parámetros: umbrales y retención

Los acuerdos de nivel de servicio del negocio no están en el código fuente: los valores por defecto son un punto de partida y se ajustan al desplegar con `--parameter-overrides`. Cada métrica tiene su propio umbral porque sus unidades difieren.

| Parámetro | Tipo | Valor por defecto | Uso |
| --- | --- | --- | --- |
| `EnvironmentName` | String | `taller` | Nombre del entorno; debe coincidir con el de los stacks de los Skills 02 a 04, porque los nombres de los exports empiezan por este valor |
| `AlertEmail` | String | (vacío) | Correo que recibe las alarmas (SNS envía un mensaje de confirmación); vacío no crea la suscripción |
| `LogRetentionDays` | Number | `14` | Días de retención de los grupos de logs que crea esta plantilla (valores que acepta CloudWatch Logs) |
| `LogMetricsNamespace` | String | `ServerlessMigration/Logs` | Espacio de nombres de las métricas personalizadas que producen los filtros de métricas |
| `ErrorsThreshold` | Number | `1` | Errores de una función en 5 minutos a partir de los cuales se activa la alarma de errores |
| `ThrottlesThreshold` | Number | `1` | Invocaciones limitadas por concurrencia en 5 minutos que activan la alarma de limitación |
| `DurationP95ThresholdMs` | Number | `5000` | Duración p95 de una función, en milisegundos, que activa la alarma de duración; ajústela al Timeout y al acuerdo de nivel de servicio |
| `Api5xxThreshold` | Number | `1` | Respuestas 5XX del API en 5 minutos que activan la alarma del API |
| `ApiLatencyP95ThresholdMs` | Number | `3000` | Latencia p95 del API, en milisegundos, que activa la alarma de latencia |
| `ProxyConnectionsThreshold` | Number | `80` | Conexiones abiertas en el RDS Proxy que activan la alarma; ajústelo al max_connections de la base |
| `AuroraCapacityThreshold` | Number | `1.5` | Capacidad de Aurora Serverless, en ACU, que activa la alarma; ajústela cerca del MaxCapacity configurado |
| `ApiStageName` | String | `prod` | Nombre de la etapa del API que miden las alarmas; debe coincidir con la etapa desplegada |
| `PresignedUrlEnvironment` | String | `dev` | Valor de Environment de la plantilla de la función PresignedUrl; se usa en su nombre |

## Despliegue

1. Despliegue primero los stacks de los Skills 02 a 04: esta plantilla importa sus exports con `Fn::ImportValue` (`<EnvironmentName>-<Módulo>FunctionName`, `ApiId`, `DBProxyEndpoint` y `DBClusterEndpoint`) y falla si no existen.
2. Despliegue este stack antes de la primera invocación de las funciones. Lambda crea su grupo de logs sola en la primera invocación y, si el grupo ya existe, el despliegue de esta plantilla falla porque intenta crearlo otra vez. Si ya existe, elimínelo (se pierden sus logs) o impórtelo al stack.
3. Despliegue con `EnvironmentName` igual al de los demás stacks:

```
sam deploy --template-file observability/template-observability.yaml --stack-name <nombre-del-stack> --resolve-s3 --parameter-overrides EnvironmentName=<entorno> AlertEmail=<correo>
```

4. Confirme la suscripción de SNS en el correo que reciba.

## Límites

- El trazado de X-Ray lo activan los Skills 03 y 04 con `Tracing: Active` en cada función y `TracingEnabled: true` en la etapa del API; esta plantilla no lo cambia. Consulte las trazas en la consola de X-Ray.
- La etapa del API no tiene registro de ejecución ni de acceso: la cuenta no tiene `cloudwatchRoleArn` y esta plantilla no crea `AWS::ApiGateway::Account`. Las alarmas usan las métricas estándar de API Gateway.
- Las plantillas de algunas funciones ya definen su grupo de logs (`AuthorizerLogGroup`): esta plantilla no crea un segundo grupo con el mismo nombre y solo añade el filtro de métricas. Su retención la fija la plantilla de esa función.
- Los nombres de las alarmas y de los tableros son únicos por cuenta y región: dos stacks con el mismo `EnvironmentName` chocan.
- Cada alarma, tablero y métrica personalizada tiene costo en CloudWatch; consulte los precios vigentes antes de desplegar. Para limpiar, elimine el stack: se borran las alarmas, los tableros, los filtros y los grupos de logs que creó (los logs se pierden).

## Avisos de la generación

Sin avisos: se cubrió todo lo que había en las plantillas.
