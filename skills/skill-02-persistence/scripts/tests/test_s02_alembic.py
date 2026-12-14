"""
test_s02_alembic.py: entorno Alembic que genera el Skill 02 (C02.3, D-15; R7.1 a R7.4, Property 14).

Se prueba contra el DISEÑO (design.md, "Skill 02"), no contra el código actual:

  - `<salida>/alembic/alembic.ini`, `env.py`, `script.py.mako` y `versions/0001_initial.py`.
  - Alembic se ejecuta por subproceso sobre la carpeta generada, en modo `--sql` (sin base de
    datos) y sin `DATABASE_URL` en el entorno:
        python -I -m alembic -c <salida>/alembic/alembic.ini upgrade head --sql
        python -I -m alembic -c <salida>/alembic/alembic.ini downgrade head:base --sql
    El modo `--sql` no admite `downgrade -1` (Alembic exige el rango `<desde>:<hasta>`); `-1` es
    la forma en línea que documenta la guía (R7.5).
  - Código de salida 3 del generador cuando las claves foráneas forman un ciclo, con un mensaje en
    stderr que nombra las tablas.

El SQL que emite Alembic se analiza con `parse_sql`. Un comprobador que nunca marcara nada haría
pasar en vacío las pruebas de orden, por eso hay controles (`test_control_*`) que le dan un orden
equivocado y exigen que lo marque; esos controles no dependen del Skill y pasan desde el principio.

Pruebas de Property 14 (parte `--sql`): `max_examples=15`. Cada ejemplo ejecuta el generador y dos
veces Alembic en subprocesos (2 a 3 s); 15 ejemplos acotan la prueba a menos de un minuto y bastan
para cubrir grafos de 2 a 6 tablas con distintos órdenes de escritura en disco. La parte contra
PostgreSQL_Prueba (`upgrade`, `downgrade`, `upgrade`) vive en `test_s02_postgres.py`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_alembic.py -q
"""
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SCRIPTS_DIR.parent.parent.parent
GENERATOR = SCRIPTS_DIR / "generate_persistence.py"
REFERENCE_MONOLITH = REPO_ROOT / "monolith"
REFERENCE_MANIFEST = REFERENCE_MONOLITH / "migration-manifest.json"

#: Archivos del entorno Alembic según design.md ("Contrato" del Skill 02).
ENVIRONMENT_FILES = (
    "alembic/alembic.ini",
    "alembic/env.py",
    "alembic/script.py.mako",
    "alembic/versions/0001_initial.py",
)

#: Variables que el generador y Alembic no deben necesitar (R7.4) ni heredar del equipo.
_ENV_REMOVED = ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH", "DATABASE_URL", "POSTGRES_TEST_URL")

EXIT_FOREIGN_KEY_CYCLE = 3
SUBPROCESS_TIMEOUT = 180


# ---------------------------------------------------------------------------
# Ejecución del generador y de Alembic
# ---------------------------------------------------------------------------

def clean_env(extra: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """Entorno del subproceso: el actual sin `DATABASE_URL`, sin variables de codificación y sin PYTHONPATH."""
    env = {key: value for key, value in os.environ.items() if key not in _ENV_REMOVED}
    env.update(extra or {})
    return env


def files_under(root: Path) -> List[str]:
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def run_generator(monolith: Path, out: Path, *, cwd: Path, launcher: Optional[Path] = None,
                  extra_env: Optional[Mapping[str, str]] = None) -> subprocess.CompletedProcess:
    """Ejecuta `generate_persistence.py` con el manifiesto versionado, sin `DATABASE_URL`."""
    argv = [sys.executable]
    if launcher is not None:
        argv.append(str(launcher))
    argv += [str(GENERATOR), "--manifest", str(REFERENCE_MANIFEST), "--monolith", str(monolith),
             "--output", str(out)]
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=str(cwd), env=clean_env(extra_env), timeout=SUBPROCESS_TIMEOUT)


@dataclass
class Generation:
    """Una ejecución del generador y lo que se puede hacer con su salida."""
    out: Path
    work: Path
    proc: subprocess.CompletedProcess

    def require_success(self) -> "Generation":
        assert self.proc.returncode == 0, (
            f"el generador terminó con código {self.proc.returncode}\n"
            f"stdout: ...{self.proc.stdout[-600:]}\nstderr: ...{self.proc.stderr[-600:]}")
        return self

    def require_environment(self) -> "Generation":
        missing = [name for name in ENVIRONMENT_FILES if not (self.out / name).is_file()]
        assert not missing, (
            f"el generador no creó el entorno Alembic de R7.1: faltan {missing}; "
            f"archivos creados: {files_under(self.out)}")
        return self

    @property
    def alembic_ini(self) -> Path:
        return self.out / "alembic" / "alembic.ini"

    def alembic_sql(self, *args: str) -> str:
        """SQL que Alembic emite en modo `--sql` (sin base de datos y sin `DATABASE_URL`)."""
        self.require_success().require_environment()
        # `-I` aísla el intérprete: la carpeta generada `alembic/` no puede tapar a la biblioteca.
        argv = [sys.executable, "-I", "-m", "alembic", "-c", str(self.alembic_ini), *args, "--sql"]
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              cwd=str(self.out), env=clean_env(), timeout=SUBPROCESS_TIMEOUT)
        assert proc.returncode == 0, (
            f"`alembic {' '.join(args)} --sql` terminó con código {proc.returncode}\n"
            f"stdout: ...{proc.stdout[-600:]}\nstderr: ...{proc.stderr[-1200:]}")
        return proc.stdout

    @cached_property
    def upgrade_sql(self) -> str:
        return self.alembic_sql("upgrade", "head")

    @cached_property
    def downgrade_sql(self) -> str:
        return self.alembic_sql("downgrade", "head:base")

    @cached_property
    def upgrade(self) -> "ParsedSql":
        return parse_sql(self.upgrade_sql)

    @cached_property
    def downgrade(self) -> "ParsedSql":
        return parse_sql(self.downgrade_sql)


# ---------------------------------------------------------------------------
# Monolitos sintéticos
# ---------------------------------------------------------------------------

def class_name(table: str) -> str:
    return "".join(part.capitalize() for part in table.split("_"))


def model_source(table: str, parents: Sequence[str]) -> str:
    """Modelo Flask-SQLAlchemy con una clave foránea `<padre>_id` por cada tabla padre."""
    lines = [
        "from app.extensions import db",
        "",
        "",
        f"class {class_name(table)}(db.Model):",
        f"    __tablename__ = '{table}'",
        "",
        "    id = db.Column(db.Integer, primary_key=True)",
        "    nombre = db.Column(db.String(50), nullable=False)",
    ]
    lines += [f"    {parent}_id = db.Column(db.Integer, db.ForeignKey('{parent}.id'), nullable=False)"
              for parent in parents]
    return "\n".join(lines) + "\n"


def write_monolith(root: Path, dependencies: Mapping[str, Sequence[str]],
                   write_order: Optional[Sequence[str]] = None) -> Path:
    """
    Escribe `app/models/m<posición>_<tabla>.py`, un archivo por modelo. El generador recorre los
    archivos en orden alfabético, así que `write_order` fija el orden en que descubre los modelos
    (distinto del orden topológico, para que el generador tenga que ordenar).
    """
    order = list(write_order) if write_order is not None else list(dependencies)
    models = root / "app" / "models"
    models.mkdir(parents=True, exist_ok=True)
    (root / "app" / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (root / "app" / "extensions.py").write_text(
        "from flask_sqlalchemy import SQLAlchemy\n\ndb = SQLAlchemy()\n", encoding="utf-8", newline="\n")
    (models / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    for position, table in enumerate(order):
        (models / f"m{position:02d}_{table}.py").write_text(
            model_source(table, dependencies[table]), encoding="utf-8", newline="\n")
    return root


def _call_name(call: ast.Call) -> Optional[str]:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def read_model_foreign_keys(models_dir: Path) -> Tuple[List[str], List[Tuple[str, str, str, str]]]:
    """
    Lee de los modelos (AST, sin importarlos) las tablas y sus claves foráneas reales:
    devuelve (`tablas`, `[(tabla, columna, tabla_referenciada, columna_referenciada)]`).
    """
    tables: List[str] = []
    foreign_keys: List[Tuple[str, str, str, str]] = []
    for path in sorted(Path(models_dir).rglob("*.py")):
        for cls in (node for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                    if isinstance(node, ast.ClassDef)):
            table = None
            for stmt in cls.body:
                if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                        and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == "__tablename__"
                        and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)):
                    table = stmt.value.value
            if table is None:
                continue
            tables.append(table)
            for stmt in cls.body:
                if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                        and isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Call)):
                    continue
                for call in (n for n in ast.walk(stmt.value) if isinstance(n, ast.Call)):
                    if (_call_name(call) == "ForeignKey" and call.args
                            and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)):
                        ref_table, _, ref_column = call.args[0].value.partition(".")
                        foreign_keys.append((table, stmt.targets[0].id, ref_table, ref_column))
    return tables, foreign_keys


def dependencies_of(tables: Iterable[str], foreign_keys: Iterable[Tuple[str, str, str, str]]) -> Dict[str, set]:
    """tabla -> conjunto de tablas que referencia (sin contar las autorreferencias)."""
    result: Dict[str, set] = {table: set() for table in tables}
    for table, _column, ref_table, _ref_column in foreign_keys:
        if ref_table != table:
            result[table].add(ref_table)
    return result


# ---------------------------------------------------------------------------
# Analizador de SQL y comprobadores de orden
# ---------------------------------------------------------------------------

_VERSION_TABLE = "alembic_version"
_NAME = r'(?:"?[A-Za-z_][A-Za-z0-9_$]*"?\.)?"?([A-Za-z_][A-Za-z0-9_$]*)"?'
_CREATE_TABLE = re.compile(r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?" + _NAME + r"\s*\(", re.IGNORECASE)
_DROP_TABLE = re.compile(r"^\s*DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?" + _NAME, re.IGNORECASE)
_STATEMENT_END = re.compile(r";[ \t]*(?:\r?\n|$)")
_COMMENT_LINE = re.compile(r"^[ \t]*--.*$", re.MULTILINE)


@dataclass(frozen=True)
class ParsedSql:
    """Tablas que el SQL crea y elimina, en orden de aparición, sin contar `alembic_version`."""
    created: Tuple[str, ...]
    dropped: Tuple[str, ...]
    create_statements: Mapping[str, str]


def parse_sql(sql: str) -> ParsedSql:
    created: List[str] = []
    dropped: List[str] = []
    statements: Dict[str, str] = {}
    for raw in _STATEMENT_END.split(_COMMENT_LINE.sub("", sql)):
        create = _CREATE_TABLE.match(raw)
        if create and create.group(1) != _VERSION_TABLE:
            created.append(create.group(1))
            statements[create.group(1)] = raw
            continue
        drop = _DROP_TABLE.match(raw)
        if drop and drop.group(1) != _VERSION_TABLE:
            dropped.append(drop.group(1))
    return ParsedSql(tuple(created), tuple(dropped), statements)


def creation_violations(parsed: ParsedSql, dependencies: Mapping[str, Iterable[str]]) -> List[str]:
    """Una sola sentencia CREATE TABLE por modelo y cada tabla referenciada se crea antes que quien la referencia."""
    problems: List[str] = []
    expected = set(dependencies)
    counts = Counter(parsed.created)
    problems += [f"falta CREATE TABLE para {table}" for table in sorted(expected - set(counts))]
    problems += [f"CREATE TABLE de {table}, que no es un modelo" for table in sorted(set(counts) - expected)]
    problems += [f"{table} se crea {count} veces" for table, count in sorted(counts.items()) if count > 1]
    position = {table: index for index, table in reversed(list(enumerate(parsed.created)))}
    for child, parents in sorted(dependencies.items()):
        for parent in sorted(set(parents) - {child}):
            if child in position and parent in position and position[parent] > position[child]:
                problems.append(f"{child} se crea antes que {parent}, a la que referencia")
    return problems


def drop_violations(upgrade: ParsedSql, downgrade: ParsedSql) -> List[str]:
    """`downgrade` elimina exactamente las tablas que `upgrade` crea, en el orden inverso."""
    expected = tuple(reversed(upgrade.created))
    if downgrade.dropped == expected:
        return []
    return [f"orden de DROP TABLE {list(downgrade.dropped)}, se esperaba el inverso de la creación {list(expected)}"]


def key_violations(parsed: ParsedSql, foreign_keys: Iterable[Tuple[str, str, str, str]]) -> List[str]:
    """Cada tabla declara su clave primaria y cada clave foránea de los modelos aparece con tabla y columna referenciadas."""
    problems = [f"{table} no declara PRIMARY KEY" for table, statement in sorted(parsed.create_statements.items())
                if "PRIMARY KEY" not in statement.upper()]
    for table, column, ref_table, ref_column in foreign_keys:
        pattern = (r'FOREIGN\s+KEY\s*\(\s*"?' + re.escape(column) + r'"?\s*\)\s*REFERENCES\s+(?:"?\w+"?\.)?"?'
                   + re.escape(ref_table) + r'"?\s*\(\s*"?' + re.escape(ref_column) + r'"?\s*\)')
        if not re.search(pattern, parsed.create_statements.get(table, ""), re.IGNORECASE):
            problems.append(f"{table}.{column} no referencia a {ref_table}({ref_column})")
    return problems


# ---------------------------------------------------------------------------
# Controles del analizador (no dependen del Skill: evitan que las pruebas de orden pasen en vacío)
# ---------------------------------------------------------------------------

_CLIENTES = "CREATE TABLE clientes (\n    id SERIAL NOT NULL, \n    PRIMARY KEY (id)\n);\n"
_ORDENES = ("CREATE TABLE ordenes (\n    id SERIAL NOT NULL, \n    cliente_id INTEGER NOT NULL, \n"
            "    PRIMARY KEY (id), \n    FOREIGN KEY(cliente_id) REFERENCES clientes (id)\n);\n")
_VERSION = ("CREATE TABLE alembic_version (\n    version_num VARCHAR(32) NOT NULL, \n"
            "    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)\n);\n")
_DEPENDENCIES = {"clientes": set(), "ordenes": {"clientes"}}


def _upgrade_sql(*tables: str) -> str:
    return "BEGIN;\n" + _VERSION + "-- Running upgrade  -> 0001\n" + "".join(tables) + "COMMIT;\n"


def test_control_the_checker_accepts_a_valid_creation_order():
    parsed = parse_sql(_upgrade_sql(_CLIENTES, _ORDENES))
    assert parsed.created == ("clientes", "ordenes")
    assert creation_violations(parsed, _DEPENDENCIES) == []
    assert key_violations(parsed, [("ordenes", "cliente_id", "clientes", "id")]) == []


def test_control_the_checker_flags_a_creation_order_that_puts_the_referencing_table_first():
    parsed = parse_sql(_upgrade_sql(_ORDENES, _CLIENTES))
    assert parsed.created == ("ordenes", "clientes")
    problems = creation_violations(parsed, _DEPENDENCIES)
    assert problems == ["ordenes se crea antes que clientes, a la que referencia"]


def test_control_the_checker_flags_missing_extra_and_repeated_tables():
    assert creation_violations(parse_sql(_upgrade_sql(_CLIENTES)), _DEPENDENCIES) == [
        "falta CREATE TABLE para ordenes"]
    assert creation_violations(parse_sql(_upgrade_sql(_CLIENTES, _ORDENES, _CLIENTES)), _DEPENDENCIES) == [
        "clientes se crea 2 veces"]
    sql = _upgrade_sql(_CLIENTES, _ORDENES, "CREATE TABLE sobrante (\n    id INTEGER\n);\n")
    assert creation_violations(parse_sql(sql), _DEPENDENCIES) == ["CREATE TABLE de sobrante, que no es un modelo"]


def test_control_the_checker_flags_a_downgrade_that_is_not_the_reverse_order():
    up = parse_sql(_upgrade_sql(_CLIENTES, _ORDENES))
    inverse = parse_sql("BEGIN;\n-- Running downgrade 0001 -> \nDROP TABLE ordenes;\nDROP TABLE clientes;\n"
                        "DELETE FROM alembic_version WHERE alembic_version.version_num = '0001';\nCOMMIT;\n")
    same_order = parse_sql("BEGIN;\nDROP TABLE clientes;\nDROP TABLE ordenes;\nCOMMIT;\n")
    incomplete = parse_sql("BEGIN;\nDROP TABLE ordenes;\nCOMMIT;\n")
    assert inverse.dropped == ("ordenes", "clientes")
    assert drop_violations(up, inverse) == []
    assert drop_violations(up, same_order) != []
    assert drop_violations(up, incomplete) != []


def test_control_the_checker_ignores_the_alembic_version_table():
    parsed = parse_sql(_upgrade_sql(_CLIENTES) + "DROP TABLE alembic_version;\n")
    assert parsed.created == ("clientes",)
    assert parsed.dropped == ()


def test_control_the_checker_flags_a_missing_primary_or_foreign_key():
    no_foreign_key = "CREATE TABLE ordenes (\n    id SERIAL NOT NULL, \n    cliente_id INTEGER, \n    PRIMARY KEY (id)\n);\n"
    no_primary_key = "CREATE TABLE clientes (\n    id SERIAL NOT NULL\n);\n"
    parsed = parse_sql(_upgrade_sql(no_primary_key, no_foreign_key))
    problems = key_violations(parsed, [("ordenes", "cliente_id", "clientes", "id")])
    assert "clientes no declara PRIMARY KEY" in problems
    assert "ordenes.cliente_id no referencia a clientes(id)" in problems


def test_control_the_reference_models_have_five_tables_and_the_four_foreign_keys():
    tables, foreign_keys = read_model_foreign_keys(REFERENCE_MONOLITH / "app" / "models")
    assert sorted(tables) == ["clientes", "detalles_orden", "ordenes_trabajo", "servicios", "usuarios"]
    assert sorted(foreign_keys) == [
        ("detalles_orden", "orden_id", "ordenes_trabajo", "id"),
        ("detalles_orden", "servicio_id", "servicios", "id"),
        ("ordenes_trabajo", "cliente_id", "clientes", "id"),
        ("ordenes_trabajo", "tecnico_id", "usuarios", "id"),
    ]


# ---------------------------------------------------------------------------
# Monolito de referencia: R7.1, R7.2, R7.3
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def reference(tmp_path_factory) -> Generation:
    work = tmp_path_factory.mktemp("s02-alembic-reference")
    out = work / "out"
    return Generation(out, work, run_generator(REFERENCE_MONOLITH, out, cwd=work))


@pytest.fixture(scope="module")
def reference_models() -> Tuple[List[str], List[Tuple[str, str, str, str]]]:
    return read_model_foreign_keys(REFERENCE_MONOLITH / "app" / "models")


def test_generator_writes_the_alembic_environment_of_the_design(reference):
    """**Validates: Requirements 7.1**"""
    reference.require_success().require_environment()


def test_upgrade_sql_creates_one_table_per_model(reference, reference_models):
    """**Validates: Requirements 7.1, 7.2**"""
    tables, _ = reference_models
    assert len(tables) == 5
    created = reference.upgrade.created
    assert sorted(created) == sorted(tables), f"CREATE TABLE emitidos: {list(created)}"
    assert len(created) == len(set(created)) == 5


def test_upgrade_sql_creates_tables_in_an_order_that_respects_the_foreign_keys(reference, reference_models):
    """**Validates: Requirements 7.2**"""
    tables, foreign_keys = reference_models
    problems = creation_violations(reference.upgrade, dependencies_of(tables, foreign_keys))
    assert problems == [], f"orden de creación {list(reference.upgrade.created)}: {problems}"


def test_upgrade_sql_declares_the_primary_and_foreign_keys_of_the_models(reference, reference_models):
    """**Validates: Requirements 7.1**"""
    _, foreign_keys = reference_models
    assert len(foreign_keys) == 4
    assert key_violations(reference.upgrade, foreign_keys) == []


def test_downgrade_sql_drops_the_tables_in_the_reverse_order(reference, reference_models):
    """**Validates: Requirements 7.3**"""
    tables, foreign_keys = reference_models
    assert sorted(reference.downgrade.dropped) == sorted(tables), (
        f"DROP TABLE emitidos: {list(reference.downgrade.dropped)}")
    assert drop_violations(reference.upgrade, reference.downgrade) == []
    # Con el orden inverso de una creación válida, quien referencia se elimina antes que la referenciada.
    dropped_at = {table: index for index, table in enumerate(reference.downgrade.dropped)}
    for child, _column, parent, _ref_column in foreign_keys:
        assert dropped_at[child] < dropped_at[parent], f"{parent} se elimina antes que {child}, que la referencia"


# ---------------------------------------------------------------------------
# Ciclo de claves foráneas: código de salida 3 (R7.2; design.md, "Códigos de salida")
# ---------------------------------------------------------------------------

CYCLES = {
    "dos-tablas": {"ciclo_uno": ("ciclo_dos",), "ciclo_dos": ("ciclo_uno",)},
    "tres-tablas": {"ciclo_uno": ("ciclo_dos",), "ciclo_dos": ("ciclo_tres",), "ciclo_tres": ("ciclo_uno",)},
}


@pytest.mark.parametrize("dependencies", list(CYCLES.values()), ids=list(CYCLES))
def test_a_foreign_key_cycle_stops_the_generation_with_exit_code_3_and_names_the_tables(tmp_path, dependencies):
    """**Validates: Requirements 7.2**"""
    monolith = write_monolith(tmp_path / "monolith", dependencies)
    out = tmp_path / "out"

    proc = run_generator(monolith, out, cwd=tmp_path)

    assert proc.returncode == EXIT_FOREIGN_KEY_CYCLE, (
        f"un ciclo de claves foráneas debe terminar con código {EXIT_FOREIGN_KEY_CYCLE}, "
        f"terminó con {proc.returncode}\nstderr: ...{proc.stderr[-600:]}")
    unnamed = [table for table in dependencies if table not in proc.stderr]
    assert not unnamed, f"el mensaje de stderr no nombra las tablas {unnamed}: {proc.stderr[-600:]!r}"
    assert not (out / "alembic" / "versions" / "0001_initial.py").exists(), (
        "una revisión con tablas imposibles de ordenar no debe quedar escrita")


# ---------------------------------------------------------------------------
# Generación sin base de datos, sin red y sin ejecutar Alembic (R7.4)
# ---------------------------------------------------------------------------

LOG_VARIABLE = "S02_SIDE_EFFECT_LOG"

#: Lanzador: bloquea la red y registra todo intento de ejecutar o importar Alembic (o su controlador
#: de base de datos) antes de ejecutar el script como `__main__`. Cada incidente es una línea del registro.
LAUNCHER = r'''
import http.client  # noqa: F401  define subclases de socket.socket: se importa antes de bloquear
import os
import re
import runpy
import socket
import ssl  # noqa: F401
import subprocess
import sys
import urllib.request  # noqa: F401
from pathlib import Path

LOG = os.environ["S02_SIDE_EFFECT_LOG"]
ALEMBIC_COMMAND = re.compile(r"""(^|[\\/\s"'])alembic(\.exe|\.cmd|\.bat)?($|[\s"'])""", re.IGNORECASE)


def _log(line):
    with open(LOG, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def _blocked(*args, **kwargs):
    _log("socket")
    raise OSError("red bloqueada por la prueba (R7.4): la generacion no debe abrir conexiones")


socket.socket = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.gethostbyname = _blocked
socket.gethostbyname_ex = _blocked

_popen_init = subprocess.Popen.__init__


def _watched_popen(self, *args, **kwargs):
    command = args[0] if args else kwargs.get("args", "")
    text = command if isinstance(command, str) else " ".join(str(part) for part in command)
    if ALEMBIC_COMMAND.search(text):
        _log("subprocess: " + text)
    _popen_init(self, *args, **kwargs)


subprocess.Popen.__init__ = _watched_popen
_system = os.system


def _watched_system(command):
    if ALEMBIC_COMMAND.search(str(command)):
        _log("os.system: " + str(command))
    return _system(command)


os.system = _watched_system


class _ImportWatcher:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("alembic", "psycopg2"):
            _log("import: " + name)
        return None


sys.meta_path.insert(0, _ImportWatcher())

script = Path(sys.argv[1]).resolve()
sys.argv = [str(script)] + sys.argv[2:]
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name="__main__")
'''

_FAKE_ALEMBIC_WINDOWS = "@echo off\r\necho alembic %* >> \"%S02_SIDE_EFFECT_LOG%\"\r\nexit /b 1\r\n"
_FAKE_ALEMBIC_POSIX = "#!/bin/sh\necho \"alembic $@\" >> \"$S02_SIDE_EFFECT_LOG\"\nexit 1\n"

DATABASE_FILE_SUFFIXES = (".db", ".sqlite", ".sqlite3")


def blocked_environment(tmp_path: Path) -> Dict[str, str]:
    """`alembic` falso al principio del PATH y registro de incidentes: toda llamada queda anotada y falla."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        (bin_dir / "alembic.cmd").write_bytes(_FAKE_ALEMBIC_WINDOWS.encode("ascii"))
    else:
        fake = bin_dir / "alembic"
        fake.write_text(_FAKE_ALEMBIC_POSIX, encoding="utf-8")
        fake.chmod(0o755)
    return {"PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            LOG_VARIABLE: str(tmp_path / "side-effects.log")}


def incidents(env: Mapping[str, str]) -> List[str]:
    log = Path(env[LOG_VARIABLE])
    if not log.exists():
        return []
    return [line.strip() for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]


def write_launcher(tmp_path: Path) -> Path:
    path = tmp_path / "blocked_launcher.py"
    path.write_text(LAUNCHER, encoding="utf-8", newline="\n")
    return path


@pytest.fixture(scope="module")
def blocked_generation(tmp_path_factory) -> Tuple[Generation, Dict[str, str]]:
    work = tmp_path_factory.mktemp("s02-alembic-blocked")
    env = blocked_environment(work)
    out = work / "out"
    proc = run_generator(REFERENCE_MONOLITH, out, cwd=work, launcher=write_launcher(work), extra_env=env)
    return Generation(out, work, proc), env


def test_generation_without_database_url_and_with_the_network_blocked_creates_the_environment(blocked_generation):
    """**Validates: Requirements 7.4**"""
    generation, _env = blocked_generation
    assert "DATABASE_URL" not in clean_env()
    generation.require_success().require_environment()


def test_generation_opens_no_connection_runs_no_alembic_and_creates_no_database(blocked_generation):
    """**Validates: Requirements 7.4**"""
    generation, env = blocked_generation
    # Antes de comprobar la ausencia de efectos, la generación debe haber producido el entorno:
    # si no, la ausencia de efectos no demostraría nada.
    generation.require_success().require_environment()
    assert incidents(env) == [], f"la generación abrió conexiones o ejecutó Alembic: {incidents(env)}"
    databases = [name for name in files_under(generation.work) if name.lower().endswith(DATABASE_FILE_SUFFIXES)]
    assert databases == [], f"la generación creó archivos de base de datos: {databases}"


PROBES = {
    "socket": ("import socket\ntry:\n    socket.socket()\nexcept OSError:\n    pass\n", "socket"),
    "alembic-subprocess": (
        "import subprocess\ntry:\n    subprocess.run(['alembic', '--version'])\nexcept OSError:\n    pass\n",
        "subprocess: alembic --version"),
    "alembic-import": ("try:\n    import alembic\nexcept ImportError:\n    pass\n", "import: alembic"),
    "psycopg2-import": ("try:\n    import psycopg2\nexcept ImportError:\n    pass\n", "import: psycopg2"),
}


@pytest.mark.parametrize("body, expected", list(PROBES.values()), ids=list(PROBES))
def test_control_the_launcher_records_each_forbidden_action(tmp_path, body, expected):
    probe = tmp_path / "probe.py"
    probe.write_text(body, encoding="utf-8", newline="\n")
    env = blocked_environment(tmp_path)
    proc = subprocess.run([sys.executable, str(write_launcher(tmp_path)), str(probe)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", cwd=str(tmp_path),
                          env=clean_env(env), timeout=SUBPROCESS_TIMEOUT)
    assert proc.returncode == 0, proc.stderr[-600:]
    assert expected in incidents(env)


def test_control_the_fake_alembic_is_first_in_the_path_and_records_the_call(tmp_path):
    env = blocked_environment(tmp_path)
    found = shutil.which("alembic", path=env["PATH"])
    assert found is not None and Path(found).parent == tmp_path / "bin"
    proc = subprocess.run([found, "upgrade", "head"], capture_output=True, text=True, env=clean_env(env),
                          timeout=SUBPROCESS_TIMEOUT)
    assert proc.returncode == 1
    assert incidents(env) == ["alembic upgrade head"]


# ---------------------------------------------------------------------------
# Property 14 (parte `--sql`)
# ---------------------------------------------------------------------------

#: Nombres de tabla válidos en PostgreSQL y que no son palabras reservadas.
TABLE_NAMES = ("clientes", "usuarios", "servicios", "ordenes", "detalles", "facturas", "pagos", "envios",
               "sedes", "lotes", "rutas", "zonas")


@dataclass(frozen=True)
class FkGraph:
    """Grafo acíclico de claves foráneas: tabla -> tablas que referencia, y orden de escritura en disco."""
    dependencies: Mapping[str, Tuple[str, ...]]
    write_order: Tuple[str, ...]


@st.composite
def fk_graphs(draw) -> FkGraph:
    """
    De 2 a 6 tablas con nombres distintos. Cada tabla solo referencia a tablas anteriores de la lista,
    de modo que el grafo es acíclico por construcción, y la última referencia al menos a una (siempre
    hay una dependencia que ordenar). El orden de escritura es una permutación independiente.
    """
    count = draw(st.integers(min_value=2, max_value=6))
    names = draw(st.lists(st.sampled_from(TABLE_NAMES), min_size=count, max_size=count, unique=True))
    dependencies: Dict[str, Tuple[str, ...]] = {}
    for index, name in enumerate(names):
        earlier = names[:index]
        parents = draw(st.lists(st.sampled_from(earlier), unique=True, max_size=3,
                                min_size=1 if index == count - 1 else 0)) if earlier else []
        dependencies[name] = tuple(parents)
    return FkGraph(dependencies, tuple(draw(st.permutations(names))))


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(graph=fk_graphs())
def test_property_14_sql_migration_respects_foreign_keys_and_downgrade_is_its_reverse(graph):
    """
    **Property 14 (parte `--sql`): La migración de esquema respeta las claves foráneas.**

    Para todo grafo acíclico de claves foráneas: la revisión inicial crea una tabla por modelo con
    cada tabla referenciada antes que quien la referencia, y `downgrade` las elimina en el orden
    inverso.

    **Validates: Requirements 7.1, 7.2, 7.3**
    """
    with tempfile.TemporaryDirectory(prefix="s02-alembic-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        monolith = write_monolith(work / "monolith", graph.dependencies, graph.write_order)
        out = work / "out"
        generation = Generation(out, work, run_generator(monolith, out, cwd=work))

        problems = creation_violations(generation.upgrade, graph.dependencies)
        assert problems == [], (
            f"orden de creación {list(generation.upgrade.created)} para {dict(graph.dependencies)}: {problems}")
        assert drop_violations(generation.upgrade, generation.downgrade) == [], (
            f"creación {list(generation.upgrade.created)}, eliminación {list(generation.downgrade.dropped)}")
