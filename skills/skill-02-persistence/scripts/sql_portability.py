"""
sql_portability.py — Skill 02 (C02.2, D-12): informe de portabilidad de funciones SQL.

Convierte los usos de funciones SQLite no portables que detecta
`ModelAnalyzer._detect_sqlite_functions` (análisis AST de `generate_persistence.py`) en el informe
`sql-portability-report.json`. Para cada uso de `func.strftime` resuelve el formato y propone la
expresión PostgreSQL equivalente. El Skill recomienda y no reescribe: solo lee el monolito y solo
escribe el informe en el directorio de salida (ALC-X).

Componentes:
  - `translate_format(fmt, column)`: traduce un formato de `strftime` con la tabla
    `STRFTIME_TO_POSTGRES` (D-12). Soporta `%Y %m %d %H %M %S %j %W %%`; con un código no
    soportado devuelve `None`.
  - `StrftimeFormatResolver`: resuelve el primer argumento de `func.strftime`. Si es una constante
    la usa; si es un nombre, reúne las asignaciones de constantes a ese nombre en la misma función
    (por ejemplo `formato_fecha = '%Y-%m'` en las ramas de un `if`). Un nombre que además es un
    parámetro, o que recibe un valor no constante, no se resuelve.
  - `SqlPortabilityReporter`: arma y escribe el informe.

Por qué `%W` no usa `to_char(..., 'WW')` ni `'IW'`: `%W` de SQLite numera las semanas desde el
primer lunes del año (00 a 53); `WW` de PostgreSQL cuenta bloques de 7 días desde el 1 de enero e
`IW` usa la semana ISO. Ninguno coincide con SQLite en enero. La traducción calcula la misma regla
de SQLite de forma explícita: `(doy - 1 + 7 - ((dow + 6) % 7)) / 7`, con relleno a dos dígitos.

Formato del informe (`design.md`, "Informe de portabilidad SQL"):

    {
      "_warning": "ADVERTENCIA DE REVISIÓN PROFESIONAL: ...",
      "models_detected": 5,
      "patterns": [
        {
          "file": "app/blueprints/reportes/routes.py", "line": 149,
          "function": "strftime", "kind": "func", "resolved": true,
          "formats": [{"format": "%Y-%m", "postgres": "to_char({col}, 'YYYY-MM')"}, ...]
        }
      ],
      "adaptation_warnings": []
    }

  - `{col}` es el marcador de la columna: el desarrollador lo sustituye por la columna de su consulta.
  - `resolved` es verdadero solo si el formato se resolvió a constantes y todas se pueden traducir.
  - Marca de revisión manual: `manual_review: true`, con `manual_review_reason` (una frase breve).
    Aparece en cada uso que no se resolvió o que tiene un formato no soportado, y no aparece en los
    usos resueltos. En un formato no soportado, `postgres` vale `null`; cuando el formato no es
    constante, `formats` queda vacío.
  - Las funciones SQLite sin formato (`datetime`, `julianday`) y el SQL crudo se listan con
    `resolved: false` y revisión manual, porque este módulo no los traduce.

Solo usa la biblioteca estándar de Python 3.9+. No ejecuta ni importa el código del monolito.
"""

import ast
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

# Advertencia de revisión profesional (R28.4, D-2, D-18). Es una copia del bloque común que
# llevan los scripts de los Skills: cada Skill es independiente (no importa código de otro Skill
# ni de las pruebas) y una prueba comprueba que las copias entre los marcadores coinciden. En un
# reporte JSON la advertencia va en el primer campo, `_warning`.
# BEGIN common:professional-review
PROFESSIONAL_REVIEW_WARNING = (
    "ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. "
    "Antes de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de "
    "IAM, la configuración de CORS, los costos estimados y los mecanismos de autenticación."
)
# END common:professional-review

REPORT_FILENAME = "sql-portability-report.json"

#: Marcador de la columna en las expresiones PostgreSQL del informe.
COLUMN_PLACEHOLDER = "{col}"

# Semana de SQLite (`%W`): lunes como primer día, semana 00 antes del primer lunes.
# `extract(dow ...)` de PostgreSQL da 0 para el domingo; `(dow + 6) % 7` da 0 para el lunes.
SQLITE_WEEK_EXPRESSION = (
    "lpad((((extract(doy from {col})::int - 1) + 7 "
    "- ((extract(dow from {col})::int + 6) % 7)) / 7)::text, 2, '0')"
)

_TO_CHAR = "to_char"
_EXPRESSION = "expression"
_LITERAL = "literal"

#: Tabla de D-12: código de `strftime` -> (tipo, valor). `to_char` es el patrón de `to_char`;
#: `expression` es una expresión completa con el marcador `{col}`; `literal` es un texto fijo.
STRFTIME_TO_POSTGRES: Dict[str, Tuple[str, str]] = {
    "%Y": (_TO_CHAR, "YYYY"),
    "%m": (_TO_CHAR, "MM"),
    "%d": (_TO_CHAR, "DD"),
    "%H": (_TO_CHAR, "HH24"),
    "%M": (_TO_CHAR, "MI"),
    "%S": (_TO_CHAR, "SS"),
    "%j": (_TO_CHAR, "DDD"),
    "%W": (_EXPRESSION, SQLITE_WEEK_EXPRESSION),
    "%%": (_LITERAL, "%"),
}

SUPPORTED_CODES = tuple(STRFTIME_TO_POSTGRES)

# Caracteres que `to_char` copia tal cual; cualquier otro texto fijo va entre comillas dobles.
_PLAIN_TO_CHAR_LITERAL = frozenset("-/: ")


# ---------------------------------------------------------------------------
# translate_format (D-12)
# ---------------------------------------------------------------------------

def _tokenize(fmt: str) -> Optional[List[Tuple[str, str]]]:
    """Divide el formato en (tipo, valor); None si contiene un código no soportado o un `%` final."""
    tokens: List[Tuple[str, str]] = []

    def add(kind: str, value: str) -> None:
        if kind == _LITERAL and tokens and tokens[-1][0] == _LITERAL:
            tokens[-1] = (_LITERAL, tokens[-1][1] + value)
        else:
            tokens.append((kind, value))

    position = 0
    while position < len(fmt):
        if fmt[position] != "%":
            end = fmt.find("%", position)
            end = len(fmt) if end == -1 else end
            add(_LITERAL, fmt[position:end])
            position = end
            continue
        entry = STRFTIME_TO_POSTGRES.get(fmt[position:position + 2])
        if entry is None:
            return None
        add(*entry)
        position += 2
    return tokens


def _to_char_literal(text: str) -> str:
    """Texto fijo dentro de un patrón de `to_char`."""
    if all(char in _PLAIN_TO_CHAR_LITERAL for char in text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _sql_string(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def translate_format(fmt: str, column: str) -> Optional[str]:
    """
    Expresión PostgreSQL equivalente a `strftime(fmt, column)` de SQLite (D-12).

    Los códigos que tienen patrón de `to_char` se agrupan en una sola llamada
    (`%Y-%m` -> `to_char(c, 'YYYY-MM')`). `%W` usa la expresión explícita de la semana de SQLite y,
    si hay otros códigos, se concatena con `||` (`%Y-%W` -> `to_char(c, 'YYYY') || '-' || lpad(...)`).
    Devuelve `None` si el formato está vacío o tiene un código no soportado (por ejemplo `%f`, `%J`,
    `%s` o `%w`).
    """
    if not isinstance(fmt, str) or not isinstance(column, str):
        return None
    tokens = _tokenize(fmt)
    if not tokens:
        return None

    # Las expresiones completas (`%W`) cortan el formato en tramos de `to_char`.
    groups: List[List[Tuple[str, str]]] = [[]]
    for token in tokens:
        if token[0] == _EXPRESSION:
            groups.append([token])
            groups.append([])
        else:
            groups[-1].append(token)

    parts: List[str] = []
    for index, group in enumerate(groups):
        if group and group[0][0] == _EXPRESSION:
            parts.append(group[0][1].replace(COLUMN_PLACEHOLDER, column))
            continue
        follows_expression = index > 0
        precedes_expression = index < len(groups) - 1
        leading = trailing = ""
        group = list(group)
        # El texto fijo junto a una expresión se concatena como literal SQL, no dentro del patrón.
        if follows_expression and group and group[0][0] == _LITERAL:
            leading = group.pop(0)[1]
        if precedes_expression and group and group[-1][0] == _LITERAL:
            trailing = group.pop()[1]
        if leading:
            parts.append(_sql_string(leading))
        if group:
            pattern = "".join(
                value if kind == _TO_CHAR else _to_char_literal(value) for kind, value in group
            )
            parts.append(f"to_char({column}, {_sql_string(pattern)})")
        if trailing:
            parts.append(_sql_string(trailing))
    return " || ".join(parts)


# ---------------------------------------------------------------------------
# === StrftimeFormatResolver ===
# Responsabilidad: resolver el formato (primer argumento) de func.strftime
# ---------------------------------------------------------------------------

_NESTED_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
_SCOPES = (ast.Module,) + _NESTED_SCOPES


def _is_sqlalchemy_func_call(call: ast.Call, function: str) -> bool:
    """True para func.<function>(...) y db.func.<function>(...); igual que la detección del Skill."""
    target = call.func
    if not isinstance(target, ast.Attribute) or target.attr != function:
        return False
    receiver = target.value
    if isinstance(receiver, ast.Name):
        return receiver.id == "func"
    return isinstance(receiver, ast.Attribute) and receiver.attr == "func"


def _string_constant(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _scope_body(scope: ast.AST) -> List[ast.AST]:
    if isinstance(scope, ast.Lambda):
        return [scope.body]
    return list(getattr(scope, "body", []))


def _iter_scope(scope: ast.AST):
    """Nodos del ámbito, sin entrar en funciones, lambdas ni clases anidadas (se entregan, no se recorren)."""
    stack = _scope_body(scope)
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, _NESTED_SCOPES):
            stack.extend(ast.iter_child_nodes(node))


def _parameter_names(scope: ast.AST) -> set:
    if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        return set()
    arguments = scope.args
    names = [arg.arg for arg in arguments.posonlyargs + arguments.args + arguments.kwonlyargs]
    names.extend(extra.arg for extra in (arguments.vararg, arguments.kwarg) if extra is not None)
    return set(names)


class StrftimeFormatResolver:
    """
    Resuelve el formato de las llamadas `func.strftime(...)` de un árbol AST.

    `resolve(call)` devuelve la lista de formatos constantes (sin repetir, en el orden del código) o
    `None` si no se puede resolver, y el informe marca ese uso para revisión manual.
    """

    def __init__(self, tree: ast.AST) -> None:
        self._tree = tree
        self._parents: Dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self._parents[child] = parent

    def strftime_calls_at(self, line: int) -> List[ast.Call]:
        """Llamadas `func.strftime(...)` que empiezan en la línea indicada."""
        calls = [
            node for node in ast.walk(self._tree)
            if isinstance(node, ast.Call) and node.lineno == line
            and _is_sqlalchemy_func_call(node, "strftime")
        ]
        return sorted(calls, key=lambda node: node.col_offset)

    def resolve(self, call: ast.Call) -> Optional[List[str]]:
        if not call.args or isinstance(call.args[0], ast.Starred):
            return None
        first = call.args[0]
        constant = _string_constant(first)
        if constant is not None:
            return [constant]
        if isinstance(first, ast.Name):
            return self._resolve_name(first.id, call)
        return None

    def _scope_of(self, node: ast.AST) -> ast.AST:
        current = self._parents.get(node)
        while current is not None and not isinstance(current, _SCOPES):
            current = self._parents.get(current)
        return current if current is not None else self._tree

    def _resolve_name(self, name: str, call: ast.Call) -> Optional[List[str]]:
        """
        Constantes asignadas a `name` en la misma función que la llamada. Devuelve None si `name` es
        un parámetro, si recibe algún valor que no es una constante de texto o si no tiene asignaciones.
        """
        scope = self._scope_of(call)
        if name in _parameter_names(scope):
            return None

        nodes = list(_iter_scope(scope))
        constants: Dict[int, Tuple[int, int, str]] = {}  # id del Name asignado -> (línea, columna, valor)
        declarations = set()                              # `name: tipo` sin valor: no asigna nada
        for node in nodes:
            if isinstance(node, ast.Assign):
                value = _string_constant(node.value)
                for target in node.targets:
                    if value is not None and isinstance(target, ast.Name) and target.id == name:
                        constants[id(target)] = (node.lineno, node.col_offset, value)
            elif (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
                  and node.target.id == name):
                value = _string_constant(node.value)
                if value is not None:
                    constants[id(node.target)] = (node.lineno, node.col_offset, value)
                elif node.value is None:
                    declarations.add(id(node.target))

        for node in nodes:
            if isinstance(node, ast.Name) and node.id == name and not isinstance(node.ctx, ast.Load):
                if id(node) not in constants and id(node) not in declarations:
                    return None  # otra asignación (valor no constante, desempaquetado, bucle, ...)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
                return None

        formats: List[str] = []
        for _, _, value in sorted(constants.values()):
            if value not in formats:
                formats.append(value)
        return formats or None


# ---------------------------------------------------------------------------
# === SqlPortabilityReporter ===
# Responsabilidad: armar y escribir sql-portability-report.json
# ---------------------------------------------------------------------------

class SqlPortabilityReporter:
    """
    Arma el informe a partir de los usos que detectó `ModelAnalyzer` (campos `file`, `line`,
    `function` y `kind` de cada uso) y del código del monolito, que solo se lee.
    """

    def __init__(self, project_root: Path) -> None:
        self.project_root = Path(project_root)
        self._resolvers: Dict[str, Optional[StrftimeFormatResolver]] = {}

    def build_report(
        self,
        models_detected: int,
        patterns: Sequence[Mapping[str, Any]],
        adaptation_warnings: Sequence[Any],
    ) -> Dict[str, Any]:
        return {
            "_warning": PROFESSIONAL_REVIEW_WARNING,
            "models_detected": models_detected,
            "patterns": [self._describe(pattern) for pattern in patterns],
            "adaptation_warnings": list(adaptation_warnings),
        }

    def write_report(self, output_dir: Path, report: Mapping[str, Any]) -> Path:
        """Escribe el informe en `output_dir` (UTF-8 sin BOM, saltos de línea LF)."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / REPORT_FILENAME
        with open(report_path, "w", encoding="utf-8", newline="\n") as report_file:
            report_file.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        return report_path

    # ------------------------------------------------------------------

    def _describe(self, pattern: Mapping[str, Any]) -> Dict[str, Any]:
        entry: Dict[str, Any] = {key: pattern[key] for key in ("file", "line", "function", "kind")}
        function = pattern["function"]

        if function != "strftime":
            return self._unresolved(entry, f"función {function} sin traducción automática")
        if pattern["kind"] != "func":
            return self._unresolved(entry, "SQL crudo: el formato de strftime no se resuelve automáticamente")

        formats, reason = self._constant_formats(pattern)
        if formats is None:
            return self._unresolved(entry, reason or "formato no constante")

        items = [
            {"format": fmt, "postgres": translate_format(fmt, COLUMN_PLACEHOLDER)} for fmt in formats
        ]
        unsupported = [item["format"] for item in items if item["postgres"] is None]
        entry["resolved"] = not unsupported
        entry["formats"] = items
        if unsupported:
            entry["manual_review"] = True
            entry["manual_review_reason"] = (
                f"formato {unsupported[0]} no soportado" if len(unsupported) == 1
                else f"formatos {', '.join(unsupported)} no soportados"
            )
        return entry

    @staticmethod
    def _unresolved(entry: Dict[str, Any], reason: str) -> Dict[str, Any]:
        entry["resolved"] = False
        entry["formats"] = []
        entry["manual_review"] = True
        entry["manual_review_reason"] = reason
        return entry

    def _constant_formats(self, pattern: Mapping[str, Any]) -> Tuple[Optional[List[str]], Optional[str]]:
        """(formatos constantes de las llamadas de la línea, motivo si no se resolvieron)."""
        resolver = self._resolver_for(pattern["file"])
        if resolver is None:
            return None, "no se pudo leer el archivo para resolver el formato"
        calls = resolver.strftime_calls_at(pattern["line"])
        if not calls:
            return None, "no se localizó la llamada para resolver el formato"
        formats: List[str] = []
        for call in calls:
            resolved = resolver.resolve(call)
            if resolved is None:
                return None, "formato no constante"
            formats.extend(fmt for fmt in resolved if fmt not in formats)
        return formats, None

    def _resolver_for(self, file: str) -> Optional[StrftimeFormatResolver]:
        if file not in self._resolvers:
            path = Path(file)
            if not path.is_absolute():
                path = self.project_root / file
            try:
                source = path.read_text(encoding="utf-8", errors="replace")
                self._resolvers[file] = StrftimeFormatResolver(ast.parse(source, filename=str(path)))
            except (OSError, SyntaxError, ValueError):
                self._resolvers[file] = None
        return self._resolvers[file]
