"""
Pruebas del empaquetado de las Lambdas de T3 (package_lambdas.py).

Reproducen el fallo del despliegue de noviembre: los zips se crearon pero las funciones no podían
arrancar. Aquí se abre cada zip, se comprueba su contenido y se importa el handler en un intérprete
aislado que solo ve lo que trae el zip más boto3 (lo que ofrece el runtime de Lambda).
"""
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import package_lambdas as pk  # noqa: E402

LINUX_ONLY_BINARIES = ("bcrypt/_bcrypt", "psycopg2/_psycopg", "greenlet/_greenlet")


def _pypi_reachable():
    import socket
    try:
        socket.create_connection(("pypi.org", 443), timeout=5).close()
        return True
    except OSError:
        return False


@pytest.fixture(scope="module")
def zips(tmp_path_factory):
    # El empaquetado descarga las dependencias de PyPI: sin red no se puede construir.
    if not _pypi_reachable():
        pytest.skip("sin acceso a PyPI: no se pueden construir los paquetes")
    out = tmp_path_factory.mktemp("zips")
    return pk.build_all(out)


def names(zip_path):
    with zipfile.ZipFile(zip_path) as archive:
        return archive.namelist()


# ---------------------------------------------------------------------------
# Estructura
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("func", pk.FUNCTIONS)
def test_shared_is_a_package_not_loose_files(zips, func):
    """Los handlers hacen `from shared.db import ...`: debe existir shared/__init__.py."""
    members = names(zips[func])
    assert "shared/__init__.py" in members and "shared/db.py" in members
    assert "db.py" not in members and "auth_utils.py" not in members


@pytest.mark.parametrize("func", pk.FUNCTIONS)
def test_handler_is_at_the_zip_root(zips, func):
    assert "handler.py" in names(zips[func])


@pytest.mark.parametrize("func", pk.FUNCTIONS)
def test_third_party_dependencies_the_handlers_import_are_bundled(zips, func):
    members = set(names(zips[func]))
    for package in ("jwt/__init__.py", "marshmallow/__init__.py", "sqlalchemy/__init__.py",
                    "bcrypt/__init__.py", "redis/__init__.py"):
        assert package in members, f"{package} falta en {func}.zip"


@pytest.mark.parametrize("func", pk.FUNCTIONS)
def test_runtime_provided_and_demo_skipped_packages_are_not_bundled(zips, func):
    top = {n.split("/")[0] for n in names(zips[func])}
    assert not top & {"boto3", "botocore", "psycopg2", "psycopg2_binary.libs", "dotenv"}


@pytest.mark.parametrize("func", pk.FUNCTIONS)
def test_native_binaries_are_for_linux_not_for_the_build_machine(zips, func):
    """Lambda es Linux: un .pyd de Windows o un .dylib no cargaría."""
    members = names(zips[func])
    assert not [m for m in members if m.endswith((".pyd", ".dll", ".dylib"))]
    assert any(m.endswith(".so") for m in members)


def test_zip_entries_use_forward_slashes(zips):
    for path in zips.values():
        assert not [n for n in names(path) if "\\" in n]


def test_no_zip_exceeds_lambda_limits(zips):
    for path in zips.values():
        with zipfile.ZipFile(path) as archive:
            unzipped = sum(i.file_size for i in archive.infolist())
        assert path.stat().st_size < 50 * 1024 * 1024
        assert unzipped < 250 * 1024 * 1024


# ---------------------------------------------------------------------------
# db.py: la corrección es mínima y solo vive en el paquete
# ---------------------------------------------------------------------------

def test_packaged_db_module_compiles(zips):
    with zipfile.ZipFile(zips["auth"]) as archive:
        compile(archive.read("shared/db.py").decode("utf-8"), "shared/db.py", "exec")


def test_baseline_source_is_not_modified_by_packaging(zips):
    """El código base de Kiro sin Skills se conserva intacto como evidencia."""
    source = (pk.BASELINE / "shared" / "db.py").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert pk.DB_BROKEN in source


def test_session_still_closes_on_every_path_after_the_fix(zips):
    with zipfile.ZipFile(zips["auth"]) as archive:
        text = archive.read("shared/db.py").decode("utf-8")
    exit_body = text.split("def __exit__")[1]
    assert "self.session.close()" in exit_body
    assert exit_body.count("self.session.close()") == 1


# ---------------------------------------------------------------------------
# Authorizer
# ---------------------------------------------------------------------------

def test_authorizer_zip_contains_pyjwt_and_the_skill_code(zips):
    members = set(names(zips["authorizer"]))
    assert {"lambda_function.py", "jwt/__init__.py"} <= members
    assert not {n.split("/")[0] for n in members} & {"boto3", "botocore"}


def test_authorizer_in_the_zip_is_the_skill_3_output_byte_for_byte(zips):
    with zipfile.ZipFile(zips["authorizer"]) as archive:
        packaged = archive.read("lambda_function.py")
    assert packaged == (pk.AUTHORIZER_SRC / "lambda_function.py").read_bytes()


# ---------------------------------------------------------------------------
# Arranque en frío (cold start) en un intérprete aislado
# ---------------------------------------------------------------------------

def _run_in_isolation(zip_path, tmp_path, code, env_extra=None):
    """Extrae el zip y ejecuta `code` con solo esa carpeta en sys.path (más boto3 de este intérprete)."""
    target = tmp_path / "unzipped"
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(target)
    boto3_root = Path(__import__("boto3").__file__).resolve().parent.parent
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    env.update({"AWS_DEFAULT_REGION": "us-east-1", "PYTHONDONTWRITEBYTECODE": "1", **(env_extra or {})})
    prelude = (f"import sys; sys.path[:] = [r'{target}', r'{boto3_root}'] "
               f"+ [p for p in sys.path if 'site-packages' not in p and p]; ")
    return subprocess.run([sys.executable, "-c", prelude + code], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, cwd=str(target))


def _linux_binaries_cannot_load_here():
    return sys.platform != "linux"


@pytest.mark.parametrize("func", [f for f in pk.FUNCTIONS if f != "auth"])
def test_business_handler_cold_starts_with_only_what_the_zip_ships(zips, tmp_path, func):
    proc = _run_in_isolation(zips[func], tmp_path, "import handler; print('IMPORT_OK')")
    assert "IMPORT_OK" in proc.stdout, proc.stderr[-800:]


@pytest.mark.skipif(sys.platform == "linux", reason="en Linux este caso lo cubre la prueba parametrizada completa")
def test_auth_handler_imports_everything_except_the_linux_only_bcrypt_binary(zips, tmp_path):
    """
    `bcrypt` trae un binario ELF que no carga en Windows. Se sustituye por un doble para comprobar
    que NO hay ningún otro error de importación escondido detrás. En Linux (CI) se prueba completo.
    """
    stub = ("import types, sys; m = types.ModuleType('bcrypt'); "
            "m.hashpw = m.checkpw = m.gensalt = lambda *a, **k: b''; sys.modules['bcrypt'] = m; ")
    proc = _run_in_isolation(zips["auth"], tmp_path, stub + "import handler; print('IMPORT_OK')")
    assert "IMPORT_OK" in proc.stdout, proc.stderr[-800:]


@pytest.mark.skipif(sys.platform != "linux", reason="el binario de bcrypt solo carga en Linux")
def test_auth_handler_cold_starts_on_linux(zips, tmp_path):
    proc = _run_in_isolation(zips["auth"], tmp_path, "import handler; print('IMPORT_OK')")
    assert "IMPORT_OK" in proc.stdout, proc.stderr[-800:]


def test_packaged_authorizer_validates_a_real_token_using_only_the_zip(zips, tmp_path):
    """El caso que faltaba en noviembre: `import jwt` dentro del zip, y un token firmado que se acepta."""
    code = f"""
import sys, time, types
class _Table:
    def get_item(self, Key): return {{}}
class _Res:
    def Table(self, name): return _Table()
sys.modules['boto3'] = types.SimpleNamespace(resource=lambda *a, **k: _Res(), client=lambda *a, **k: None)
import jwt, lambda_function as lf
assert jwt.__file__.startswith(r'{tmp_path / "unzipped"}'), 'jwt no sale del zip: ' + jwt.__file__
token = jwt.encode({{'sub': '7', 'jti': 'abc', 'rol': 'admin', 'email': 'a@b.co', 'exp': int(time.time()) + 600}},
                   'secreto-de-prueba', algorithm='HS256')
arn = 'arn:aws:execute-api:us-east-1:123456789012:api/prod/GET/api/clientes'
ok = lf.lambda_handler({{'authorizationToken': 'Bearer ' + token, 'methodArn': arn}}, None)
bad = lf.lambda_handler({{'authorizationToken': 'Bearer ' + token + 'x', 'methodArn': arn}}, None)
print('EFFECTS', ok['policyDocument']['Statement'][0]['Effect'], bad['policyDocument']['Statement'][0]['Effect'])
"""
    proc = _run_in_isolation(zips["authorizer"], tmp_path, code,
                             {"JWT_SECRET_KEY": "secreto-de-prueba", "BLACKLIST_TABLE_NAME": "t"})
    assert "EFFECTS Allow Deny" in proc.stdout, proc.stdout[-300:] + proc.stderr[-800:]


def test_the_previous_packaging_layout_really_could_not_start(tmp_path):
    """
    Control negativo: reconstruye el zip como lo hacía redeploy_all.ps1 (shared/* suelto, sin
    dependencias) y comprueba que NO arranca. Si esto pasara, las pruebas de arriba no medirían nada.
    """
    old = tmp_path / "old.zip"
    with zipfile.ZipFile(old, "w") as archive:
        archive.write(pk.BASELINE / "functions" / "clientes" / "handler.py", "handler.py")
        for item in (pk.BASELINE / "shared").glob("*.py"):
            archive.write(item, item.name)           # contenido de shared/ suelto en la raíz
    proc = _run_in_isolation(old, tmp_path, "import handler")
    assert proc.returncode != 0
    assert "No module named" in proc.stderr
