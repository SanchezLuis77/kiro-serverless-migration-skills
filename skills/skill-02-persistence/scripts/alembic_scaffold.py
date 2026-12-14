"""
alembic_scaffold.py — Skill 02: entorno Alembic generado de forma estática (C02.3, D-15)

Escribe en ``<salida>/alembic/`` un entorno de Alembic listo para que el desarrollador cree y revierta el
esquema de los modelos en Aurora PostgreSQL, a partir de la descripción de modelos que extrae
``ModelSpecExtractor`` (C02.1):

  alembic/alembic.ini              ``script_location = %(here)s``: funciona con ``alembic -c <ruta>/alembic.ini``.
  alembic/env.py                   Lee la URL de la variable de entorno ``DATABASE_URL`` solo cuando se conecta.
                                   En modo ``--sql`` usa ``postgresql://`` y no se conecta ni lee ``DATABASE_URL``.
  alembic/script.py.mako           Plantilla de las revisiones que el desarrollador cree después.
  alembic/versions/0001_initial.py Revisión inicial ``0001_initial``: un ``op.create_table`` por modelo y, en
                                   ``downgrade()``, los ``op.drop_table`` en el orden inverso.

La revisión inicial se genera sin ``autogenerate`` y sin importar los modelos, SQLAlchemy ni Alembic (D-15):
solo se usa el AST que ya extrajo ``ModelSpecExtractor``. Alembic lo ejecutan las pruebas y el desarrollador
final, nunca este generador (R7.4).

Qué contiene cada tabla de la revisión (los mismos tipos que los modelos adaptados):

  - columnas con su tipo de SQLAlchemy (``Integer``, ``String(n)``, ``Text``, ``Boolean``, ``DateTime``,
    ``Float``, ``Numeric(p, s)``...) y ``nullable``;
  - el ``server_default`` traducido con la regla A5 del adaptador: ``now()``, ``true`` y ``false``. Los
    ``default=`` del lado Python no viven en el esquema;
  - clave primaria, claves foráneas y restricciones únicas con nombres estables (los que PostgreSQL asigna por
    defecto: ``<tabla>_pkey``, ``<tabla>_<columna>_fkey`` y ``<tabla>_<columna>_key``);
  - un índice por ``index=True`` (``ix_<tabla>_<columna>``, único si la columna también es ``unique=True``,
    como en SQLAlchemy).

Orden de las tablas: orden topológico por claves foráneas (la tabla referenciada se crea antes que quien la
referencia), determinista: entre las tablas listas para crearse gana la de menor nombre, de modo que el
orden de los archivos de modelos no cambia el resultado. Una tabla que se referencia a sí misma NO es un
ciclo: PostgreSQL acepta esa clave foránea dentro de su propio ``CREATE TABLE``, así que se ignora para el
orden y se emite dentro de ``op.create_table``. Un ciclo entre dos o más tablas detiene la generación con
``ForeignKeyCycleError`` (el generador termina con el código 3) y se detecta antes de escribir ningún
archivo.

No cubierto, porque el extractor tampoco lo describe: ``__table_args__`` (restricciones o índices
compuestos), columnas heredadas de clases mixin, y las opciones de ``ForeignKey`` (``ondelete``,
``onupdate``). Quien tenga esas construcciones debe revisar la revisión generada.

Principios de diseño:
  - Solo biblioteca estándar de Python 3.9+ (ast, hashlib, heapq, textwrap, pathlib, typing).
  - Sin red ni base de datos: solo escribe archivos bajo el directorio de salida.
  - Salida determinista: mismas tablas, mismos archivos (sin marcas de tiempo).
  - Archivos escritos en UTF-8 sin BOM y con finales de línea LF.
"""

import ast
import hashlib
import heapq
import sys
import textwrap
from collections import deque
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

# Módulo hermano del propio Skill: se importa desde la carpeta de este script para que funcione copiado
# solo a .kiro/skills/skill-02-persistence/.
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
from model_adapter import (  # noqa: E402
    SQLALCHEMY_NAMES, ColumnSpec, ModelSpec, translate_sqlite_server_default)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

ALEMBIC_DIR = "alembic"
INITIAL_REVISION_ID = "0001_initial"
INITIAL_REVISION_FILE = f"{ALEMBIC_DIR}/versions/{INITIAL_REVISION_ID}.py"

#: PostgreSQL trunca los identificadores a 63 bytes y SQLAlchemy rechaza los nombres explícitos más largos.
MAX_IDENTIFIER_BYTES = 63

#: Prefijos con los que un modelo puede escribir los nombres de SQLAlchemy (`sa.Integer`, `sqlalchemy.Integer`).
_SQLALCHEMY_ALIASES = frozenset({"sa", "sqlalchemy"})

#: Traducción A5 en la revisión: el nombre de SQLAlchemy que devuelve `translate_sqlite_server_default`
#: indica la expresión de PostgreSQL.
_POSTGRES_SERVER_DEFAULTS = {
    "func": "sa.text('now()')",
    "true": "sa.text('true')",
    "false": "sa.text('false')",
}

#: Profundidad máxima al deducir el tipo de una columna sin tipo a partir de la columna que referencia.
_MAX_FOREIGN_KEY_TYPE_DEPTH = 8

_COMMENT_WIDTH = 100


# ---------------------------------------------------------------------------
# Errores
# ---------------------------------------------------------------------------

class ForeignKeyCycleError(Exception):
    """
    Las claves foráneas forman un ciclo entre dos o más tablas: no existe un orden de creación válido.

    ``cycles`` lista, por cada ciclo, las tablas que lo forman (ordenadas por nombre); ``paths`` un recorrido
    concreto de cada ciclo (``a -> b -> a``). El mensaje nombra todas las tablas.
    """

    def __init__(self, cycles: Sequence[Sequence[str]], paths: Sequence[Sequence[str]]) -> None:
        self.cycles: List[List[str]] = [list(cycle) for cycle in cycles]
        self.paths: List[List[str]] = [list(path) for path in paths]
        detail = "; ".join(
            f"{', '.join(cycle)} ({' -> '.join(path)})" for cycle, path in zip(self.cycles, self.paths))
        super().__init__(
            f"las claves foráneas forman un ciclo entre las tablas: {detail}. No existe un orden que cree "
            f"las tablas respetando las claves foráneas. Rompe el ciclo en los modelos (por ejemplo, con "
            f"una clave foránea que se agregue en una migración posterior) y vuelve a generar.")


# ---------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------

def _write_text(path: Path, text: str) -> None:
    """Escribe UTF-8 sin BOM y con finales de línea LF en cualquier sistema."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _bare_table(table: str) -> str:
    """Nombre de tabla sin el esquema (``public.clientes`` da ``clientes``)."""
    return table.rpartition(".")[2]


def _split_target(target: str) -> Tuple[str, str]:
    """``'clientes.id'`` -> ``('clientes', 'id')``; con esquema, ``'public.clientes.id'`` -> ``('clientes', 'id')``."""
    table, separator, column = target.rpartition(".")
    if not separator:
        return _bare_table(target), ""
    return _bare_table(table), column


def _identifier(name: str) -> str:
    """El nombre tal cual si cabe en PostgreSQL; si no, un prefijo más una huella estable de 8 caracteres."""
    encoded = name.encode("utf-8")
    if len(encoded) <= MAX_IDENTIFIER_BYTES:
        return name
    digest = hashlib.sha1(encoded).hexdigest()[:8]
    prefix = encoded[:MAX_IDENTIFIER_BYTES - len(digest) - 1].decode("utf-8", errors="ignore")
    return f"{prefix}_{digest}"


def _terminal_name(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


class _QualifySqlalchemy(ast.NodeTransformer):
    """Escribe ``Integer`` como ``sa.Integer`` y reúne los nombres que no son de SQLAlchemy."""

    def __init__(self) -> None:
        self.unknown: Set[str] = set()

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        if isinstance(node.value, ast.Name) and node.value.id in _SQLALCHEMY_ALIASES:
            if node.attr in SQLALCHEMY_NAMES:
                return ast.copy_location(self._qualified(node.attr, node.ctx), node)
            self.unknown.add(f"{node.value.id}.{node.attr}")
            return node
        return self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id in SQLALCHEMY_NAMES:
            return ast.copy_location(self._qualified(node.id, node.ctx), node)
        self.unknown.add(node.id)
        return node

    @staticmethod
    def _qualified(name: str, ctx: ast.expr_context) -> ast.Attribute:
        return ast.Attribute(value=ast.Name(id="sa", ctx=ast.Load()), attr=name, ctx=ctx)


def _qualified_expression(source: str, instantiate: bool = False) -> Tuple[str, Set[str]]:
    """
    Código de ``source`` con los nombres de SQLAlchemy calificados con ``sa.`` y los nombres desconocidos.
    Con ``instantiate``, un tipo sin paréntesis (``Integer``) pasa a ``sa.Integer()``.
    """
    qualifier = _QualifySqlalchemy()
    node = qualifier.visit(ast.parse(source, mode="eval").body)
    if instantiate and not isinstance(node, ast.Call):
        node = ast.Call(func=node, args=[], keywords=[])
    ast.fix_missing_locations(node)
    return ast.unparse(node), qualifier.unknown


def _is_boolean(type_source: Optional[str]) -> bool:
    return type_source is not None and _terminal_name(ast.parse(type_source, mode="eval").body) == "Boolean"


# ---------------------------------------------------------------------------
# Archivos fijos del entorno
# ---------------------------------------------------------------------------

# El .ini y la plantilla .mako son solo ASCII: Alembic los lee con la codificación local del equipo (en
# Windows, cp1252) y una letra mayúscula con tilde en UTF-8 podría no decodificarse.
ALEMBIC_INI = '''\
# Entorno de Alembic generado por el Skill 02 (migrador de persistencia).
# La URL de la base de datos va en la variable de entorno DATABASE_URL, nunca en este archivo.
# Uso: alembic -c alembic/alembic.ini upgrade head
[alembic]
script_location = %(here)s

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARNING
handlers = console
qualname =

[logger_sqlalchemy]
level = WARNING
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
'''

ENV_PY = '''\
"""Entorno de Alembic generado por el Skill 02 (migrador de persistencia).

Lee la URL de la base de datos de la variable de entorno DATABASE_URL, solo cuando Alembic se conecta;
la URL no se escribe en ningún archivo. En modo `--sql` no se conecta ni lee DATABASE_URL: imprime el
SQL para PostgreSQL.

La revisión inicial (`versions/0001_initial.py`) es estática y no depende de los modelos, por eso
`target_metadata` es None. Para que `alembic revision --autogenerate` compare cambios futuros, asigna
aquí la metadata de los modelos adaptados (`Base.metadata` del paquete `models` de `db-layer/`).
"""
import os
from logging.config import fileConfig

from alembic import context
from alembic.util import CommandError
from sqlalchemy import create_engine, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = None

#: Dialecto del modo `--sql`: solo elige el SQL de PostgreSQL, no abre ninguna conexión.
OFFLINE_URL = "postgresql://"


def run_migrations_offline() -> None:
    """Modo `--sql`: emite el SQL sin conectarse y sin leer DATABASE_URL."""
    context.configure(
        url=OFFLINE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Modo en línea: se conecta a la base que indica DATABASE_URL y aplica las revisiones."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise CommandError(
            "DATABASE_URL no está definida. Define la variable de entorno con la URL de la base de "
            "datos (postgresql://usuario:clave@host:5432/base) desde un equipo con acceso a la VPC.")
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
'''

SCRIPT_PY_MAKO = '''\
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

# Identificadores de revision que usa Alembic.
revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade():
    ${upgrades if upgrades else "pass"}


def downgrade():
    ${downgrades if downgrades else "pass"}
'''

REVISION_HEADER = '''\
"""Esquema inicial: tablas de los modelos del monolito

Revision ID: {revision_id}
Revises:

Generado por el Skill 02 (migrador de persistencia) de forma estática a partir de los modelos del
monolito: no usa `autogenerate` ni importa los modelos. `upgrade` crea las tablas en un orden que
respeta las claves foráneas y `downgrade` las elimina en el orden inverso (los índices se eliminan
con su tabla). Los valores `default=` de Python viven en el modelo y no en el esquema; los
`server_default` se tradujeron a PostgreSQL. Revisa la revisión antes de aplicarla a una base real.
"""
from alembic import op
import sqlalchemy as sa

# Identificadores de revisión que usa Alembic.
revision = {revision_id!r}
down_revision = None
branch_labels = None
depends_on = None
'''


# ---------------------------------------------------------------------------
# AlembicScaffolder
# ---------------------------------------------------------------------------

class AlembicScaffolder:
    """
    Genera el entorno de Alembic de los modelos que describe ``ModelSpecExtractor``.

    ``warnings`` lista, con la misma forma que ``ModelAdapter.adaptation_warnings`` (``file``, ``line``,
    ``rule`` y ``message``), lo que la revisión no puede garantizar: M1 un tipo de columna sin equivalente
    conocido de SQLAlchemy, M2 una clave foránea hacia una tabla que no es un modelo, M3 una tabla repetida.
    Ninguna detiene la generación. Un ciclo de claves foráneas sí: lanza ``ForeignKeyCycleError``.
    """

    def __init__(self, specs: Iterable[ModelSpec]) -> None:
        self._model_warnings: List[Dict[str, Any]] = []
        self._render_warnings: List[Dict[str, Any]] = []
        self.models: List[ModelSpec] = self._unique_models(specs)
        self._by_table: Dict[str, ModelSpec] = {model.table: model for model in self.models}
        self._columns: Dict[Tuple[str, str], ColumnSpec] = {
            (model.table, column.name): column for model in self.models for column in model.columns}

    # -- descripción de las tablas -----------------------------------------

    @property
    def warnings(self) -> List[Dict[str, Any]]:
        return sorted(self._model_warnings + self._render_warnings,
                      key=lambda w: (w["file"], w["line"], w["rule"], w["message"]))

    def _warn(self, bucket: List[Dict[str, Any]], model: ModelSpec, line: int, rule: str, message: str) -> None:
        warning = {"file": model.file, "line": line, "rule": rule, "message": message}
        if warning not in bucket:
            bucket.append(warning)

    def _unique_models(self, specs: Iterable[ModelSpec]) -> List[ModelSpec]:
        """Los modelos con tabla (sin los abstractos), la primera aparición de cada tabla."""
        models: Dict[str, ModelSpec] = {}
        for spec in specs:
            if spec.abstract:
                continue
            if spec.table in models:
                first = models[spec.table]
                self._warn(self._model_warnings, spec, spec.line, "M3",
                           f"La tabla {spec.table!r} ya la define {first.class_name} ({first.file}:{first.line}); "
                           f"la revisión inicial la crea una sola vez.")
                continue
            models[spec.table] = spec
        return list(models.values())

    def dependencies(self) -> Dict[str, Set[str]]:
        """
        Tabla -> tablas (modelos) que referencia por clave foránea. Las autorreferencias no cuentan (no
        condicionan el orden) y las claves hacia una tabla que no es un modelo tampoco (esa tabla no se crea).
        """
        result: Dict[str, Set[str]] = {table: set() for table in self._by_table}
        for model in self.models:
            for column in model.columns:
                for target in column.foreign_keys:
                    referenced, _ = _split_target(target)
                    if referenced != model.table and referenced in self._by_table:
                        result[model.table].add(referenced)
        return result

    def ordered_models(self) -> List[ModelSpec]:
        """
        Los modelos en el orden de creación: topológico por claves foráneas y, entre las tablas listas para
        crearse, la de menor nombre primero. Lanza ``ForeignKeyCycleError`` si hay un ciclo entre tablas.
        """
        dependencies = self.dependencies()
        pending = {table: len(parents) for table, parents in dependencies.items()}
        children: Dict[str, List[str]] = {table: [] for table in dependencies}
        for table, parents in dependencies.items():
            for parent in parents:
                children[parent].append(table)
        ready = [table for table, count in pending.items() if count == 0]
        heapq.heapify(ready)
        order: List[str] = []
        while ready:
            table = heapq.heappop(ready)
            order.append(table)
            for child in children[table]:
                pending[child] -= 1
                if pending[child] == 0:
                    heapq.heappush(ready, child)
        if len(order) != len(dependencies):
            self._raise_cycle(dependencies, set(dependencies) - set(order))
        return [self._by_table[table] for table in order]

    @staticmethod
    def _raise_cycle(dependencies: Dict[str, Set[str]], remaining: Set[str]) -> None:
        """
        Entre las tablas que no se pudieron ordenar están las de un ciclo y las que dependen de él: solo se
        nombran las que de verdad forman un ciclo (las que se alcanzan a sí mismas), agrupadas por ciclo.
        """
        graph = {table: sorted(parent for parent in dependencies[table] if parent in remaining)
                 for table in sorted(remaining)}
        reach: Dict[str, Set[str]] = {}
        for start in graph:
            seen: Set[str] = set()
            stack = list(graph[start])
            while stack:
                node = stack.pop()
                if node not in seen:
                    seen.add(node)
                    stack.extend(graph[node])
            reach[start] = seen
        cyclic = [table for table in graph if table in reach[table]]
        cycles: List[List[str]] = []
        assigned: Set[str] = set()
        for table in cyclic:
            if table in assigned:
                continue
            component = sorted({table} | {other for other in cyclic if other in reach[table] and table in reach[other]})
            assigned.update(component)
            cycles.append(component)
        paths = [AlembicScaffolder._cycle_path(graph, component) for component in cycles]
        raise ForeignKeyCycleError(cycles, paths)

    @staticmethod
    def _cycle_path(graph: Dict[str, List[str]], component: List[str]) -> List[str]:
        """Recorrido más corto que sale de la primera tabla del ciclo y vuelve a ella."""
        start = component[0]
        inside = set(component)
        queue = deque([(start, [start])])
        seen: Set[str] = set()
        while queue:
            node, path = queue.popleft()
            for following in graph[node]:
                if following not in inside:
                    continue
                if following == start:
                    return path + [start]
                if following not in seen:
                    seen.add(following)
                    queue.append((following, path + [following]))
        return component + [start]

    # -- la revisión inicial ------------------------------------------------

    def _type_source(self, column: ColumnSpec, depth: int = 0) -> Optional[str]:
        """El tipo de la columna; sin tipo, el de la columna que referencia (como SQLAlchemy)."""
        if column.type is not None:
            return column.type
        if depth >= _MAX_FOREIGN_KEY_TYPE_DEPTH or not column.foreign_keys:
            return None
        table, name = _split_target(column.foreign_keys[0])
        target = self._columns.get((table, name))
        return self._type_source(target, depth + 1) if target is not None else None

    def _render_type(self, model: ModelSpec, column: ColumnSpec) -> str:
        source = self._type_source(column)
        if source is None:
            self._warn(self._render_warnings, model, column.line, "M1",
                       f"La columna {model.table}.{column.name} no declara su tipo y no se pudo deducir de "
                       f"la clave foránea: la revisión usa `sa.NullType()` y `upgrade` fallará hasta que "
                       f"le pongas un tipo.")
            return "sa.NullType()"
        expression, unknown = _qualified_expression(source, instantiate=True)
        if unknown:
            self._warn(self._render_warnings, model, column.line, "M1",
                       f"El tipo de {model.table}.{column.name} usa {', '.join(sorted(unknown))}, que no es "
                       f"un tipo conocido de SQLAlchemy: se copió tal cual y la revisión no lo resolverá.")
        return expression

    def _render_server_default(self, column: ColumnSpec) -> Optional[str]:
        """``server_default`` de la columna para PostgreSQL (regla A5) o tal cual si no es de SQLite."""
        if column.server_default is None:
            return None
        node = ast.parse(column.server_default, mode="eval").body
        translated = translate_sqlite_server_default(node, _is_boolean(self._type_source(column)))
        if translated is not None:
            return _POSTGRES_SERVER_DEFAULTS[translated[1]]
        return _qualified_expression(column.server_default)[0]

    def _render_column(self, model: ModelSpec, column: ColumnSpec) -> str:
        arguments = [repr(column.name), self._render_type(model, column), f"nullable={column.nullable}"]
        server_default = self._render_server_default(column)
        if server_default is not None:
            arguments.append(f"server_default={server_default}")
        return f"sa.Column({', '.join(arguments)})"

    def _constraints(self, model: ModelSpec) -> List[str]:
        """Clave primaria, claves foráneas y restricciones únicas, con nombres estables."""
        lines: List[str] = []
        used: Set[str] = set()

        def unique_name(name: str) -> str:
            candidate, number = _identifier(name), 1
            while candidate in used:
                number += 1
                candidate = _identifier(f"{name}_{number}")
            used.add(candidate)
            return candidate

        primary_key = [column.name for column in model.columns if column.primary_key]
        if primary_key:
            columns = ", ".join(repr(name) for name in primary_key)
            lines.append(f"sa.PrimaryKeyConstraint({columns}, name={unique_name(model.table + '_pkey')!r})")
        for column in model.columns:
            for target in column.foreign_keys:
                referenced, _ = _split_target(target)
                if referenced not in self._by_table:
                    self._warn(self._render_warnings, model, column.line, "M2",
                               f"{model.table}.{column.name} referencia a {target!r}, y {referenced!r} no es "
                               f"un modelo: esa tabla no la crea la revisión y `upgrade` fallará si no existe.")
                name = unique_name(f"{model.table}_{column.name}_fkey")
                lines.append(f"sa.ForeignKeyConstraint([{column.name!r}], [{target!r}], name={name!r})")
        for column in model.columns:
            if column.unique and not column.index:
                name = unique_name(f"{model.table}_{column.name}_key")
                lines.append(f"sa.UniqueConstraint({column.name!r}, name={name!r})")
        return lines

    def _render_create_table(self, model: ModelSpec) -> List[str]:
        body = [repr(model.table)]
        body += [self._render_column(model, column) for column in model.columns]
        body += self._constraints(model)
        lines = ["    op.create_table("] + [f"        {item}," for item in body] + ["    )"]
        for column in model.columns:
            if column.index:
                name = _identifier(f"ix_{model.table}_{column.name}")
                unique = ", unique=True" if column.unique else ""
                lines.append(f"    op.create_index({name!r}, {model.table!r}, [{column.name!r}]{unique})")
        return lines

    def render_initial_revision(self) -> str:
        """
        Texto de ``versions/0001_initial.py``: ``upgrade()`` con un ``op.create_table`` por modelo en el orden
        topológico y ``downgrade()`` con los ``op.drop_table`` en el orden inverso. Lanza
        ``ForeignKeyCycleError`` ante un ciclo, antes de producir ningún texto.
        """
        ordered = self.ordered_models()
        self._render_warnings = []
        lines = [REVISION_HEADER.format(revision_id=INITIAL_REVISION_ID), "", "def upgrade():"]
        if not ordered:
            lines.append("    pass")
        else:
            order = ", ".join(model.table for model in ordered)
            lines += [f"    # {part}" for part in textwrap.wrap(
                f"Orden de creación (tabla referenciada antes que quien la referencia): {order}.",
                width=_COMMENT_WIDTH, break_long_words=False, break_on_hyphens=False)]
            for model in ordered:
                lines += self._render_create_table(model)
        lines += ["", "", "def downgrade():"]
        if not ordered:
            lines.append("    pass")
        else:
            lines.append("    # Orden inverso al de `upgrade`; los índices se eliminan con su tabla.")
            lines += [f"    op.drop_table({model.table!r})" for model in reversed(ordered)]
        return "\n".join(lines) + "\n"

    # -- archivos ------------------------------------------------------------

    def render(self) -> Dict[str, str]:
        """
        Los cuatro archivos del entorno (ruta relativa al directorio de salida -> texto). La revisión inicial
        se renderiza primero: un ciclo de claves foráneas lanza ``ForeignKeyCycleError`` antes de que se
        escriba nada.
        """
        revision = self.render_initial_revision()
        return {
            f"{ALEMBIC_DIR}/alembic.ini": ALEMBIC_INI,
            f"{ALEMBIC_DIR}/env.py": ENV_PY,
            f"{ALEMBIC_DIR}/script.py.mako": SCRIPT_PY_MAKO,
            INITIAL_REVISION_FILE: revision,
        }

    def write(self, output_dir: Path, files: Optional[Dict[str, str]] = None) -> List[str]:
        """
        Escribe el entorno bajo ``output_dir`` (UTF-8 sin BOM, LF) y devuelve las rutas escritas, relativas a
        ``output_dir``. ``files`` es el resultado de ``render()`` si ya se calculó. No se conecta a ninguna
        base de datos ni ejecuta Alembic.
        """
        files = files if files is not None else self.render()
        output_dir = Path(output_dir)
        for relative in sorted(files):
            _write_text(output_dir / relative, files[relative])
        return sorted(files)
