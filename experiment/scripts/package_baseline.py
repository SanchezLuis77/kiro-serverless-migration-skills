"""
Intento de empaquetar el Baseline sin modificar sus archivos (tarea 25.10; R22.17, R22.18, R22.19, R22.20, R22.21; D-21).

El Baseline (`monolith/serverless_taller/`) es un proyecto del Serverless Framework 3, no una Plantilla_SAM. Para poder medir
MET-3 sobre él, este script obtiene la Plantilla_Baseline_Empaquetada con `serverless package` y deja la evidencia en
`experiment/results/baseline-packaging.json`. No despliega nada: `serverless package` solo genera la plantilla y, como mucho,
lee AWS para resolver las variables `${ssm:...}`. No crea, modifica ni elimina recursos de AWS.

Procedimiento:

  1. Copia de trabajo. El Baseline se copia a `experiment/results/baseline-work/` (carpeta ignorada por Git) y `serverless`
     se ejecuta siempre dentro de la copia, nunca en el original. La copia es nueva en cada intento: se borra lo que hubiera de
     un intento anterior, de modo que nunca se reutiliza una plantilla vieja. Se rechaza con `ValueError`, sin tocar nada, una
     carpeta de trabajo que sea el Baseline, que esté dentro de él o que lo contenga (incluida la raíz del repositorio).
  2. Hash antes y después. Se calcula el SHA-256 del árbol del Baseline antes de copiarlo y otra vez al terminar. Los dos valores
     van en el archivo de resultado. Si difieren, el empaquetado modificó el Baseline y el script lanza `RuntimeError` sin
     publicar el resultado: ningún archivo del Baseline se edita para que el empaquetado funcione.
  3. Tope de 4 horas. El tiempo máximo es un parámetro (`time_box_hours`, 4 por defecto). Se mide con un reloj inyectable
     (`time.monotonic` por defecto). Si `serverless package` no termina dentro del límite, se corta y el intento queda como
     `no aplicable`. Un empaquetado que termina bien pero fuera de tiempo también es `no aplicable`.
  4. `no aplicable` con evidencia. Si el CLI de Serverless no está instalado (este script nunca lo instala), si exige cuenta o
     licencia, si el empaquetado falla por causas ajenas a las plantillas o si se agota el tiempo, el resultado es
     `no aplicable` con el motivo exacto y la evidencia: comando, salida, código de salida y fecha. Nunca se expresa como
     0 %: el archivo no lleva `percent`, `rate` ni `improvement`.

Archivo `baseline-packaging.json` (UTF-8 sin BOM, LF, sangría de 2 espacios):

  status   "empaquetado" (hay plantilla; el empaquetado no mide nada) o "no aplicable"
  template solo con "empaquetado": ruta de la plantilla, relativa al repositorio y con `/`
  reason   solo con "no aplicable": el motivo exacto
  attempt  procedure, time_box_hours, elapsed_seconds, source_tree_sha256_before, source_tree_sha256_after y
           evidence (lista de {command, exit_code, output_excerpt, date} en orden de ejecución)

Uso: `python experiment/scripts/package_baseline.py [--time-box-hours 4]`. Termina con 0 si escribió el archivo, tanto con
plantilla como con `no aplicable`. Solo usa la biblioteca estándar.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[2]
DEFAULT_TIME_BOX_HOURS = 4
SOURCE_RELATIVE = "monolith/serverless_taller"
WORK_DIR_RELATIVE = "experiment/results/baseline-work"
OUTPUT_RELATIVE = "experiment/results/baseline-packaging.json"
TEMPLATE_RELATIVE = ".serverless/cloudformation-template-update-stack.json"
PROCEDURE = "serverless package sobre una copia de trabajo y sam deploy con el mismo protocolo que T3"
EXCERPT_CHARS = 2000
#: Señales de que el CLI de Serverless pide cuenta o licencia de Serverless (no credenciales de AWS). Ningún término es un
#: dominio: el CLI imprime `Docs: docs.serverless.com` y `Support: forum.serverless.com` al final de cualquier error, y un
#: patrón que casara `serverless.com` clasificaría como "cuenta o licencia" cualquier fallo.
ACCOUNT_PATTERN = re.compile(
    r"licen[sc]e|serverless[ _]login|serverless_access_key|(?<!aws )(?<!aws-)\baccess[ _-]?key"  # no la clave de acceso de AWS
    r"|serverless (?:framework )?(?:v\d+ )?(?:account|dashboard)"
    r"|(?:log|sign) ?in (?:to|with) serverless"
    r"|requires? (?:you to )?(?:log|sign) ?in\b|must (?:be )?(?:log|sign)(?:ged|ed)? ?in\b", re.IGNORECASE)
#: Líneas de pie que el CLI de Serverless añade a todo error (`Environment:`, `Docs:`, `Support:`, `Bugs:`): no son el error.
FOOTER_LINE = re.compile(r"^\s*(?:Environment|Docs|Support|Bugs|Issues)\s*:", re.IGNORECASE)


def tree_sha256(root: Path) -> str:
    """SHA-256 del árbol: por cada archivo, en orden de ruta relativa con `/`, la ruta en UTF-8 y sus bytes."""
    files = {p.relative_to(root).as_posix(): p for p in Path(root).rglob("*") if p.is_file()}
    digest = hashlib.sha256()
    for relative in sorted(files):
        digest.update(relative.encode("utf-8"))
        digest.update(files[relative].read_bytes())
    return digest.hexdigest()


def _kill_tree(process: "subprocess.Popen[str]") -> None:
    """Termina el proceso y sus hijos: en Windows `serverless` es un `.cmd` que lanza `node`, y matar solo el shim deja el pipe abierto."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.kill()
    except OSError:
        pass


def _run(argv: List[str], cwd: Path, timeout: float) -> Tuple[int, str, bool]:
    """Ejecuta `argv` (resuelto con el PATH) en `cwd`; devuelve (código de salida, salida, se agotó el tiempo).

    Código 127 = el ejecutable no está en el PATH; 124 = se agotó el tiempo y el proceso se cortó.
    """
    executable = shutil.which(argv[0])
    if executable is None:
        return 127, f"no se encontró {argv[0]} en el PATH", False
    options: Dict[str, Any] = {} if sys.platform == "win32" else {"start_new_session": True}
    process = subprocess.Popen([executable, *argv[1:]], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace", **options)
    try:
        stdout, stderr = process.communicate(timeout=max(timeout, 1))
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        stdout, stderr = process.communicate()
        return 124, (stdout or "") + (stderr or ""), True
    # stdout y después stderr: la última línea no vacía es la del error que imprime el CLI.
    return process.returncode, (stdout or "") + (stderr or ""), False


def _make_writable_and_retry(function: Callable[[str], Any], path: str, _error: Any) -> None:
    os.chmod(path, stat.S_IWRITE)
    function(path)


def _remove_tree(path: Path) -> None:
    """Borra una carpeta aunque tenga archivos de solo lectura (frecuente en Windows)."""
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_make_writable_and_retry)
    else:
        shutil.rmtree(path, onerror=_make_writable_and_retry)


def _overlaps(first: Path, second: Path) -> bool:
    first, second = first.resolve(), second.resolve()
    return first == second or first in second.parents or second in first.parents


def _hours_text(hours: float) -> str:
    return f"{hours:g} {'hora' if hours == 1 else 'horas'}"


def package(repo: Path = REPO, *, source: Optional[Path] = None, work_dir: Optional[Path] = None,
            output_file: Optional[Path] = None, time_box_hours: float = DEFAULT_TIME_BOX_HOURS,
            clock: Callable[[], float] = time.monotonic, today: Optional[datetime.date] = None) -> Dict[str, Any]:
    """Empaqueta el Baseline en una copia de trabajo, escribe `output_file` y devuelve el mismo diccionario."""
    repo = Path(repo)
    source = Path(source) if source else repo / SOURCE_RELATIVE
    work_dir = Path(work_dir) if work_dir else repo / WORK_DIR_RELATIVE
    output_file = Path(output_file) if output_file else repo / OUTPUT_RELATIVE
    if time_box_hours <= 0:
        raise ValueError(f"el tiempo máximo debe ser positivo, no {time_box_hours:g} horas")
    if not source.is_dir():
        raise FileNotFoundError(f"no existe el Baseline en {source}")
    if _overlaps(work_dir, source):
        raise ValueError(f"la carpeta de trabajo {work_dir} es el Baseline, está dentro de él o lo contiene")
    if source.resolve() in output_file.resolve().parents:
        raise ValueError(f"el archivo de resultado {output_file} quedaría dentro del Baseline")

    date = (today or datetime.date.today()).isoformat()
    started, limit = clock(), time_box_hours * 3600
    before = tree_sha256(source)
    evidence: List[Dict[str, Any]] = []

    def remaining() -> float:
        return limit - (clock() - started)

    def record(argv: List[str], code: int, output: str) -> None:
        evidence.append({"command": " ".join(argv), "exit_code": code,
                         "output_excerpt": output.strip()[-EXCERPT_CHARS:] or "(sin salida)", "date": date})

    def finish(status: str, **extra: Any) -> Dict[str, Any]:
        after = tree_sha256(source)
        if after != before:
            raise RuntimeError(f"el empaquetado modificó el Baseline (SHA-256 {before} antes y {after} después); no se publica el resultado")
        result: Dict[str, Any] = {"status": status, **extra}
        result["attempt"] = {"procedure": PROCEDURE, "time_box_hours": time_box_hours, "elapsed_seconds": clock() - started,
                             "source_tree_sha256_before": before, "source_tree_sha256_after": after, "evidence": evidence}
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return result

    def time_ran_out() -> Dict[str, Any]:
        return finish("no aplicable", reason=f"Se agotó el tiempo de {_hours_text(time_box_hours)} de trabajo del intento "
                                             "de empaquetar el Baseline.")

    if work_dir.exists():
        _remove_tree(work_dir)
    shutil.copytree(source, work_dir)

    probe = ["serverless", "--version"]
    code, output, _ = _run(probe, work_dir, remaining())
    record(probe, code, output)
    if code == 127:
        return finish("no aplicable", reason="El CLI de Serverless no está instalado en el PATH (serverless --version no se "
                                             "encontró); el agente no lo instala.")
    if remaining() <= 0:
        return time_ran_out()

    command = ["serverless", "package"]
    code, output, timed_out = _run(command, work_dir, remaining())
    record(command, code, output)
    if timed_out or remaining() < 0:
        return time_ran_out()
    if code != 0:
        # El error es la última línea no vacía que no sea de pie; si todas lo son, se usa la última línea no vacía.
        lines = [text.strip() for text in output.splitlines() if text.strip()]
        body = [text for text in lines if not FOOTER_LINE.match(text)]
        line = (body or lines or ["(sin salida)"])[-1]
        if ACCOUNT_PATTERN.search("\n".join(body)):
            return finish("no aplicable", reason=f"El CLI de Serverless exige una cuenta o licencia: {line}")
        return finish("no aplicable", reason=f"El empaquetado falló por causas ajenas a las plantillas: {line}")
    template = work_dir / TEMPLATE_RELATIVE
    if not template.is_file():
        return finish("no aplicable", reason="El empaquetado terminó sin producir la plantilla "
                                             f"({TEMPLATE_RELATIVE} no existe en la copia de trabajo).")
    try:
        shown = template.relative_to(repo).as_posix()
    except ValueError:  # carpeta de trabajo fuera del repositorio
        shown = template.as_posix()
    return finish("empaquetado", template=shown)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Empaqueta el Baseline (serverless package) en una copia de trabajo y registra el resultado.")
    parser.add_argument("--time-box-hours", type=float, default=DEFAULT_TIME_BOX_HOURS,
                        help=f"tiempo máximo del intento en horas (por defecto {DEFAULT_TIME_BOX_HOURS})")
    options = parser.parse_args(argv)
    if options.time_box_hours <= 0:
        parser.error("--time-box-hours debe ser positivo")
    try:
        result = package(REPO, time_box_hours=options.time_box_hours)
    except (ValueError, FileNotFoundError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"{result['status']}: {OUTPUT_RELATIVE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
