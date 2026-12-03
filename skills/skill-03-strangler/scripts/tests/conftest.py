"""Fixtures compartidos por las pruebas del Skill 03 (Strangler Fig)."""
import json
import sys
import types
from pathlib import Path

import pytest

from s03_support import (
    JWT_SECRET, MANIFEST, PERSISTENCE_GENERATOR, SCRIPTS_DIR,
    FakeBlacklistTable, FakeDynamoResource, run_generator,
)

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
    """Salida del Skill 03 con los valores por defecto."""
    out = tmp_path_factory.mktemp("s03-default") / "strangler"
    proc = run_generator(manifest_path, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return out


@pytest.fixture(scope="session")
def vpc_template_text() -> str:
    """Plantilla VPC del Skill 02, de la que el API Gateway importa subredes y VPC."""
    sys.path.insert(0, str(PERSISTENCE_GENERATOR.parent))
    import generate_persistence as gp
    return gp.VPCTemplateGenerator.generate(gp.DEFAULT_VPC_CIDR)


@pytest.fixture
def authorizer(generated, monkeypatch):
    """Carga el authorizer generado (lambda_function.py) con PyJWT real y DynamoDB simulado."""
    pytest.importorskip("jwt")
    from _test_support.cfn import load_template, resources_of_type
    from _test_support.lambda_loader import load_module

    template = load_template(generated / "template-authorizer.yaml")
    table_spec = next(iter(resources_of_type(template, "AWS::DynamoDB::Table").values()))
    key_name = table_spec["Properties"]["KeySchema"][0]["AttributeName"]

    table = FakeBlacklistTable(key_name)
    fake_boto3 = types.SimpleNamespace(
        resource=lambda *_a, **_k: FakeDynamoResource(table),
        client=lambda *_a, **_k: None,
    )
    module = load_module(
        generated / "authorizer" / "lambda_function.py",
        "authorizer_under_test",
        env={"JWT_SECRET_KEY": JWT_SECRET, "BLACKLIST_TABLE_NAME": "taller-token-blacklist"},
        monkeypatch=monkeypatch,
        fake_modules={"boto3": fake_boto3},
    )
    return types.SimpleNamespace(module=module, table=table, key_name=key_name, template=template)
