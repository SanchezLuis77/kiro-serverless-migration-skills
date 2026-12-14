"""
test_s02_postgres.py: Skill 02 contra PostgreSQL_Prueba. `upgrade`, `downgrade` y el ciclo
`upgrade`, `downgrade`, `upgrade` de la revisión inicial de Alembic (R7.6, R7.7; tarea 7.7).

Cada prueba usa una base nueva y vacía del fixture `pg_database` (o la crea con
`postgres_server.create_database` y la elimina) y ejecuta Alembic como lo haría el desarrollador:
un subproceso `python -m alembic ... upgrade head` con la URL de la base en la variable de entorno
`DATABASE_URL`. Sin motor de Docker ni `POSTGRES_TEST_URL`, las pruebas se omiten con el motivo
de R7.9 (lo aplica `conftest.py` por el marcador `postgres`; este archivo no lo reimplementa).
El generador nunca recibe la URL: solo escribe archivos (R7.4, R7.8).

Qué se prueba, y contra qué diseño (design.md, "Skill 02", contrato de salida):

  - `db-layer/models/` es un paquete SQLAlchemy puro: `models/base.py` define `Base` y cada módulo
    de modelos se importa al importar el paquete (`import models`, con `db-layer/` en `sys.path`).
  - `alembic/alembic.ini`, `alembic/env.py` (lee `DATABASE_URL`) y `alembic/versions/0001_initial.py`.
    El `alembic.ini` debe poder usarse con `-c <ruta>/alembic.ini` desde la carpeta `alembic/`
    (por ejemplo con `script_location = %(here)s`).

Dos clases de pruebas:

  `test_harness_*`   CONTROLES DEL ARNÉS. No dependen del Skill: crean el esquema con SQLAlchemy
                     (`metadata.create_all`) o con una revisión de Alembic escrita a mano en la
                     propia prueba, y comprueban que la consulta del catálogo, la descripción
                     canónica, la detección de diferencias y el ejecutor de Alembic funcionan.
                     Pasan hoy.
  el resto           PRUEBAS DEL SKILL (rojo hasta la tarea 7.14). Hoy `generate_persistence.py`
                     escribe solo `template-vpc.yaml`, `template-rds.yaml` y `DEPLOYMENT_GUIDE.md`:
                     no genera el entorno Alembic ni los modelos adaptados. Fallan en la primera
                     aserción (`require_environment`) con la lista de archivos que faltan, antes de
                     tocar la base.

La Propiedad 14 (parte PostgreSQL) usa Hypothesis con `PROPERTY_MAX_EXAMPLES = 20` ejemplos (el
mínimo que fija la tarea 7.7): cada ejemplo crea una base, ejecuta el generador sobre un monolito
sintético pequeño (o sobre el de referencia) y lanza de 3 a 7 veces Alembic en un subproceso.
Esa cota mantiene la prueba en un par de minutos contra una base real.

La tarea 7.8 añade al final de este archivo la ida y vuelta de filas por modelo (R6.6, Propiedad 12):
sobre la base creada con la revisión inicial, cada modelo adaptado recibe filas válidas de
`_test_support/generators.py` (`reference_row_sets()`, `typical_reference_rows()`), se confirma la
transacción, se consulta con una sesión nueva a través del modelo adaptado y se comparan los valores
columna por columna con igualdad exacta y de tipo (`Decimal` para `Numeric(10, 2)`, `datetime` sin zona
horaria con microsegundos, `bool`, `float`). Los modelos adaptados se importan en este proceso con el
`sys.path` de `db-layer/` (sin Flask) y se descargan al terminar. Los controles `test_harness_*` de esa
sección usan una copia local de los cinco modelos del monolito creada con `metadata.create_all`. La
tarea 7.9 añade después la equivalencia de `strftime`; puede reutilizar `Generated`, `run_generator`,
`run_alembic`, las funciones de consulta del catálogo y `session_factory`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_postgres.py -v -rs
"""
import ast
import contextlib
import importlib
import inspect
import json
import pkgutil
import re
import subprocess
import sys
import textwrap
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

import pytest
from hypothesis import HealthCheck, Phase, example, given, settings, strategies as st

from _test_support import generators as rowgen
from _test_support.generators import (
    RowSet, minimal_reference_rows, reference_row_sets, typical_reference_rows)
from _test_support.skill_registry import child_env

pytestmark = pytest.mark.postgres

# ---------------------------------------------------------------------------
# Rutas y constantes
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent
GENERATOR = HERE.parent / "generate_persistence.py"
REPO = HERE.parents[3]
MONOLITH = REPO / "monolith"
MANIFEST = MONOLITH / "migration-manifest.json"

#: Tabla de control de Alembic. No es una tabla de los modelos: sigue existiendo, vacía, tras
#: `downgrade`, de modo que la descripción del esquema y la lista de tablas la dejan fuera.
BOOKKEEPING_TABLES = frozenset({"alembic_version"})

#: Lo que el Skill debe escribir para que estas pruebas puedan ejecutarse (R7.1, R6.1; design.md).
ENVIRONMENT_FILES = (
    "alembic/alembic.ini",
    "alembic/env.py",
    "alembic/versions/0001_initial.py",
    "db-layer/models/__init__.py",
    "db-layer/models/base.py",
)

#: Ejemplos de Hypothesis de la Propiedad 14 (mínimo 20 según la tarea 7.7; ver el docstring).
PROPERTY_MAX_EXAMPLES = 20

_GENERATOR_TIMEOUT = 120
_ALEMBIC_TIMEOUT = 180


def _read_reference_models() -> Tuple[frozenset, int]:
    """Tablas y claves foráneas que declara el Monolito_Referencia, leídas de su texto."""
    tables, foreign_keys = set(), 0
    for path in sorted((MONOLITH / "app" / "models").glob("*.py")):
        text = path.read_text(encoding="utf-8")
        tables.update(re.findall(r"__tablename__\s*=\s*['\"]([^'\"]+)['\"]", text))
        foreign_keys += len(re.findall(r"ForeignKey\(", text))
    return frozenset(tables), foreign_keys


#: Para el Monolito_Referencia: 5 tablas y 4 claves foráneas (R7.6).
REFERENCE_TABLES, REFERENCE_FOREIGN_KEY_COUNT = _read_reference_models()


# ---------------------------------------------------------------------------
# Generador: se ejecuta como subproceso, sin cadena de conexión (R7.4)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Generated:
    """Resultado de ejecutar `generate_persistence.py`; `out` es el directorio de salida."""
    out: Path
    returncode: int
    output_tail: str

    @property
    def alembic_dir(self) -> Path:
        return self.out / "alembic"

    @property
    def db_layer_dir(self) -> Path:
        return self.out / "db-layer"

    def missing(self) -> List[str]:
        return [rel for rel in ENVIRONMENT_FILES if not (self.out / rel).is_file()]


def run_generator(monolith: Path, out: Path) -> Generated:
    """Ejecuta el generador sobre `monolith` con el manifiesto de referencia, sin DATABASE_URL."""
    env = child_env()
    env.pop("DATABASE_URL", None)
    proc = subprocess.run(
        [sys.executable, str(GENERATOR), "--manifest", str(MANIFEST), "--monolith", str(monolith),
         "--output", str(out)],
        cwd=str(out.parent), env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=_GENERATOR_TIMEOUT)
    tail = f"stdout: ...{proc.stdout[-600:]}\nstderr: ...{proc.stderr[-600:]}"
    return Generated(out=out, returncode=proc.returncode, output_tail=tail)


def require_environment(generated: Generated) -> None:
    """Falla con la lista de archivos que el Skill todavía no genera (rojo hasta la tarea 7.14)."""
    assert generated.returncode == 0, (
        f"generate_persistence.py terminó con código {generated.returncode}:\n"
        f"{generated.output_tail}")
    missing = generated.missing()
    assert not missing, (
        "el Skill 02 no genera el entorno Alembic ni los modelos adaptados que necesitan las "
        "pruebas con PostgreSQL_Prueba (R7.1, R6.1; tarea 7.14); faltan en la salida: "
        + ", ".join(missing))


@pytest.fixture(scope="session")
def generated_reference(tmp_path_factory) -> Generated:
    """Salida del generador sobre el Monolito_Referencia (una sola ejecución por sesión)."""
    return run_generator(MONOLITH, tmp_path_factory.mktemp("s02-pg-reference") / "persistence")


# ---------------------------------------------------------------------------
# Alembic: subproceso con `DATABASE_URL`
# ---------------------------------------------------------------------------

def run_alembic(project: Path, url: str, *args: str) -> subprocess.CompletedProcess:
    """
    Ejecuta `python -m alembic -c <project>/alembic.ini <args>` con `project` como directorio de
    trabajo y la URL de la base en `DATABASE_URL`. Falla con la salida de Alembic si no termina
    con código 0. `project` es la carpeta que contiene `alembic.ini` y `env.py`.
    """
    env = child_env({"DATABASE_URL": url})
    env.pop("POSTGRES_TEST_URL", None)
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(project / "alembic.ini"), *args],
        cwd=str(project), env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=_ALEMBIC_TIMEOUT)
    assert proc.returncode == 0, (
        f"`alembic {' '.join(args)}` terminó con código {proc.returncode}:\n"
        f"{(proc.stdout + proc.stderr)[-1500:]}")
    return proc


# ---------------------------------------------------------------------------
# Consultas al catálogo de PostgreSQL
# ---------------------------------------------------------------------------

_TABLES_SQL = """
SELECT c.relname
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
ORDER BY c.relname
"""

# Columnas de la clave primaria, en el orden de la clave.
_PRIMARY_KEY_SQL = """
SELECT cl.relname, att.attname
FROM pg_catalog.pg_constraint con
JOIN pg_catalog.pg_class cl ON cl.oid = con.conrelid
JOIN pg_catalog.pg_namespace ns ON ns.oid = cl.relnamespace
CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
JOIN pg_catalog.pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = k.attnum
WHERE con.contype = 'p' AND ns.nspname = 'public'
ORDER BY cl.relname, k.ord
"""

# Una fila por columna de cada clave foránea: columna, tabla referenciada y columna referenciada.
_FOREIGN_KEY_SQL = """
SELECT cl.relname, att.attname, fcl.relname, fatt.attname
FROM pg_catalog.pg_constraint con
JOIN pg_catalog.pg_class cl ON cl.oid = con.conrelid
JOIN pg_catalog.pg_namespace ns ON ns.oid = cl.relnamespace
JOIN pg_catalog.pg_class fcl ON fcl.oid = con.confrelid
CROSS JOIN LATERAL unnest(con.conkey, con.confkey) WITH ORDINALITY AS k(attnum, fattnum, ord)
JOIN pg_catalog.pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = k.attnum
JOIN pg_catalog.pg_attribute fatt ON fatt.attrelid = con.confrelid AND fatt.attnum = k.fattnum
WHERE con.contype = 'f' AND ns.nspname = 'public'
ORDER BY cl.relname, con.conname, k.ord
"""

_COLUMNS_SQL = """
SELECT c.relname, a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod), a.attnotnull,
       pg_catalog.pg_get_expr(d.adbin, d.adrelid), a.attidentity
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
ORDER BY c.relname, a.attname
"""

_CONSTRAINTS_SQL = """
SELECT cl.relname, con.conname, pg_catalog.pg_get_constraintdef(con.oid)
FROM pg_catalog.pg_constraint con
JOIN pg_catalog.pg_class cl ON cl.oid = con.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid = cl.relnamespace
WHERE n.nspname = 'public' AND cl.relkind IN ('r', 'p') AND con.contype IN ('p', 'f', 'u', 'c')
ORDER BY cl.relname, con.conname
"""

_INDEXES_SQL = """
SELECT tablename, indexname, indexdef
FROM pg_catalog.pg_indexes
WHERE schemaname = 'public'
ORDER BY tablename, indexname
"""

_SEQUENCES_SQL = """
SELECT sequencename FROM pg_catalog.pg_sequences WHERE schemaname = 'public' ORDER BY sequencename
"""


def query(url: str, statement: str) -> list:
    import psycopg2  # solo en requirements-dev.txt (D-17)
    with contextlib.closing(psycopg2.connect(url)) as conn, conn.cursor() as cur:
        cur.execute(statement)
        return cur.fetchall()


def execute(url: str, statement: str) -> None:
    import psycopg2
    with contextlib.closing(psycopg2.connect(url)) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(statement)


def public_tables(url: str, include_bookkeeping: bool = False) -> List[str]:
    """Tablas del esquema `public`, ordenadas; sin `alembic_version` salvo que se pida."""
    names = [name for (name,) in query(url, _TABLES_SQL)]
    return sorted(n for n in names if include_bookkeeping or n not in BOOKKEEPING_TABLES)


def catalog_keys(url: str) -> Dict[str, dict]:
    """
    Claves primarias y foráneas de `public` según el catálogo. Por tabla:
    `{"primary_key": [columna, ...], "foreign_keys": [[columna, tabla_ref, columna_ref], ...]}`.
    """
    keys = {name: {"primary_key": [], "foreign_keys": []} for name in public_tables(url)}
    for table, column in query(url, _PRIMARY_KEY_SQL):
        if table in keys:
            keys[table]["primary_key"].append(column)
    for table, column, ref_table, ref_column in query(url, _FOREIGN_KEY_SQL):
        if table in keys:
            keys[table]["foreign_keys"].append([column, ref_table, ref_column])
    for entry in keys.values():
        entry["foreign_keys"].sort()
    return keys


def keys_from_metadata(metadata):
    """Claves primarias y foráneas de un `MetaData` de SQLAlchemy, con la forma de `catalog_keys`."""
    keys = {}
    for table in metadata.sorted_tables:
        keys[table.name] = {
            "primary_key": [column.name for column in table.primary_key.columns],
            "foreign_keys": sorted([fk.parent.name, fk.column.table.name, fk.column.name]
                                   for fk in table.foreign_keys),
        }
    return keys


def describe_schema(url: str) -> dict:
    """
    Descripción canónica del esquema `public` (sin `alembic_version`): por tabla, sus columnas
    (nombre, tipo, nulabilidad, valor por defecto), sus restricciones (clave primaria, foráneas,
    únicas y de verificación, con la definición que da PostgreSQL) y sus índices; además las
    secuencias. Todo ordenado por nombre, de modo que dos bases con el mismo esquema dan
    descripciones iguales y no depende de identificadores internos ni del nombre de la base.
    """
    tables = {name: {"columns": [], "constraints": [], "indexes": []}
              for name in public_tables(url)}
    for table, column, sql_type, not_null, default, identity in query(url, _COLUMNS_SQL):
        if table not in tables:
            continue
        text = f"{column} {sql_type} {'NOT NULL' if not_null else 'NULL'}"
        if default is not None:
            text += f" DEFAULT {default}"
        identity = (identity or "").strip("\x00 ")
        if identity:
            text += f" IDENTITY({identity})"
        tables[table]["columns"].append(text)
    for table, name, definition in query(url, _CONSTRAINTS_SQL):
        if table in tables:
            tables[table]["constraints"].append(f"{name}: {definition}")
    for table, name, definition in query(url, _INDEXES_SQL):
        if table in tables:
            tables[table]["indexes"].append(f"{name}: {definition}")
    sequences = [name for (name,) in query(url, _SEQUENCES_SQL)]
    return {"tables": tables, "sequences": sequences}


# Las claves de los modelos adaptados se leen en un subproceso (design.md: las copias se importan
# sin Flask): el paquete `models` de `db-layer/` y su `Base`. La función de arriba viaja en el
# propio código del subproceso para que ambos lados usen la misma definición.
_MODEL_KEYS_DRIVER = '''
import importlib, json, pkgutil, sys

sys.path.insert(0, sys.argv[1])
models = importlib.import_module("models")
for info in pkgutil.iter_modules(models.__path__):
    importlib.import_module("models." + info.name)
from models.base import Base

print(json.dumps(keys_from_metadata(Base.metadata)))
'''
_MODEL_KEYS_SCRIPT = textwrap.dedent(inspect.getsource(keys_from_metadata)) + _MODEL_KEYS_DRIVER


def adapted_model_keys(generated: Generated) -> Dict[str, dict]:
    """Claves primarias y foráneas de las copias adaptadas de los modelos (`db-layer/models`)."""
    proc = subprocess.run(
        [sys.executable, "-c", _MODEL_KEYS_SCRIPT, str(generated.db_layer_dir)],
        cwd=str(generated.out), env=child_env(), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=_GENERATOR_TIMEOUT)
    assert proc.returncode == 0, (
        f"no se pudieron importar los modelos adaptados de {generated.db_layer_dir.name}/ "
        f"(código {proc.returncode}):\n{(proc.stdout + proc.stderr)[-1500:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


@contextlib.contextmanager
def fresh_database(server) -> Iterator[str]:
    """Una base nueva y vacía del servidor; se elimina siempre. Devuelve su URL."""
    name = f"t_{uuid.uuid4().hex[:16]}"
    url = server.create_database(name)
    try:
        yield url
    finally:
        server.drop_database(name)


# ---------------------------------------------------------------------------
# Esquema hecho a mano (controles del arnés)
# ---------------------------------------------------------------------------

def hand_made_metadata():
    """Tres tablas con claves primarias, tres claves foráneas, una restricción única y un índice."""
    from sqlalchemy import (Column, ForeignKey, Index, Integer, MetaData, Numeric, String, Table)
    metadata = MetaData()
    Table("clientes", metadata,
          Column("id", Integer, primary_key=True),
          Column("nombre", String(100), nullable=False),
          Column("email", String(150), unique=True))
    Table("ordenes", metadata,
          Column("id", Integer, primary_key=True),
          Column("cliente_id", Integer, ForeignKey("clientes.id"), nullable=False),
          Column("total", Numeric(10, 2)),
          Index("ix_ordenes_cliente_id", "cliente_id"))
    Table("detalles", metadata,
          Column("id", Integer, primary_key=True),
          Column("orden_id", Integer, ForeignKey("ordenes.id"), nullable=False),
          Column("cliente_id", Integer, ForeignKey("clientes.id")))
    return metadata


def create_hand_made_schema(url: str):
    from sqlalchemy import create_engine
    metadata = hand_made_metadata()
    engine = create_engine(url)
    try:
        metadata.create_all(engine)
    finally:
        engine.dispose()
    return metadata


_HAND_MADE_ENV = '''import os

from alembic import context
from sqlalchemy import create_engine

engine = create_engine(os.environ["DATABASE_URL"])
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
'''

_HAND_MADE_REVISION = '''import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "padres",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nombre", sa.String(50), nullable=False))
    op.create_table(
        "hijos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("padre_id", sa.Integer(), sa.ForeignKey("padres.id"), nullable=False))
    op.create_index("ix_hijos_padre_id", "hijos", ["padre_id"])


def downgrade():
    op.drop_index("ix_hijos_padre_id", table_name="hijos")
    op.drop_table("hijos")
    op.drop_table("padres")
'''


def write_hand_made_alembic_project(root: Path) -> Path:
    """Entorno de Alembic mínimo, escrito a mano: solo para probar el ejecutor `run_alembic`."""
    versions = root / "versions"
    versions.mkdir(parents=True)
    (root / "alembic.ini").write_text("[alembic]\nscript_location = %(here)s\n",
                                      encoding="utf-8", newline="\n")
    (root / "env.py").write_text(_HAND_MADE_ENV, encoding="utf-8", newline="\n")
    (versions / "0001_hand_made.py").write_text(_HAND_MADE_REVISION, encoding="utf-8",
                                                newline="\n")
    return root


# ---------------------------------------------------------------------------
# CONTROLES DEL ARNÉS (no dependen del Skill: pasan hoy)
# ---------------------------------------------------------------------------

def test_harness_reference_monolith_has_five_tables_and_four_foreign_keys():
    """Las cifras que las pruebas del Skill esperan se leen del monolito, no se suponen."""
    assert sorted(REFERENCE_TABLES) == [
        "clientes", "detalles_orden", "ordenes_trabajo", "servicios", "usuarios"]
    assert REFERENCE_FOREIGN_KEY_COUNT == 4


def test_harness_catalog_keys_match_the_models_of_a_hand_made_schema(pg_database):
    """R7.6 (arnés): el catálogo y los modelos dan las mismas claves, con valores concretos."""
    metadata = create_hand_made_schema(pg_database)
    actual = catalog_keys(pg_database)
    assert actual == keys_from_metadata(metadata)
    # Valores concretos: una igualdad entre dos diccionarios vacíos no probaría nada.
    assert sorted(actual) == ["clientes", "detalles", "ordenes"]
    assert actual["clientes"] == {"primary_key": ["id"], "foreign_keys": []}
    assert actual["ordenes"]["foreign_keys"] == [["cliente_id", "clientes", "id"]]
    assert actual["detalles"] == {
        "primary_key": ["id"],
        "foreign_keys": [["cliente_id", "clientes", "id"], ["orden_id", "ordenes", "id"]]}


def test_harness_describe_schema_reflects_tables_columns_keys_and_indexes(pg_database):
    create_hand_made_schema(pg_database)
    description = describe_schema(pg_database)
    assert sorted(description["tables"]) == ["clientes", "detalles", "ordenes"]
    ordenes = description["tables"]["ordenes"]
    assert "cliente_id integer NOT NULL" in ordenes["columns"]
    assert "total numeric(10,2) NULL" in ordenes["columns"]
    assert "id integer NOT NULL DEFAULT nextval('ordenes_id_seq'::regclass)" in ordenes["columns"]
    assert "ordenes_pkey: PRIMARY KEY (id)" in ordenes["constraints"]
    assert ("ordenes_cliente_id_fkey: FOREIGN KEY (cliente_id) REFERENCES clientes(id)"
            in ordenes["constraints"])
    assert any(line.startswith("ix_ordenes_cliente_id: CREATE INDEX") for line in ordenes["indexes"])
    assert any("UNIQUE" in line for line in description["tables"]["clientes"]["constraints"])
    assert description["sequences"] == ["clientes_id_seq", "detalles_id_seq", "ordenes_id_seq"]


@pytest.mark.parametrize("mutation", [
    "ALTER TABLE clientes ADD COLUMN telefono varchar(20)",
    "ALTER TABLE clientes ALTER COLUMN nombre DROP NOT NULL",
    "CREATE INDEX ix_clientes_nombre ON clientes (nombre)",
    "ALTER TABLE detalles DROP CONSTRAINT detalles_orden_id_fkey",
    "DROP TABLE detalles",
], ids=["columna-nueva", "nulabilidad", "indice-nuevo", "clave-foranea-menos", "tabla-menos"])
def test_harness_describe_schema_detects_a_manual_difference(pg_database, mutation):
    """Control de no vacuidad: un cambio a mano en la base hace que las descripciones difieran."""
    create_hand_made_schema(pg_database)
    before = describe_schema(pg_database)
    assert describe_schema(pg_database) == before  # dos lecturas seguidas son iguales
    execute(pg_database, mutation)
    assert describe_schema(pg_database) != before


def test_harness_same_schema_in_two_databases_has_equal_description(postgres_server):
    """La descripción no depende del nombre de la base ni de identificadores internos."""
    with fresh_database(postgres_server) as first, fresh_database(postgres_server) as second:
        create_hand_made_schema(first)
        create_hand_made_schema(second)
        assert describe_schema(first) == describe_schema(second)
        assert catalog_keys(first) == catalog_keys(second)


def test_harness_alembic_runner_applies_and_reverts_a_hand_written_revision(pg_database, tmp_path):
    """
    R7.6, R7.7 (arnés): `run_alembic` pasa la URL por `DATABASE_URL`, aplica y revierte una
    revisión escrita a mano, y las consultas del catálogo ven el resultado en cada paso.
    """
    project = write_hand_made_alembic_project(tmp_path / "alembic")
    assert public_tables(pg_database, include_bookkeeping=True) == []  # base vacía

    run_alembic(project, pg_database, "upgrade", "head")
    assert catalog_keys(pg_database) == {
        "padres": {"primary_key": ["id"], "foreign_keys": []},
        "hijos": {"primary_key": ["id"], "foreign_keys": [["padre_id", "padres", "id"]]}}
    first = describe_schema(pg_database)
    assert any("ix_hijos_padre_id" in line for line in first["tables"]["hijos"]["indexes"])

    run_alembic(project, pg_database, "downgrade", "-1")
    assert public_tables(pg_database) == []
    # `alembic_version` sobrevive al downgrade: por eso las pruebas la excluyen.
    assert public_tables(pg_database, include_bookkeeping=True) == ["alembic_version"]

    run_alembic(project, pg_database, "upgrade", "head")
    assert describe_schema(pg_database) == first


# ---------------------------------------------------------------------------
# PRUEBAS DEL SKILL (rojo hasta la tarea 7.14)
# ---------------------------------------------------------------------------

def test_upgrade_head_creates_one_table_per_model_with_the_models_keys(generated_reference,
                                                                       pg_database):
    """
    R7.6: `upgrade head` sobre una base vacía crea tantas tablas como modelos (5 para el
    Monolito_Referencia) y sus claves primarias y foráneas (columna, tabla y columna
    referenciadas), leídas del catálogo, son iguales a las de los modelos adaptados.
    """
    assert len(REFERENCE_TABLES) == 5 and REFERENCE_FOREIGN_KEY_COUNT == 4
    require_environment(generated_reference)
    assert public_tables(pg_database, include_bookkeeping=True) == []  # base vacía

    expected = adapted_model_keys(generated_reference)
    assert set(expected) == REFERENCE_TABLES
    assert sum(len(entry["foreign_keys"]) for entry in expected.values()) == \
        REFERENCE_FOREIGN_KEY_COUNT, "los modelos adaptados perdieron claves foráneas del monolito"

    run_alembic(generated_reference.alembic_dir, pg_database, "upgrade", "head")

    actual = catalog_keys(pg_database)
    assert len(actual) == len(expected) == 5
    assert sorted(actual) == sorted(expected)
    for table in sorted(expected):
        assert actual[table]["primary_key"] == expected[table]["primary_key"], \
            f"clave primaria de {table}"
        assert actual[table]["foreign_keys"] == expected[table]["foreign_keys"], \
            f"claves foráneas de {table}"


@pytest.mark.parametrize("target", ["-1", "base"])
def test_downgrade_after_upgrade_leaves_no_model_table(generated_reference, pg_database, target):
    """R7.7: tras `upgrade head` y `downgrade` (`-1` o `base`) no queda ninguna tabla de los modelos."""
    require_environment(generated_reference)

    run_alembic(generated_reference.alembic_dir, pg_database, "upgrade", "head")
    assert set(public_tables(pg_database)) == REFERENCE_TABLES  # el upgrade sí las creó

    run_alembic(generated_reference.alembic_dir, pg_database, "downgrade", target)
    assert public_tables(pg_database) == [], \
        f"tras `downgrade {target}` quedan tablas de los modelos"


# --- Propiedad 14 (parte PostgreSQL): monolitos sintéticos pequeños -----------------------------

_COLUMN_TYPES = ("db.Integer", "db.String(50)", "db.Text", "db.Boolean", "db.DateTime",
                 "db.Numeric(10, 2)", "db.Float")


@dataclass(frozen=True)
class SyntheticTable:
    name: str       # t0, t1, ...
    parents: tuple  # tablas que referencia por clave foránea (siempre de índice menor: sin ciclos)
    columns: tuple  # (tipo, nullable, opción) con opción en {"", "unique", "index"}


@dataclass(frozen=True)
class SyntheticSchema:
    tables: tuple   # en el orden en que se escriben los archivos; una referencia puede ir antes

    @property
    def table_names(self) -> frozenset:
        return frozenset(table.name for table in self.tables)


@st.composite
def synthetic_schemas(draw) -> SyntheticSchema:
    """De 1 a 4 tablas con un grafo acíclico de claves foráneas y orden de definición aleatorio."""
    count = draw(st.integers(1, 4))
    tables = []
    for index in range(count):
        earlier = [f"t{other}" for other in range(index)]
        parents = tuple(draw(st.lists(st.sampled_from(earlier), unique=True, max_size=2))) \
            if earlier else ()
        columns = tuple(draw(st.lists(
            st.tuples(st.sampled_from(_COLUMN_TYPES), st.booleans(),
                      st.sampled_from(("", "unique", "index"))),
            max_size=3)))
        tables.append(SyntheticTable(f"t{index}", parents, columns))
    order = draw(st.permutations(range(count)))
    return SyntheticSchema(tuple(tables[position] for position in order))


def render_model(table: SyntheticTable) -> str:
    """Módulo de modelos con el mismo estilo Flask-SQLAlchemy que el Monolito_Referencia."""
    lines = ["from datetime import datetime", "from app.extensions import db", "", "",
             f"class {table.name.upper()}(db.Model):",
             f"    __tablename__ = '{table.name}'",
             "    id = db.Column(db.Integer, primary_key=True)"]
    for parent in table.parents:
        lines.append(f"    {parent}_id = db.Column(db.Integer, "
                     f"db.ForeignKey('{parent}.id'), nullable=False)")
    for position, (sql_type, nullable, option) in enumerate(table.columns):
        args = [sql_type, f"nullable={nullable}"]
        if option:
            args.append(f"{option}=True")
        if sql_type == "db.DateTime":
            args.append("default=datetime.utcnow")
        lines.append(f"    c{position} = db.Column({', '.join(args)})")
    return "\n".join(lines) + "\n"


def write_synthetic_monolith(schema: SyntheticSchema, root: Path) -> Path:
    models = root / "app" / "models"
    models.mkdir(parents=True)
    imports = []
    for table in schema.tables:
        (models / f"{table.name}.py").write_text(render_model(table), encoding="utf-8",
                                                 newline="\n")
        imports.append(f"from .{table.name} import {table.name.upper()}")
    (models / "__init__.py").write_text("\n".join(imports) + "\n", encoding="utf-8", newline="\n")
    return root


def test_property_14_upgrade_downgrade_upgrade_restores_the_first_upgrade_schema(
        generated_reference, postgres_server, tmp_path_factory):
    """
    Feature: skills-anteproyecto-compliance, Property 14 (parte PostgreSQL): la migración es su
    propia inversa. Para toda secuencia `upgrade`, `downgrade`, `upgrade` el esquema resultante
    (descripción canónica del catálogo) es igual al del primer `upgrade`, para el Monolito_
    Referencia y para monolitos sintéticos con grafos de claves foráneas, de 1 a 3 ciclos y con
    `downgrade -1` o `downgrade base`. `PROPERTY_MAX_EXAMPLES = 20` ejemplos (mínimo de la tarea
    7.7), acotados por el costo de la base real; cada ejemplo usa una base nueva y la elimina.

    **Validates: Requirements 7.6, 7.7**
    """
    require_environment(generated_reference)  # sin entorno generado no hay nada que repetir
    cache: Dict[SyntheticSchema, Generated] = {}

    def generated_for(schema: Optional[SyntheticSchema]) -> Tuple[Generated, frozenset]:
        if schema is None:
            return generated_reference, REFERENCE_TABLES
        if schema not in cache:
            root = tmp_path_factory.mktemp("s02-pg-synthetic")
            write_synthetic_monolith(schema, root / "monolith")
            cache[schema] = run_generator(root / "monolith", root / "persistence")
        return cache[schema], schema.table_names

    @settings(max_examples=PROPERTY_MAX_EXAMPLES, deadline=None,
              suppress_health_check=[HealthCheck.too_slow])
    @example(schema=None, cycles=2, target="base")
    @given(schema=st.one_of(st.none(), synthetic_schemas()),
           cycles=st.integers(1, 3),
           target=st.sampled_from(["-1", "base"]))
    def check(schema, cycles, target):
        generated, expected_tables = generated_for(schema)
        require_environment(generated)
        with fresh_database(postgres_server) as url:
            run_alembic(generated.alembic_dir, url, "upgrade", "head")
            first = describe_schema(url)
            assert set(first["tables"]) == expected_tables, "el primer upgrade no creó los modelos"
            for cycle in range(cycles):
                run_alembic(generated.alembic_dir, url, "downgrade", target)
                assert public_tables(url) == [], f"ciclo {cycle + 1}: quedan tablas tras downgrade"
                run_alembic(generated.alembic_dir, url, "upgrade", "head")
                assert describe_schema(url) == first, \
                    f"ciclo {cycle + 1}: el esquema difiere del primer upgrade"

    check()


# ===========================================================================================
# Tarea 7.8: ida y vuelta de filas en los modelos adaptados (R6.6, R6.8, R26.4; Propiedad 12)
# ===========================================================================================

#: Ejemplos de Hypothesis de la Propiedad 12 (mínimo 20 según la tarea 7.8; ver el docstring de la
#: prueba). Los ejemplos fijos de `@example` se ejecutan además de estos.
ROW_PROPERTY_MAX_EXAMPLES = 25

#: Ejemplos del control del arnés (generadores de filas contra PostgreSQL, modelos hechos a mano).
HARNESS_ROW_MAX_EXAMPLES = 30

_ABSENT = object()  # atributo que el modelo no tiene


# ---------------------------------------------------------------------------
# Sesiones, limpieza y comparación
# ---------------------------------------------------------------------------

def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def truncate_all(url: str) -> None:
    """Vacía todas las tablas de los modelos (no `alembic_version`): nada queda entre ejemplos."""
    tables = public_tables(url)
    if tables:
        execute(url, "TRUNCATE TABLE " + ", ".join(quote_identifier(t) for t in tables)
                + " RESTART IDENTITY CASCADE")


def row_counts(url: str) -> Dict[str, int]:
    return {table: query(url, f"SELECT count(*) FROM {quote_identifier(table)}")[0][0]
            for table in public_tables(url)}


@contextlib.contextmanager
def session_factory(url: str):
    """`sessionmaker` de SQLAlchemy sobre la base `url`; cada `factory()` es una sesión nueva."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine(url)
    try:
        yield sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        engine.dispose()


@contextlib.contextmanager
def adapted_models(generated: Generated):
    """
    Importa el paquete `models` de `db-layer/` (con `db-layer/` al frente de `sys.path`) y entrega
    `{tabla: clase}` de sus modelos. No usa Flask: las copias adaptadas son SQLAlchemy puro. Al
    salir quita el paquete de `sys.modules` y de `sys.path`, y restaura lo que hubiera con ese nombre.
    """
    def is_models(name: str) -> bool:
        return name == "models" or name.startswith("models.")

    path = str(generated.db_layer_dir)
    saved = {name: module for name, module in sys.modules.items() if is_models(name)}
    for name in saved:
        del sys.modules[name]
    sys.path.insert(0, path)
    importlib.invalidate_caches()
    try:
        package = importlib.import_module("models")
        for info in pkgutil.iter_modules(package.__path__):
            importlib.import_module(f"models.{info.name}")
        base = importlib.import_module("models.base").Base
        yield {mapper.local_table.name: mapper.class_ for mapper in base.registry.mappers}
    finally:
        if path in sys.path:
            sys.path.remove(path)
        for name in [name for name in sys.modules if is_models(name)]:
            del sys.modules[name]
        sys.modules.update(saved)
        importlib.invalidate_caches()


def value_differences(label: str, expected: Mapping[str, Any], actual: Mapping[str, Any]) -> List[str]:
    """
    Columnas cuyo valor leído no es igual al esperado. La igualdad es exacta y también de tipo: un
    `float` no sustituye a un `Decimal`, ni un `int` a un `bool`; `Decimal("1.50")` sí es igual a
    `Decimal("1.5")`. Cada elemento describe una columna.
    """
    differences = []
    for column, want in expected.items():
        got = actual.get(column, _ABSENT)
        if got is _ABSENT or type(got) is not type(want) or got != want:
            shown = "ausente en el modelo" if got is _ABSENT else f"{got!r} ({type(got).__name__})"
            differences.append(f"{label}.{column}: se esperaba {want!r} ({type(want).__name__}) "
                               f"y se leyó {shown}")
    return differences


def insert_rows(factory, classes: Mapping[str, type], row_set: RowSet) -> None:
    """Inserta las filas con el modelo de cada tabla, los padres primero, y confirma la transacción."""
    with factory() as writer:
        for row in row_set.rows:
            writer.add(classes[row.table](**row.values))
            writer.flush()  # en orden: una clave foránea nunca apunta a una fila que aún no existe
        writer.commit()


def read_differences(factory, classes: Mapping[str, type], row_set: RowSet) -> List[str]:
    """Consulta con una sesión NUEVA cada fila por su clave y la compara con lo esperado."""
    from sqlalchemy import func, select
    differences = []
    with factory() as reader:
        for row in row_set.rows:
            obj = reader.get(classes[row.table], row.primary_key)
            label = f"{row.table}[id={row.primary_key}]"
            if obj is None:
                differences.append(f"{label}: la fila no existe tras confirmar la inserción")
                continue
            actual = {name: getattr(obj, name, _ABSENT) for name in row.expected}
            differences.extend(value_differences(label, row.expected, actual))
        for table in sorted(row_set.tables):
            count = reader.scalar(select(func.count()).select_from(classes[table]))
            inserted = len(row_set.for_table(table))
            if count != inserted:
                differences.append(f"{table}: hay {count} filas y se insertaron {inserted}")
    return differences


def round_trip(factory, classes: Mapping[str, type], row_set: RowSet) -> List[str]:
    """Inserta, confirma y vuelve a leer. Devuelve las diferencias; una lista vacía es la igualdad."""
    insert_rows(factory, classes, row_set)
    return read_differences(factory, classes, row_set)


# ---------------------------------------------------------------------------
# Copia local de los modelos del monolito (controles del arnés)
# ---------------------------------------------------------------------------

def harness_reference_models():
    """
    Los cinco modelos del Monolito_Referencia reescritos aquí como SQLAlchemy puro, con las mismas
    columnas, tipos, claves foráneas y valores por defecto. Solo prueba el arnés (el comparador y los
    generadores de filas); no sustituye a los modelos que el Skill debe adaptar. Devuelve
    `(Base, {tabla: clase})`.
    """
    from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer, Numeric, String,
                            Text)
    from sqlalchemy.orm import declarative_base

    Base = declarative_base()

    class Usuario(Base):
        __tablename__ = "usuarios"
        id = Column(Integer, primary_key=True)
        nombre = Column(String(100), nullable=False)
        apellido = Column(String(100), nullable=False)
        email = Column(String(150), unique=True, nullable=False, index=True)
        password_hash = Column(String(255), nullable=False)
        rol = Column(String(20), nullable=False, default="tecnico")
        activo = Column(Boolean, default=True, nullable=False)
        created_at = Column(DateTime, default=datetime.utcnow)
        updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    class Cliente(Base):
        __tablename__ = "clientes"
        id = Column(Integer, primary_key=True)
        nombre = Column(String(100), nullable=False)
        apellido = Column(String(100), nullable=False)
        email = Column(String(150), unique=True, nullable=True)
        telefono = Column(String(20), nullable=False)
        direccion = Column(String(250), nullable=True)
        documento_identidad = Column(String(30), nullable=True)
        activo = Column(Boolean, default=True, nullable=False)
        created_at = Column(DateTime, default=datetime.utcnow)
        updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    class Servicio(Base):
        __tablename__ = "servicios"
        id = Column(Integer, primary_key=True)
        nombre = Column(String(150), nullable=False)
        descripcion = Column(Text, nullable=True)
        precio_base = Column(Numeric(10, 2), nullable=False, default=0.0)
        tiempo_estimado_horas = Column(Float, nullable=True, default=1.0)
        categoria = Column(String(50), nullable=False, default="otro")
        activo = Column(Boolean, default=True, nullable=False)
        created_at = Column(DateTime, default=datetime.utcnow)

    class OrdenTrabajo(Base):
        __tablename__ = "ordenes_trabajo"
        id = Column(Integer, primary_key=True)
        numero_orden = Column(String(20), unique=True, nullable=False, index=True)
        cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False)
        tecnico_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
        estado = Column(String(20), nullable=False, default="pendiente")
        descripcion_problema = Column(Text, nullable=False)
        notas_tecnico = Column(Text, nullable=True)
        tipo_equipo = Column(String(100), nullable=True)
        marca_equipo = Column(String(100), nullable=True)
        modelo_equipo = Column(String(100), nullable=True)
        fecha_ingreso = Column(DateTime, default=datetime.utcnow)
        fecha_estimada = Column(DateTime, nullable=True)
        fecha_completado = Column(DateTime, nullable=True)
        archivo_adjunto = Column(String(300), nullable=True)
        total = Column(Numeric(10, 2), default=0.0)
        created_at = Column(DateTime, default=datetime.utcnow)
        updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    class DetalleOrden(Base):
        __tablename__ = "detalles_orden"
        id = Column(Integer, primary_key=True)
        orden_id = Column(Integer, ForeignKey("ordenes_trabajo.id"), nullable=False)
        servicio_id = Column(Integer, ForeignKey("servicios.id"), nullable=False)
        precio_unitario = Column(Numeric(10, 2), nullable=False)
        cantidad = Column(Integer, nullable=False, default=1)
        notas = Column(String(300), nullable=True)
        created_at = Column(DateTime, default=datetime.utcnow)

    classes = (Usuario, Cliente, Servicio, OrdenTrabajo, DetalleOrden)
    return Base, {cls.__tablename__: cls for cls in classes}


def create_harness_schema(url: str) -> Dict[str, type]:
    """Crea con `metadata.create_all` las cinco tablas locales en `url` y devuelve sus clases."""
    from sqlalchemy import create_engine
    base, classes = harness_reference_models()
    engine = create_engine(url)
    try:
        base.metadata.create_all(engine)
    finally:
        engine.dispose()
    return classes


def shape_from_metadata(metadata) -> Dict[str, Dict[str, tuple]]:
    """Forma de cada columna de un `MetaData`, comparable con `ColumnSpec.shape()` y con el AST."""
    from sqlalchemy import Boolean, DateTime, Float, Integer, Numeric, String, Text
    # Las subclases van antes que su base: `Text` es un `String` y `Float` es un `Numeric`.
    kinds = ((Text, rowgen.TEXT), (String, rowgen.STRING), (Boolean, rowgen.BOOLEAN),
             (DateTime, rowgen.DATETIME), (Float, rowgen.FLOAT), (Numeric, rowgen.NUMERIC),
             (Integer, rowgen.INTEGER))
    shapes: Dict[str, Dict[str, tuple]] = {}
    for table in metadata.sorted_tables:
        columns = {}
        for column in table.columns:
            kind = next(name for cls, name in kinds if isinstance(column.type, cls))
            length = (column.type.length or 0) if kind == rowgen.STRING else 0
            precision = (column.type.precision or 0) if kind == rowgen.NUMERIC else 0
            scale = (column.type.scale or 0) if kind == rowgen.NUMERIC else 0
            references = next((fk.target_fullname for fk in column.foreign_keys), "")
            if column.default is None:
                default = ""
            elif column.default.is_callable:
                default = "utcnow"
            else:
                default = repr(column.default.arg)
            columns[column.name] = (kind, length, precision, scale, bool(column.nullable),
                                    bool(column.primary_key), bool(column.unique), references,
                                    default)
        shapes[table.name] = columns
    return shapes


# ---------------------------------------------------------------------------
# Forma de las columnas de los modelos reales, leída con `ast`
# ---------------------------------------------------------------------------

_AST_KINDS = {"Integer": rowgen.INTEGER, "String": rowgen.STRING, "Text": rowgen.TEXT,
              "Boolean": rowgen.BOOLEAN, "DateTime": rowgen.DATETIME,
              "Numeric": rowgen.NUMERIC, "Float": rowgen.FLOAT}


def _db_name(node) -> str:
    """`db.X` o `db.X(...)` da "X"; cualquier otra forma da "" ."""
    if isinstance(node, ast.Call):
        node = node.func
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "db"):
        return node.attr
    return ""


def _column_shape(call: ast.Call) -> tuple:
    type_node, rest = call.args[0], call.args[1:]
    type_name = _db_name(type_node)
    assert type_name in _AST_KINDS, (
        f"el monolito usa db.{type_name or ast.dump(type_node)}, que `_test_support/generators.py` "
        "no sabe generar: ampliar `ColumnSpec` y `_value_strategy`")
    kind = _AST_KINDS[type_name]
    type_args = [ast.literal_eval(arg) for arg in type_node.args] if isinstance(type_node, ast.Call) else []
    length = type_args[0] if kind == rowgen.STRING and type_args else 0
    precision, scale = (type_args + [0, 0])[:2] if kind == rowgen.NUMERIC else (0, 0)
    references = next((ast.literal_eval(arg.args[0]) for arg in rest if _db_name(arg) == "ForeignKey"), "")
    options = {keyword.arg: keyword.value for keyword in call.keywords}
    primary_key = ast.literal_eval(options["primary_key"]) if "primary_key" in options else False
    nullable = ast.literal_eval(options["nullable"]) if "nullable" in options else not primary_key
    unique = ast.literal_eval(options["unique"]) if "unique" in options else False
    default_node = options.get("default")
    if default_node is None:
        default = ""
    elif isinstance(default_node, ast.Attribute) and default_node.attr == "utcnow":
        default = "utcnow"
    else:
        default = repr(ast.literal_eval(default_node))
    return (kind, length, precision, scale, nullable, primary_key, unique, references, default)


def monolith_column_shapes() -> Dict[str, Dict[str, tuple]]:
    """Forma de cada columna de `monolith/app/models/*.py`, sin importar Flask ni SQLAlchemy."""
    shapes: Dict[str, Dict[str, tuple]] = {}
    for path in sorted((MONOLITH / "app" / "models").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            table, columns = None, {}
            for statement in cls.body:
                if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                        and isinstance(statement.targets[0], ast.Name)):
                    continue
                name, value = statement.targets[0].id, statement.value
                if name == "__tablename__":
                    table = ast.literal_eval(value)
                elif _db_name(value) == "Column":
                    columns[name] = _column_shape(value)
            if table:
                shapes[table] = columns
    return shapes


# ---------------------------------------------------------------------------
# CONTROLES DEL ARNÉS DE LA TAREA 7.8 (no dependen del Skill: pasan hoy)
# ---------------------------------------------------------------------------

def test_harness_row_specs_cover_every_column_type_and_match_the_reference_models():
    """
    Los generadores de filas describen exactamente las columnas de los modelos reales del monolito
    (tabla, tipo, longitud, precisión, nulabilidad, unicidad, clave foránea y valor por defecto), y
    entre todas cubren los siete tipos que el monolito usa.
    """
    real = monolith_column_shapes()
    assert set(real) == REFERENCE_TABLES
    assert [table.name for table in rowgen.REFERENCE_SCHEMA] == [
        "usuarios", "clientes", "servicios", "ordenes_trabajo", "detalles_orden"]
    for table in rowgen.REFERENCE_SCHEMA:
        assert table.shapes() == real[table.name], f"generators.py y el modelo de {table.name} difieren"
    kinds = {column.kind for table in rowgen.REFERENCE_SCHEMA for column in table.columns}
    assert kinds == set(rowgen.COLUMN_KINDS) == set(_AST_KINDS.values())
    # Las tablas van después de las que referencian: el orden de inserción es válido.
    seen = set()
    for table in rowgen.REFERENCE_SCHEMA:
        for column in table.columns:
            assert not column.references or column.references.split(".")[0] in seen, \
                f"{table.name}.{column.name} referencia una tabla posterior"
        seen.add(table.name)


def test_harness_local_models_have_the_shape_of_the_reference_models():
    """La copia local de los modelos (la base de los controles con PostgreSQL) es igual a la real."""
    base, classes = harness_reference_models()
    assert set(classes) == REFERENCE_TABLES
    assert shape_from_metadata(base.metadata) == monolith_column_shapes()


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(row_set=reference_row_sets())
def test_harness_row_sets_are_internally_consistent(row_set):
    """
    Sin base de datos: todo conjunto generado trae todas las tablas, los padres antes que los hijos,
    ids y valores únicos distintos, claves foráneas que apuntan a ids existentes, cadenas dentro de su
    límite, `Numeric(10, 2)` con 2 decimales y dentro de su rango, `datetime` sin zona horaria y los
    tipos exactos de Python que devuelve el ORM.
    """
    assert row_set.tables == REFERENCE_TABLES
    order = [table.name for table in rowgen.REFERENCE_SCHEMA]
    assert [row.table for row in row_set.rows] == sorted(
        (row.table for row in row_set.rows), key=order.index), "un hijo precede a su padre"
    ids: Dict[str, List[int]] = {}
    for row in row_set.rows:
        spec = rowgen.REFERENCE_SCHEMA_BY_TABLE[row.table]
        assert row.primary_key not in ids.setdefault(row.table, []), f"{row.table}: id repetido"
        ids[row.table].append(row.primary_key)
        for column in spec.columns:
            value = row.expected[column.name]
            where = f"{row.table}.{column.name}={value!r}"
            if value is None:
                assert column.nullable, f"{where}: NULL en una columna obligatoria"
                continue
            if column.references:
                parent = column.references.split(".")[0]
                assert value in ids[parent], f"{where}: la clave foránea apunta a una fila inexistente"
            if column.kind == rowgen.STRING:
                assert type(value) is str and 1 <= len(value) <= column.length, where
            elif column.kind == rowgen.TEXT:
                assert type(value) is str and value, where
            elif column.kind == rowgen.INTEGER:
                assert type(value) is int and 1 <= value <= 2 ** 31 - 1, where
            elif column.kind == rowgen.BOOLEAN:
                assert type(value) is bool, where
            elif column.kind == rowgen.DATETIME:
                assert type(value) is datetime and value.tzinfo is None, where
            elif column.kind == rowgen.NUMERIC:
                assert type(value) is Decimal, where
                assert value == value.quantize(Decimal(10) ** -column.scale), f"{where}: más decimales"
                assert 0 <= value < Decimal(10) ** (column.precision - column.scale), f"{where}: fuera de rango"
            elif column.kind == rowgen.FLOAT:
                assert type(value) is float and 0.0 <= value <= 1e6, where
    for spec in rowgen.REFERENCE_SCHEMA:
        for column in spec.columns:
            if column.unique:
                taken = [row.expected[column.name] for row in row_set.for_table(spec.name)
                         if row.expected[column.name] is not None]
                assert len(taken) == len(set(taken)), f"{spec.name}.{column.name}: valor repetido"


def test_harness_row_generators_reach_limits_nulls_defaults_and_every_type():
    """
    No vacuidad de los generadores: Hypothesis produce conjuntos con cadenas exactamente en su
    límite, texto no ASCII y con comillas, NULL en una clave foránea, valores por defecto, microsegundos,
    centavos, `float` con fracción, ambos booleanos y varias filas por tabla. Sin estos casos, la
    ida y vuelta pasaría sin ejercitar lo que importa.
    """
    def cells(row_set):
        for row in row_set.rows:
            for column in rowgen.REFERENCE_SCHEMA_BY_TABLE[row.table].columns:
                yield row, column, row.expected[column.name]

    cases = {
        "cadena en su límite": lambda rs: any(
            column.kind == rowgen.STRING and not column.sample and len(value) == column.length
            for _, column, value in cells(rs) if value is not None),
        "texto con no ASCII": lambda rs: any(
            isinstance(value, str) and not value.isascii() for _, _, value in cells(rs)),
        "texto con comilla o barra": lambda rs: any(
            isinstance(value, str) and ("'" in value or "\\" in value) for _, _, value in cells(rs)),
        "clave foránea NULL": lambda rs: any(
            row.table == "ordenes_trabajo" and row.expected["tecnico_id"] is None
            for row in rs.rows),
        "clave foránea con valor": lambda rs: any(
            row.table == "ordenes_trabajo" and row.expected["tecnico_id"] is not None
            for row in rs.rows),
        "valor por defecto usado": lambda rs: any(
            column.has_constant_default and column.name not in row.values
            for row, column, _ in cells(rs)),
        "valor por defecto reemplazado": lambda rs: any(
            column.has_constant_default and column.name in row.values
            for row, column, _ in cells(rs)),
        "microsegundos": lambda rs: any(
            isinstance(value, datetime) and value.microsecond for _, _, value in cells(rs)),
        "Numeric con centavos": lambda rs: any(
            isinstance(value, Decimal) and value % 1 != 0 for _, _, value in cells(rs)),
        "float con fracción": lambda rs: any(
            type(value) is float and value != int(value) for _, _, value in cells(rs)),
        "booleano falso": lambda rs: any(value is False for _, _, value in cells(rs)),
        "booleano verdadero": lambda rs: any(value is True for _, _, value in cells(rs)),
        "varias filas en una tabla": lambda rs: any(
            len(rs.for_table(table.name)) >= 2 for table in rowgen.REFERENCE_SCHEMA),
    }
    covered = set()

    # Solo la fase de generación y de forma determinista: `find` reduciría cada hallazgo y tardaría
    # minutos; aquí basta saber que, con estos ejemplos, cada caso aparece al menos una vez.
    @settings(max_examples=300, deadline=None, database=None, derandomize=True,
              phases=[Phase.generate], suppress_health_check=list(HealthCheck))
    @given(row_set=reference_row_sets())
    def explore(row_set):
        covered.update(label for label, condition in cases.items() if condition(row_set))

    explore()
    missing = sorted(set(cases) - covered)
    assert not missing, f"los generadores de filas nunca produjeron, en 300 ejemplos: {missing}"


def test_harness_value_differences_is_strict_about_values_and_types():
    """El comparador marca un valor distinto, un tipo distinto, un NULL por una cadena y un atributo ausente."""
    stamp = datetime(2024, 3, 15, 10, 30, 45, 123456)
    expected = {"precio": Decimal("1.50"), "activo": True, "fecha": stamp, "nota": None,
                "horas": 2.5, "cantidad": 2, "nombre": "ñandú"}
    same = {"precio": Decimal("1.5"), "activo": True, "fecha": stamp, "nota": None,
            "horas": 2.5, "cantidad": 2, "nombre": "ñandú"}
    assert value_differences("t[id=1]", expected, same) == []  # Decimal("1.50") == Decimal("1.5")

    changes = {
        "precio": Decimal("1.51"), "activo": False, "fecha": stamp.replace(microsecond=123457),
        "nota": "", "horas": 2.5000001, "cantidad": 3, "nombre": "ñandu",
    }
    for column, value in changes.items():
        found = value_differences("t[id=1]", expected, {**same, column: value})
        assert len(found) == 1 and found[0].startswith(f"t[id=1].{column}:"), (column, found)

    # Mismo valor numérico, otro tipo de Python: el modelo adaptado cambió de tipo de columna.
    assert value_differences("t", {"precio": Decimal("1.50")}, {"precio": 1.5})
    assert value_differences("t", {"activo": True}, {"activo": 1})
    assert value_differences("t", {"cantidad": 2}, {"cantidad": Decimal(2)})
    assert value_differences("t", {"nombre": "x"}, {})  # el modelo no tiene la columna


def test_harness_generated_rows_are_accepted_by_postgres_and_round_trip(postgres_server):
    """
    Los generadores de filas producen valores que PostgreSQL acepta (sin violar longitudes,
    unicidad, nulabilidad ni claves foráneas) y que vuelven iguales: base creada a mano con
    `metadata.create_all` desde la copia local de los modelos. `HARNESS_ROW_MAX_EXAMPLES` ejemplos
    más la fila típica y la mínima; cada ejemplo deja las tablas vacías.
    """
    with fresh_database(postgres_server) as url:
        classes = create_harness_schema(url)
        with session_factory(url) as factory:
            @settings(max_examples=HARNESS_ROW_MAX_EXAMPLES, deadline=None,
                      suppress_health_check=[HealthCheck.too_slow])
            @example(row_set=typical_reference_rows())
            @example(row_set=minimal_reference_rows())
            @given(row_set=reference_row_sets())
            def check(row_set):
                try:
                    differences = round_trip(factory, classes, row_set)
                finally:
                    truncate_all(url)
                assert not differences, "\n".join(differences)

            check()
        assert row_counts(url) == {table: 0 for table in REFERENCE_TABLES}


_MUTATIONS = [
    pytest.param("servicios", "precio_base",
                 "UPDATE servicios SET precio_base = precio_base + 0.01", id="numeric"),
    pytest.param("ordenes_trabajo", "fecha_ingreso",
                 "UPDATE ordenes_trabajo SET fecha_ingreso = fecha_ingreso + interval '1 microsecond'",
                 id="datetime-un-microsegundo"),
    pytest.param("clientes", "activo", "UPDATE clientes SET activo = NOT activo", id="boolean"),
    pytest.param("clientes", "nombre", "UPDATE clientes SET nombre = nombre || 'x'", id="string"),
    pytest.param("ordenes_trabajo", "descripcion_problema",
                 "UPDATE ordenes_trabajo SET descripcion_problema = descripcion_problema || ' '",
                 id="text-espacio-final"),
    pytest.param("servicios", "tiempo_estimado_horas",
                 "UPDATE servicios SET tiempo_estimado_horas = tiempo_estimado_horas + 0.000001",
                 id="float"),
    pytest.param("detalles_orden", "cantidad",
                 "UPDATE detalles_orden SET cantidad = cantidad + 1", id="integer"),
    pytest.param("ordenes_trabajo", "notas_tecnico",
                 "UPDATE ordenes_trabajo SET notas_tecnico = NULL", id="valor-a-null"),
    pytest.param("detalles_orden", None, "DELETE FROM detalles_orden", id="fila-ausente"),
    pytest.param("servicios", None,
                 "INSERT INTO servicios (id, nombre, precio_base, categoria, activo) "
                 "VALUES (999, 'extra', 0, 'otro', true)", id="fila-de-mas"),
]


@pytest.mark.parametrize("table,column,mutation", _MUTATIONS)
def test_harness_round_trip_flags_a_change_made_after_the_insert(pg_database, table, column,
                                                                 mutation):
    """
    Control de no vacuidad de la ida y vuelta: con las filas típicas insertadas por los modelos
    locales, la lectura es igual; tras alterar un valor (o borrar o añadir una fila) con SQL directo,
    la comparación lo marca y solo marca eso.
    """
    classes = create_harness_schema(pg_database)
    row_set = typical_reference_rows()
    ids = {row.table: row.primary_key for row in row_set.rows}
    with session_factory(pg_database) as factory:
        insert_rows(factory, classes, row_set)
        assert read_differences(factory, classes, row_set) == []  # sin alterar: igual
        execute(pg_database, mutation)
        differences = read_differences(factory, classes, row_set)
    assert differences, f"la comparación no marcó la alteración: {mutation}"
    prefix = f"{table}[id={ids[table]}].{column}" if column else table
    assert all(line.startswith(prefix) for line in differences), differences
    if column:
        assert len(differences) == 1, differences


# ---------------------------------------------------------------------------
# PRUEBAS DEL SKILL DE LA TAREA 7.8 (rojo hasta la tarea 7.14)
# ---------------------------------------------------------------------------

def test_every_adapted_model_round_trips_a_typical_row(generated_reference, pg_database):
    """
    R6.6: sobre la base creada con la revisión inicial de Alembic, cada modelo adaptado recibe una
    fila con valores válidos para cada tipo de columna (respetando las claves foráneas); consultada
    con una sesión nueva a través del modelo adaptado, cada columna vale lo mismo que lo insertado.
    Se prueban la fila típica (todas las columnas dadas) y la mínima (solo lo obligatorio: el resto
    toma el valor por defecto del modelo o NULL).
    """
    require_environment(generated_reference)
    run_alembic(generated_reference.alembic_dir, pg_database, "upgrade", "head")

    with adapted_models(generated_reference) as classes:
        assert set(classes) == REFERENCE_TABLES, (
            f"los modelos adaptados son {sorted(classes)} y el monolito tiene "
            f"{sorted(REFERENCE_TABLES)}")
        with session_factory(pg_database) as factory:
            for label, row_set in (("típica", typical_reference_rows()),
                                   ("mínima", minimal_reference_rows())):
                assert row_set.tables == REFERENCE_TABLES  # al menos una fila por modelo
                try:
                    differences = round_trip(factory, classes, row_set)
                finally:
                    truncate_all(pg_database)
                assert not differences, f"fila {label}:\n" + "\n".join(differences)


def test_property_12_rows_round_trip_through_the_adapted_models(generated_reference,
                                                                postgres_server):
    """
    Feature: skills-anteproyecto-compliance, Property 12: ida y vuelta de filas en los modelos
    adaptados. Para todo conjunto de filas válidas de los cinco modelos (valores de cada tipo de
    columna, longitudes máximas, NULL, valores por defecto y claves foráneas hacia filas que existen,
    de `generators.reference_row_sets()`), insertarlas con los modelos adaptados, confirmar y leerlas
    con una sesión nueva da en cada columna un valor igual (y del mismo tipo) al insertado.
    `ROW_PROPERTY_MAX_EXAMPLES = 25` ejemplos (mínimo de la tarea 7.8, R26.4), acotados por el costo
    de la base real, más la fila típica y la mínima como `@example`. La base se crea y se migra una
    sola vez; cada ejemplo confirma sus filas y las borra con `TRUNCATE` al terminar, de modo que no
    queda ningún dato (se comprueba al final). Sin PostgreSQL_Prueba se omite con el motivo de R7.9
    (R6.8).

    **Validates: Requirements 6.6**
    """
    require_environment(generated_reference)  # sin entorno generado no hay modelos que importar

    with fresh_database(postgres_server) as url:
        run_alembic(generated_reference.alembic_dir, url, "upgrade", "head")
        with adapted_models(generated_reference) as classes, session_factory(url) as factory:
            assert set(classes) == REFERENCE_TABLES, f"modelos adaptados: {sorted(classes)}"

            @settings(max_examples=ROW_PROPERTY_MAX_EXAMPLES, deadline=None,
                      suppress_health_check=[HealthCheck.too_slow])
            @example(row_set=typical_reference_rows())
            @example(row_set=minimal_reference_rows())
            @given(row_set=reference_row_sets())
            def check(row_set):
                try:
                    differences = round_trip(factory, classes, row_set)
                finally:
                    truncate_all(url)
                assert not differences, "\n".join(differences)

            check()
        assert row_counts(url) == {table: 0 for table in REFERENCE_TABLES}, \
            "la prueba dejó datos en la base"


# ===========================================================================================
# Tarea 7.9: equivalencia de `strftime` con SQLite (R6.7, R6.8; Propiedad 13)
# ===========================================================================================
#
# `reportes/routes.py` (líneas 141-157) agrupa los ingresos con
# `func.strftime(formato_fecha, OrdenTrabajo.fecha_completado)` y suma `OrdenTrabajo.total`, con tres
# formatos: `%Y-%m`, `%Y-%W` y `%Y-%m-%d`. Estas pruebas ejecutan esa consulta sobre SQLite en memoria
# y la expresión PostgreSQL que indica el informe del Skill (`sql-portability-report.json`, C02.2;
# R6.7: "el reemplazo PostgreSQL que el informe indica") sobre PostgreSQL_Prueba, con las mismas
# filas, y comparan los conjuntos exactos de (período, conteo, suma).
#
# Decisiones del arnés:
#
#   * Origen de la expresión: el informe que escribe el generador (formato de design.md, "Informe de
#     portabilidad SQL": `patterns[].formats[] = {"format", "postgres"}` con el marcador `{col}`; se
#     admite también `<col>`, el de la tabla de D-12). No se importa `translate_format`: el
#     requisito habla del informe y esa es la salida que ve el desarrollador. La tarea 7.6 prueba
#     `translate_format` y el informe por separado; aquí solo se consume el informe. Sin informe
#     (hoy, hasta la tarea 7.13) la prueba falla con un mensaje que nombra el archivo ausente.
#   * Tabla de PostgreSQL: `ordenes_trabajo` con solo `id`, `fecha_completado` y `total`, creada con
#     `metadata.create_all` desde el mismo modelo mínimo que se usa en SQLite (`fecha_completado`
#     `DateTime`, `total` `Numeric(10, 2)`, como en `monolith/app/models/orden_trabajo.py`; un control
#     lo comprueba). No usa la revisión de Alembic: así esta prueba depende solo del informe
#     (tarea 7.13) y no de la tarea 7.14. Es una diferencia con la nota de `ITERACION_SKILL_02.md`
#     (fila 8), que anticipaba la tarea 7.14 para `test_s02_postgres.py`: R6.7 no exige la base
#     creada con la revisión inicial, a diferencia de R6.6.
#   * Consulta de SQLite: la de `routes.py` sin el filtro de `estado` ni de rango de fechas (el
#     modelo mínimo no tiene `estado`): `session.query(func.strftime(formato, fecha_completado)
#     .label('periodo'), func.count(id), func.sum(total)).group_by('periodo').order_by('periodo')`.
#   * Redondeo de la suma de SQLite: `SUM` suma `REAL` (coma flotante), por ejemplo 0.10 + 0.20 da
#     0.30000000000000004. SQLAlchemy ya entrega `Decimal` con 2 decimales (el tipo `Numeric(10, 2)`
#     formatea con `%.2f`), pero la prueba no depende de eso: `to_cents` pasa el valor por `str` y lo
#     redondea a centavos (`ROUND_HALF_UP`). El error de coma flotante de unas decenas de sumandos
#     de hasta 10^8 es del orden de 10^-7, muy inferior a medio centavo, de modo que el redondeo
#     recupera la suma exacta. PostgreSQL suma `numeric` exacto y no se redondea.
#   * Las seis fechas de la tarea: 2023-01-01, 2024-01-01, 2024-01-07, 2024-01-08, 2024-12-31 y una
#     de mitad de año (2023-07-02). El 1 de enero de 2023 es domingo y el de 2024 es lunes. Cuando el
#     1 de enero cae en lunes, `%W` de SQLite y `WW` de PostgreSQL coinciden todo el año (ambos dan
#     `floor((día_del_año - 1) / 7) + 1`), de modo que las cuatro fechas de 2024 NO distinguen las dos
#     numeraciones; las que sí las distinguen son las de 2023 (domingo = primer día del año: SQLite
#     da `2023-00` y `2023-26`, `WW` da `2023-01` y `2023-27`). Por eso la fecha de mitad de año es un
#     domingo de 2023: ejercita la diferencia fuera de enero. (El texto de la tarea cita 2024-01-01
#     y 2024-12-31 como ejemplos de diferencia; con SQLite 3.45.1 y PostgreSQL 15.4 no lo son.)
#   * Horas del día: de 00:00:00 a 23:59:59.999. SQLite 3.45.1 redondea las fracciones de segundo al
#     milisegundo, de modo que `23:59:59.999999` pasa al día siguiente; PostgreSQL no. Esa franja
#     (los últimos 0,5 ms del día) queda fuera de los datos porque la diferencia es del motor, no de
#     la expresión del informe (ver `LAST_MILLISECOND`).
#
# Dos clases de pruebas:
#   `test_harness_*`   CONTROLES DEL ARNÉS (pasan hoy, no dependen del Skill): la consulta de SQLite
#                      da los períodos calculados a mano, el comparador marca cualquier diferencia, el
#                      modelo mínimo tiene las columnas del monolito, los generadores llegan a los
#                      límites, y la sustitución ingenua `to_char(c, 'YYYY-WW')` NO coincide con
#                      SQLite (prueba de contraste, con PostgreSQL real).
#   el resto           PRUEBAS DEL SKILL (rojo hasta la tarea 7.13): consumen el informe.

REPORT_NAME = "sql-portability-report.json"

#: Los tres formatos de `formato_fecha` en `reportes/routes.py` (líneas 141-146).
STRFTIME_FORMATS = ("%Y-%m", "%Y-%W", "%Y-%m-%d")
_FORMAT_IDS = ("mes", "semana", "dia")

#: La columna sobre la que `reportes/routes.py` agrupa.
STRFTIME_COLUMN = "fecha_completado"

#: Marcadores de columna del informe: `{col}` (JSON de design.md) y `<col>` (tabla de D-12).
COLUMN_PLACEHOLDERS = ("{col}", "<col>")

#: La sustitución ingenua de `%W` que D-12 descarta. Solo se usa en la prueba de contraste.
NAIVE_WEEK_EXPRESSION = "to_char({col}, 'YYYY-WW')"

#: Ejemplos de Hypothesis de la Propiedad 13 (mínimo 20 según la tarea 7.9). Cada ejemplo inserta de
#: 1 a 8 filas, ejecuta las tres consultas en PostgreSQL y vacía la tabla: es barato, de modo que
#: la cota (40) queda por encima del mínimo; los `@example` fijos se ejecutan además de estos.
STRFTIME_PROPERTY_MAX_EXAMPLES = 40

_CENT = Decimal("0.01")
_FIRST_YEAR, _LAST_YEAR = 1990, 2100

MIDNIGHT = time(0, 0, 0)

#: Última milésima de segundo del día. SQLite 3.45.1 redondea las fracciones de segundo al
#: milisegundo más cercano: `strftime('%Y-%m-%d', '2024-12-31 23:59:59.999999')` da `2025-01-01`,
#: mientras que PostgreSQL trunca y deja la fila en el 31 de diciembre. Es una diferencia entre
#: motores ajena a la expresión del informe (afecta solo a las filas de los últimos 0,5 ms del
#: día, y su tratamiento puede variar entre versiones de SQLite), de modo que los datos de la
#: prueba no entran en esa franja: la hora más tardía es 23:59:59.999 (`_clamp_clock`).
LAST_MILLISECOND = time(23, 59, 59, 999000)
_SQLITE_ROUNDING_GAP = time(23, 59, 59, 999500)


@dataclass(frozen=True)
class CompletedOrder:
    """Una fila de `ordenes_trabajo` para el informe de ingresos: `fecha_completado` y `total`."""
    completed_at: datetime
    total: Decimal


def _order(day: date, clock: time, total: str) -> CompletedOrder:
    return CompletedOrder(datetime.combine(day, clock), Decimal(total))


#: Las seis fechas de la tarea 7.9, con dos filas en algunas para ejercitar conteos y sumas con
#: centavos (0.10 + 0.20), y las horas límite del día (00:00:00 y 23:59:59.999).
FIXED_ORDERS = (
    _order(date(2023, 1, 1), MIDNIGHT, "10.10"),
    _order(date(2023, 1, 1), LAST_MILLISECOND, "20.20"),
    _order(date(2024, 1, 1), MIDNIGHT, "0.10"),
    _order(date(2024, 1, 1), time(12, 30, 0, 500000), "0.20"),
    _order(date(2024, 1, 7), LAST_MILLISECOND, "33.33"),
    _order(date(2024, 1, 8), MIDNIGHT, "66.67"),
    _order(date(2024, 12, 31), LAST_MILLISECOND, "99.99"),
    _order(date(2024, 12, 31), time(8, 15, 0), "1234567.89"),
    _order(date(2023, 7, 2), time(8, 15, 0), "5.05"),
)
FIXED_DATES = tuple(sorted({order.completed_at.date() for order in FIXED_ORDERS}))

#: (período -> (conteo, suma)) de SQLite para `FIXED_ORDERS`, calculado a mano.
EXPECTED_SQLITE_PERIODS = {
    "%Y-%m": {
        "2023-01": (2, Decimal("30.30")), "2023-07": (1, Decimal("5.05")),
        "2024-01": (4, Decimal("100.30")), "2024-12": (2, Decimal("1234667.88"))},
    "%Y-%W": {
        "2023-00": (2, Decimal("30.30")), "2023-26": (1, Decimal("5.05")),
        "2024-01": (3, Decimal("33.63")), "2024-02": (1, Decimal("66.67")),
        "2024-53": (2, Decimal("1234667.88"))},
    "%Y-%m-%d": {
        "2023-01-01": (2, Decimal("30.30")), "2023-07-02": (1, Decimal("5.05")),
        "2024-01-01": (2, Decimal("0.30")), "2024-01-07": (1, Decimal("33.33")),
        "2024-01-08": (1, Decimal("66.67")), "2024-12-31": (2, Decimal("1234667.88"))},
}


# ---------------------------------------------------------------------------
# Modelo mínimo, SQLite en memoria y PostgreSQL
# ---------------------------------------------------------------------------

def strftime_model():
    """
    `(Base, OrdenTrabajo)` con solo las columnas que usa el informe de ingresos, declaradas como en
    `monolith/app/models/orden_trabajo.py`. La misma clase crea la tabla en SQLite y en PostgreSQL.
    """
    from sqlalchemy import Column, DateTime, Integer, Numeric
    from sqlalchemy.orm import declarative_base

    Base = declarative_base()

    class OrdenTrabajo(Base):
        __tablename__ = "ordenes_trabajo"
        id = Column(Integer, primary_key=True)
        fecha_completado = Column(DateTime, nullable=True)
        total = Column(Numeric(10, 2), default=0.0)

    return Base, OrdenTrabajo


def to_cents(value) -> Decimal:
    """Redondea a centavos una suma de SQLite (`REAL`): `Decimal(str(valor))` y `ROUND_HALF_UP`."""
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _add_orders(session, model, orders: Sequence[CompletedOrder]) -> None:
    session.add_all([model(id=position, fecha_completado=order.completed_at, total=order.total)
                     for position, order in enumerate(orders, start=1)])
    session.commit()


def sqlite_periods(orders: Sequence[CompletedOrder],
                   formats: Sequence[str] = STRFTIME_FORMATS) -> Dict[str, Dict[str, tuple]]:
    """
    La consulta de `reportes/routes.py` con `func.strftime` sobre una base SQLite EN MEMORIA que
    contiene `orders`. Devuelve, por formato, `{período: (conteo, suma a centavos)}`.
    """
    from sqlalchemy import create_engine, func
    from sqlalchemy.orm import Session

    base, model = strftime_model()
    engine = create_engine("sqlite://")  # en memoria
    try:
        base.metadata.create_all(engine)
        result: Dict[str, Dict[str, tuple]] = {}
        with Session(engine) as session:
            _add_orders(session, model, orders)
            for fmt in formats:
                rows = session.query(
                    func.strftime(fmt, model.fecha_completado).label("periodo"),
                    func.count(model.id).label("cantidad_ordenes"),
                    func.sum(model.total).label("total_ingresos"),
                ).group_by("periodo").order_by("periodo").all()
                result[fmt] = {row.periodo: (row.cantidad_ordenes, to_cents(row.total_ingresos))
                               for row in rows}
        return result
    finally:
        engine.dispose()


def sqlite_week_by_day(orders: Sequence[CompletedOrder]) -> Dict[date, str]:
    """`strftime('%Y-%W', fecha_completado)` de SQLite para cada día que tiene filas."""
    from sqlalchemy import create_engine, func
    from sqlalchemy.orm import Session

    base, model = strftime_model()
    engine = create_engine("sqlite://")
    try:
        base.metadata.create_all(engine)
        with Session(engine) as session:
            _add_orders(session, model, orders)
            rows = session.query(
                func.date(model.fecha_completado),
                func.strftime("%Y-%W", model.fecha_completado)).distinct().all()
        return {date.fromisoformat(day): week for day, week in rows}
    finally:
        engine.dispose()


def create_orders_schema(url: str):
    """Crea `ordenes_trabajo` (modelo mínimo) en la base `url` y devuelve su clase."""
    from sqlalchemy import create_engine
    base, model = strftime_model()
    engine = create_engine(url)
    try:
        base.metadata.create_all(engine)
    finally:
        engine.dispose()
    return model


def insert_orders(factory, model, orders: Sequence[CompletedOrder]) -> None:
    with factory() as session:
        _add_orders(session, model, orders)


def bind_column(expression: str, column: str = STRFTIME_COLUMN) -> str:
    """Sustituye el marcador de columna (`{col}` o `<col>`) de una expresión del informe."""
    assert isinstance(expression, str) and any(m in expression for m in COLUMN_PLACEHOLDERS), (
        f"la expresión PostgreSQL del informe no contiene el marcador de columna "
        f"{' ni '.join(COLUMN_PLACEHOLDERS)}: {expression!r}")
    for marker in COLUMN_PLACEHOLDERS:
        expression = expression.replace(marker, column)
    return expression


def postgres_periods(url: str, expression: str) -> Dict[str, tuple]:
    """
    Ejecuta `expression` (ya con la columna sustituida) sobre `ordenes_trabajo` agrupando por ella y
    sumando `total`: `{período: (conteo, suma)}`. La sentencia se envía sin parámetros, de modo que
    el `%` del módulo no se interpreta.
    """
    statement = (f"SELECT {expression} AS periodo, count(id) AS cantidad_ordenes, "
                 f"sum(total) AS total_ingresos FROM ordenes_trabajo GROUP BY 1 ORDER BY 1")
    return {periodo: (count, total) for periodo, count, total in query(url, statement)}


def naive_week_by_day(url: str) -> Dict[date, str]:
    """La sustitución ingenua `to_char(c, 'YYYY-WW')` de PostgreSQL para cada día que tiene filas."""
    expression = bind_column(NAIVE_WEEK_EXPRESSION)
    statement = (f"SELECT {STRFTIME_COLUMN}::date, {expression} FROM ordenes_trabajo GROUP BY 1, 2")
    return {day: week for day, week in query(url, statement)}


def period_differences(label: str, expected: Mapping[str, tuple],
                       actual: Mapping[str, tuple]) -> List[str]:
    """
    Diferencias entre `{período: (conteo, suma)}` de SQLite (`expected`) y de PostgreSQL
    (`actual`): períodos que faltan, períodos de más y conteos o sumas distintos. La igualdad es
    exacta; una lista vacía significa mismos períodos, conteos y sumas.
    """
    differences = []
    for period in sorted(set(expected) | set(actual)):
        if period not in actual:
            differences.append(f"{label}: PostgreSQL no devuelve el período {period!r} "
                               f"(SQLite: {expected[period]})")
        elif period not in expected:
            differences.append(f"{label}: PostgreSQL devuelve el período {period!r} que SQLite no "
                               f"produce ({actual[period]})")
        elif tuple(expected[period]) != tuple(actual[period]):
            differences.append(f"{label}: período {period!r}: SQLite (conteo, suma) = "
                               f"{expected[period]} y PostgreSQL = {actual[period]}")
    return differences


def report_expressions(generated: Generated) -> Dict[str, str]:
    """
    `{formato: expresión PostgreSQL}` del `sql-portability-report.json` del uso de `func.strftime`
    de `reportes/routes.py` (con el marcador de columna sin sustituir). Falla con un mensaje que
    nombra el artefacto ausente: hoy el generador no escribe el informe (tarea 7.13).
    """
    assert generated.returncode == 0, (
        f"generate_persistence.py terminó con código {generated.returncode}:\n"
        f"{generated.output_tail}")
    path = generated.out / REPORT_NAME
    assert path.is_file(), (
        f"el Skill 02 no escribe {REPORT_NAME} en la salida (R6.4, R6.7; C02.2, tarea 7.13), de "
        f"modo que no hay expresión PostgreSQL de `strftime` que probar; archivos escritos: "
        + ", ".join(sorted(p.relative_to(generated.out).as_posix()
                           for p in generated.out.rglob("*") if p.is_file())))
    report = json.loads(path.read_text(encoding="utf-8"))
    entries = [entry for entry in report.get("patterns", [])
               if entry.get("function") == "strftime"
               and str(entry.get("file", "")).replace("\\", "/").endswith("reportes/routes.py")]
    assert len(entries) == 1, (
        f"{REPORT_NAME} debe listar un solo uso de strftime en reportes/routes.py y lista "
        f"{len(entries)}")
    expressions = {item.get("format"): item.get("postgres") for item in entries[0].get("formats", [])}
    missing = [fmt for fmt in STRFTIME_FORMATS if not expressions.get(fmt)]
    assert not missing, (
        f"{REPORT_NAME} no trae la expresión PostgreSQL de los formatos {missing} "
        f"(trae: {sorted(map(str, expressions))})")
    return {fmt: expressions[fmt] for fmt in STRFTIME_FORMATS}


# ---------------------------------------------------------------------------
# Generadores de filas con fechas en los límites de año y de semana
# ---------------------------------------------------------------------------

def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def year_boundary_days(year: int) -> Dict[str, date]:
    """Etiqueta -> día, para los límites de año y de semana del año `year` (ver `completed_orders`)."""
    jan1, dec31 = date(year, 1, 1), date(year, 12, 31)
    first_monday = jan1 + timedelta(days=(7 - jan1.weekday()) % 7)
    days = {
        "1 de enero": jan1,
        "2 de enero": jan1 + timedelta(days=1),
        "primer lunes": first_monday,
        "día anterior al primer lunes": first_monday - timedelta(days=1),
        "primer domingo": jan1 + timedelta(days=(6 - jan1.weekday()) % 7),
        "último lunes": dec31 - timedelta(days=dec31.weekday()),
        "último domingo": dec31 - timedelta(days=(dec31.weekday() + 1) % 7),
        "30 de diciembre": dec31 - timedelta(days=1),
        "31 de diciembre": dec31,
    }
    if _is_leap(year):
        days["29 de febrero"] = date(year, 2, 29)
        days["1 de marzo"] = date(year, 3, 1)
    return days


@st.composite
def boundary_days(draw) -> date:
    """Un día de los límites de año y de semana de un año cualquiera entre 1990 y 2100."""
    year = draw(st.integers(_FIRST_YEAR, _LAST_YEAR))
    return draw(st.sampled_from(sorted(set(year_boundary_days(year).values()))))


_ANY_DAY = st.dates(min_value=date(_FIRST_YEAR, 1, 1), max_value=date(_LAST_YEAR, 12, 31))


def _clamp_clock(clock: time) -> time:
    """Lleva a `LAST_MILLISECOND` las horas de los últimos 0,5 ms del día (ver `LAST_MILLISECOND`)."""
    return LAST_MILLISECOND if clock >= _SQLITE_ROUNDING_GAP else clock


@st.composite
def completed_orders(draw) -> CompletedOrder:
    """
    Una orden con `fecha_completado` en un límite de año o de semana (1 y 2 de enero, primer y
    último lunes y domingo, 30 y 31 de diciembre, 29 de febrero de los bisiestos) o en un día
    cualquiera entre 1990 y 2100, a cualquier hora hasta 23:59:59.999 (con las dos horas límite del
    día), y un `total` de `Numeric(10, 2)` con centavos.
    """
    day = draw(st.one_of(boundary_days(), _ANY_DAY))
    clock = draw(st.one_of(st.sampled_from([MIDNIGHT, LAST_MILLISECOND]),
                           st.times().map(_clamp_clock)))
    total = draw(st.decimals(min_value=Decimal("0.00"), max_value=Decimal("99999999.99"), places=2))
    return CompletedOrder(datetime.combine(day, clock), total)


# ---------------------------------------------------------------------------
# CONTROLES DEL ARNÉS DE LA TAREA 7.9 (no dependen del Skill: pasan hoy)
# ---------------------------------------------------------------------------

def test_harness_sqlite_query_gives_the_hand_computed_periods_for_the_task_dates():
    """
    La consulta de SQLite sobre las filas fijas da los períodos, conteos y sumas calculados a mano
    (con la suma redondeada a centavos: 0.10 + 0.20 es 0.30000000000000004 en coma flotante), y las
    fechas son las de la tarea: un 1 de enero en domingo (2023) y otro en lunes (2024).
    """
    assert FIXED_DATES == (date(2023, 1, 1), date(2023, 7, 2), date(2024, 1, 1), date(2024, 1, 7),
                           date(2024, 1, 8), date(2024, 12, 31))
    assert date(2023, 1, 1).weekday() == 6 and date(2024, 1, 1).weekday() == 0
    assert date(2023, 7, 2).weekday() == 6  # domingo de mitad de año
    assert 0.10 + 0.20 != 0.30  # la coma flotante no suma centavos exactos
    assert sqlite_periods(FIXED_ORDERS) == EXPECTED_SQLITE_PERIODS
    assert to_cents(0.10 + 0.20) == Decimal("0.30")
    assert to_cents(Decimal("33.63")) == Decimal("33.63")
    assert to_cents(0.285) == Decimal("0.29")  # str(0.285) es '0.285': medio centavo sube


def test_harness_period_comparison_flags_any_difference():
    """El comparador marca un período que falta, uno de más, un conteo distinto y un centavo de diferencia."""
    expected = {"2024-01": (3, Decimal("33.63")), "2024-02": (1, Decimal("66.67"))}
    assert period_differences("t", expected, dict(expected)) == []
    assert period_differences("t", expected, {**expected, "2024-01": (3, Decimal("33.630"))}) == []

    cases = {
        "falta": {"2024-01": expected["2024-01"]},
        "de más": {**expected, "2024-03": (1, Decimal("1.00"))},
        "conteo": {**expected, "2024-01": (4, Decimal("33.63"))},
        "un centavo": {**expected, "2024-02": (1, Decimal("66.68"))},
        "otro período": {"2024-01": expected["2024-01"], "2024-53": expected["2024-02"]},
    }
    for name, actual in cases.items():
        found = period_differences("t", expected, actual)
        assert found and all(line.startswith("t: ") for line in found), (name, found)


def test_harness_minimal_model_has_the_columns_of_the_monolith_order_model():
    """`id`, `fecha_completado` y `total` del modelo mínimo tienen la forma de las del monolito."""
    base, _ = strftime_model()
    real = monolith_column_shapes()["ordenes_trabajo"]
    minimal = shape_from_metadata(base.metadata)["ordenes_trabajo"]
    assert set(minimal) == {"id", "fecha_completado", "total"}
    for column, shape in minimal.items():
        assert shape == real[column], f"ordenes_trabajo.{column} difiere del modelo del monolito"
    assert minimal["fecha_completado"][0] == rowgen.DATETIME
    assert minimal["total"][:4] == (rowgen.NUMERIC, 0, 10, 2)


def test_harness_strftime_generators_reach_year_and_week_boundaries():
    """
    No vacuidad de la Propiedad 13: Hypothesis produce órdenes en el 1 de enero y el 31 de
    diciembre, el primer y el último lunes y domingo del año, el 29 de febrero, años cuyo 1 de enero
    cae en cada uno de los siete días de la semana, las dos horas límite del día, centavos y
    varias órdenes en un mismo día. Sin esos casos la propiedad no ejercitaría lo que importa.
    """
    covered: Set[str] = set()

    def collect(orders):
        assert all(order.completed_at.time() < _SQLITE_ROUNDING_GAP for order in orders), \
            "un dato cae en los últimos 0,5 ms del día, donde SQLite redondea al día siguiente"
        days = [order.completed_at.date() for order in orders]
        for day in days:
            covered.update(f"límite: {label}" for label, value
                           in year_boundary_days(day.year).items() if value == day)
            covered.add(f"1 de enero en día {date(day.year, 1, 1).weekday()}")
            covered.add("bisiesto" if _is_leap(day.year) else "no bisiesto")
        covered.update(f"hora: {order.completed_at.time()}" for order in orders
                       if order.completed_at.time() in (MIDNIGHT, LAST_MILLISECOND))
        if any(order.total % 1 != 0 for order in orders):
            covered.add("total con centavos")
        if len(days) != len(set(days)):
            covered.add("varias órdenes el mismo día")

    # Solo la fase de generación y de forma determinista (como en la tarea 7.8): basta saber que,
    # con estos ejemplos, cada caso aparece al menos una vez.
    @settings(max_examples=300, deadline=None, database=None, derandomize=True,
              phases=[Phase.generate], suppress_health_check=list(HealthCheck))
    @given(orders=st.lists(completed_orders(), min_size=1, max_size=8))
    def explore(orders):
        collect(orders)

    explore()
    wanted = {f"límite: {label}" for label in year_boundary_days(2024)}  # incluye 29 de febrero
    wanted |= {f"1 de enero en día {weekday}" for weekday in range(7)}
    wanted |= {"bisiesto", "no bisiesto", f"hora: {MIDNIGHT}", f"hora: {LAST_MILLISECOND}",
               "total con centavos", "varias órdenes el mismo día"}
    missing = sorted(wanted - covered)
    assert not missing, f"los generadores nunca produjeron, en 300 ejemplos: {missing}"


def test_harness_naive_to_char_yyyy_ww_differs_from_sqlite_on_the_task_dates(postgres_server):
    """
    Prueba de contraste (R6.7, D-12): la sustitución ingenua `to_char(c, 'YYYY-WW')` NO coincide con
    `strftime('%Y-%W', c)` de SQLite para las fechas de la tarea, de modo que el conjunto de datos
    ejercita la diferencia. No depende del Skill: usa la expresión ingenua literal contra
    PostgreSQL real. SQLite numera las semanas desde el primer lunes (el 1 de enero de 2023, un
    domingo, es la semana `00`); `WW` cuenta bloques de 7 días desde el 1 de enero (`01`). En 2024
    el 1 de enero es lunes y ambas numeraciones coinciden, por lo que las fechas de 2024 no
    difieren: las que difieren son las de 2023 (el 1 de enero y el domingo de mitad de año).
    """
    expected_week = sqlite_periods(FIXED_ORDERS, ["%Y-%W"])["%Y-%W"]
    with fresh_database(postgres_server) as url:
        model = create_orders_schema(url)
        with session_factory(url) as factory:
            insert_orders(factory, model, FIXED_ORDERS)
        grouped = postgres_periods(url, bind_column(NAIVE_WEEK_EXPRESSION))
        naive_by_day = naive_week_by_day(url)

    sqlite_by_day = sqlite_week_by_day(FIXED_ORDERS)
    assert set(sqlite_by_day) == set(naive_by_day) == set(FIXED_DATES)
    differing = [day for day in FIXED_DATES if sqlite_by_day[day] != naive_by_day[day]]
    assert differing == [date(2023, 1, 1), date(2023, 7, 2)], (
        f"SQLite {sqlite_by_day} y la sustitución ingenua {naive_by_day}")
    assert (sqlite_by_day[date(2023, 1, 1)], naive_by_day[date(2023, 1, 1)]) == ("2023-00", "2023-01")
    assert (sqlite_by_day[date(2023, 7, 2)], naive_by_day[date(2023, 7, 2)]) == ("2023-26", "2023-27")
    assert all(sqlite_by_day[day] == naive_by_day[day] for day in FIXED_DATES if day.year == 2024)

    # Agrupadas, las filas caen en períodos distintos: al menos uno falta y al menos uno sobra.
    differences = period_differences("%Y-%W ingenuo", expected_week, grouped)
    assert any("no devuelve el período '2023-00'" in line for line in differences), differences
    assert any("devuelve el período '2023-01'" in line for line in differences), differences
    assert grouped != expected_week


# ---------------------------------------------------------------------------
# PRUEBAS DEL SKILL DE LA TAREA 7.9 (rojo hasta la tarea 7.13)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", STRFTIME_FORMATS, ids=_FORMAT_IDS)
def test_strftime_replacement_matches_sqlite_on_the_task_dates(generated_reference, postgres_server,
                                                               fmt):
    """
    R6.7: la expresión PostgreSQL que el informe indica para cada formato de `reportes/routes.py`,
    ejecutada sobre filas de `OrdenTrabajo` con `fecha_completado` el 2023-01-01, 2024-01-01,
    2024-01-07, 2024-01-08, 2024-12-31 y un domingo de mitad de año (2023-07-02), devuelve los mismos
    períodos, conteos y sumas que `func.strftime` sobre SQLite en memoria con las mismas filas. La
    suma de SQLite se redondea a centavos (`to_cents`); la de PostgreSQL es exacta.
    """
    expression = bind_column(report_expressions(generated_reference)[fmt])
    expected = sqlite_periods(FIXED_ORDERS, [fmt])[fmt]
    assert expected == EXPECTED_SQLITE_PERIODS[fmt]  # el lado de SQLite es el calculado a mano

    with fresh_database(postgres_server) as url:
        model = create_orders_schema(url)
        with session_factory(url) as factory:
            insert_orders(factory, model, FIXED_ORDERS)
        actual = postgres_periods(url, expression)

    differences = period_differences(fmt, expected, actual)
    assert not differences, f"expresión del informe: {expression}\n" + "\n".join(differences)


def test_property_13_strftime_replacement_is_equivalent_to_sqlite(generated_reference,
                                                                  postgres_server):
    """
    Feature: skills-anteproyecto-compliance, Property 13: el reemplazo de `strftime` es equivalente
    a SQLite. Para todo conjunto de 1 a 8 órdenes con `fecha_completado` (límites de año y de
    semana: 1 de enero, 31 de diciembre, primer y último lunes y domingo del año, 29 de febrero de
    años bisiestos, y días cualquiera entre 1990 y 2100, a cualquier hora hasta las 23:59:59.999) y `total` de
    `Numeric(10, 2)`, y para cada uno de los tres formatos de `reportes/routes.py`, la expresión
    PostgreSQL del informe devuelve los mismos períodos, conteos y sumas que `func.strftime` sobre
    SQLite en memoria con las mismas filas (suma de SQLite redondeada a centavos).
    `STRFTIME_PROPERTY_MAX_EXAMPLES = 40` ejemplos (mínimo 20 de la tarea 7.9), más un `@example` con
    las seis fechas de la tarea. La base se crea una vez; cada ejemplo inserta sus filas y las
    borra con `TRUNCATE` al terminar, de modo que no queda ningún dato (se comprueba al final).

    **Validates: Requirements 6.7**
    """
    expressions = {fmt: bind_column(expression)
                   for fmt, expression in report_expressions(generated_reference).items()}

    with fresh_database(postgres_server) as url:
        model = create_orders_schema(url)
        with session_factory(url) as factory:
            @settings(max_examples=STRFTIME_PROPERTY_MAX_EXAMPLES, deadline=None,
                      suppress_health_check=[HealthCheck.too_slow])
            @example(orders=list(FIXED_ORDERS))
            @given(orders=st.lists(completed_orders(), min_size=1, max_size=8))
            def check(orders):
                try:
                    insert_orders(factory, model, orders)
                    expected = sqlite_periods(orders)
                    for fmt in STRFTIME_FORMATS:
                        differences = period_differences(
                            fmt, expected[fmt], postgres_periods(url, expressions[fmt]))
                        assert not differences, (
                            f"expresión del informe para {fmt}: {expressions[fmt]}\n"
                            + "\n".join(differences))
                finally:
                    truncate_all(url)

            check()
        assert row_counts(url) == {"ordenes_trabajo": 0}, "la prueba dejó datos en la base"
