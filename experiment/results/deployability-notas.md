### Notas de la medición

Estas notas describen la corrida que produjo `experiment/results/deployability.json`. No cambian la cifra publicada.

**Corrida.** Una sola pasada del Medidor el 2026-12-24, de las 09:08 a las 10:25 (la limpieza incluida), con el commit `64473cd`, en la cuenta y la región autorizadas, sin editar ningún archivo generado y con los parámetros declarados en `experiment/treatment-3/deploy-plan.json`. Versiones comprobadas con lecturas antes de la corrida: SAM CLI 1.175.0 y AWS CLI 2.43.7. El bloque `run` de `deployability.json` no registró la versión de SAM CLI ni la de Docker (quedaron en `null`): es una omisión del registro, no de la comprobación.

**Cifra publicada.** 45 de 169 recursos lógicos (26,6 %), tal como la calculó el Medidor con la regla fijada antes de medir. El umbral (más de 80 %) no se cumple.

| Stack | Estado final | Recursos lógicos creados |
|---|---|---|
| `kiro-migration-vpc` | `CREATE_COMPLETE` | 20 de 20 |
| `kiro-migration-rds` | `CREATE_COMPLETE` | 8 de 8 |
| `kiro-migration-ssm` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-authorizer` | `CREATE_COMPLETE` | 4 de 4 |
| `kiro-migration-s3` | `CREATE_COMPLETE` | 2 de 2 |
| `kiro-migration-api` | `ROLLBACK_FAILED` | 1 de 78 (ver la limitación 2) |
| `kiro-migration-presigned-lambda` | `CREATE_COMPLETE` | 6 de 7 (ver la limitación 1) |
| `kiro-migration-observability` | `ROLLBACK_COMPLETE` | 0 de 46 |

**Causas (eventos de CloudFormation).**
- `kiro-migration-api`: el primer fallo fue `ProxyMethod` (`AWS::ApiGateway::Method`) con `CREATE_FAILED`: `Invalid HTTP endpoint specified for URI`. La integración declara `Uri: !Sub '${MonolithURL}/{proxy}'`, y el plan no define `MonolithURL`, así que tomó el valor por defecto de la plantilla, `http://internal-monolith-nlb.local`. CloudFormation revirtió el stack. En la reversión, `VpcLink` quedó en `DELETE_FAILED` (`InternalFailure`), y el stack terminó en `ROLLBACK_FAILED`. La limpieza lo borró después. La guía generada del Skill 03 (`strangler/DEPLOYMENT_GUIDE.md`, paso 4) indica sustituir ese valor de ejemplo por la URL real del monolito (`MonolithURL=<URL_DE_TU_MONOLITO>`); el plan de esta corrida no lo hizo. Por eso esta falla refleja que el plan no siguió la guía, y no está establecido que sea un defecto de la plantilla. Una respuesta de la comunidad de AWS (re:Post) sugiere que API Gateway exige en ese URI un dominio con un TLD válido, y `.local` no lo es; no está verificado con la documentación oficial.
- `kiro-migration-observability`: se revirtió antes de crear ningún recurso: `No export named taller-ClientesFunctionName found`. La plantilla de la fase 5 sí exporta ese nombre, pero su stack no se creó. Es una consecuencia del fallo anterior y cuenta como no desplegado por fallo previo.
- No hubo fallas externas (cuota, permisos o colisión de nombre): la tasa sin ellas coincide con la principal.

**Dos limitaciones del conteo, con su sensibilidad.**
1. En `kiro-migration-presigned-lambda`, SAM da al `AWS::ApiGateway::Deployment` un identificador con un sufijo calculado a partir del contenido real del paquete. El simulacro sin AWS predijo `PresignedApiDeployment0c8f92f443` y el stack creó `PresignedApiDeployment34d1b6bb40` (`CREATE_COMPLETE`). El Medidor lo contó como no creado aunque el stack se creó completo. Con esa corrección serían 46 de 169.
2. En `kiro-migration-api`, `MonolithNLB` seguía en `CREATE_COMPLETE` cuando se leyeron los eventos, porque la reversión falló en `VpcLink`. El Medidor lo cuenta como desplegado, aunque el stack se revirtió. Sin él serían 44 de 169 (45 con la corrección 1).

Rango según estas lecturas: de 44 a 46 de 169, es decir, de 26,0 % a 27,2 %. Ninguna se acerca al 80 %. No se repite la medición ni se cambia la cifra publicada.

**Alcance.** Las fases 0 a 4 de la plantilla del API no se despliegan: solo la fase 5. Ninguna plantilla del plan exige imagen de contenedor, así que la tasa con y sin esa exclusión coincide.

**Intento interrumpido.** La primera pasada del mismo día se interrumpió por un defecto del Medidor y no produjo medición. Ver `experiment/results/met3-intento-interrumpido-2026-12-24/NOTA.md`. Los cinco primeros stacks se desplegaron dos veces.

**Limpieza y costo.** Después de cada corrida se verificó con lecturas que no quedaban stacks `kiro-migration*`, buckets `kiro-lambda-code-*`, snapshots, clústeres RDS, NAT Gateways, IP elásticas, VPC Links, balanceadores, funciones Lambda, parámetros SSM ni secretos. Los registros están en `experiment/results/met3-limpieza-2026-12-24/`. Los recursos existieron como máximo unas 0,7 h en el intento interrumpido y unas 1,3 h en la pasada completa; con 0,4671 USD por hora, la cota es de 0,9 USD en total (estimación por tarifa, no facturación) frente al tope de 10 USD.

**Segunda medición.** La falla de `kiro-migration-api` se debió a que el plan no siguió la guía en `MonolithURL`. Se corrigió el plan y se repitió la pasada completa el mismo día; ver «Segunda medición».
