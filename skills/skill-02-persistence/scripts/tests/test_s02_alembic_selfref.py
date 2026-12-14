"""
test_s02_alembic_selfref.py: una tabla que se referencia a sí misma NO es un ciclo (tarea 7.14, C02.3, R7.1 a R7.3, R7.6, R7.7).

Decisión del orquestador (tarea 7.14), que `design.md` no dice: una clave foránea de una tabla hacia su
propia clave (por ejemplo `categorias.padre_id` hacia `categorias.id`, una jerarquía) no es un ciclo,
porque PostgreSQL acepta esa clave dentro del propio `CREATE TABLE`. El orden topológico ignora las
aristas de una tabla hacia sí misma y la revisión inicial emite la clave foránea dentro del
`op.create_table` de esa tabla; `drop_table` funciona sin pasos extra. Solo un ciclo entre DOS O MÁS
tablas detiene la generación con el código 3 (esas pruebas están en `test_s02_alembic.py`).

Aquí se prueba, con un monolito sintético de tres modelos (`categorias` autorreferenciada, `articulos`
que la referencia y `zonas` sin claves foráneas):

  - la generación termina con código 0 (la autorreferencia no es un ciclo);
  - la revisión contiene un `ForeignKeyConstraint` hacia la propia tabla DENTRO de su `op.create_table`
    y ninguna operación posterior de claves (`create_foreign_key`);
  - `alembic upgrade head --sql` (sin base de datos) crea las tablas en un orden válido, con la clave
    foránea propia, y `downgrade head:base --sql` las elimina en el orden inverso;
  - el orden es determinista: entre las tablas listas para crearse gana la de menor nombre y no importa
    en qué archivos ni en qué orden estén escritos los modelos;
  - con PostgreSQL_Prueba (marcador `postgres`): `upgrade`, la clave foránea propia se hace cumplir,
    `downgrade -1` o `base` con filas dentro elimina las tablas y un segundo `upgrade` restaura el
    esquema del primero.

Reutiliza los ayudantes de `test_s02_alembic.py` (monolitos sintéticos, ejecución de Alembic en modo
`--sql` y analizador del SQL) y de `test_s02_postgres.py` (generador, Alembic en línea y consultas al
catálogo); no los duplica. Las pruebas sin base de datos no llevan el marcador `postgres`: corren siempre.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_alembic_selfref.py -q -rs
"""
import ast
from pathlib import Path
from typing import List, Mapping, Tuple

import pytest

import test_s02_alembic as alembic_tests
import test_s02_postgres as postgres_tests

#: Tablas del monolito sintético y el orden de creación que se espera (tabla referenciada antes que
#: quien la referencia; entre las listas para crearse, la de menor nombre).
SELF_REFERENCING_TABLE = "categorias"
EXPECTED_ORDER = ("categorias", "articulos", "zonas")

MODEL_SOURCES: Mapping[str, str] = {
    "categorias": (
        "from app.extensions import db\n\n\n"
        "class Categoria(db.Model):\n"
        "    __tablename__ = 'categorias'\n\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    nombre = db.Column(db.String(80), nullable=False)\n"
        "    padre_id = db.Column(db.Integer, db.ForeignKey('categorias.id'), nullable=True)\n"),
    "articulos": (
        "from app.extensions import db\n\n\n"
        "class Articulo(db.Model):\n"
        "    __tablename__ = 'articulos'\n\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    titulo = db.Column(db.String(120), nullable=False)\n"
        "    categoria_id = db.Column(db.Integer, db.ForeignKey('categorias.id'), nullable=False)\n"),
    "zonas": (
        "from app.extensions import db\n\n\n"
        "class Zona(db.Model):\n"
        "    __tablename__ = 'zonas'\n\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    nombre = db.Column(db.String(60), nullable=False)\n"),
}

#: Nombres de archivo que fijan el orden en que el generador lee los modelos (alfabético). En ninguno de
#: los dos coincide con el orden de creación: con `DEFAULT_FILES` se leen `articulos`, `categorias` y
#: `zonas`; con `REVERSED_FILES`, `zonas`, `categorias` y `articulos`.
DEFAULT_FILES: Mapping[str, str] = {
    "articulos": "a_articulos", "categorias": "c_categorias", "zonas": "z_zonas"}
REVERSED_FILES: Mapping[str, str] = {
    "zonas": "a_zonas", "categorias": "b_categorias", "articulos": "c_articulos"}


def write_self_referencing_monolith(root: Path, files: Mapping[str, str] = DEFAULT_FILES) -> Path:
    """Monolito Flask-SQLAlchemy mínimo: el esqueleto de `write_monolith` y un archivo por modelo."""
    alembic_tests.write_monolith(root, {})
    models = root / "app" / "models"
    for table, file_name in files.items():
        (models / f"{file_name}.py").write_text(MODEL_SOURCES[table], encoding="utf-8", newline="\n")
    return root


@pytest.fixture(scope="module")
def generation(tmp_path_factory) -> alembic_tests.Generation:
    work = tmp_path_factory.mktemp("s02-selfref")
    monolith = write_self_referencing_monolith(work / "monolith")
    out = work / "out"
    return alembic_tests.Generation(out, work, alembic_tests.run_generator(monolith, out, cwd=work))


def initial_revision(generation: alembic_tests.Generation) -> str:
    return (generation.out / "alembic" / "versions" / "0001_initial.py").read_text(encoding="utf-8")


def op_calls(revision: str, function: str) -> List[ast.Call]:
    """Llamadas `op.<algo>(...)` del cuerpo de `upgrade` o de `downgrade`, por orden de aparición."""
    tree = ast.parse(revision)
    body = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function)
    calls = [node for node in ast.walk(body)
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
             and isinstance(node.func.value, ast.Name) and node.func.value.id == "op"]
    return sorted(calls, key=lambda call: (call.lineno, call.col_offset))


def called_table(call: ast.Call) -> str:
    return ast.literal_eval(call.args[0])


def foreign_key_constraints(create_table: ast.Call) -> List[Tuple[List[str], List[str]]]:
    """`(columnas, destinos)` de cada `sa.ForeignKeyConstraint` dentro de un `op.create_table`."""
    found = []
    for node in ast.walk(create_table):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "ForeignKeyConstraint"):
            found.append((ast.literal_eval(node.args[0]), ast.literal_eval(node.args[1])))
    return found


# ---------------------------------------------------------------------------
# Generación y revisión (sin base de datos)
# ---------------------------------------------------------------------------

def test_a_self_referencing_table_is_not_a_foreign_key_cycle(generation):
    """**Validates: Requirements 7.1, 7.2** (una autorreferencia no detiene la generación)"""
    generation.require_success().require_environment()
    assert "ciclo" not in generation.proc.stderr.lower(), generation.proc.stderr[-600:]


def test_the_revision_creates_the_self_foreign_key_inside_the_create_table_of_its_own_table(generation):
    """**Validates: Requirements 7.1** (D-15: `op.create_table` estático, la clave foránea propia dentro)"""
    generation.require_success().require_environment()
    upgrade = op_calls(initial_revision(generation), "upgrade")

    tables = [called_table(call) for call in upgrade if call.func.attr == "create_table"]
    assert tables == list(EXPECTED_ORDER), f"orden de op.create_table: {tables}"

    own = next(call for call in upgrade
               if call.func.attr == "create_table" and called_table(call) == SELF_REFERENCING_TABLE)
    assert (["padre_id"], ["categorias.id"]) in foreign_key_constraints(own), (
        "la clave foránea de categorias.padre_id hacia categorias.id debe ir dentro de su propio "
        f"op.create_table; claves encontradas: {foreign_key_constraints(own)}")

    # Ninguna operación pasa la clave foránea a un paso posterior (`create_foreign_key`, `add_column`...).
    assert {call.func.attr for call in upgrade} <= {"create_table", "create_index"}, (
        f"operaciones de upgrade: {[call.func.attr for call in upgrade]}")


def test_the_downgrade_drops_the_tables_in_the_reverse_order_without_extra_steps(generation):
    """**Validates: Requirements 7.3**"""
    generation.require_success().require_environment()
    downgrade = op_calls(initial_revision(generation), "downgrade")
    assert [call.func.attr for call in downgrade] == ["drop_table"] * len(EXPECTED_ORDER)
    assert [called_table(call) for call in downgrade] == list(reversed(EXPECTED_ORDER))


def test_upgrade_sql_creates_the_self_referencing_table_before_the_table_that_references_it(generation):
    """**Validates: Requirements 7.1, 7.2** (modo `--sql`, sin base de datos)"""
    models_dir = generation.work / "monolith" / "app" / "models"
    tables, foreign_keys = alembic_tests.read_model_foreign_keys(models_dir)
    assert ("categorias", "padre_id", "categorias", "id") in foreign_keys  # el control: el modelo sí se autorreferencia

    assert generation.upgrade.created == EXPECTED_ORDER, f"CREATE TABLE emitidos: {generation.upgrade.created}"
    problems = alembic_tests.creation_violations(
        generation.upgrade, alembic_tests.dependencies_of(tables, foreign_keys))
    assert problems == [], problems
    # La clave foránea propia viaja dentro del CREATE TABLE de `categorias`, junto a las demás.
    assert alembic_tests.key_violations(generation.upgrade, foreign_keys) == []


def test_downgrade_sql_drops_the_self_referencing_table_without_extra_steps(generation):
    """**Validates: Requirements 7.3** (modo `--sql`)"""
    assert generation.downgrade.dropped == tuple(reversed(EXPECTED_ORDER)), generation.downgrade.dropped
    assert alembic_tests.drop_violations(generation.upgrade, generation.downgrade) == []
    # Ningún paso extra: `drop_table` basta, sin quitar antes la clave foránea.
    assert "DROP CONSTRAINT" not in generation.downgrade_sql.upper()


# ---------------------------------------------------------------------------
# Determinismo y desempate por nombre de tabla (decisión B de la tarea 7.14)
# ---------------------------------------------------------------------------

def generated_revision(tmp_path: Path, name: str, files: Mapping[str, str]) -> str:
    work = tmp_path / name
    monolith = write_self_referencing_monolith(work / "monolith", files)
    out = work / "out"
    generation = alembic_tests.Generation(out, work, alembic_tests.run_generator(monolith, out, cwd=work))
    generation.require_success().require_environment()
    return initial_revision(generation)


def test_the_order_is_deterministic_and_does_not_depend_on_the_order_of_the_model_files(tmp_path):
    """
    **Validates: Requirements 7.2** (orden determinista, desempate por nombre de tabla): dos ejecuciones
    sobre la misma entrada dan la misma revisión, y los mismos modelos escritos en archivos que se leen
    en otro orden también. Con `zonas` y `categorias` listas a la vez, gana `categorias` por nombre.
    """
    first = generated_revision(tmp_path, "first", DEFAULT_FILES)
    again = generated_revision(tmp_path, "again", DEFAULT_FILES)
    reversed_files = generated_revision(tmp_path, "reversed", REVERSED_FILES)

    assert first == again
    assert first == reversed_files
    created = [called_table(call) for call in op_calls(first, "upgrade") if call.func.attr == "create_table"]
    assert created == list(EXPECTED_ORDER)


# ---------------------------------------------------------------------------
# Contra PostgreSQL_Prueba (R7.6, R7.7)
# ---------------------------------------------------------------------------

@pytest.mark.postgres
@pytest.mark.parametrize("target", ["-1", "base"])
def test_upgrade_and_downgrade_work_on_postgres_with_a_self_referencing_table(
        tmp_path_factory, pg_database, target):
    """
    **Validates: Requirements 7.6, 7.7**: `upgrade head` crea las tres tablas con la clave foránea propia
    (catálogo de PostgreSQL); la clave se hace cumplir; con filas dentro, `downgrade` elimina todas las
    tablas sin pasos extra y un segundo `upgrade` deja el mismo esquema que el primero.
    """
    import psycopg2

    root = tmp_path_factory.mktemp("s02-selfref-pg")
    monolith = write_self_referencing_monolith(root / "monolith")
    generated = postgres_tests.run_generator(monolith, root / "persistence")
    postgres_tests.require_environment(generated)
    url = pg_database

    postgres_tests.run_alembic(generated.alembic_dir, url, "upgrade", "head")
    keys = postgres_tests.catalog_keys(url)
    assert sorted(keys) == sorted(EXPECTED_ORDER)
    assert keys["categorias"]["primary_key"] == ["id"]
    assert keys["categorias"]["foreign_keys"] == [["padre_id", "categorias", "id"]]
    assert keys["articulos"]["foreign_keys"] == [["categoria_id", "categorias", "id"]]
    assert keys["zonas"]["foreign_keys"] == []
    first = postgres_tests.describe_schema(url)

    # La clave foránea propia se hace cumplir y permite una jerarquía real.
    postgres_tests.execute(
        url,
        "INSERT INTO categorias (id, nombre, padre_id) VALUES (1, 'raiz', NULL), (2, 'hija', 1); "
        "INSERT INTO articulos (id, titulo, categoria_id) VALUES (1, 'uno', 2)")
    with pytest.raises(psycopg2.errors.ForeignKeyViolation):
        postgres_tests.execute(url, "INSERT INTO categorias (id, nombre, padre_id) VALUES (3, 'huerfana', 99)")

    postgres_tests.run_alembic(generated.alembic_dir, url, "downgrade", target)
    assert postgres_tests.public_tables(url) == [], f"tras `downgrade {target}` quedan tablas"

    postgres_tests.run_alembic(generated.alembic_dir, url, "upgrade", "head")
    assert postgres_tests.describe_schema(url) == first
    assert postgres_tests.query(url, "SELECT count(*) FROM categorias") == [(0,)]
