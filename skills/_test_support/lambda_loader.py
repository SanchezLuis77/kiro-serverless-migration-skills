"""
lambda_loader.py: carga y ejecuta el código Lambda que generan los Skills, dentro de las
pruebas, sin AWS.

El módulo generado se importa desde su archivo real (el que se desplegaría), con las
variables de entorno que la plantilla CloudFormation le asigna. Los servicios de AWS se
sustituyen por dobles de prueba o se usa boto3 real sin red, según el caso.
"""
import importlib.util
import sys
import types
from pathlib import Path
from typing import Any, Dict, Optional


def load_module(path: Path, name: str, env: Dict[str, str], monkeypatch,
                fake_modules: Optional[Dict[str, Any]] = None) -> types.ModuleType:
    """
    Importa `path` como módulo `name`.

    - `env` se aplica con monkeypatch (se revierte al terminar la prueba).
    - `fake_modules` reemplaza entradas de sys.modules (por ejemplo, `boto3`).
    """
    # Importar el módulo generado no debe dejar un __pycache__ dentro de la carpeta de salida.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    for mod_name, fake in (fake_modules or {}).items():
        monkeypatch.setitem(sys.modules, mod_name, fake)
    monkeypatch.delitem(sys.modules, name, raising=False)

    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def offline_aws_env(monkeypatch) -> None:
    """Credenciales y región de mentira, y sin leer ~/.aws, para usar boto3 real sin red."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIDEXAMPLEEXAMPLE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "exampleexampleexampleexampleexample00")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(Path("nonexistent-credentials")))
    monkeypatch.setenv("AWS_CONFIG_FILE", str(Path("nonexistent-config")))
    monkeypatch.delenv("AWS_PROFILE", raising=False)
