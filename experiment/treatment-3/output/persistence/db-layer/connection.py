"""
Conexión a Aurora PostgreSQL a través de RDS Proxy (referencia generada por el Skill 02).

La función Lambda recibe la configuración por variables de entorno; la guía de despliegue y la
plantilla de parámetros SSM indican de dónde salen sus valores:

    DB_PROXY_ENDPOINT   punto de enlace del RDS Proxy
    DB_NAME             nombre de la base de datos
    DB_SECRET_ARN       ARN del secreto de Secrets Manager con `username` y `password`
    DB_PORT             opcional; 5432 por defecto

Importar este módulo no abre conexiones ni llama a AWS. La primera llamada a `get_engine()` (o a
`get_session()`) lee el secreto con boto3 y crea el engine; las siguientes lo reutilizan, de modo
que un contenedor de Lambda reutilizado conserva su pool. Las credenciales no se escriben en el
código ni en el entorno.
"""
import json
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

_engine = None
_session_factory = None


def _read_credentials(secret_arn):
    """Usuario y contraseña del secreto de Secrets Manager (se leen en tiempo de ejecución)."""
    import boto3  # se importa aquí para poder importar este módulo sin AWS

    client = boto3.client("secretsmanager")
    secret = json.loads(client.get_secret_value(SecretId=secret_arn)["SecretString"])
    return secret["username"], secret["password"]


def get_engine():
    """Devuelve el engine de SQLAlchemy y lo crea en la primera llamada."""
    global _engine
    if _engine is None:
        username, password = _read_credentials(os.environ["DB_SECRET_ARN"])
        url = URL.create(
            "postgresql+psycopg2",
            username=username,
            password=password,
            host=os.environ["DB_PROXY_ENDPOINT"],
            port=int(os.environ.get("DB_PORT", "5432")),
            database=os.environ["DB_NAME"],
        )
        # El RDS Proxy generado exige TLS; pool_pre_ping descarta las conexiones que el proxy
        # cerró por inactividad antes de entregarlas.
        _engine = create_engine(url, pool_pre_ping=True, connect_args={"sslmode": "require"})
    return _engine


def get_session():
    """Devuelve una sesión nueva ligada al engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(bind=get_engine())
    return _session_factory()
