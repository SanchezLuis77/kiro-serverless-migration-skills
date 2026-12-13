"""
policy.py: ayudantes de prueba de la política de salida transversal (T5, R28).

Reúne, sin depender de AWS, los detectores con los que las pruebas revisan lo que generan
los Skills 02 a 05:
  - la transformación `Transform: AWS::Serverless-2016-10-31` (R28.1)
  - identificadores de cuenta de 12 dígitos y regiones fijas fuera de las descripciones (R28.2)
  - `Resource: '*'` de IAM que no figura en la lista versionada `iam_no_resource_level.json`
    (R28.3), tanto en plantillas como en los bloques de código de las guías
  - la advertencia de revisión profesional (R28.4) y la nota de dependencia de servicios
    propietarios (R28.5)

Los dos textos canónicos están aquí. Los generadores los copian en el bloque común
`# BEGIN common:professional-review` ... `# END common:professional-review` (D-2, D-18); la
prueba de política busca la frase de reconocimiento estable de cada texto, no el texto completo,
para que cada formato (comentario YAML, Markdown, campo `_warning`) pueda darle su forma.

Dependencias solo de desarrollo: PyYAML, a través de `cfn.py`.
"""
import json
import re
import textwrap
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Tuple, Union

import yaml

from _test_support import cfn


# ---------------------------------------------------------------------------
# Textos canónicos (R28.4, R28.5, D-18)
# ---------------------------------------------------------------------------

#: Frase de reconocimiento estable de la advertencia de revisión profesional.
PROFESSIONAL_REVIEW_PHRASE = "ADVERTENCIA DE REVISIÓN PROFESIONAL"

#: Frase de reconocimiento estable de la nota de dependencia de servicios propietarios.
PROPRIETARY_DEPENDENCY_PHRASE = "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS"

# Cada texto es una sola línea sin saltos para que se pueda copiar tal cual como comentario
# YAML, línea de Markdown o valor de un campo JSON.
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

#: Campo de los reportes JSON que lleva la advertencia (un reporte JSON no admite comentarios).
WARNING_FIELD = "_warning"

#: Extensiones de los archivos generados que son plantillas, guías o reportes (R28.4).
WARNING_REQUIRED_SUFFIXES = (".yaml", ".yml", ".md", ".json")

#: Archivos de datos puros que no llevan advertencia: eventos de ejemplo y variables de entorno
#: del Skill 05 (`--generate operations`). Rutas relativas a `serverless-output/`; se comparan
#: por el final de la ruta, de modo que también valen con un prefijo (por ejemplo la carpeta
#: temporal de una prueba). La lista es explícita: un `.json` fuera de ella exige advertencia.
EXEMPT_DATA_FILES = (
    "operations/env.json",
    "operations/events/*.json",
)


# ---------------------------------------------------------------------------
# Hallazgos
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Finding:
    """Un incumplimiento localizado: dónde está, qué es y los valores que lo motivan."""
    where: str
    detail: str
    values: Tuple[str, ...] = ()

    def __str__(self) -> str:
        suffix = f": {', '.join(self.values)}" if self.values else ""
        return f"{self.where}: {self.detail}{suffix}"


def _as_template(template: Union[str, Mapping[str, Any]]) -> Any:
    """Acepta una plantilla ya cargada o su texto YAML/JSON (con !Ref, !Sub, ...)."""
    return cfn.load_template_text(template) if isinstance(template, str) else template


def _walk(node: Any, path: Tuple[str, ...] = ()) -> Iterator[Tuple[Tuple[str, ...], Any]]:
    """Recorre el documento y entrega (ruta, nodo) de cada elemento."""
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, path + (str(key),))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, path + (str(index),))


def _where(path: Iterable[str]) -> str:
    return "/".join(path) or "(raíz)"


# ---------------------------------------------------------------------------
# Transform SAM (R28.1)
# ---------------------------------------------------------------------------

SAM_TRANSFORM = "AWS::Serverless-2016-10-31"


def has_sam_transform(template: Union[str, Mapping[str, Any]]) -> bool:
    """True si la plantilla declara `Transform: AWS::Serverless-2016-10-31` en el nivel superior."""
    template = _as_template(template)
    if not isinstance(template, Mapping):
        return False
    transform = template.get("Transform")
    items = transform if isinstance(transform, list) else [transform]
    return any(
        item == SAM_TRANSFORM or (isinstance(item, dict) and item.get("Name") == SAM_TRANSFORM)
        for item in items
    )


# ---------------------------------------------------------------------------
# Identificadores fijos de cuenta y de región (R28.2)
# ---------------------------------------------------------------------------

# Claves cuyo contenido es solo texto descriptivo: ahí puede aparecer un ejemplo.
DESCRIPTION_KEYS = frozenset({"Description", "ConstraintDescription"})

# Doce dígitos exactos, sin letras ni dígitos pegados (excluye hashes y números más largos).
_ACCOUNT_ID = re.compile(r"(?<![0-9A-Za-z])\d{12}(?![0-9A-Za-z])")

_REGION = re.compile(
    r"(?<![0-9A-Za-z])"
    r"(?:(?:us|eu|ap|sa|ca|me|af|il|mx)-"
    r"(?:north|south|east|west|central|northeast|southeast|northwest|southwest)"
    r"|us-gov-(?:east|west)|cn-(?:north|northwest))"
    r"-\d(?!\d)"
)


def find_account_ids(text: str) -> List[str]:
    """Identificadores de cuenta de AWS (12 dígitos) que contiene el texto."""
    return _ACCOUNT_ID.findall(text)


def find_regions(text: str) -> List[str]:
    """Nombres de región de AWS escritos de forma fija (también dentro de una zona, `us-east-1a`)."""
    return _REGION.findall(text)


def _scalars_outside_descriptions(node: Any, path: Tuple[str, ...] = ()) -> Iterator[Tuple[Tuple[str, ...], str]]:
    """Claves y valores escalares como texto, sin entrar en `Description` ni `ConstraintDescription`."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in DESCRIPTION_KEYS:
                continue
            here = path + (str(key),)
            yield here, str(key)
            yield from _scalars_outside_descriptions(value, here)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _scalars_outside_descriptions(value, path + (str(index),))
    elif isinstance(node, (str, int)) and not isinstance(node, bool):
        # YAML convierte `AccountId: 123456789012` en un entero, y también cuenta.
        yield path, str(node)


def _fixed_identifiers(template: Union[str, Mapping[str, Any]], finder, detail: str) -> List[Finding]:
    findings = []
    for path, text in _scalars_outside_descriptions(_as_template(template)):
        found = finder(text)
        if found:
            findings.append(Finding(_where(path), detail, tuple(found)))
    return findings


def fixed_account_ids(template: Union[str, Mapping[str, Any]]) -> List[Finding]:
    """Identificadores de cuenta de 12 dígitos escritos en la plantilla fuera de las descripciones."""
    return _fixed_identifiers(template, find_account_ids, "identificador de cuenta fijo")


def fixed_regions(template: Union[str, Mapping[str, Any]]) -> List[Finding]:
    """Regiones de AWS escritas en la plantilla fuera de las descripciones."""
    return _fixed_identifiers(template, find_regions, "región fija")


# ---------------------------------------------------------------------------
# Mínimo privilegio: Resource '*' (R28.3)
# ---------------------------------------------------------------------------

IAM_ALLOWLIST_PATH = Path(__file__).with_name("iam_no_resource_level.json")


def load_iam_allowlist(path: Path = IAM_ALLOWLIST_PATH) -> Dict[str, str]:
    """Lee la lista versionada y devuelve {acción: justificación}. Rechaza entradas incompletas o con comodín."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    allowlist: Dict[str, str] = {}
    for entry in data["actions"]:
        action, why = entry.get("action"), entry.get("justification")
        if not isinstance(action, str) or not action.strip() or not isinstance(why, str) or not why.strip():
            raise ValueError(f"{path.name}: cada entrada exige 'action' y 'justification' no vacías: {entry!r}")
        if "*" in action:
            raise ValueError(f"{path.name}: no se aceptan acciones con comodín: {action!r}")
        allowlist[action] = why
    return allowlist


def _allowed_actions(allowlist: Optional[Union[Mapping[str, str], Iterable[str]]]) -> frozenset:
    """Nombres de acción aceptados, en minúsculas (IAM no distingue mayúsculas en las acciones)."""
    names = load_iam_allowlist() if allowlist is None else allowlist
    return frozenset(name.lower() for name in names)


def _is_statement(node: Any) -> bool:
    return (isinstance(node, dict) and "Effect" in node and "Resource" in node
            and ("Action" in node or "NotAction" in node))


def _has_wildcard(resource: Any) -> bool:
    """True si el `Resource` es `*` solo o dentro de una lista (o de las ramas de un Fn::If)."""
    if isinstance(resource, str):
        return resource.strip() == "*"
    if isinstance(resource, list):
        return any(_has_wildcard(item) for item in resource)
    if isinstance(resource, dict) and isinstance(resource.get("Fn::If"), list):
        return any(_has_wildcard(item) for item in resource["Fn::If"][1:])
    return False


def _action_names(action: Any) -> List[str]:
    items = action if isinstance(action, list) else [action]
    return [item if isinstance(item, str) else str(item) for item in items]


def _statement_findings(document: Any, allowed: frozenset, prefix: Tuple[str, ...]) -> List[Finding]:
    findings = []
    for path, node in _walk(document):
        # Un Deny sobre '*' restringe permisos, no los concede.
        if not _is_statement(node) or node.get("Effect") == "Deny" or not _has_wildcard(node["Resource"]):
            continue
        if "Action" in node:
            names = _action_names(node["Action"])
            offending = [name for name in names if name.lower() not in allowed] if names else ["(sin acciones)"]
        else:
            offending = ["NotAction"]
        if offending:
            findings.append(Finding(_where(prefix + path),
                                    "Resource '*' con acciones fuera de la lista versionada",
                                    tuple(offending)))
    return findings


def wildcard_iam_resources(template: Union[str, Mapping[str, Any]],
                           allowlist: Optional[Union[Mapping[str, str], Iterable[str]]] = None) -> List[Finding]:
    """
    Sentencias `Allow` de IAM de la plantilla con `Resource: '*'` cuyas acciones no están todas en
    la lista versionada. Cada hallazgo nombra la ruta (empieza por `Resources/<IdLógico>`) y las
    acciones que no se aceptan. Con `allowlist=None` usa `iam_no_resource_level.json`.
    """
    return _statement_findings(_as_template(template), _allowed_actions(allowlist), ())


# Bloque de código delimitado por ``` o ~~~ (con sangría opcional).
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n(.*?)^[ \t]*\1[ \t]*$", re.MULTILINE | re.DOTALL)

# `Resource: '*'`, `"Resource": "*"` o `"Resource": ["*"]` como último elemento de su línea.
_WILDCARD_RESOURCE_LINE = re.compile(
    r"""["']?\bResource["']?\s*:\s*\[?\s*["']?\*["']?\s*\]?(?=\s*(?:[,}]|$))""", re.MULTILINE)


def wildcard_iam_resources_in_text(text: str,
                                   allowlist: Optional[Union[Mapping[str, str], Iterable[str]]] = None) -> List[Finding]:
    """
    Lo mismo que `wildcard_iam_resources` para una guía en Markdown. Los bloques de código que se
    leen como YAML o JSON se analizan como plantillas (ruta `bloque N/...`). Un `Resource: '*'`
    fuera de un bloque analizable (texto suelto, JSON con comentarios, varios documentos) se
    informa siempre, con su número de línea, porque no se puede saber qué acciones concede.
    """
    allowed = _allowed_actions(allowlist)
    findings: List[Finding] = []
    block_number = 0

    def _scan_block(match: "re.Match[str]") -> str:
        nonlocal block_number
        block_number += 1
        try:
            document = cfn.load_template_text(textwrap.dedent(match.group(2)))
        except (yaml.YAMLError, ValueError, TypeError):
            return match.group(0)
        findings.extend(_statement_findings(document, allowed, (f"bloque {block_number}",)))
        # Se conserva el número de líneas para que las líneas informadas sigan siendo las del texto.
        return "\n" * match.group(0).count("\n")

    remainder = _FENCE.sub(_scan_block, text)
    for match in _WILDCARD_RESOURCE_LINE.finditer(remainder):
        line = remainder.count("\n", 0, match.start()) + 1
        findings.append(Finding(f"línea {line}", "Resource '*' fuera de un bloque de código analizable"))
    return findings


# ---------------------------------------------------------------------------
# Advertencia de revisión profesional y nota de dependencia (R28.4, R28.5)
# ---------------------------------------------------------------------------

def _contains_phrase(text: str, phrase: str) -> bool:
    # NFC: la misma frase escrita con tilde compuesta o descompuesta cuenta como igual.
    return phrase in unicodedata.normalize("NFC", text)


def has_professional_review_warning(text: str) -> bool:
    """True si el texto contiene la frase de la advertencia de revisión profesional."""
    return _contains_phrase(text, PROFESSIONAL_REVIEW_PHRASE)


def has_proprietary_dependency_note(text: str) -> bool:
    """True si el texto contiene la frase de la nota de dependencia de servicios propietarios."""
    return _contains_phrase(text, PROPRIETARY_DEPENDENCY_PHRASE)


def json_warning(content: str) -> str:
    """Valor del campo `_warning` de un reporte JSON; '' si falta, no es texto o el JSON no es un objeto."""
    try:
        data = json.loads(content)
    except ValueError:
        return ""
    value = data.get(WARNING_FIELD) if isinstance(data, dict) else None
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "\n".join(value)
    return ""


def _notice_scope(path: Path, content: str) -> str:
    """Texto donde debe aparecer el aviso: en un `.json`, solo el campo `_warning`; en el resto, todo el archivo."""
    return json_warning(content) if path.suffix.lower() == ".json" else content


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def file_has_professional_review_warning(path: Path) -> bool:
    path = Path(path)
    return has_professional_review_warning(_notice_scope(path, _read_text(path)))


def file_has_proprietary_dependency_note(path: Path) -> bool:
    path = Path(path)
    return has_proprietary_dependency_note(_notice_scope(path, _read_text(path)))


def is_exempt_data_file(path: Any) -> bool:
    """True si el archivo es uno de los datos puros de `EXEMPT_DATA_FILES`."""
    relative = PurePosixPath(str(path).replace("\\", "/"))
    return any(relative.match(pattern) for pattern in EXEMPT_DATA_FILES)


def requires_professional_review_warning(path: Any) -> bool:
    """True si el archivo es una plantilla, guía o reporte que debe llevar la advertencia."""
    suffix = PurePosixPath(str(path).replace("\\", "/")).suffix.lower()
    return suffix in WARNING_REQUIRED_SUFFIXES and not is_exempt_data_file(path)
