"""
test_s02_alembic_scaffold.py: `AlembicScaffolder` en proceso, sin Alembic ni base de datos (tarea 7.14, C02.3, D-15; R7.1 a R7.3).

Las pruebas de `test_s02_alembic.py` ejecutan Alembic sobre la salida del generador y las de
`test_s02_postgres.py` la aplican a PostgreSQL real. Aquí se fija, sobre el texto de la revisión
inicial, lo que esas pruebas no distinguen con el monolito de referencia: la traducción de los
`server_default` de SQLite (regla A5), las claves primarias compuestas, la diferencia entre restricción
única e índice único, el tipo de una columna sin tipo que referencia a otra, los identificadores
más largos que los de PostgreSQL, los ciclos de claves foráneas con tablas que solo dependen de
ellos y las advertencias.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_alembic_scaffold.py -q
"""
import ast
import re
import sys
from pathlib import Path
from typing import Sequence

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))

from alembic_scaffold import (  # noqa: E402
    INITIAL_REVISION_FILE, MAX_IDENTIFIER_BYTES, AlembicScaffolder, ForeignKeyCycleError)
from model_adapter import ModelSpecExtractor  # noqa: E402

HEADER = "from sqlalchemy import text\n\nfrom app.extensions import db\n\n\n"


def specs_of(source: str):
    return ModelSpecExtractor.extract_source(HEADER + source)


def revision_of(source: str) -> str:
    text = AlembicScaffolder(specs_of(source)).render_initial_revision()
    ast.parse(text)  # la revisión siempre es Python válido
    return text


def lines_of(revision: str) -> Sequence[str]:
    return [line.strip() for line in revision.splitlines()]


def fk_model(table: str, *targets: str) -> str:
    """Un modelo con una clave foránea `<destino>_id` hacia cada tabla de `targets`."""
    lines = [f"class M_{table}(db.Model):", f"    __tablename__ = '{table}'",
             "    id = db.Column(db.Integer, primary_key=True)"]
    lines += [f"    {target}_id = db.Column(db.Integer, db.ForeignKey('{target}.id'))" for target in targets]
    return "\n".join(lines) + "\n\n\n"


# ---------------------------------------------------------------------------
# Tipos, valores por defecto del servidor y claves
# ---------------------------------------------------------------------------

def test_sqlite_server_defaults_become_postgres_defaults_and_python_defaults_stay_out_of_the_schema():
    """**Validates: Requirements 7.1** (regla A5: `now()`, `true`, `false`; los `default=` de Python no viven en el esquema)"""
    revision = revision_of(
        "class Evento(db.Model):\n"
        "    __tablename__ = 'eventos'\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    registrado = db.Column(db.DateTime, nullable=False, server_default=text(\"(datetime('now'))\"))\n"
        "    actualizado = db.Column(db.DateTime, server_default=text('CURRENT_TIMESTAMP'))\n"
        "    activo = db.Column(db.Boolean, nullable=False, server_default='1')\n"
        "    inactivo = db.Column(db.Boolean, nullable=False, server_default='0')\n"
        "    estado = db.Column(db.String(20), server_default='nuevo')\n"
        "    creado = db.Column(db.DateTime, server_default=db.func.now())\n"
        "    puntos = db.Column(db.Integer, default=5)\n")
    lines = lines_of(revision)
    for expected in (
            "sa.Column('registrado', sa.DateTime(), nullable=False, server_default=sa.text('now()')),",
            "sa.Column('actualizado', sa.DateTime(), nullable=True, server_default=sa.text('now()')),",
            "sa.Column('activo', sa.Boolean(), nullable=False, server_default=sa.text('true')),",
            "sa.Column('inactivo', sa.Boolean(), nullable=False, server_default=sa.text('false')),",
            "sa.Column('estado', sa.String(20), nullable=True, server_default='nuevo'),",
            "sa.Column('creado', sa.DateTime(), nullable=True, server_default=sa.func.now()),",
            "sa.Column('puntos', sa.Integer(), nullable=True),"):
        assert expected in lines, f"falta la línea {expected!r}"
    assert "datetime(" not in revision and "CURRENT_TIMESTAMP" not in revision


def test_primary_keys_foreign_keys_unique_constraints_and_indexes():
    """**Validates: Requirements 7.1** (claves primarias, foráneas, únicas e índices con nombres estables)"""
    revision = revision_of(
        fk_model("eventos") +
        "class Asignacion(db.Model):\n"
        "    __tablename__ = 'asignaciones'\n"
        "    evento_id = db.Column(db.Integer, db.ForeignKey('eventos.id'), primary_key=True)\n"
        "    rol = db.Column(db.String(20), primary_key=True)\n"
        "    codigo = db.Column(db.String(30), unique=True)\n"
        "    slug = db.Column(db.String(30), index=True)\n"
        "    clave = db.Column(db.String(30), unique=True, index=True)\n")
    lines = lines_of(revision)
    for expected in (
            "sa.PrimaryKeyConstraint('evento_id', 'rol', name='asignaciones_pkey'),",
            "sa.ForeignKeyConstraint(['evento_id'], ['eventos.id'], name='asignaciones_evento_id_fkey'),",
            "sa.UniqueConstraint('codigo', name='asignaciones_codigo_key'),",
            "op.create_index('ix_asignaciones_slug', 'asignaciones', ['slug'])",
            "op.create_index('ix_asignaciones_clave', 'asignaciones', ['clave'], unique=True)"):
        assert expected in lines, f"falta la línea {expected!r}"
    # Como en SQLAlchemy, unique + index es un índice único y no una restricción además.
    assert "UniqueConstraint('clave'" not in revision
    # Los índices se crean después del `op.create_table` de su tabla (la última del texto es `asignaciones`).
    last_table = max(position for position, line in enumerate(lines) if line == "op.create_table(")
    assert lines.index("op.create_index('ix_asignaciones_slug', 'asignaciones', ['slug'])") > last_table


def test_a_column_without_type_takes_the_type_of_the_column_it_references():
    """**Validates: Requirements 7.1** (SQLAlchemy deduce el tipo de la columna referenciada)"""
    revision = revision_of(
        "class Evento(db.Model):\n"
        "    __tablename__ = 'eventos'\n"
        "    id = db.Column(db.BigInteger, primary_key=True)\n\n\n"
        "class Detalle(db.Model):\n"
        "    __tablename__ = 'detalles'\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    evento_id = db.Column(db.ForeignKey('eventos.id'))\n")
    assert "sa.Column('evento_id', sa.BigInteger(), nullable=True)," in lines_of(revision)


def test_identifiers_longer_than_postgres_allows_get_a_short_stable_name():
    """**Validates: Requirements 7.1** (SQLAlchemy rechaza un nombre explícito de más de 63 bytes)"""
    table, column, other = "t_" + "x" * 45, "c_" + "y" * 30, "c_" + "y" * 31
    source = (fk_model("padres") +
              f"class Larga(db.Model):\n    __tablename__ = '{table}'\n"
              "    id = db.Column(db.Integer, primary_key=True)\n"
              f"    {column} = db.Column(db.Integer, db.ForeignKey('padres.id'), index=True)\n"
              f"    {other} = db.Column(db.Integer, db.ForeignKey('padres.id'), index=True)\n")
    revision = revision_of(source)
    names = re.findall(r"name='([^']+)'", revision) + re.findall(r"create_index\('([^']+)'", revision)
    assert names and all(len(name.encode("utf-8")) <= MAX_IDENTIFIER_BYTES for name in names), names
    fk_names = re.findall(r"ForeignKeyConstraint\(\['c_y+'\], \['padres.id'\], name='([^']+)'\)", revision)
    assert len(fk_names) == 2 and fk_names[0] != fk_names[1], fk_names  # la huella distingue nombres con el mismo prefijo
    assert revision_of(source) == revision  # estable


def test_a_model_without_tables_gives_an_empty_valid_revision():
    """**Validates: Requirements 7.1**"""
    revision = AlembicScaffolder([]).render_initial_revision()
    ast.parse(revision)
    assert "def upgrade():\n    pass\n" in revision and "def downgrade():\n    pass\n" in revision


# ---------------------------------------------------------------------------
# Orden y ciclos
# ---------------------------------------------------------------------------

def test_a_cycle_names_only_the_tables_of_the_cycle_not_those_that_depend_on_it_or_refer_to_themselves():
    """**Validates: Requirements 7.2** (un ciclo entre dos o más tablas detiene la generación)"""
    source = (fk_model("aa", "bb") + fk_model("bb", "aa") + fk_model("cc", "aa") + fk_model("dd", "dd") +
              fk_model("x1", "x2") + fk_model("x2", "x3") + fk_model("x3", "x1"))
    scaffolder = AlembicScaffolder(specs_of(source))
    with pytest.raises(ForeignKeyCycleError) as raised:
        scaffolder.render()
    error = raised.value
    assert error.cycles == [["aa", "bb"], ["x1", "x2", "x3"]]
    assert error.paths == [["aa", "bb", "aa"], ["x1", "x2", "x3", "x1"]]
    message = str(error)
    assert all(table in message for table in ("aa", "bb", "x1", "x2", "x3"))
    assert not re.search(r"\b(cc|dd)\b", message)


def test_self_references_do_not_condition_the_order_and_ties_break_by_table_name():
    """**Validates: Requirements 7.2** (orden determinista; las autorreferencias no son ciclos)"""
    source = fk_model("zeta") + fk_model("arbol", "arbol") + fk_model("beta", "zeta") + fk_model("alfa")
    ordered = [model.table for model in AlembicScaffolder(specs_of(source)).ordered_models()]
    assert ordered == ["alfa", "arbol", "zeta", "beta"]


# ---------------------------------------------------------------------------
# Advertencias y archivos
# ---------------------------------------------------------------------------

def test_the_revision_lists_what_it_cannot_guarantee_as_warnings():
    """**Validates: Requirements 7.1** (M1 tipo desconocido o sin tipo, M2 clave hacia una tabla que no es modelo, M3 tabla repetida)"""
    scaffolder = AlembicScaffolder(specs_of(
        "class Uno(db.Model):\n"
        "    __tablename__ = 'unos'\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    datos = db.Column(db.JSONB)\n"
        "    fantasma_id = db.Column(db.Integer, db.ForeignKey('fantasmas.id'))\n"
        "    sin_tipo = db.Column(db.ForeignKey('nada.id'))\n\n\n"
        "class OtroUno(db.Model):\n"
        "    __tablename__ = 'unos'\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"))
    revision = scaffolder.render_initial_revision()
    ast.parse(revision)
    found = sorted((warning["rule"], warning["message"]) for warning in scaffolder.warnings)
    assert [rule for rule, _ in found] == ["M1", "M1", "M2", "M2", "M3"], found
    assert revision.count("op.create_table(") == 1  # la tabla repetida se crea una sola vez
    assert "sa.NullType()" in revision  # falla de forma visible en `upgrade` hasta que se le ponga tipo
    assert all(warning["file"] and warning["line"] for warning in scaffolder.warnings)


def test_the_environment_is_written_as_utf8_without_bom_and_with_lf_line_endings(tmp_path):
    """**Validates: Requirements 7.1** (cuatro archivos; el .ini y la plantilla .mako, solo ASCII)"""
    scaffolder = AlembicScaffolder(specs_of(fk_model("padres") + fk_model("hijos", "padres")))
    written = scaffolder.write(tmp_path)
    assert written == ["alembic/alembic.ini", "alembic/env.py", "alembic/script.py.mako", INITIAL_REVISION_FILE]
    assert INITIAL_REVISION_FILE == "alembic/versions/0001_initial.py"
    for relative in written:
        data = (tmp_path / relative).read_bytes()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data and data.endswith(b"\n"), relative
        data.decode("utf-8")
    for relative in ("alembic/alembic.ini", "alembic/script.py.mako"):
        assert all(byte < 128 for byte in (tmp_path / relative).read_bytes()), f"{relative} debe ser ASCII"
    assert "script_location = %(here)s" in (tmp_path / "alembic/alembic.ini").read_text(encoding="utf-8")


def test_the_scaffolder_uses_only_the_standard_library_and_the_sibling_module():
    """**Validates: Requirements 7.4** (D-15: ni Alembic, ni SQLAlchemy, ni un controlador de base de datos)"""
    tree = ast.parse((SCRIPTS_DIR / "alembic_scaffold.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & {"alembic", "sqlalchemy", "psycopg2", "flask", "flask_sqlalchemy", "boto3", "socket"}, imported
    assert {"model_adapter"} <= imported
