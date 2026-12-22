# Entorno local y pruebas de la operación

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación. Esta advertencia también cubre `env.json`, que no admite comentarios (SAM CLI exige que cada valor de la raíz sea un objeto) y los eventos de `events/`.
>
> NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.

Esta carpeta la generó el Skill 05 (`--generate operations`). El Skill no ejecuta nada de lo que genera: ni las pruebas, ni `seed_dev_data.py`, ni `sam local`. Los comandos de esta guía los ejecuta usted, desde la carpeta de salida de los Skills 02 a 04 (la que contiene `persistence/`, `strangler/` y `uploads/`).

## Contenido

- `events/`: 28 eventos de API Gateway (uno por endpoint de despliegue directo; el endpoint que exige una transformación arquitectónica no tiene). Llevan el token marcador `REEMPLAZAR_TOKEN_DE_PRUEBA`.
- `tests/`: una prueba `pytest` por módulo (`test_handlers_<modulo>.py`), las del authorizer (`test_authorizer.py`) y las de la función prefirmada (`test_presigned_upload.py`).
- `seed_dev_data.py`: datos de desarrollo desde los modelos adaptados.
- `env.json`: variables de entorno de cada función de las plantillas, para `sam local`.

## Pruebas

Dependencias: Python 3.9 o posterior, `pytest`, `PyJWT` y `boto3` (las del authorizer y de la función prefirmada) y las que pida cada handler.

```
python -m pip install pytest PyJWT boto3
```

Las pruebas del authorizer y de la función prefirmada usan el código que generaron los Skills 03 y 04, sin red ni AWS: ponen variables y credenciales ficticias solo mientras importan el código y reemplazan la tabla de DynamoDB por un doble. Casos de éxito y de error en cada una:

```
python -m pytest operations/tests/test_authorizer.py operations/tests/test_presigned_upload.py -q
```

La ruta del código es un parámetro: `AUTHORIZER_HANDLER_PATH` (authorizer) y `PRESIGNED_HANDLER_PATH` (función prefirmada). Las pruebas de handler necesitan la ruta del `handler.py` de cada módulo, que el Skill no genera:

- `HANDLER_PATH_AUTH`: handler del módulo `auth`.
- `HANDLER_PATH_CLIENTES`: handler del módulo `clientes`.
- `HANDLER_PATH_REPORTES`: handler del módulo `reportes`.
- `HANDLER_PATH_SERVICIOS`: handler del módulo `servicios`.
- `HANDLER_PATH_TRANSACCIONES`: handler del módulo `transacciones`.

Sin la variable se busca `functions/<modulo>/handler.py` dentro de la carpeta de salida. Si el archivo no existe, cada prueba se omite con un mensaje que nombra la variable; no cuenta como fallo. `HANDLER_FUNCTION_<MODULO>` cambia el nombre de la función (por defecto `handler` y `lambda_handler`).

```
HANDLER_PATH_AUTH=<ruta>/handler.py python -m pytest operations/tests/test_handlers_auth.py -q
```

En PowerShell: `$env:HANDLER_PATH_AUTH = "<ruta>\handler.py"` antes de `python -m pytest`.

## Datos de desarrollo

`seed_dev_data.py` inserta unas pocas filas de ejemplo en cada tabla de los modelos adaptados (`persistence/db-layer/models`). Es solo para datos de desarrollo: el destino debe ser una base de desarrollo, no una de producción, y el Skill no migra datos de producción. Se niega a escribir si alguna tabla ya tiene filas. No crea las tablas: aplique antes las migraciones de Alembic. Requiere `sqlalchemy` y el controlador de su base.

La URL no está en el archivo. Llega por `--database-url` o por la variable `DATABASE_URL`, y el script solo escribe si `--confirm-target` repite exactamente la misma URL; en caso contrario termina sin abrir la base y muestra el destino con la contraseña oculta.

```
python operations/seed_dev_data.py --database-url <url-de-la-base-de-desarrollo> --confirm-target <la-misma-url>
```

## Ejecución local con SAM CLI

El archivo `env.json` trae un objeto por función (`AuthFunction`, `AuthorizerFunction`, `ClientesFunction`...) con las variables de entorno que esa función declara en las plantillas. Los valores con el prefijo `REEMPLAZAR_` son marcadores: reemplácelos antes de ejecutar. Los secretos, las importaciones entre pilas, los parámetros SSM y cualquier identificador de cuenta nunca se copian: solo llevan el marcador.

API de los módulos (la plantilla de la última fase):

```
sam local start-api -t strangler/phases/template-api-phase-5.yaml --env-vars operations/env.json
```

Función prefirmada de subida de archivos:

```
sam local start-api -t uploads/template-presigned-lambda.yaml --env-vars operations/env.json
```

Límites. Las plantillas de los Skills 03 y 04 usan `CodeUri` con el paquete del código en S3 o con una carpeta que debe existir. `sam local` puede no resolverlo sin el paquete local del código: el Skill no genera ni empaqueta los handlers y esta guía no afirma que el comando funcione de punta a punta con su código. Para probar en local, apunte `CodeUri` a la carpeta local de cada función en una copia de la plantilla. Los eventos de `events/` sirven también para `sam local invoke` (`--event`).

Las variables del authorizer (`JWT_SECRET_KEY`, `BLACKLIST_TABLE_NAME`) y el acceso a DynamoDB, a S3 y a la base de datos de las funciones no se simulan con SAM CLI: configure recursos de desarrollo y no use credenciales ni datos de producción.
