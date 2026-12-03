"""
package_lambdas.py: construye los .zip de las Lambdas de T3 listos para subir a S3.

Corrige los defectos del empaquetado anterior (redeploy_all.ps1, pasos 3 y 4):

  1. `shared/` se copiaba a la raíz del zip (su CONTENIDO), pero los handlers hacen
     `from shared.db import ...`: no existía el paquete `shared` -> ModuleNotFoundError.
  2. No se instalaba ninguna dependencia (bcrypt, marshmallow, sqlalchemy, PyJWT, redis...):
     el runtime de Lambda solo trae boto3 y botocore.
  3. El authorizer del Skill 03 se empaquetaba sin PyJWT: `import jwt` fallaba al arrancar.

Las dependencias se instalan para la plataforma de Lambda (Linux x86_64, Python 3.11), no para la
máquina donde se ejecuta este script. Es necesario porque bcrypt trae un binario compilado.

Intervención manual conocida: shared/db.py del código base no compila (un `finally:` mal
indentado). Se corrige SOLO en el paquete que se despliega; el código base no se modifica.

Uso:
    python experiment/treatment-3/package_lambdas.py --output <directorio>
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "monolith" / "serverless_taller"
AUTHORIZER_SRC = HERE / "output" / "strangler" / "authorizer"

FUNCTIONS = ["auth", "clientes", "servicios", "transacciones", "reportes"]

# Las provee el runtime de Lambda (no se empaquetan) o no aplican en esta demo.
RUNTIME_PROVIDED = ("boto3", "botocore")
SKIP_IN_DEMO = ("psycopg2-binary", "psycopg2")   # sin RDS no hay PostgreSQL al que conectarse
SKIP_ALWAYS = ("python-dotenv",)               # solo para desarrollo local

PYTHON_VERSION = "3.11"
PLATFORM = "manylinux2014_x86_64"

# El `finally:` pertenece al `try` del commit, no al `else` (SyntaxError en el código base).
DB_BROKEN = (
    "                raise\n"
    "        finally:\n"
    "            self.session.close()\n"
    "        return False"
)
DB_FIXED = (
    "                raise\n"
    "        self.session.close()\n"
    "        return False"
)


def requirement_name(line: str) -> str:
    return re.split(r"[<>=!~\[ ;]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")


def read_requirements(path: Path, skip: tuple) -> List[str]:
    wanted = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name = requirement_name(line)
        if name in RUNTIME_PROVIDED or name in skip:
            continue
        wanted.append(line)
    return wanted


def pip_install(requirements: List[str], target: Path) -> None:
    """Instala para Lambda (Linux x86_64, CPython 3.11), sin compilar nada localmente."""
    if not requirements:
        return
    cmd = [
        sys.executable, "-m", "pip", "install", "--quiet", "--no-input", "--disable-pip-version-check",
        "--target", str(target),
        "--platform", PLATFORM, "--python-version", PYTHON_VERSION,
        "--implementation", "cp", "--only-binary=:all:",
        *requirements,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"pip no pudo instalar {requirements}:\n{proc.stderr[-1500:]}")


def fixed_db_source() -> str:
    source = (BASELINE / "shared" / "db.py").read_text(encoding="utf-8").replace("\r\n", "\n")
    if DB_BROKEN in source:
        return source.replace(DB_BROKEN, DB_FIXED)
    # Si el código base ya se corrigió, no hay nada que parchar.
    compile(source, "shared/db.py", "exec")
    return source


def make_zip(source_dir: Path, zip_path: Path) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(source_dir.rglob("*")):
            # "include/" lo deja greenlet (cabeceras C): no hace falta en tiempo de ejecución.
            if file.is_file() and "__pycache__" not in file.parts and file.suffix != ".pyc" and not (
                file.relative_to(source_dir).parts[0] == "include"
            ):
                # Rutas con "/" siempre: un zip armado en Windows con "\" no se descomprime bien en Lambda.
                archive.write(file, file.relative_to(source_dir).as_posix())


def build_business_function(name: str, deps_dir: Path, out_dir: Path) -> Path:
    staging = Path(tempfile.mkdtemp(prefix=f"lambda_{name}_"))
    try:
        shutil.copytree(deps_dir, staging, dirs_exist_ok=True)
        shutil.copy(BASELINE / "functions" / name / "handler.py", staging / "handler.py")
        shutil.copytree(BASELINE / "shared", staging / "shared", ignore=shutil.ignore_patterns("__pycache__"))
        (staging / "shared" / "db.py").write_text(fixed_db_source(), encoding="utf-8")
        zip_path = out_dir / f"{name}.zip"
        make_zip(staging, zip_path)
        return zip_path
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def build_authorizer(out_dir: Path) -> Path:
    staging = Path(tempfile.mkdtemp(prefix="lambda_authorizer_"))
    try:
        pip_install(read_requirements(AUTHORIZER_SRC / "requirements.txt", ()), staging)
        shutil.copy(AUTHORIZER_SRC / "lambda_function.py", staging / "lambda_function.py")
        zip_path = out_dir / "authorizer.zip"
        make_zip(staging, zip_path)
        return zip_path
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def build_all(out_dir: Path) -> Dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    deps = Path(tempfile.mkdtemp(prefix="lambda_deps_"))
    try:
        pip_install(read_requirements(BASELINE / "requirements.txt", SKIP_IN_DEMO + SKIP_ALWAYS), deps)
        zips = {name: build_business_function(name, deps, out_dir) for name in FUNCTIONS}
    finally:
        shutil.rmtree(deps, ignore_errors=True)
    zips["authorizer"] = build_authorizer(out_dir)
    return zips


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True, help="Directorio donde escribir los .zip")
    args = parser.parse_args()
    for name, path in build_all(args.output).items():
        print(f"{name + '.zip':22s} {path.stat().st_size / 1e6:6.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
