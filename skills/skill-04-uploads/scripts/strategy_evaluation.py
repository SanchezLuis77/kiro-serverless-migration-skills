"""
strategy_evaluation.py — Skill 04 (C04.1): evaluación de estrategias de almacenamiento (R13).

Módulo hermano de `generate_uploads.py` (D-3): `main` lo importa por la ruta del propio script y escribe con él
`STORAGE_STRATEGY_EVALUATION.md` junto a las plantillas (la integración es de la tarea 13.12).

    StrategyEvaluator(endpoints, max_file_size_mb, allowed_extensions, manifest=None)
        .verdicts()                veredicto de cada estrategia con el tamaño máximo configurado
        .recommend()               estrategia recomendada y justificación de cada endpoint (R13.3)
        .strategies_without_iac()  estrategias evaluadas que quedan sin IaC (R13.4)
        .render()                  texto de STORAGE_STRATEGY_EVALUATION.md
        .write(directory)          escribe el documento (UTF-8 sin BOM, saltos de línea LF)

`endpoints` tiene el formato de `ManifestLoader.extract_upload_endpoints` (`endpoint_id`, `method`, `path`,
`module`, `has_antipattern`). `manifest` es opcional: con él, la justificación cita la ubicación del anti-patrón
`AP-local-filesystem` de cada endpoint.

Las filas de `STRATEGIES` son las cuatro estrategias que Luis confirmó en la decisión P-10 (R13.1): POST prefirmado a
S3, carga a través de API Gateway y Lambda, sistema de archivos EFS y distribución con CloudFront. Cada una tiene una
celda de texto no vacía en las seis dimensiones de `DIMENSIONS` (R13.2). Cada cifra o límite lleva un marcador como
`[F1]` que remite a la fila de `SOURCES` con la URL de la documentación oficial de AWS y la fecha de consulta.

Reglas del módulo (design.md, «Skill 04»):
  - Solo biblioteca estándar. No consulta la red: las cifras salen de `SOURCES`, consultadas a mano en la fecha que
    consta en cada fuente. Para actualizarlas, se edita la tabla y se vuelve a consultar cada URL.
  - Sin cifras de costo. Ninguna página de precios se consultó para extraer un importe: la celda «Costo» describe el
    modelo de cobro y la fuente enlaza la página oficial de precios con su fecha. Las guías no llevan cifras en USD.
  - Determinista: el mismo manifiesto y las mismas opciones dan el mismo texto. No lee el reloj; la línea
    `Fecha de generación:` (D-16) solo se escribe si quien llama pasa `generated_on`.
  - Los valores del manifiesto no son de confianza: se muestran siempre en una sola línea, dentro de un fragmento de
    código y con las barras verticales escapadas, para que no rompan una fila de tabla.

Detección de endpoints (decisión 1): el Skill reconoce una subida por el anti-patrón `AP-local-filesystem` y, como
detección secundaria, por la ruta de un `POST` (`SECONDARY_PATH_KEYWORDS`, el mismo criterio que
`ManifestLoader.extract_upload_endpoints`). El documento declara que esa detección secundaria existe.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

# Advertencia de revisión profesional (R28.4, D-2, D-18) y nota de servicios propietarios (R28.5). Es una copia del
# bloque común que llevan los scripts de los Skills: cada Skill es independiente (no importa código de otro Skill ni
# de las pruebas) y una prueba comprueba que los textos coinciden con los de la política.
# BEGIN common:professional-review
PROFESSIONAL_REVIEW_WARNING = (
    "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. "
    "Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de "
    "IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación."
)

PROPRIETARY_DEPENDENCY_NOTE = (
    "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS: la infraestructura generada usa servicios "
    "propietarios de AWS (por ejemplo AWS Lambda, Amazon API Gateway, Amazon RDS, Amazon S3 y "
    "Amazon DynamoDB). Migrar a otro proveedor de nube exige rediseñar esa arquitectura."
)
# END common:professional-review

EVALUATION_FILENAME = "STORAGE_STRATEGY_EVALUATION.md"

#: Identificadores de las cuatro estrategias de P-10, en el orden en que se muestran.
S3_PRESIGNED_POST = "s3_presigned_post"
API_GATEWAY_LAMBDA = "api_gateway_lambda"
EFS = "efs"
CLOUDFRONT = "cloudfront"

#: Veredictos posibles de una estrategia con el tamaño máximo configurado.
RECOMMENDED = "Recomendada"
RECOMMENDED_WITH_RESERVATIONS = "Recomendada con reservas"
VIABLE = "Viable"
COMPLEMENT = "Complemento"
DISCARDED = "Descartada"

#: Límites que deciden el veredicto (MB), con su fuente en `SOURCES`: F1, F2 y F3.
LAMBDA_SYNC_PAYLOAD_MB = 6
API_GATEWAY_PAYLOAD_MB = 10
S3_SINGLE_REQUEST_MB = 5 * 1024

#: Palabras de la ruta de un `POST` que activan la detección secundaria de `generate_uploads.py`.
SECONDARY_PATH_KEYWORDS = ("adjunto", "upload", "archivo", "file", "attach")

#: Anti-patrón del manifiesto que identifica el guardado de archivos en el disco del servidor.
FILESYSTEM_ANTIPATTERN = "AP-local-filesystem"

#: Las seis dimensiones de R13.2: (clave de la celda en `Strategy.cells`, encabezado de la tabla).
DIMENSIONS: Tuple[Tuple[str, str], ...] = (
    ("size_limit", "Límite de tamaño de carga"),
    ("cost", "Costo"),
    ("latency", "Latencia"),
    ("contract", "Cambio de contrato para el cliente"),
    ("security", "Seguridad"),
    ("operations", "Complejidad operativa"),
)

#: Texto que ocupa el lugar de un dato del manifiesto que viene vacío (una celda nunca queda vacía).
NO_DATA = "(sin dato)"


# ---------------------------------------------------------------------------
# Datos: fuentes y estrategias
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Source:
    """Una fuente oficial de AWS: qué dato respalda, dónde está y cuándo se consultó (R13.2, decisión 5)."""
    id: str
    subject: str
    value: str
    url: str
    consulted_on: str


@dataclass(frozen=True)
class Strategy:
    """Una estrategia de almacenamiento con una celda de texto por dimensión (`cells`, claves de `DIMENSIONS`)."""
    key: str
    name: str
    has_iac: bool
    cells: Dict[str, str]


@dataclass(frozen=True)
class Verdict:
    """Veredicto de una estrategia con el tamaño máximo configurado y la razón con su fuente."""
    strategy: Strategy
    status: str
    reason: str


@dataclass(frozen=True)
class Recommendation:
    """Estrategia recomendada de un endpoint y justificación con datos del manifiesto y de las opciones (R13.3)."""
    endpoint_id: str
    method: str
    path: str
    module: str
    strategy: Strategy
    justification: Tuple[str, ...]


#: Fuentes de las cifras. Consultadas el 2026-12-15 en la documentación oficial de AWS. Las páginas de precios solo
#: respaldan el modelo de cobro: ningún importe se tomó de ellas ni aparece en el documento.
SOURCES: Tuple[Source, ...] = (
    Source(
        "F1", "AWS Lambda: cuotas",
        "Carga útil de invocación: 6 MB para la solicitud y 6 MB para la respuesta (invocación síncrona).",
        "https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html", "2026-12-15",
    ),
    Source(
        "F2", "Amazon API Gateway: cuotas de un API REST",
        "Tamaño de la carga útil: 10 MB. Tiempo de espera de integración: de 50 ms a 29 s.",
        "https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-execution-service-limits-table.html",
        "2026-12-15",
    ),
    Source(
        "F3", "Amazon S3: carga de objetos",
        "Una sola operación PUT admite objetos de hasta 5 GB; los objetos mayores se cargan por partes (carga multiparte).",
        "https://docs.aws.amazon.com/AmazonS3/latest/userguide/upload-objects.html", "2026-12-15",
    ),
    Source(
        "F4", "Amazon S3: POST Object",
        "POST es una forma alternativa de PUT para cargas desde el navegador. La página no fija un tope de tamaño propio: "
        "se toma como referencia el de PUT (5 GB).",
        "https://docs.aws.amazon.com/AmazonS3/latest/developerguide/RESTObjectPOST.html", "2026-12-15",
    ),
    Source(
        "F5", "Amazon S3: política de POST",
        "La condición `content-length-range` fija el tamaño mínimo y máximo del contenido; la política también acota la "
        "clave y el `Content-Type`.",
        "https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-HTTPPOSTConstructPolicy.html", "2026-12-15",
    ),
    Source(
        "F6", "Amazon S3: cargas desde el navegador con POST",
        "El usuario sube el contenido directo a S3 y autentica la solicitud con una política firmada, sin pasar los datos "
        "por un nodo intermedio; la página indica que esto puede reducir la latencia.",
        "https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sigv4-UsingHTTPPOST.html", "2026-12-15",
    ),
    Source(
        "F7", "Amazon EFS: cuotas",
        "Tamaño de un solo archivo: 47,9 TiB.",
        "https://docs.aws.amazon.com/efs/latest/ug/limits.html", "2026-12-15",
    ),
    Source(
        "F8", "AWS Lambda con Amazon EFS",
        "La función se conecta al sistema de archivos por la red de una VPC. Hace falta un destino de montaje por zona de "
        "disponibilidad, un punto de acceso, tráfico NFS (puerto 2049) permitido por los grupos de seguridad y, si el "
        "sistema de archivos tiene una política de IAM propia, permisos de `elasticfilesystem` en el rol de ejecución.",
        "https://docs.aws.amazon.com/lambda/latest/dg/configuration-filesystem-efs.html", "2026-12-15",
    ),
    Source(
        "F9", "Amazon CloudFront: cuotas",
        "Tamaño máximo del cuerpo de una solicitud HTTP: 64 GB. Las respuestas a POST o PUT no se guardan en caché.",
        "https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/cloudfront-limits.html", "2026-12-15",
    ),
    Source(
        "F10", "Amazon S3: precios (modelo de cobro)",
        "Se cobra almacenamiento, solicitudes y recuperación de datos, y transferencia; la transferencia de entrada desde "
        "Internet no se cobra. Este documento no reproduce tarifas.",
        "https://aws.amazon.com/s3/pricing/", "2026-12-15",
    ),
    Source(
        "F11", "AWS Lambda: precios (modelo de cobro)",
        "Se cobra por solicitudes atendidas y por duración de la ejecución en GB-segundo, según la memoria asignada. "
        "Este documento no reproduce tarifas.",
        "https://aws.amazon.com/lambda/pricing/", "2026-12-15",
    ),
    Source(
        "F12", "Amazon API Gateway: precios (modelo de cobro)",
        "Se cobra por las llamadas recibidas y por los datos transferidos de salida (APIs REST y HTTP). Este documento no "
        "reproduce tarifas.",
        "https://aws.amazon.com/api-gateway/pricing/", "2026-12-15",
    ),
    Source(
        "F13", "Amazon EFS: precios (modelo de cobro)",
        "Se cobra el almacenamiento primario y de respaldo, y la actividad de lectura, escritura y movimiento entre "
        "clases de almacenamiento; el acceso desde otra zona de disponibilidad genera cargos de transferencia. EFS "
        "Standard indica latencias inferiores a un milisegundo para datos activos. Este documento no reproduce tarifas.",
        "https://aws.amazon.com/efs/pricing/", "2026-12-15",
    ),
    Source(
        "F14", "Amazon CloudFront: precios (modelo de cobro)",
        "Se paga por uso o con planes de tarifa fija mensual. CloudFront sirve contenido en caché desde ubicaciones de "
        "borde cercanas al usuario, termina TLS en el borde y protege frente a DDoS. Este documento no reproduce tarifas.",
        "https://aws.amazon.com/cloudfront/pricing/", "2026-12-15",
    ),
    Source(
        "F15", "Amazon CloudFront: cómo se calculan los cargos",
        "Los cargos se basan en la transferencia de datos de salida y en las solicitudes HTTP/HTTPS; no se cobra la "
        "transferencia desde servicios de AWS como Amazon S3.",
        "https://docs.aws.amazon.com/es_es/whitepapers/latest/how-aws-pricing-works/amazon-cloudfront.html", "2026-12-15",
    ),
)

#: Las cuatro estrategias de P-10. Una celda de texto no vacía por estrategia y dimensión; cada cifra cita su fuente.
STRATEGIES: Tuple[Strategy, ...] = (
    Strategy(S3_PRESIGNED_POST, "POST prefirmado a S3", True, {
        "size_limit": (
            "Una sola solicitud admite hasta 5 GB [F3]. POST Object es la forma alternativa de PUT para cargas desde el "
            "navegador [F4], de modo que se toma el mismo tope. La política del POST fija el máximo con "
            "`content-length-range` [F5]; la función generada lo toma de `--max-file-size`. Más de 5 GB exige carga "
            "multiparte [F3]."
        ),
        "cost": (
            "Modelo de cobro por uso: almacenamiento, solicitudes y transferencia de S3; la transferencia de entrada desde "
            "Internet no se cobra [F10]. La función que firma el POST se cobra por solicitud y duración [F11] y el API "
            "que la expone por llamada recibida [F12], pero ninguno de los dos recibe el archivo."
        ),
        "latency": (
            "El archivo va directo del cliente a S3, sin pasar por un nodo intermedio, lo que puede reducir la latencia "
            "[F6]. Añade una solicitud previa al API para obtener el POST firmado. Este documento no mide latencias."
        ),
        "contract": (
            "Cambia: el cliente deja de enviar `multipart/form-data` al backend y pasa a dos pasos. Primero pide al API el "
            "POST prefirmado y después envía el archivo directo a S3 con los campos recibidos. El cliente debe "
            "actualizarse."
        ),
        "security": (
            "El bucket queda privado y el cliente solo usa una política firmada, sin credenciales de AWS [F6]. La política "
            "del POST limita el tamaño (`content-length-range`), la clave y el `Content-Type` del objeto [F5]. El API que "
            "entrega el POST exige un authorizer y el POST caduca a los pocos minutos."
        ),
        "operations": (
            "Baja: un bucket y una función de firma, sin servidores ni VPC. Hay que configurar CORS del bucket, el "
            "authorizer del API y la actualización del cliente. Es la única estrategia con IaC generado por este Skill."
        ),
    }),
    Strategy(API_GATEWAY_LAMBDA, "Carga a través de API Gateway y Lambda", False, {
        "size_limit": (
            "Lambda admite 6 MB de carga síncrona [F1] y un API REST de API Gateway 10 MB [F2]; rige el menor, 6 MB. Un "
            "archivo mayor no cabe."
        ),
        "cost": (
            "Se cobra cada llamada recibida y los datos transferidos del API [F12], y cada invocación por solicitud y "
            "duración [F11]; como el archivo atraviesa la función, la duración crece con su tamaño. El almacenamiento "
            "final se cobra aparte."
        ),
        "latency": (
            "El archivo pasa por API Gateway y por la función antes de llegar al destino, un salto más que con S3 directo. "
            "El tiempo de espera de integración del API es de 29 s por defecto [F2], que acota la duración de la carga."
        ),
        "contract": (
            "Mínimo: el cliente puede seguir enviando el archivo al mismo endpoint en una sola solicitud; solo cambia dónde "
            "guarda el archivo el backend."
        ),
        "security": (
            "Conserva el authorizer y la autenticación actuales del endpoint, y el backend puede validar extensión y "
            "contenido antes de guardar. El archivo atraviesa la función, así que el tamaño queda acotado por los límites "
            "de la plataforma [F1][F2]."
        ),
        "operations": (
            "Media: una función que recibe y decodifica el cuerpo (por ejemplo `multipart/form-data`) y que hay que "
            "dimensionar en memoria y tiempo. No necesita VPC. Este Skill no genera su IaC."
        ),
    }),
    Strategy(EFS, "Sistema de archivos EFS", False, {
        "size_limit": (
            "Un archivo puede alcanzar 47,9 TiB en EFS [F7], pero antes tiene que llegar a una función o servicio que lo "
            "escriba. Con API Gateway y Lambda rigen 6 MB [F1] y 10 MB [F2]: EFS no elimina esos topes."
        ),
        "cost": (
            "Se cobra el almacenamiento usado (primario y de respaldo) y la actividad de lectura, escritura y movimiento "
            "entre clases de almacenamiento; acceder desde otra zona de disponibilidad genera cargos de transferencia "
            "[F13]. La función que escribe se cobra por solicitud y duración [F11]."
        ),
        "latency": (
            "Acceso por red (NFS) dentro de la VPC; EFS Standard indica latencias inferiores a un milisegundo para datos "
            "activos [F13]. El archivo sigue entrando por API Gateway y la función, igual que en la carga por API Gateway "
            "y Lambda."
        ),
        "contract": (
            "Mínimo, igual que la carga por API Gateway y Lambda: el cliente sigue enviando el archivo al backend y solo "
            "cambia dónde lo escribe (EFS montado en lugar del disco local)."
        ),
        "security": (
            "El acceso se controla con grupos de seguridad (tráfico NFS por el puerto 2049), puntos de acceso y, si el "
            "sistema de archivos tiene una política de IAM propia, permisos de `elasticfilesystem` [F8]. Exige poner la "
            "función en una VPC."
        ),
        "operations": (
            "Alta: la función debe estar en una VPC, con destinos de montaje en cada zona de disponibilidad, un punto de "
            "acceso y reglas de red para NFS [F8]. Los archivos quedan en un sistema de archivos cuyo respaldo y modo de "
            "rendimiento hay que administrar [F13]. Este Skill no genera su IaC."
        ),
    }),
    Strategy(CLOUDFRONT, "Distribución con CloudFront", False, {
        "size_limit": (
            "El cuerpo de una solicitud HTTP puede llegar a 64 GB [F9]; el límite efectivo lo fija el origen que haya "
            "detrás (S3 o API Gateway y Lambda). No almacena los archivos."
        ),
        "cost": (
            "Se paga por uso: transferencia de datos de salida y solicitudes HTTP/HTTPS [F15]; la página de precios "
            "también ofrece planes de tarifa fija [F14]. No se cobra la transferencia desde orígenes de AWS como S3 hacia "
            "CloudFront [F15]. Se suma al costo del origen."
        ),
        "latency": (
            "Sirve el contenido que se puede guardar en caché desde ubicaciones de borde cercanas al usuario [F14]. Las "
            "respuestas a POST y PUT no se guardan en caché [F9]: no acelera la carga con caché y sirve sobre todo para "
            "leer los archivos ya cargados."
        ),
        "contract": (
            "No cambia la forma de cargar por sí sola: es una capa delante del origen y la carga sigue necesitando una de "
            "las otras tres estrategias. Si se adopta, el cliente usa el dominio de la distribución."
        ),
        "security": (
            "Termina TLS cerca del usuario y ayuda a proteger frente a DDoS y otros ataques de aplicación [F14]. No "
            "sustituye la autorización de la carga: la política del POST o el authorizer del API siguen siendo necesarios."
        ),
        "operations": (
            "Media: una distribución con su origen, sus comportamientos de caché y su dominio. Solo aporta valor con "
            "lecturas frecuentes o usuarios lejos de la región del bucket. Este Skill no genera su IaC."
        ),
    }),
)


# ---------------------------------------------------------------------------
# Texto seguro para Markdown
# ---------------------------------------------------------------------------

_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_MARKER = re.compile(r"\[(F\d+)\]")


def _plain(value: Any) -> str:
    """Una sola línea, sin caracteres de control y sin acentos graves (que cerrarían un fragmento de código)."""
    text = "" if value is None else str(value)
    return " ".join(_CONTROL.sub(" ", text).split()).replace("`", "'")


def _code(value: Any) -> str:
    """Valor no confiable en texto corrido: un fragmento de código de una sola línea."""
    return "`" + (_plain(value) or NO_DATA) + "`"


def _code_cell(value: Any) -> str:
    """Valor no confiable en una celda de tabla: como `_code`, con las barras verticales escapadas."""
    return "`" + (_plain(value) or NO_DATA).replace("|", "\\|") + "`"


def _table_text(value: str) -> str:
    """Texto propio del módulo en una celda: una sola línea y barras verticales escapadas."""
    return " ".join(value.split()).replace("|", "\\|")


def _row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def _separator(columns: int) -> str:
    return "|" + "|".join(["---"] * columns) + "|"


def _validate_data() -> None:
    """R13.2: ninguna celda vacía; cada marcador `[Fn]` tiene su fuente y cada fuente se cita en alguna celda."""
    defined = {source.id for source in SOURCES}
    cited = set()
    for strategy in STRATEGIES:
        for key, label in DIMENSIONS:
            cell = strategy.cells.get(key)
            if not isinstance(cell, str) or not cell.strip(" *"):
                raise ValueError(f"STRATEGIES: «{strategy.name}» no tiene texto en la dimensión «{label}»")
            cited.update(_MARKER.findall(cell))
    if cited != defined:
        raise ValueError(f"STRATEGIES y SOURCES no coinciden: sin fuente {sorted(cited - defined)}, "
                         f"sin cita {sorted(defined - cited)}")


# ---------------------------------------------------------------------------
# StrategyEvaluator
# ---------------------------------------------------------------------------

class StrategyEvaluator:
    """Evalúa las estrategias de P-10 para los endpoints detectados y escribe `STORAGE_STRATEGY_EVALUATION.md`."""

    STRATEGIES = STRATEGIES
    DIMENSIONS = DIMENSIONS
    SOURCES = SOURCES

    def __init__(
        self,
        endpoints: Sequence[Mapping[str, Any]],
        max_file_size_mb: int,
        allowed_extensions: str,
        manifest: Optional[Mapping[str, Any]] = None,
    ) -> None:
        if not endpoints:
            raise ValueError("No hay endpoints de subida de archivos que evaluar")
        if isinstance(max_file_size_mb, bool) or not isinstance(max_file_size_mb, int) or max_file_size_mb <= 0:
            raise ValueError(f"--max-file-size debe ser un entero positivo de MB, no {max_file_size_mb!r}")
        extensions = self._normalise_extensions(allowed_extensions)
        if not extensions:
            raise ValueError("--allowed-extensions no contiene ninguna extensión")
        _validate_data()
        self.endpoints = sorted(
            (dict(endpoint) for endpoint in endpoints),
            key=lambda e: tuple(_plain(e.get(k)) for k in ("endpoint_id", "method", "path", "module")),
        )
        self.max_file_size_mb = max_file_size_mb
        self.allowed_extensions = extensions
        self._antipattern_locations = self._locations(manifest)

    # -- entradas -----------------------------------------------------------

    @staticmethod
    def _normalise_extensions(raw: str) -> List[str]:
        """Igual que el generador: sin espacios ni punto inicial, en minúsculas, sin vacíos ni repetidos."""
        items: List[str] = []
        for item in str(raw).split(","):
            item = item.strip().lstrip(".").lower()
            if item and item not in items:
                items.append(item)
        return items

    @staticmethod
    def _locations(manifest: Optional[Mapping[str, Any]]) -> Dict[str, str]:
        """Ubicación de `AP-local-filesystem` por id de endpoint, tomada del manifiesto (vacío si no hay manifiesto)."""
        found: Dict[str, str] = {}
        modules = manifest.get("modules", []) if isinstance(manifest, Mapping) else []
        for module in modules if isinstance(modules, list) else []:
            endpoints = module.get("endpoints", []) if isinstance(module, Mapping) else []
            for endpoint in endpoints if isinstance(endpoints, list) else []:
                if not isinstance(endpoint, Mapping):
                    continue
                for pattern in endpoint.get("anti_patterns", []) or []:
                    if isinstance(pattern, Mapping) and pattern.get("code") == FILESYSTEM_ANTIPATTERN:
                        found.setdefault(_plain(endpoint.get("id")), _plain(pattern.get("location")))
        return found

    # -- estrategias --------------------------------------------------------

    @property
    def iac_strategy(self) -> Strategy:
        """La única estrategia con IaC generado: el POST prefirmado a S3 (R13.4)."""
        return next(strategy for strategy in STRATEGIES if strategy.has_iac)

    def strategies_without_iac(self) -> List[Strategy]:
        """Estrategias evaluadas que quedan sin IaC, en el orden de `STRATEGIES` (R13.4)."""
        return [strategy for strategy in STRATEGIES if not strategy.has_iac]

    def verdicts(self) -> List[Verdict]:
        """Veredicto de cada estrategia con el valor de `--max-file-size`, en el orden de `STRATEGIES`."""
        size = self.max_file_size_mb
        by_key = {strategy.key: strategy for strategy in STRATEGIES}
        return [
            self._s3_verdict(by_key[S3_PRESIGNED_POST], size),
            self._api_gateway_verdict(by_key[API_GATEWAY_LAMBDA], size),
            self._efs_verdict(by_key[EFS], size),
            Verdict(by_key[CLOUDFRONT], COMPLEMENT, (
                "No sustituye a una estrategia de carga: distribuye contenido desde un origen (S3 o el API) y no guarda "
                "en caché las respuestas a POST ni a PUT [F9]. Sirve como complemento para leer los archivos ya cargados."
            )),
        ]

    @staticmethod
    def _s3_verdict(strategy: Strategy, size: int) -> Verdict:
        if size <= S3_SINGLE_REQUEST_MB:
            return Verdict(strategy, RECOMMENDED, (
                f"Los {size} MB configurados caben en una sola solicitud (hasta 5 GB [F3]) y el archivo viaja del "
                f"cliente a S3 sin pasar por la función ni por API Gateway [F6]."
            ))
        return Verdict(strategy, RECOMMENDED_WITH_RESERVATIONS, (
            f"Los {size} MB configurados superan los 5 GB que admite una sola solicitud [F3]: haría falta carga "
            f"multiparte, que este Skill no genera. Sigue siendo la única estrategia con IaC y el archivo no pasa por "
            f"la función."
        ))

    @staticmethod
    def _api_gateway_verdict(strategy: Strategy, size: int) -> Verdict:
        if size <= LAMBDA_SYNC_PAYLOAD_MB:
            return Verdict(strategy, VIABLE, (
                f"Los {size} MB configurados caben en los 6 MB de carga síncrona de Lambda [F1] y en los 10 MB de API "
                f"Gateway [F2]. El archivo ocuparía la función, y un `--max-file-size` mayor de 6 la descartaría."
            ))
        if size <= API_GATEWAY_PAYLOAD_MB:
            return Verdict(strategy, DISCARDED, (
                f"Los {size} MB configurados superan los 6 MB de carga síncrona que admite Lambda [F1]; API Gateway por "
                f"sí solo admitiría hasta 10 MB [F2], pero rige el menor de los dos límites."
            ))
        return Verdict(strategy, DISCARDED, (
            f"Lambda admite 6 MB de carga síncrona [F1] y API Gateway 10 MB [F2]; los {size} MB configurados superan "
            f"ambos límites."
        ))

    @staticmethod
    def _efs_verdict(strategy: Strategy, size: int) -> Verdict:
        if size <= LAMBDA_SYNC_PAYLOAD_MB:
            return Verdict(strategy, VIABLE, (
                f"Los {size} MB configurados caben en los 6 MB de la función que escribiría el archivo [F1], pero EFS "
                f"obliga a poner la función en una VPC con destinos de montaje [F8] y añade recursos de red que el POST "
                f"prefirmado no necesita."
            ))
        return Verdict(strategy, DISCARDED, (
            f"EFS no es un canal de carga: el archivo debe llegar a una función que lo escriba en el sistema montado, y "
            f"esa función lo recibe por API Gateway y Lambda (6 MB síncronos [F1], 10 MB en API Gateway [F2]). Los "
            f"{size} MB configurados superan el límite aunque EFS admita archivos de 47,9 TiB [F7]."
        ))

    # -- recomendación (R13.3) ----------------------------------------------

    def recommend(self) -> List[Recommendation]:
        """Estrategia recomendada de cada endpoint, ordenados por id, con su justificación (R13.3)."""
        verdicts = {verdict.strategy.key: verdict for verdict in self.verdicts()}
        chosen = self.iac_strategy
        recommendations = []
        for endpoint in self.endpoints:
            recommendations.append(Recommendation(
                endpoint_id=_plain(endpoint.get("endpoint_id")),
                method=_plain(endpoint.get("method")),
                path=_plain(endpoint.get("path")),
                module=_plain(endpoint.get("module")),
                strategy=chosen,
                justification=tuple(self._justification(endpoint, verdicts)),
            ))
        return recommendations

    def _justification(self, endpoint: Mapping[str, Any], verdicts: Mapping[str, Verdict]) -> List[str]:
        """Al menos un dato del manifiesto (anti-patrón y ubicación) y otro de las opciones (tamaño y extensiones)."""
        size = self.max_file_size_mb
        endpoint_id = _plain(endpoint.get("endpoint_id"))
        lines: List[str] = []
        if endpoint.get("has_antipattern"):
            location = self._antipattern_locations.get(endpoint_id, "")
            where = f" ({_code(location)})" if location else ""
            lines.append(
                f"El manifiesto marca {_code(FILESYSTEM_ANTIPATTERN)} en {_code(endpoint_id)}{where}: el endpoint guarda "
                f"archivos en el disco del servidor, que Lambda no conserva."
            )
        else:
            path = _plain(endpoint.get("path"))
            keyword = next((word for word in SECONDARY_PATH_KEYWORDS if word in path.lower()), "")
            hint = f", un `POST` cuya ruta contiene {_code(keyword)}" if keyword else ""
            lines.append(
                f"El manifiesto no marca {_code(FILESYSTEM_ANTIPATTERN)} en este endpoint: se detectó por su ruta "
                f"{_code(path)}{hint} (detección secundaria)."
            )
        api = verdicts[API_GATEWAY_LAMBDA]
        outcome = "queda descartada" if api.status == DISCARDED else "sigue siendo viable"
        lines.append(f"Con `--max-file-size {size}`, la carga por API Gateway y Lambda {outcome}. {api.reason}")
        lines.append(f"Con ese mismo tamaño, el POST prefirmado a S3 queda así. {verdicts[S3_PRESIGNED_POST].reason}")
        lines.append(
            f"`--allowed-extensions`: {', '.join(f'`{e}`' for e in self.allowed_extensions)}. La función generada rechaza "
            f"las demás extensiones antes de firmar el POST."
        )
        criteria = (
            "Criterios que favorecen el POST prefirmado: el archivo no pasa por la función, así que no hay tope de 6 MB; "
            "es la única estrategia con IaC generado; a cambio, el cliente debe actualizarse a dos pasos."
        )
        if api.status == VIABLE:
            criteria += (
                " La carga por API Gateway y Lambda cambiaría menos el contrato del cliente, pero deja de servir si "
                "`--max-file-size` crece por encima de 6 MB."
            )
        lines.append(criteria)
        return lines

    # -- documento ----------------------------------------------------------

    def render(self, generated_on: Optional[str] = None) -> str:
        """Texto de `STORAGE_STRATEGY_EVALUATION.md` con las seis secciones del diseño, terminado en un salto de línea.

        El módulo no lee el reloj: la línea `Fecha de generación:` (D-16) solo se escribe si se pasa `generated_on`.
        """
        lines: List[str] = ["# Evaluación de estrategias de almacenamiento", ""]
        if generated_on is not None:
            lines += [f"Fecha de generación: {_plain(generated_on)}", ""]
        lines += [
            "Este documento compara las estrategias para reemplazar el guardado de archivos en el disco del servidor. Lo "
            "genera el Skill 04 a partir del manifiesto de migración y de las opciones indicadas, y no consulta la red. "
            "Las cifras proceden de la documentación oficial de AWS; cada una lleva un marcador como [F1] que remite a la "
            "sección 5.",
            "",
        ]
        lines += self._section_endpoints()
        lines += self._section_comparison()
        lines += self._section_recommendation()
        lines += self._section_iac()
        lines += self._section_sources()
        lines += [
            "## 6. Advertencia de revisión profesional",
            "",
            f"> {PROFESSIONAL_REVIEW_WARNING}",
            ">",
            f"> {PROPRIETARY_DEPENDENCY_NOTE}",
        ]
        return "\n".join(lines) + "\n"

    def write(self, output_dir: Union[str, Path], generated_on: Optional[str] = None) -> Path:
        """Escribe el documento en `output_dir` (UTF-8 sin BOM, saltos LF) y devuelve la ruta del archivo."""
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / EVALUATION_FILENAME
        path.write_bytes(self.render(generated_on).encode("utf-8"))
        return path

    def _section_endpoints(self) -> List[str]:
        keywords = ", ".join(f"`{word}`" for word in SECONDARY_PATH_KEYWORDS)
        lines = [
            "## 1. Endpoints detectados y parámetros usados",
            "",
            f"El Skill reconoce una subida de archivos por el anti-patrón `{FILESYSTEM_ANTIPATTERN}` del manifiesto. "
            f"Existe además una detección secundaria por ruta: un `POST` cuya ruta contiene alguna de estas palabras "
            f"({keywords}) también se incluye aunque el manifiesto no tenga ese anti-patrón. La columna «Detección» "
            f"indica cuál aplicó a cada endpoint.",
            "",
            _row(["Endpoint", "Método", "Ruta", "Módulo", "Detección"]),
            _separator(5),
        ]
        for endpoint in self.endpoints:
            detection = (f"`{FILESYSTEM_ANTIPATTERN}` en el manifiesto" if endpoint.get("has_antipattern")
                         else "Ruta de un POST (detección secundaria)")
            lines.append(_row([
                _code_cell(endpoint.get("endpoint_id")), _code_cell(endpoint.get("method")),
                _code_cell(endpoint.get("path")), _code_cell(endpoint.get("module")), detection,
            ]))
        extensions = ", ".join(f"`{extension}`" for extension in self.allowed_extensions)
        lines += [
            "",
            "Parámetros usados:",
            "",
            f"- `--max-file-size`: {self.max_file_size_mb} MB",
            f"- `--allowed-extensions`: {extensions}",
            "",
        ]
        return lines

    def _section_comparison(self) -> List[str]:
        lines = [
            "## 2. Comparación de estrategias por dimensión",
            "",
            "Ninguna celda reproduce importes: la columna «Costo» describe el modelo de cobro de cada servicio y la "
            "sección 5 enlaza su página oficial de precios.",
            "",
            _row(["Estrategia"] + [label for _, label in DIMENSIONS]),
            _separator(len(DIMENSIONS) + 1),
        ]
        for strategy in STRATEGIES:
            lines.append(_row([_table_text(strategy.name)] + [_table_text(strategy.cells[key]) for key, _ in DIMENSIONS]))
        lines.append("")
        return lines

    def _section_recommendation(self) -> List[str]:
        lines = [
            "## 3. Estrategia recomendada por endpoint",
            "",
            "Veredicto de cada estrategia con los parámetros usados:",
            "",
            _row(["Estrategia", "Veredicto", "Razón"]),
            _separator(3),
        ]
        for verdict in self.verdicts():
            lines.append(_row([_table_text(verdict.strategy.name), verdict.status, _table_text(verdict.reason)]))
        lines += ["", "Recomendación por endpoint:", ""]
        for recommendation in self.recommend():
            lines.append(
                f"- {_code(recommendation.endpoint_id)} ({_code(recommendation.method)} {_code(recommendation.path)}): "
                f"**{recommendation.strategy.name}**."
            )
            lines += [f"  - {item}" for item in recommendation.justification]
        lines.append("")
        return lines

    def _section_iac(self) -> List[str]:
        verdicts = {verdict.strategy.key: verdict for verdict in self.verdicts()}
        lines = [
            "## 4. Estrategia con IaC generado y estrategias sin IaC",
            "",
            "El Skill genera IaC únicamente de la estrategia seleccionada:",
            "",
            f"- **{self.iac_strategy.name}**: con IaC generado (`template-s3.yaml`, `template-presigned-lambda.yaml` y "
            f"`presigned-function/`).",
            "",
            "Estrategias evaluadas que quedan sin IaC:",
            "",
        ]
        for strategy in self.strategies_without_iac():
            lines.append(f"- **{strategy.name}**: sin IaC (veredicto: {verdicts[strategy.key].status}).")
        lines += [
            "",
            "Si se adopta una de ellas, su IaC debe escribirse aparte: este Skill no lo genera.",
            "",
        ]
        return lines

    @staticmethod
    def _section_sources() -> List[str]:
        lines = [
            "## 5. Fuentes y fecha de las cifras",
            "",
            "Cada marcador `[Fn]` de las secciones anteriores corresponde a una fila de esta tabla. Las cifras se "
            "verificaron en la documentación oficial de AWS en la fecha de consulta indicada; AWS puede cambiarlas, así "
            "que conviene revisarlas antes de decidir. Ninguna cifra de costo se reproduce: las filas de precios solo "
            "respaldan el modelo de cobro y enlazan la página oficial, donde están las tarifas vigentes.",
            "",
            _row(["Id", "Tema", "Dato consultado", "Fuente", "Fecha de consulta"]),
            _separator(5),
        ]
        for source in SOURCES:
            lines.append(_row([
                source.id, _table_text(source.subject), _table_text(source.value), f"<{source.url}>", source.consulted_on,
            ]))
        lines.append("")
        return lines


__all__ = [
    "API_GATEWAY_LAMBDA", "API_GATEWAY_PAYLOAD_MB", "CLOUDFRONT", "COMPLEMENT", "DIMENSIONS", "DISCARDED", "EFS",
    "EVALUATION_FILENAME", "FILESYSTEM_ANTIPATTERN", "LAMBDA_SYNC_PAYLOAD_MB", "PROFESSIONAL_REVIEW_WARNING",
    "PROPRIETARY_DEPENDENCY_NOTE", "RECOMMENDED", "RECOMMENDED_WITH_RESERVATIONS", "Recommendation", "S3_PRESIGNED_POST",
    "S3_SINGLE_REQUEST_MB", "SECONDARY_PATH_KEYWORDS", "SOURCES", "STRATEGIES", "Source", "Strategy", "StrategyEvaluator",
    "VIABLE", "Verdict",
]
