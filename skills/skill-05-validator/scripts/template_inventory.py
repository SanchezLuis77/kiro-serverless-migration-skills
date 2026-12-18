"""
template_inventory.py — Skill 05 (C05.1): lector de plantillas CloudFormation/SAM en YAML o JSON (R16.3, R17.4).

Módulo hermano de `validate_infrastructure.py` (D-3): solo biblioteca estándar, sin red, sin programas externos y sin
escribir archivos. Lo importan las reglas de brecha (`GapTracker`), la observabilidad (`ObservabilityBuilder`), la
operación (`OperationsBuilder`) y las pruebas de mutación. No valida nada y no sustituye a cfn-lint: lee lo que una
plantilla dice, aunque sea inválida para CloudFormation, y solo falla cuando no la puede leer.

Qué devuelve `TemplateInventory.read(ruta)` (o `TemplateInventory.parse(texto, nombre)`), por plantilla:

    .source                         nombre del archivo (solo el nombre, nunca la carpeta), el que usan los mensajes de error
    .transform                      tupla de textos: () si falta, ("AWS::Serverless-2016-10-31",) si es una cadena, o la lista
    .parameters                     {nombre: Parameter(name, type, default)}; `default` es el texto si `Default` es un escalar
                                    (también uno vacío o de bloque `|` y `>`) y None si falta o es una lista o un mapa
    .resources                      tupla de Resource(logical_id, type, properties_text) en el orden del archivo
    .outputs                        tupla de Output(logical_id, export_name): la expresión de `Export.Name` tal como está
                                    escrita (`!Sub '${EnvironmentName}-ApiId'`) o None si la salida no se exporta
    .globals_text                   bloque `Globals` como texto ("" si no hay)
    .find(type=None)                lista de recursos de un `Type` (todos si no se indica)
    .functions()                    recursos `AWS::Serverless::Function` y `AWS::Lambda::Function`
    .function_environment(recurso)  nombres de variables de entorno de una función, ordenados: las de `Globals.Function`
                                    (solo para `AWS::Serverless::Function`, como hace SAM) más las propias

Qué ofrece cada `Resource`:

    .properties_text                bloque `Properties` como texto, con el contenido exacto del archivo (comentarios, comillas
                                    y escalares de bloque incluidos), sin la sangría común y con saltos de línea LF
    .contains(fragmento)            True si el bloque tiene ese texto fuera de los comentarios de YAML; los espacios repetidos
                                    cuentan como uno. `Tracing: Active` en un comentario no cuenta como `Tracing: Active`.
    .property(*ruta)                texto del valor en esa ruta de claves (`property("Environment", "Variables", "LOG_LEVEL")`):
                                    el valor de una línea sin comillas ni comentario, o el bloque anidado como texto; None si no existe
    .property_keys(*ruta)           claves del mapa en esa ruta (sin ruta, las de primer nivel de `Properties`), en orden

Qué lee y qué no. No es un parser YAML completo: lee el subconjunto que producen los Skills 02 a 04 y los desarrolladores
de plantillas SAM, a partir de la sangría de cada línea. Secciones de primer nivel (`Transform`, `Parameters`, `Resources`,
`Outputs`, `Globals`; las demás se reconocen y se ignoran), identificadores a nivel 2, `Type` y `Properties` de cada
recurso, escalares de bloque `|` y `>` (su contenido nunca se toma por claves ni por comentarios), etiquetas cortas
(`!Ref`, `!Sub`, `!GetAtt`, `!ImportValue`, `!Join`, `!Select`, `!If`...) y `Fn::` en forma larga, comentarios, comillas
simples y dobles. Los recursos, los parámetros y las salidas deben estar en estilo de bloque (`Id:` y debajo sus claves):
un valor de flujo en esa posición (`Id: {Type: ...}`) produce un error con su línea. Los valores de flujo dentro de las
propiedades (`AllowedValues: [1, 3]`) son texto y no se recorren. En JSON, `Properties` se reescribe como líneas
`Clave: valor` con sangría de 2 espacios para que `contains`, `property` y `property_keys` funcionen igual que en YAML.

Errores: todo lo que impide leer la plantilla lanza `TemplateInventoryError` (subclase de `ValueError`), con un mensaje de una
línea que empieza por el nombre del archivo: archivo ausente, que no es UTF-8 o vacío; texto que no es YAML ni JSON de una
plantilla; JSON roto; tabuladores en la sangría; recurso sin `Type`; identificador repetido (se rechaza en lugar de elegir
uno, para que el inventario no cuente dos veces ni calle un recurso); valor de flujo donde se exige estilo de bloque. Quien
llama (el Validador) lo captura y lo informa sin traceback.

Reglas del módulo: determinista (el mismo texto da el mismo inventario), UTF-8 sin BOM, LF, compatible con Python 3.9 y sin
rutas ni datos personales.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

LAMBDA_FUNCTION_TYPES = ("AWS::Serverless::Function", "AWS::Lambda::Function")

#: Secciones de primer nivel de una plantilla de CloudFormation/SAM. Con alguna se reconoce el texto como plantilla.
KNOWN_SECTIONS = (
    "AWSTemplateFormatVersion", "Description", "Metadata", "Parameters", "Rules", "Mappings", "Conditions",
    "Transform", "Globals", "Hooks", "Resources", "Outputs",
)


class TemplateInventoryError(ValueError):
    """La plantilla no se puede leer. El mensaje es de una línea y empieza por el nombre del archivo."""


@dataclass(frozen=True)
class Parameter:
    """Un parámetro: nombre, `Type` (None si falta) y `Default` como texto si es escalar (None si falta o no lo es)."""
    name: str
    type: Optional[str]
    default: Optional[str]


@dataclass(frozen=True)
class Output:
    """Una salida: id lógico y expresión de `Export.Name` (None si no se exporta)."""
    logical_id: str
    export_name: Optional[str]


@dataclass(frozen=True)
class Resource:
    """Un recurso: id lógico, `Type` y el bloque `Properties` como texto (vacío si no tiene)."""
    logical_id: str
    type: str
    properties_text: str

    def contains(self, fragment: str) -> bool:
        """True si `fragment` está en las propiedades, sin contar los comentarios de YAML; los espacios repetidos cuentan como uno."""
        return _squeeze(fragment) in _squeeze(_without_comments(self.properties_text))

    def property(self, *path: str) -> Optional[str]:
        """Texto del valor en `path` (al menos una clave): el valor en línea sin comillas ni comentario, o el bloque anidado; None si no existe."""
        if not path:
            raise ValueError("property necesita al menos una clave; sin ruta, use properties_text")
        found = _walk(self.properties_text, path)
        if found is None or found[3] is None:
            return None
        lines, flags, _, entry = found
        return _entry_text(lines, flags, entry)

    def property_keys(self, *path: str) -> Tuple[str, ...]:
        """Claves del mapa en `path` (sin ruta, las de primer nivel de `Properties`), en el orden del archivo."""
        return _keys_at(self.properties_text, path)


@dataclass(frozen=True)
class TemplateInventory:
    """Lo que una plantilla declara: `Transform`, parámetros, recursos, salidas y `Globals` (ver la cabecera del módulo)."""
    source: str
    transform: Tuple[str, ...]
    parameters: Dict[str, Parameter]
    resources: Tuple[Resource, ...]
    outputs: Tuple[Output, ...]
    globals_text: str

    @classmethod
    def read(cls, path: Any) -> "TemplateInventory":
        """Lee una plantilla de un archivo (UTF-8 con o sin BOM; YAML o JSON). Lanza `TemplateInventoryError` si no se puede leer."""
        path = Path(path)
        try:
            raw = path.read_bytes()
        except OSError:
            raise TemplateInventoryError(f"{path.name}: el archivo no existe o no se puede leer") from None
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise TemplateInventoryError(f"{path.name}: el archivo no está codificado en UTF-8") from None
        return cls.parse(text, path.name)

    @classmethod
    def parse(cls, text: str, source: str = "plantilla") -> "TemplateInventory":
        """Lee el texto de una plantilla; `source` es el nombre que usan los mensajes de error."""
        body = text.lstrip("\ufeff")
        if not body.strip():
            raise TemplateInventoryError(f"{source}: el archivo está vacío")
        if body.lstrip().startswith("{"):
            return _from_json(body, source)
        return _from_yaml(_LINE_BREAK.split(body), source)

    def find(self, type: Optional[str] = None) -> List[Resource]:
        """Recursos del `Type` indicado, en el orden del archivo (todos si no se indica)."""
        return [resource for resource in self.resources if type is None or resource.type == type]

    def functions(self) -> List[Resource]:
        """Las funciones Lambda: `AWS::Serverless::Function` y `AWS::Lambda::Function`."""
        return [resource for resource in self.resources if resource.type in LAMBDA_FUNCTION_TYPES]

    def function_environment(self, resource: Resource) -> Tuple[str, ...]:
        """
        Nombres de las variables de entorno de una función, ordenados y sin repetir: las propias (`Environment.Variables`)
        y, solo en `AWS::Serverless::Function`, las de `Globals.Function.Environment.Variables` (así combina SAM).
        """
        names = set(resource.property_keys("Environment", "Variables"))
        if resource.type == "AWS::Serverless::Function":
            names.update(_keys_at(self.globals_text, ("Function", "Environment", "Variables")))
        return tuple(sorted(names))


# ---------------------------------------------------------------------------
# Texto: líneas, comentarios y valores
# ---------------------------------------------------------------------------

_LINE_BREAK = re.compile(r"\r\n|\r|\n")

#: Línea `clave: resto` de un mapa de bloque. La clave es simple o va entre comillas; los dos puntos de `Fn::Sub` no la cortan
#: porque el separador es `:` seguido de espacio o del fin de línea.
_KEY_LINE = re.compile(
    r"""^(?P<indent> *)(?P<key>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s\-#?!&*|>%@`'"\[\]{},][^#]*?|-[^\s#][^#]*?)"""
    r"""\s*:(?:[ \t]+(?P<rest>.*))?$"""
)

#: Cabecera de un escalar de bloque (`|`, `>`, `|-`, `!Sub |`...) al final de una línea de clave o de elemento de lista.
_BLOCK_HEADER = re.compile(r"(?::|^\s*-)[ \t]+(?:![^\s]+[ \t]+)*[|>][-+0-9]*[ \t]*(?:#.*)?$")
_BLOCK_START = re.compile(r"^[|>][-+0-9]*$")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _is_comment_or_blank(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def _drop_comment(text: str) -> str:
    """Quita el comentario final (`#` precedido de espacio y fuera de comillas) y los espacios del final."""
    quote = ""
    i = 0
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\" and quote == '"':
                i += 2
                continue
            if char == quote:
                if quote == "'" and text[i + 1:i + 2] == "'":
                    i += 2
                    continue
                quote = ""
        elif char in "'\"" and (i == 0 or text[i - 1] in " \t[{,"):
            quote = char
        elif char == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _unescape(text: str) -> str:
    return re.sub(r'\\(["\\/nt])', lambda found: {"n": "\n", "t": "\t"}.get(found.group(1), found.group(1)), text)


def _clean_value(raw: str) -> str:
    """Valor de una línea: sin comentario final y sin las comillas que lo rodean (un valor con etiqueta se deja tal cual)."""
    text = _drop_comment(raw).strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return _unescape(text[1:-1])
    return text


def _flow_items(text: str) -> List[str]:
    """Elementos de una lista de flujo `[a, 'b, c', [d]]` (separa solo las comas del primer nivel)."""
    inner = text.strip()
    if inner.startswith("["):
        inner = inner[1:inner.rfind("]")] if "]" in inner else inner[1:]
    items, current = [], []
    depth, quote, escaped = 0, "", False
    for char in inner:
        if quote:
            current.append(char)
            if escaped:
                escaped = False
            elif char == "\\" and quote == '"':
                escaped = True
            elif char == quote:
                quote = ""
            continue
        if char in "'\"":
            quote = char
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        elif char == "," and depth == 0:
            items.append("".join(current))
            current = []
            continue
        current.append(char)
    items.append("".join(current))
    return [_clean_value(item) for item in items if item.strip()]


def _squeeze(text: str) -> str:
    """Espacios repetidos como uno, sin espacios en los extremos de cada línea."""
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n"))


def _scalar_flags(lines: List[str]) -> List[bool]:
    """Marca las líneas que son contenido de un escalar de bloque (`|` o `>`): ahí no hay claves ni comentarios de YAML."""
    flags = [False] * len(lines)
    i = 0
    while i < len(lines):
        line = lines[i]
        if not _is_comment_or_blank(line) and _BLOCK_HEADER.search(line):
            parent = _parent_indent(line)
            last = i
            for j in range(i + 1, len(lines)):
                if lines[j].strip():
                    if _indent(lines[j]) <= parent:
                        break
                    last = j
            for j in range(i + 1, last + 1):
                flags[j] = True
            i = last
        i += 1
    return flags


def _parent_indent(line: str) -> int:
    """Sangría que el contenido de un escalar de bloque debe superar: la de la clave (o la del guion si el elemento es el escalar)."""
    indent = _indent(line)
    column, rest = indent, line[indent:]
    while rest.startswith("- "):
        stripped = rest[2:].lstrip(" ")
        column += len(rest) - len(stripped)
        rest = stripped
    return column if _KEY_LINE.match(rest) else indent


def _without_comments(text: str) -> str:
    """El texto sin las líneas de comentario ni los comentarios finales (el contenido de escalares de bloque no se toca)."""
    lines = text.split("\n")
    flags = _scalar_flags(lines)
    kept = []
    for line, in_scalar in zip(lines, flags):
        if in_scalar:
            kept.append(line)
        elif not line.strip().startswith("#"):
            kept.append(_drop_comment(line))
    return "\n".join(kept)


# ---------------------------------------------------------------------------
# Estructura de bloque: entradas `clave:` y sus cuerpos
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Entry:
    key: str
    index: int            # índice (desde 0) de la línea de la clave
    rest: str             # texto que sigue a `clave:` en esa línea, sin tratar
    body: Tuple[int, int]  # [inicio, fin) de las líneas del valor anidado, sin los comentarios y blancos finales


def _unquote_key(key: str) -> str:
    return _clean_value(key) if key[:1] in "'\"" else key.strip()


def _entries(lines: List[str], flags: List[bool], start: int, end: int, indent: int) -> List[_Entry]:
    """Entradas `clave:` con exactamente esa sangría en el rango, cada una con su cuerpo (lo más sangrado o la lista que sigue)."""
    found = []
    i = start
    while i < end:
        match = None
        if not flags[i] and not _is_comment_or_blank(lines[i]) and _indent(lines[i]) == indent:
            match = _KEY_LINE.match(lines[i])
        if match is None:
            i += 1
            continue
        last = i
        for j in range(i + 1, end):
            if flags[j]:
                last = j
            elif not _is_comment_or_blank(lines[j]):
                deeper = _indent(lines[j]) > indent
                same_level_list = _indent(lines[j]) == indent and re.match(r"-(\s|$)", lines[j].lstrip(" "))
                if not (deeper or same_level_list):
                    break
                last = j
        found.append(_Entry(_unquote_key(match.group("key")), i, match.group("rest") or "", (i + 1, last + 1)))
        i = last + 1
    return found


def _first_indent(lines: List[str], flags: List[bool], start: int, end: int) -> Optional[int]:
    """Sangría de la primera línea con contenido del rango (un comentario no cuenta), o None si no hay."""
    for i in range(start, end):
        if lines[i].strip() and (flags[i] or not lines[i].lstrip().startswith("#")):
            return _indent(lines[i])
    return None


def _children(lines: List[str], flags: List[bool], body: Tuple[int, int]) -> Dict[str, _Entry]:
    """Entradas del primer nivel de un cuerpo, por clave (la última si se repite)."""
    indent = _first_indent(lines, flags, body[0], body[1])
    if indent is None:
        return {}
    return {entry.key: entry for entry in _entries(lines, flags, body[0], body[1], indent)}


def _body_text(lines: List[str], flags: List[bool], body: Tuple[int, int]) -> str:
    """El cuerpo como texto: sus líneas tal cual, sin la sangría de la primera línea con contenido y con LF."""
    start, end = body
    shift = _first_indent(lines, flags, start, end)
    if start >= end or shift is None:
        return ""
    return "\n".join(line[min(shift, _indent(line)):] for line in lines[start:end])


def _entry_text(lines: List[str], flags: List[bool], entry: _Entry) -> str:
    """Valor de una entrada: el texto de su línea (sin comillas ni comentario) o, si no tiene, el bloque anidado como texto."""
    inline = _drop_comment(entry.rest).strip()
    if inline and not _BLOCK_START.match(inline):
        return _clean_value(inline)
    return _body_text(lines, flags, entry.body)


def _walk(text: str, path: Tuple[str, ...]) -> Optional[Tuple[List[str], List[bool], Tuple[int, int], Optional[_Entry]]]:
    """
    Recorre las claves de `path` dentro de un texto de bloque. Devuelve (líneas, marcas, cuerpo, entrada final) o None si
    falta alguna clave; con una ruta vacía, el cuerpo es el texto entero y la entrada es None.
    """
    lines = text.split("\n")
    flags = _scalar_flags(lines)
    body, entry = (0, len(lines)), None
    for key in path:
        entry = _children(lines, flags, body).get(key)
        if entry is None:
            return None
        body = entry.body
    return lines, flags, body, entry


def _keys_at(text: str, path: Tuple[str, ...]) -> Tuple[str, ...]:
    found = _walk(text, path) if text else None
    if found is None:
        return ()
    lines, flags, body, _ = found
    indent = _first_indent(lines, flags, body[0], body[1])
    if indent is None:
        return ()
    return tuple(entry.key for entry in _entries(lines, flags, body[0], body[1], indent))


# ---------------------------------------------------------------------------
# YAML
# ---------------------------------------------------------------------------

def _fail(source: str, message: str, line: Optional[int] = None) -> TemplateInventoryError:
    where = f"línea {line}: " if line is not None else ""
    return TemplateInventoryError(f"{source}: {where}{message}")


def _from_yaml(lines: List[str], source: str) -> TemplateInventory:
    flags = _scalar_flags(lines)
    for number, line in enumerate(lines, 1):
        if not flags[number - 1] and line.strip() and re.match(r" *\t", line):
            raise _fail(source, "la sangría usa tabuladores, que YAML no admite", number)
    sections: Dict[str, _Entry] = {}
    for entry in _entries(lines, flags, 0, len(lines), 0):
        if entry.key in KNOWN_SECTIONS:
            if entry.key in sections:
                raise _fail(source, f"la sección {entry.key} está repetida (líneas {sections[entry.key].index + 1} "
                                    f"y {entry.index + 1})")
            sections[entry.key] = entry
    if not sections:
        raise _fail(source, "no es una plantilla de CloudFormation en YAML ni en JSON: no hay ninguna sección de primer "
                            "nivel conocida (Resources, Parameters, Outputs, Transform...)")
    return TemplateInventory(
        source=source,
        transform=_yaml_transform(lines, flags, sections.get("Transform")),
        parameters=_yaml_parameters(lines, flags, sections.get("Parameters"), source),
        resources=_yaml_resources(lines, flags, sections.get("Resources"), source),
        outputs=_yaml_outputs(lines, flags, sections.get("Outputs"), source),
        globals_text=_body_text(lines, flags, sections["Globals"].body) if "Globals" in sections else "",
    )


def _require_block(entry: _Entry, source: str, what: str) -> None:
    inline = _drop_comment(entry.rest).strip()
    if inline:
        raise _fail(source, f"{what} '{entry.key}' está en estilo de flujo ({inline[:30]}), que el lector no admite; "
                            f"use estilo de bloque", entry.index + 1)


def _section_entries(lines: List[str], flags: List[bool], section: Optional[_Entry], source: str,
                     label: str) -> List[_Entry]:
    if section is None:
        return []
    inline = _drop_comment(section.rest).strip()
    if inline and inline != "{}":
        raise _fail(source, f"la sección {label} está en estilo de flujo, que el lector no admite", section.index + 1)
    indent = _first_indent(lines, flags, section.body[0], section.body[1])
    if indent is None:
        return []
    return _entries(lines, flags, section.body[0], section.body[1], indent)


def _unique(seen: Dict[str, int], entry: _Entry, source: str, what: str, repeated: str) -> None:
    if entry.key in seen:
        raise _fail(source, f"{what} '{entry.key}' está {repeated} (líneas {seen[entry.key]} y {entry.index + 1})")
    seen[entry.key] = entry.index + 1


def _yaml_transform(lines: List[str], flags: List[bool], entry: Optional[_Entry]) -> Tuple[str, ...]:
    if entry is None:
        return ()
    inline = _drop_comment(entry.rest).strip()
    start, end = entry.body
    if inline.startswith("["):
        while inline.count("[") > inline.count("]") and start < end:   # lista de flujo en varias líneas
            inline += " " + _drop_comment(lines[start]).strip()
            start += 1
        return tuple(_flow_items(inline))
    if inline and not _BLOCK_START.match(inline):
        return (_clean_value(inline),)
    items = []
    for i in range(start, end):
        stripped = lines[i].strip()
        if not flags[i] and (stripped == "-" or stripped.startswith("- ")):
            value = _clean_value(stripped[1:])
            if value:
                items.append(value)
    return tuple(items)


def _default_text(lines: List[str], flags: List[bool], entry: Optional[_Entry]) -> Optional[str]:
    if entry is None:
        return None
    inline = _drop_comment(entry.rest).strip()
    if not inline or inline[0] in "[{":
        return None                                  # nulo, lista o mapa: no es un escalar
    if _BLOCK_START.match(inline):
        text = _body_text(lines, flags, entry.body)
        parts = [part.strip() for part in text.split("\n") if part.strip()]
        return (" ".join(parts) if inline[0] == ">" else text).strip()
    return _clean_value(inline)


def _yaml_parameters(lines: List[str], flags: List[bool], section: Optional[_Entry],
                     source: str) -> Dict[str, Parameter]:
    parameters: Dict[str, Parameter] = {}
    seen: Dict[str, int] = {}
    for entry in _section_entries(lines, flags, section, source, "Parameters"):
        _require_block(entry, source, "el parámetro")
        _unique(seen, entry, source, "el parámetro", "repetido")
        children = _children(lines, flags, entry.body)
        type_entry = children.get("Type")
        parameters[entry.key] = Parameter(
            name=entry.key,
            type=(_clean_value(type_entry.rest) or None) if type_entry is not None else None,
            default=_default_text(lines, flags, children.get("Default")),
        )
    return parameters


def _yaml_resources(lines: List[str], flags: List[bool], section: Optional[_Entry], source: str) -> Tuple[Resource, ...]:
    resources = []
    seen: Dict[str, int] = {}
    for entry in _section_entries(lines, flags, section, source, "Resources"):
        _require_block(entry, source, "el recurso")
        _unique(seen, entry, source, "el recurso", "repetido")
        children = _children(lines, flags, entry.body)
        type_entry = children.get("Type")
        type_text = _clean_value(type_entry.rest) if type_entry is not None else ""
        if not type_text:
            raise _fail(source, f"el recurso '{entry.key}' no tiene `Type`", entry.index + 1)
        properties = children.get("Properties")
        if properties is None:
            text = ""
        else:
            inline = _drop_comment(properties.rest).strip()
            text = inline if inline and not _BLOCK_START.match(inline) else _body_text(lines, flags, properties.body)
        resources.append(Resource(entry.key, type_text, text))
    return tuple(resources)


def _yaml_outputs(lines: List[str], flags: List[bool], section: Optional[_Entry], source: str) -> Tuple[Output, ...]:
    outputs = []
    seen: Dict[str, int] = {}
    for entry in _section_entries(lines, flags, section, source, "Outputs"):
        _require_block(entry, source, "la salida")
        _unique(seen, entry, source, "la salida", "repetida")
        export = _children(lines, flags, entry.body).get("Export")
        name = None
        if export is not None:
            _require_block(export, source, "el `Export` de la salida")
            name_entry = _children(lines, flags, export.body).get("Name")
            name = (_entry_text(lines, flags, name_entry) or None) if name_entry is not None else None
        outputs.append(Output(entry.key, name))
    return tuple(outputs)


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def _plain(text: str) -> bool:
    """True si el texto se puede escribir como escalar YAML sin comillas sin cambiar su lectura."""
    return bool(text) and "\n" not in text and ": " not in text and " #" not in text and not text.endswith(":") \
        and text[0] not in "!&*[]{},#|>'\"%@`-? " and text[-1] != " "


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, list):
        return "[]"
    if isinstance(value, str):
        return value if _plain(value) else json.dumps(value, ensure_ascii=False)
    return json.dumps(value)


def _render(value: Any, indent: int = 0) -> List[str]:
    """Un valor JSON como líneas `Clave: valor` con sangría de 2 espacios (el texto que ven las búsquedas de YAML)."""
    pad = " " * indent
    lines: List[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, (dict, list)) and item:
                lines.append(f"{pad}{key}:")
                lines.extend(_render(item, indent + 2))
            else:
                lines.append(f"{pad}{key}: {_scalar(item)}")
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)) and item:
                lines.append(f"{pad}-")
                lines.extend(_render(item, indent + 2))
            else:
                lines.append(f"{pad}- {_scalar(item)}")
    else:
        lines.append(f"{pad}{_scalar(value)}")
    return lines


def _expression(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)


def _json_section(document: Dict[str, Any], name: str, source: str) -> Dict[str, Any]:
    section = document.get(name)
    if section is None:
        return {}
    if not isinstance(section, dict) or not all(isinstance(item, dict) for item in section.values()):
        raise _fail(source, f"la sección {name} del JSON debe ser un objeto con un objeto por elemento")
    return section


def _json_default(spec: Dict[str, Any]) -> Optional[str]:
    value = spec.get("Default")
    if value is None or isinstance(value, (dict, list)):
        return None
    return value if isinstance(value, str) else _scalar(value)


def _from_json(text: str, source: str) -> TemplateInventory:
    def no_repeats(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        seen = set()
        for key, _ in pairs:
            if key in seen:
                raise _fail(source, f"la clave '{key}' está repetida en el JSON")
            seen.add(key)
        return dict(pairs)

    try:
        document = json.loads(text, object_pairs_hook=no_repeats)
    except TemplateInventoryError:
        raise
    except ValueError as error:
        raise _fail(source, f"no es JSON válido ({error})") from None
    if not isinstance(document, dict) or not any(name in document for name in KNOWN_SECTIONS):
        raise _fail(source, "no es una plantilla de CloudFormation: el JSON no tiene ninguna sección de primer nivel "
                            "conocida (Resources, Parameters, Outputs, Transform...)")
    raw_transform = document.get("Transform")
    items = raw_transform if isinstance(raw_transform, list) else [] if raw_transform is None else [raw_transform]
    resources = []
    for logical_id, spec in _json_section(document, "Resources", source).items():
        type_text = spec.get("Type")
        if not isinstance(type_text, str) or not type_text:
            raise _fail(source, f"el recurso '{logical_id}' no tiene `Type`")
        properties = spec.get("Properties")
        resources.append(Resource(logical_id, type_text, "\n".join(_render(properties)) if properties else ""))
    outputs = []
    for logical_id, spec in _json_section(document, "Outputs", source).items():
        export = spec.get("Export")
        name = export.get("Name") if isinstance(export, dict) else None
        outputs.append(Output(logical_id, _expression(name) if name is not None else None))
    return TemplateInventory(
        source=source,
        transform=tuple(_expression(item) for item in items),
        parameters={name: Parameter(name, spec.get("Type") if isinstance(spec.get("Type"), str) else None,
                                    _json_default(spec))
                    for name, spec in _json_section(document, "Parameters", source).items()},
        resources=tuple(resources),
        outputs=tuple(outputs),
        globals_text="\n".join(_render(document["Globals"])) if document.get("Globals") else "",
    )
