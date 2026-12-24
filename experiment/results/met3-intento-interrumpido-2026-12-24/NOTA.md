# Intento de despliegue de MET-3 interrumpido por un defecto del Medidor (2026-12-24)

Este archivo documenta una corrida que **no es la medición de MET-3**: no escribió `experiment/results/deployability.json`.

- **Orden:** Luis escribió "despliega" el 2026-12-24. Inicio 08:09, commit `9ff62de`, `python experiment/scripts/measure_deployability.py --deploy`.
- **Qué desplegó:** `kiro-migration-vpc`, `kiro-migration-rds`, `kiro-migration-ssm`, `kiro-migration-authorizer` y `kiro-migration-s3` terminaron en `CREATE_COMPLETE` con `sam deploy` (código de salida 0).
- **Qué falló:** al preparar el stack `kiro-migration-api`, el gancho `upload_function_packages` del Medidor lanzó `FileNotFoundError`: `build_function_packages` no creaba la carpeta `packages` antes de escribir los .zip (ver `medidor.err`). Es un defecto del Medidor, no de las plantillas generadas: la falla ocurrió antes de ejecutar `sam deploy` del stack `api`. Las pruebas no lo detectaron porque sustituían ese gancho por una función vacía.
- **Qué no se intentó:** `kiro-migration-api`, `kiro-migration-presigned-lambda` y `kiro-migration-observability`.
- **Limpieza:** el Medidor ejecutó `cleanup_infrastructure.ps1` por el bloque `finally` (terminó hacia las 08:51). Verificación posterior con lecturas, en la cuenta y la región autorizadas: sin stacks `kiro-migration*`, sin buckets `kiro-lambda-code-*`, sin snapshots manuales `kiro-migration*`, sin clústeres RDS, sin NAT Gateways activos, sin IP elásticas, sin parámetros SSM `/taller` y sin secretos.
- **Costo:** los recursos existieron unos 40 minutos; cota de 0,32 USD (0,4671 USD por hora por unos 0,7 h; estimación, no medición). Se descuenta del tope de 10 USD.
- **Ensayo con los eventos reales (no es medición):** al contar los eventos de creación de esos cinco stacks con las funciones del Medidor, salen 38 de 38 recursos lógicos creados (vpc 20, rds 8, ssm 4, authorizer 4, s3 2).
- **Corrección:** `build_function_packages` crea la carpeta de destino, con dos pruebas nuevas que ejecutan el gancho real (sin AWS). No se modificó ninguna plantilla ni ningún archivo de `experiment/treatment-3/output/`.

La medición de MET-3 es la pasada completa que sigue a esta corrección; el informe declara este intento interrumpido.