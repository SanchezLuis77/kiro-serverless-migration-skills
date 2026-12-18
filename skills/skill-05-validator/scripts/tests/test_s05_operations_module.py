"""
test_s05_operations_module.py: API de `operations.py` (tarea 16.20, C05.5; R18.1 a R18.5; cláusulas OG y ALC-X;
`docs/ITERACION_SKILL_05.md`, fila 11).
`OperationsBuilder` lee el Manifiesto (un diccionario) y la salida de los Skills 02 a 04 (plantillas, modelos adaptados) y
devuelve los archivos de `operations/` como bytes; `write` los escribe. No ejecuta nada de lo que genera. El contrato de
`--generate operations` (28 eventos, pruebas de handler, authorizer y función prefirmada, script de datos, `env.json` y
guía) lo fija `test_s05_operations.py` con el Validador como subproceso; este archivo no repite esas pruebas y fija la API
del módulo con ejemplos sintéticos y pequeños (sin ejecutar los Skills 01 a 04).
Qué fija este archivo
  * API: `OperationsBuilder(manifest, serverless_dir).build(operations_dir=None)` devuelve `OperationsOutput` (`files`:
    ruta relativa con `/` a `operations/` -> bytes; `notes`: avisos en español; `destination`) y no toca el disco;
    `write(operations_dir=None)` escribe exactamente esos archivos (UTF-8 sin BOM, LF) en `<serverless_dir>/operations`
    por defecto; `generate_operations(ruta_del_manifiesto, serverless_dir, operations_dir=None)` lee el Manifiesto (con o
    sin BOM), escribe y devuelve lo mismo; un Manifiesto ilegible lanza `OperationsError` (subclase de `ValueError`).
  * Selección y nombres: un evento y una prueba por endpoint sin transformación arquitectónica; ningún evento ni prueba
    para el que la requiere; los nombres de módulo se sanean para el archivo (`test_handlers_<modulo>.py`) y para la
    variable (`HANDLER_PATH_<MODULO>`); la salida no depende del orden del Manifiesto.
  * `env.json`: reglas de valores (`!Ref` a un parámetro con valor por defecto, literales, parámetros SSM, secretos,
    importaciones), unión de las variables de una función que aparece en varias plantillas, mezcla con `Globals`, una
    plantilla ilegible se informa en `notes` y no detiene la generación.
  * Script de datos: sin modelos adaptados no se escribe y la nota nombra la carpeta; con modelos se ejecuta (la prueba lo
    lanza, el módulo nunca) contra SQLite y cubre tipos de columna, claves foráneas, longitudes y valores por defecto;
    la contraseña no aparece aunque tenga `@` o `/`.
  * Guía: elige la plantilla de la última fase, añade la de la función prefirmada, nombra `env.json` con la ruta relativa
    al lugar donde se ejecuta SAM y explica los límites (datos solo de desarrollo, `CodeUri`, marcadores `REEMPLAZAR`).
  * Higiene del módulo y de lo generado: solo biblioteca estándar, sin programas externos ni red, Python 3.9, sin datos
    personales, bloque común `professional-review` con los textos de `_test_support/policy.py`, determinista.
Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_operations_module.py -q
"""
import ast
import copy
import importlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

import pytest

from _test_support import policy

SCRIPTS = Path(__file__).resolve().parent.parent
MODULE_PATH = SCRIPTS / "operations.py"

ALLOWED_IMPORTS = {"ast", "dataclasses", "json", "os", "pathlib", "re", "sys", "typing", "template_inventory"}
FORBIDDEN_IMPORTS = {"subprocess", "runpy", "importlib", "socket", "urllib", "http", "shutil", "ctypes", "multiprocessing"}
FORBIDDEN_BUILTINS = {"exec", "eval", "compile", "input", "__import__"}
FORBIDDEN_METHODS = {"system", "popen", "run", "Popen", "urlopen", "connect", "exec_module", "spec_from_file_location",
                     "import_module", "run_path", "run_module", "unlink", "rmdir", "rmtree", "rename", "replace"}
# Cadenas privadas armadas por partes: este archivo es público y no debe contenerlas completas.
PRIVATE = ("lsan" + "cheor", "C:" + "\\Users", "Desk" + "top", "/ho" + "me/")
EXAMPLE_ACCOUNT = "123456789012"
BEGIN_MARK, END_MARK = "# BEGIN common:professional-review", "# END common:professional-review"


# ---------------------------------------------------------------------------
# Entradas sintéticas
# ---------------------------------------------------------------------------

def endpoint(endpoint_id: str, method: str, path: str, auth: bool = True, admin: bool = False, transformation: bool = False):
    return {"id": endpoint_id, "method": method, "path": path, "auth_required": auth, "admin_required": admin,
            "requires_architectural_transformation": transformation}


MANIFEST = {
    "modules": [
        {"name": "clientes", "endpoints": [
            endpoint("clientes.listar", "GET", "/api/clientes/"),
            endpoint("clientes.obtener", "GET", "/api/clientes/{cliente_id}"),
            endpoint("clientes.crear", "POST", "/api/clientes/"),
            endpoint("clientes.eliminar", "DELETE", "/api/clientes/{cliente_id}", admin=True),
        ]},
        {"name": "mi-modulo", "endpoints": [endpoint("mi-modulo.estado", "GET", "/api/estado", auth=False)]},
        {"name": "adjuntos", "endpoints": [endpoint("adjuntos.subir", "POST", "/api/adjuntos/{id}", transformation=True)]},
    ]
}

API_TEMPLATE = """\
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Parameters:
  EnvironmentName:
    Type: String
    Default: taller
  LogLevel:
    Type: String
    Default: INFO
  DBName:
    Type: 'AWS::SSM::Parameter::Value<String>'
    Default: '/taller/db/name'
  JWTSecretKey:
    Type: String
    NoEcho: true
Resources:
  ClientesFunction:
    Type: AWS::Serverless::Function
    Properties:
      Handler: handler.handler
      Environment:
        Variables:
          ENVIRONMENT: !Ref EnvironmentName
          LOG_LEVEL: !Ref LogLevel
          DB_NAME: !Ref DBName
          JWT_SECRET_KEY: !Ref JWTSecretKey
          FIXED_FLAG: 'on'
          TABLE:
            Fn::ImportValue: !Sub '${EnvironmentName}-Table'
          WITH_ACCOUNT: arn:aws:s3:::bucket-999988887777
"""
PHASE_2_EXTRA = """\
  ClientesFunction2:
    Type: AWS::Serverless::Function
    Properties:
      Handler: handler.handler
"""
GLOBALS_TEMPLATE = """\
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Parameters:
  AllowedOrigin:
    Type: String
    Default: 'https://localhost:3000'
Globals:
  Function:
    Environment:
      Variables:
        SHARED: shared-value
        ALLOWED_ORIGIN: !Ref AllowedOrigin
Resources:
  PresignedFunction:
    Type: AWS::Serverless::Function
    Properties:
      CodeUri: presigned-function/
      Environment:
        Variables:
          BUCKET_NAME: !ImportValue
            Fn::Sub: '${Stack}-BucketName'
"""

MODELS_BASE = "from sqlalchemy.orm import declarative_base\nBase = declarative_base()\n"
MODELS_INIT = "from .base import Base\nfrom .cliente import Cliente\nfrom .pedido import Pedido\n"
MODEL_CLIENTE = """\
from sqlalchemy import JSON, Boolean, Column, Date, Enum, Float, Integer, Numeric, String, Text
from .base import Base


class Cliente(Base):
    __tablename__ = 'clientes'
    id = Column(Integer, primary_key=True)
    email = Column(String(40), unique=True, nullable=False)
    nombre = Column(String(5), nullable=False)
    activo = Column(Boolean, nullable=False, default=False)
    nivel = Column(Enum('basico', 'pro', name='nivel'), nullable=False)
    saldo = Column(Numeric(10, 2), nullable=False)
    ratio = Column(Float, nullable=True)
    alta = Column(Date, nullable=False)
    notas = Column(Text, nullable=True)
    extra = Column(JSON, nullable=True)
"""
MODEL_PEDIDO = """\
from sqlalchemy import Column, ForeignKey, Integer, String
from .base import Base


class Pedido(Base):
    __tablename__ = 'pedidos'
    id = Column(Integer, primary_key=True)
    cliente_id = Column(Integer, ForeignKey('clientes.id'), nullable=False)
    padre_id = Column(Integer, ForeignKey('pedidos.id'), nullable=True)
    codigo = Column(String(12), unique=True, nullable=False)
"""


def put(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def make_serverless(root: Path, models: bool = True, templates: bool = True) -> Path:
    """`serverless-output/` sintético: dos fases del API, la plantilla de la función prefirmada y modelos adaptados."""
    serverless = root / "serverless-output"
    serverless.mkdir(parents=True)
    if templates:
        put(serverless, "strangler/phases/template-api-phase-1.yaml", API_TEMPLATE)
        put(serverless, "strangler/phases/template-api-phase-2.yaml", API_TEMPLATE + PHASE_2_EXTRA)
        put(serverless, "strangler/phases/template-api-phase-10.yaml", API_TEMPLATE + PHASE_2_EXTRA)
        put(serverless, "uploads/template-presigned-lambda.yaml", GLOBALS_TEMPLATE)
    if models:
        base = "persistence/db-layer/models/"
        put(serverless, base + "base.py", MODELS_BASE)
        put(serverless, base + "__init__.py", MODELS_INIT)
        put(serverless, base + "cliente.py", MODEL_CLIENTE)
        put(serverless, base + "pedido.py", MODEL_PEDIDO)
    return serverless


@pytest.fixture(scope="module")
def ops():
    """El módulo bajo prueba, importado desde `scripts/`."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module("operations")


@pytest.fixture
def serverless(tmp_path) -> Path:
    return make_serverless(tmp_path)


def build(ops, serverless_dir: Path, manifest: Dict[str, Any] = None, destination: Any = None):
    return ops.OperationsBuilder(copy.deepcopy(MANIFEST if manifest is None else manifest), serverless_dir).build(destination)


def files_on_disk(root: Path) -> List[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()) if root.exists() else []


def text_of(output, name: str) -> str:
    assert name in output.files, f"falta {name}; hay {sorted(output.files)}"
    return output.files[name].decode("utf-8")


# ---------------------------------------------------------------------------
# API: build, write y generate_operations
# ---------------------------------------------------------------------------

def test_build_returns_the_files_as_bytes_and_does_not_touch_the_disk(ops, serverless):
    before = files_on_disk(serverless)
    output = build(ops, serverless)
    assert files_on_disk(serverless) == before, "build no escribe"
    assert not (serverless / "operations").exists()
    assert output.destination == serverless / "operations"
    assert all(isinstance(data, bytes) for data in output.files.values())
    assert set(output.files) == {
        "events/clientes.listar.json", "events/clientes.obtener.json", "events/clientes.crear.json",
        "events/clientes.eliminar.json", "events/mi-modulo.estado.json",
        "tests/test_handlers_clientes.py", "tests/test_handlers_mi_modulo.py",
        "tests/test_authorizer.py", "tests/test_presigned_upload.py",
        "seed_dev_data.py", "env.json", "LOCAL_DEV.md",
    }


def test_write_writes_exactly_the_built_files_with_utf8_without_bom_and_lf(ops, serverless):
    output = ops.OperationsBuilder(copy.deepcopy(MANIFEST), serverless).write()
    ops_dir = serverless / "operations"
    assert len(output.files) == 12, sorted(output.files)
    assert files_on_disk(ops_dir) == sorted(output.files)
    for name, data in output.files.items():
        assert (ops_dir / name).read_bytes() == data
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data, name
        data.decode("utf-8")
        assert data.endswith(b"\n"), f"{name} termina con un salto de línea"
    again = ops.OperationsBuilder(copy.deepcopy(MANIFEST), serverless).write()
    assert again.files == output.files, "escribir dos veces sobre la misma carpeta da lo mismo"


def test_write_to_another_folder_changes_the_relative_references(ops, tmp_path):
    serverless = make_serverless(tmp_path)
    elsewhere = tmp_path / "otra-carpeta" / "ops"
    output = ops.OperationsBuilder(copy.deepcopy(MANIFEST), serverless).write(elsewhere)
    assert output.destination == elsewhere and files_on_disk(elsewhere) == sorted(output.files)
    assert not (serverless / "operations").exists()
    models = os.path.relpath(serverless / "persistence" / "db-layer", elsewhere).replace(os.sep, "/")
    assert f'"{models}"' in text_of(output, "seed_dev_data.py")
    authorizer = os.path.relpath(serverless / "strangler" / "authorizer" / "lambda_function.py",
                                 elsewhere / "tests").replace(os.sep, "/")
    assert f'"{authorizer}"' in text_of(output, "tests/test_authorizer.py")
    env_arg = os.path.relpath(elsewhere / "env.json", serverless).replace(os.sep, "/")
    assert f"--env-vars {env_arg}" in text_of(output, "LOCAL_DEV.md")


def test_the_same_inputs_give_the_same_bytes_whatever_the_manifest_order(ops, serverless):
    first = build(ops, serverless)
    assert len(first.files) == 12
    reordered = copy.deepcopy(MANIFEST)
    reordered["modules"].reverse()
    for module in reordered["modules"]:
        module["endpoints"].reverse()
    second = build(ops, serverless, reordered)
    assert second.files == first.files and second.notes == first.notes


def test_generate_operations_reads_a_manifest_with_bom_writes_and_returns_the_output(ops, serverless, tmp_path):
    manifest = tmp_path / "migration-manifest.json"
    manifest.write_bytes(b"\xef\xbb\xbf" + json.dumps(MANIFEST).encode("utf-8"))
    output = ops.generate_operations(manifest, serverless)
    assert files_on_disk(serverless / "operations") == sorted(output.files) and "env.json" in output.files


@pytest.mark.parametrize("content", [None, "", "{no es json", "[1, 2]"], ids=["missing", "empty", "broken", "not-an-object"])
def test_an_unreadable_manifest_is_a_controlled_error_that_names_only_the_file(ops, serverless, tmp_path, content):
    manifest = tmp_path / "migration-manifest.json"
    if content is not None:
        manifest.write_text(content, encoding="utf-8")
    with pytest.raises(ops.OperationsError) as caught:
        ops.generate_operations(manifest, serverless)
    assert isinstance(caught.value, ValueError)
    message = str(caught.value)
    assert manifest.name in message and "\n" not in message and str(tmp_path) not in message
    assert not (serverless / "operations").exists(), "con un Manifiesto ilegible no se escribe nada"


def test_a_manifest_without_endpoints_still_gives_the_fixed_artifacts(ops, serverless):
    output = build(ops, serverless, {"modules": []})
    assert set(output.files) == {"tests/test_authorizer.py", "tests/test_presigned_upload.py", "seed_dev_data.py",
                                 "env.json", "LOCAL_DEV.md"}


# ---------------------------------------------------------------------------
# Selección de endpoints, nombres y eventos
# ---------------------------------------------------------------------------

def test_the_endpoint_with_an_architectural_transformation_has_no_event_and_no_test(ops, serverless):
    output = build(ops, serverless)
    assert "events/adjuntos.subir.json" not in output.files
    assert "tests/test_handlers_adjuntos.py" not in output.files
    assert "HANDLER_PATH_ADJUNTOS" not in text_of(output, "LOCAL_DEV.md"), "la guía no pide la ruta de un handler sin prueba"


def test_module_names_are_cleaned_for_the_file_name_and_the_path_variable(ops, serverless, tmp_path):
    output = build(ops, serverless)
    source = text_of(output, "tests/test_handlers_mi_modulo.py")
    assert 'PATH_VARIABLE = "HANDLER_PATH_MI_MODULO"' in source and 'FUNCTION_VARIABLE = "HANDLER_FUNCTION_MI_MODULO"' in source
    assert "mi-modulo.estado" in source, "el id del endpoint se conserva en el id de la prueba"
    stub = put(tmp_path, "stub/handler.py", 'import json\n\n\ndef handler(event, context):\n'
               '    return {"statusCode": 200, "headers": {}, "body": json.dumps({"ok": True})}\n')
    ops.OperationsBuilder(copy.deepcopy(MANIFEST), serverless).write()
    target = serverless / "operations" / "tests" / "test_handlers_mi_modulo.py"
    for variables, outcome in (({"HANDLER_PATH_MI_MODULO": str(stub)}, "passed"), ({}, "skipped")):
        env = {k: v for k, v in os.environ.items() if not k.startswith("HANDLER_")}
        env.update(variables, PYTHONDONTWRITEBYTECODE="1")
        report = tmp_path / f"junit-{outcome}.xml"
        proc = subprocess.run([sys.executable, "-m", "pytest", str(target), "-q", "-p", "no:cacheprovider",
                               "--rootdir", str(serverless / "operations"), f"--junitxml={report}"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=300)
        assert proc.returncode == 0, proc.stdout[-600:] + proc.stderr[-300:]
        # pytest escribe una prueba que pasa como `<testcase .../>` (sin `</testcase>`): se lee el XML, no se busca con una regex.
        cases = list(ET.parse(report).getroot().iter("testcase"))
        assert len(cases) == 1 and "mi-modulo.estado" in cases[0].get("name", ""), "el id del endpoint figura en el id de la prueba"
        skipped = cases[0].findall("skipped")
        assert bool(skipped) == (outcome == "skipped") and not cases[0].findall("failure") and not cases[0].findall("error")
        if outcome == "skipped":
            message = " ".join((item.get("message") or "") + " " + (item.text or "") for item in skipped)
            assert "HANDLER_PATH_MI_MODULO" in message and "no existe" in message, "el mensaje nombra la variable"


def test_events_describe_each_endpoint_with_a_marker_token_and_no_clock(ops, serverless):
    output = build(ops, serverless)
    one = json.loads(text_of(output, "events/clientes.obtener.json"))
    assert one["httpMethod"] == "GET" and one["resource"] == "/api/clientes/{cliente_id}"
    assert one["path"] == "/api/clientes/1" and one["pathParameters"] == {"cliente_id": "1"}
    assert one["headers"]["Authorization"] == "Bearer REEMPLAZAR_TOKEN_DE_PRUEBA"
    assert one["requestContext"]["authorizer"]["userRole"] == "tecnico" and one["body"] is None
    assert one["requestContext"]["accountId"] == EXAMPLE_ACCOUNT and one["isBase64Encoded"] is False
    assert list(one)[0] == "_warning" and one["_warning"] == policy.PROFESSIONAL_REVIEW_WARNING
    assert json.loads(text_of(output, "events/clientes.crear.json"))["body"] == "{}"
    assert json.loads(text_of(output, "events/clientes.eliminar.json"))["requestContext"]["authorizer"]["userRole"] == "admin"
    public = json.loads(text_of(output, "events/mi-modulo.estado.json"))
    assert "Authorization" not in public["headers"] and "authorizer" not in public["requestContext"]
    for name, data in output.files.items():
        if name.startswith("events/"):
            assert b"timestamp" not in data.lower() and b"requestTime" not in data, name


# ---------------------------------------------------------------------------
# env.json
# ---------------------------------------------------------------------------

def env_json(output) -> Dict[str, Dict[str, str]]:
    return json.loads(text_of(output, "env.json"))


def test_env_json_values_follow_the_rules_for_references_literals_ssm_secrets_and_imports(ops, serverless):
    environment = env_json(build(ops, serverless))
    assert environment["ClientesFunction"] == {
        "DB_NAME": "REEMPLAZAR_DB_NAME",             # parámetro SSM: su valor por defecto es una ruta, no el dato
        "ENVIRONMENT": "taller",                    # !Ref a un parámetro con valor por defecto
        "FIXED_FLAG": "on",                         # literal
        "JWT_SECRET_KEY": "REEMPLAZAR_JWT_SECRET_KEY",   # secreto: solo marcador
        "LOG_LEVEL": "INFO",
        "TABLE": "REEMPLAZAR_TABLE",                # Fn::ImportValue: no se resuelve localmente
        "WITH_ACCOUNT": "REEMPLAZAR_WITH_ACCOUNT",  # un literal con un identificador de cuenta real no se copia
    }
    assert list(environment) == sorted(environment), "claves de la raíz en orden"
    assert "_warning" not in environment, "SAM CLI exige que cada valor de la raíz sea un objeto"


def test_env_json_merges_globals_and_unions_the_variables_of_a_function_found_in_several_templates(ops, serverless):
    put(serverless, "strangler/phases/template-api-phase-3.yaml", API_TEMPLATE.replace(
        "          FIXED_FLAG: 'on'\n", "          FIXED_FLAG: 'on'\n          EXTRA_FROM_PHASE_3: x\n"))
    environment = env_json(build(ops, serverless))
    assert environment["ClientesFunction"]["EXTRA_FROM_PHASE_3"] == "x"
    assert set(environment["ClientesFunction"]) >= {"DB_NAME", "ENVIRONMENT", "EXTRA_FROM_PHASE_3"}
    assert environment["ClientesFunction2"] == {}, "una función sin variables conserva su entrada vacía"
    assert environment["PresignedFunction"] == {
        "ALLOWED_ORIGIN": "https://localhost:3000", "BUCKET_NAME": "REEMPLAZAR_BUCKET_NAME", "SHARED": "shared-value"}


def test_an_unreadable_template_is_named_in_the_notes_and_the_rest_is_generated(ops, serverless):
    put(serverless, "strangler/phases/template-api-phase-3.yaml", "Resources:\n\tTabulado: {}\n")
    output = build(ops, serverless)
    assert any("template-api-phase-3.yaml" in note for note in output.notes)
    assert not any(str(serverless) in note for note in output.notes), "los avisos no llevan rutas del equipo"
    assert "ClientesFunction" in env_json(output)


def test_without_templates_env_json_is_an_empty_object_and_the_guide_uses_a_placeholder(ops, tmp_path):
    serverless = make_serverless(tmp_path, templates=False)
    output = build(ops, serverless)
    assert env_json(output) == {}
    guide = text_of(output, "LOCAL_DEV.md")
    assert "-t <plantilla>" in guide and "sam local start-api" in guide
    assert any("plantilla" in note.lower() for note in output.notes)


# ---------------------------------------------------------------------------
# Script de datos
# ---------------------------------------------------------------------------

def test_without_adapted_models_no_seed_script_is_written_and_the_note_names_the_folder(ops, tmp_path):
    serverless = make_serverless(tmp_path, models=False)
    output = build(ops, serverless)
    assert "seed_dev_data.py" not in output.files
    assert any("persistence/db-layer/models" in note for note in output.notes)
    assert {"env.json", "LOCAL_DEV.md", "tests/test_authorizer.py"} <= set(output.files)
    assert "No se generó `seed_dev_data.py`" in text_of(output, "LOCAL_DEV.md"), "la guía no promete un script ausente"


def test_a_models_folder_without_tables_gives_no_seed_script(ops, tmp_path):
    serverless = make_serverless(tmp_path, models=False)
    put(serverless, "persistence/db-layer/models/__init__.py", "from .base import Base\n")
    put(serverless, "persistence/db-layer/models/base.py", MODELS_BASE)
    output = build(ops, serverless)
    assert "seed_dev_data.py" not in output.files and any("db-layer" in note for note in output.notes)


def run_python(args: List[str], env_extra: Dict[str, str] = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "PYTHONIOENCODING", "PYTHONUTF8")}
    env.update(env_extra or {}, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=env, timeout=300)


def sqlite_rows(url: str) -> Dict[str, int]:
    code = ("import json, sys\nfrom sqlalchemy import create_engine, inspect, text\nengine = create_engine(sys.argv[1])\n"
            "with engine.connect() as c:\n    print(json.dumps({t: c.execute(text('select count(*) from \"%s\"' % t)).scalar() "
            "for t in inspect(engine).get_table_names()}))\n")
    proc = run_python(["-c", code, url])
    assert proc.returncode == 0, proc.stderr[-400:]
    return json.loads(proc.stdout)


@pytest.fixture
def seeded_workspace(ops, serverless, tmp_path):
    """La salida escrita y una base SQLite con el esquema de los modelos sintéticos (lo que haría Alembic)."""
    pytest.importorskip("sqlalchemy")
    ops.OperationsBuilder(copy.deepcopy(MANIFEST), serverless).write()
    database = tmp_path / "dev.db"
    url = "sqlite:///" + database.as_posix()
    schema = ("import sys\nfrom sqlalchemy import create_engine\nsys.path.insert(0, sys.argv[1])\nimport models\n"
              "models.Base.metadata.create_all(create_engine(sys.argv[2]))\n")
    proc = run_python(["-c", schema, str(serverless / "persistence" / "db-layer"), url])
    assert proc.returncode == 0, proc.stderr[-400:]
    return serverless / "operations" / "seed_dev_data.py", url


def test_the_generated_seed_script_writes_every_table_only_after_the_target_is_confirmed(seeded_workspace):
    seed, url = seeded_workspace
    refused = run_python([str(seed), "--database-url", url])
    assert refused.returncode != 0 and "--confirm-target" in refused.stdout + refused.stderr
    assert "Traceback" not in refused.stderr and sum(sqlite_rows(url).values()) == 0
    done = run_python([str(seed), "--confirm-target", url], {"DATABASE_URL": url})
    assert done.returncode == 0, done.stdout + done.stderr
    assert sqlite_rows(url) == {"clientes": 3, "pedidos": 3}
    code = ("import sys\nfrom sqlalchemy import create_engine, text\nwith create_engine(sys.argv[1]).connect() as c:\n"
            "    print(c.execute(text('select max(length(nombre)), min(activo), count(distinct email), "
            "(select count(*) from pedidos p left join clientes k on k.id = p.cliente_id where k.id is null) "
            "from clientes')).fetchone())\n")
    stats = run_python(["-c", code, url]).stdout.strip()
    assert stats == "(5, 0, 3, 0)", f"nombre se recorta a 5, `activo` conserva su valor por defecto, emails distintos y claves íntegras: {stats}"


def test_running_the_generated_seed_script_twice_fails_cleanly_instead_of_duplicating(seeded_workspace):
    seed, url = seeded_workspace
    assert run_python([str(seed), "--database-url", url, "--confirm-target", url]).returncode == 0
    again = run_python([str(seed), "--database-url", url, "--confirm-target", url])
    assert again.returncode == 1 and "Traceback" not in again.stderr, again.stdout + again.stderr
    assert sqlite_rows(url) == {"clientes": 3, "pedidos": 3}


def test_the_seed_script_hides_the_password_even_when_it_contains_at_signs_and_slashes(seeded_workspace):
    seed, _ = seeded_workspace
    target = "postgresql://dev:Zq7secreto@con/arroba@127.0.0.1:1/devdb"
    for args in ([], ["--confirm-target", target + "-otro"]):
        proc = run_python([str(seed), "--database-url", target, *args])
        output = proc.stdout + proc.stderr
        assert proc.returncode != 0 and "127.0.0.1" in output and "devdb" in output
        assert "Zq7secreto" not in output and "con/arroba" not in output, output


# ---------------------------------------------------------------------------
# Guía local
# ---------------------------------------------------------------------------

def test_the_guide_points_to_the_last_phase_template_and_to_the_presigned_template(ops, serverless):
    guide = text_of(build(ops, serverless), "LOCAL_DEV.md")
    assert "sam local start-api -t strangler/phases/template-api-phase-10.yaml --env-vars operations/env.json" in guide
    assert "sam local start-api -t uploads/template-presigned-lambda.yaml --env-vars operations/env.json" in guide
    assert "HANDLER_PATH_CLIENTES" in guide and "HANDLER_PATH_MI_MODULO" in guide
    assert "AUTHORIZER_HANDLER_PATH" in guide and "PRESIGNED_HANDLER_PATH" in guide


def test_the_guide_states_the_limits_the_scope_and_the_warnings(ops, serverless):
    guide = text_of(build(ops, serverless), "LOCAL_DEV.md")
    assert policy.PROFESSIONAL_REVIEW_WARNING in guide and policy.PROPRIETARY_DEPENDENCY_NOTE in guide
    paragraphs = re.split(r"\n[ \t]*\n", guide)
    assert any(policy.PROFESSIONAL_REVIEW_PHRASE in p and "env.json" in p for p in paragraphs)
    assert "CodeUri" in guide and "REEMPLAZAR" in guide
    assert re.search(r"solo (?:para|de) datos de desarrollo", guide) and "producción" in guide
    assert "no ejecut" in guide.lower(), "dice que el Skill no ejecuta lo generado"
    assert not [p for p in PRIVATE if p in guide]


# ---------------------------------------------------------------------------
# Higiene del módulo y de lo generado
# ---------------------------------------------------------------------------

def module_tree() -> ast.AST:
    assert MODULE_PATH.is_file(), f"no existe {MODULE_PATH.name}"
    return ast.parse(MODULE_PATH.read_bytes().decode("utf-8"))


def test_the_module_imports_only_the_standard_library_and_the_sibling_inventory(ops):
    imported = set()
    for node in ast.walk(module_tree()):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            imported.add((node.module or "").split(".")[0])
    assert {"template_inventory", "dataclasses", "json"} <= imported, "control: el detector ve las importaciones"
    assert imported <= ALLOWED_IMPORTS, f"importaciones fuera de la lista: {sorted(imported - ALLOWED_IMPORTS)}"
    assert not imported & FORBIDDEN_IMPORTS


def test_the_module_never_launches_programs_loads_code_or_deletes_files(ops):
    calls = [node.func for node in ast.walk(module_tree()) if isinstance(node, ast.Call)]
    builtins_called = {func.id for func in calls if isinstance(func, ast.Name)}
    methods_called = {func.attr for func in calls if isinstance(func, ast.Attribute)}
    assert not builtins_called & FORBIDDEN_BUILTINS, sorted(builtins_called & FORBIDDEN_BUILTINS)
    assert not methods_called & FORBIDDEN_METHODS, sorted(methods_called & FORBIDDEN_METHODS)
    assert {"write_bytes", "dumps", "read_bytes"} <= methods_called, "control: el detector ve las llamadas del módulo"


def test_the_module_runs_on_python_3_9_and_has_no_private_data(ops):
    raw = MODULE_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    source = raw.decode("utf-8")
    tree = ast.parse(source, feature_version=(3, 9))
    assert "stdlib_module_names" not in source and re.search(r"[áéíóúñ]", source), "documentación en español"
    for node in ast.walk(tree):
        assert not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr)), f"línea {node.lineno}: `X | Y`"
        if isinstance(node, ast.Call):
            names = {keyword.arg for keyword in node.keywords}
            assert not ({"slots", "kw_only"} & names) and "strict" not in names, f"línea {node.lineno}"
    assert not [p for p in PRIVATE if p in source]
    assert not [n for n in re.findall(r"\b\d{12}\b", source) if n != EXAMPLE_ACCOUNT]


def test_the_common_block_texts_are_the_ones_the_policy_fixes(ops):
    assert ops.PROFESSIONAL_REVIEW_WARNING == policy.PROFESSIONAL_REVIEW_WARNING
    assert ops.PROPRIETARY_DEPENDENCY_NOTE == policy.PROPRIETARY_DEPENDENCY_NOTE
    source = MODULE_PATH.read_bytes().decode("utf-8")
    assert source.count(BEGIN_MARK) == 1 and source.index(BEGIN_MARK) < source.index("PROFESSIONAL_REVIEW_WARNING = (") \
        < source.index("PROPRIETARY_DEPENDENCY_NOTE = (") < source.index(END_MARK)


def test_generated_python_is_python_3_9_syntax_carries_the_common_block_and_leaks_nothing(ops, serverless):
    output = build(ops, serverless)
    python_files = {n: d.decode("utf-8") for n, d in output.files.items() if n.endswith(".py")}
    assert len(python_files) == 5
    for name, source in python_files.items():
        ast.parse(source, feature_version=(3, 9))
        begin, end = source.index(BEGIN_MARK), source.index(END_MARK)
        block = source[begin:end]
        assert begin < end and policy.PROFESSIONAL_REVIEW_PHRASE in " ".join(block.replace("#", " ").split()), name
        assert all(line.startswith("#") for line in source[begin:end].splitlines()), f"{name}: el bloque es solo comentarios"
    for name, data in output.files.items():
        text = data.decode("utf-8")
        assert str(serverless) not in text and str(serverless.parent) not in text, f"{name}: ruta del equipo"
        assert not [p for p in PRIVATE if p in text], name
        assert not [n for n in re.findall(r"(?<!\d)\d{12}(?!\d)", text) if n != EXAMPLE_ACCOUNT], name
    seed = python_files["seed_dev_data.py"]
    assert not re.search(r"://[^/\s:@<>'\"]+:[^/\s@<>'\"]+@", seed), "sin URL ni credenciales incrustadas"
