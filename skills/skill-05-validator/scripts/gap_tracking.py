"""
gap_tracking.py: Skill 05 (C05.3, `GapTracker`): estado de cada brecha de la matriz y `gap-coverage.json` (R16.3 a R16.7).

Módulo hermano de `validate_infrastructure.py` (D-3): solo biblioteca estándar y el lector `template_inventory.py`, sin red,
sin programas externos y sin reloj. Lee `templates/gap-matrix.json` (copia idéntica de `docs/MATRIZ_BRECHAS.json`, D-9),
evalúa las reglas `closed_when` y `partial_when` de cada brecha sobre las plantillas y los archivos de `serverless-output/`
y devuelve el documento `gap-coverage.json`. El número de brechas sale de la matriz; no hay ninguna constante.

API
    GapTracker.load(ruta_de_la_matriz=None)  -> GapTracker      (por defecto `<Skill>/templates/gap-matrix.json`)
    tracker.evaluate(workspace, manifest, manifest_path=None, template_results=None) -> dict
    GapTracker.dumps(documento) -> str        (JSON con sangría de 2, UTF-8, `ensure_ascii=False` y un salto final)
    GapTracker.write(ruta, documento)         (escribe esos bytes con LF; crea la carpeta)
    GapTracker.summarize(documento)           ({"total", "cerrada", "parcial", "sin_automatizar"})
    GapTracker.label(entrada)                 (estado para los informes: «parcial (cobertura prevista)» si el tope es parcial)
    tracker.titles                            ({id: título} de la matriz, para los informes)
Una matriz que no se puede leer o con una regla mal formada lanza `GapTrackerError` (subclase de `ValueError`); el mensaje
nombra el archivo y la brecha, nunca una carpeta.

Cómo se calcula el estado (el mismo orden que fija `rules_note` de la matriz)
  * `cerrada` si `closed_when` no está vacía y se cumplen todas sus reglas; si no, `parcial` si `partial_when` no está
    vacía y se cumplen todas las suyas; si no, `sin_automatizar`. Una lista vacía nunca se cumple.
  * El estado informado nunca supera a `max_status`: las brechas con tope `parcial` (GAP-03 y GAP-14 por exigir una decisión
    humana, R16.7, y las que los Skills solo detectan, recomiendan o documentan) no son `cerrada` con ninguna evidencia.
  * `missing` lista, en lenguaje llano, las condiciones de `closed_when` que no se cumplieron (vacía si se cumplieron todas,
    aunque el tope impida `cerrada`). `verifying_tests` son las pruebas de la matriz; el Medidor las ejecuta (D-8).

Qué significa cada clave de una regla (rutas relativas a `serverless-output/`; son datos de la matriz y se validan al cargar)
  * `file`: archivos que existen (con `*`, `?` o `[` es un patrón; `contains` pide ese texto dentro del archivo).
  * `template` + `resource_type`: recursos de ese tipo en la plantilla; `property` los limita a los que tienen ese texto en su
    bloque (sin contar comentarios). `template` + `parameter`: el parámetro existe. `template` sola: la plantilla se puede leer.
  * `property` sin `resource_type`: funciones Lambda cuyo bloque tiene ese texto (de la plantilla indicada o de toda la salida).
    No se resuelve `Globals`: el texto debe estar en la función.
  * `at_least`: mínimo de elementos hallados (1 por defecto). Una regla sin elementos nunca se cumple, así que `per` no es
    verdadera por vacuidad.
  * `per`: cada unidad (`lambda_function`, `module`, `endpoint` o `direct_endpoint`) necesita al menos un elemento que la
    nombre. No basta contar: quitar las alarmas de una función baja la brecha aunque queden alarmas de las demás. Una función
    de las plantillas, un módulo o un endpoint del Manifiesto son las unidades. Un recurso nombra a una función si su texto (o
    el de los recursos de la misma plantilla a los que hace referencia, hasta dos niveles; así un filtro de métricas llega a la
    función por su grupo de logs) menciona el id lógico de la función, el nombre de su export `<Id>Name` o su `FunctionName`
    fijo. Un módulo equivale a las funciones cuyo id, sin el sufijo `Function`, es su nombre. Un archivo nombra a una unidad si
    su ruta la contiene (el módulo o el id del endpoint, sin distinguir mayúsculas).
  * Una plantilla que cfn-lint o `sam validate --lint` rechaza (`template_results`, de `TemplateValidator`) no cuenta como
    evidencia de cierre: la regla de `closed_when` que la nombra queda sin cumplir (R17.5 lo exige para la observabilidad;
    aquí vale para toda regla con `template`). No impide `parcial`.

Qué plantillas definen las unidades `lambda_function`: la de la última fase del API (`strangler/phases/template-api-phase-<N>.yaml`
con N comparado como número; sin fases, `strangler/template-api-gateway.yaml`) y las demás de la salida (authorizer, prefirmada,
base de datos...), la misma selección que `observability.py`. No cuentan las fases anteriores, `strangler/rollback/`, las
carpetas `validation/`, `observability/` y `operations/`, ni las carpetas ocultas o de herramientas.

Evidencia: por regla con elementos, un `{"file": "serverless-output/<ruta>", "found": "<recurso x N | archivo presente | ...>"}`;
la misma condición de `closed_when` y de `partial_when` se cita una vez. `found` nombra el tipo de recurso real
(`AWS::RDS::DBProxy x1`), no una palabra suelta: un comentario o un id lógico parecido no es evidencia.

Reglas del módulo: determinista (mismos archivos, mismo documento; sin reloj ni marca de tiempo), UTF-8 sin BOM, LF,
compatible con Python 3.9, rutas con `/` y sin rutas absolutas ni datos personales en lo que escribe.
"""
import fnmatch
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from template_inventory import Resource, TemplateInventory, TemplateInventoryError
# Lectura de texto sin comentarios de YAML: la misma que usa `Resource.contains` (módulo hermano, mismo Skill).
from template_inventory import _without_comments as _visible_text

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

SCHEMA_VERSION = "1.0.0"
OUTPUT_FOLDER = "serverless-output"
MATRIX_PATH = Path("templates") / "gap-matrix.json"   # relativa a la carpeta del Skill
COVERAGE_FILENAME = "gap-coverage.json"

STATUS_CLOSED, STATUS_PARTIAL, STATUS_NONE = "cerrada", "parcial", "sin_automatizar"
STATUS_RANK = {STATUS_NONE: 0, STATUS_PARTIAL: 1, STATUS_CLOSED: 2}
#: Estado de una plantilla aprobada en el reporte de validación (el valor de `STATUS_PASSED` de `validate_infrastructure.py`).
TEMPLATE_PASSED = "aprobado"

PER_KINDS = ("lambda_function", "module", "endpoint", "direct_endpoint")
RULE_KEYS = ("template", "resource_type", "property", "parameter", "file", "contains", "per", "at_least")
PER_NOUNS = {
    "lambda_function": "funciones Lambda", "module": "módulos",
    "endpoint": "endpoints", "direct_endpoint": "endpoints de despliegue directo",
}
#: El mismo sustantivo en singular, para las cuentas de una sola unidad («1 de 1 función Lambda»).
PER_NOUNS_SINGULAR = {
    "lambda_function": "función Lambda", "module": "módulo",
    "endpoint": "endpoint", "direct_endpoint": "endpoint de despliegue directo",
}
#: «por cada ...» de la descripción de una regla, con el género y el número de cada sustantivo. La de `endpoint` conserva
#: «una de las endpoints» porque `test_s05_gap_tracking_module.py` fija ese texto; el género correcto es «uno de los».
PER_EACH = {
    "lambda_function": "una de las funciones Lambda", "module": "uno de los módulos",
    "endpoint": "una de las endpoints", "direct_endpoint": "uno de los endpoints de despliegue directo",
}
#: Nombre en lenguaje llano de los tipos de recurso que usa la matriz (los demás se muestran con su tipo).
RESOURCE_LABELS = {
    "AWS::CloudWatch::Alarm": "alarma de CloudWatch",
    "AWS::CloudWatch::Dashboard": "tablero de CloudWatch",
    "AWS::Logs::MetricFilter": "filtro de métricas sobre el grupo de logs",
    "AWS::Logs::LogGroup": "grupo de logs",
    "AWS::Serverless::Function": "función Lambda",
    "AWS::DynamoDB::Table": "tabla de DynamoDB",
    "AWS::S3::Bucket": "bucket de S3",
    "AWS::ApiGateway::Method": "método del API",
    "AWS::ApiGateway::Authorizer": "autorizador del API",
}
#: Cuántas unidades sin cubrir nombra un elemento de `missing` antes de resumir el resto.
MAX_UNITS_SHOWN = 8

#: Carpetas de primer nivel de la salida que no contienen plantillas de los Skills 02 a 04.
SKIPPED_FOLDERS = ("validation", "observability", "operations")
#: Carpetas de herramientas que no son parte de la salida; las ocultas (que empiezan por punto) tampoco cuentan.
IGNORED_FOLDERS = ("node_modules", "__pycache__")
PHASE_TEMPLATE = re.compile(r"^strangler/phases/template-api-phase-(\d+)\.ya?ml$", re.IGNORECASE)
INITIAL_API_TEMPLATE = "strangler/template-api-gateway.yaml"
PHASES_FOLDER, ROLLBACK_FOLDER = "strangler/phases/", "strangler/rollback/"
#: Un archivo YAML se lee como plantilla solo si declara alguna de estas secciones de primer nivel.
LOOKS_LIKE_TEMPLATE = re.compile(r"^(?:Resources|AWSTemplateFormatVersion|Transform):", re.MULTILINE)
REFERENCE_DEPTH = 2
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")


class GapTrackerError(ValueError):
    """La matriz no se puede leer o tiene una regla mal formada. El mensaje nombra el archivo y la brecha."""


# ---------------------------------------------------------------------------
# Matriz: lectura y validación (las reglas son datos; una regla mal escrita no se ignora en silencio)
# ---------------------------------------------------------------------------

def _validate_rule(source: str, where: str, rule: Any) -> Dict[str, Any]:
    if not isinstance(rule, dict) or not rule:
        raise GapTrackerError(f"{source}: {where} debe ser un objeto con claves de regla")
    unknown = sorted(set(rule) - set(RULE_KEYS))
    if unknown:
        raise GapTrackerError(f"{source}: {where} usa claves que no existen: {', '.join(unknown)}")
    for key in ("template", "resource_type", "property", "parameter", "file", "contains"):
        if key in rule and not (isinstance(rule[key], str) and rule[key]):
            raise GapTrackerError(f"{source}: {where}.{key} debe ser un texto no vacío")
    if "per" in rule and rule["per"] not in PER_KINDS:
        raise GapTrackerError(f"{source}: {where}.per debe ser uno de {', '.join(PER_KINDS)}")
    if "at_least" in rule and not (isinstance(rule["at_least"], int) and not isinstance(rule["at_least"], bool)
                                   and rule["at_least"] >= 1):
        raise GapTrackerError(f"{source}: {where}.at_least debe ser un entero mayor o igual que 1")
    if "file" in rule:
        extra = sorted(set(rule) & {"template", "resource_type", "property", "parameter"})
        if extra:
            raise GapTrackerError(f"{source}: {where} mezcla `file` con {', '.join(extra)}")
    else:
        if "contains" in rule:
            raise GapTrackerError(f"{source}: {where}.contains solo se usa con `file`")
        if "template" not in rule and "property" not in rule:
            raise GapTrackerError(f"{source}: {where} necesita `file`, `template` o `property`")
        if "parameter" in rule:
            if "template" not in rule or {"resource_type", "property"} & set(rule):
                raise GapTrackerError(f"{source}: {where}.parameter se usa solo con `template`")
        if "resource_type" in rule and "template" not in rule:
            raise GapTrackerError(f"{source}: {where}.resource_type necesita `template`")
    return rule


def _validate_matrix(source: str, matrix: Any) -> Dict[str, Any]:
    if not isinstance(matrix, dict):
        raise GapTrackerError(f"{source}: la matriz debe ser un objeto JSON")
    version = matrix.get("version")
    if not (isinstance(version, str) and VERSION_PATTERN.match(version)):
        raise GapTrackerError(f"{source}: `version` debe tener la forma 1.0.0")
    gaps = matrix.get("gaps")
    if not isinstance(gaps, list):
        raise GapTrackerError(f"{source}: `gaps` debe ser una lista")
    seen = set()
    for index, gap in enumerate(gaps):
        if not isinstance(gap, dict) or not (isinstance(gap.get("id"), str) and gap["id"]):
            raise GapTrackerError(f"{source}: la brecha {index + 1} no tiene `id`")
        gap_id = gap["id"]
        if gap_id in seen:
            raise GapTrackerError(f"{source}: {gap_id} está repetida")
        seen.add(gap_id)
        if gap.get("max_status") not in STATUS_RANK:
            raise GapTrackerError(f"{source}: {gap_id}.max_status debe ser {', '.join(STATUS_RANK)}")
        for field_name in ("closed_when", "partial_when"):
            rules = gap.get(field_name, [])
            if not isinstance(rules, list):
                raise GapTrackerError(f"{source}: {gap_id}.{field_name} debe ser una lista")
            for number, rule in enumerate(rules):
                _validate_rule(source, f"{gap_id}.{field_name}[{number}]", rule)
        tests = gap.get("verifying_tests", [])
        if not (isinstance(tests, list) and all(isinstance(item, str) and item for item in tests)):
            raise GapTrackerError(f"{source}: {gap_id}.verifying_tests debe ser una lista de textos")
    return matrix


# ---------------------------------------------------------------------------
# Lectura de la salida: archivos, plantillas, unidades
# ---------------------------------------------------------------------------

def _safe_relative(pattern: str) -> Optional[str]:
    """La ruta con `/` si es relativa y no sale de `serverless-output/`; None si no."""
    text = pattern.replace("\\", "/")
    path = PurePosixPath(text)
    if path.is_absolute() or ".." in path.parts or re.match(r"^[A-Za-z]:", text):
        return None
    return path.as_posix()


def _is_pattern(path: str) -> bool:
    return any(char in path for char in "*?[")


def _boundary(token: str, flags: int = 0) -> "re.Pattern[str]":
    """El texto `token` como palabra completa: sin letra ni dígito antes y sin letra, dígito ni `_` después."""
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(token) + r"(?![A-Za-z0-9_])", flags)


def _template_files(root: Path) -> List[Tuple[str, Path]]:
    """(ruta relativa con `/`, ruta) de las plantillas YAML de la salida que pueden contar, en orden alfabético."""
    found = []
    if not root.is_dir():
        return found
    for current, dirs, files in os.walk(str(root)):
        folder = Path(current)
        if folder == root:
            dirs[:] = [d for d in dirs if d not in SKIPPED_FOLDERS]
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_FOLDERS)
        for name in sorted(files):
            if name.lower().endswith((".yaml", ".yml")):
                path = folder / name
                found.append((path.relative_to(root).as_posix(), path))
    return sorted(found, key=lambda item: item[0])


def _function_templates(files: List[Tuple[str, Path]]) -> List[Tuple[str, Path]]:
    """Las plantillas donde viven las funciones: la de la última fase del API y las demás, sin fases anteriores ni rollback."""
    phases = sorted(((int(match.group(1)), rel) for rel, _ in files for match in [PHASE_TEMPLATE.match(rel)] if match),
                    key=lambda item: (item[0], item[1]))
    names = dict(files)
    api_path = phases[-1][1] if phases else (INITIAL_API_TEMPLATE if INITIAL_API_TEMPLATE in names else None)
    chosen = []
    for rel, path in files:
        if rel != api_path and (rel.startswith((PHASES_FOLDER, ROLLBACK_FOLDER))
                                or (phases and rel == INITIAL_API_TEMPLATE)):
            continue
        chosen.append((rel, path))
    return chosen


def _name_pieces(raw: Optional[str]) -> List[str]:
    """Trozos literales de un nombre: `!Sub '${EnvironmentName}-jwt-authorizer'` da `jwt-authorizer`; nada si no es un texto."""
    if raw is None:
        return []
    text = raw.strip()
    tagged = re.match(r"^!Sub\s+(.*)$", text, re.DOTALL)
    if tagged:
        text = tagged.group(1).strip()
    elif text.startswith(("!", "{", "[", "|", ">", "&", "*")):
        return []
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    pieces = [piece.strip("-_. ") for piece in re.split(r"\$\{[^}]*\}", text)]
    return [piece for piece in pieces if len(piece) >= 4 and "\n" not in piece]


def _normalized(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


@dataclass(frozen=True)
class _Unit:
    """Lo que una regla `per` exige cubrir: una función, un módulo o un endpoint."""
    kind: str
    label: str
    markers: Tuple[str, ...] = ()   # textos que lo nombran dentro de una plantilla (distinguen mayúsculas)
    tokens: Tuple[str, ...] = ()    # textos que lo nombran dentro de una ruta de archivo (en minúsculas)
    route: Optional[Tuple[str, str]] = None   # (método HTTP, ruta) de un endpoint: lo nombra un `AWS::ApiGateway::Method`


@dataclass(frozen=True)
class _Function:
    template: str
    resource: Resource
    unit: _Unit
    stem: str


@dataclass(frozen=True)
class _Endpoint:
    id: str
    method: str
    path: str
    transformed: bool   # `requires_architectural_transformation`: no es de despliegue directo


def _manifest_units(manifest: Any) -> Tuple[List[str], List[_Endpoint]]:
    """Módulos (nombre) y endpoints del Manifiesto, en su orden."""
    modules: List[str] = []
    endpoints: List[_Endpoint] = []
    listed = manifest.get("modules") if isinstance(manifest, Mapping) else None
    for module in listed if isinstance(listed, list) else []:
        if not isinstance(module, Mapping):
            continue
        name = module.get("name")
        if isinstance(name, str) and name.strip():
            modules.append(name.strip())
        for endpoint in module.get("endpoints") or []:
            if isinstance(endpoint, Mapping) and isinstance(endpoint.get("id"), str) and endpoint["id"]:
                endpoints.append(_Endpoint(
                    endpoint["id"], str(endpoint.get("method") or "").upper(), str(endpoint.get("path") or ""),
                    endpoint.get("requires_architectural_transformation") is True))
    return modules, endpoints


class _Context:
    """Lo que se lee de la salida durante una evaluación: cada archivo y cada plantilla se leen una sola vez."""

    def __init__(self, root: Path, manifest: Any, template_status: Mapping[str, str]) -> None:
        self.root = root
        self.status = template_status
        self.module_names, self.endpoint_list = _manifest_units(manifest)
        self._inventories: Dict[str, Tuple[Optional[TemplateInventory], str]] = {}
        self._texts: Dict[str, str] = {}
        self._files: Optional[List[str]] = None
        self._functions: Optional[List[_Function]] = None
        self._related: Dict[Tuple[str, str], str] = {}

    # -- archivos ---------------------------------------------------------

    def files(self) -> List[str]:
        """Rutas relativas (con `/`) de los archivos de la salida, sin carpetas ocultas ni de herramientas."""
        if self._files is None:
            found: List[str] = []
            if self.root.is_dir():
                for current, dirs, names in os.walk(str(self.root)):
                    dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_FOLDERS)
                    for name in sorted(names):
                        found.append((Path(current) / name).relative_to(self.root).as_posix())
            self._files = sorted(found)
        return self._files

    def text(self, relative: str) -> str:
        if relative not in self._texts:
            try:
                self._texts[relative] = (self.root / relative).read_bytes().decode("utf-8-sig", errors="replace")
            except OSError:
                self._texts[relative] = ""
        return self._texts[relative]

    def file_elements(self, pattern: str, contains: Optional[str]) -> List[str]:
        """Archivos de la salida que cumplen el patrón (y contienen el texto, si se pide)."""
        relative = _safe_relative(pattern)
        if relative is None:
            return []
        if _is_pattern(relative):
            found = [name for name in self.files() if fnmatch.fnmatchcase(name, relative)]
        else:
            found = [relative] if (self.root / relative).is_file() else []
        if contains is not None:
            found = [name for name in found if contains in self.text(name)]
        return found

    # -- plantillas -------------------------------------------------------

    def inventory(self, relative: str) -> Tuple[Optional[TemplateInventory], str]:
        """(inventario, "") o (None, motivo) si la plantilla no existe o no se puede leer."""
        if relative not in self._inventories:
            safe = _safe_relative(relative)
            if safe is None or not (self.root / safe).is_file():
                result: Tuple[Optional[TemplateInventory], str] = (None, "la plantilla no existe")
            else:
                try:
                    result = (TemplateInventory.read(self.root / safe), "")
                except TemplateInventoryError as error:
                    result = (None, f"no se pudo leer la plantilla ({error})")
            self._inventories[relative] = result
        return self._inventories[relative]

    def related_text(self, relative: str, inventory: TemplateInventory, resource: Resource) -> str:
        """El texto del recurso y el de los recursos de su plantilla a los que hace referencia (hasta `REFERENCE_DEPTH` niveles)."""
        key = (relative, resource.logical_id)
        if key not in self._related:
            by_id = {item.logical_id: item for item in inventory.resources}
            texts, seen, frontier = [], {resource.logical_id}, [resource]
            for _ in range(REFERENCE_DEPTH + 1):
                following = []
                for item in frontier:
                    visible = _visible_text(item.properties_text)
                    texts.append(visible)
                    for word in dict.fromkeys(re.findall(r"[A-Za-z0-9]+", visible)):
                        if word in by_id and word not in seen:
                            seen.add(word)
                            following.append(by_id[word])
                frontier = following
            self._related[key] = "\n".join(texts)
        return self._related[key]

    # -- unidades ---------------------------------------------------------

    def functions(self) -> List[_Function]:
        if self._functions is None:
            found: List[_Function] = []
            for relative, path in _function_templates(_template_files(self.root)):
                try:
                    if not LOOKS_LIKE_TEMPLATE.search(path.read_bytes().decode("utf-8-sig", errors="replace")):
                        continue
                except OSError:
                    continue
                inventory, _ = self.inventory(relative)
                if inventory is None:
                    continue
                for resource in inventory.functions():
                    found.append(self._function(relative, inventory, resource))
            self._functions = found
        return self._functions

    @staticmethod
    def _function(relative: str, inventory: TemplateInventory, resource: Resource) -> _Function:
        markers = [resource.logical_id]
        for output in inventory.outputs:
            if output.logical_id == resource.logical_id + "Name" and output.export_name:
                markers += [output.logical_id] + _name_pieces(output.export_name)
        markers += _name_pieces(resource.property("FunctionName"))
        stem = resource.logical_id[:-len("Function")] if resource.logical_id.endswith("Function") and \
            len(resource.logical_id) > len("Function") else resource.logical_id
        unit = _Unit("lambda_function", resource.logical_id, tuple(dict.fromkeys(markers)), (stem.lower(),))
        return _Function(relative, resource, unit, stem)

    def units(self, kind: str) -> List[_Unit]:
        if kind == "lambda_function":
            return [function.unit for function in self.functions()]
        if kind == "module":
            result = []
            for name in self.module_names:
                markers: List[str] = []
                for function in self.functions():
                    if _normalized(function.stem) == _normalized(name):
                        markers += function.unit.markers
                result.append(_Unit("module", name, tuple(dict.fromkeys(markers)), (name.lower(),)))
            return result
        return [_Unit(kind, endpoint.id, (endpoint.id,), (endpoint.id.lower(),),
                      (endpoint.method, endpoint.path) if endpoint.method and endpoint.path else None)
                for endpoint in self.endpoint_list if kind == "endpoint" or not endpoint.transformed]


def _serves_text(unit: _Unit, text: str) -> bool:
    """El texto nombra a la unidad: por alguno de sus marcadores o, en un endpoint, por su método HTTP y su ruta."""
    if any(_boundary(marker).search(text) for marker in unit.markers):
        return True
    if unit.route is None:
        return False
    method, path = unit.route
    return (re.search(r"HttpMethod:\s*['\"]?" + re.escape(method) + r"['\"]?(?![A-Za-z])", text) is not None
            and re.search(r"(?<![A-Za-z0-9_/])" + re.escape(path) + r"(?![A-Za-z0-9_/{-])", text) is not None)


def _serves_path(unit: _Unit, path: str) -> bool:
    lowered = path.lower()
    return any(_boundary(token).search(lowered) for token in unit.tokens)


def _served_by_paths(paths: Sequence[str]) -> Callable[[_Unit], bool]:
    return lambda unit: any(_serves_path(unit, path) for path in paths)


def _served_by_texts(texts: Sequence[str]) -> Callable[[_Unit], bool]:
    return lambda unit: any(_serves_text(unit, text) for text in texts)


def _served_by_functions(functions: Sequence[_Function]) -> Callable[[_Unit], bool]:
    return lambda unit: any(set(unit.markers) & set(function.unit.markers) for function in functions)


def _served_by_nothing(unit: _Unit) -> bool:
    return False


# ---------------------------------------------------------------------------
# Evaluación de una regla
# ---------------------------------------------------------------------------

@dataclass
class _Outcome:
    satisfied: bool
    evidence: List[Tuple[str, str]] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    target: Tuple[Any, ...] = ()


def _describe(rule: Mapping[str, Any]) -> str:
    """La condición en lenguaje llano, con la ruta o el tipo de recurso tal como figuran en la matriz."""
    if "file" in rule:
        text = f"archivo {OUTPUT_FOLDER}/{rule['file']}"
        if "contains" in rule:
            text += f" con el texto «{rule['contains']}»"
    elif "parameter" in rule:
        text = f"parámetro {rule['parameter']} en {rule['template']}"
    elif "resource_type" in rule:
        label = RESOURCE_LABELS.get(rule["resource_type"])
        text = (f"{label} ({rule['resource_type']})" if label else rule["resource_type"]) + f" en {rule['template']}"
        if "property" in rule:
            text += f" con «{rule['property']}»"
    elif "template" in rule:
        text = f"plantilla {rule['template']}"
        if "property" in rule:
            text += f" con funciones con «{rule['property']}»"
    else:
        text = f"«{rule['property']}» en cada función Lambda"
    if "at_least" in rule:
        text += f", al menos {rule['at_least']}"
    if "per" in rule:
        text += f", por cada {PER_EACH[rule['per']]}"
    return text


def _functions_text(count: int) -> str:
    """«1 función» o «N funciones»."""
    return f"{count} función" if count == 1 else f"{count} funciones"


def _units_text(units: Sequence[_Unit]) -> str:
    shown = ", ".join(unit.label for unit in units[:MAX_UNITS_SHOWN])
    rest = len(units) - MAX_UNITS_SHOWN
    return shown + (f" y {rest} más" if rest > 0 else "")


def _evaluate_rule(rule: Mapping[str, Any], ctx: _Context, closing: bool) -> _Outcome:
    """Cuántos elementos halla la regla, qué unidades `per` quedan sin cubrir y, si no se cumple, por qué."""
    target = tuple(rule.get(key) for key in ("template", "resource_type", "property", "parameter", "file", "contains"))
    description = _describe(rule)
    per, at_least = rule.get("per"), rule.get("at_least", 1)
    evidence: List[Tuple[str, str]] = []
    problems: List[str] = []
    count = 0
    template = rule.get("template")
    serves: Callable[[_Unit], bool] = _served_by_nothing

    if "file" in rule:
        paths = ctx.file_elements(rule["file"], rule.get("contains"))
        count = len(paths)
        serves = _served_by_paths(paths)
        if paths:
            if _is_pattern(rule["file"]):
                found = (f"{len(paths)} archivos que coinciden con {rule['file']}" if len(paths) != 1
                         else f"1 archivo que coincide con {rule['file']}")
            elif "contains" in rule:
                found = f"archivo presente con «{rule['contains']}»"
            else:
                found = "archivo presente"
            evidence.append((f"{OUTPUT_FOLDER}/{paths[0]}", found))
    elif template is not None:
        inventory, reason = ctx.inventory(template)
        if inventory is None:
            return _Outcome(False, [], [f"{description}: {reason}"], target)
        if "parameter" in rule:
            count = 1 if rule["parameter"] in inventory.parameters else 0
            if count:
                evidence.append((f"{OUTPUT_FOLDER}/{template}", f"parámetro {rule['parameter']}"))
        elif "resource_type" in rule:
            wanted = rule.get("property")
            resources = [item for item in inventory.find(rule["resource_type"]) if wanted is None or item.contains(wanted)]
            count = len(resources)
            texts = [ctx.related_text(template, inventory, item) for item in resources]
            serves = _served_by_texts(texts)
            if resources:
                found = f"{rule['resource_type']} x{count}"
                if wanted is not None:
                    found += f" con «{wanted}»"
                evidence.append((f"{OUTPUT_FOLDER}/{template}", found))
        elif "property" in rule:
            candidates = [fn for fn in ctx.functions() if fn.template == template and fn.resource.contains(rule["property"])]
            count = len(candidates)
            serves = _served_by_functions(candidates)
            if candidates:
                evidence.append((f"{OUTPUT_FOLDER}/{template}", f"{rule['property']} en {_functions_text(count)}"))
        else:
            count = 1
            evidence.append((f"{OUTPUT_FOLDER}/{template}", "plantilla presente"))
    else:
        candidates = [fn for fn in ctx.functions() if fn.resource.contains(rule["property"])]
        count = len(candidates)
        serves = _served_by_functions(candidates)
        by_template: Dict[str, int] = {}
        for fn in candidates:
            by_template[fn.template] = by_template.get(fn.template, 0) + 1
        for relative in sorted(by_template):
            evidence.append((f"{OUTPUT_FOLDER}/{relative}", f"{rule['property']} en {_functions_text(by_template[relative])}"))

    satisfied = count >= at_least
    if count == 0:
        problems.append(f"{description}: no se halló")
    elif count < at_least:
        problems.append(f"{description}: se {'halló' if count == 1 else 'hallaron'} {count} y se exigen {at_least}")
    if per is not None and count:
        units = ctx.units(per)
        uncovered = [unit for unit in units if not serves(unit)]
        if evidence and units:
            file, found = evidence[0]
            noun = PER_NOUNS_SINGULAR[per] if len(units) == 1 else PER_NOUNS[per]
            evidence[0] = (file, f"{found} ({len(units) - len(uncovered)} de {len(units)} {noun})")
        if uncovered:
            satisfied = False
            problems.append(f"{description}: sin cubrir {len(uncovered)} {PER_NOUNS[per]}: {_units_text(uncovered)}")
    if satisfied and closing and template is not None:
        state = ctx.status.get(template)
        if state is not None and state != TEMPLATE_PASSED:
            satisfied = False
            problems.append(f"{description}: la plantilla no pasó la validación de cfn-lint o de sam validate (estado {state})")
    return _Outcome(satisfied, evidence, problems, target)


# ---------------------------------------------------------------------------
# GapTracker
# ---------------------------------------------------------------------------

def _template_status(results: Optional[Iterable[Mapping[str, Any]]]) -> Dict[str, str]:
    """{ruta relativa a `serverless-output/`: estado} de los resultados de `TemplateValidator`."""
    status: Dict[str, str] = {}
    prefix = OUTPUT_FOLDER + "/"
    for result in results or []:
        path = str(result.get("path", "")).replace("\\", "/")
        if path.startswith(prefix) and isinstance(result.get("status"), str):
            status[path[len(prefix):]] = result["status"]
    return status


def _relative_manifest(manifest_path: Any, workspace: Path) -> str:
    """La ruta del Manifiesto relativa al espacio de trabajo y con `/`; solo el nombre si queda fuera de él."""
    if manifest_path is None:
        return "migration-manifest.json"
    path = Path(manifest_path)
    try:
        relative = Path(os.path.relpath(str(path), str(workspace))).as_posix()
    except ValueError:
        return path.name
    return path.name if relative.startswith("..") or PurePosixPath(relative).is_absolute() else relative


class GapTracker:
    """Calcula el Estado_Brecha de cada brecha de la matriz y arma el documento `gap-coverage.json`."""

    def __init__(self, matrix: Any, source: str = "gap-matrix.json") -> None:
        self.matrix = _validate_matrix(source, matrix)
        self.source = source
        self.titles = {gap["id"]: str(gap.get("title", "")) for gap in self.matrix["gaps"]}

    @classmethod
    def default_matrix_path(cls) -> Path:
        """`templates/gap-matrix.json` junto a la carpeta `scripts/` de este Skill."""
        return Path(__file__).resolve().parent.parent / MATRIX_PATH

    @classmethod
    def load(cls, path: Any = None) -> "GapTracker":
        """Lee la matriz (UTF-8 con o sin BOM). Lanza `GapTrackerError` si falta, no es JSON o está mal formada."""
        path = Path(path) if path is not None else cls.default_matrix_path()
        try:
            text = path.read_bytes().decode("utf-8-sig")
        except OSError:
            raise GapTrackerError(f"{path.name}: la matriz de brechas no existe o no se puede leer") from None
        except UnicodeDecodeError:
            raise GapTrackerError(f"{path.name}: la matriz de brechas no está codificada en UTF-8") from None
        try:
            matrix = json.loads(text)
        except ValueError as error:
            raise GapTrackerError(f"{path.name}: la matriz de brechas no es JSON válido ({error})") from None
        return cls(matrix, path.name)

    def evaluate(self, workspace_root: Any, manifest: Any, manifest_path: Any = None,
                 template_results: Optional[Iterable[Mapping[str, Any]]] = None) -> Dict[str, Any]:
        """
        El documento `gap-coverage.json`: una entrada por brecha de la matriz, en su orden. `manifest` es el Manifiesto ya
        leído (da los módulos y los endpoints de las reglas `per`); `template_results` son los resultados de
        `TemplateValidator` (una plantilla rechazada no cierra una brecha).
        """
        workspace = Path(workspace_root)
        ctx = _Context(workspace / OUTPUT_FOLDER, manifest, _template_status(template_results))
        gaps = [self._evaluate_gap(gap, ctx) for gap in self.matrix["gaps"]]
        return {
            "_warning": PROFESSIONAL_REVIEW_WARNING,
            "schema_version": SCHEMA_VERSION,
            "generated_from": {
                "manifest": _relative_manifest(manifest_path, workspace),
                "matrix_version": self.matrix["version"],
            },
            "total_gaps": len(gaps),
            "gaps": gaps,
        }

    @staticmethod
    def _evaluate_gap(gap: Mapping[str, Any], ctx: _Context) -> Dict[str, Any]:
        closed = [_evaluate_rule(rule, ctx, True) for rule in gap.get("closed_when", [])]
        partial = [_evaluate_rule(rule, ctx, False) for rule in gap.get("partial_when", [])]
        if closed and all(outcome.satisfied for outcome in closed):
            status = STATUS_CLOSED
        elif partial and all(outcome.satisfied for outcome in partial):
            status = STATUS_PARTIAL
        else:
            status = STATUS_NONE
        cap = gap["max_status"]
        if STATUS_RANK[status] > STATUS_RANK[cap]:
            status = cap
        evidence: List[Dict[str, str]] = []
        cited = set()
        for outcome in closed + partial:
            if outcome.target in cited:
                continue
            cited.add(outcome.target)
            evidence.extend({"file": file, "found": found} for file, found in outcome.evidence)
        return {
            "id": gap["id"],
            "status": status,
            "max_status": cap,
            "evidence": evidence,
            "verifying_tests": list(gap.get("verifying_tests", [])),
            "missing": [problem for outcome in closed if not outcome.satisfied for problem in outcome.problems],
        }

    # -- serialización y resumen -------------------------------------------

    @staticmethod
    def dumps(document: Mapping[str, Any]) -> str:
        """JSON con sangría de 2, sin escapar los acentos y con un salto de línea al final."""
        return json.dumps(document, indent=2, ensure_ascii=False) + "\n"

    @classmethod
    def write(cls, path: Any, document: Mapping[str, Any]) -> None:
        """Escribe el documento en UTF-8 sin BOM y con LF en cualquier sistema; crea la carpeta si falta."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(cls.dumps(document).encode("utf-8"))

    @staticmethod
    def summarize(document: Mapping[str, Any]) -> Dict[str, int]:
        """Total de brechas y cuántas hay en cada estado."""
        counts = {"total": len(document["gaps"]), STATUS_CLOSED: 0, STATUS_PARTIAL: 0, STATUS_NONE: 0}
        for entry in document["gaps"]:
            counts[entry["status"]] += 1
        return counts

    @staticmethod
    def label(entry: Mapping[str, Any]) -> str:
        """El estado para los informes: con tope `parcial` y estado igual al tope, «parcial (cobertura prevista)»."""
        if entry["max_status"] == STATUS_PARTIAL and entry["status"] == STATUS_PARTIAL:
            return f"{entry['status']} (cobertura prevista)"
        return str(entry["status"])


__all__ = [
    "COVERAGE_FILENAME", "GapTracker", "GapTrackerError", "OUTPUT_FOLDER", "PROFESSIONAL_REVIEW_WARNING",
    "SCHEMA_VERSION", "STATUS_CLOSED", "STATUS_NONE", "STATUS_PARTIAL", "STATUS_RANK",
]
