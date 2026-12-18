"""
observability.py: Skill 05 (C05.4, `ObservabilityBuilder`): plantilla SAM de observabilidad en CloudWatch (R17.1 a R17.4).

Módulo hermano de `validate_infrastructure.py` (D-3): solo biblioteca estándar y el lector `template_inventory.py`, sin red,
sin programas externos y sin reloj. Lee las plantillas que generaron los Skills 02 a 04 y devuelve los archivos de
`observability/` como bytes; `write` los escribe. No ejecuta nada de lo que genera y no toca ningún otro archivo de la
salida (ALC-X: no modifica el código de los handlers ni las plantillas de las funciones).

API
    ObservabilityBuilder(manifest, serverless_dir).build(observability_dir=None) -> ObservabilityOutput
    ObservabilityBuilder(manifest, serverless_dir).write(observability_dir=None)  -> ObservabilityOutput
    generate_observability(manifest_path, serverless_dir, observability_dir=None) -> ObservabilityOutput

`ObservabilityOutput.files` va de la ruta relativa a `observability/` (con `/`) a los bytes (UTF-8 sin BOM, LF):
`template-observability.yaml` y `OBSERVABILITY_GUIDE.md`. `notes` son avisos en español (solo nombres de archivo, nunca
carpetas) de lo que no se pudo cubrir. `destination` es la carpeta de destino (por defecto `<serverless_dir>/observability`).
El Manifiesto es opcional (`None`): solo da el nombre de cada módulo para el nombre de su tablero. Un Manifiesto ilegible
en `generate_observability` lanza `ObservabilityError` (subclase de `ValueError`).

Qué plantillas cuentan: la de la última fase del API (`strangler/phases/template-api-phase-<N>.yaml`, con N comparado como
número; sin fases, `strangler/template-api-gateway.yaml`) y las demás plantillas de la salida (authorizer, prefirmada,
base de datos...). No cuentan las fases anteriores, `strangler/rollback/`, las carpetas `validation/`, `observability/` y
`operations/`, ni las carpetas ocultas o de herramientas (`.aws-sam/`, `node_modules/`).

Qué genera, por función Lambda de esas plantillas
  * tres alarmas de `AWS/Lambda`: errores (`Errors`), limitación de concurrencia (`Throttles`) y duración (`Duration`, p95);
  * un grupo de logs `/aws/lambda/<función>` con retención por parámetro, salvo que la plantilla de la función ya lo defina
    (el authorizer tiene el suyo: un segundo grupo con el mismo nombre chocaría al desplegar);
  * un filtro de métricas sobre ese grupo, con un espacio de nombres propio (parámetro).
y además: alarmas del API (`5XXError` y `Latency` de `AWS/ApiGateway`, con `ApiName` y la etapa; `ApiId` se importa y se cita
en la descripción), de la capa de datos (`DatabaseConnections` del RDS Proxy con `ProxyName` y `ServerlessDatabaseCapacity`
de Aurora con `DBClusterIdentifier`, ambos derivados del primer segmento de los exports `DBProxyEndpoint` y
`DBClusterEndpoint`), un tablero por módulo y uno de plataforma, y un tema SNS con una suscripción de correo condicional.

De dónde sale el nombre de una función: si la plantilla exporta `<Id>Name` (el patrón `<Modulo>FunctionName` del Skill 03) se
importa con `Fn::ImportValue`; si no, se usa su `FunctionName` fijo, y los parámetros de esa expresión se heredan con su valor
por defecto (`EnvironmentName` se comparte; los demás se renombran con el prefijo de la función). Una función sin ninguna de
las dos se informa en `notes` y no se cubre.

Los umbrales de las alarmas y la retención de los logs son parámetros `Number` con valor por defecto (R17.3); cada métrica
tiene su propio parámetro porque sus unidades difieren; solo se declaran los parámetros que algo usa. Las salidas de la
plantilla no usan `Fn::ImportValue` (cfn-lint da W6001). La etapa del API no lleva registro de ejecución ni de acceso y no
se crea `AWS::ApiGateway::Account` (la cuenta no tiene `cloudwatchRoleArn`); no se crean roles IAM.

Reglas del módulo: determinista (mismo inventario y opciones, mismos bytes; los módulos van ordenados por nombre), UTF-8 sin
BOM, LF, compatible con Python 3.9 y sin rutas ni datos personales.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from template_inventory import TemplateInventory, TemplateInventoryError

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

TEMPLATE_FILENAME = "template-observability.yaml"
GUIDE_FILENAME = "OBSERVABILITY_GUIDE.md"
OBSERVABILITY_DIRNAME = "observability"

#: Carpetas de primer nivel de la salida que no contienen plantillas de los Skills 02 a 04.
SKIPPED_FOLDERS = ("validation", "observability", "operations")
#: Carpetas de herramientas que no son parte de la salida; las ocultas (que empiezan por punto) tampoco cuentan.
IGNORED_FOLDERS = ("node_modules", "__pycache__")
PHASE_TEMPLATE = re.compile(r"^strangler/phases/template-api-phase-(\d+)\.ya?ml$", re.IGNORECASE)
INITIAL_API_TEMPLATE = "strangler/template-api-gateway.yaml"
PHASES_FOLDER, ROLLBACK_FOLDER = "strangler/phases/", "strangler/rollback/"
DEFAULT_ENVIRONMENT = "taller"
#: Un archivo YAML se lee como plantilla solo si declara alguna de estas secciones de primer nivel.
LOOKS_LIKE_TEMPLATE = re.compile(r"^(?:Resources|AWSTemplateFormatVersion|Transform):", re.MULTILINE)
#: Seudoparámetros que una expresión `Fn::Sub` de otra plantilla puede conservar tal cual.
PSEUDO_PARAMETERS = ("AWS::Region", "AWS::AccountId", "AWS::Partition", "AWS::URLSuffix")
#: Valores que acepta `RetentionInDays` de `AWS::Logs::LogGroup`.
RETENTION_DAYS = (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653)
ALARM_PERIOD_SECONDS = 300
LOG_ERROR_PATTERN = "?ERROR ?CRITICAL ?Traceback"


class ObservabilityError(ValueError):
    """No se pudo generar la observabilidad (por ejemplo, un Manifiesto ilegible). El mensaje nombra solo el archivo."""


@dataclass
class ObservabilityOutput:
    files: Dict[str, bytes] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    destination: Optional[Path] = None


# ---------------------------------------------------------------------------
# Parámetros de la plantilla generada
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Param:
    """Un parámetro de la plantilla: `default` None significa sin valor por defecto."""
    name: str
    type: str
    default: Any
    description: str
    minimum: Optional[int] = None
    allowed: Tuple[int, ...] = ()
    pattern: Optional[str] = None


def _threshold(name: str, default: Any, description: str) -> _Param:
    return _Param(name, "Number", default, description, minimum=0)


#: Parámetros fijos de la plantilla, en el orden en que se escriben. Los demás (nombres heredados de otras plantillas y la
#: etapa del API) se crean según lo que se lee. Los valores por defecto los documenta la guía (R17.3).
FIXED_PARAMETERS: Tuple[_Param, ...] = (
    _Param("EnvironmentName", "String", DEFAULT_ENVIRONMENT,
           "Nombre del entorno; debe coincidir con el de los stacks de los Skills 02 a 04, porque los nombres de los exports "
           "empiezan por este valor"),
    _Param("AlertEmail", "String", "",
           "Correo que recibe las alarmas (SNS envía un mensaje de confirmación); vacío no crea la suscripción",
           pattern=r"^$|^[^@\s]+@[^@\s]+$"),
    _Param("LogRetentionDays", "Number", 14,
           "Días de retención de los grupos de logs que crea esta plantilla (valores que acepta CloudWatch Logs)",
           allowed=RETENTION_DAYS),
    _Param("LogMetricsNamespace", "String", "ServerlessMigration/Logs",
           "Espacio de nombres de las métricas personalizadas que producen los filtros de métricas"),
    _threshold("ErrorsThreshold", 1,
               "Errores de una función en 5 minutos a partir de los cuales se activa la alarma de errores"),
    _threshold("ThrottlesThreshold", 1,
               "Invocaciones limitadas por concurrencia en 5 minutos que activan la alarma de limitación"),
    _threshold("DurationP95ThresholdMs", 5000,
               "Duración p95 de una función, en milisegundos, que activa la alarma de duración; ajústela al Timeout y al "
               "acuerdo de nivel de servicio"),
    _threshold("Api5xxThreshold", 1, "Respuestas 5XX del API en 5 minutos que activan la alarma del API"),
    _threshold("ApiLatencyP95ThresholdMs", 3000,
               "Latencia p95 del API, en milisegundos, que activa la alarma de latencia"),
    _threshold("ProxyConnectionsThreshold", 80,
               "Conexiones abiertas en el RDS Proxy que activan la alarma; ajústelo al max_connections de la base"),
    _threshold("AuroraCapacityThreshold", 1.5,
               "Capacidad de Aurora Serverless, en ACU, que activa la alarma; ajústela cerca del MaxCapacity configurado"),
)
PARAMETER_ORDER = tuple(param.name for param in FIXED_PARAMETERS)
FIXED_BY_NAME = {param.name: param for param in FIXED_PARAMETERS}
API_STAGE_PARAMETER = "ApiStageName"


# ---------------------------------------------------------------------------
# Texto YAML
# ---------------------------------------------------------------------------

def _q(text: Any) -> str:
    """Escalar YAML entre comillas simples."""
    return "'" + re.sub(r"'", "''", str(text)) + "'"


def _sub(text: str) -> str:
    """Valor `Fn::Sub` si el texto tiene `${...}` y un escalar entre comillas si no."""
    return "!Sub " + _q(text) if "${" in text else _q(text)


def _scalar(value: Any) -> str:
    if isinstance(value, str):
        return _q(value)
    return repr(value)


def _lines(text: str, pad: int) -> List[str]:
    return [" " * pad + line if line else line for line in text.split("\n")]


def _ident(text: str) -> str:
    """Id lógico de CloudFormation (solo letras y dígitos)."""
    return re.sub(r"[^A-Za-z0-9]", "", text)


def _parameter_block(param: _Param) -> List[str]:
    lines = [f"  {param.name}:", f"    Type: {param.type}"]
    if param.default is not None:
        lines.append(f"    Default: {_scalar(param.default)}")
    if param.allowed:
        lines.append("    AllowedValues: [" + ", ".join(str(value) for value in param.allowed) + "]")
    if param.minimum is not None:
        lines.append(f"    MinValue: {param.minimum}")
    if param.pattern is not None:
        lines.append(f"    AllowedPattern: {_q(param.pattern)}")
        lines.append("    ConstraintDescription: 'Un correo válido o vacío'")
    lines.append(f"    Description: {_q(param.description)}")
    return lines


# ---------------------------------------------------------------------------
# Lectura de las plantillas de la salida
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Source:
    """Cómo se obtiene el nombre de una función: `import` (nombre de un export) o `name` (su `FunctionName`)."""
    kind: str
    text: str


@dataclass(frozen=True)
class _Function:
    logical_id: str
    base: str                      # id sin el sufijo `Function`: prefijo de los ids de sus recursos
    path: str                      # plantilla donde se define (ruta relativa a la salida)
    module: Optional[str]          # nombre del módulo si la define la plantilla del API; None si es una función de apoyo
    source: _Source
    own_log_group: Optional[str]   # id lógico del grupo de logs que ya define su plantilla, si lo hay


@dataclass(frozen=True)
class _Api:
    name: str                      # expresión del nombre del API (texto de `Fn::Sub` o literal)
    stage: Optional[str]           # valor por defecto de la etapa; None si la plantilla no define etapa
    api_id_export: Optional[str]   # nombre del export `ApiId`, si existe


@dataclass
class _Plan:
    """Lo leído de la salida y lo que se va a generar a partir de ello."""
    environment: str = DEFAULT_ENVIRONMENT
    functions: List[_Function] = field(default_factory=list)
    api: Optional[_Api] = None
    proxy_export: Optional[str] = None
    cluster_export: Optional[str] = None
    extra_parameters: Dict[str, _Param] = field(default_factory=dict)
    module_names: Dict[str, str] = field(default_factory=dict)   # nombre sin símbolos y en minúsculas -> nombre del Manifiesto
    notes: List[str] = field(default_factory=list)


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def _scalar_expression(raw: Optional[str]) -> Optional[Tuple[str, bool]]:
    """(texto, es_sub) de un valor escalar de una plantilla: `!Sub '...'`, un texto entre comillas o un texto plano."""
    if raw is None:
        return None
    text, is_sub = raw.strip(), False
    tagged = re.match(r"^!Sub\s+(.*)$", text, re.DOTALL)
    if tagged:
        text, is_sub = tagged.group(1).strip(), True
    if not text or text[0] in "!{[&*|>%@`-?":
        return None
    if len(text) >= 2 and text[0] == text[-1] == "'":
        text = re.sub(r"''", "'", text[1:-1])
    elif len(text) >= 2 and text[0] == text[-1] == '"':
        text = re.sub(r'\\(["\\])', r"\1", text[1:-1])
    elif text[0] in "'\"":
        return None
    if not text or "\n" in text or (not is_sub and "${" in text):
        return None
    return text, is_sub


def _translate(raw: Optional[str], inventory: TemplateInventory, prefix: str) -> Tuple[Optional[str], Dict[str, _Param], str]:
    """
    Pasa una expresión de otra plantilla a esta: (texto, parámetros nuevos, motivo si no se puede). `EnvironmentName` y los
    seudoparámetros se conservan; cualquier otro parámetro de la plantilla de origen se renombra con `prefix` y se hereda con
    su valor por defecto; cualquier otra variable (el nombre del stack, un recurso) no se puede resolver aquí.
    """
    parsed = _scalar_expression(raw)
    if parsed is None:
        return None, {}, "no se puede leer como un texto o un `Fn::Sub`"
    text, is_sub = parsed
    inherited: Dict[str, _Param] = {}
    if is_sub:
        for variable in dict.fromkeys(re.findall(r"\$\{([^}]*)\}", text)):
            if variable in PSEUDO_PARAMETERS or variable == "EnvironmentName":
                continue
            if not re.fullmatch(r"[A-Za-z0-9]+", variable) or variable not in inventory.parameters:
                return None, {}, f"usa ${{{variable}}}, que la plantilla de observabilidad no conoce"
            new_name = prefix + variable
            source = inventory.parameters[variable]
            inherited[new_name] = _Param(new_name, "String", source.default,
                                         f"Valor de {variable} de la plantilla de la función {prefix}; se usa en su nombre")
            text = re.sub(r"\$\{" + re.escape(variable) + r"\}", "${" + new_name + "}", text)
    return text, inherited, ""


def _template_files(root: Path) -> List[Tuple[str, Path]]:
    """(ruta relativa con `/`, ruta) de las plantillas YAML de la salida que pueden contar, en orden alfabético."""
    found = []
    if not root.is_dir():
        return found
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in (".yaml", ".yml"):
            continue
        parts = path.relative_to(root).parts
        if len(parts) > 1 and parts[0] in SKIPPED_FOLDERS:
            continue
        if any(part.startswith(".") or part in IGNORED_FOLDERS for part in parts[:-1]):
            continue
        found.append(("/".join(parts), path))
    return sorted(found, key=lambda item: item[0])


def _select_templates(files: List[Tuple[str, Path]]) -> Tuple[Optional[str], List[Tuple[str, Path]]]:
    """La ruta de la plantilla del API (la última fase) y las plantillas que se leen, con la del API primero."""
    phases = sorted(((int(match.group(1)), rel) for rel, _ in files for match in [PHASE_TEMPLATE.match(rel)] if match),
                    key=lambda item: (item[0], item[1]))
    api_path = phases[-1][1] if phases else (INITIAL_API_TEMPLATE if INITIAL_API_TEMPLATE in dict(files) else None)
    chosen = []
    for rel, path in files:
        if rel == api_path:
            continue
        if rel.startswith((PHASES_FOLDER, ROLLBACK_FOLDER)) or (phases and rel == INITIAL_API_TEMPLATE):
            continue
        chosen.append((rel, path))
    api_files = [(rel, path) for rel, path in files if rel == api_path]
    return api_path, api_files + chosen


def _read_template(path: Path, notes: List[str]) -> Optional[TemplateInventory]:
    """El inventario de una plantilla; un YAML que no es una plantilla se ignora y una plantilla ilegible se anota."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        text = ""
    if text and not LOOKS_LIKE_TEMPLATE.search(text):
        return None
    try:
        return TemplateInventory.read(path)
    except TemplateInventoryError as error:
        notes.append(str(error))
        return None


def _function_base(logical_id: str, taken: Dict[str, int]) -> str:
    stem = _ident(logical_id)
    base = stem[:-len("Function")] if stem.endswith("Function") and len(stem) > len("Function") else stem
    base = base or "Funcion"
    taken[base] = taken.get(base, 0) + 1
    return base if taken[base] == 1 else f"{base}{taken[base]}"


def _own_log_group(inventory: TemplateInventory, logical_id: str, raw_name: Optional[str]) -> Optional[str]:
    """Id del grupo de logs `/aws/lambda/...` que la plantilla de la función ya define para ella, si lo hay."""
    fixed = _scalar_expression(raw_name)
    for group in inventory.find("AWS::Logs::LogGroup"):
        name = group.property("LogGroupName") or ""
        if "/aws/lambda/" not in name:
            continue
        if "${" + logical_id + "}" in name or re.search(r"!Ref\s+" + re.escape(logical_id) + r"\b", name) \
                or (fixed is not None and fixed[0] in name):
            return group.logical_id
    return None


def _function_source(inventory: TemplateInventory, resource: Any, base: str) -> Tuple[Optional[_Source], Dict[str, _Param], str]:
    """El nombre de una función: su export `<Id>Name` si lo hay y, si no, su `FunctionName` fijo. Motivo si no se puede."""
    reasons = []
    exported = next((out for out in inventory.outputs if out.logical_id == resource.logical_id + "Name" and out.export_name), None)
    if exported is not None:
        text, params, reason = _translate(exported.export_name, inventory, base)
        if text is not None:
            return _Source("import", text), params, ""
        reasons.append(f"su export {exported.logical_id} {reason}")
    raw_name = resource.property("FunctionName")
    if raw_name is not None:
        text, params, reason = _translate(raw_name, inventory, base)
        if text is not None:
            return _Source("name", text), params, ""
        reasons.append(f"su FunctionName {reason}")
    if not reasons:
        reasons.append(f"no tiene el export {resource.logical_id}Name ni un FunctionName fijo")
    return None, {}, "; ".join(reasons)


def _module_names(manifest: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    names: Dict[str, str] = {}
    modules = manifest.get("modules") if isinstance(manifest, Mapping) else None
    for module in modules if isinstance(modules, list) else []:
        name = module.get("name") if isinstance(module, Mapping) else None
        if isinstance(name, str) and name.strip():
            names.setdefault(re.sub(r"[^a-z0-9]", "", name.lower()), name.strip())
    return names


def _read_api(inventory: TemplateInventory, plan: _Plan) -> None:
    """El API de la plantilla de la última fase: su nombre, su etapa y el export `ApiId`."""
    rest = next(iter(inventory.find("AWS::ApiGateway::RestApi")), None)
    if rest is None:
        plan.notes.append("No hay un recurso AWS::ApiGateway::RestApi en la plantilla de la última fase: sin alarmas del API.")
        return
    text, inherited, reason = _translate(rest.property("Name"), inventory, "Api")
    if text is None:
        plan.notes.append(f"El nombre del API {reason}: sin alarmas del API.")
        return
    plan.extra_parameters.update(inherited)
    stage = next(iter(inventory.find("AWS::ApiGateway::Stage")), None)
    stage_name = None
    if stage is not None:
        raw = (stage.property("StageName") or "").strip()
        reference = re.match(r"^!Ref\s+(\S+)$", raw)
        if reference and reference.group(1) in inventory.parameters:
            stage_name = inventory.parameters[reference.group(1)].default
        elif raw and not raw.startswith(("!", "{", "[")):
            stage_name = raw
    api_id = next((out for out in inventory.outputs if out.logical_id == "ApiId" and out.export_name), None)
    export = None
    if api_id is not None:
        export, inherited_export, _ = _translate(api_id.export_name, inventory, "Api")
        plan.extra_parameters.update(inherited_export if export is not None else {})
    plan.api = _Api(text, stage_name or None, export)


def _read_data_layer(inventories: List[TemplateInventory], plan: _Plan) -> None:
    """Los exports `DBProxyEndpoint` y `DBClusterEndpoint`, de los que salen los nombres del proxy y del clúster."""
    for output_name, attribute, what in (("DBProxyEndpoint", "proxy_export", "conexiones del RDS Proxy"),
                                         ("DBClusterEndpoint", "cluster_export", "capacidad de Aurora")):
        found = None
        for inventory in inventories:
            exported = next((out for out in inventory.outputs if out.logical_id == output_name and out.export_name), None)
            if exported is not None:
                found, inherited, _ = _translate(exported.export_name, inventory, output_name)
                if found is not None:
                    plan.extra_parameters.update(inherited)
                break
        if found is None:
            plan.notes.append(f"No hay una salida {output_name} con export en las plantillas: sin alarma de {what} de la base de datos.")
        setattr(plan, attribute, found)


def read_plan(manifest: Optional[Mapping[str, Any]], serverless_dir: Path) -> _Plan:
    """Lee las plantillas de la salida y decide qué se cubre (sin escribir nada)."""
    plan = _Plan(module_names=_module_names(manifest))
    api_path, selected = _select_templates(_template_files(serverless_dir))
    inventories: List[TemplateInventory] = []
    taken: Dict[str, int] = {}
    environment_known = False
    for rel, path in selected:
        inventory = _read_template(path, plan.notes)
        if inventory is None:
            continue
        inventories.append(inventory)
        is_api = rel == api_path
        environment = inventory.parameters.get("EnvironmentName")
        if environment is not None and environment.default and not environment_known:
            plan.environment, environment_known = environment.default, True
        if is_api:
            _read_api(inventory, plan)
        for resource in inventory.functions():
            base = _function_base(resource.logical_id, taken)
            source, inherited, reason = _function_source(inventory, resource, base)
            if source is None:
                plan.notes.append(f"{inventory.source}: la función {resource.logical_id} no se cubre: {reason}.")
                continue
            plan.extra_parameters.update(inherited)
            plan.functions.append(_Function(
                resource.logical_id, base, rel, base if is_api else None, source,
                _own_log_group(inventory, resource.logical_id, resource.property("FunctionName"))))
    if api_path is None:
        plan.notes.append("No hay una plantilla del API (strangler/phases/ o strangler/template-api-gateway.yaml): "
                          "sin alarmas del API.")
    _read_data_layer(inventories, plan)
    plan.functions.sort(key=lambda fn: (fn.module is None, fn.base.lower(), fn.base))
    return plan


# ---------------------------------------------------------------------------
# Generación de la plantilla
# ---------------------------------------------------------------------------

def _import_value(export_text: str, pad: int, key: str = "") -> List[str]:
    """Líneas de `Fn::ImportValue: !Sub '<export>'` con la sangría `pad`; con `key`, bajo esa clave."""
    if key:
        return [" " * pad + key + ":", " " * (pad + 2) + "Fn::ImportValue: " + _sub(export_text)]
    return [" " * pad + "Fn::ImportValue: " + _sub(export_text)]


def _first_segment(export_text: str, pad: int, key: str) -> List[str]:
    """Líneas de `<key>: !Select [0, !Split ['.', <ImportValue>]]`: el primer segmento del valor de un export."""
    margin = " " * pad
    return [f"{margin}{key}: !Select", f"{margin}  - 0", f"{margin}  - !Split", f"{margin}    - '.'",
            f"{margin}    - Fn::ImportValue: " + _sub(export_text)]


def _name_value(source: _Source, pad: int, key: str) -> List[str]:
    """Líneas de `<key>: <nombre de la función>` según de dónde sale el nombre."""
    if source.kind == "import":
        return _import_value(source.text, pad, key)
    return [" " * pad + key + ": " + _sub(source.text)]


def _log_group_name(source: _Source, pad: int) -> List[str]:
    """Líneas de `LogGroupName` para `/aws/lambda/<función>`."""
    margin = " " * pad
    if source.kind == "import":
        return ([f"{margin}LogGroupName: !Sub", f"{margin}  - '/aws/lambda/${{FunctionName}}'", f"{margin}  - FunctionName:"]
                + _import_value(source.text, pad + 6))
    return [f"{margin}LogGroupName: " + _sub("/aws/lambda/" + source.text)]


def _widget(title: str, metrics: List[List[Any]], stat: str, x: int, y: int) -> Dict[str, Any]:
    return {"type": "metric", "x": x, "y": y, "width": 12, "height": 6, "properties": {
        "title": title, "view": "timeSeries", "region": "${AWS::Region}", "stat": stat, "period": ALARM_PERIOD_SECONDS,
        "metrics": metrics}}


#: Prefijo del ARN de una alarma. El tablero cita las alarmas por su nombre y no con `${Alarma.Arn}`: así quien quite una alarma
#: de la plantilla no deja el tablero apuntando a un recurso que ya no existe (E1019 de cfn-lint).
ALARM_ARN_PREFIX = "arn:${AWS::Partition}:cloudwatch:${AWS::Region}:${AWS::AccountId}:alarm:"


def _alarm_widget(names: List[str], x: int, y: int) -> Dict[str, Any]:
    return {"type": "alarm", "x": x, "y": y, "width": 12, "height": 6,
            "properties": {"title": "Estado de las alarmas", "alarms": [ALARM_ARN_PREFIX + name for name in names]}}


def _dashboard_json(widgets: List[Dict[str, Any]]) -> List[str]:
    """El cuerpo del tablero: un widget por línea (más fácil de revisar que el JSON con sangría)."""
    lines = ["{", '  "widgets": [']
    for index, widget in enumerate(widgets):
        lines.append("    " + json.dumps(widget, ensure_ascii=False) + ("," if index < len(widgets) - 1 else ""))
    return lines + ["  ]", "}"]


class _Template:
    """Escribe `template-observability.yaml` a partir de lo leído (`_Plan`) y recuerda qué parámetros usa."""

    def __init__(self, plan: _Plan, manifest_modules: Dict[str, str]) -> None:
        self.plan = plan
        self.modules = manifest_modules
        self.used: set = set()
        self.alarm_names: Dict[str, str] = {}   # id lógico de la alarma -> texto de su `AlarmName`
        self.alarm_ids: List[str] = []
        self.dashboard_ids: List[str] = []
        self.resource_blocks: List[List[str]] = []

    # -- utilidades -------------------------------------------------------
    def add(self, lines: List[str]) -> None:
        """Añade un recurso y anota los parámetros a los que apunta (`!Ref X` y `${X}`)."""
        for line in lines:
            self.used.update(re.findall(r"!Ref\s+([A-Za-z0-9]+)", line))
            self.used.update(re.findall(r"\$\{([A-Za-z0-9]+)\}", line))
        self.resource_blocks.append(lines)

    def module_label(self, fn: _Function) -> str:
        key = re.sub(r"[^a-z0-9]", "", (fn.module or fn.base).lower())
        return re.sub(r"[^A-Za-z0-9_-]", "-", self.modules.get(key, fn.base.lower()))

    # -- alarmas ----------------------------------------------------------
    def alarm(self, logical_id: str, name: str, description: Any, namespace: str, metric: str,
              dimensions: List[str], statistic: str, threshold: str) -> None:
        """Una alarma con la forma común: periodo de 5 minutos, una evaluación y aviso al tema SNS."""
        statistic_line = "      ExtendedStatistic: p95" if statistic == "p95" else f"      Statistic: {statistic}"
        lines = [f"  {logical_id}:", "    Type: AWS::CloudWatch::Alarm", "    Properties:", f"      AlarmName: {_sub(name)}"]
        lines += description if isinstance(description, list) else [f"      AlarmDescription: {_q(description)}"]
        lines += [f"      Namespace: {namespace}", f"      MetricName: {_q(metric)}", "      Dimensions:"] + dimensions
        lines += [statistic_line, f"      Period: {ALARM_PERIOD_SECONDS}", "      EvaluationPeriods: 1",
                  f"      Threshold: !Ref {threshold}", "      ComparisonOperator: GreaterThanOrEqualToThreshold",
                  "      TreatMissingData: notBreaching", "      AlarmActions:", "        - !Ref AlertTopic"]
        self.alarm_ids.append(logical_id)
        self.alarm_names[logical_id] = name
        self.add(lines)

    def function_resources(self, fn: _Function) -> None:
        label = fn.base.lower()
        who = f"del módulo {self.module_label(fn)}" if fn.module else f"de la función {fn.logical_id}"
        dimension = ["        - Name: FunctionName"] + _name_value(fn.source, 10, "Value")
        signals = (("Errors", "Errors", "Sum", "ErrorsThreshold", "errores", f"Errores {who} en 5 minutos"),
                   ("Throttles", "Throttles", "Sum", "ThrottlesThreshold", "limitacion",
                    f"Invocaciones {who} limitadas por la concurrencia en 5 minutos"),
                   ("Duration", "Duration", "p95", "DurationP95ThresholdMs", "duracion",
                    f"Duración p95 {who} por encima del umbral, en milisegundos"))
        for signal, metric, statistic, parameter, word, text in signals:
            self.alarm(f"{fn.base}{signal}Alarm", "${EnvironmentName}-" + f"{label}-{word}", text + ".",
                       "AWS/Lambda", metric, dimension, statistic, parameter)
        if fn.own_log_group is None:
            self.add([f"  {fn.base}LogGroup:", "    Type: AWS::Logs::LogGroup", "    Properties:"]
                     + _log_group_name(fn.source, 6) + ["      RetentionInDays: !Ref LogRetentionDays"])
            target = [f"      LogGroupName: !Ref {fn.base}LogGroup"]
        else:
            target = _log_group_name(fn.source, 6)
        self.add([f"  {fn.base}ErrorLogsFilter:", "    Type: AWS::Logs::MetricFilter", "    Properties:"] + target
                 + [f"      FilterPattern: {_q(LOG_ERROR_PATTERN)}", "      MetricTransformations:",
                    f"        - MetricName: {fn.base}ErrorLogs", "          MetricNamespace: !Ref LogMetricsNamespace",
                    "          MetricValue: '1'"])

    def api_resources(self) -> None:
        api = self.plan.api
        if api is None:
            return
        dimensions = ["        - Name: ApiName", "          Value: " + _sub(api.name)]
        if api.stage is not None:
            dimensions += ["        - Name: Stage", f"          Value: !Ref {API_STAGE_PARAMETER}"]

        def description(text: str) -> Any:
            if api.api_id_export is None:
                return text + "."
            with_id = text + " del API ${ApiId}."
            return (["      AlarmDescription: !Sub", "        - " + _q(with_id), "        - ApiId:"]
                    + _import_value(api.api_id_export, 12))

        self.alarm("Api5xxAlarm", "${EnvironmentName}-api-5xx", description("Respuestas 5XX en 5 minutos"),
                   "AWS/ApiGateway", "5XXError", dimensions, "Sum", "Api5xxThreshold")
        self.alarm("ApiLatencyAlarm", "${EnvironmentName}-api-latencia",
                   description("Latencia p95 por encima del umbral, en milisegundos,"), "AWS/ApiGateway", "Latency",
                   dimensions, "p95", "ApiLatencyP95ThresholdMs")

    def data_resources(self) -> None:
        if self.plan.proxy_export is not None:
            self.alarm("ProxyConnectionsAlarm", "${EnvironmentName}-rds-proxy-conexiones",
                       "Conexiones abiertas en el RDS Proxy por encima del umbral.", "AWS/RDS", "DatabaseConnections",
                       ["        - Name: ProxyName"] + _first_segment(self.plan.proxy_export, 10, "Value"), "Maximum",
                       "ProxyConnectionsThreshold")
        if self.plan.cluster_export is not None:
            self.alarm("AuroraCapacityAlarm", "${EnvironmentName}-aurora-capacidad",
                       "Capacidad de Aurora Serverless (ACU) por encima del umbral.", "AWS/RDS",
                       "ServerlessDatabaseCapacity", ["        - Name: DBClusterIdentifier"]
                       + _first_segment(self.plan.cluster_export, 10, "Value"), "Maximum", "AuroraCapacityThreshold")

    # -- tableros ---------------------------------------------------------
    def dashboard(self, logical_id: str, name: str, widgets: List[Dict[str, Any]], variables: List[Tuple[str, str, str]]) -> None:
        """Un tablero; `variables` son (nombre, tipo, export): `import` pasa el valor del export y `segment` su primer segmento."""
        head = [f"  {logical_id}:", "    Type: AWS::CloudWatch::Dashboard", "    Properties:", f"      DashboardName: {_sub(name)}"]
        body = _dashboard_json(widgets)
        if not variables:
            lines = head + ["      DashboardBody: !Sub |"] + _lines("\n".join(body), 8)
        else:
            lines = head + ["      DashboardBody: !Sub", "        - |"] + _lines("\n".join(body), 10)
            for index, (variable, kind, export) in enumerate(variables):
                item = _import_value(export, 10, variable) if kind == "import" else _first_segment(export, 10, variable)
                if index == 0:
                    item[0] = "        - " + item[0][10:]
                lines += item
        self.dashboard_ids.append(logical_id)
        self.add(lines)

    def module_dashboard(self, fn: _Function) -> None:
        ref = "${FunctionName}" if fn.source.kind == "import" else fn.source.text
        invocations = [["AWS/Lambda", metric, "FunctionName", ref] for metric in ("Invocations", "Errors", "Throttles")]
        duration = [["AWS/Lambda", "Duration", "FunctionName", ref, {"stat": "p95", "label": "p95"}],
                    ["AWS/Lambda", "Duration", "FunctionName", ref, {"stat": "Average", "label": "Promedio"}]]
        widgets = [_widget("Invocaciones, errores y limitación", invocations, "Sum", 0, 0),
                   _widget("Duración en milisegundos", duration, "Average", 12, 0),
                   _widget("Líneas de error en los logs", [["${LogMetricsNamespace}", f"{fn.base}ErrorLogs"]], "Sum", 0, 6),
                   _alarm_widget([self.alarm_names[f"{fn.base}{signal}Alarm"] for signal in ("Errors", "Throttles", "Duration")],
                                 12, 6)]
        variables = [("FunctionName", "import", fn.source.text)] if fn.source.kind == "import" else []
        self.dashboard(f"{fn.base}Dashboard", "${EnvironmentName}-" + self.module_label(fn), widgets, variables)

    def platform_dashboard(self) -> None:
        """El tablero del API, de la capa de datos y de las funciones de apoyo (las que no son un módulo)."""
        plan, widgets, variables, alarms = self.plan, [], [], []

        def place(title: str, metrics: List[List[Any]], stat: str) -> None:
            index = len(widgets)
            widgets.append(_widget(title, metrics, stat, 12 * (index % 2), 6 * (index // 2)))

        if plan.api is not None:
            stage = ["Stage", "${" + API_STAGE_PARAMETER + "}"] if plan.api.stage is not None else []
            api = ["ApiName", plan.api.name] + stage
            place("API: solicitudes y errores", [["AWS/ApiGateway", metric] + api for metric in ("Count", "4XXError", "5XXError")], "Sum")
            place("API: latencia en milisegundos", [["AWS/ApiGateway", "Latency"] + api + [{"stat": "p95", "label": "p95"}],
                                                    ["AWS/ApiGateway", "Latency"] + api + [{"stat": "Average", "label": "Promedio"}]],
                  "Average")
            alarms += ["Api5xxAlarm", "ApiLatencyAlarm"]
        if plan.proxy_export is not None:
            variables.append(("ProxyName", "segment", plan.proxy_export))
            place("RDS Proxy: conexiones", [["AWS/RDS", "DatabaseConnections", "ProxyName", "${ProxyName}"]], "Maximum")
            alarms.append("ProxyConnectionsAlarm")
        if plan.cluster_export is not None:
            variables.append(("ClusterName", "segment", plan.cluster_export))
            place("Aurora: capacidad en ACU", [["AWS/RDS", "ServerlessDatabaseCapacity", "DBClusterIdentifier", "${ClusterName}"]], "Maximum")
            alarms.append("AuroraCapacityAlarm")
        support = [fn for fn in plan.functions if fn.module is None]
        refs = {}
        for fn in support:
            if fn.source.kind == "import":
                variables.append((f"{fn.base}Name", "import", fn.source.text))
                refs[fn.base] = "${" + fn.base + "Name}"
            else:
                refs[fn.base] = fn.source.text
            alarms += [f"{fn.base}{signal}Alarm" for signal in ("Errors", "Throttles", "Duration")]
        if support:
            place("Funciones de apoyo: errores y limitación",
                  [["AWS/Lambda", metric, "FunctionName", refs[fn.base]] for fn in support for metric in ("Errors", "Throttles")], "Sum")
            place("Funciones de apoyo: duración p95 en milisegundos",
                  [["AWS/Lambda", "Duration", "FunctionName", refs[fn.base], {"stat": "p95", "label": fn.base}] for fn in support],
                  "Average")
        if widgets:
            index = len(widgets)
            widgets.append(_alarm_widget([self.alarm_names[alarm] for alarm in alarms], 12 * (index % 2), 6 * (index // 2)))
            self.dashboard("PlatformDashboard", "${EnvironmentName}-plataforma", widgets, variables)

    # -- ensamblado -------------------------------------------------------
    def candidates(self) -> Dict[str, _Param]:
        found = {param.name: param for param in FIXED_PARAMETERS}
        found["EnvironmentName"] = _Param("EnvironmentName", "String", self.plan.environment, FIXED_BY_NAME["EnvironmentName"].description)
        api = self.plan.api
        if api is not None and api.stage is not None:
            found[API_STAGE_PARAMETER] = _Param(
                API_STAGE_PARAMETER, "String", api.stage,
                "Nombre de la etapa del API que miden las alarmas; debe coincidir con la etapa desplegada")
        found.update(self.plan.extra_parameters)
        return found

    def declared(self) -> List[_Param]:
        """Los parámetros que algo usa, en el orden en que se escriben."""
        found = self.candidates()
        used = (self.used | {"EnvironmentName", "AlertEmail"}) & set(found)
        extras = sorted(name for name in used if name not in FIXED_BY_NAME and name != API_STAGE_PARAMETER)
        order = [name for name in PARAMETER_ORDER if name in used] + ([API_STAGE_PARAMETER] if API_STAGE_PARAMETER in used else [])
        return [found[name] for name in order + extras]

    def build_resources(self) -> None:
        self.add(["  # Tema SNS que recibe las alarmas", "  AlertTopic:", "    Type: AWS::SNS::Topic", "    Properties:",
                  "      TopicName: !Sub '${EnvironmentName}-alertas'", "      DisplayName: !Sub '${EnvironmentName} alertas'"])
        self.add(["  AlertSubscription:", "    Type: AWS::SNS::Subscription", "    Condition: HasAlertEmail", "    Properties:",
                  "      TopicArn: !Ref AlertTopic", "      Protocol: email", "      Endpoint: !Ref AlertEmail"])
        for fn in self.plan.functions:
            kind = f"módulo {self.module_label(fn)}" if fn.module else "función de apoyo"
            self.resource_blocks.append([f"  # {fn.logical_id} ({kind}): alarmas, grupo de logs y filtro de métricas"])
            self.function_resources(fn)
        if self.plan.api is not None:
            self.resource_blocks.append(["  # Alarmas del API"])
            self.api_resources()
        if self.plan.proxy_export is not None or self.plan.cluster_export is not None:
            self.resource_blocks.append(["  # Alarmas de la capa de datos"])
            self.data_resources()
        if self.plan.functions or self.plan.api is not None or self.plan.proxy_export is not None \
                or self.plan.cluster_export is not None:
            self.resource_blocks.append(["  # Tableros: uno por módulo y uno de plataforma"])
        for fn in self.plan.functions:
            if fn.module:
                self.module_dashboard(fn)
        self.platform_dashboard()

    def render(self) -> str:
        self.build_resources()
        header = ["# " + PROFESSIONAL_REVIEW_WARNING, "#",
                  "# Skill 05 (C05.4): observabilidad en CloudWatch y X-Ray de las funciones, el API y la base de datos de la",
                  "# salida de los Skills 02 a 04. Los umbrales y la retención son parámetros; la guía OBSERVABILITY_GUIDE.md",
                  "# los documenta con su valor por defecto. Despliéguela después de los stacks de los Skills 02 a 04 y antes de",
                  "# la primera invocación de las funciones (ver la guía)."]
        parameters = ["Parameters:"]
        for param in self.declared():
            parameters += _parameter_block(param)
        lines = (header + ["AWSTemplateFormatVersion: '2010-09-09'", "Transform: AWS::Serverless-2016-10-31",
                           "Description: 'Observabilidad en CloudWatch y X-Ray: alarmas, tableros, filtros de métricas y tema SNS - Skill 05'",
                           ""] + parameters
                 + ["", "Conditions:", "  HasAlertEmail: !Not [!Equals [!Ref AlertEmail, '']]", "", "Resources:"])
        for block in self.resource_blocks:
            lines += block
        lines += ["", "Outputs:", "  AlertTopicArn:", "    Description: 'ARN del tema SNS que recibe las alarmas'",
                  "    Value: !Ref AlertTopic"]
        return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Guía
# ---------------------------------------------------------------------------

def _row(*cells: str) -> str:
    return "| " + " | ".join(cells) + " |"


def _default_cell(param: _Param) -> str:
    if param.default is None:
        return "(sin valor por defecto: obligatorio)"
    return "(vacío)" if param.default == "" else f"`{param.default}`"


def _source_cell(source: _Source) -> str:
    return f"export `{source.text}`" if source.kind == "import" else f"`{source.text}`"


def _guide(template: _Template, deploy_path: str) -> str:
    plan = template.plan
    own = sorted({fn.own_log_group for fn in plan.functions if fn.own_log_group})
    lines = [
        "# Guía de observabilidad (Skill 05)", "", PROFESSIONAL_REVIEW_WARNING, "", PROPRIETARY_DEPENDENCY_NOTE, "",
        f"Esta guía acompaña a `{TEMPLATE_FILENAME}`, la plantilla AWS SAM que el Skill 05 genera con `--generate observability` "
        "a partir de las plantillas de los Skills 02 a 04: alarmas de CloudWatch, grupos de logs con retención, filtros de métricas, "
        "tableros y un tema SNS para las alarmas (R17). Esta plantilla no modifica el código de los handlers ni las plantillas de "
        "las funciones (ALC-X) y no crea roles IAM.",
        "", "## Qué crea la plantilla", "",
        "- Por función Lambda: tres alarmas de `AWS/Lambda` (`Errors`, `Throttles` y `Duration` p95), un grupo de logs "
        "`/aws/lambda/<función>` con retención y un filtro de métricas que cuenta las líneas de error (`" + LOG_ERROR_PATTERN
        + "`) en el espacio de nombres `LogMetricsNamespace`.",
        "- Del API: alarmas `5XXError` y `Latency` p95 de `AWS/ApiGateway` con las dimensiones `ApiName` y etapa. Las métricas de un "
        "REST API no usan `ApiId`: el export `ApiId` se importa con `Fn::ImportValue` y se cita en la descripción de las alarmas.",
        "- De la capa de datos: `DatabaseConnections` del RDS Proxy (`ProxyName`) y `ServerlessDatabaseCapacity` de Aurora "
        "(`DBClusterIdentifier`); ambos nombres son el primer segmento de los exports `DBProxyEndpoint` y `DBClusterEndpoint`.",
        "- Un tablero por módulo (`<Módulo>Dashboard`) y un tablero de plataforma (`PlatformDashboard`) con el API, la base de datos "
        "y las funciones de apoyo.",
        "- Un tema SNS (`AlertTopic`) que recibe todas las alarmas y una suscripción de correo que solo se crea si `AlertEmail` "
        "no está vacío.",
        "", "## Cobertura", "",
        _row("Función", "Plantilla de origen", "Nombre de la función", "Tablero", "Grupo de logs"),
        _row("---", "---", "---", "---", "---"),
    ]
    for fn in plan.functions:
        dashboard = f"`{fn.base}Dashboard`" if fn.module else "`PlatformDashboard`"
        group = f"`{fn.own_log_group}` (en su plantilla)" if fn.own_log_group else f"`{fn.base}LogGroup`"
        lines.append(_row(f"`{fn.logical_id}`", f"`{fn.path}`", _source_cell(fn.source), dashboard, group))
    if not plan.functions:
        lines.append(_row("(ninguna función encontrada)", "", "", "", ""))
    lines += ["", "## Parámetros: umbrales y retención", "",
              "Los acuerdos de nivel de servicio del negocio no están en el código fuente: los valores por defecto son un punto de "
              "partida y se ajustan al desplegar con `--parameter-overrides`. Cada métrica tiene su propio umbral porque sus "
              "unidades difieren.", "",
              _row("Parámetro", "Tipo", "Valor por defecto", "Uso"), _row("---", "---", "---", "---")]
    for param in template.declared():
        lines.append(_row(f"`{param.name}`", param.type, _default_cell(param), param.description))
    lines += [
        "", "## Despliegue", "",
        "1. Despliegue primero los stacks de los Skills 02 a 04: esta plantilla importa sus exports con `Fn::ImportValue` "
        "(`<EnvironmentName>-<Módulo>FunctionName`, `ApiId`, `DBProxyEndpoint` y `DBClusterEndpoint`) y falla si no existen.",
        "2. Despliegue este stack antes de la primera invocación de las funciones. Lambda crea su grupo de logs sola en la primera "
        "invocación y, si el grupo ya existe, el despliegue de esta plantilla falla porque intenta crearlo otra vez. Si ya "
        "existe, elimínelo (se pierden sus logs) o impórtelo al stack.",
        "3. Despliegue con `EnvironmentName` igual al de los demás stacks:", "",
        "```", f"sam deploy --template-file {deploy_path} --stack-name <nombre-del-stack> --resolve-s3 "
        "--parameter-overrides EnvironmentName=<entorno> AlertEmail=<correo>", "```", "",
        "4. Confirme la suscripción de SNS en el correo que reciba.", "",
        "## Límites",
        "",
        "- El trazado de X-Ray lo activan los Skills 03 y 04 con `Tracing: Active` en cada función y `TracingEnabled: true` en la "
        "etapa del API; esta plantilla no lo cambia. Consulte las trazas en la consola de X-Ray.",
        "- La etapa del API no tiene registro de ejecución ni de acceso: la cuenta no tiene `cloudwatchRoleArn` y esta plantilla "
        "no crea `AWS::ApiGateway::Account`. Las alarmas usan las métricas estándar de API Gateway.",
    ]
    if own:
        lines.append("- Las plantillas de algunas funciones ya definen su grupo de logs (" + ", ".join(f"`{name}`" for name in own)
                     + "): esta plantilla no crea un segundo grupo con el mismo nombre y solo añade el filtro de métricas. "
                     "Su retención la fija la plantilla de esa función.")
    lines += [
        "- Los nombres de las alarmas y de los tableros son únicos por cuenta y región: dos stacks con el mismo `EnvironmentName` "
        "chocan.",
        "- Cada alarma, tablero y métrica personalizada tiene costo en CloudWatch; consulte los precios vigentes antes de desplegar. "
        "Para limpiar, elimine el stack: se borran las alarmas, los tableros, los filtros y los grupos de logs que creó (los logs "
        "se pierden).",
        "", "## Avisos de la generación", "",
    ]
    lines += ["- " + note for note in plan.notes] if plan.notes else ["Sin avisos: se cubrió todo lo que había en las plantillas."]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------

class ObservabilityBuilder:
    """Genera `observability/` (plantilla y guía) a partir del Manifiesto (opcional) y de la salida de los Skills 02 a 04."""

    def __init__(self, manifest: Optional[Mapping[str, Any]], serverless_dir: Any) -> None:
        self.manifest = manifest
        self.serverless_dir = Path(serverless_dir)

    def _destination(self, observability_dir: Any) -> Path:
        return Path(observability_dir) if observability_dir is not None else self.serverless_dir / OBSERVABILITY_DIRNAME

    def _deploy_path(self, destination: Path) -> str:
        """La ruta de la plantilla respecto de la carpeta de salida (o solo la carpeta de destino si queda fuera de ella)."""
        try:
            relative = destination.resolve().relative_to(self.serverless_dir.resolve()).as_posix()
        except ValueError:
            relative = destination.name or OBSERVABILITY_DIRNAME
        return f"{relative}/{TEMPLATE_FILENAME}"

    def build(self, observability_dir: Any = None) -> ObservabilityOutput:
        """Los archivos de `observability/` como bytes; no escribe nada."""
        destination = self._destination(observability_dir)
        plan = read_plan(self.manifest, self.serverless_dir)
        template = _Template(plan, plan.module_names)
        text = template.render()
        guide = _guide(template, self._deploy_path(destination))
        return ObservabilityOutput(
            files={TEMPLATE_FILENAME: text.encode("utf-8"), GUIDE_FILENAME: guide.encode("utf-8")},
            notes=list(plan.notes), destination=destination)

    def write(self, observability_dir: Any = None) -> ObservabilityOutput:
        """Escribe exactamente los archivos de `build` (UTF-8 sin BOM, LF) y devuelve lo mismo."""
        output = self.build(observability_dir)
        output.destination.mkdir(parents=True, exist_ok=True)
        for name, data in output.files.items():
            (output.destination / name).write_bytes(data)
        return output


def _load_manifest(path: Path) -> Dict[str, Any]:
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        raise ObservabilityError(f"{path.name}: el Manifiesto no existe o no se puede leer") from None
    try:
        data = json.loads(text)
    except ValueError:
        raise ObservabilityError(f"{path.name}: el Manifiesto no es JSON válido") from None
    if not isinstance(data, dict):
        raise ObservabilityError(f"{path.name}: el Manifiesto debe ser un objeto JSON")
    return data


def generate_observability(manifest_path: Any, serverless_dir: Any, observability_dir: Any = None) -> ObservabilityOutput:
    """Lee el Manifiesto, escribe `observability/` y devuelve lo escrito. Un Manifiesto ilegible lanza `ObservabilityError`."""
    manifest = _load_manifest(Path(manifest_path))
    return ObservabilityBuilder(manifest, serverless_dir).write(observability_dir)
