"""
postgres.py: PostgreSQL_Prueba, la base real contra la que las pruebas ejercitan la capa de
persistencia (C02.6, D-10; R6.6, R6.7, R7.6 a R7.9, R20.19).

Cómo se obtiene la base:
  1. Si existe `POSTGRES_TEST_URL` (servicio PostgreSQL de la integración continua), se usa
     esa base.
  2. Si no, se crea un contenedor Docker desechable con `POSTGRES_IMAGE` (CLI de Docker por
     `subprocess`, sin dependencias nuevas), con contraseña generada y puerto aleatorio, y se
     elimina siempre al terminar, aunque las pruebas fallen.

Antes de crear el contenedor se ejecuta `docker ps` para distinguir tres estados: CLI de
Docker ausente, CLI presente con el motor sin iniciar (el caso del equipo del usuario el
2026-12-03 y el 2026-12-11) y motor en ejecución. En los dos primeros las pruebas marcadas
`postgres` se omiten con un motivo que nombra la causa y la acción; con `CI_REQUIRE_POSTGRES=1`
la falta de PostgreSQL es un fallo y no una omisión.

Los fixtures se registran con `pytest_plugins` en el `conftest.py` de la raíz.
"""
import contextlib
import functools
import os
import secrets
import shutil
import subprocess
import time
import uuid
import warnings
from dataclasses import dataclass
from typing import Iterator, Optional
from urllib.parse import urlsplit, urlunsplit

import pytest

# Única definición de la imagen. Misma versión mayor que `EngineVersion: '15.4'` de la
# plantilla de Aurora (R7.8, R7.10); el servicio de CI declara esta misma imagen.
POSTGRES_IMAGE = "postgres:15.4"

URL_ENV = "POSTGRES_TEST_URL"
REQUIRE_ENV = "CI_REQUIRE_POSTGRES"
CONTAINER_LABEL = "kiro-migration-skills-test=postgres"

DOCKER_CLI_ABSENT = "cli_ausente"
DOCKER_ENGINE_DOWN = "motor_sin_iniciar"
DOCKER_ENGINE_RUNNING = "motor_en_ejecucion"

_MAX_DB_NAME = 63  # PostgreSQL trunca en silencio los identificadores más largos


@dataclass(frozen=True)
class DockerStatus:
    state: str          # una de las tres constantes DOCKER_*
    detail: str = ""    # primera línea del error de `docker ps`, si lo hubo


class PostgresStartError(RuntimeError):
    """No se pudo crear o alcanzar PostgreSQL_Prueba aunque el motor de Docker responde."""


# ---------------------------------------------------------------------------------------
# Precondición de Docker y política de omisión
# ---------------------------------------------------------------------------------------

def docker_status(timeout: float = 30.0) -> DockerStatus:
    """Ejecuta `docker ps` y clasifica el entorno en uno de los tres estados."""
    docker = shutil.which("docker")
    if docker is None:
        return DockerStatus(DOCKER_CLI_ABSENT)
    try:
        proc = subprocess.run([docker, "ps"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return DockerStatus(DOCKER_ENGINE_DOWN, f"`docker ps` no respondió en {timeout:.0f} s")
    except OSError as exc:
        return DockerStatus(DOCKER_CLI_ABSENT, f"no se pudo ejecutar {docker}: {exc}")
    if proc.returncode == 0:
        return DockerStatus(DOCKER_ENGINE_RUNNING)
    lines = (proc.stderr or proc.stdout or "").strip().splitlines()
    return DockerStatus(DOCKER_ENGINE_DOWN, lines[0] if lines else f"código {proc.returncode}")


def unavailable_reason(status: DockerStatus) -> Optional[str]:
    """Motivo de omisión para un estado de Docker (causa y acción), o None si está listo."""
    if status.state == DOCKER_CLI_ABSENT:
        reason = ("CLI de Docker no instalado: instalar Docker Desktop y comprobar `docker ps`, "
                  f"o definir {URL_ENV} con un PostgreSQL {POSTGRES_IMAGE}")
    elif status.state == DOCKER_ENGINE_DOWN:
        reason = ("CLI de Docker instalado pero el motor no está iniciado: iniciar Docker "
                  "Desktop y comprobar `docker ps`")
    else:
        return None
    return f"{reason} ({status.detail})" if status.detail else reason


def postgres_unavailable_reason() -> Optional[str]:
    """None si hay PostgreSQL_Prueba (URL de CI o motor de Docker); si no, el motivo."""
    if os.environ.get(URL_ENV):
        return None
    return unavailable_reason(docker_status())


@functools.lru_cache(maxsize=1)
def session_unavailable_reason() -> Optional[str]:
    """`postgres_unavailable_reason()` calculado una sola vez por sesión de pruebas."""
    return postgres_unavailable_reason()


def enforce_postgres_policy(reason: Optional[str]) -> None:
    """Sin PostgreSQL omite la prueba con `reason`; con CI_REQUIRE_POSTGRES=1 la hace fallar."""
    if reason is None:
        return
    if os.environ.get(REQUIRE_ENV) == "1":
        pytest.fail(f"PostgreSQL_Prueba no disponible y {REQUIRE_ENV}=1: {reason}",
                    pytrace=False)
    pytest.skip(reason)


def require_postgres() -> None:
    """Aplica la política de omisión de R7.9 con el estado de la sesión."""
    enforce_postgres_policy(session_unavailable_reason())


# ---------------------------------------------------------------------------------------
# Contenedor desechable
# ---------------------------------------------------------------------------------------

def _docker(*args: str, timeout: float = 60.0) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def _dsn(url: str) -> str:
    """URL de SQLAlchemy (`postgresql+psycopg2://`) a la que acepta `psycopg2.connect`."""
    scheme, _, rest = url.partition("://")
    return f"{scheme.split('+')[0]}://{rest}"


def _connect(url: str):
    import psycopg2  # solo en requirements-dev.txt (D-17)
    return psycopg2.connect(_dsn(url), connect_timeout=5)


def _wait_for_connection(url: str, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            _connect(url).close()
            return
        except Exception as exc:  # psycopg2.OperationalError mientras el servidor arranca
            if time.monotonic() >= deadline:
                raise PostgresStartError(f"no se pudo conectar a PostgreSQL_Prueba: {exc}") from exc
            time.sleep(0.5)


@contextlib.contextmanager
def postgres_container(timeout: float = 90.0) -> Iterator[str]:
    """
    Crea un contenedor `POSTGRES_IMAGE`, espera a que acepte conexiones y devuelve la URL de
    administración (base `postgres`). Siempre elimina el contenedor y sus volúmenes anónimos.
    """
    name = f"kiro-pg-test-{uuid.uuid4().hex[:10]}"
    password = secrets.token_urlsafe(18)
    try:
        # `docker run` descarga la imagen si falta; el tiempo máximo cubre esa descarga.
        run = _docker("run", "-d", "--name", name, "--label", CONTAINER_LABEL,
                      "-e", f"POSTGRES_PASSWORD={password}", "-p", "127.0.0.1::5432",
                      POSTGRES_IMAGE, timeout=900)
        if run.returncode != 0:
            raise PostgresStartError(
                f"`docker run {POSTGRES_IMAGE}` falló (código {run.returncode}): "
                f"{(run.stderr or run.stdout).strip()}")

        # `-h 127.0.0.1` evita dar por listo el servidor temporal de inicialización de la imagen,
        # que solo escucha en el socket Unix y se reinicia antes de abrir el puerto TCP.
        deadline = time.monotonic() + timeout
        while _docker("exec", name, "pg_isready", "-h", "127.0.0.1", "-p", "5432",
                      "-U", "postgres").returncode != 0:
            if time.monotonic() >= deadline:
                logs = _docker("logs", "--tail", "20", name)
                raise PostgresStartError(
                    f"pg_isready no respondió en {timeout:.0f} s. Últimas líneas del "
                    f"contenedor:\n{(logs.stdout + logs.stderr).strip()}")
            time.sleep(1)

        port = _docker("port", name, "5432/tcp")
        if port.returncode != 0 or not port.stdout.strip():
            raise PostgresStartError(f"`docker port` falló: {port.stderr.strip()}")
        host_port = port.stdout.strip().splitlines()[0].rsplit(":", 1)[1]
        url = f"postgresql://postgres:{password}@127.0.0.1:{host_port}/postgres"
        _wait_for_connection(url, timeout=30)
        yield url
    finally:
        # `-v` borra el volumen anónimo que declara la imagen; sin él quedaría huérfano.
        removal = _docker("rm", "-f", "-v", name, timeout=120)
        if removal.returncode != 0 and "No such container" not in removal.stderr:
            warnings.warn(f"no se pudo eliminar el contenedor {name}; eliminarlo con "
                          f"`docker rm -f -v {name}`: {removal.stderr.strip()}", RuntimeWarning)


# ---------------------------------------------------------------------------------------
# Servidor y bases por caso
# ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class PostgresServer:
    """Servidor PostgreSQL_Prueba. `admin_url` apunta a una base con permiso CREATEDB."""
    admin_url: str
    origin: str

    def url_for(self, database: str) -> str:
        return urlunsplit(urlsplit(self.admin_url)._replace(path=f"/{database}"))

    def _execute_admin(self, statement) -> None:
        conn = _connect(self.admin_url)
        try:
            conn.autocommit = True  # CREATE/DROP DATABASE no corren dentro de una transacción
            with conn.cursor() as cur:
                cur.execute(statement)
        finally:
            conn.close()

    def create_database(self, name: str, template: Optional[str] = None) -> str:
        """
        Crea la base `name` (opcionalmente copiando la base `template`, que no debe tener otras
        conexiones abiertas) y devuelve su URL. Los nombres se citan como identificadores.
        """
        from psycopg2 import sql
        if not name or len(name) > _MAX_DB_NAME:
            raise ValueError(f"nombre de base inválido (1 a {_MAX_DB_NAME} caracteres): {name!r}")
        statement = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
        if template is not None:
            statement += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
        self._execute_admin(statement)
        return self.url_for(name)

    def drop_database(self, name: str) -> None:
        """Elimina la base `name` aunque tenga conexiones abiertas; no falla si no existe."""
        from psycopg2 import sql
        self._execute_admin(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="session")
def postgres_server() -> Iterator[PostgresServer]:
    """PostgreSQL_Prueba de la sesión: la base de CI (`POSTGRES_TEST_URL`) o un contenedor."""
    require_postgres()
    url = os.environ.get(URL_ENV)
    try:
        if url:
            try:
                _wait_for_connection(url, timeout=30)
            except PostgresStartError as exc:
                enforce_postgres_policy(
                    f"{URL_ENV} definida pero no responde ({exc}): iniciar el servicio "
                    "PostgreSQL de la integración continua o quitar la variable")
            yield PostgresServer(url, URL_ENV)
        else:
            with postgres_container() as admin_url:
                yield PostgresServer(admin_url, f"contenedor {POSTGRES_IMAGE}")
    except PostgresStartError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture
def pg_database(postgres_server: PostgresServer) -> Iterator[str]:
    """Una base nueva y vacía por caso (D-19); se elimina al terminar. Devuelve su URL."""
    name = f"t_{uuid.uuid4().hex[:16]}"
    url = postgres_server.create_database(name)
    try:
        yield url
    finally:
        postgres_server.drop_database(name)
