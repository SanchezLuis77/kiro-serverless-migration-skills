"""Constructor de Entornos de MET-1 (tarea 22.6; R20.6, R20.11, R20.12, R20.13).

`EnvironmentBuilder` prepara cada ejecucion en una base nueva de PostgreSQL_Prueba y garantiza el aislamiento:

1. Una base por ejecucion: `entorno_<tratamiento>_<entorno>_<variante>_<id>`, creada desde `template0`.
2. Con esquema (T3 en el Entorno_Entregado; ambos tratamientos en el Entorno_Comun): `upgrade head` con la carpeta
   `alembic/` de la salida del Skill 02, copiada byte a byte y sin editar (se registra `alembic_revision_sha256`), y
   despues los datos de partida (`functional-seed.json`) con SQLAlchemy Core.
3. Sin esquema (Baseline en el Entorno_Entregado): no ejecuta ninguna sentencia y comprueba que el catalogo no tiene
   tablas, secuencias ni tipos propios; si los tiene, aborta la ejecucion (`EnvironmentAborted`).
4. `schema_fingerprint`: SHA-256 del catalogo canonico (tablas, columnas con tipo y nulabilidad, claves primarias y
   foraneas, ordenadas).
5. Una base por caso: `CREATE DATABASE caso_... TEMPLATE <base de la ejecucion>`, que se elimina al terminar el caso.

El modulo no edita el esquema, la revision ni los datos entre tratamientos.
"""
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import functional_cases as fc  # noqa: E402
import functional_seed  # noqa: E402

TREATMENTS = ("baseline", "t3")
ENVIRONMENTS = ("entregado", "comun")
VARIANTS = ("with_declared_corrections", "as_delivered")
BOOKKEEPING_TABLES = ("alembic_version",)
ALEMBIC_TIMEOUT_SECONDS = 180
REVISION_FILE = Path("versions") / "0001_initial.py"

_TABLES_SQL = """
SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%%'
ORDER BY 1"""
_SEQUENCES_SQL = _TABLES_SQL.replace("('r', 'p')", "('S')")
_TYPES_SQL = """
SELECT n.nspname || '.' || t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
LEFT JOIN pg_class c ON c.oid = t.typrelid
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%%'
AND (t.typtype IN ('e', 'd', 'r', 'm') OR (t.typtype = 'c' AND c.relkind = 'c')) ORDER BY 1"""
_COLUMNS_SQL = """
SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull
FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p') AND n.nspname = 'public'
AND c.relname <> 'alembic_version' ORDER BY 1, 2"""
_KEYS_SQL = """
SELECT c.relname, con.contype,
  (SELECT array_agg(att.attname ORDER BY att.attname) FROM pg_attribute att
    WHERE att.attrelid = con.conrelid AND att.attnum = ANY (con.conkey)),
  fc.relname,
  (SELECT array_agg(att.attname ORDER BY att.attname) FROM pg_attribute att
    WHERE att.attrelid = con.confrelid AND att.attnum = ANY (con.confkey))
FROM pg_constraint con JOIN pg_class c ON c.oid = con.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_class fc ON fc.oid = con.confrelid
WHERE con.contype IN ('p', 'f') AND n.nspname = 'public' AND c.relname <> 'alembic_version' ORDER BY 1, 2, 3"""


class EnvironmentAborted(Exception):
    """El Entorno no quedo como exige el procedimiento: la ejecucion no se mide ni se cuenta (R20.13)."""


def has_schema(treatment: str, environment: str) -> bool:
    """Solo el Baseline en su Entorno_Entregado recibe una base sin tablas ni datos (R20.13)."""
    if treatment not in TREATMENTS or environment not in ENVIRONMENTS:
        raise ValueError(f"tratamiento o Entorno desconocido: {treatment}/{environment}")
    return environment == "comun" or treatment == "t3"


def _engine(url: str):
    import sqlalchemy as sa

    return sa.create_engine(url, poolclass=sa.pool.NullPool)


def query(url: str, statement: str) -> List[tuple]:
    import sqlalchemy as sa

    engine = _engine(url)
    try:
        with engine.connect() as connection:
            return [tuple(row) for row in connection.execute(sa.text(statement.replace("%%", "%")))]
    finally:
        engine.dispose()


def catalog_objects(url: str) -> Dict[str, List[str]]:
    """Tablas, secuencias y tipos propios (fuera de `pg_catalog` e `information_schema`)."""
    return {"tables": [row[0] for row in query(url, _TABLES_SQL)],
            "sequences": [row[0] for row in query(url, _SEQUENCES_SQL)],
            "types": [row[0] for row in query(url, _TYPES_SQL)]}


def public_tables(url: str) -> List[str]:
    return [name.split(".", 1)[1] for name in catalog_objects(url)["tables"]
            if name.startswith("public.") and name.split(".", 1)[1] not in BOOKKEEPING_TABLES]


def describe_schema(url: str) -> Dict[str, Any]:
    """Descripcion canonica del esquema `public`: columnas con tipo y nulabilidad, claves primarias y foraneas."""
    tables: Dict[str, Dict[str, list]] = {name: {"columns": [], "primary_key": [], "foreign_keys": []}
                                          for name in public_tables(url)}
    for table, column, column_type, not_null in query(url, _COLUMNS_SQL):
        tables[table]["columns"].append([column, column_type, bool(not_null)])
    for table, kind, columns, referenced, referenced_columns in query(url, _KEYS_SQL):
        if kind == "p":
            tables[table]["primary_key"] = sorted(columns)
        else:
            tables[table]["foreign_keys"].append([sorted(columns), referenced, sorted(referenced_columns)])
    for description in tables.values():
        description["foreign_keys"].sort()
    return {"tables": tables}


def schema_fingerprint(url: str) -> str:
    text = json.dumps(describe_schema(url), sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def assert_empty_database(url: str) -> None:
    """Un Entorno sin esquema no puede tener tablas, secuencias ni tipos propios; si los tiene, se aborta."""
    found = {kind: names for kind, names in catalog_objects(url).items() if names}
    if found:
        raise EnvironmentAborted("la base del Entorno sin esquema no esta vacia: " + json.dumps(found))


def find_alembic_dir(root: Path) -> Path:
    """Carpeta `alembic/` de la salida de T3: la que tiene `alembic.ini`, `env.py` y `versions/0001_initial.py`."""
    found = sorted(path.parent.parent for path in Path(root).rglob("0001_initial.py")
                   if path.parent.name == "versions" and (path.parent.parent / "alembic.ini").is_file()
                   and (path.parent.parent / "env.py").is_file() and "__pycache__" not in path.parts)
    if len(found) != 1:
        raise EnvironmentAborted(f"se esperaba una carpeta de Alembic en {root} y hay {len(found)}")
    return found[0]


def reset_sequences(connection: Any, tables: Mapping[str, Any]) -> None:
    """Deja cada secuencia de clave primaria despues del mayor id cargado, para que las altas no choquen."""
    import sqlalchemy as sa

    for name, table in tables.items():
        keys = list(table.primary_key.columns)
        if len(keys) != 1:
            continue
        sequence = connection.execute(sa.text("SELECT pg_get_serial_sequence(:table, :column)"),
                                      {"table": name, "column": keys[0].name}).scalar()
        if sequence:
            connection.execute(sa.text(
                f'SELECT setval(:sequence, COALESCE((SELECT MAX("{keys[0].name}") FROM "{name}"), 1), '
                f'(SELECT MAX("{keys[0].name}") IS NOT NULL FROM "{name}"))'), {"sequence": sequence})


@dataclass
class PreparedRun:
    """Una ejecucion preparada: su base y como quedo (`database` es el bloque que guarda el resultado)."""
    name: str
    url: str
    treatment: str
    environment: str
    variant: str
    database: Dict[str, Any] = field(default_factory=dict)


class EnvironmentBuilder:
    def __init__(self, server: Any, seed: Mapping[str, Any], alembic_dir: Optional[Path] = None,
                 run_id: Optional[str] = None):
        self.server = server
        self.seed = seed
        self.alembic_dir = Path(alembic_dir) if alembic_dir is not None else None
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self._runs: List[PreparedRun] = []
        self._cases = 0
        self._workdir = Path(tempfile.mkdtemp(prefix="met1-entornos-"))

    def database_name(self, treatment: str, environment: str, variant: str) -> str:
        return f"entorno_{treatment}_{environment}_{variant}_{self.run_id}"

    def prepare(self, treatment: str, environment: str, variant: str) -> PreparedRun:
        name = self.database_name(treatment, environment, variant)
        url = self.server.create_database(name, template="template0")
        run = PreparedRun(name, url, treatment, environment, variant)
        self._runs.append(run)
        if not has_schema(treatment, environment):
            assert_empty_database(url)
            run.database = {"has_schema": False, "alembic_revision_sha256": None, "seed_loaded": False,
                            "schema_fingerprint": schema_fingerprint(url), "tables": 0}
            return run
        if self.alembic_dir is None:
            raise EnvironmentAborted("falta la carpeta de Alembic de la salida del Skill 02")
        revision = self._apply_alembic(url, run)
        self._load_seed(url)
        run.database = {"has_schema": True, "alembic_revision_sha256": revision, "seed_loaded": True,
                        "schema_fingerprint": schema_fingerprint(url), "tables": len(public_tables(url))}
        return run

    def _apply_alembic(self, url: str, run: PreparedRun) -> str:
        source = self.alembic_dir / REVISION_FILE
        copy = self._workdir / run.name / "alembic"
        shutil.copytree(self.alembic_dir, copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if (copy / REVISION_FILE).read_bytes() != source.read_bytes():
            raise EnvironmentAborted("la revision copiada no es identica a la de la salida de T3")
        environment = {key: value for key, value in os.environ.items() if key != "POSTGRES_TEST_URL"}
        environment.update({"DATABASE_URL": url, "PYTHONDONTWRITEBYTECODE": "1"})
        done = subprocess.run([sys.executable, "-m", "alembic", "-c", str(copy / "alembic.ini"), "upgrade", "head"],
                              cwd=str(copy), env=environment, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=ALEMBIC_TIMEOUT_SECONDS)
        if done.returncode != 0:
            raise EnvironmentAborted("`alembic upgrade head` fallo: " + (done.stdout + done.stderr)[-1200:])
        return fc.file_sha256(source)

    def _load_seed(self, url: str) -> None:
        import sqlalchemy as sa

        engine = _engine(url)
        try:
            metadata = sa.MetaData()
            metadata.reflect(bind=engine, only=list(self.seed["load_order"]))
            with engine.begin() as connection:
                functional_seed.load_seed(connection, metadata.tables, self.seed)
                reset_sequences(connection, metadata.tables)
        finally:
            engine.dispose()

    @contextlib.contextmanager
    def case_database(self, run: PreparedRun, number: int) -> Iterator[str]:
        """Base nueva para un caso: copia de la base de la ejecucion; se elimina al terminar."""
        self._cases += 1
        name = f"caso_{self.run_id}_{self._cases}_{number}"
        url = self.server.create_database(name, template=run.name)
        try:
            yield url
        finally:
            self.server.drop_database(name)

    def close(self) -> None:
        for run in self._runs:
            self.server.drop_database(run.name)
        self._runs.clear()
        shutil.rmtree(self._workdir, ignore_errors=True)