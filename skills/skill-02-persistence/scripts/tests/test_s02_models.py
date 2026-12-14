"""
test_s02_models.py — Adaptación de modelos ORM sin Flask y compilación a PostgreSQL (Skill 02, R6.1 a R6.5)

El Skill 02 debe entregar, en `<salida>/db-layer/models/`, una copia adaptada de cada modelo del
monolito: SQLAlchemy puro (`Base = declarative_base()`), sin Flask ni Flask-SQLAlchemy, para usarla en
las funciones Lambda (design.md, C02.1, D-15, reglas A1 a A6). El monolito no se toca (ALC-X).

Todas las pruebas ejecutan el generador como lo haría el usuario (subproceso con su CLI real:
`--manifest`, `--monolith`, `--output`), sobre copias del monolito o sobre monolitos sintéticos en un
directorio temporal, y examinan lo que escribió en `--output`. Las copias adaptadas se importan en un
SUBPROCESO con `flask` y `flask_sqlalchemy` bloqueados (un `sys.meta_path` que hace fallar esos
imports y sus submódulos). Un control comprueba que el bloqueo es efectivo, para que la prueba de
importación no pase en vacío.

Cobertura:

  R6.1  el generador escribe una copia adaptada por archivo de modelos, con las columnas, las claves
        foráneas, los métodos y los `default=` del lado Python del original; el monolito no cambia.
  R6.2  las copias se importan con Flask y Flask-SQLAlchemy bloqueados.
  R6.3  `CreateTable` compilado con el dialecto PostgreSQL de SQLAlchemy, sin servidor, da tantas
        sentencias como modelos detectados.
  R6.4  el hash de todos los archivos del monolito es el mismo antes y después (solo lectura).
  R6.5  el Monolito_Referencia da 5 modelos y 5 `CREATE TABLE`.
  A1-A6 las reglas de adaptación de `design.md` con monolitos sintéticos mínimos. A5 (`server_default`
        de SQLite) y A6 (`db.session` en un método) no las activa el Monolito_Referencia, por eso
        tienen casos propios.
  Property 10  para monolitos con modelos generados (sobre árboles de `monolith_trees()`), la
        importación con Flask bloqueado tiene éxito y el número de `CREATE TABLE` compilados es igual
        al de modelos detectados.

Cómo se cuentan los "modelos detectados": con `generate_persistence.ModelAnalyzer` (el detector que ya
usa el Skill), contrastado con un recuento AST independiente del archivo fuente de la prueba.

Estado esperado en la fase roja (tarea 7.3): el Skill todavía no escribe `db-layer/models/` ni
`sql-portability-report.json` (tareas 7.12 y 7.13), de modo que las pruebas que examinan las copias
fallan con el motivo "el Skill no escribió las copias adaptadas". Las comprobaciones que no dependen de
esas copias (control del bloqueo de Flask, recuento de modelos del monolito, hash del árbol) ya pasan.

Property 10, Hypothesis: `max_examples=15` (entre 10 y 20) porque cada ejemplo ejecuta el generador y un
subproceso de importación (alrededor de 1,5 s). Sin fase de reducción (`Phase.shrink`): con el Skill
sin implementar todos los ejemplos fallan y reducir repetiría el par de subprocesos cientos de veces;
los árboles son pequeños por construcción (1 o 2 blueprints, de 1 a 4 modelos).

Detalles del diseño que `design.md` no fija y que estas pruebas aceptan de cualquiera de las dos formas:
la línea de una entrada de `adaptation_warnings` puede ser la del archivo del monolito o la de la copia
adaptada, y la entrada puede ser una cadena o un objeto; solo se exige que nombre el archivo y la línea.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_models.py -v
"""

import ast
import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Set, Tuple

import pytest
from hypothesis import HealthCheck, Phase, given, settings, strategies as st

from _test_support.generators import MonolithTree, monolith_trees
from _test_support.skill_registry import child_env

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent
sys.path.insert(0, str(SCRIPTS_DIR))

import generate_persistence as gp  # noqa: E402

# ---------------------------------------------------------------------------
# Rutas y constantes
# ---------------------------------------------------------------------------

SCRIPT = SCRIPTS_DIR / "generate_persistence.py"
REFERENCE_MONOLITH = HERE.parents[3] / "monolith"
REFERENCE_MANIFEST = REFERENCE_MONOLITH / "migration-manifest.json"

MODELS_RELATIVE = Path("db-layer") / "models"
REPORT_NAME = "sql-portability-report.json"

#: Monolito_Referencia: 5 modelos en 4 archivos de `app/models/` (R6.5).
REFERENCE_MODEL_COUNT = 5
REFERENCE_MODEL_NAMES = {"Usuario", "Cliente", "Servicio", "OrdenTrabajo", "DetalleOrden"}
REFERENCE_MODEL_FILES = ("cliente", "orden_trabajo", "servicio", "usuario")

BLOCK_MARK = "BLOQUEADO-POR-LA-PRUEBA"

pytestmark = pytest.mark.skipif(not REFERENCE_MANIFEST.exists(), reason="monolito de referencia ausente")


# ---------------------------------------------------------------------------
# Proceso con Flask bloqueado
# ---------------------------------------------------------------------------

#: Se ejecuta como `python probe.py <marca> <modo> [<db-layer>]`. Modos: `control`, `import` e
#: `import-configure` (además configura los mapeadores, es decir, resuelve las relaciones). Imprime
#: una línea JSON ASCII con el resultado; cualquier excepción termina el proceso con código distinto
#: de 0 y su traza en stderr.
PROBE = r'''
import importlib
import json
import sys
from pathlib import Path

MARK, MODE = sys.argv[1], sys.argv[2]
BLOCKED = ("flask", "flask_sqlalchemy")


class Blocker:
    # Hace fallar `import flask`, `import flask_sqlalchemy` y todos sus submódulos.
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in BLOCKED:
            raise ImportError(MARK + ": " + fullname)
        return None


for loaded in [name for name in sys.modules if name.split(".")[0] in BLOCKED]:
    del sys.modules[loaded]
sys.meta_path.insert(0, Blocker())


def control():
    result = {}
    for name in ("flask", "flask.json", "flask_sqlalchemy", "flask_sqlalchemy.model"):
        try:
            importlib.import_module(name)
            result[name] = "importado"
        except ImportError as error:
            result[name] = "bloqueado" if MARK in str(error) else "fallo ajeno al bloqueo: " + str(error)
    import sqlalchemy
    result["sqlalchemy"] = "importado"
    return result


def adapted(db_layer, configure):
    sys.path.insert(0, db_layer)
    import models
    for path in sorted(Path(models.__file__).parent.glob("*.py")):
        if path.stem != "__init__":
            importlib.import_module("models." + path.stem)
    from models.base import Base
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.orm import configure_mappers
    from sqlalchemy.schema import CreateTable
    if configure:
        configure_mappers()
    tables = Base.metadata.sorted_tables
    return {
        "tables": [table.name for table in tables],
        "columns": {table.name: [column.name for column in table.columns] for table in tables},
        "foreign_keys": sorted(
            [fk.parent.table.name, fk.parent.name, fk.target_fullname]
            for table in tables for fk in table.foreign_keys),
        "statements": [str(CreateTable(table).compile(dialect=postgresql.dialect())) for table in tables],
        "mapped_classes": sorted(mapper.class_.__name__ for mapper in Base.registry.mappers),
        "blocked_modules_loaded": sorted(n for n in sys.modules if n.split(".")[0] in BLOCKED),
        "app_modules_loaded": sorted(n for n in sys.modules if n.split(".")[0] == "app"),
    }


if MODE == "control":
    print(json.dumps(control()))
else:
    print(json.dumps(adapted(sys.argv[3], MODE == "import-configure")))
'''


@dataclass(frozen=True)
class ProbeResult:
    returncode: int
    stdout: str
    stderr: str

    @property
    def data(self) -> dict:
        lines = [line for line in self.stdout.splitlines() if line.strip()]
        return json.loads(lines[-1]) if self.returncode == 0 and lines else {}

    def tail(self, size: int = 1500) -> str:
        return f"stdout: ...{self.stdout[-size:]}\nstderr: ...{self.stderr[-size:]}"


def run_probe(mode: str, work: Path, db_layer: Optional[Path] = None) -> ProbeResult:
    """Ejecuta la sonda en un subproceso con `flask` y `flask_sqlalchemy` bloqueados."""
    work.mkdir(parents=True, exist_ok=True)
    script = work / "flask_blocked_probe.py"
    script.write_text(PROBE, encoding="utf-8", newline="\n")
    command = [sys.executable, str(script), BLOCK_MARK, mode]
    if db_layer is not None:
        command.append(str(db_layer))
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=child_env(), cwd=str(work), timeout=120)
    return ProbeResult(proc.returncode, proc.stdout, proc.stderr)


# ---------------------------------------------------------------------------
# Ejecución del generador y ayudas de archivos
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GeneratorRun:
    returncode: int
    stdout: str
    stderr: str
    out: Path

    def tail(self, size: int = 1200) -> str:
        return f"stdout: ...{self.stdout[-size:]}\nstderr: ...{self.stderr[-size:]}"


def run_generator(monolith: Path, out: Path, work: Path) -> GeneratorRun:
    """`generate_persistence.py --manifest <referencia> --monolith <monolith> --output <out>` como subproceso."""
    work.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, str(SCRIPT), "--manifest", str(REFERENCE_MANIFEST),
               "--monolith", str(monolith), "--output", str(out)]
    proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=child_env(), cwd=str(work), timeout=120)
    return GeneratorRun(proc.returncode, proc.stdout, proc.stderr, out)


def require_success(run: GeneratorRun) -> GeneratorRun:
    assert run.returncode == 0, f"el generador no terminó bien (código {run.returncode})\n{run.tail()}"
    return run


def created_files(out: Path) -> List[str]:
    return sorted(path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file()) if out.is_dir() else []


def require_adapted_models(out: Path) -> Path:
    """Directorio `db-layer/models/` de la salida; falla con el motivo esperado de la fase roja si falta."""
    models = out / MODELS_RELATIVE
    assert models.is_dir(), (
        f"el Skill no escribió las copias adaptadas de los modelos: falta {MODELS_RELATIVE.as_posix()}/ "
        f"en la salida (C02.1, ModelAdapter.write_package). Archivos creados: {created_files(out)}")
    return models


def adapted_source(out: Path, stem: str) -> str:
    path = require_adapted_models(out) / f"{stem}.py"
    assert path.is_file(), (
        f"falta la copia adaptada {MODELS_RELATIVE.as_posix()}/{stem}.py; "
        f"hay {sorted(p.name for p in path.parent.glob('*.py'))}")
    return path.read_text(encoding="utf-8-sig")


def import_adapted(out: Path, work: Path, *, configure: bool = False) -> dict:
    """Importa las copias adaptadas con Flask bloqueado y devuelve lo que informa la sonda."""
    models = require_adapted_models(out)
    probe = run_probe("import-configure" if configure else "import", work, models.parent)
    assert probe.returncode == 0, (
        f"la importación de db-layer/models con flask y flask_sqlalchemy bloqueados falló\n{probe.tail()}")
    return probe.data


def adaptation_warnings(out: Path) -> list:
    report = out / REPORT_NAME
    assert report.is_file(), (
        f"el Skill no escribió {REPORT_NAME} con la lista `adaptation_warnings` (C02.1 y C02.2). "
        f"Archivos creados: {created_files(out)}")
    data = json.loads(report.read_text(encoding="utf-8-sig"))
    assert "adaptation_warnings" in data, f"{REPORT_NAME} no tiene la clave `adaptation_warnings`: {sorted(data)}"
    return data["adaptation_warnings"]


def write_files(root: Path, files: Mapping[str, str]) -> Path:
    for relative, source in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8", newline="\n")
    return root


def copy_monolith(source: Path, destination: Path) -> Path:
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
    return destination


def tree_digest(root: Path) -> Dict[str, str]:
    """SHA-256 de cada archivo bajo `root` (ruta relativa -> hash) y una marca por carpeta."""
    digest: Dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        digest[relative + "/" if path.is_dir() else relative] = (
            "" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest())
    return digest


def describe_changes(before: Mapping[str, str], after: Mapping[str, str]) -> str:
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    modified = sorted(key for key in set(before) & set(after) if before[key] != after[key])
    return f"agregados={added} eliminados={removed} modificados={modified}"


EXTENSIONS_SOURCE = (
    "from flask_sqlalchemy import SQLAlchemy\n\n"
    "db = SQLAlchemy()\n")


def build_monolith(root: Path, model_files: Mapping[str, str], extra: Optional[Mapping[str, str]] = None) -> Path:
    """
    Monolito sintético mínimo: `app/extensions.py` (nunca se ejecuta), `app/models/<archivo>` por cada
    entrada de `model_files` y un `app/models/__init__.py` con imports relativos, como el de referencia.
    """
    files = {"app/__init__.py": "", "app/extensions.py": EXTENSIONS_SOURCE}
    exports = []
    for filename, source in model_files.items():
        files[f"app/models/{filename}"] = source
        classes = re.findall(r"^class (\w+)\(db\.Model\)", source, flags=re.MULTILINE)
        exports.append(f"from .{Path(filename).stem} import {', '.join(classes)}")
    files["app/models/__init__.py"] = "\n".join(exports) + "\n"
    files.update(extra or {})
    return write_files(root, files)


# ---------------------------------------------------------------------------
# Análisis AST del monolito original y de las copias
# ---------------------------------------------------------------------------

def parse_file(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def call_name(node: ast.AST) -> Optional[str]:
    """Nombre final de lo que se llama: `db.Column(...)` y `Column(...)` dan "Column"."""
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):
            return node.func.attr
        if isinstance(node.func, ast.Name):
            return node.func.id
    return None


def is_model_class(node: ast.AST) -> bool:
    return isinstance(node, ast.ClassDef) and any(
        (isinstance(base, ast.Attribute) and base.attr == "Model")
        or (isinstance(base, ast.Name) and base.id == "Model")
        for base in node.bases)


@dataclass(frozen=True)
class OriginalModel:
    stem: str
    node: ast.ClassDef
    table: str
    columns: Tuple[str, ...]
    foreign_keys: Tuple[Tuple[str, str, str], ...]  # (tabla, columna, destino "tabla.columna")


def original_models(root: Path) -> List[OriginalModel]:
    """Modelos `db.Model` de `<root>/app/models/*.py`, leídos por AST (recuento independiente del Skill)."""
    models = []
    for path in sorted((root / "app" / "models").glob("*.py")):
        if path.name == "__init__.py":
            continue
        for node in parse_file(path).body:
            if not is_model_class(node):
                continue
            table, columns, targets = "", [], []
            for statement in node.body:
                if not (isinstance(statement, ast.Assign) and len(statement.targets) == 1
                        and isinstance(statement.targets[0], ast.Name)):
                    continue
                name = statement.targets[0].id
                if name == "__tablename__":
                    table = statement.value.value
                elif call_name(statement.value) == "Column":
                    columns.append(name)
                    for inner in ast.walk(statement.value):
                        if call_name(inner) == "ForeignKey" and inner.args and isinstance(inner.args[0], ast.Constant):
                            targets.append((name, inner.args[0].value))
            models.append(OriginalModel(
                path.stem, node, table, tuple(columns), tuple((table, column, target) for column, target in targets)))
    return models


def detected_models(root: Path) -> int:
    """Número de modelos que detecta el Skill (`ModelAnalyzer`), como lo llama `main()`."""
    app = root / "app"
    return gp.ModelAnalyzer(app / "models", scan_root=app, project_root=root).analyze()["total_models"]


class StripDbPrefix(ast.NodeTransformer):
    """`db.X` -> `X` y `db.Model` -> `Base`: la transformación que describen las reglas A2 a A4."""

    def visit_Attribute(self, node: ast.Attribute):
        node = self.generic_visit(node)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "db":
            return ast.copy_location(ast.Name(id="Base" if node.attr == "Model" else node.attr, ctx=ast.Load()), node)
        return node


def normalized_dump(node: ast.AST) -> str:
    return ast.dump(StripDbPrefix().visit(copy.deepcopy(node)))


def body_without_docstring(node: ast.ClassDef) -> List[ast.stmt]:
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return body


def class_named(tree: ast.Module, name: str) -> ast.ClassDef:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    raise AssertionError(f"la copia adaptada no tiene la clase {name}; tiene "
                         f"{[n.name for n in tree.body if isinstance(n, ast.ClassDef)]}")


def value_of(tree: ast.Module, class_name: str, attribute: str) -> ast.expr:
    for statement in class_named(tree, class_name).body:
        if isinstance(statement, ast.Assign) and [t.id for t in statement.targets if isinstance(t, ast.Name)] == [attribute]:
            return statement.value
    raise AssertionError(f"la clase {class_name} de la copia adaptada no asigna {attribute}")


def method_named(tree: ast.Module, class_name: str, method: str) -> ast.FunctionDef:
    for statement in class_named(tree, class_name).body:
        if isinstance(statement, ast.FunctionDef) and statement.name == method:
            return statement
    raise AssertionError(f"la clase {class_name} no tiene el método {method}")


def same_expression(node: ast.AST, expected: str) -> bool:
    return ast.dump(node) == ast.dump(ast.parse(expected, mode="eval").body)


def keyword_value(call: ast.Call, name: str) -> Optional[ast.expr]:
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def sqlalchemy_imported_names(tree: ast.Module) -> Set[str]:
    return {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and node.level == 0
            and node.module and (node.module == "sqlalchemy" or node.module.startswith("sqlalchemy."))
            for alias in node.names}


def imported_roots(tree: ast.Module) -> Set[str]:
    """Paquetes de primer nivel que importa el módulo (sin contar los imports relativos)."""
    roots: Set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def line_of(text: str, fragment: str) -> Optional[int]:
    return next((number for number, line in enumerate(text.splitlines(), start=1) if fragment in line), None)


# ---------------------------------------------------------------------------
# Controles del propio procedimiento (pasan sin el Skill implementado)
# ---------------------------------------------------------------------------

def test_flask_blocker_makes_flask_imports_fail_and_keeps_sqlalchemy_importable(tmp_path):
    """
    Control de R6.2: dentro del mismo subproceso, `import flask`, `import flask.json`,
    `import flask_sqlalchemy` y un submódulo suyo fallan por el bloqueo (no por estar ausentes), y
    `sqlalchemy` sí se importa. Sin esto, la prueba de importación podría pasar en vacío.
    """
    probe = run_probe("control", tmp_path / "work")

    assert probe.returncode == 0, probe.tail()
    assert probe.data == {
        "flask": "bloqueado",
        "flask.json": "bloqueado",
        "flask_sqlalchemy": "bloqueado",
        "flask_sqlalchemy.model": "bloqueado",
        "sqlalchemy": "importado",
    }, f"el bloqueo de Flask no es efectivo: {probe.data}"


def test_tree_digest_detects_added_removed_and_modified_files(tmp_path):
    """Control de R6.4: el hash del árbol cambia con cualquier alteración."""
    root = write_files(tmp_path / "tree", {"a.py": "x = 1\n", "pkg/b.py": "y = 2\n"})
    baseline = tree_digest(root)

    (root / "a.py").write_text("x = 2\n", encoding="utf-8", newline="\n")
    assert tree_digest(root) != baseline
    (root / "a.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    assert tree_digest(root) == baseline

    (root / "pkg" / "c.py").write_text("", encoding="utf-8", newline="\n")
    assert tree_digest(root) != baseline
    (root / "pkg" / "c.py").unlink()
    (root / "pkg" / "b.py").unlink()
    assert tree_digest(root) != baseline


# ---------------------------------------------------------------------------
# Monolito_Referencia (R6.1 a R6.5)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def reference_models() -> List[OriginalModel]:
    return original_models(REFERENCE_MONOLITH)


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory) -> GeneratorRun:
    """Una ejecución del generador sobre una copia del Monolito_Referencia, con la salida fuera del árbol."""
    base = tmp_path_factory.mktemp("s02_models_reference")
    root = copy_monolith(REFERENCE_MONOLITH, base / "monolith")
    return require_success(run_generator(root, base / "out", base / "work"))


def test_reference_monolith_has_five_models_to_adapt(reference_models):
    """**Validates: Requirements 6.5** (detectar 5 modelos)"""
    assert len(reference_models) == REFERENCE_MODEL_COUNT
    assert {model.node.name for model in reference_models} == REFERENCE_MODEL_NAMES
    assert sorted({model.stem for model in reference_models}) == sorted(REFERENCE_MODEL_FILES)
    assert detected_models(REFERENCE_MONOLITH) == REFERENCE_MODEL_COUNT


def test_reference_adapted_models_are_written_one_module_per_model_file(reference_run):
    """**Validates: Requirements 6.1**"""
    models = require_adapted_models(reference_run.out)

    expected = {"__init__.py", "base.py"} | {f"{stem}.py" for stem in REFERENCE_MODEL_FILES}
    present = {path.name for path in models.glob("*.py")}
    assert expected <= present, f"faltan copias en {MODELS_RELATIVE.as_posix()}/: {sorted(expected - present)}"
    base = parse_file(models / "base.py")
    assignments = [node for node in base.body if isinstance(node, ast.Assign)
                   and [t.id for t in node.targets if isinstance(t, ast.Name)] == ["Base"]]
    assert assignments and same_expression(assignments[0].value, "declarative_base()"), (
        "db-layer/models/base.py debe definir `Base = declarative_base()`")


def test_reference_adapted_models_import_without_flask(reference_run, tmp_path):
    """**Validates: Requirements 6.2**"""
    data = import_adapted(reference_run.out, tmp_path / "work", configure=True)

    assert data["blocked_modules_loaded"] == [], "las copias cargaron flask o flask_sqlalchemy"
    assert data["app_modules_loaded"] == [], "las copias importan módulos del monolito (`app.*`)"
    assert set(data["mapped_classes"]) == REFERENCE_MODEL_NAMES


def test_reference_create_table_count_equals_models_detected(reference_run, reference_models, tmp_path):
    """**Validates: Requirements 6.3, 6.5**"""
    data = import_adapted(reference_run.out, tmp_path / "work")

    detected = detected_models(REFERENCE_MONOLITH)
    assert detected == REFERENCE_MODEL_COUNT == len(reference_models)
    statements = data["statements"]
    assert len(statements) == detected, (
        f"{len(statements)} CREATE TABLE compilados con el dialecto PostgreSQL, {detected} modelos detectados")
    assert sorted(data["tables"]) == sorted(model.table for model in reference_models)
    for name, statement in zip(data["tables"], statements):
        assert statement.lstrip().startswith(f"CREATE TABLE {name} ("), statement


def test_reference_adaptation_preserves_columns_and_foreign_keys(reference_run, reference_models, tmp_path):
    """**Validates: Requirements 6.1, 6.3**"""
    data = import_adapted(reference_run.out, tmp_path / "work")

    for model in reference_models:
        assert sorted(data["columns"][model.table]) == sorted(model.columns), model.table
    expected_fks = sorted([table, column, target] for model in reference_models
                          for table, column, target in model.foreign_keys)
    assert expected_fks, "el monolito de referencia debería tener claves foráneas"
    assert data["foreign_keys"] == expected_fks
    statements = " ".join(data["statements"])
    for _, column, target in expected_fks:
        table, key = target.split(".")
        assert f"FOREIGN KEY({column}) REFERENCES {table} ({key})" in statements


def test_reference_adapted_classes_equal_the_originals_except_for_the_db_prefix(reference_run, reference_models):
    """
    **Validates: Requirements 6.1** (ALC-X: sin refactorizar la lógica de negocio)

    Cada clase adaptada es la original con `db.X` convertido en `X` y `db.Model` en `Base`: mismas
    columnas con los mismos argumentos (incluidos los `default=` y `onupdate=` del lado Python), mismas
    relaciones y mismos métodos, sin cambios.
    """
    for model in reference_models:
        adapted = class_named(ast.parse(adapted_source(reference_run.out, model.stem)), model.node.name)
        assert [ast.unparse(base) for base in adapted.bases] == ["Base"], model.node.name

        original_body = body_without_docstring(model.node)
        adapted_body = body_without_docstring(adapted)
        assert len(adapted_body) == len(original_body), f"{model.node.name}: cambió el número de sentencias de la clase"
        for original, got in zip(original_body, adapted_body):
            assert normalized_dump(original) == ast.dump(got), (
                f"{model.node.name}: una sentencia de la clase cambió al adaptarla:\n"
                f"  original: {ast.unparse(original)}\n"
                f"  adaptada: {ast.unparse(got)}")


def test_reference_monolith_has_no_adaptation_warnings(reference_run):
    """
    Control de A5 y A6 (design.md: "las reglas A5 y A6 no se activan en el Monolito_Referencia"): sus
    modelos solo usan `default=` del lado Python y ningún método usa `db.session`, así que el informe no
    trae avisos de adaptación.
    """
    assert adaptation_warnings(reference_run.out) == []


def test_generator_leaves_every_monolith_file_unchanged(tmp_path):
    """
    **Validates: Requirements 6.1, 6.4** (el Skill solo lee el monolito)

    Hash de todos los archivos de una copia del Monolito_Referencia antes y después de ejecutar el
    generador con la salida FUERA del árbol: iguales, sin archivos nuevos ni eliminados.
    """
    root = copy_monolith(REFERENCE_MONOLITH, tmp_path / "monolith")
    out = tmp_path / "out"
    before = tree_digest(root)

    run = run_generator(root, out, tmp_path / "work")

    require_success(run)
    assert created_files(out), "el generador no escribió nada en la salida: la prueba pasaría en vacío"
    assert not out.resolve().is_relative_to(root.resolve()), "la salida debe quedar fuera del árbol del monolito"
    after = tree_digest(root)
    assert after == before, f"el generador cambió el monolito: {describe_changes(before, after)}"


# ---------------------------------------------------------------------------
# Reglas de adaptación A1 a A6 (design.md, "Reglas de adaptación de modelos")
# ---------------------------------------------------------------------------

A1_TO_A4_SOURCE = '''\
from app.extensions import db


class Categoria(db.Model):
    __tablename__ = 'categorias'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False, unique=True)


class Producto(db.Model):
    __tablename__ = 'productos'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    precio = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    categoria_id = db.Column(db.Integer, db.ForeignKey('categorias.id'), nullable=False)
    categoria = db.relationship('Categoria', backref='productos')
'''


@pytest.fixture(scope="module")
def a1_to_a4_run(tmp_path_factory) -> Tuple[GeneratorRun, Path]:
    base = tmp_path_factory.mktemp("s02_models_a1_a4")
    root = build_monolith(base / "monolith", {"producto.py": A1_TO_A4_SOURCE})
    return require_success(run_generator(root, base / "out", base / "work")), base / "work"


def test_a1_flask_extension_import_becomes_sqlalchemy_imports_and_base(a1_to_a4_run):
    """
    **Validates: Requirements 6.1, 6.2** (A1)

    `from app.extensions import db` -> `from sqlalchemy import ...` y `from .base import Base`. Solo se
    importan los tipos que se usan, y no queda ningún import de `app`, `flask` ni `flask_sqlalchemy`.
    """
    run, _ = a1_to_a4_run
    tree = ast.parse(adapted_source(run.out, "producto"))

    imports = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
    roots = imported_roots(tree)
    assert not roots & {"app", "flask", "flask_sqlalchemy"}, f"imports de Flask o del monolito: {sorted(roots)}"
    assert any(isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "sqlalchemy" for node in imports)

    names = sqlalchemy_imported_names(tree)
    assert {"Column", "Integer", "String", "Numeric", "ForeignKey", "relationship"} <= names
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert names <= used, f"imports de sqlalchemy que no se usan: {sorted(names - used)}"

    base_imports = [node for node in imports if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module == "base"]
    assert base_imports and [alias.name for alias in base_imports[0].names] == ["Base"], "falta `from .base import Base`"


def test_a2_db_model_base_class_becomes_base(a1_to_a4_run):
    """**Validates: Requirements 6.1** (A2)"""
    run, _ = a1_to_a4_run
    text = adapted_source(run.out, "producto")
    tree = ast.parse(text)

    for name in ("Categoria", "Producto"):
        assert [ast.unparse(base) for base in class_named(tree, name).bases] == ["Base"], name
    assert "db.Model" not in text


def test_a3_db_column_and_db_types_become_sqlalchemy_names(a1_to_a4_run):
    """**Validates: Requirements 6.1** (A3: `db.Column(db.String(100), ...)` -> `Column(String(100), ...)`)"""
    run, _ = a1_to_a4_run
    tree = ast.parse(adapted_source(run.out, "producto"))

    assert same_expression(value_of(tree, "Categoria", "nombre"), "Column(String(100), nullable=False, unique=True)")
    assert same_expression(value_of(tree, "Producto", "precio"), "Column(Numeric(10, 2), nullable=False, default=0)")
    assert same_expression(value_of(tree, "Producto", "categoria"), "relationship('Categoria', backref='productos')")
    assert "db" not in {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}, "queda algún `db.` sin traducir"


def test_a4_db_foreign_key_becomes_foreign_key_and_compiles_to_postgresql(a1_to_a4_run):
    """**Validates: Requirements 6.1, 6.3** (A4: `db.ForeignKey('clientes.id')` -> `ForeignKey('clientes.id')`)"""
    run, work = a1_to_a4_run
    tree = ast.parse(adapted_source(run.out, "producto"))

    assert same_expression(
        value_of(tree, "Producto", "categoria_id"),
        "Column(Integer, ForeignKey('categorias.id'), nullable=False)")
    data = import_adapted(run.out, work)
    assert len(data["statements"]) == 2
    productos = next(s for s in data["statements"] if s.lstrip().startswith("CREATE TABLE productos"))
    assert "FOREIGN KEY(categoria_id) REFERENCES categorias (id)" in productos


A5_CASES = [
    pytest.param("db.DateTime", "text(\"(datetime('now'))\")", "func.now()", "func", "DEFAULT now()",
                 ("datetime(",), id="datetime-now-regla-A5"),
    pytest.param("db.DateTime", "text('CURRENT_TIMESTAMP')", "func.now()", "func", "DEFAULT now()",
                 ("CURRENT_TIMESTAMP",), id="current-timestamp"),
    pytest.param("db.Boolean", "'1'", "true()", "true", "DEFAULT true", ("'1'",), id="booleano-1"),
    pytest.param("db.Boolean", "'0'", "false()", "false", "DEFAULT false", ("'0'",), id="booleano-0"),
]


@pytest.mark.parametrize("column_type,default,expected,needed_import,expected_ddl,residue", A5_CASES)
def test_a5_sqlite_server_default_is_translated_for_postgresql(
        column_type, default, expected, needed_import, expected_ddl, residue, tmp_path):
    """
    **Validates: Requirements 6.1, 6.2, 6.3** (A5)

    `server_default=text("(datetime('now'))")` -> `server_default=func.now()`; en la misma regla del
    adaptador (C02.1), `CURRENT_TIMESTAMP` -> `func.now()` y `'1'`/`'0'` en booleanos -> `true()`/`false()`.
    El Monolito_Referencia solo usa `default=` del lado Python, por eso la regla necesita su propio caso.
    """
    source = (
        "from sqlalchemy import text\n"
        "from app.extensions import db\n\n\n"
        "class Evento(db.Model):\n"
        "    __tablename__ = 'eventos'\n\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        f"    registrado = db.Column({column_type}, nullable=False, server_default={default})\n")
    root = build_monolith(tmp_path / "monolith", {"evento.py": source})
    run = require_success(run_generator(root, tmp_path / "out", tmp_path / "work"))

    text = adapted_source(run.out, "evento")
    tree = ast.parse(text)
    server_default = keyword_value(value_of(tree, "Evento", "registrado"), "server_default")
    assert server_default is not None and same_expression(server_default, expected), (
        f"server_default adaptado: {ast.unparse(server_default) if server_default else None}; se esperaba {expected}")
    assert needed_import in sqlalchemy_imported_names(tree), f"falta importar {needed_import} desde sqlalchemy"
    server_default_line = next(line for line in text.splitlines() if "server_default" in line)
    for fragment in residue:
        assert fragment not in server_default_line, f"queda SQLite en el server_default: {server_default_line}"
    data = import_adapted(run.out, tmp_path / "work")
    assert len(data["statements"]) == 1
    assert expected_ddl in data["statements"][0], data["statements"][0]


A6_TEMPLATE = '''\
from app.extensions import db


class Pedido(db.Model):
    __tablename__ = 'pedidos'

    id = db.Column(db.Integer, primary_key=True)
    estado = db.Column(db.String(20), nullable=False, default='nuevo')

    def pendientes(self):
        return {usage}
'''


@pytest.mark.parametrize("usage", [
    pytest.param("db.session.query(Pedido).filter_by(estado='nuevo').all()", id="db.session"),
    pytest.param("db.Query(Pedido).all()", id="db.Query"),
])
def test_a6_db_session_or_db_query_in_a_method_is_left_unchanged_and_listed_in_adaptation_warnings(usage, tmp_path):
    """
    **Validates: Requirements 6.1, 6.2** (A6; ALC-X: sin refactorizar la lógica de negocio)

    El método con `db.session` o `db.Query` queda tal cual (sin traducir), el resto del modelo sí se
    adapta, el aviso con archivo y línea figura en `adaptation_warnings` del informe, y la copia se
    sigue importando sin Flask porque `db` solo se resolvería al llamar el método.
    """
    source = A6_TEMPLATE.format(usage=usage)
    root = build_monolith(tmp_path / "monolith", {"pedido.py": source})
    run = require_success(run_generator(root, tmp_path / "out", tmp_path / "work"))

    adapted_text = adapted_source(run.out, "pedido")
    adapted = ast.parse(adapted_text)
    assert ast.dump(method_named(adapted, "Pedido", "pendientes")) == ast.dump(method_named(ast.parse(source), "Pedido", "pendientes")), (
        "el método con db.session / db.Query debe quedar sin cambios")
    assert same_expression(value_of(adapted, "Pedido", "id"), "Column(Integer, primary_key=True)")

    warnings = adaptation_warnings(run.out)
    mentions = [warning for warning in warnings if "pedido.py" in json.dumps(warning, ensure_ascii=False)]
    assert mentions, f"ningún aviso de adaptation_warnings nombra el archivo pedido.py: {warnings}"
    numbers = {int(number) for number in re.findall(r"\d+", json.dumps(mentions, ensure_ascii=False))}
    marker = usage.split("(")[0]
    lines = {line for line in (line_of(source, marker), line_of(adapted_text, marker)) if line}
    assert numbers & lines, f"el aviso no indica la línea del uso `{marker}` (línea {sorted(lines)}): {mentions}"

    data = import_adapted(run.out, tmp_path / "work")
    assert len(data["statements"]) == 1


def test_model_imports_between_model_files_become_relative(tmp_path):
    """
    **Validates: Requirements 6.2** (C02.1: `from app.models.x import Y` -> `from .x import Y`)

    Sin esta traducción la copia importaría `app.models`, que no existe fuera del monolito.
    """
    marca = (
        "from app.extensions import db\n\n\n"
        "class Marca(db.Model):\n"
        "    __tablename__ = 'marcas'\n\n"
        "    id = db.Column(db.Integer, primary_key=True)\n")
    articulo = (
        "from app.extensions import db\n"
        "from app.models.marca import Marca\n\n\n"
        "class Articulo(db.Model):\n"
        "    __tablename__ = 'articulos'\n\n"
        "    id = db.Column(db.Integer, primary_key=True)\n"
        "    marca_id = db.Column(db.Integer, db.ForeignKey('marcas.id'), nullable=True)\n\n"
        "    def tabla_de_la_marca(self):\n"
        "        return Marca.__tablename__\n")
    root = build_monolith(tmp_path / "monolith", {"marca.py": marca, "articulo.py": articulo})
    run = require_success(run_generator(root, tmp_path / "out", tmp_path / "work"))

    tree = ast.parse(adapted_source(run.out, "articulo"))
    relative = [node for node in tree.body if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module == "marca"]
    assert relative and [alias.name for alias in relative[0].names] == ["Marca"], "falta `from .marca import Marca`"
    assert not [node for node in tree.body if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("app")]
    data = import_adapted(run.out, tmp_path / "work")
    assert sorted(data["tables"]) == ["articulos", "marcas"]
    assert len(data["statements"]) == 2


# ---------------------------------------------------------------------------
# Property 10: la adaptación de modelos preserva la forma y no depende de Flask
# ---------------------------------------------------------------------------

_CLASS_NAMES = ("Alfa", "Beta", "Gamma", "Delta")
_FILE_STEMS = ("pieza", "taller")
_COLUMN_CHOICES = (
    ("nombre", "db.String(80)"), ("codigo", "db.String(20)"), ("precio", "db.Numeric(10, 2)"),
    ("cantidad", "db.Integer"), ("activo", "db.Boolean"), ("creado", "db.DateTime"),
    ("notas", "db.Text"), ("peso", "db.Float"),
)


@dataclass(frozen=True)
class SyntheticModel:
    class_name: str
    table: str
    columns: Tuple[Tuple[str, str, bool], ...]  # (nombre, tipo `db.X`, nullable)
    parent_table: Optional[str]                 # tabla de un modelo anterior (sin ciclos por construcción)

    def source(self) -> str:
        lines = [f"class {self.class_name}(db.Model):", f"    __tablename__ = '{self.table}'", "",
                 "    id = db.Column(db.Integer, primary_key=True)"]
        for name, type_source, nullable in self.columns:
            lines.append(f"    {name} = db.Column({type_source}, nullable={nullable})")
        if self.parent_table:
            lines.append(f"    {self.parent_table}_id = db.Column(db.Integer, db.ForeignKey('{self.parent_table}.id'), nullable=True)")
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class SyntheticMonolith:
    """Un `MonolithTree` de `monolith_trees()` (endpoints) más modelos Flask-SQLAlchemy generados."""
    tree: MonolithTree
    model_files: Tuple[Tuple[str, Tuple[SyntheticModel, ...]], ...]

    @property
    def models(self) -> List[SyntheticModel]:
        return [model for _, group in self.model_files for model in group]

    def describe(self) -> str:
        return (f"{len(self.tree.modules)} blueprint(s); modelos: "
                + ", ".join(f"{stem}.py:{[m.table for m in group]}" for stem, group in self.model_files))

    def write(self, root: Path) -> Path:
        self.tree.write(root)
        files = {"app/extensions.py": EXTENSIONS_SOURCE}
        exports = []
        for stem, group in self.model_files:
            files[f"app/models/{stem}.py"] = "from app.extensions import db\n\n\n" + "\n\n".join(m.source() for m in group)
            exports.append(f"from .{stem} import {', '.join(m.class_name for m in group)}")
        files["app/models/__init__.py"] = "\n".join(exports) + "\n"
        return write_files(root, files)


@st.composite
def synthetic_monoliths(draw) -> SyntheticMonolith:
    """Árbol de endpoints de `monolith_trees()` (solo lectura) y de 1 a 4 modelos en 1 o 2 archivos."""
    tree = draw(monolith_trees(min_modules=1, max_modules=2))
    layout = draw(st.lists(st.integers(min_value=1, max_value=2), min_size=1, max_size=2))
    files, earlier, index = [], [], 0
    for stem, size in zip(_FILE_STEMS, layout):
        group = []
        for _ in range(size):
            class_name = _CLASS_NAMES[index]
            index += 1
            picked = draw(st.lists(st.sampled_from(_COLUMN_CHOICES), unique_by=lambda choice: choice[0], max_size=3))
            columns = tuple((name, type_source, draw(st.booleans())) for name, type_source in picked)
            parent = draw(st.one_of(st.none(), st.sampled_from(earlier))) if earlier else None
            model = SyntheticModel(class_name, class_name.lower() + "s", columns, parent)
            group.append(model)
            earlier.append(model.table)
        files.append((stem, tuple(group)))
    return SyntheticMonolith(tree, tuple(files))


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow],
          phases=(Phase.explicit, Phase.reuse, Phase.generate))
@given(monolith=synthetic_monoliths())
def test_property_10_model_adaptation_preserves_shape_and_does_not_depend_on_flask(monolith):
    """
    **Property 10: La adaptación de modelos preserva la forma y no depende de Flask.**

    Para todo monolito con modelos Flask-SQLAlchemy (sobre un árbol de `monolith_trees()`): el Skill
    escribe copias adaptadas que se importan con `flask` y `flask_sqlalchemy` bloqueados, y el número
    de `CREATE TABLE` que compilan con el dialecto PostgreSQL es igual al de modelos detectados (una
    tabla por modelo, con el mismo nombre).

    **Validates: Requirements 6.1, 6.2, 6.3**
    """
    with tempfile.TemporaryDirectory(prefix="s02_models_") as scratch_dir:
        scratch = Path(scratch_dir)
        root = monolith.write(scratch / "monolith")

        run = require_success(run_generator(root, scratch / "out", scratch / "work"))
        data = import_adapted(run.out, scratch / "work")

        detected = detected_models(root)
        assert detected == len(monolith.models) >= 1, f"el Skill detectó {detected} modelos; {monolith.describe()}"
        assert len(data["statements"]) == detected, (
            f"{len(data['statements'])} CREATE TABLE compilados, {detected} modelos detectados; {monolith.describe()}")
        assert sorted(data["tables"]) == sorted(model.table for model in monolith.models)
        assert data["blocked_modules_loaded"] == []
