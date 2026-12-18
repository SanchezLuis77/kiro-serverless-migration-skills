"""
validate_infrastructure.py — Skill 05: Validador de Infraestructura

Valida la completitud y correctitud de la infraestructura serverless generada
por Skills 1-4:
  - Plantillas CloudFormation/SAM: `TemplateValidator` ejecuta `cfn-lint --format json`
    como programa externo (R15.1) y, si `sam` está instalado, `sam validate --lint`
    (R15.2); sin `sam` informa el paso como "no ejecutado" (R15.3) y sin `cfn-lint`
    termina con el estado "no verificado" y el mensaje de instalación (R15.4)
  - Código Lambda: `LambdaCodeValidator` comprueba la sintaxis con `ast`, la función
    `lambda_handler` y las dependencias de terceros declaradas en el `requirements.txt`
    del paquete (R15.5)
  - Completitud por endpoint (`CoverageAnalyzer`): ruta en la fase final, cómputo,
    autorización y anti-patrones bloqueantes, cada una por separado (R16.1, R16.2)
  - Estado de cada brecha de la matriz (`GapTracker`, `gap-coverage.json`)
  - Deployment readiness checklist

Genera reportes de validación en JSON y Markdown. `deployment_ready` es una función
pura del estado de cada paso (`aprobado`, `no ejecutado`, `no verificado`, `inválido`):
solo es verdadero si todo paso ejecutado aprobó, y el reporte lista los pasos no
ejecutados (R15.6).

Principios de diseño:
  - Sin dependencias de Python: usa exclusivamente módulos de la biblioteca estándar
    de Python 3.9+ (json, os, sys, pathlib, argparse, typing, ast, re, textwrap,
    shutil, subprocess); `cfn-lint` y `sam` son programas externos que se localizan
    con `shutil.which`
  - Validación offline (ni `cfn-lint` ni `sam validate` necesitan credenciales de AWS)
  - Salida determinista: mismo input → mismo output
  - Exit codes informativos (0=sin errores, 1=entrada inválida, 2=errores, 3=no verificado)

Uso:
    python validate_infrastructure.py --manifest <ruta_manifest>
    python validate_infrastructure.py --manifest <ruta> --output <dir> --verbose
    python validate_infrastructure.py --manifest <ruta> --workspace <raíz_del_workspace>
    python validate_infrastructure.py --manifest <ruta> --generate all

`--generate {observability,operations,all}` genera primero `serverless-output/observability/` y/o
`serverless-output/operations/` (módulos hermanos `observability.py` y `operations.py`) y valida después, en la
misma ejecución, de modo que `gap-coverage.json` ya ve los artefactos. No cambia ningún otro archivo de la salida
de los Skills 02 a 04 y nunca ejecuta nada de lo generado. Sin la opción solo valida. Los reportes van a `--output`
(por defecto `<workspace>/serverless-output/validation`).

Códigos de salida:
    0 — Sin errores; las advertencias se informan sin cambiar el código
    1 — Entrada inválida o ausente (manifiesto inexistente, ilegible o incompleto)
    2 — Validación con al menos un Error; NO desplegar
    3 — No verificado: `cfn-lint` no está disponible; NO se declara éxito

Proyecto: Trabajo de Grado — Maestría en Ingeniería de Software
          Pontificia Universidad Javeriana Cali
Autor:    Luis Gerardo Sánchez Ordóñez
Director: Juan Gabriel Quintero Barbosa — Head Solutions Architecture, AWS Colombia
"""

import json
import os
import sys
import ast
import re
import argparse
import shutil
import subprocess
import textwrap
from pathlib import Path
from typing import Optional, Dict, List, Any, Tuple, Iterable, Set, Callable
from datetime import datetime, timezone

from gap_tracking import GapTracker, GapTrackerError, PROFESSIONAL_REVIEW_WARNING
from observability import ObservabilityError, generate_observability
from operations import OperationsError, generate_operations
from template_inventory import Resource, TemplateInventory, TemplateInventoryError

# Los Skills imprimen emojis. Con la codificación por defecto de una consola de Windows
# (cp1252) o de una tubería, print() lanzaría UnicodeEncodeError y abortaría la generación.
# errors="replace" garantiza que la salida nunca detenga el Skill.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")

# ---------------------------------------------------------------------------
# Constantes globales
# ---------------------------------------------------------------------------

SKILL_VERSION = "1.1.0"
OUTPUT_FOLDER = "serverless-output"
DEFAULT_OUTPUT_DIR = "serverless-output/validation"   # relativa al workspace cuando no se indica --output

# Opciones de `--generate` (D-3): cada una escribe una carpeta de `serverless-output/` y `all` escribe las dos
GENERATE_OBSERVABILITY = "observability"
GENERATE_OPERATIONS = "operations"
GENERATE_ALL = "all"
GENERATE_CHOICES = (GENERATE_OBSERVABILITY, GENERATE_OPERATIONS, GENERATE_ALL)

# Templates esperados por cada Skill
EXPECTED_TEMPLATES = {
    "skill-02": [
        "serverless-output/persistence/template-vpc.yaml",
        "serverless-output/persistence/template-rds.yaml",
    ],
    "skill-03": [
        "serverless-output/strangler/template-api-gateway.yaml",
        "serverless-output/strangler/template-authorizer.yaml",
        # La tabla DynamoDB del token blacklist (GAP-03) la genera el Skill 03
        # dentro de template-authorizer.yaml; no existe un template-dynamodb.yaml.
    ],
    "skill-04": [
        "serverless-output/uploads/template-s3.yaml",
        "serverless-output/uploads/template-presigned-lambda.yaml",
    ],
}

# Código Lambda esperado
EXPECTED_LAMBDA_CODE = {
    "skill-03": [
        "serverless-output/strangler/authorizer/lambda_function.py",
    ],
    "skill-04": [
        "serverless-output/uploads/presigned-function/lambda_function.py",
    ],
}

# Estado de cada paso de validación (diseño, "Jerarquía de errores"):
#   aprobado      el paso se ejecutó y no encontró problemas
#   no ejecutado  la herramienta opcional (sam) no está disponible; ni aprueba ni falla
#   no verificado la herramienta crítica (cfn-lint) no está disponible o no dio un resultado
#   inválido      el paso se ejecutó y encontró al menos un Error
STATUS_PASSED = "aprobado"
STATUS_NOT_EXECUTED = "no ejecutado"
STATUS_UNVERIFIED = "no verificado"
STATUS_INVALID = "inválido"

# Códigos de salida de este Validador
EXIT_OK = 0
EXIT_INVALID_INPUT = 1
EXIT_VALIDATION_ERRORS = 2
EXIT_UNVERIFIED = 3

# Programas externos (se localizan con shutil.which) y su opción de instalación
CFN_LINT_COMMAND = "cfn-lint"
SAM_COMMAND = "sam"
CFN_LINT_INSTALL_HINT = "python -m pip install cfn-lint"
SAM_REGION = "us-east-1"          # `sam validate` exige una región; no se usa para ninguna llamada a AWS
CFN_LINT_TIMEOUT_SECONDS = 900
SAM_TIMEOUT_SECONDS = 300
CFN_LINT_BATCH = 100              # rutas por invocación de cfn-lint (límite de la línea de comandos de Windows)

# Nombres de los pasos de validación que informa el reporte (`steps`)
STEP_EXPECTED_TEMPLATES = "plantillas esperadas"
STEP_CFN_LINT = "cfn-lint"
STEP_SAM_VALIDATE = "sam validate --lint"
STEP_LAMBDA_CODE = "código Lambda (ast y requirements.txt)"

# Carpetas de `serverless-output/` que no contienen plantillas generadas por los Skills 02 a 04
NON_TEMPLATE_FOLDERS = ("validation", "observability", "operations")
OBSERVABILITY_TEMPLATE = "serverless-output/observability/template-observability.yaml"
# Carpetas de herramientas que no son parte de la salida (por ejemplo, `.aws-sam/build/`)
IGNORED_FOLDERS = ("node_modules", "__pycache__")

# Biblioteca estándar de Python (respaldo para las versiones sin `sys.stdlib_module_names`, 3.9)
STDLIB_MODULES = frozenset("""
__future__ _collections_abc _thread abc aifc argparse array ast asynchat asyncio asyncore atexit
audioop base64 bdb binascii binhex bisect builtins bz2 cProfile calendar cgi cgitb chunk cmath cmd
code codecs codeop collections colorsys compileall concurrent configparser contextlib contextvars
copy copyreg crypt csv ctypes curses dataclasses datetime dbm decimal difflib dis distutils doctest
dummy_threading email encodings ensurepip enum errno faulthandler fcntl filecmp fileinput fnmatch
formatter fractions ftplib functools gc genericpath getopt getpass gettext glob graphlib grp gzip
hashlib heapq hmac html http imaplib imghdr imp importlib inspect io ipaddress itertools json
keyword lib2to3 linecache locale logging lzma macpath mailbox mailcap marshal math mimetypes mmap
modulefinder msilib msvcrt multiprocessing netrc nis nntplib nt ntpath numbers opcode operator
optparse os ossaudiodev parser pathlib pdb pickle pickletools pipes pkgutil platform plistlib poplib
posix posixpath pprint profile pstats pty pwd py_compile pyclbr pydoc pyexpat queue quopri random re
readline reprlib resource rlcompleter runpy sched secrets select selectors shelve shlex shutil
signal site smtpd smtplib sndhdr socket socketserver spwd sqlite3 sre_compile sre_constants sre_parse
ssl stat statistics string stringprep struct subprocess sunau symbol symtable sys sysconfig syslog
tabnanny tarfile telnetlib tempfile termios textwrap threading time timeit tkinter token tokenize
tomllib trace traceback tracemalloc tty turtle types typing unicodedata unittest urllib uu uuid venv
warnings wave weakref webbrowser winreg winsound wsgiref xdrlib xml xmlrpc zipapp zipfile zipimport
zlib zoneinfo
""".split())

# Paquetes que el runtime de Python de Lambda ya incluye: no hay que declararlos en requirements.txt
LAMBDA_RUNTIME_PACKAGES = frozenset({"boto3", "botocore"})

# Módulos cuyo nombre de importación no coincide con el de su distribución en PyPI
# (por ejemplo `import jwt` se declara como `PyJWT`). Los demás se declaran con su propio nombre.
DISTRIBUTION_NAMES = {
    "jwt": ("PyJWT",),
    "yaml": ("PyYAML",),
    "PIL": ("Pillow",),
    "bs4": ("beautifulsoup4",),
    "dateutil": ("python-dateutil",),
    "dotenv": ("python-dotenv",),
    "jose": ("python-jose",),
    "psycopg2": ("psycopg2", "psycopg2-binary"),
    "MySQLdb": ("mysqlclient",),
    "pymysql": ("PyMySQL",),
    "Crypto": ("pycryptodome", "pycryptodomex"),
    "OpenSSL": ("pyOpenSSL",),
    "attr": ("attrs",),
    "cv2": ("opencv-python", "opencv-python-headless"),
    "sklearn": ("scikit-learn",),
    "magic": ("python-magic",),
    "slugify": ("python-slugify",),
    "serial": ("pyserial",),
    "zmq": ("pyzmq",),
    "git": ("GitPython",),
    "markdown": ("Markdown",),
    "ldap": ("python-ldap",),
}


# ---------------------------------------------------------------------------
# === Estado de los pasos ===
# Responsabilidad: funciones puras que derivan `deployment_ready` y el código de
# salida de los estados de los pasos de validación (R15.6, Property 26)
# ---------------------------------------------------------------------------

def make_step(name: str, status: str, detail: str) -> Dict[str, Any]:
    """
    Paso de validación del reporte: nombre, estado (uno de los cuatro) y detalle.
    """
    return {"name": name, "status": status, "detail": detail}


def deployment_ready(statuses: Iterable[str]) -> bool:
    """
    R15.6: verdadero únicamente si todo paso ejecutado quedó `aprobado`.

    Un paso `no ejecutado` no baja el resultado ni cuenta como aprobado; un paso
    `no verificado` o `inválido` sí lo baja. Si ningún paso se ejecutó, no hay nada
    que respalde la afirmación y el resultado es falso. No depende de las brechas.
    """
    executed = [status for status in statuses if status != STATUS_NOT_EXECUTED]
    return bool(executed) and all(status == STATUS_PASSED for status in executed)


def exit_code_for(statuses: Iterable[str]) -> int:
    """
    Código de salida de la validación a partir de los estados de los pasos:
    3 si algún paso quedó `no verificado`, 2 si alguno es `inválido`, 0 en otro caso.
    """
    statuses = list(statuses)
    if STATUS_UNVERIFIED in statuses:
        return EXIT_UNVERIFIED
    if STATUS_INVALID in statuses:
        return EXIT_VALIDATION_ERRORS
    return EXIT_OK


def not_executed_steps(steps: Iterable[Dict[str, Any]]) -> List[str]:
    """
    Nombres de los pasos en estado `no ejecutado`, en el orden del reporte.
    """
    return [step["name"] for step in steps if step["status"] == STATUS_NOT_EXECUTED]


def make_finding(rule: str, line: Optional[int], message: str, column: Optional[int] = None) -> Dict[str, Any]:
    """
    Hallazgo con regla, línea y mensaje (R15.1).
    """
    finding: Dict[str, Any] = {"rule": rule, "line": line, "message": message}
    if column is not None:
        finding["column"] = column
    return finding


# ---------------------------------------------------------------------------
# === ManifestLoader ===
# Responsabilidad: cargar y validar el migration-manifest.json
# ---------------------------------------------------------------------------

class ManifestError(ValueError):
    """
    El manifiesto no existe, no se puede leer o no tiene la estructura esperada.
    El mensaje nombra el archivo y qué hacer; es el que se muestra al usuario.
    """


class ManifestLoader:
    """
    Carga y valida el migration-manifest.json generado por Skill 01.
    """

    def __init__(self, manifest_path: Path) -> None:
        self.manifest_path = manifest_path

    def load(self) -> Dict[str, Any]:
        """
        Carga el manifest desde disco y valida que contenga las claves requeridas.
        Cualquier problema de la entrada se informa como `ManifestError`.
        """
        path = self.manifest_path
        hint = "   Ejecuta primero: python skills/skill-01-analyzer/scripts/analyze_monolith.py"

        if not path.is_file():
            raise ManifestError(f"❌ Manifest no encontrado: {path}\n{hint}")

        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                manifest = json.load(f)
        except json.JSONDecodeError as e:
            raise ManifestError(
                f"❌ Manifest inválido: {path} no es JSON válido "
                f"({e.msg}, línea {e.lineno}, columna {e.colno})\n{hint}"
            )
        except (OSError, UnicodeDecodeError) as e:
            raise ManifestError(f"❌ No se pudo leer el manifest {path}: {e}\n{hint}")

        # Validar estructura básica
        if not isinstance(manifest, dict):
            raise ManifestError(f"❌ Manifest inválido: {path} no contiene un objeto JSON\n{hint}")
        if not isinstance(manifest.get("modules"), list):
            raise ManifestError(f"❌ Manifest inválido: {path} no tiene la lista 'modules'\n{hint}")
        if not isinstance(manifest.get("summary"), dict):
            raise ManifestError(f"❌ Manifest inválido: {path} no tiene el objeto 'summary'\n{hint}")

        return manifest


# ---------------------------------------------------------------------------
# === Programas externos y descubrimiento de archivos ===
# Responsabilidad: ejecutar cfn-lint y sam como programas externos y localizar
# las plantillas y el código Lambda de `serverless-output/`
# ---------------------------------------------------------------------------

class _ToolFailure(Exception):
    """
    Un programa externo no se pudo ejecutar o no devolvió un resultado utilizable.
    """


def _run_tool(command: List[str], timeout: int) -> "subprocess.CompletedProcess[str]":
    """
    Ejecuta un programa externo sin entrada estándar y con la salida decodificada en UTF-8.
    """
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, env=env, timeout=timeout
    )


def _snippet(text: str, workspace_root: Optional[Path] = None, limit: int = 600) -> str:
    """
    Resume la salida de un programa externo: sin la ruta absoluta del workspace y con un tope de longitud.
    """
    text = (text or "").strip()
    if workspace_root is not None:
        absolute = os.path.abspath(str(workspace_root))
        text = text.replace(absolute + os.sep, "").replace(Path(absolute).as_posix() + "/", "")
    if os.sep == "\\":
        # En Windows cfn-lint y sam imprimen las rutas relativas con `\` como separador; se escriben con `/`
        text = re.sub(r"(?<=[\w.-])\\(?=[\w.-])", "/", text)
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def _path_key(path: Any) -> str:
    """
    Clave para comparar rutas que cfn-lint devuelve con las que se le pasaron.
    """
    return os.path.normcase(os.path.abspath(str(path)))


def _discover_output_files(workspace_root: Path, accept: Callable[[str], bool]) -> List[str]:
    """
    Rutas (relativas al workspace, con `/`) de los archivos de `serverless-output/` que acepta `accept`.

    Excluye las carpetas `validation/`, `observability/` y `operations/` de primer nivel y las
    carpetas ocultas o de herramientas (`.aws-sam/`, `node_modules/`, `__pycache__/`). El orden es
    alfabético: mismo input, mismo output.
    """
    root = workspace_root / "serverless-output"
    found: List[str] = []
    if not root.is_dir():
        return found
    for current, dirs, files in os.walk(str(root)):
        current_path = Path(current)
        if current_path == root:
            dirs[:] = [d for d in dirs if d not in NON_TEMPLATE_FOLDERS]
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORED_FOLDERS)
        for name in sorted(files):
            if accept(name):
                relative = (current_path / name).relative_to(root).as_posix()
                found.append("serverless-output/" + relative)
    return sorted(found)


def _new_entry(path: str, kind: str, skill: Optional[str]) -> Dict[str, Any]:
    """
    Resultado de validar un archivo: ruta, origen (`esperada`, `observabilidad` o `descubierta`),
    estado y hallazgos.
    """
    return {
        "path": path,
        "kind": kind,
        "skill": skill,
        "status": STATUS_PASSED,
        "errors": [],
        "warnings": []
    }


def _worst(current: str, candidate: str) -> str:
    """
    El peor de dos estados de un archivo: `inválido` > `no verificado` > `aprobado`.
    """
    order = {STATUS_PASSED: 0, STATUS_UNVERIFIED: 1, STATUS_INVALID: 2}
    return candidate if order.get(candidate, 0) > order.get(current, 0) else current


# ---------------------------------------------------------------------------
# === TemplateValidator (C05.1) ===
# Responsabilidad: validar las plantillas con cfn-lint y `sam validate --lint` reales
# ---------------------------------------------------------------------------

class TemplateValidator:
    """
    Valida las plantillas CloudFormation/SAM con herramientas reales y no buscando texto.

    - Las 6 plantillas de `EXPECTED_TEMPLATES` son obligatorias: si falta una, es un error.
    - `cfn-lint --format json` revisa, en un solo proceso, las plantillas esperadas, la de
      observabilidad (si existe) y todas las demás `*.yaml` y `*.yml` que halle bajo
      `serverless-output/` (`descubiertas`, por ejemplo las de `phases/` y `rollback/`).
      Informa cada hallazgo con regla, línea y mensaje; una plantilla con al menos un Error es
      inválida (R15.1). Sin cfn-lint el paso queda `no verificado` (R15.4).
    - `sam validate --lint` se ejecuta, una vez por plantilla, solo sobre las esperadas y la de
      observabilidad (R15.2). Sin `sam` el paso queda `no ejecutado` y no cuenta como aprobado (R15.3).
    """

    def __init__(
        self,
        workspace_root: Path,
        verbose: bool = False,
        which: Callable[[str], Optional[str]] = shutil.which
    ) -> None:
        self.workspace_root = workspace_root
        self.verbose = verbose
        self.which = which
        self.results: List[Dict[str, Any]] = []
        self.steps: List[Dict[str, Any]] = []

    def locate_templates(self) -> List[Dict[str, Any]]:
        """
        Una entrada por plantilla: las esperadas (existan o no), la de observabilidad si existe
        y las descubiertas bajo `serverless-output/`.
        """
        entries: List[Dict[str, Any]] = []
        known: Set[str] = set()
        for skill, templates in EXPECTED_TEMPLATES.items():
            for relative in templates:
                entries.append(_new_entry(relative, "esperada", skill))
                known.add(relative)
        if (self.workspace_root / OBSERVABILITY_TEMPLATE).is_file():
            entries.append(_new_entry(OBSERVABILITY_TEMPLATE, "observabilidad", None))
            known.add(OBSERVABILITY_TEMPLATE)
        discovered = _discover_output_files(self.workspace_root, lambda name: name.lower().endswith((".yaml", ".yml")))
        for relative in discovered:
            if relative not in known:
                entries.append(_new_entry(relative, "descubierta", None))
        return entries

    def validate(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Valida todas las plantillas. Retorna (resultados por plantilla, pasos de validación).
        """
        entries = self.locate_templates()
        present: List[Tuple[Dict[str, Any], Path]] = []
        missing: List[str] = []
        expected_total = 0

        for entry in entries:
            path = self.workspace_root / entry["path"]
            if entry["kind"] == "esperada":
                expected_total += 1
            if path.is_file():
                present.append((entry, path))
            else:
                entry["status"] = STATUS_INVALID
                entry["errors"].append(
                    make_finding("S05-NO-ENCONTRADO", None, f"Archivo no encontrado: {path.name}")
                )
                missing.append(entry["path"])

        if missing:
            presence = make_step(
                STEP_EXPECTED_TEMPLATES, STATUS_INVALID,
                f"Faltan {len(missing)} de {expected_total} plantillas esperadas: {', '.join(missing)}"
            )
        else:
            presence = make_step(
                STEP_EXPECTED_TEMPLATES, STATUS_PASSED,
                f"Existen las {expected_total} plantillas esperadas"
            )

        lint_step = self._run_cfn_lint(present)
        sam_step = self._run_sam_validate(present)

        self.results = entries
        self.steps = [presence, lint_step, sam_step]
        return self.results, self.steps

    # -- cfn-lint ----------------------------------------------------------

    def _run_cfn_lint(self, present: List[Tuple[Dict[str, Any], Path]]) -> Dict[str, Any]:
        """
        Ejecuta `cfn-lint --format json` sobre todas las plantillas existentes en un solo proceso
        (por lotes si son más de `CFN_LINT_BATCH`) y vuelca los hallazgos en cada plantilla.
        """
        executable = self.which(CFN_LINT_COMMAND)
        if executable is None:
            for entry, _ in present:
                entry["status"] = _worst(entry["status"], STATUS_UNVERIFIED)
            return make_step(
                STEP_CFN_LINT, STATUS_UNVERIFIED,
                f"cfn-lint no está disponible en el PATH; instálalo con: {CFN_LINT_INSTALL_HINT}"
            )
        if not present:
            return make_step(STEP_CFN_LINT, STATUS_NOT_EXECUTED, "No hay plantillas que revisar")

        by_key = {_path_key(path): entry for entry, path in present}
        paths = [os.path.abspath(str(path)) for _, path in present]
        unattributed = 0
        try:
            for start in range(0, len(paths), CFN_LINT_BATCH):
                for item in self._cfn_lint_findings(executable, paths[start:start + CFN_LINT_BATCH]):
                    entry = by_key.get(_path_key(item.get("Filename", "")))
                    location = (item.get("Location") or {}).get("Start") or {}
                    finding = make_finding(
                        str((item.get("Rule") or {}).get("Id", "")),
                        location.get("LineNumber"),
                        str(item.get("Message", "")),
                        location.get("ColumnNumber")
                    )
                    if entry is None:
                        if item.get("Level") == "Error":
                            unattributed += 1
                    elif item.get("Level") == "Error":
                        entry["errors"].append(finding)
                    else:
                        entry["warnings"].append(finding)
        except _ToolFailure as failure:
            for entry, _ in present:
                entry["errors"] = []
                entry["warnings"] = []
                entry["status"] = _worst(entry["status"], STATUS_UNVERIFIED)
            return make_step(STEP_CFN_LINT, STATUS_UNVERIFIED, str(failure))

        error_count = unattributed
        warning_count = 0
        for entry, _ in present:
            for key in ("errors", "warnings"):
                entry[key].sort(key=lambda f: (f["line"] or 0, f.get("column") or 0, f["rule"], f["message"]))
            error_count += len(entry["errors"])
            warning_count += len(entry["warnings"])
            if entry["errors"]:
                entry["status"] = STATUS_INVALID

        detail = (
            f"{len(present)} plantillas revisadas con cfn-lint: "
            f"{error_count} Errores y {warning_count} Advertencias"
        )
        status = STATUS_INVALID if error_count else STATUS_PASSED
        return make_step(STEP_CFN_LINT, status, detail)

    def _cfn_lint_findings(self, executable: str, paths: List[str]) -> List[Dict[str, Any]]:
        """
        Una invocación de cfn-lint; devuelve la lista JSON de hallazgos o lanza `_ToolFailure`.
        """
        try:
            proc = _run_tool([executable, "--format", "json"] + paths, CFN_LINT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            raise _ToolFailure(f"cfn-lint no terminó en {CFN_LINT_TIMEOUT_SECONDS} s")
        except (OSError, subprocess.SubprocessError) as e:
            raise _ToolFailure(f"No se pudo ejecutar cfn-lint: {e}")

        output = (proc.stdout or "").strip()
        if not output:
            if proc.returncode == 0:
                return []
            raise _ToolFailure(
                f"cfn-lint terminó con código {proc.returncode} sin resultado: "
                f"{_snippet(proc.stderr, self.workspace_root)}"
            )
        try:
            findings = json.loads(output)
        except ValueError:
            findings = None
        if not isinstance(findings, list):
            raise _ToolFailure(
                f"cfn-lint no devolvió una lista JSON (código {proc.returncode}): "
                f"{_snippet(output or proc.stderr, self.workspace_root)}"
            )
        return [item for item in findings if isinstance(item, dict)]

    # -- sam validate --lint -------------------------------------------------

    def _run_sam_validate(self, present: List[Tuple[Dict[str, Any], Path]]) -> Dict[str, Any]:
        """
        Ejecuta `sam validate --lint` una vez por plantilla esperada y la de observabilidad.
        Sin `sam` en el PATH el paso queda `no ejecutado` (no aprobado).
        """
        executable = self.which(SAM_COMMAND)
        if executable is None:
            return make_step(
                STEP_SAM_VALIDATE, STATUS_NOT_EXECUTED,
                "sam no está instalado (no aparece en el PATH): no se ejecutó sam validate --lint "
                "y no cuenta como aprobado"
            )
        targets = [(entry, path) for entry, path in present if entry["kind"] in ("esperada", "observabilidad")]
        if not targets:
            return make_step(STEP_SAM_VALIDATE, STATUS_NOT_EXECUTED, "No hay plantillas esperadas que validar")

        counts = {STATUS_PASSED: 0, STATUS_INVALID: 0, STATUS_UNVERIFIED: 0}
        for entry, path in targets:
            command = [
                executable, "validate", "--lint", "--region", SAM_REGION,
                "--template-file", os.path.abspath(str(path))
            ]
            try:
                proc = _run_tool(command, SAM_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                result = {"status": STATUS_UNVERIFIED, "exit_code": None,
                          "output": f"sam no terminó en {SAM_TIMEOUT_SECONDS} s"}
            except (OSError, subprocess.SubprocessError) as e:
                result = {"status": STATUS_UNVERIFIED, "exit_code": None,
                          "output": f"No se pudo ejecutar sam: {e}"}
            else:
                result = {
                    "status": STATUS_PASSED if proc.returncode == 0 else STATUS_INVALID,
                    "exit_code": proc.returncode,
                    "output": _snippet(f"{proc.stdout}\n{proc.stderr}", self.workspace_root)
                }
            entry["sam"] = result
            entry["status"] = _worst(entry["status"], result["status"])
            counts[result["status"]] += 1

        detail = (
            f"{len(targets)} plantillas con sam validate --lint: {counts[STATUS_PASSED]} aprobadas, "
            f"{counts[STATUS_INVALID]} inválidas, {counts[STATUS_UNVERIFIED]} sin resultado"
        )
        if counts[STATUS_INVALID]:
            return make_step(STEP_SAM_VALIDATE, STATUS_INVALID, detail)
        if counts[STATUS_UNVERIFIED]:
            return make_step(STEP_SAM_VALIDATE, STATUS_UNVERIFIED, detail)
        return make_step(STEP_SAM_VALIDATE, STATUS_PASSED, detail)


# ---------------------------------------------------------------------------
# === LambdaCodeValidator (C05.1) ===
# Responsabilidad: validar el código Python de las funciones Lambda generadas
# ---------------------------------------------------------------------------

class LambdaCodeValidator:
    """
    Para cada archivo de código Lambda generado (R15.5):
      - sintaxis Python con `ast`;
      - presencia de `lambda_handler` (función, asignación o importación en el módulo);
      - dependencias de terceros declaradas en el `requirements.txt` del paquete.

    Dependencia de terceros: módulo raíz de un `import` o `from ... import` absoluto, en cualquier
    parte del archivo, que no sea de la biblioteca estándar, ni `boto3` o `botocore` (el runtime de
    Lambda los incluye), ni un módulo hermano del paquete. Se declara en el `requirements.txt` de la
    carpeta que contiene `lambda_function.py`, por nombre de distribución (`jwt` se declara como
    `PyJWT`): sin distinguir mayúsculas ni `-`, `_` o `.`, y sin versión, extras ni comentarios.
    """

    HANDLER = "lambda_handler"

    def __init__(self, workspace_root: Path, verbose: bool = False) -> None:
        self.workspace_root = workspace_root
        self.verbose = verbose
        self.results: List[Dict[str, Any]] = []
        self.step: Dict[str, Any] = {}

    def locate_code(self) -> List[Dict[str, Any]]:
        """
        Una entrada por archivo de código Lambda: los esperados (existan o no) y los
        `lambda_function.py` que se hallen bajo `serverless-output/`.
        """
        entries: List[Dict[str, Any]] = []
        known: Set[str] = set()
        for skill, code_files in EXPECTED_LAMBDA_CODE.items():
            for relative in code_files:
                entries.append(_new_entry(relative, "esperada", skill))
                known.add(relative)
        for relative in _discover_output_files(self.workspace_root, lambda name: name == "lambda_function.py"):
            if relative not in known:
                entries.append(_new_entry(relative, "descubierta", None))
        return entries

    def validate(self) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Valida todo el código Lambda. Retorna (resultados por archivo, paso de validación).
        """
        entries = self.locate_code()
        for entry in entries:
            path = self.workspace_root / entry["path"]
            if path.is_file():
                entry["errors"] = self.check_file(path)
            else:
                entry["errors"] = [make_finding("S05-NO-ENCONTRADO", None, f"Archivo no encontrado: {path.name}")]
            if entry["errors"]:
                entry["status"] = STATUS_INVALID

        invalid = [entry for entry in entries if entry["status"] == STATUS_INVALID]
        if invalid:
            step = make_step(
                STEP_LAMBDA_CODE, STATUS_INVALID,
                f"{len(invalid)} de {len(entries)} archivos de código Lambda con errores"
            )
        else:
            step = make_step(
                STEP_LAMBDA_CODE, STATUS_PASSED,
                f"{len(entries)} archivos de código Lambda sin errores"
            )
        self.results = entries
        self.step = step
        return self.results, self.step

    def check_file(self, path: Path) -> List[Dict[str, Any]]:
        """
        Hallazgos de un archivo de código Lambda (lista vacía si cumple R15.5).
        """
        try:
            source = path.read_bytes()
        except OSError as e:
            return [make_finding("S05-LECTURA", None, f"No se pudo leer el archivo: {e}")]

        try:
            tree = ast.parse(source, filename=path.name)
        except SyntaxError as e:
            return [make_finding("S05-SINTAXIS", e.lineno, f"Error de sintaxis Python: {e.msg}", e.offset)]
        except (ValueError, RecursionError, MemoryError) as e:
            return [make_finding("S05-SINTAXIS", None, f"No se pudo analizar el código Python: {e}")]

        findings: List[Dict[str, Any]] = []
        if not self._defines(tree, self.HANDLER):
            findings.append(make_finding(
                "S05-LAMBDA-HANDLER", None,
                f"Falta la función {self.HANDLER}(event, context) en el módulo"
            ))

        third_party = self._third_party_imports(tree, path.parent)
        if third_party:
            declared = self._declared_distributions(path.parent / "requirements.txt")
            for module, line in sorted(third_party.items(), key=lambda item: (item[1], item[0])):
                if self._is_declared(module, declared):
                    continue
                distribution = DISTRIBUTION_NAMES.get(module, (module,))[0]
                where = "el paquete no tiene requirements.txt" if declared is None \
                    else "no está declarado en requirements.txt"
                findings.append(make_finding(
                    "S05-DEPENDENCIA", line,
                    f"Importa `{module}` (dependencia de terceros) y {where}; agrega `{distribution}` "
                    f"al requirements.txt de {path.parent.name}/"
                ))
        return findings

    @staticmethod
    def _defines(tree: ast.Module, name: str) -> bool:
        """
        El módulo define `name` en su nivel superior: `def`, `async def`, asignación o importación.
        Un comentario o una cadena con `def lambda_handler` no cuenta.
        """
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                return True
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                return True
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
                return True
            if isinstance(node, (ast.Import, ast.ImportFrom)) and any(
                (alias.asname or alias.name) == name for alias in node.names
            ):
                return True
        return False

    @staticmethod
    def _third_party_imports(tree: ast.Module, package_dir: Path) -> Dict[str, int]:
        """
        Módulos raíz de terceros que importa el archivo, con la primera línea donde se importan.
        """
        siblings = {p.stem for p in package_dir.glob("*.py")}
        siblings |= {p.name for p in package_dir.iterdir() if p.is_dir()}
        standard = STDLIB_MODULES | set(getattr(sys, "stdlib_module_names", ()))
        found: Dict[str, int] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = [node.module.split(".")[0]]
            else:
                continue
            for root in roots:
                if root in standard or root in LAMBDA_RUNTIME_PACKAGES or root in siblings:
                    continue
                found[root] = min(node.lineno, found.get(root, node.lineno))
        return found

    @staticmethod
    def _normalize_distribution(name: str) -> str:
        """
        Nombre de distribución normalizado (PEP 503): minúsculas y `-` por cada grupo de `-`, `_` o `.`.
        """
        return re.sub(r"[-_.]+", "-", name).lower()

    @classmethod
    def _declared_distributions(cls, path: Path, seen: Optional[Set[str]] = None) -> Optional[Set[str]]:
        """
        Distribuciones declaradas en un `requirements.txt` (y en los que incluya con `-r`);
        `None` si el archivo no existe.
        """
        if not path.is_file():
            return None
        seen = set() if seen is None else seen
        key = _path_key(path)
        names: Set[str] = set()
        if key in seen:
            return names
        seen.add(key)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return names
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            include = re.match(r"(?:-r|--requirement)(?:\s+|=)(\S+)", line)
            if include:
                included = cls._declared_distributions(path.parent / include.group(1), seen)
                names |= included or set()
                continue
            if line.startswith("-"):
                continue
            match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", line)
            if match:
                names.add(cls._normalize_distribution(match.group(0)))
        return names

    @classmethod
    def _is_declared(cls, module: str, declared: Optional[Set[str]]) -> bool:
        """
        El módulo está declarado por su propio nombre o por el de su distribución (`jwt` → `PyJWT`).
        """
        if not declared:
            return False
        candidates = {cls._normalize_distribution(module)}
        candidates |= {cls._normalize_distribution(name) for name in DISTRIBUTION_NAMES.get(module, ())}
        return bool(candidates & declared)


# ---------------------------------------------------------------------------
# === CoverageAnalyzer ===
# Responsabilidad: analizar cobertura de endpoints
# ---------------------------------------------------------------------------

# Las cuatro verificaciones por endpoint (R16.1), en el orden en que se informan
COVERAGE_CHECKS = (
    "route_in_final_phase",
    "compute_defined",
    "authorization_matches",
    "blocking_anti_patterns_resolved",
)
# Última fase del API: `strangler/phases/template-api-phase-<N>.yaml` con N mayor (comparado como número);
# sin fases, la plantilla inicial del API (la misma selección de `GapTracker`)
FINAL_PHASE_FILE = re.compile(r"^template-api-phase-(\d+)\.ya?ml$", re.IGNORECASE)
PHASES_FOLDER = "strangler/phases"
INITIAL_API_TEMPLATE = "strangler/template-api-gateway.yaml"
# Destinos de cómputo que no son Lambda: plantilla que genera el Skill 03 y tipo del recurso que define el servicio
COMPUTE_SERVICES = {
    "fargate": ("strangler/compute/template-fargate.yaml", "AWS::ECS::Service"),
    "app_runner": ("strangler/compute/template-app-runner.yaml", "AWS::AppRunner::Service"),
}
BLOCKING_SEVERITY = "critical"   # un anti-patrón es bloqueante si su `severity` es esta (los `critical_blockers` del Skill 01)
GAP_CLOSED = "cerrada"


def _name_key(text: str) -> str:
    """El nombre sin mayúsculas ni separadores: `Reportes` y `reportes` coinciden."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _reference(text: Optional[str]) -> Optional[str]:
    """Id lógico al que apunta un valor `!Ref X` (o `Ref: X` en una plantilla JSON); None si el valor no es una referencia."""
    match = re.match(r"^(?:!Ref\s+|Ref:\s*)['\"]?([A-Za-z0-9]+)['\"]?$", (text or "").strip())
    return match.group(1) if match else None


def _route_path(path: Any) -> str:
    """La ruta con una barra inicial y sin barra final: `/api/clientes/` y `/api/clientes` son la misma ruta."""
    return "/" + "/".join(part for part in str(path or "").split("/") if part)


class CoverageAnalyzer:
    """
    Completitud por endpoint (R16.1, R16.2). Por cada endpoint del manifest informa cuatro verificaciones separadas:
      - `route_in_final_phase`: la plantilla de la última fase del API tiene un `AWS::ApiGateway::Method` con el mismo
        método y la misma ruta (sin la barra final); las fases anteriores no cuentan
      - `compute_defined`: con `compute_target = lambda`, la función del módulo está definida en esa misma plantilla;
        con `fargate` o `app_runner`, la plantilla de cómputo del Skill 03 define el servicio
      - `authorization_matches`: `CUSTOM` con el authorizer del API si `auth_required` es verdadero; `NONE` si es falso
      - `blocking_anti_patterns_resolved`: cada anti-patrón con `severity = critical` cita brechas (`gap_ids`) y todas
        están `cerrada` en `gaps` (el documento de `GapTracker`); sin brechas que lo respalden no está resuelto
    Los endpoints con `requires_architectural_transformation` se cuentan aparte de los de despliegue directo.
    El informe de cobertura no entra en `deployment_ready` (decisión 4).
    """

    def __init__(self, manifest: Dict[str, Any], workspace_root: Any, gaps: Optional[Dict[str, Any]] = None) -> None:
        self.manifest = manifest
        self.output_root = Path(workspace_root) / "serverless-output"
        self.gap_status = {
            entry.get("id"): entry.get("status")
            for entry in (gaps or {}).get("gaps", []) if isinstance(entry, dict)
        }
        self._templates: Dict[str, Optional[TemplateInventory]] = {}
        self._completeness: Optional[Dict[str, Any]] = None

    # -- lectura de la salida ------------------------------------------------

    def _read(self, relative: str) -> Optional[TemplateInventory]:
        """La plantilla de `serverless-output/<relative>`, o None si no existe o no se puede leer."""
        if relative not in self._templates:
            path = self.output_root / relative
            template: Optional[TemplateInventory] = None
            if path.is_file():
                try:
                    template = TemplateInventory.read(path)
                except TemplateInventoryError:
                    template = None
            self._templates[relative] = template
        return self._templates[relative]

    def _final_phase(self) -> Optional[TemplateInventory]:
        phases: List[Tuple[int, str]] = []
        folder = self.output_root / PHASES_FOLDER
        if folder.is_dir():
            for name in os.listdir(str(folder)):
                match = FINAL_PHASE_FILE.match(name)
                if match and (folder / name).is_file():
                    phases.append((int(match.group(1)), name))
        return self._read(f"{PHASES_FOLDER}/{max(phases)[1]}" if phases else INITIAL_API_TEMPLATE)

    @staticmethod
    def _routes(template: Optional[TemplateInventory]) -> Dict[Tuple[str, str], Resource]:
        """{(método HTTP, ruta): Method} de la plantilla; la ruta se arma con los `PathPart` de la cadena de `ParentId`."""
        routes: Dict[Tuple[str, str], Resource] = {}
        if template is None:
            return routes
        by_id = {resource.logical_id: resource for resource in template.resources}

        def path_of(logical_id: str) -> Optional[str]:
            parts: List[str] = []
            seen: Set[str] = set()
            current: Optional[str] = logical_id
            while current is not None:
                resource = by_id.get(current)
                part = resource.property("PathPart") if resource is not None else None
                if resource is None or resource.type != "AWS::ApiGateway::Resource" or part is None or current in seen:
                    return None
                seen.add(current)
                parts.append(part)
                current = _reference(resource.property("ParentId"))
            return "/" + "/".join(reversed(parts))

        for method in template.find("AWS::ApiGateway::Method"):
            verb = (method.property("HttpMethod") or "").strip().upper()
            target = method.property("ResourceId") or ""
            reference = _reference(target)
            path = path_of(reference) if reference else ("/" if "RootResourceId" in target else None)
            if verb and path is not None:
                routes.setdefault((verb, path), method)
        return routes

    # -- las cuatro verificaciones --------------------------------------------

    def _compute_defined(self, endpoint: Dict[str, Any], module_name: str, final_phase: Optional[TemplateInventory]) -> bool:
        target = endpoint.get("compute_target", "lambda")
        if target == "lambda":
            if final_phase is None:
                return False
            for function in final_phase.functions():
                stem = function.logical_id[:-len("Function")] if function.logical_id.endswith("Function") else function.logical_id
                if _name_key(stem) == _name_key(module_name):
                    return True
            return False
        if target in COMPUTE_SERVICES:
            relative, resource_type = COMPUTE_SERVICES[target]
            template = self._read(relative)
            return template is not None and bool(template.find(resource_type))
        return False

    @staticmethod
    def _authorization_matches(method: Resource, auth_required: bool, final_phase: TemplateInventory) -> bool:
        auth_type = (method.property("AuthorizationType") or "").strip()
        authorizer = method.property("AuthorizerId")
        if not auth_required:
            return auth_type == "NONE" and authorizer is None
        if auth_type != "CUSTOM" or authorizer is None:
            return False
        target = _reference(authorizer)
        if target is None:
            return True   # `AuthorizerId` que no es una referencia local (por ejemplo, una importación): no se puede comprobar
        return any(resource.logical_id == target and resource.type == "AWS::ApiGateway::Authorizer"
                   for resource in final_phase.resources)

    def _blocking_resolved(self, endpoint: Dict[str, Any]) -> bool:
        for pattern in endpoint.get("anti_patterns") or []:
            if not isinstance(pattern, dict) or pattern.get("severity") != BLOCKING_SEVERITY:
                continue
            gap_ids = pattern.get("gap_ids") or []
            if not gap_ids or any(self.gap_status.get(gap_id) != GAP_CLOSED for gap_id in gap_ids):
                return False
        return True

    # -- resultados ---------------------------------------------------------

    def completeness(self) -> Dict[str, Any]:
        """
        El objeto `endpoint_completeness` de `gap-coverage.json`: `total`, `direct`, `requires_transformation`, `checks` (cuántos
        endpoints cumplen cada verificación) y `endpoints` (una fila por endpoint con sus cuatro verificaciones).
        """
        if self._completeness is not None:
            return self._completeness
        final_phase = self._final_phase()
        routes = self._routes(final_phase)
        rows: List[Dict[str, Any]] = []
        for module in self.manifest.get("modules", []):
            if not isinstance(module, dict):
                continue
            for endpoint in module.get("endpoints", []):
                if not isinstance(endpoint, dict):
                    continue
                method = routes.get((str(endpoint.get("method") or "").upper(), _route_path(endpoint.get("path"))))
                rows.append({
                    "id": endpoint.get("id"),
                    "requires_architectural_transformation": endpoint.get("requires_architectural_transformation") is True,
                    "checks": {
                        "route_in_final_phase": method is not None,
                        "compute_defined": self._compute_defined(endpoint, str(module.get("name") or ""), final_phase),
                        "authorization_matches": method is not None and final_phase is not None
                        and self._authorization_matches(method, endpoint.get("auth_required") is True, final_phase),
                        "blocking_anti_patterns_resolved": self._blocking_resolved(endpoint),
                    },
                })
        transformed = sum(1 for row in rows if row["requires_architectural_transformation"])
        self._completeness = {
            "total": len(rows),
            "direct": len(rows) - transformed,
            "requires_transformation": transformed,
            "checks": {name: sum(1 for row in rows if row["checks"][name]) for name in COVERAGE_CHECKS},
            "endpoints": rows,
        }
        return self._completeness

    def analyze(self) -> Dict[str, Any]:
        """
        Resumen para `validation-report`: los endpoints de despliegue directo con las cuatro verificaciones cumplidas sobre el
        total de directos. El endpoint con transformación arquitectónica no se cuenta como directo (R16.2).
        """
        completeness = self.completeness()
        direct = [row for row in completeness["endpoints"] if not row["requires_architectural_transformation"]]
        covered = sum(1 for row in direct if all(row["checks"].values()))
        return {
            "total_endpoints": completeness["total"],
            "direct_endpoints": completeness["direct"],
            "requires_transformation": completeness["requires_transformation"],
            "covered_endpoints": covered,
            "percentage": round(covered / len(direct) * 100, 2) if direct else 0.0,
        }


# ---------------------------------------------------------------------------
# === ReportGenerator ===
# Responsabilidad: generar reportes de validación
# ---------------------------------------------------------------------------

GENERATION_DATE_PREFIX = "Fecha de generación:"


def generation_date() -> str:
    """
    Fecha de generación en UTC (AAAA-MM-DD). Es el único dato que cambia entre dos ejecuciones con el mismo
    manifiesto y las mismas opciones, y solo va en una línea `Fecha de generación:` de los `.md` (D-16).
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class ReportGenerator:
    """
    Genera reportes de validación en JSON y Markdown.
    """

    def __init__(
        self,
        template_results: List[Dict[str, Any]],
        code_results: List[Dict[str, Any]],
        steps: List[Dict[str, Any]],
        coverage: Dict[str, Any],
        gaps: Dict[str, Any],
        warnings: int,
        errors: int,
        gap_titles: Optional[Dict[str, str]] = None,
        generated_on: Optional[str] = None
    ) -> None:
        self.template_results = template_results
        self.code_results = code_results
        self.steps = steps
        self.coverage = coverage
        self.gaps = gaps
        self.gap_titles = gap_titles or {}
        self.gap_summary = GapTracker.summarize(gaps)
        self.warnings = warnings
        self.errors = errors
        # Una sola fecha por ejecución: los dos .md llevan la misma aunque la ejecución cruce la medianoche
        self.generated_on = generated_on or generation_date()
        # R15.6: función pura de los estados de los pasos; no depende de las brechas
        self.ready = deployment_ready(step["status"] for step in steps)
        self.exit_code = exit_code_for(step["status"] for step in steps)

    def _step_status(self, name: str) -> Optional[str]:
        """
        Estado del paso `name`, o None si el reporte no lo tiene.
        """
        return next((step["status"] for step in self.steps if step["name"] == name), None)

    def generate_json_report(self) -> Dict[str, Any]:
        """
        Genera reporte en formato JSON.
        """
        status = "success"
        if self.exit_code == EXIT_UNVERIFIED:
            status = "unverified"
        elif self.exit_code == EXIT_VALIDATION_ERRORS:
            status = "error"
        elif self.warnings > 0:
            status = "warning"

        return {
            "_warning": PROFESSIONAL_REVIEW_WARNING,
            "status": status,
            "summary": {
                "total_templates": len(self.template_results),
                "valid_templates": len([r for r in self.template_results if r["status"] == STATUS_PASSED]),
                "lambda_code_files": len(self.code_results),
                "warnings": self.warnings,
                "errors": self.errors
            },
            "steps": self.steps,
            "not_executed": not_executed_steps(self.steps),
            "templates": self.template_results,
            "lambda_code": self.code_results,
            "coverage": self.coverage,
            "gaps": self.gap_summary,
            "deployment_ready": self.ready
        }

    @staticmethod
    def _format_finding(finding: Dict[str, Any]) -> str:
        """
        Hallazgo en una línea: regla, línea y mensaje.
        """
        where = f" línea {finding['line']}" if finding.get("line") else ""
        return f"`{finding['rule']}`{where}: {finding['message']}"

    def _file_section(self, results: List[Dict[str, Any]]) -> str:
        """
        Lista Markdown de archivos validados con su estado y sus hallazgos.
        """
        icons = {STATUS_PASSED: "✅", STATUS_INVALID: "❌", STATUS_UNVERIFIED: "❓", STATUS_NOT_EXECUTED: "⏭️"}
        text = ""
        for result in results:
            warn = " ⚠️" if result["warnings"] else ""
            text += f"- {icons[result['status']]} `{result['path']}` — {result['status']}{warn}\n"
            for error in result["errors"]:
                text += f"  - ❌ {self._format_finding(error)}\n"
            for warning in result["warnings"]:
                text += f"  - ⚠️ {self._format_finding(warning)}\n"
            sam = result.get("sam")
            if sam:
                text += f"  - sam validate --lint: {sam['status']}"
                text += f" (código {sam['exit_code']})\n" if sam["exit_code"] is not None else "\n"
        return text + "\n"

    def generate_markdown_report(self) -> str:
        """
        Genera reporte en formato Markdown legible.
        """
        status_emoji = "✅"
        status_text = "Success"
        if self.exit_code == EXIT_UNVERIFIED:
            status_emoji, status_text = "❓", "Unverified"
        elif self.exit_code == EXIT_VALIDATION_ERRORS:
            status_emoji, status_text = "❌", "Failed"
        elif self.warnings > 0:
            status_emoji, status_text = "⚠️", "Warning"

        # Header
        report = f"""
# Validation Report

{GENERATION_DATE_PREFIX} {self.generated_on}

> {PROFESSIONAL_REVIEW_WARNING}

**Status:** {status_emoji} {status_text}  
**Deployment Ready:** {'✅ Yes' if self.ready else '❌ No'}

---

## Summary

| Metric | Value |
|--------|-------|
| Total templates | {len(self.template_results)} |
| Valid templates | {len([r for r in self.template_results if r["status"] == STATUS_PASSED])} |
| Lambda code files | {len(self.code_results)} |
| Warnings | {self.warnings} |
| Errors | {self.errors} |

---

## Validation Steps

| Step | Status | Detail |
|------|--------|--------|
"""
        for step in self.steps:
            report += f"| {step['name']} | {step['status']} | {step['detail']} |\n"

        not_executed = not_executed_steps(self.steps)
        if not_executed:
            report += (
                f"\nNot executed (they do not count as passed): {', '.join(not_executed)}\n"
            )

        report += """
---

## Templates Validation

"""
        # Plantillas esperadas por Skill
        for skill in ["skill-02", "skill-03", "skill-04"]:
            skill_results = [r for r in self.template_results if r.get("skill") == skill]
            if skill_results:
                skill_name = {
                    "skill-02": "Skill 02 (Persistence)",
                    "skill-03": "Skill 03 (Strangler Fig)",
                    "skill-04": "Skill 04 (Uploads)"
                }[skill]

                report += f"### {skill_name}\n\n"
                report += self._file_section(skill_results)

        # Plantillas de observabilidad y plantillas descubiertas bajo serverless-output/
        for kind, title in [("observabilidad", "Observability"), ("descubierta", "Discovered templates")]:
            kind_results = [r for r in self.template_results if r["kind"] == kind]
            if kind_results:
                report += f"### {title}\n\n"
                report += self._file_section(kind_results)

        # Código Lambda
        report += "## Lambda Code\n\n"
        report += self._file_section(self.code_results)

        # Coverage
        report += f"""
---

## Endpoint Coverage

| Metric | Value |
|--------|-------|
| Total endpoints | {self.coverage['total_endpoints']} |
| Direct endpoints | {self.coverage['direct_endpoints']} |
| Requires architectural transformation (counted apart) | {self.coverage['requires_transformation']} |
| Direct endpoints complete (four checks) | {self.coverage['covered_endpoints']} |
| Coverage of direct endpoints | {self.coverage['percentage']}% |

"""

        # Gaps (estado de cada brecha de la matriz; la evidencia y las pruebas están en gap-coverage.json)
        counts = self.gap_summary
        report += f"""
---

## Gap Resolution

Estado de las {counts['total']} brechas de la matriz: {counts['cerrada']} cerrada, {counts['parcial']} parcial, {counts['sin_automatizar']} sin_automatizar. La evidencia y las pruebas verificadoras de cada brecha están en `gap-coverage.json`. Una brecha cuyo tope es parcial se informa como «cobertura prevista» y nunca como cerrada.

| Gap | Description | Status | Cap | Missing conditions |
|-----|-------------|--------|-----|--------------------|
"""
        for entry in self.gaps["gaps"]:
            title = self.gap_titles.get(entry["id"], "")
            report += f"| {entry['id']} | {title} | {GapTracker.label(entry)} | {entry['max_status']} | {len(entry['missing'])} |\n"

        return textwrap.dedent(report).strip()

    def generate_deployment_checklist(self) -> str:
        """
        Genera checklist de deployment readiness.
        """
        checklist = f"""
# Deployment Checklist

{GENERATION_DATE_PREFIX} {self.generated_on}

> {PROFESSIONAL_REVIEW_WARNING}

---

## Pre-Deployment Validation

- [{'x' if self.errors == 0 and self._step_status(STEP_CFN_LINT) == STATUS_PASSED else ' '}] All templates pass cfn-lint
- [ ] Las brechas `sin_automatizar` están listadas con su motivo en gap-coverage.json (las que exigen una decisión humana se indican allí)
- [{'x' if self.coverage['percentage'] == 100 else ' '}] Cobertura del 100 % de los endpoints de despliegue directo (el endpoint con transformación arquitectónica se cuenta aparte)
- [ ] AWS CLI configured with valid credentials
- [ ] SAM CLI installed (for Lambda deployment)
- [ ] IAM permissions verified

---

## Deployment Sequence

### Phase 1: Persistence (Skill 02)

```bash
cd serverless-output/persistence

# Deploy VPC
aws cloudformation deploy \\
  --template-file template-vpc.yaml \\
  --stack-name migration-vpc-stack \\
  --capabilities CAPABILITY_IAM

# Deploy RDS
aws cloudformation deploy \\
  --template-file template-rds.yaml \\
  --stack-name migration-rds-stack \\
  --capabilities CAPABILITY_IAM
```

- [ ] VPC stack deployed successfully
- [ ] RDS stack deployed successfully
- [ ] RDS Proxy endpoint verified

---

### Phase 2: Strangler Fig (Skill 03)

```bash
cd serverless-output/strangler
ENVIRONMENT=dev
AWS_REGION=us-east-1

# Antes: guarda el secreto JWT en SSM (ver DEPLOYMENT_GUIDE.md de este Skill)

# Authorizer y tabla de revocación
sam deploy \\
  --template-file template-authorizer.yaml \\
  --stack-name "$ENVIRONMENT-authorizer" \\
  --capabilities CAPABILITY_IAM \\
  --resolve-s3 \\
  --parameter-overrides \\
      EnvironmentName="$ENVIRONMENT" \\
      JWTSecretKey=$(aws ssm get-parameter --name "/$ENVIRONMENT/jwt-secret" --with-decryption \\
        --query Parameter.Value --output text --region "$AWS_REGION") \\
  --region "$AWS_REGION"

# API Gateway, fase 0
sam deploy \\
  --template-file template-api-gateway.yaml \\
  --stack-name "$ENVIRONMENT-api" \\
  --capabilities CAPABILITY_IAM \\
  --resolve-s3 \\
  --parameter-overrides \\
      EnvironmentName="$ENVIRONMENT" \\
      ApiStageName=prod \\
      MonolithURL=<URL_DE_TU_MONOLITO> \\
  --region "$AWS_REGION"
```

- [ ] Authorizer stack deployed (exports AuthorizerFunctionArn)
- [ ] API Gateway (phase 0) deployed
- [ ] API Gateway URL obtained
- [ ] Phases 1 to N deployed following strangler/DEPLOYMENT_GUIDE.md

---

### Phase 3: Uploads (Skill 04)

```bash
cd serverless-output/uploads
ENVIRONMENT=dev

# Bucket de S3
aws cloudformation deploy \\
  --template-file template-s3.yaml \\
  --stack-name upload-s3-stack \\
  --parameter-overrides Environment=dev \\
  --capabilities CAPABILITY_IAM

# ARN del authorizer del Skill 03 (mismo ENVIRONMENT de la fase 2)
AUTHORIZER_ARN=$(aws cloudformation describe-stacks \\
  --stack-name "$ENVIRONMENT-authorizer" \\
  --query "Stacks[0].Outputs[?OutputKey=='AuthorizerFunctionArn'].OutputValue" \\
  --output text)

# Función de POST prefirmado
sam build --template-file template-presigned-lambda.yaml
sam deploy \\
  --stack-name upload-lambda-stack \\
  --parameter-overrides \\
      Environment=dev \\
      BucketStackName=upload-s3-stack \\
      AuthorizerFunctionArn=$AUTHORIZER_ARN \\
  --capabilities CAPABILITY_IAM \\
  --resolve-s3
```

- [ ] S3 bucket deployed
- [ ] CORS configuration verified
- [ ] Presigned URL Lambda deployed
- [ ] Presigned URL endpoint tested


---

## Post-Deployment Tests

- [ ] Smoke test: GET /health responds 200
- [ ] Auth test: POST /api/auth/login returns JWT
- [ ] Query test: GET /api/clientes with JWT returns data
- [ ] Upload test: GET /upload-url (with the JWT in the Authorization header) returns presigned URL
- [ ] E2E test: Complete flow (auth → query → upload)

---

## Monitoring Setup

- [ ] CloudWatch Logs configured for all Lambdas
- [ ] CloudWatch Dashboard created
- [ ] SNS alerts configured (optional)
- [ ] X-Ray tracing enabled (optional)

---

**Next Steps:**
1. Review this checklist
2. Execute deployment commands in order
3. Run post-deployment tests
4. Monitor CloudWatch for errors
"""
        return textwrap.dedent(checklist).strip()


# ---------------------------------------------------------------------------
# === OutputWriter ===
# Responsabilidad: escribir reportes en disco
# ---------------------------------------------------------------------------

class OutputWriter:
    """
    Escribe los reportes de validación en disco.
    """

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir

    def write_all(
        self,
        json_report: Dict[str, Any],
        markdown_report: str,
        deployment_checklist: str,
        gap_coverage: Dict[str, Any]
    ) -> None:
        """
        Escribe todos los reportes generados.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # JSON report (mismo formato que gap-coverage.json: sangría de 2, sin escapar los caracteres no ASCII)
        self._write_file("validation-report.json", json.dumps(json_report, indent=2, ensure_ascii=False))
        
        # Markdown report
        self._write_file("validation-report.md", markdown_report)
        
        # Deployment checklist
        self._write_file("deployment-checklist.md", deployment_checklist)
        
        # Gap coverage (lo escribe GapTracker: UTF-8 sin BOM y LF)
        GapTracker.write(self.output_dir / "gap-coverage.json", gap_coverage)
        print("   📄 gap-coverage.json")

        print(f"\n✅ Reportes generados en: {self.output_dir}")

    def _write_file(self, filename: str, content: str) -> None:
        """
        Escribe un archivo en output_dir: UTF-8 sin BOM, saltos LF y un salto final, igual en Windows y en Linux.
        """
        file_path = self.output_dir / filename
        data = content.replace("\r\n", "\n").rstrip("\n") + "\n"
        file_path.write_bytes(data.encode("utf-8"))

        print(f"   📄 {filename}")


# ---------------------------------------------------------------------------
# === CLI ===
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    """
    Parsea argumentos de línea de comandos.
    """
    parser = argparse.ArgumentParser(
        description="Valida la infraestructura serverless generada por Skills 1-4.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""
        Ejemplos de uso:
          python validate_infrastructure.py --manifest migration-manifest.json
          python validate_infrastructure.py --manifest ../manifest.json --output ./validation
          python validate_infrastructure.py --manifest manifest.json --verbose
          python validate_infrastructure.py --manifest manifest.json --workspace ./mi-proyecto
          python validate_infrastructure.py --manifest manifest.json --generate all

        Programas externos (se buscan en el PATH): cfn-lint (obligatorio; sin él el
        resultado es "no verificado" y el código de salida 3) y sam (opcional; sin él
        `sam validate --lint` queda "no ejecutado").

        Códigos de salida: 0 sin errores; 1 manifiesto inexistente, ilegible o incompleto;
        2 validación con errores (no desplegar); 3 no verificado (falta cfn-lint).
        """)
    )

    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="Ruta al migration-manifest.json (generado por Skill 01)"
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Directorio de los reportes de validación "
             f"(default: <workspace>/{DEFAULT_OUTPUT_DIR}; una ruta relativa cuenta desde el directorio actual)"
    )

    parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Raíz del workspace, la carpeta que contiene serverless-output/ "
             "(default: la carpeta que contiene a la del manifest, como en monolith/migration-manifest.json)"
    )

    parser.add_argument(
        "--generate",
        choices=GENERATE_CHOICES,
        default=None,
        help="Genera antes de validar, en la misma ejecución, la observabilidad (observability), la operación "
             "(operations) o las dos (all) bajo <workspace>/serverless-output/. Sin la opción solo valida"
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Mostrar detalles de cada validación"
    )

    return parser.parse_args()


_STATUS_ICONS = {
    STATUS_PASSED: "✅",
    STATUS_INVALID: "❌",
    STATUS_NOT_EXECUTED: "⏭️ ",
    STATUS_UNVERIFIED: "❓",
}


def count_findings(results: Iterable[Dict[str, Any]]) -> Tuple[int, int]:
    """
    Retorna (advertencias, errores) de los resultados por archivo. Una plantilla que
    `sam validate --lint` rechaza cuenta como un error.
    """
    warnings = 0
    errors = 0
    for result in results:
        warnings += len(result["warnings"])
        errors += len(result["errors"])
        if result.get("sam", {}).get("status") == STATUS_INVALID:
            errors += 1
    return warnings, errors


def print_validation_details(results: List[Dict[str, Any]], verbose: bool) -> None:
    """
    Imprime cada archivo con hallazgos (regla, línea y mensaje); con `verbose`, también los aprobados.
    """
    for result in results:
        sam = result.get("sam") or {}
        noteworthy = result["status"] != STATUS_PASSED or result["warnings"]
        if not (verbose or noteworthy):
            continue
        print(f"   {_STATUS_ICONS[result['status']]} {result['path']}")
        for error in result["errors"]:
            where = f" línea {error['line']}" if error.get("line") else ""
            print(f"      ❌ {error['rule']}{where}: {error['message']}")
        for warning in result["warnings"]:
            where = f" línea {warning['line']}" if warning.get("line") else ""
            print(f"      ⚠️  {warning['rule']}{where}: {warning['message']}")
        if sam.get("status") in (STATUS_INVALID, STATUS_UNVERIFIED):
            print(f"      ❌ sam validate --lint: {sam['status']}")
            for line in (sam.get("output") or "").splitlines()[:6]:
                print(f"         {line}")


def print_steps(steps: List[Dict[str, Any]]) -> None:
    """
    Imprime el estado de cada paso de validación.
    """
    for step in steps:
        print(f"   {_STATUS_ICONS[step['status']]} {step['name']}: {step['status']} — {step['detail']}")


def generate_artifacts(choice: str, manifest_path: Path, serverless_dir: Path) -> List[Tuple[str, Any]]:
    """
    Ejecuta `--generate`: la observabilidad y/o la operación, en ese orden, sobre la salida de los Skills 02 a 04.
    Cada módulo escribe solo su carpeta (`observability/`, `operations/`). Devuelve (carpeta, resultado del módulo).
    """
    produced: List[Tuple[str, Any]] = []
    if choice in (GENERATE_OBSERVABILITY, GENERATE_ALL):
        produced.append(("observability", generate_observability(manifest_path, serverless_dir)))
    if choice in (GENERATE_OPERATIONS, GENERATE_ALL):
        produced.append(("operations", generate_operations(manifest_path, serverless_dir)))
    return produced


def print_generated(produced: List[Tuple[str, Any]], verbose: bool) -> None:
    """
    Imprime lo que generó cada módulo y sus avisos (`notes`).
    """
    for folder, output in produced:
        print(f"   📁 {OUTPUT_FOLDER}/{folder}/: {len(output.files)} archivos")
        if verbose:
            for name in sorted(output.files):
                print(f"      {name}")
        for note in output.notes:
            print(f"   ℹ️  {note}")


def main() -> int:
    """
    Punto de entrada principal del validador.
    """
    args = parse_args()

    print("=" * 70)
    print("Skill 05 — Validador de Infraestructura")
    print(f"Versión: {SKILL_VERSION}")
    print("=" * 70)

    # Paso 1: Cargar manifest
    print(f"\n📄 Cargando manifest: {args.manifest}")
    try:
        loader = ManifestLoader(args.manifest)
        manifest = loader.load()
    except ManifestError as e:
        print(f"\n{e}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    workspace_root = args.workspace if args.workspace is not None else args.manifest.parent.parent
    if not workspace_root.is_dir():
        print(
            f"\n❌ Workspace no encontrado: {workspace_root}\n"
            f"   Indica con --workspace la carpeta que contiene serverless-output/",
            file=sys.stderr
        )
        return EXIT_INVALID_INPUT
    print(f"✅ Manifest cargado: {manifest['summary'].get('total_endpoints', 0)} endpoints")
    try:
        tracker = GapTracker.load()
    except GapTrackerError as e:
        print(f"\n❌ {e}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    output_dir = args.output if args.output is not None else workspace_root / DEFAULT_OUTPUT_DIR

    # Paso 1b: Generar antes de validar (--generate), para que las plantillas y gap-coverage.json vean los artefactos
    if args.generate:
        print(f"\n🛠️  Generando con --generate {args.generate} en {workspace_root / OUTPUT_FOLDER}...")
        try:
            produced = generate_artifacts(args.generate, args.manifest, workspace_root / OUTPUT_FOLDER)
        except (ObservabilityError, OperationsError, OSError) as e:
            print(f"\n❌ No se pudo generar con --generate {args.generate}: {e}", file=sys.stderr)
            return EXIT_INVALID_INPUT
        print_generated(produced, args.verbose)

    # Paso 2: Validar plantillas (cfn-lint, sam validate --lint) y código Lambda
    print(f"\n🔍 Validando plantillas CloudFormation con cfn-lint y sam validate --lint...")
    template_validator = TemplateValidator(workspace_root, verbose=args.verbose)
    template_results, template_steps = template_validator.validate()

    print(f"\n🔍 Validando código Lambda (ast y requirements.txt)...")
    code_validator = LambdaCodeValidator(workspace_root, verbose=args.verbose)
    code_results, code_step = code_validator.validate()

    steps = template_steps + [code_step]
    print_validation_details(template_results, args.verbose)
    print_validation_details(code_results, args.verbose)
    print_steps(steps)

    template_warnings, template_errors = count_findings(template_results)
    lambda_warnings, lambda_errors = count_findings(code_results)
    total_warnings = template_warnings + lambda_warnings
    total_errors = template_errors + lambda_errors

    # Paso 3: Estado de las brechas de la matriz (D-8, D-9); el total sale de la matriz
    print(f"\n🔧 Evaluando el estado de las brechas de la matriz...")
    gaps = tracker.evaluate(workspace_root, manifest, args.manifest, template_results)
    gap_counts = GapTracker.summarize(gaps)
    print(f"✅ Brechas de la matriz: {gap_counts['total']}: {gap_counts['cerrada']} cerrada, "
          f"{gap_counts['parcial']} parcial, {gap_counts['sin_automatizar']} sin_automatizar")
    for entry in gaps["gaps"]:
        print(f"   {entry['id']} {tracker.titles[entry['id']]}: {GapTracker.label(entry)}")

    # Paso 4: Completitud por endpoint (R16.1, R16.2); va en gap-coverage.json y no cambia deployment_ready
    print(f"\n📊 Analizando cobertura de endpoints...")
    coverage_analyzer = CoverageAnalyzer(manifest, workspace_root, gaps)
    coverage = coverage_analyzer.analyze()
    gaps["endpoint_completeness"] = coverage_analyzer.completeness()
    print(f"✅ Cobertura: {coverage['covered_endpoints']}/{coverage['direct_endpoints']} endpoints directos completos "
          f"({coverage['percentage']}%); {coverage['requires_transformation']} con transformación arquitectónica (contados aparte)")

    # Paso 5: Generar reportes
    print(f"\n📝 Generando reportes...")
    report_gen = ReportGenerator(
        template_results=template_results,
        code_results=code_results,
        steps=steps,
        coverage=coverage,
        gaps=gaps,
        warnings=total_warnings,
        errors=total_errors,
        gap_titles=tracker.titles
    )

    json_report = report_gen.generate_json_report()
    markdown_report = report_gen.generate_markdown_report()
    deployment_checklist = report_gen.generate_deployment_checklist()

    # Paso 6: Escribir reportes
    print(f"\n💾 Escribiendo reportes en: {output_dir}")
    writer = OutputWriter(output_dir)
    writer.write_all(
        json_report=json_report,
        markdown_report=markdown_report,
        deployment_checklist=deployment_checklist,
        gap_coverage=gaps
    )

    # Paso 7: Resumen final (el código de salida sale de los estados de los pasos)
    exit_code = report_gen.exit_code
    not_executed = not_executed_steps(steps)
    print("\n" + "=" * 70)
    if exit_code == EXIT_UNVERIFIED:
        print("❓ Validación NO VERIFICADA")
        print("=" * 70)
        print(f"\n⚠️  Algún paso no pudo verificarse y no se puede declarar la infraestructura lista para desplegar:")
        for step in steps:
            if step["status"] == STATUS_UNVERIFIED:
                print(f"   • {step['name']}: {step['detail']}")
        if any(step["name"] == STEP_CFN_LINT and step["status"] == STATUS_UNVERIFIED for step in steps):
            print(f"\n📚 Instala cfn-lint y vuelve a ejecutar la validación:")
            print(f"   {CFN_LINT_INSTALL_HINT}\n")
        if total_errors > 0:
            print(f"⚠️  Además se encontraron {total_errors} errores; revisa {output_dir}/validation-report.md\n")
        return EXIT_UNVERIFIED
    elif exit_code == EXIT_VALIDATION_ERRORS:
        print("❌ Validación FALLIDA")
        print("=" * 70)
        print(f"\n⚠️  Se encontraron {total_errors} errores.")
        print(f"   Revisa {output_dir}/validation-report.md para detalles.\n")
        print(f"🔧 Acciones recomendadas:")
        print(f"   1. Lee los errores específicos en el reporte")
        print(f"   2. Regenera los templates problemáticos")
        print(f"   3. Vuelve a ejecutar la validación\n")
        return EXIT_VALIDATION_ERRORS
    else:
        print("✅ Validación EXITOSA")
        print("=" * 70)
        print(f"\n🎉 Infraestructura lista para desplegar!")
        print(f"   • {len(template_results)} plantillas y {len(code_results)} archivos de código Lambda validados")
        if total_warnings > 0:
            print(f"   • {total_warnings} advertencias (no bloquean el despliegue); revisa {output_dir}/validation-report.md")
        if not_executed:
            print(f"   • Pasos no ejecutados (no cuentan como aprobados): {', '.join(not_executed)}")
        print(f"   • {coverage['covered_endpoints']}/{coverage['direct_endpoints']} endpoints directos completos "
              f"({coverage['percentage']}%); {coverage['requires_transformation']} con transformación arquitectónica aparte")
        print(f"   • Brechas: {gap_counts['cerrada']} cerrada, {gap_counts['parcial']} parcial, {gap_counts['sin_automatizar']} sin_automatizar (detalle en {output_dir}/gap-coverage.json)\n")
        print(f"📚 Próximos pasos:")
        print(f"   1. Revisa {output_dir}/deployment-checklist.md")
        print(f"   2. Ejecuta los comandos de deployment en orden")
        print(f"   3. Prueba los endpoints migrados\n")
        return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
