# Evaluación de estrategias de almacenamiento

Fecha de generación: 2026-12-22

Este documento compara las estrategias para reemplazar el guardado de archivos en el disco del servidor. Lo genera el Skill 04 a partir del manifiesto de migración y de las opciones indicadas, y no consulta la red. Las cifras proceden de la documentación oficial de AWS; cada una lleva un marcador como [F1] que remite a la sección 5.

## 1. Endpoints detectados y parámetros usados

El Skill reconoce una subida de archivos por el anti-patrón `AP-local-filesystem` del manifiesto. Existe además una detección secundaria por ruta: un `POST` cuya ruta contiene alguna de estas palabras (`adjunto`, `upload`, `archivo`, `file`, `attach`) también se incluye aunque el manifiesto no tenga ese anti-patrón. La columna «Detección» indica cuál aplicó a cada endpoint.

| Endpoint | Método | Ruta | Módulo | Detección |
|---|---|---|---|---|
| `transacciones.subir_adjunto` | `POST` | `/api/transacciones/{orden_id}/adjunto` | `transacciones` | `AP-local-filesystem` en el manifiesto |

Parámetros usados:

- `--max-file-size`: 16 MB
- `--allowed-extensions`: `pdf`, `png`, `jpg`, `jpeg`, `docx`, `xlsx`

## 2. Comparación de estrategias por dimensión

Ninguna celda reproduce importes: la columna «Costo» describe el modelo de cobro de cada servicio y la sección 5 enlaza su página oficial de precios.

| Estrategia | Límite de tamaño de carga | Costo | Latencia | Cambio de contrato para el cliente | Seguridad | Complejidad operativa |
|---|---|---|---|---|---|---|
| POST prefirmado a S3 | Una sola solicitud admite hasta 5 GB [F3]. POST Object es la forma alternativa de PUT para cargas desde el navegador [F4], de modo que se toma el mismo tope. La política del POST fija el máximo con `content-length-range` [F5]; la función generada lo toma de `--max-file-size`. Más de 5 GB exige carga multiparte [F3]. | Modelo de cobro por uso: almacenamiento, solicitudes y transferencia de S3; la transferencia de entrada desde Internet no se cobra [F10]. La función que firma el POST se cobra por solicitud y duración [F11] y el API que la expone por llamada recibida [F12], pero ninguno de los dos recibe el archivo. | El archivo va directo del cliente a S3, sin pasar por un nodo intermedio, lo que puede reducir la latencia [F6]. Añade una solicitud previa al API para obtener el POST firmado. Este documento no mide latencias. | Cambia: el cliente deja de enviar `multipart/form-data` al backend y pasa a dos pasos. Primero pide al API el POST prefirmado y después envía el archivo directo a S3 con los campos recibidos. El cliente debe actualizarse. | El bucket queda privado y el cliente solo usa una política firmada, sin credenciales de AWS [F6]. La política del POST limita el tamaño (`content-length-range`), la clave y el `Content-Type` del objeto [F5]. El API que entrega el POST exige un authorizer y el POST caduca a los pocos minutos. | Baja: un bucket y una función de firma, sin servidores ni VPC. Hay que configurar CORS del bucket, el authorizer del API y la actualización del cliente. Es la única estrategia con IaC generado por este Skill. |
| Carga a través de API Gateway y Lambda | Lambda admite 6 MB de carga síncrona [F1] y un API REST de API Gateway 10 MB [F2]; rige el menor, 6 MB. Un archivo mayor no cabe. | Se cobra cada llamada recibida y los datos transferidos del API [F12], y cada invocación por solicitud y duración [F11]; como el archivo atraviesa la función, la duración crece con su tamaño. El almacenamiento final se cobra aparte. | El archivo pasa por API Gateway y por la función antes de llegar al destino, un salto más que con S3 directo. El tiempo de espera de integración del API es de 29 s por defecto [F2], que acota la duración de la carga. | Mínimo: el cliente puede seguir enviando el archivo al mismo endpoint en una sola solicitud; solo cambia dónde guarda el archivo el backend. | Conserva el authorizer y la autenticación actuales del endpoint, y el backend puede validar extensión y contenido antes de guardar. El archivo atraviesa la función, así que el tamaño queda acotado por los límites de la plataforma [F1][F2]. | Media: una función que recibe y decodifica el cuerpo (por ejemplo `multipart/form-data`) y que hay que dimensionar en memoria y tiempo. No necesita VPC. Este Skill no genera su IaC. |
| Sistema de archivos EFS | Un archivo puede alcanzar 47,9 TiB en EFS [F7], pero antes tiene que llegar a una función o servicio que lo escriba. Con API Gateway y Lambda rigen 6 MB [F1] y 10 MB [F2]: EFS no elimina esos topes. | Se cobra el almacenamiento usado (primario y de respaldo) y la actividad de lectura, escritura y movimiento entre clases de almacenamiento; acceder desde otra zona de disponibilidad genera cargos de transferencia [F13]. La función que escribe se cobra por solicitud y duración [F11]. | Acceso por red (NFS) dentro de la VPC; EFS Standard indica latencias inferiores a un milisegundo para datos activos [F13]. El archivo sigue entrando por API Gateway y la función, igual que en la carga por API Gateway y Lambda. | Mínimo, igual que la carga por API Gateway y Lambda: el cliente sigue enviando el archivo al backend y solo cambia dónde lo escribe (EFS montado en lugar del disco local). | El acceso se controla con grupos de seguridad (tráfico NFS por el puerto 2049), puntos de acceso y, si el sistema de archivos tiene una política de IAM propia, permisos de `elasticfilesystem` [F8]. Exige poner la función en una VPC. | Alta: la función debe estar en una VPC, con destinos de montaje en cada zona de disponibilidad, un punto de acceso y reglas de red para NFS [F8]. Los archivos quedan en un sistema de archivos cuyo respaldo y modo de rendimiento hay que administrar [F13]. Este Skill no genera su IaC. |
| Distribución con CloudFront | El cuerpo de una solicitud HTTP puede llegar a 64 GB [F9]; el límite efectivo lo fija el origen que haya detrás (S3 o API Gateway y Lambda). No almacena los archivos. | Se paga por uso: transferencia de datos de salida y solicitudes HTTP/HTTPS [F15]; la página de precios también ofrece planes de tarifa fija [F14]. No se cobra la transferencia desde orígenes de AWS como S3 hacia CloudFront [F15]. Se suma al costo del origen. | Sirve el contenido que se puede guardar en caché desde ubicaciones de borde cercanas al usuario [F14]. Las respuestas a POST y PUT no se guardan en caché [F9]: no acelera la carga con caché y sirve sobre todo para leer los archivos ya cargados. | No cambia la forma de cargar por sí sola: es una capa delante del origen y la carga sigue necesitando una de las otras tres estrategias. Si se adopta, el cliente usa el dominio de la distribución. | Termina TLS cerca del usuario y ayuda a proteger frente a DDoS y otros ataques de aplicación [F14]. No sustituye la autorización de la carga: la política del POST o el authorizer del API siguen siendo necesarios. | Media: una distribución con su origen, sus comportamientos de caché y su dominio. Solo aporta valor con lecturas frecuentes o usuarios lejos de la región del bucket. Este Skill no genera su IaC. |

## 3. Estrategia recomendada por endpoint

Veredicto de cada estrategia con los parámetros usados:

| Estrategia | Veredicto | Razón |
|---|---|---|
| POST prefirmado a S3 | Recomendada | Los 16 MB configurados caben en una sola solicitud (hasta 5 GB [F3]) y el archivo viaja del cliente a S3 sin pasar por la función ni por API Gateway [F6]. |
| Carga a través de API Gateway y Lambda | Descartada | Lambda admite 6 MB de carga síncrona [F1] y API Gateway 10 MB [F2]; los 16 MB configurados superan ambos límites. |
| Sistema de archivos EFS | Descartada | EFS no es un canal de carga: el archivo debe llegar a una función que lo escriba en el sistema montado, y esa función lo recibe por API Gateway y Lambda (6 MB síncronos [F1], 10 MB en API Gateway [F2]). Los 16 MB configurados superan el límite aunque EFS admita archivos de 47,9 TiB [F7]. |
| Distribución con CloudFront | Complemento | No sustituye a una estrategia de carga: distribuye contenido desde un origen (S3 o el API) y no guarda en caché las respuestas a POST ni a PUT [F9]. Sirve como complemento para leer los archivos ya cargados. |

Recomendación por endpoint:

- `transacciones.subir_adjunto` (`POST` `/api/transacciones/{orden_id}/adjunto`): **POST prefirmado a S3**.
  - El manifiesto marca `AP-local-filesystem` en `transacciones.subir_adjunto` (`función 'subir_adjunto()'`): el endpoint guarda archivos en el disco del servidor, que Lambda no conserva.
  - Con `--max-file-size 16`, la carga por API Gateway y Lambda queda descartada. Lambda admite 6 MB de carga síncrona [F1] y API Gateway 10 MB [F2]; los 16 MB configurados superan ambos límites.
  - Con ese mismo tamaño, el POST prefirmado a S3 queda así. Los 16 MB configurados caben en una sola solicitud (hasta 5 GB [F3]) y el archivo viaja del cliente a S3 sin pasar por la función ni por API Gateway [F6].
  - `--allowed-extensions`: `pdf`, `png`, `jpg`, `jpeg`, `docx`, `xlsx`. La función generada rechaza las demás extensiones antes de firmar el POST.
  - Criterios que favorecen el POST prefirmado: el archivo no pasa por la función, así que no hay tope de 6 MB; es la única estrategia con IaC generado; a cambio, el cliente debe actualizarse a dos pasos.

## 4. Estrategia con IaC generado y estrategias sin IaC

El Skill genera IaC únicamente de la estrategia seleccionada:

- **POST prefirmado a S3**: con IaC generado (`template-s3.yaml`, `template-presigned-lambda.yaml` y `presigned-function/`).

Estrategias evaluadas que quedan sin IaC:

- **Carga a través de API Gateway y Lambda**: sin IaC (veredicto: Descartada).
- **Sistema de archivos EFS**: sin IaC (veredicto: Descartada).
- **Distribución con CloudFront**: sin IaC (veredicto: Complemento).

Si se adopta una de ellas, su IaC debe escribirse aparte: este Skill no lo genera.

## 5. Fuentes y fecha de las cifras

Cada marcador `[Fn]` de las secciones anteriores corresponde a una fila de esta tabla. Las cifras se verificaron en la documentación oficial de AWS en la fecha de consulta indicada; AWS puede cambiarlas, así que conviene revisarlas antes de decidir. Ninguna cifra de costo se reproduce: las filas de precios solo respaldan el modelo de cobro y enlazan la página oficial, donde están las tarifas vigentes.

| Id | Tema | Dato consultado | Fuente | Fecha de consulta |
|---|---|---|---|---|
| F1 | AWS Lambda: cuotas | Carga útil de invocación: 6 MB para la solicitud y 6 MB para la respuesta (invocación síncrona). | <https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html> | 2026-12-15 |
| F2 | Amazon API Gateway: cuotas de un API REST | Tamaño de la carga útil: 10 MB. Tiempo de espera de integración: de 50 ms a 29 s. | <https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-execution-service-limits-table.html> | 2026-12-15 |
| F3 | Amazon S3: carga de objetos | Una sola operación PUT admite objetos de hasta 5 GB; los objetos mayores se cargan por partes (carga multiparte). | <https://docs.aws.amazon.com/AmazonS3/latest/userguide/upload-objects.html> | 2026-12-15 |
| F4 | Amazon S3: POST Object | POST es una forma alternativa de PUT para cargas desde el navegador. La página no fija un tope de tamaño propio: se toma como referencia el de PUT (5 GB). | <https://docs.aws.amazon.com/AmazonS3/latest/developerguide/RESTObjectPOST.html> | 2026-12-15 |
| F5 | Amazon S3: política de POST | La condición `content-length-range` fija el tamaño mínimo y máximo del contenido; la política también acota la clave y el `Content-Type`. | <https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-HTTPPOSTConstructPolicy.html> | 2026-12-15 |
| F6 | Amazon S3: cargas desde el navegador con POST | El usuario sube el contenido directo a S3 y autentica la solicitud con una política firmada, sin pasar los datos por un nodo intermedio; la página indica que esto puede reducir la latencia. | <https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-UsingHTTPPOST.html> | 2026-12-15 |
| F7 | Amazon EFS: cuotas | Tamaño de un solo archivo: 47,9 TiB. | <https://docs.aws.amazon.com/efs/latest/ug/limits.html> | 2026-12-15 |
| F8 | AWS Lambda con Amazon EFS | La función se conecta al sistema de archivos por la red de una VPC. Hace falta un destino de montaje por zona de disponibilidad, un punto de acceso, tráfico NFS (puerto 2049) permitido por los grupos de seguridad y, si el sistema de archivos tiene una política de IAM propia, permisos de `elasticfilesystem` en el rol de ejecución. | <https://docs.aws.amazon.com/lambda/latest/dg/configuration-filesystem-efs.html> | 2026-12-15 |
| F9 | Amazon CloudFront: cuotas | Tamaño máximo del cuerpo de una solicitud HTTP: 64 GB. Las respuestas a POST o PUT no se guardan en caché. | <https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html> | 2026-12-15 |
| F10 | Amazon S3: precios (modelo de cobro) | Se cobra almacenamiento, solicitudes y recuperación de datos, y transferencia; la transferencia de entrada desde Internet no se cobra. Este documento no reproduce tarifas. | <https://aws.amazon.com/s3/pricing/> | 2026-12-15 |
| F11 | AWS Lambda: precios (modelo de cobro) | Se cobra por solicitudes atendidas y por duración de la ejecución en GB-segundo, según la memoria asignada. Este documento no reproduce tarifas. | <https://aws.amazon.com/lambda/pricing/> | 2026-12-15 |
| F12 | Amazon API Gateway: precios (modelo de cobro) | Se cobra por las llamadas recibidas y por los datos transferidos de salida (APIs REST y HTTP). Este documento no reproduce tarifas. | <https://aws.amazon.com/api-gateway/pricing/> | 2026-12-15 |
| F13 | Amazon EFS: precios (modelo de cobro) | Se cobra el almacenamiento primario y de respaldo, y la actividad de lectura, escritura y movimiento entre clases de almacenamiento; el acceso desde otra zona de disponibilidad genera cargos de transferencia. EFS Standard indica latencias inferiores a un milisegundo para datos activos. Este documento no reproduce tarifas. | <https://aws.amazon.com/efs/pricing/> | 2026-12-15 |
| F14 | Amazon CloudFront: precios (modelo de cobro) | Se paga por uso o con planes de tarifa fija mensual. CloudFront sirve contenido en caché desde ubicaciones de borde cercanas al usuario, termina TLS en el borde y protege frente a DDoS. Este documento no reproduce tarifas. | <https://aws.amazon.com/cloudfront/pricing/> | 2026-12-15 |
| F15 | Amazon CloudFront: cómo se calculan los cargos | Los cargos se basan en la transferencia de datos de salida y en las solicitudes HTTP/HTTPS; no se cobra la transferencia desde servicios de AWS como Amazon S3. | <https://docs.aws.amazon.com/es_es/whitepapers/latest/how-aws-pricing-works/amazon-cloudfront.html> | 2026-12-15 |

## 6. Advertencia de revisión profesional

> ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación.
>
> NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura.
