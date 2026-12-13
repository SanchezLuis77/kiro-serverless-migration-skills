"""
Los Skills generan archivos: no abren conexiones de red ni invocan la CLI de AWS (R29.4, ALC-X;
Property 15).

**Property 15: La generación nunca produce efectos secundarios.** Cada Skill registrado se ejecuta
con sus argumentos estándar a través de un lanzador que:
  - sustituye `socket.socket` (y `create_connection`, `getaddrinfo` y las funciones `gethostbyname`)
    por una función que falla y anota el intento en un registro, de modo que un `try/except` del
    Skill que se traga el error tampoco pasa desapercibido;
y con un ejecutable `aws` falso al principio del `PATH` que anota cada llamada y termina con error.
La prueba exige que el Skill termine bien, sin intentos de conexión y sin llamadas a `aws`.

El ejecutable falso es `aws.cmd` en Windows (lo encuentran `shutil.which` y las ejecuciones con
shell) y `aws` en el resto de sistemas.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

import pytest

from _test_support.skill_registry import child_env, gated_params, run_skill

NETWORK_LOG_VARIABLE = "NETWORK_BLOCK_LOG"
AWS_LOG_VARIABLE = "AWS_FAKE_LOG"

#: Lanzador: bloquea la red y ejecuta el script como `__main__`, con su carpeta en `sys.path`.
LAUNCHER = '''\
import http.client  # noqa: F401  se importan antes de bloquear: definen subclases de socket.socket
import os
import runpy
import socket
import ssl  # noqa: F401
import sys
import urllib.request  # noqa: F401
from pathlib import Path


def _blocked(*args, **kwargs):
    with open(os.environ["%(network_log)s"], "a", encoding="utf-8") as log:
        log.write("intento de conexion de red\\n")
    raise OSError("red bloqueada por la prueba (R29.4): la generacion no debe abrir conexiones")


socket.socket = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.gethostbyname = _blocked
socket.gethostbyname_ex = _blocked

script = Path(sys.argv[1]).resolve()
sys.argv = [str(script)] + sys.argv[2:]
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name="__main__")
''' % {"network_log": NETWORK_LOG_VARIABLE}

_WINDOWS_AWS = ("@echo off\r\n"
                "echo aws %* >> \"%{log}%\"\r\n"
                "echo aws simulado: la generacion no debe invocar la CLI de AWS 1>&2\r\n"
                "exit /b 1\r\n").format(log=AWS_LOG_VARIABLE)

_POSIX_AWS = ("#!/bin/sh\n"
              "echo \"aws $@\" >> \"${log}\"\n"
              "echo 'aws simulado: la generacion no debe invocar la CLI de AWS' >&2\n"
              "exit 1\n").replace("${log}", "$" + AWS_LOG_VARIABLE)


def write_launcher(path: Path) -> Path:
    path.write_text(LAUNCHER, encoding="utf-8")
    return path


def install_fake_aws(bin_dir: Path) -> Path:
    """Crea el ejecutable `aws` falso en `bin_dir` y devuelve la carpeta."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        (bin_dir / "aws.cmd").write_bytes(_WINDOWS_AWS.encode("ascii"))
    else:
        fake = bin_dir / "aws"
        fake.write_text(_POSIX_AWS, encoding="utf-8")
        fake.chmod(0o755)
    return bin_dir


def blocked_environment(tmp_path: Path) -> Dict[str, str]:
    """Variables que ponen el `aws` falso primero en el `PATH` y fijan los dos registros de intentos."""
    bin_dir = install_fake_aws(tmp_path / "bin")
    return {
        "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
        AWS_LOG_VARIABLE: str(tmp_path / "aws-calls.log"),
        NETWORK_LOG_VARIABLE: str(tmp_path / "network-attempts.log"),
    }


def logged_lines(path: str) -> List[str]:
    log = Path(path)
    return [line.strip() for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.strip()] if log.exists() else []


@pytest.mark.parametrize("entry", gated_params())
def test_generation_opens_no_connection_and_never_calls_the_aws_cli(entry, tmp_path):
    """**Validates: Requirements 29.4** (Property 15)"""
    if entry is None:
        return
    env = blocked_environment(tmp_path)
    launcher = write_launcher(tmp_path / "blocked_network_launcher.py")

    run = run_skill(entry, tmp_path / "work", launcher=launcher, env=env)

    assert logged_lines(env[NETWORK_LOG_VARIABLE]) == [], (
        f"{entry.folder} intentó abrir una conexión de red durante la generación\n{run.output_tail()}")
    assert logged_lines(env[AWS_LOG_VARIABLE]) == [], (
        f"{entry.folder} invocó la CLI de AWS durante la generación: {logged_lines(env[AWS_LOG_VARIABLE])}")
    run.require_success()


# ---------------------------------------------------------------------------
# El lanzador y el `aws` falso, con scripts mínimos (sin ningún Skill)
# ---------------------------------------------------------------------------

def _through_launcher(tmp_path: Path, body: str, *args: str):
    script = tmp_path / "probe.py"
    script.write_text(body, encoding="utf-8")
    env = blocked_environment(tmp_path)
    launcher = write_launcher(tmp_path / "launcher.py")
    proc = subprocess.run([sys.executable, str(launcher), str(script), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=child_env(env), cwd=str(tmp_path), timeout=60)
    return proc, env


def test_the_launcher_makes_a_socket_attempt_fail_and_records_it(tmp_path):
    proc, env = _through_launcher(tmp_path, "import socket\nsocket.socket(socket.AF_INET, socket.SOCK_STREAM)\n")
    assert proc.returncode != 0 and "red bloqueada" in proc.stderr
    assert logged_lines(env[NETWORK_LOG_VARIABLE]) == ["intento de conexion de red"]


def test_a_swallowed_connection_error_is_still_recorded(tmp_path):
    body = ("import socket\n"
            "try:\n    socket.create_connection(('example.com', 80), timeout=1)\n"
            "except OSError:\n    pass\n")
    proc, env = _through_launcher(tmp_path, body)
    assert proc.returncode == 0
    assert len(logged_lines(env[NETWORK_LOG_VARIABLE])) == 1


def test_the_launcher_runs_a_harmless_script_as_main_with_its_arguments_and_exit_code(tmp_path):
    body = ("import sys\n"
            "print(__name__, sys.argv[1:])\n"
            "sys.exit(3)\n")
    proc, env = _through_launcher(tmp_path, body, "--manifest", "m.json")
    assert proc.returncode == 3
    assert proc.stdout.strip() == "__main__ ['--manifest', 'm.json']"
    assert logged_lines(env[NETWORK_LOG_VARIABLE]) == []


def test_the_fake_aws_is_first_in_the_path_records_the_call_and_fails(tmp_path):
    env = blocked_environment(tmp_path)
    found = shutil.which("aws", path=env["PATH"])
    assert found is not None and Path(found).parent == tmp_path / "bin"

    proc = subprocess.run([found, "s3", "ls"], capture_output=True, text=True, env=child_env(env), timeout=60)
    assert proc.returncode == 1 and "aws simulado" in proc.stderr
    assert logged_lines(env[AWS_LOG_VARIABLE]) == ["aws s3 ls"]
