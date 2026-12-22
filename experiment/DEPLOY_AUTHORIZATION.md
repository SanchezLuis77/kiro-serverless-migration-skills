# Autorización de despliegue (MET-3)

Registro de la Autorización_Despliegue que el investigador da para medir la Métrica 3 (desplegabilidad con `sam deploy`). Sin este documento vigente, el Medidor no crea, modifica ni elimina ningún recurso en AWS e informa MET-3 como "no medida" (R22.2).

- **Fecha de registro:** 2026-12-22
- **Estado:** vigente
- **Vigencia:** hasta 2027-01-05 (inclusive). Pasada esa fecha el Medidor no despliega hasta que el investigador la confirme de nuevo.
- **Confirmación:** el investigador respondió "Autorizo" al texto de estos términos el 2026-12-22.

## Términos

1. **Cuenta y región.** Cuenta de AWS `123677442970` y región `us-east-1`. Si la cuenta o la región activas de AWS CLI difieren, el Medidor termina sin crear ningún recurso (R22.5).
2. **Uso exclusivo.** Esta autorización sirve solo para medir MET-3. No autoriza ningún otro despliegue, prueba ni experimento en la cuenta.
3. **Intento sobre el Baseline.** El intento de medir MET-3 del Baseline (R22.17) forma parte de MET-3: se hace en la misma cuenta y región, con el mismo simulacro previo, el borrado el mismo día que el de T3 y el tope de 10 USD compartido con T3 (la estimación suma los dos despliegues). El empaquetado del Baseline tiene un tiempo acotado de 4 horas de trabajo (R22.19).
4. **Simulacro previo.** Antes de cualquier despliegue se ejecuta un simulacro sin llamadas a AWS (`-DryRun` de `experiment/treatment-3/redeploy_all.ps1` o equivalente). Si el simulacro falla, no se despliega (R22.6).
5. **Lista de recursos con costo.** Antes de desplegar, el Medidor presenta los recursos con costo (NAT Gateway, Aurora Serverless v2, RDS Proxy y los demás que definen las plantillas) con una estimación por hora y una estimación total de la sesión (tarifa por hora por la duración prevista), con la fuente y la fecha de las tarifas (R22.7).
6. **Tope de 10 USD.** Mientras la estimación total no supere 10 USD, el Medidor despliega sin pedir una autorización nueva. Si la estimación supera 10 USD, espera la confirmación del investigador antes de desplegar (R22.8).
7. **Una sola pasada.** El primer intento se ejecuta en una sola pasada, en el orden que indica la guía de despliegue, sin editar ningún archivo generado y con solo los parámetros que declaran las plantillas. Se registran los valores de parámetros suministrados (R22.10).
8. **Borrado el mismo día.** Al terminar la medición, aunque el despliegue falle, se borra el mismo día toda la infraestructura creada con `experiment/treatment-3/cleanup_infrastructure.ps1`, y se verifica que no queda ningún stack con prefijo `kiro-migration` ni bucket `kiro-lambda-code-*` en la cuenta `123677442970` y la región `us-east-1` (R22.9).
9. **Credenciales.** Las credenciales de AWS no se escriben en el repositorio, en los resultados ni en los registros. El resultado guarda la cuenta y la región, no el nombre del usuario IAM.
10. **Revocación.** El investigador puede revocar esta autorización cambiando el estado a `revocada`; desde ese momento el Medidor informa MET-3 como "no medida".