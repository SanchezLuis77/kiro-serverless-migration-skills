"""
model_adapter.py — Skill 02: extractor y adaptador de modelos SQLAlchemy (C02.1, D-15)

Convierte los modelos Flask-SQLAlchemy del monolito (clases ``db.Model``) en copias de
SQLAlchemy puro que una función Lambda puede importar sin Flask, y describe cada tabla por
AST para los demás componentes del Skill.

  ModelSpecExtractor  Lee los archivos de modelos por AST y describe cada modelo: nombre de
                      tabla, columnas (tipo, nullable, primary_key, unique, index,
                      server_default), claves foráneas y relaciones. No importa Flask ni
                      SQLAlchemy y no ejecuta el código del monolito.
  ModelAdapter        Reescribe cada archivo de modelos con las reglas A1 a A6 y escribe el
                      paquete ``db-layer/`` (modelos, ``base.py``, ``connection.py``).

Reglas de adaptación (design.md, "Reglas de adaptación de modelos"):

  A1  ``from app.extensions import db`` pasa a ``from sqlalchemy import ...`` (solo los nombres
      que se usan) y ``from .base import Base``; los imports entre archivos de modelos
      (``from app.models.x import Y``) pasan a relativos (``from .x import Y``).
  A2  ``class X(db.Model)`` pasa a ``class X(Base)``.
  A3  ``db.Column(db.String(100), ...)`` pasa a ``Column(String(100), ...)``; lo mismo para
      ``db.relationship`` y el resto de nombres de SQLAlchemy que ``db`` exponía.
  A4  ``db.ForeignKey('clientes.id')`` pasa a ``ForeignKey('clientes.id')``.
  A5  ``server_default`` de SQLite pasa a PostgreSQL: ``datetime('now')`` y
      ``CURRENT_TIMESTAMP`` a ``func.now()``, y ``'1'``/``'0'`` en columnas Boolean a
      ``true()``/``false()``.
  A6  ``db.session``, ``db.Query`` y cualquier otro uso de ``db.`` dentro de un método se deja
      sin cambios y se lista en ``adaptation_warnings`` con archivo y línea.

Todo lo que el adaptador no puede traducir (un ``db.`` sin equivalente conocido, un import de
``flask`` o de ``app`` que no es de modelos, un ``server_default`` de SQLite sin traducción,
una clase sin ``__tablename__``, un archivo con errores de sintaxis) se deja tal cual y se lista
en ``adaptation_warnings``:
el Skill recomienda y no refactoriza la lógica de negocio (ALC-X). Los métodos y los
``default=`` del lado Python se copian sin cambios.

La transformación edita el texto fuente por posiciones del AST, de modo que los comentarios,
los docstrings y el formato del monolito se conservan.

Principios de diseño:
  - Solo biblioteca estándar de Python 3.9+ (ast, re, dataclasses, pathlib, typing).
  - No importa Flask ni SQLAlchemy y no ejecuta el código analizado (D-15).
  - Solo lee el monolito; escribe únicamente bajo el directorio de salida.
  - Salida determinista: mismo monolito, mismos archivos (sin marcas de tiempo).
"""

import ast
import copy
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

#: Nombre con el que los modelos del monolito importan Flask-SQLAlchemy.
DB_OBJECT = "db"

#: Subcarpetas que no contienen modelos.
EXCLUDED_DIRS = frozenset({"__pycache__"})

#: Paquete de modelos del monolito cuando no se puede deducir de las rutas.
DEFAULT_MODELS_PACKAGE = ("app", "models")

#: Nombres que `db` exponía y que viven en `sqlalchemy` (tipos y construcciones). `Table` y
#: `MetaData` no están: en SQLAlchemy puro exigen una `MetaData` explícita que `db` ponía sola.
SQLALCHEMY_NAMES = frozenset("""
    ARRAY BigInteger Boolean Date DateTime Double Enum Float Integer Interval JSON LargeBinary
    Numeric PickleType SmallInteger String Text Time Unicode UnicodeText Uuid
    BIGINT BINARY BLOB BOOLEAN CHAR CLOB DATE DATETIME DECIMAL DOUBLE FLOAT INT INTEGER NCHAR
    NUMERIC NVARCHAR REAL SMALLINT TEXT TIME TIMESTAMP VARBINARY VARCHAR
    Column ForeignKey ForeignKeyConstraint UniqueConstraint CheckConstraint PrimaryKeyConstraint
    Index Sequence Computed Identity FetchedValue
    text func and_ or_ not_ null true false case cast literal literal_column column desc asc
    distinct extract exists bindparam select
""".split())

#: Nombres que `db` exponía y que viven en `sqlalchemy.orm`.
SQLALCHEMY_ORM_NAMES = frozenset("""
    relationship backref validates synonym composite deferred column_property aliased
    joinedload subqueryload selectinload lazyload contains_eager load_only defer undefer
    object_session reconstructor mapped_column Mapped with_polymorphic declared_attr remote
    foreign
""".split())

#: Elementos que pueden ir como argumento de `Column(...)` sin ser su tipo.
_COLUMN_SCHEMA_ITEMS = frozenset({
    "ForeignKey", "ForeignKeyConstraint", "Sequence", "Computed", "Identity", "CheckConstraint",
    "UniqueConstraint", "PrimaryKeyConstraint", "Index", "FetchedValue", "DefaultClause",
})

#: Funciones de SQLite que quedarían en un `server_default` sin traducir.
_SQLITE_DEFAULT_FUNCTION_RE = re.compile(
    r"\b(datetime|date|time|strftime|julianday|unixepoch)\s*\(", re.IGNORECASE)

#: `server_default` de SQLite equivalentes a `now()` de PostgreSQL (texto normalizado).
_NOW_DEFAULTS = frozenset({"datetime('now')", "current_timestamp"})

_BASE_MODULE = "base"
#: Nombre con el que se escribe un archivo de modelos del monolito llamado `base.py`.
_RENAMED_BASE_MODULE = "base_models"

PACKAGE_DIR = "db-layer"
MODELS_DIR = "models"
IMPORT_LINE_LIMIT = 88


# ---------------------------------------------------------------------------
# Ayudas de AST
# ---------------------------------------------------------------------------

def _terminal_name(node: Optional[ast.AST]) -> Optional[str]:
    """Nombre final de lo que se llama o se referencia: ``db.Column(...)`` y ``Column`` dan ``Column``."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def _is_db_attribute(node: ast.AST) -> bool:
    return (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == DB_OBJECT)


def _inherits_from_model(class_node: ast.ClassDef) -> bool:
    """Misma regla que ``ModelAnalyzer._inherits_from_model``: una base ``Model`` o ``<x>.Model``."""
    for base in class_node.bases:
        if isinstance(base, ast.Attribute) and base.attr == "Model":
            return True
        if isinstance(base, ast.Name) and base.id == "Model":
            return True
    return False


class _StripDbPrefix(ast.NodeTransformer):
    """``db.X`` pasa a ``X``: la forma de las reglas A3 y A4, para describir tipos y valores."""

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        node = self.generic_visit(node)
        if _is_db_attribute(node):
            return ast.copy_location(ast.Name(id=node.attr, ctx=ast.Load()), node)
        return node


def _source_without_db(node: ast.AST) -> str:
    """Código de una expresión sin el prefijo ``db.``."""
    return ast.unparse(_StripDbPrefix().visit(copy.deepcopy(node)))


def _string_constant(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _keyword(call: ast.Call, name: str) -> Optional[ast.expr]:
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _bool_keyword(call: ast.Call, name: str) -> Optional[bool]:
    value = _keyword(call, name)
    if isinstance(value, ast.Constant) and isinstance(value.value, bool):
        return value.value
    return None


def _column_parts(call: ast.Call) -> Tuple[Optional[str], Optional[ast.expr]]:
    """Nombre explícito de la columna (si lo hay) y expresión de su tipo (si la hay) en ``Column(...)``."""
    args = list(call.args)
    name = _string_constant(args[0]) if args else None
    if name is not None:
        args.pop(0)
    type_node = _keyword(call, "type_")
    if type_node is None and args and not isinstance(args[0], ast.Starred) \
            and _terminal_name(args[0]) not in _COLUMN_SCHEMA_ITEMS:
        type_node = args[0]
    return name, type_node


def _default_table_name(class_name: str) -> str:
    """Nombre de tabla que Flask-SQLAlchemy deriva del nombre de la clase (``OrdenTrabajo`` -> ``orden_trabajo``)."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", class_name).lower()


# ---------------------------------------------------------------------------
# Descripción de los modelos
# ---------------------------------------------------------------------------

@dataclass
class ColumnSpec:
    """Una columna. ``nullable`` es el valor efectivo: sin ``nullable=`` explícito es ``not primary_key``."""
    attribute: str
    name: str
    type: Optional[str]
    nullable: bool
    primary_key: bool
    unique: bool
    index: bool
    server_default: Optional[str]
    foreign_keys: List[str]
    line: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RelationshipSpec:
    attribute: str
    target: Optional[str]
    backref: Optional[str]
    back_populates: Optional[str]
    line: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ModelSpec:
    """Un modelo ``db.Model``. ``explicit_table`` es falso si el nombre de tabla se derivó del de la clase."""
    class_name: str
    table: str
    explicit_table: bool
    abstract: bool
    columns: List[ColumnSpec]
    relationships: List[RelationshipSpec]
    file: str
    line: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedModule:
    """Un archivo de modelos leído y analizado."""
    file: str                     # ruta relativa al proyecto, con `/`
    parts: Tuple[str, ...]        # ruta del módulo dentro del paquete de modelos, sin `.py`
    source: str
    tree: ast.Module


def _read_source(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _column_spec(attribute: str, call: ast.Call, line: int) -> ColumnSpec:
    name, type_node = _column_parts(call)
    primary_key = _bool_keyword(call, "primary_key") is True
    nullable = _bool_keyword(call, "nullable")
    server_default = _keyword(call, "server_default")
    foreign_keys = [
        target for inner in ast.walk(call)
        if isinstance(inner, ast.Call) and _terminal_name(inner) == "ForeignKey" and inner.args
        for target in [_string_constant(inner.args[0])] if target is not None
    ]
    return ColumnSpec(
        attribute=attribute,
        name=name or attribute,
        type=_source_without_db(type_node) if type_node is not None else None,
        nullable=nullable if nullable is not None else not primary_key,
        primary_key=primary_key,
        unique=_bool_keyword(call, "unique") is True,
        index=_bool_keyword(call, "index") is True,
        server_default=_source_without_db(server_default) if server_default is not None else None,
        foreign_keys=foreign_keys,
        line=line,
    )


def _relationship_spec(attribute: str, call: ast.Call, line: int) -> RelationshipSpec:
    target_node = call.args[0] if call.args else _keyword(call, "argument")
    target = _string_constant(target_node)
    if target is None and target_node is not None:
        target = _source_without_db(target_node)
    backref_node = _keyword(call, "backref")
    backref = _string_constant(backref_node)
    if backref is None and isinstance(backref_node, ast.Call) and backref_node.args:
        backref = _string_constant(backref_node.args[0])
    return RelationshipSpec(
        attribute=attribute,
        target=target,
        backref=backref,
        back_populates=_string_constant(_keyword(call, "back_populates")),
        line=line,
    )


class ModelSpecExtractor:
    """
    Extrae por AST la descripción de los modelos ``db.Model`` de un directorio de modelos.

    No importa Flask ni SQLAlchemy y no ejecuta el código del monolito (D-15). Cuenta como modelo
    toda clase cuya base es ``Model`` o ``<x>.Model``, igual que ``ModelAnalyzer``.
    """

    def __init__(self, models_dir: Path, project_root: Optional[Path] = None) -> None:
        self.models_dir = Path(models_dir)
        self.project_root = Path(project_root) if project_root is not None else self.models_dir.parent.parent
        #: Archivos que no se pudieron analizar (error de sintaxis), con archivo y línea.
        self.warnings: List[Dict[str, Any]] = []

    # -- lectura -----------------------------------------------------------

    def display_path(self, path: Path) -> str:
        try:
            return path.relative_to(self.project_root).as_posix()
        except ValueError:
            # Fuera del proyecto: se nombra desde la carpeta de modelos para no escribir rutas locales.
            return f"{self.models_dir.name}/{path.relative_to(self.models_dir).as_posix()}"

    def models_package(self) -> Tuple[str, ...]:
        """Paquete Python de los modelos dentro del monolito (``app.models``), como tupla de nombres."""
        try:
            parts = self.models_dir.resolve().relative_to(self.project_root.resolve()).parts
        except ValueError:
            return DEFAULT_MODELS_PACKAGE
        return tuple(parts) or DEFAULT_MODELS_PACKAGE

    def load(self) -> List[ParsedModule]:
        """Lee y analiza los archivos de modelos (todos los ``.py`` salvo ``__init__.py``), en orden estable."""
        self.warnings = []
        if not self.models_dir.is_dir():
            return []
        candidates = []
        for path in self.models_dir.rglob("*.py"):
            relative = path.relative_to(self.models_dir)
            if path.name == "__init__.py" or EXCLUDED_DIRS & set(relative.parts):
                continue
            candidates.append((relative.as_posix(), path, relative))
        parsed: List[ParsedModule] = []
        for _, path, relative in sorted(candidates, key=lambda item: item[0]):
            source = _read_source(path)
            file = self.display_path(path)
            try:
                tree = ast.parse(source, filename=file)
            except SyntaxError as exc:
                self.warnings.append({
                    "file": file, "line": exc.lineno or 0, "rule": "syntax",
                    "message": f"El archivo tiene un error de sintaxis y no se adaptó: {exc.msg}",
                })
                continue
            parsed.append(ParsedModule(file, relative.with_suffix("").parts, source, tree))
        return parsed

    # -- extracción --------------------------------------------------------

    def extract(self) -> List[ModelSpec]:
        """Descripción de todos los modelos del directorio, por archivo y por orden de aparición."""
        return self.extract_modules(self.load())

    def extract_modules(self, modules: Iterable[ParsedModule]) -> List[ModelSpec]:
        specs: List[ModelSpec] = []
        for module in modules:
            specs.extend(self.extract_tree(module.tree, module.file))
        return specs

    @classmethod
    def extract_source(cls, source: str, file: str = "<fuente>") -> List[ModelSpec]:
        """Describe los modelos de un texto fuente (útil para pruebas y para otros componentes)."""
        return cls.extract_tree(ast.parse(source, filename=file), file)

    @staticmethod
    def extract_tree(tree: ast.AST, file: str) -> List[ModelSpec]:
        specs = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and _inherits_from_model(node):
                specs.append(ModelSpecExtractor._model_spec(node, file))
        return sorted(specs, key=lambda spec: spec.line)

    @staticmethod
    def _model_spec(node: ast.ClassDef, file: str) -> ModelSpec:
        table: Optional[str] = None
        abstract = False
        columns: List[ColumnSpec] = []
        relationships: List[RelationshipSpec] = []
        for statement in node.body:
            if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                    and isinstance(statement.targets[0], ast.Name)):
                continue
            attribute = statement.targets[0].id
            value = statement.value
            if attribute == "__tablename__":
                table = _string_constant(value)
            elif attribute == "__abstract__":
                abstract = isinstance(value, ast.Constant) and value.value is True
            elif _terminal_name(value) == "Column" and isinstance(value, ast.Call):
                columns.append(_column_spec(attribute, value, statement.lineno))
            elif _terminal_name(value) == "relationship" and isinstance(value, ast.Call):
                relationships.append(_relationship_spec(attribute, value, statement.lineno))
        return ModelSpec(
            class_name=node.name,
            table=table or _default_table_name(node.name),
            explicit_table=table is not None,
            abstract=abstract,
            columns=columns,
            relationships=relationships,
            file=file,
            line=node.lineno,
        )


# ---------------------------------------------------------------------------
# Regla A5: server_default de SQLite a PostgreSQL
# ---------------------------------------------------------------------------

def _sql_text_of_default(value: ast.AST) -> Optional[str]:
    """Texto SQL de un ``server_default``: una cadena o ``text('...')``; None si es otra cosa."""
    text = _string_constant(value)
    if text is not None:
        return text
    if isinstance(value, ast.Call) and _terminal_name(value) == "text" and value.args:
        return _string_constant(value.args[0])
    return None


def _normalize_sql(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.strip()).replace('"', "'").lower()
    while normalized.startswith("(") and normalized.endswith(")"):
        normalized = normalized[1:-1].strip()
    return normalized


def translate_sqlite_server_default(value: ast.AST, is_boolean: bool) -> Optional[Tuple[str, str]]:
    """
    Regla A5. Devuelve ``(expresión PostgreSQL, nombre de SQLAlchemy que hay que importar)`` si el
    ``server_default`` es uno de los de SQLite que se sabe traducir, y None en cualquier otro caso.

      ``text("(datetime('now'))")`` y ``text('CURRENT_TIMESTAMP')``  ->  ``func.now()``
      ``'1'`` / ``'0'`` (o ``text('1')`` / ``text('0')``) en una columna Boolean  ->  ``true()`` / ``false()``
    """
    text = _sql_text_of_default(value)
    if text is None:
        return None
    normalized = _normalize_sql(text)
    if isinstance(value, ast.Call) and normalized in _NOW_DEFAULTS:
        return "func.now()", "func"
    if is_boolean and normalized in ("1", "0"):
        name = "true" if normalized == "1" else "false"
        return f"{name}()", name
    return None


# ---------------------------------------------------------------------------
# Adaptación de un archivo de modelos
# ---------------------------------------------------------------------------

class _Edit(NamedTuple):
    """Reemplazo del intervalo de bytes ``[start, end)`` del texto fuente por ``text``."""
    start: int
    end: int
    text: str


class _Finding(NamedTuple):
    line: int
    position: int
    rule: str
    message: str


@dataclass
class AdaptedModule:
    """Una copia adaptada: ``parts`` es su ruta dentro de ``db-layer/models/`` (sin ``.py``)."""
    source_file: str
    parts: Tuple[str, ...]
    text: str
    classes: List[str] = field(default_factory=list)

    @property
    def path(self) -> str:
        return "/".join(self.parts) + ".py"


def _import_line(module: str, names: Sequence[str]) -> str:
    line = f"from {module} import {', '.join(names)}"
    if len(line) <= IMPORT_LINE_LIMIT:
        return line
    body = "".join(f"    {name},\n" for name in names)
    return f"from {module} import (\n{body})"


def _relative_package(current_package: Tuple[str, ...], target_package: Tuple[str, ...]) -> str:
    """Referencia relativa (con sus puntos) a ``target_package`` desde un archivo del paquete ``current_package``."""
    common = 0
    for here, there in zip(current_package, target_package):
        if here != there:
            break
        common += 1
    return "." * (len(current_package) - common + 1) + ".".join(target_package[common:])


def _relative_module(current_package: Tuple[str, ...], target: Tuple[str, ...]) -> str:
    """Módulo relativo para importar el módulo ``target`` (ruta completa, con su nombre) desde ``current_package``."""
    prefix = _relative_package(current_package, target[:-1])
    return prefix + target[-1] if prefix.endswith(".") else f"{prefix}.{target[-1]}"


class _ModuleAdapter(ast.NodeVisitor):
    """Reglas A1 a A6 sobre un archivo de modelos; edita el texto por posiciones del AST."""

    def __init__(self, module: ParsedModule, models_package: Tuple[str, ...],
                 module_index: Dict[Tuple[str, ...], Tuple[str, ...]],
                 class_module: Dict[str, Tuple[str, ...]]) -> None:
        self.module = module
        self.tree = module.tree
        self.package = module.parts[:-1]
        self.models_package = models_package
        self.module_index = module_index
        self.class_module = class_module
        self.data = module.source.encode("utf-8")
        self.line_starts = [0] + [i + 1 for i, byte in enumerate(self.data) if byte == 10]
        self.edits: List[_Edit] = []
        self.findings: List[_Finding] = []
        self.candidate_core: Set[str] = set()
        self.candidate_orm: Set[str] = set()
        self.merge_nodes: List[ast.ImportFrom] = []
        self.residuals: Dict[int, str] = {}
        self.function_depth = 0
        self._skip: Set[int] = set()

    # -- posiciones --------------------------------------------------------

    def _offset(self, line: int, column: int) -> int:
        return self.line_starts[line - 1] + column

    def _range(self, node: ast.AST) -> Tuple[int, int]:
        return (self._offset(node.lineno, node.col_offset),
                self._offset(node.end_lineno, node.end_col_offset))

    def _replace(self, node: ast.AST, text: str) -> None:
        start, end = self._range(node)
        self.edits.append(_Edit(start, end, text))

    def _removal_range(self, node: ast.AST) -> Tuple[int, int]:
        """Intervalo que quita una sentencia: la o las líneas enteras si no comparte línea con otra cosa."""
        start, end = self._range(node)
        line_begin = self.line_starts[node.lineno - 1]
        if self.data[line_begin:start].strip() == b"":
            newline = self.data.find(b"\n", end)
            line_end = len(self.data) if newline == -1 else newline
            if self.data[end:line_end].strip() == b"":
                return line_begin, min(line_end + 1, len(self.data))
        return start, end

    def _warn(self, node: ast.AST, rule: str, message: str) -> None:
        finding = _Finding(node.lineno, self._offset(node.lineno, node.col_offset), rule, message)
        if finding not in self.findings:
            self.findings.append(finding)

    # -- importaciones (A1) ------------------------------------------------

    @staticmethod
    def _is_db_alias(alias: ast.alias) -> bool:
        return alias.name == DB_OBJECT and alias.asname in (None, DB_OBJECT)

    def _plan_imports(self) -> None:
        for node in self.tree.body:
            if isinstance(node, ast.ImportFrom):
                self._plan_import_from(node)
            elif isinstance(node, ast.Import):
                self._plan_import(node)

    @staticmethod
    def _import_text(level: int, module: str, names: Iterable[str]) -> str:
        return f"from {'.' * level}{module} import {', '.join(names)}"

    @staticmethod
    def _alias_text(alias: ast.alias) -> str:
        return f"{alias.name} as {alias.asname}" if alias.asname else alias.name

    def _plan_import_from(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        root = module.split(".")[0]
        if any(self._is_db_alias(alias) for alias in node.names) and root != "sqlalchemy":
            others = [alias for alias in node.names if not self._is_db_alias(alias)]
            self.merge_nodes.append(node)
            if others:
                statement = self._import_text(node.level, module, [self._alias_text(a) for a in others])
                self.residuals[id(node)] = statement
                self._warn(node, "A1", f"`{statement}` no se traduce y no existe fuera del monolito: "
                                       f"la copia no se importará hasta que lo resuelvas.")
        elif (node.level == 0 and module in ("sqlalchemy", "sqlalchemy.orm")
              and all(alias.name != "*" for alias in node.names)
              and any(alias.asname is None for alias in node.names)):
            # Los nombres sin alias se reúnen en un solo import con los que el texto adaptado usa;
            # los que tienen alias (`Integer as Int`) se conservan tal cual.
            target = self.candidate_core if module == "sqlalchemy" else self.candidate_orm
            target.update(alias.name for alias in node.names if alias.asname is None)
            self.merge_nodes.append(node)
            aliased = [self._alias_text(alias) for alias in node.names if alias.asname is not None]
            if aliased:
                self.residuals[id(node)] = self._import_text(0, module, aliased)
        elif node.level == 0 and root == self.models_package[0] and \
                tuple(module.split("."))[:len(self.models_package)] == self.models_package:
            self._rewrite_model_import(node)
        elif node.level == 0 and (root == "app" or root == "flask" or root.startswith("flask_")):
            statement = self._import_text(0, module, [self._alias_text(a) for a in node.names])
            self._warn(node, "A1", f"`{statement}` depende de Flask o del paquete `app` del monolito: "
                                   f"no se traduce y la copia no se importará hasta que lo resuelvas.")

    def _plan_import(self, node: ast.Import) -> None:
        for alias in node.names:
            root = alias.name.split(".")[0]
            if root == "app" or root == "flask" or root.startswith("flask_"):
                self._warn(node, "A1", f"`import {alias.name}` depende de Flask o del paquete `app` del "
                                       f"monolito: no se traduce y la copia no se importará hasta que lo resuelvas.")

    def _from_import(self, target: Tuple[str, ...], aliases: Sequence[ast.alias]) -> str:
        names = ", ".join(self._alias_text(alias) for alias in aliases)
        return f"from {_relative_module(self.package, target)} import {names}"

    def _rewrite_model_import(self, node: ast.ImportFrom) -> None:
        """``from app.models.x import Y`` -> ``from .x import Y`` (y ``from app.models import Y`` por clase)."""
        module_parts = tuple((node.module or "").split("."))
        rest = module_parts[len(self.models_package):]
        statements: List[str] = []
        unresolved: List[ast.alias] = []
        if rest:
            target = self.module_index.get(rest)
            if target is None:
                self._warn(node, "A1", f"`from {node.module} import ...` apunta a un módulo que no es un "
                                       f"archivo de modelos: no se traduce.")
                return
            statements.append(self._from_import(target, node.names))
        else:
            for alias in node.names:
                owner = self.class_module.get(alias.name)
                if owner is not None:
                    statements.append(self._from_import(self.module_index[owner], [alias]))
                elif (alias.name,) in self.module_index:
                    out = self.module_index[(alias.name,)]
                    statements.append(
                        f"from {_relative_package(self.package, out[:-1])} import "
                        f"{out[-1]}{' as ' + alias.asname if alias.asname else ''}")
                else:
                    unresolved.append(alias)
        if unresolved:
            statement = self._import_text(0, node.module or "", [self._alias_text(a) for a in unresolved])
            statements.append(statement)
            self._warn(node, "A1", f"`{statement}`: ese nombre no es un modelo ni un archivo de modelos; "
                                   f"queda sin traducir.")
        if not statements:
            return
        indent = self.data[self.line_starts[node.lineno - 1]:self._range(node)[0]].decode("utf-8")
        self._replace(node, ("\n" + indent).join(statements))

    # -- recorrido del cuerpo (A2 a A6) ------------------------------------

    def visit(self, node: ast.AST) -> Any:
        if id(node) in self._skip:
            return None
        return super().visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.function_depth += 1
        self.generic_visit(node)
        self.function_depth -= 1

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if not self.function_depth and _inherits_from_model(node):
            spec = ModelSpecExtractor._model_spec(node, self.module.file)
            if not spec.explicit_table and not spec.abstract:
                self._warn(node, "A2", f"La clase {node.name} no define `__tablename__`: Flask-SQLAlchemy lo "
                                       f"derivaba del nombre ({spec.table!r}) y SQLAlchemy puro lo exige. "
                                       f"Agrégalo a la copia antes de usarla.")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if not _is_db_attribute(node):
            self.generic_visit(node)
            return
        attribute = node.attr
        if self.function_depth:
            self._warn(node, "A6", f"`db.{attribute}` dentro de un método: se deja sin cambios. "
                                   f"Revisa cómo obtiene la sesión la función Lambda (db-layer/connection.py).")
        elif attribute == "Model":
            self._replace(node, "Base")
        elif attribute in SQLALCHEMY_NAMES:
            self._replace(node, attribute)
            self.candidate_core.add(attribute)
        elif attribute in SQLALCHEMY_ORM_NAMES:
            self._replace(node, attribute)
            self.candidate_orm.add(attribute)
        else:
            self._warn(node, "A3", f"`db.{attribute}` no tiene un equivalente conocido en SQLAlchemy puro: "
                                   f"se deja sin cambios y la copia no lo resolverá.")

    def visit_Name(self, node: ast.Name) -> None:
        if node.id == DB_OBJECT and isinstance(node.ctx, ast.Load):
            rule = "A6" if self.function_depth else "A3"
            self._warn(node, rule, "Uso de `db` sin atributo: se deja sin cambios y la copia no lo resolverá.")

    def visit_Call(self, node: ast.Call) -> None:
        if not self.function_depth and _terminal_name(node) == "Column":
            self._translate_server_default(node)
        self.generic_visit(node)

    def _translate_server_default(self, call: ast.Call) -> None:
        value = _keyword(call, "server_default")
        if value is None:
            return
        _, type_node = _column_parts(call)
        is_boolean = _terminal_name(type_node) == "Boolean"
        translated = translate_sqlite_server_default(value, is_boolean)
        if translated is not None:
            expression, name = translated
            self._replace(value, expression)
            self.candidate_core.add(name)
            self._skip.add(id(value))
            return
        text = _sql_text_of_default(value)
        if text is not None and _SQLITE_DEFAULT_FUNCTION_RE.search(text):
            self._warn(value, "A5", f"`server_default` con una función de SQLite ({text!r}) sin traducción "
                                    f"a PostgreSQL: se deja sin cambios.")

    # -- montaje del texto -------------------------------------------------

    def _header_insertion_offset(self) -> int:
        """Inicio de la primera sentencia que no es el docstring ni un ``from __future__``."""
        for index, node in enumerate(self.tree.body):
            is_docstring = index == 0 and isinstance(node, ast.Expr) and _string_constant(node.value) is not None
            is_future = isinstance(node, ast.ImportFrom) and node.module == "__future__" and node.level == 0
            if is_docstring or is_future:
                continue
            decorators = getattr(node, "decorator_list", [])
            line = min([node.lineno] + [d.lineno for d in decorators])
            return self.line_starts[line - 1]
        return len(self.data)

    def _merge_edits(self, block: str) -> List[_Edit]:
        """Edita los imports de ``db`` y de ``sqlalchemy``: el primero lleva el bloque, el resto se quita."""
        edits: List[_Edit] = []
        for index, node in enumerate(self.merge_nodes):
            parts = [part for part in (block if index == 0 else "", self.residuals.get(id(node), "")) if part]
            if parts:
                start, end = self._range(node)
                edits.append(_Edit(start, end, "\n".join(parts)))
            else:
                edits.append(_Edit(*self._removal_range(node), ""))
        if not self.merge_nodes and block:
            position = self._header_insertion_offset()
            edits.append(_Edit(position, position, block + "\n"))
        return edits

    def _apply(self, edits: Sequence[_Edit]) -> bytes:
        result = bytearray()
        cursor = 0
        for edit in sorted(edits, key=lambda item: (item.start, item.end)):
            if edit.start < cursor:
                raise ValueError("ediciones solapadas")
            result += self.data[cursor:edit.start]
            result += edit.text.encode("utf-8")
            cursor = edit.end
        result += self.data[cursor:]
        return bytes(result)

    @staticmethod
    def _map_offset(edits: Sequence[_Edit], position: int) -> int:
        """Posición que ocupa en el texto adaptado una posición del texto original."""
        shift = 0
        for edit in sorted(edits, key=lambda item: (item.start, item.end)):
            if edit.end <= position:
                shift += len(edit.text.encode("utf-8")) - (edit.end - edit.start)
            elif edit.start < position:
                return edit.start + shift
            else:
                break
        return position + shift

    def _block(self, used: Set[str]) -> str:
        lines = []
        core = sorted(self.candidate_core & used)
        orm = sorted(self.candidate_orm & used)
        if core:
            lines.append(_import_line("sqlalchemy", core))
        if orm:
            lines.append(_import_line("sqlalchemy.orm", orm))
        if "Base" in used:
            if lines:
                lines.append("")
            lines.append(f"from {'.' * (len(self.package) + 1)}{_BASE_MODULE} import Base")
        return "\n".join(lines)

    def adapt(self, adapted_file: str) -> Tuple[str, List[Dict[str, Any]]]:
        """Devuelve el texto adaptado y los avisos (archivo y línea del original y de la copia)."""
        self._plan_imports()
        self.visit(self.tree)

        # Los nombres de SQLAlchemy que se importan son los que el texto adaptado usa de verdad.
        trial = self._apply(self.edits + self._merge_edits("pass"))
        used = {node.id for node in ast.walk(ast.parse(trial.decode("utf-8"))) if isinstance(node, ast.Name)}
        header = (f"# Copia adaptada de {self.module.file} por el Skill 02 (migrador de persistencia).\n"
                  f"# SQLAlchemy puro, sin Flask. Revisa `adaptation_warnings` en sql-portability-report.json.\n")
        edits = self.edits + self._merge_edits(self._block(used)) + [_Edit(0, 0, header)]
        adapted = self._apply(edits)
        text = adapted.decode("utf-8")
        if text and not text.endswith("\n"):
            text += "\n"
        ast.parse(text)

        warnings = []
        for finding in sorted(self.findings):
            new_position = self._map_offset(edits, finding.position)
            warnings.append({
                "file": self.module.file,
                "line": finding.line,
                "adapted_file": adapted_file,
                "adapted_line": adapted[:new_position].count(b"\n") + 1,
                "rule": finding.rule,
                "message": finding.message,
            })
        return text, warnings


# ---------------------------------------------------------------------------
# ModelAdapter
# ---------------------------------------------------------------------------

BASE_MODULE_SOURCE = '''\
"""Base declarativa de los modelos adaptados: SQLAlchemy puro, sin Flask ni Flask-SQLAlchemy."""
from sqlalchemy.orm import declarative_base

Base = declarative_base()
'''

PACKAGE_MARKER_SOURCE = '"""Subpaquete de modelos adaptados."""\n'

CONNECTION_SOURCE = '''\
"""
Conexión a Aurora PostgreSQL a través de RDS Proxy (referencia generada por el Skill 02).

La función Lambda recibe la configuración por variables de entorno; la guía de despliegue y la
plantilla de parámetros SSM indican de dónde salen sus valores:

    DB_PROXY_ENDPOINT   punto de enlace del RDS Proxy
    DB_NAME             nombre de la base de datos
    DB_SECRET_ARN       ARN del secreto de Secrets Manager con `username` y `password`
    DB_PORT             opcional; 5432 por defecto

Importar este módulo no abre conexiones ni llama a AWS. La primera llamada a `get_engine()` (o a
`get_session()`) lee el secreto con boto3 y crea el engine; las siguientes lo reutilizan, de modo
que un contenedor de Lambda reutilizado conserva su pool. Las credenciales no se escriben en el
código ni en el entorno.
"""
import json
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

_engine = None
_session_factory = None


def _read_credentials(secret_arn):
    """Usuario y contraseña del secreto de Secrets Manager (se leen en tiempo de ejecución)."""
    import boto3  # se importa aquí para poder importar este módulo sin AWS

    client = boto3.client("secretsmanager")
    secret = json.loads(client.get_secret_value(SecretId=secret_arn)["SecretString"])
    return secret["username"], secret["password"]


def get_engine():
    """Devuelve el engine de SQLAlchemy y lo crea en la primera llamada."""
    global _engine
    if _engine is None:
        username, password = _read_credentials(os.environ["DB_SECRET_ARN"])
        url = URL.create(
            "postgresql+psycopg2",
            username=username,
            password=password,
            host=os.environ["DB_PROXY_ENDPOINT"],
            port=int(os.environ.get("DB_PORT", "5432")),
            database=os.environ["DB_NAME"],
        )
        # El RDS Proxy generado exige TLS; pool_pre_ping descarta las conexiones que el proxy
        # cerró por inactividad antes de entregarlas.
        _engine = create_engine(url, pool_pre_ping=True, connect_args={"sslmode": "require"})
    return _engine


def get_session():
    """Devuelve una sesión nueva ligada al engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine())
    return _session_factory()
'''


def _write_text(path: Path, text: str) -> None:
    """Escribe UTF-8 sin BOM y con finales de línea LF en cualquier sistema."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


class ModelAdapter:
    """
    Adapta los modelos del monolito a SQLAlchemy puro y escribe el paquete ``db-layer/``.

    ``adaptation_warnings`` lista, con archivo y línea, lo que no se pudo traducir (reglas A1, A2,
    A3, A5 y A6). Cada aviso es un objeto con ``file`` y ``line`` (del monolito), ``adapted_file`` y
    ``adapted_line`` (de la copia; ausentes si el archivo no se adaptó), ``rule`` y ``message``. Un
    archivo que no se puede adaptar no detiene la generación: queda fuera del paquete y su motivo
    figura en la lista.
    """

    def __init__(self, models_dir: Path, project_root: Optional[Path] = None) -> None:
        self.extractor = ModelSpecExtractor(models_dir, project_root)
        self.specs: List[ModelSpec] = []
        self.modules: List[AdaptedModule] = []
        self.adaptation_warnings: List[Dict[str, Any]] = []
        self._adapted = False

    @staticmethod
    def _output_parts(parts: Tuple[str, ...]) -> Tuple[str, ...]:
        """Un archivo de modelos llamado ``base.py`` se escribe como ``base_models.py`` para no pisar ``base.py``."""
        if parts == (_BASE_MODULE,):
            return (_RENAMED_BASE_MODULE,)
        return parts

    def adapt(self) -> List[AdaptedModule]:
        """Adapta todos los archivos de modelos (una sola vez) y devuelve las copias."""
        if self._adapted:
            return self.modules
        self._adapted = True
        parsed = self.extractor.load()
        self.specs = self.extractor.extract_modules(parsed)
        warnings: List[Dict[str, Any]] = list(self.extractor.warnings)

        module_index = {module.parts: self._output_parts(module.parts) for module in parsed}
        parts_by_file = {module.file: module.parts for module in parsed}
        class_module = {spec.class_name: parts_by_file[spec.file] for spec in self.specs}
        models_package = self.extractor.models_package()

        for module in parsed:
            out_parts = module_index[module.parts]
            adapted_file = f"{PACKAGE_DIR}/{MODELS_DIR}/{'/'.join(out_parts)}.py"
            try:
                text, module_warnings = _ModuleAdapter(
                    module, models_package, module_index, class_module).adapt(adapted_file)
            except Exception as exc:  # un archivo que no se adapta no detiene la generación
                warnings.append({
                    "file": module.file, "line": getattr(exc, "lineno", None) or 0, "rule": "error",
                    "message": f"No se pudo adaptar el archivo ({type(exc).__name__}: {exc}); "
                               f"queda fuera de db-layer/models/.",
                })
                continue
            warnings.extend(module_warnings)
            classes = [spec.class_name for spec in self.specs if spec.file == module.file]
            self.modules.append(AdaptedModule(module.file, out_parts, text, classes))

        self.adaptation_warnings = sorted(
            warnings, key=lambda w: (w["file"], w["line"], w["rule"], w["message"]))
        return self.modules

    # -- paquete -----------------------------------------------------------

    def render_models_init(self) -> str:
        """``models/__init__.py``: importa cada módulo con modelos para registrarlo en ``Base``."""
        lines = ['"""Modelos adaptados del monolito (SQLAlchemy puro).',
                 "",
                 "Importar este paquete registra todos los modelos en `Base.metadata`.",
                 '"""',
                 f"from .{_BASE_MODULE} import Base"]
        exported: List[str] = []
        for module in sorted(self.modules, key=lambda item: item.parts):
            if module.classes:
                names = sorted(module.classes)
                lines.append(_import_line("." + ".".join(module.parts), names))
                exported.extend(names)
        names = ["Base"] + sorted(set(exported))
        lines += ["", "__all__ = ["] + [f'    "{name}",' for name in names] + ["]"]
        return "\n".join(lines) + "\n"

    def write_package(self, output_dir: Path) -> List[str]:
        """
        Escribe ``<output_dir>/db-layer/``: ``models/__init__.py``, ``models/base.py``, un módulo por
        archivo de modelos y ``connection.py``. Devuelve las rutas escritas, relativas a ``output_dir``.
        """
        self.adapt()
        output_dir = Path(output_dir)
        package = output_dir / PACKAGE_DIR
        models = package / MODELS_DIR
        files: Dict[str, str] = {
            f"{PACKAGE_DIR}/{MODELS_DIR}/__init__.py": self.render_models_init(),
            f"{PACKAGE_DIR}/{MODELS_DIR}/{_BASE_MODULE}.py": BASE_MODULE_SOURCE,
            f"{PACKAGE_DIR}/connection.py": CONNECTION_SOURCE,
        }
        for module in self.modules:
            files[f"{PACKAGE_DIR}/{MODELS_DIR}/{module.path}"] = module.text
            for depth in range(1, len(module.parts)):
                marker = f"{PACKAGE_DIR}/{MODELS_DIR}/{'/'.join(module.parts[:depth])}/__init__.py"
                files.setdefault(marker, PACKAGE_MARKER_SOURCE)
        for relative in sorted(files):
            _write_text(output_dir / relative, files[relative])
        return sorted(files)
