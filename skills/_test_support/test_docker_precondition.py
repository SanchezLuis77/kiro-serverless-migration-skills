"""
Precondición de Docker de PostgreSQL_Prueba (R7.8, R7.9, R20.19; C02.6, D-10).

Las pruebas simulan el CLI de Docker con un `docker` falso al frente del PATH, de modo que no
necesitan Docker real: CLI ausente, motor caído (`docker ps` falla con el mensaje de
`dockerDesktopLinuxEngine`) y motor listo. Una última prueba marcada `postgres` es de humo:
usa el fixture real y se omite con su motivo cuando no hay motor.
"""
import contextlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from _test_support import postgres as pg

REPO = Path(__file__).resolve().parents[2]

ENGINE_DOWN_MESSAGE = ("failed to connect to the docker API at npipe:////./pipe/"
                       "dockerDesktopLinuxEngine; check if the path is correct and if the "
                       "daemon is running")


def _install_fake_docker(directory: Path, exit_code: int, message: str = "") -> None:
    """Escribe un `docker` que imprime `message` por stderr y termina con `exit_code`."""
    if os.name == "nt":
        body = "@echo off\r\n" + (f"echo {message} 1>&2\r\n" if message else "")
        (directory / "docker.cmd").write_bytes((body + f"exit /b {exit_code}\r\n").encode())
    else:
        script = directory / "docker"
        script.write_text("#!/bin/sh\n" + (f"echo '{message}' >&2\n" if message else "")
                          + f"exit {exit_code}\n")
        script.chmod(0o755)


def _scenario_path(tmp_path: Path, scenario: str) -> str:
    """PATH que contiene solo la carpeta temporal, con el docker falso de `scenario`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    if scenario == "down":
        _install_fake_docker(bin_dir, 1, ENGINE_DOWN_MESSAGE)
    elif scenario == "ready":
        _install_fake_docker(bin_dir, 0)
    return str(bin_dir)


@pytest.fixture
def docker_env(monkeypatch, tmp_path):
    """Devuelve una función que fija el PATH de un escenario y limpia las variables de CI."""
    monkeypatch.delenv(pg.URL_ENV, raising=False)
    monkeypatch.delenv(pg.REQUIRE_ENV, raising=False)

    def use(scenario: str) -> None:
        monkeypatch.setenv("PATH", _scenario_path(tmp_path, scenario))
    return use


def test_image_is_pinned_to_an_exact_version():
    assert re.fullmatch(r"postgres:\d+\.\d+", pg.POSTGRES_IMAGE), pg.POSTGRES_IMAGE


def test_cli_absent_names_cause_and_action(docker_env):
    docker_env("absent")
    status = pg.docker_status()
    assert status.state == pg.DOCKER_CLI_ABSENT
    reason = pg.postgres_unavailable_reason()
    assert "CLI de Docker no instalado" in reason
    assert "instalar Docker Desktop" in reason and "docker ps" in reason


def test_engine_down_names_cause_and_action(docker_env):
    docker_env("down")
    status = pg.docker_status()
    assert status.state == pg.DOCKER_ENGINE_DOWN
    assert "dockerDesktopLinuxEngine" in status.detail
    reason = pg.postgres_unavailable_reason()
    assert "CLI de Docker instalado pero el motor no está iniciado" in reason
    assert "iniciar Docker Desktop" in reason and "docker ps" in reason
    assert "dockerDesktopLinuxEngine" in reason


def test_engine_ready_has_no_reason(docker_env):
    docker_env("ready")
    assert pg.docker_status().state == pg.DOCKER_ENGINE_RUNNING
    assert pg.postgres_unavailable_reason() is None


def test_ci_service_url_does_not_need_docker(docker_env, monkeypatch):
    docker_env("absent")
    monkeypatch.setenv(pg.URL_ENV, "postgresql://postgres:x@127.0.0.1:5432/postgres")
    assert pg.postgres_unavailable_reason() is None


@pytest.mark.parametrize("scenario", ["absent", "down"])
def test_missing_postgres_skips_with_the_reason(docker_env, scenario):
    docker_env(scenario)
    reason = pg.postgres_unavailable_reason()
    with pytest.raises(pytest.skip.Exception) as skipped:
        pg.enforce_postgres_policy(reason)
    assert skipped.value.msg == reason


@pytest.mark.parametrize("scenario", ["absent", "down"])
def test_ci_require_postgres_turns_the_skip_into_a_failure(docker_env, monkeypatch, scenario):
    docker_env(scenario)
    monkeypatch.setenv(pg.REQUIRE_ENV, "1")
    reason = pg.postgres_unavailable_reason()
    with pytest.raises(pytest.fail.Exception) as failed:
        pg.enforce_postgres_policy(reason)
    assert reason in failed.value.msg and pg.REQUIRE_ENV in failed.value.msg


def test_ci_require_postgres_does_not_fail_when_postgres_is_available():
    pg.enforce_postgres_policy(None)  # no omite ni falla


def _run_inner_pytest(tmp_path: Path, require: bool):
    """Ejecuta una prueba `postgres` en otra sesión de pytest con el `conftest.py` de la raíz."""
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "test_inner.py").write_text(
        "import pytest\n\n\n@pytest.mark.postgres\ndef test_needs_postgres():\n"
        "    raise AssertionError('no debe ejecutarse sin PostgreSQL')\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in (pg.URL_ENV, pg.REQUIRE_ENV)}
    env.update(PATH=_scenario_path(tmp_path, "absent"), PYTHONIOENCODING="utf-8",
               PYTHONPATH=str(REPO / "skills"))
    if require:
        env[pg.REQUIRE_ENV] = "1"
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-c", str(REPO / "pytest.ini"), "--rootdir", str(REPO),
         "-p", "conftest", str(inner / "test_inner.py")],
        cwd=str(REPO), env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)


def test_marked_tests_are_skipped_and_counted_in_the_summary(tmp_path):
    run = _run_inner_pytest(tmp_path, require=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "1 skipped" in run.stdout
    assert "pruebas `postgres`: 0 aprobadas, 1 omitidas, 0 con fallo o error" in run.stdout
    assert "1 omitidas: CLI de Docker no instalado" in run.stdout


def test_marked_tests_fail_with_ci_require_postgres(tmp_path):
    run = _run_inner_pytest(tmp_path, require=True)
    assert run.returncode != 0, run.stdout + run.stderr
    assert "skipped" not in run.stdout.splitlines()[-1]
    assert "CI_REQUIRE_POSTGRES=1: CLI de Docker no instalado" in run.stdout
    assert "pruebas `postgres`: 0 aprobadas, 0 omitidas, 1 con fallo o error" in run.stdout


@pytest.mark.postgres
def test_fixture_smoke_creates_an_isolated_database(pg_database):
    """Humo contra PostgreSQL real: se omite con motivo explícito si no hay motor."""
    import psycopg2
    with contextlib.closing(psycopg2.connect(pg_database)) as conn, conn.cursor() as cur:
        cur.execute("SHOW server_version_num")
        major = int(cur.fetchone()[0]) // 10000
        cur.execute("SELECT current_database()")
        database = cur.fetchone()[0]
    assert major == int(pg.POSTGRES_IMAGE.split(":")[1].split(".")[0])
    assert database.startswith("t_")


# ---------------------------------------------------------------------------------------
# `experiment/REPRODUCIR.md` documenta la misma precondición (R20.19, R27.2)
# ---------------------------------------------------------------------------------------

REPRODUCIR = REPO / "experiment" / "REPRODUCIR.md"


def _reproducir_text() -> str:
    """Texto de REPRODUCIR.md con los espacios y saltos de línea reducidos a un espacio."""
    assert REPRODUCIR.is_file(), f"falta {REPRODUCIR.relative_to(REPO)} (R20.19, R27.2)"
    return " ".join(REPRODUCIR.read_text(encoding="utf-8").split())


def test_reproducir_md_states_the_docker_desktop_precondition():
    text = _reproducir_text()
    assert "iniciar Docker Desktop y comprobar `docker ps` sin error" in text
    assert "R20.19" in text and "MET-1" in text


def test_reproducir_md_gives_the_same_action_as_the_skip_reason():
    """La acción que ve quien omite las pruebas `postgres` es la que dice el documento."""
    reason = pg.unavailable_reason(pg.DockerStatus(pg.DOCKER_ENGINE_DOWN))
    action = "iniciar Docker Desktop y comprobar `docker ps`"
    assert action in reason, reason
    assert action in _reproducir_text()
