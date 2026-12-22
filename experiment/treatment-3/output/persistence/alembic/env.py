"""Entorno de Alembic generado por el Skill 02 (migrador de persistencia).

Lee la URL de la base de datos de la variable de entorno DATABASE_URL, solo cuando Alembic se conecta;
la URL no se escribe en ningún archivo. En modo `--sql` no se conecta ni lee DATABASE_URL: imprime el
SQL para PostgreSQL.

La revisión inicial (`versions/0001_initial.py`) es estática y no depende de los modelos, por eso
`target_metadata` es None. Para que `alembic revision --autogenerate` compare cambios futuros, asigna
aquí la metadata de los modelos adaptados (`Base.metadata` del paquete `models` de `db-layer/`).
"""
import os
from logging.config import fileConfig

from alembic import context
from alembic.util import CommandError
from sqlalchemy import create_engine, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = None

#: Dialecto del modo `--sql`: solo elige el SQL de PostgreSQL, no abre ninguna conexión.
OFFLINE_URL = "postgresql://"


def run_migrations_offline() -> None:
    """Modo `--sql`: emite el SQL sin conectarse y sin leer DATABASE_URL."""
    context.configure(
        url=OFFLINE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Modo en línea: se conecta a la base que indica DATABASE_URL y aplica las revisiones."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise CommandError(
            "DATABASE_URL no está definida. Define la variable de entorno con la URL de la base de "
            "datos (postgresql://usuario:clave@host:5432/base) desde un equipo con acceso a la VPC.")
    engine = create_engine(url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
