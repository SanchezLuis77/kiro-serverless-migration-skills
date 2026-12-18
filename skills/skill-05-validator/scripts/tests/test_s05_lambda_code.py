"""
test_s05_lambda_code.py — Validación del código Lambda generado (R15.5; tarea 16.4, rojo).

R15.5: para todo archivo de código Lambda generado, el Validador verifica (1) la sintaxis Python con
`ast`, (2) la presencia de `lambda_handler` y (3) que las dependencias de terceros estén declaradas en
el `requirements.txt` del paquete. Hoy `_validate_lambda_code` solo hace `ast.parse` y busca el texto
`def lambda_handler` e `import boto3`; no lee ningún `requirements.txt` y no distingue una función de
un comentario. Cuando `LambdaCodeValidator` (tarea 16.16) esté implementado, estas pruebas pasan.

Qué código Lambda genera la cadena y dónde llega (comprobado en la salida real):
  * Skill 03: `strangler/authorizer/lambda_function.py` y `strangler/authorizer/requirements.txt`
    (`CodeUri: ./authorizer/`). Importa `jwt`, `boto3` y `botocore`; declara `PyJWT==2.8.0` y
    `boto3==1.34.0`.
  * Skill 04: `uploads/presigned-function/lambda_function.py` y `.../requirements.txt`
    (`CodeUri: presigned-function/`; el handler NO va embebido con `InlineCode` en la plantilla).
    Importa solo la biblioteca estándar, `boto3` y `botocore`; declara `boto3>=1.26.0`.

«Dependencia de terceros» (definición que fijan estas pruebas): el módulo raíz de un `import` o
`from ... import` absoluto (nivel 0), en cualquier parte del archivo (también dentro de una función o
de un `try`), que NO sea
  1. de la biblioteca estándar de Python;
  2. de los paquetes que el runtime de Python de Lambda ya incluye: `boto3` y `botocore`;
  3. un módulo hermano del mismo paquete de despliegue (un `.py` o una carpeta junto a
     `lambda_function.py`), ni una importación relativa.
Se declara en el `requirements.txt` del paquete de despliegue, que es la carpeta que contiene
`lambda_function.py` (el `CodeUri` de la plantilla), por nombre de distribución: sin distinguir
mayúsculas ni `-`, `_`, `.` (PEP 503) y sin tener en cuenta versión, extras, marcadores ni comentarios.
El nombre del módulo no siempre es el de la distribución: `jwt` se declara como `PyJWT`, que es lo que
hace el authorizer generado.

Decisiones aplicadas (docs/ITERACION_SKILL_05.md): `deployment_ready` depende solo de los pasos de
validación (R15.6) y un paso `inválido` lo vuelve falso; un Error (paso `inválido`) termina con código
2 y las advertencias no cambian el código de salida; cfn-lint y `sam` se localizan con `shutil.which`.

El diseño nombra a `LambdaCodeValidator` pero no fija su interfaz Python ni el esquema de los pasos en
`validation-report.json` (lo escribe la tarea 16.21). Por eso las pruebas ejecutan el Validador como
subproceso sobre una salida construida en una carpeta temporal y buscan en todo el JSON del reporte:
(a) un valor `"inválido"` (el estado del paso), (b) el archivo (`<carpeta>/lambda_function.py`), (c) el
motivo (`lambda_handler`, el nombre del módulo sin declarar) y (d) la línea de un error de sintaxis.
Los casos válidos son controles: ya pasan hoy y deben seguir pasando.
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator, List, NamedTuple, Optional, Sequence

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
REPO = SCRIPTS.parent.parent.parent
VALIDATOR = SCRIPTS / "validate_infrastructure.py"
S02 = REPO / "skills/skill-02-persistence/scripts/generate_persistence.py"
S03 = REPO / "skills/skill-03-strangler/scripts/generate_strangler.py"
S04 = REPO / "skills/skill-04-uploads/scripts/generate_uploads.py"
MONOLITH = REPO / "monolith"
MANIFEST = MONOLITH / "migration-manifest.json"

#: Paquete de despliegue de cada función, relativo a `serverless-output/`.
PACKAGES = {
    "authorizer": "strangler/authorizer",
    "presigned-function": "uploads/presigned-function",
}
#: Paquetes que el runtime de Python de Lambda incluye y que no hay que declarar.
RUNTIME_PROVIDED = {"boto3", "botocore"}
INVALID = "inválido"

package_ids = pytest.mark.parametrize("package", list(PACKAGES))


# --- Salida construida ------------------------------------------------------------------------

def _run(*args: Any, cwd: Path = REPO, env: Optional[dict] = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(cwd), env=env, timeout=600)


@pytest.fixture(scope="module")
def pristine(tmp_path_factory):
    """Salida íntegra de los Skills 02 a 04 con la disposición por defecto, generada una sola vez."""
    base = tmp_path_factory.mktemp("s05_lambda_code")
    (base / "monolith").mkdir()
    shutil.copyfile(MANIFEST, base / "monolith" / "migration-manifest.json")
    out = base / "serverless-output"
    for name, cmd in (
        ("skill-02", [S02, "--manifest", MANIFEST, "--monolith", MONOLITH, "--output", out / "persistence"]),
        ("skill-03", [S03, "--manifest", MANIFEST, "--output", out / "strangler", "--jwt-secret", "test-secret"]),
        ("skill-04", [S04, "--manifest", MANIFEST, "--output", out / "uploads", "--bucket-name", "lambda-code-test"]),
    ):
        proc = _run(*cmd)
        assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"
    return base


@pytest.fixture
def workspace(pristine, tmp_path):
    """Copia de la salida íntegra que cada prueba puede mutar sin afectar a las demás."""
    ws = tmp_path / "ws"
    shutil.copytree(pristine, ws)
    return ws


def code_file(ws: Path, package: str) -> Path:
    return ws / "serverless-output" / PACKAGES[package] / "lambda_function.py"


def requirements_file(ws: Path, package: str) -> Path:
    return ws / "serverless-output" / PACKAGES[package] / "requirements.txt"


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))  # sin conversión de fin de línea: la salida de los Skills usa LF


def mutate(path: Path, old: str, new: str) -> str:
    """Sustituye la primera aparición de `old` por `new` y devuelve el texto nuevo."""
    source = read(path)
    assert old in source, f"la salida generada ya no contiene {old!r}: hay que revisar la prueba"
    mutated = source.replace(old, new, 1)
    write(path, mutated)
    return mutated


def _env_without_sam() -> dict:
    """Entorno del Validador sin `sam` en el PATH.

    `sam validate --lint` tarda unos 8 s por plantilla; estas pruebas ejercitan el código Lambda y no
    necesitan ese paso. Un `sam` ausente es `no ejecutado` y no baja `deployment_ready` (R15.3, R15.6).
    Si `sam` comparte carpeta con cfn-lint no se puede separar y el PATH se deja como está.
    """
    kept = []
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if folder and shutil.which("sam", path=folder) and not shutil.which("cfn-lint", path=folder):
            continue
        kept.append(folder)
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join(kept)
    return env


class Validation(NamedTuple):
    proc: subprocess.CompletedProcess
    report: dict

    @property
    def console(self) -> str:
        return f"\n--- salida del Validador ---\n{self.proc.stdout[-1500:]}\n{self.proc.stderr[-500:]}"


def validate(ws: Path) -> Validation:
    """Ejecuta el Validador sobre `ws` (cwd = ws, de modo que la raíz es `ws` con cualquier regla)."""
    out = ws / "serverless-output" / "validation"
    proc = _run(VALIDATOR, "--manifest", ws / "monolith" / "migration-manifest.json", "--output", out,
                cwd=ws, env=_env_without_sam())
    report_path = out / "validation-report.json"
    assert report_path.exists(), f"el Validador no escribió el reporte (código {proc.returncode}):\n" \
                                 f"{proc.stdout[-1500:]}\n{proc.stderr[-800:]}"
    return Validation(proc, json.loads(report_path.read_text(encoding="utf-8")))


# --- Lectura del reporte (sin fijar su esquema) -----------------------------------------------

def _walk(node: Any) -> Iterator[Any]:
    yield node
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def report_strings(report: dict) -> List[str]:
    """Todas las cadenas del JSON (claves y valores), con `/` como separador de ruta."""
    return [n.replace("\\", "/") for n in _walk(report) if isinstance(n, str)]


def mentions_line(report: dict, line: int) -> bool:
    """El reporte cita `line`: como `línea N`, `line N`, `archivo.py:N` o en un campo numérico `line`."""
    pattern = re.compile(rf"(?:l[ií]nea|line|:)\s*{line}(?!\d)", re.IGNORECASE)
    for node in _walk(report):
        if isinstance(node, str) and pattern.search(node):
            return True
        if isinstance(node, dict):
            for key, value in node.items():
                if re.fullmatch(r"(?i)l[ií]nea|line|lineno|line_number", str(key)) and value == line:
                    return True
    return False


def assert_step_invalid(result: Validation, package: str, reasons: Sequence[str] = (),
                        line: Optional[int] = None) -> None:
    """El paso del código Lambda de `package` queda `inválido` y `deployment_ready` es falso.

    El orden de las comprobaciones va de lo que el Validador ya hace a lo que le falta, para que el
    primer fallo de la salida roja diga qué falta de verdad.
    """
    report, proc = result.report, result.proc
    texts = report_strings(report)
    target = f"{package}/lambda_function.py"
    assert report["deployment_ready"] is False, \
        "deployment_ready debe ser falso con código Lambda inválido (R15.5, R15.6)" + result.console
    assert proc.returncode == 2, \
        f"código de salida {proc.returncode}: un paso inválido es un Error y termina con código 2" + result.console
    assert any(target in text for text in texts), f"el reporte no nombra el archivo {target}" + result.console
    for reason in reasons:
        assert any(reason.lower() in text.lower() for text in texts), \
            f"el reporte no menciona {reason!r}" + result.console
    if line is not None:
        assert mentions_line(report, line), f"el reporte no cita la línea {line} del error de sintaxis" + result.console
    assert any(text.lower() == INVALID for text in texts), \
        f"el reporte no marca el paso como {INVALID!r}" + result.console


def assert_passes(result: Validation) -> None:
    """Código válido: el Validador termina con 0, `deployment_ready` es verdadero y ningún paso es inválido."""
    assert result.proc.returncode == 0, f"código de salida {result.proc.returncode}" + result.console
    assert result.report["deployment_ready"] is True, "deployment_ready debe ser verdadero" + result.console
    assert not any(t.lower() == INVALID for t in report_strings(result.report)), \
        f"algún paso quedó {INVALID!r}" + result.console


# --- Definición de «dependencia de terceros» (control de la fixture) ---------------------------

def third_party_imports(source: str, package_dir: Path) -> set:
    """Módulos raíz importados que no son de la biblioteca estándar, ni de boto3/botocore, ni hermanos."""
    siblings = {p.stem for p in package_dir.glob("*.py")} | {p.name for p in package_dir.iterdir() if p.is_dir()}
    roots = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return {r for r in roots if r not in sys.stdlib_module_names and r not in RUNTIME_PROVIDED
            and r not in siblings}


def declared_distributions(requirements: str) -> set:
    names = set()
    for raw in requirements.splitlines():
        line = raw.split("#", 1)[0].strip()
        match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", line)
        if match:
            names.add(re.sub(r"[-_.]+", "-", match.group(0)).lower())
    return names


@pytest.mark.skipif(not hasattr(sys, "stdlib_module_names"), reason="requiere Python 3.10 o superior")
def test_control_third_party_imports_of_the_generated_code(pristine):
    """Control de la fixture: qué dependencias de terceros trae el código real y cómo se declaran.

    Si un Skill cambia sus importaciones o su `requirements.txt`, este control avisa antes de que las
    pruebas de abajo se vuelvan engañosas. No ejercita al Validador.
    """
    found = {}
    for package in PACKAGES:
        path = code_file(pristine, package)
        found[package] = third_party_imports(read(path), path.parent)
    assert found == {"authorizer": {"jwt"}, "presigned-function": set()}, found
    assert {"pyjwt", "boto3"} <= declared_distributions(read(requirements_file(pristine, "authorizer")))
    assert "boto3" in declared_distributions(read(requirements_file(pristine, "presigned-function")))


# --- (a) Código válido: controles que ya pasan --------------------------------------------------

def test_control_generated_authorizer_and_presigned_function_pass(workspace):
    """Control: el authorizer real del Skill 03 y la función prefirmada real del Skill 04 pasan.

    `jwt` se declara como `PyJWT`: un Validador que comparara el nombre del módulo con el de la
    distribución rechazaría el authorizer real.
    """
    assert_passes(validate(workspace))


@package_ids
def test_control_runtime_packages_need_no_declaration(workspace, package):
    """Control: `boto3` y `botocore` vienen en el runtime de Lambda; no declararlos no es un hallazgo."""
    if package == "authorizer":
        write(requirements_file(workspace, package), "PyJWT==2.8.0\n")  # sin boto3
    else:
        write(requirements_file(workspace, package),
              "# sin dependencias de terceros: boto3 y botocore vienen en el runtime de Lambda\n")
    assert_passes(validate(workspace))


def test_control_requirements_are_read_by_distribution_name_not_by_text(workspace):
    """Control: mayúsculas, extras, rangos de versión, comentarios y líneas en blanco no cambian la declaración."""
    write(requirements_file(workspace, "authorizer"),
          "# dependencias del authorizer\n\npyjwt[crypto]>=2.8,<3  # firma HS256\n")
    assert_passes(validate(workspace))


# --- (b) Error de sintaxis -----------------------------------------------------------------------

@package_ids
def test_syntax_error_is_reported_with_file_and_line(workspace, package):
    path = code_file(workspace, package)
    mutated = mutate(path, "import boto3\n", "import boto3\ndef broken(:\n")
    line = mutated[:mutated.index("def broken(:")].count("\n") + 1
    with pytest.raises(SyntaxError) as raised:
        ast.parse(mutated)
    assert raised.value.lineno == line, "la línea del error ya no es la de la sentencia insertada"
    assert_step_invalid(validate(workspace), package, line=line)


# --- (c) Sin lambda_handler ------------------------------------------------------------------------

@package_ids
def test_missing_lambda_handler_is_reported(workspace, package):
    """El handler se renombra y `def lambda_handler` queda solo en un comentario: el texto no basta."""
    path = code_file(workspace, package)
    mutated = mutate(path, "def lambda_handler(",
                     "# def lambda_handler(event, context): renombrada para la prueba\ndef handler(")
    assert "def lambda_handler" in mutated  # el comentario engaña a una búsqueda de texto
    assert not [n for n in ast.parse(mutated).body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "lambda_handler"]
    assert_step_invalid(validate(workspace), package, reasons=["lambda_handler"])


# --- (d) Dependencia de terceros sin declarar -----------------------------------------------------

@package_ids
def test_undeclared_third_party_import_is_reported(workspace, package):
    """`requests` no es de la biblioteca estándar, ni del runtime de Lambda, ni está en `requirements.txt`."""
    path = code_file(workspace, package)
    mutate(path, "import boto3\n", "import boto3\nimport requests\n")
    assert "requests" not in declared_distributions(read(requirements_file(workspace, package)))
    assert_step_invalid(validate(workspace), package, reasons=["requests"])


def test_authorizer_without_pyjwt_in_its_requirements_is_reported(workspace):
    """El authorizer real importa `jwt`; si `requirements.txt` ya no declara `PyJWT`, el paquete no funciona."""
    write(requirements_file(workspace, "authorizer"), "boto3==1.34.0\n")
    assert_step_invalid(validate(workspace), "authorizer", reasons=["jwt"])
