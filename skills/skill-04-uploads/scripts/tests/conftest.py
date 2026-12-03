"""Fixtures compartidos por las pruebas del Skill 04 (Migrador de uploads)."""
import json
import sys
import types
from pathlib import Path

import pytest

from s04_support import BUCKET, MANIFEST, SCRIPTS_DIR, run_generator

sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture(scope="session")
def manifest_path() -> Path:
    assert MANIFEST.exists(), "Falta monolith/migration-manifest.json (ejecuta el Skill 01)"
    return MANIFEST


@pytest.fixture(scope="session")
def manifest(manifest_path) -> dict:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def generated(tmp_path_factory, manifest_path) -> Path:
    """Salida del Skill 04 con los valores por defecto (bucket fijo para que sea reproducible)."""
    out = tmp_path_factory.mktemp("s04-default") / "uploads"
    proc = run_generator(manifest_path, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return out


@pytest.fixture
def presigner(generated, monkeypatch):
    """
    Carga el handler generado (presigned-function/lambda_function.py) con boto3 REAL y sin red:
    la firma de las URLs es auténtica, así que las pruebas validan lo que S3 recibiría.
    """
    pytest.importorskip("boto3")
    from _test_support.lambda_loader import load_module, offline_aws_env

    offline_aws_env(monkeypatch)
    env = {
        "BUCKET_NAME": BUCKET,
        "MAX_FILE_SIZE_MB": "16",
        "ALLOWED_EXTENSIONS": "pdf,png,jpg,jpeg,docx,xlsx",
        "URL_EXPIRATION_SECONDS": "300",
    }
    module = load_module(
        generated / "presigned-function" / "lambda_function.py",
        "presigner_under_test", env=env, monkeypatch=monkeypatch,
    )

    handle = types.SimpleNamespace(module=module, env=env)

    def reload_with(**overrides):
        """Vuelve a importar el handler con otras variables de entorno (se leen al importar)."""
        handle.module = load_module(
            generated / "presigned-function" / "lambda_function.py",
            "presigner_under_test", env={**env, **overrides}, monkeypatch=monkeypatch,
        )
        return handle.module

    handle.reload_with = reload_with
    return handle
