#### Notas de la segunda medición

Estas notas describen la corrida que produjo `experiment/results/deployability-pasada-2.json`. No cambian la cifra publicada.

**Por qué hay una segunda medición.** En la primera, el plan de despliegue no pasó `MonolithURL`, aunque la guía generada del Skill 03 (`strangler/DEPLOYMENT_GUIDE.md`, paso 4) indica sustituir el valor de ejemplo por la URL real del monolito. Tras ver esa falla se corrigió solo el plan, con el commit `852cb2d`, que se publicó en GitHub antes de esta corrida: `MonolithURL=http://monolito.example.com:5000`, un valor de prueba con un dominio de TLD válido y el puerto del listener del NLB. No se cambió ninguna plantilla, ningún Skill ni ningún archivo de `experiment/treatment-3/output/`. La segunda medición se hizo conociendo el resultado de la primera. Cuál de las dos cuenta como MET-3 lo deciden el director y el jurado; el informe presenta las dos.

**Corrida.** Una sola pasada del Medidor el 2026-12-24, de las 15:35 a las 16:53 (la limpieza incluida), con el commit `852cb2d`, en la cuenta y la región autorizadas, sin editar ningún archivo generado y con los parámetros declarados en `experiment/treatment-3/deploy-plan.json`. Versión de SAM CLI comprobada con lecturas antes de la corrida: 1.175.0; el bloque `run` del resultado vuelve a no registrarla.

**Cifra publicada.** 167 de 169 recursos lógicos (98,8 %), tal como la calculó el Medidor con la misma regla que en la primera medición. Los 8 stacks terminaron en `CREATE_COMPLETE`. No hubo fallas externas.

| Stack | Estado final | Recursos lógicos creados |
|---|---|---|
| `kiro-migration-vpc` | `CREATE_COMPLETE` | 20 de 20 |
| `kiro-migration-rds` | `CREATE_COMPLETE` | 8 de 8 |
| `kiro-migration-ssm` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-authorizer` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-s3` | `CREATE_COMPLETE` | 2 de 2 |
| `kiro-migration-api` | `CREATE_COMPLETE` | 78 de 78 |
| `kiro-migration-presigned-lambda` | `CREATE_COMPLETE` | 6 de 7 (ver la limitación 1) |
| `kiro-migration-observability` | `CREATE_COMPLETE` | 45 de 46 (ver la limitación 2) |

**Dos limitaciones del conteo, con su sensibilidad.** Las dos hacen que el Medidor cuente de menos.
1. En `kiro-migration-presigned-lambda`, SAM da al `AWS::ApiGateway::Deployment` un identificador con un sufijo que depende del contenido real del paquete. El simulacro sin AWS predijo `PresignedApiDeployment0c8f92f443`, y el Medidor lo contó como no creado aunque el stack terminó en `CREATE_COMPLETE`. En la primera medición se comprobó con los eventos de CloudFormation que el identificador real era `PresignedApiDeployment34d1b6bb40`.
2. En `kiro-migration-observability`, `AlertSubscription` (`AWS::SNS::Subscription`) existe en la plantilla con la condición `HasAlertEmail`. La guía de observabilidad dice que con `AlertEmail` vacío esa suscripción no se crea. El plan no pasó `AlertEmail`, así que la condición la excluyó. El conteo sin AWS no evalúa condiciones y la incluyó en el denominador.

Rango según estas lecturas: de 167 de 169 (98,8 %) a 168 de 168 (100 %). No se cambia la cifra publicada ni la regla de conteo.

**Qué no demuestra.** MET-3 mide solo que los recursos se desplieguen con `sam deploy`. No se registró ningún monolito en el NLB, no se invocó ningún endpoint y `MonolithURL` es un valor de prueba: el funcionamiento en ejecución no se evaluó.

**Alcance, limpieza y costo.** Las fases 0 a 4 de la plantilla del API no se despliegan: solo la fase 5. Ninguna plantilla del plan exige imagen de contenedor. Al terminar se verificó con lecturas que no quedaba ningún stack, bucket, snapshot, clúster RDS, NAT Gateway, IP elástica, VPC Link, balanceador, función Lambda, parámetro SSM, secreto, tabla DynamoDB ni tema SNS. Los registros de limpieza están en `experiment/results/met3-pasada-2-limpieza/`. Los recursos existieron unas 1,3 h; con 0,4671 USD por hora la cota de esta corrida es de 0,6 USD. Sumadas las tres corridas del 2026-12-24, la cota es de 1,5 USD (estimación por tarifa, no facturación) frente al tope de 10 USD.