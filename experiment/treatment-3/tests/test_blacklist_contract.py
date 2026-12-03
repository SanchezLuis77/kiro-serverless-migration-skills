"""
Contrato de la lista negra entre el código base (logout) y el authorizer del Skill 03.

El baseline (Kiro sin Skills) deja la revocación como STUB: escribe {'jti', 'expira_en'} en una tabla
que "NO se crea automáticamente". El Skill 03 crea la tabla con clave `token_jti` y TTL `expires_at`.
Si la aplicación escribe con otros nombres, DynamoDB rechaza el item y revocar_token() devuelve False
silenciosamente: el logout "funciona" y el authorizer nunca ve el token revocado.

Estas pruebas ejecutan el código REAL del baseline contra una tabla DynamoDB simulada que valida el
esquema como lo hace DynamoDB, para dejar el desajuste demostrado y no solo afirmado.
"""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

from _test_support import cfn

HERE = Path(__file__).resolve().parent.parent
BASELINE_AUTH_UTILS = HERE / "monolith" / "serverless_taller" / "shared" / "auth_utils.py"
AUTHORIZER_TEMPLATE = HERE / "deploy" / "template-authorizer-cf.yaml"

pytest.importorskip("jwt")


class StrictTable:
    """DynamoDB simulado: exige la clave de partición del esquema en cada put/get."""

    def __init__(self, key_name, ttl_name):
        self.key_name, self.ttl_name = key_name, ttl_name
        self.items = {}

    def put_item(self, Item):
        if self.key_name not in Item:
            raise RuntimeError(f"ValidationException: Missing the key {self.key_name} in the item")
        self.items[Item[self.key_name]] = dict(Item)

    def get_item(self, Key):
        if set(Key) != {self.key_name}:
            raise RuntimeError("ValidationException: The provided key element does not match the schema")
        return {"Item": self.items[Key[self.key_name]]} if Key[self.key_name] in self.items else {}


def _schema():
    template = cfn.load_template(AUTHORIZER_TEMPLATE)
    table = next(iter(cfn.resources_of_type(template, "AWS::DynamoDB::Table").values()))["Properties"]
    return table["KeySchema"][0]["AttributeName"], table["TimeToLiveSpecification"]["AttributeName"]


@pytest.fixture
def baseline(monkeypatch):
    key, ttl = _schema()
    table = StrictTable(key, ttl)
    fake_boto3 = types.SimpleNamespace(
        resource=lambda *a, **k: types.SimpleNamespace(Table=lambda name: table))
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setenv("JWT_SECRET_KEY", "k" * 40)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.syspath_prepend(str(BASELINE_AUTH_UTILS.parent.parent))
    spec = importlib.util.spec_from_file_location("baseline_auth_utils", BASELINE_AUTH_UTILS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return types.SimpleNamespace(module=module, table=table)


def test_the_authorizer_table_schema_is_what_the_skill_documents():
    assert _schema() == ("token_jti", "expires_at")


def test_unmodified_baseline_logout_does_not_revoke_anything_in_the_skill_table(baseline):
    """
    Demuestra el desajuste: revocar_token() escribe 'jti'/'expira_en'. Con la tabla del Skill
    (`token_jti`/`expires_at`) el put se rechaza, la función devuelve False y la tabla queda vacía.
    """
    ok = baseline.module.revocar_token("jti-123", 9999999999)
    assert ok is False
    assert baseline.table.items == {}


def test_unmodified_baseline_reads_with_the_wrong_key_so_nothing_is_ever_found(baseline):
    baseline.table.items["jti-123"] = {"token_jti": "jti-123", "expires_at": 9999999999}
    # token_esta_revocado usa Key={'jti': ...}: la consulta se rechaza y el baseline falla abierto
    assert baseline.module.token_esta_revocado("jti-123") is False


@pytest.mark.xfail(strict=True, reason=(
    "El código base de Kiro sin Skills no cumple el contrato de la tabla que genera el Skill 03 "
    "(token_jti / expires_at). Adaptar auth_utils.revocar_token() es esfuerzo residual del desarrollador, "
    "que la guía del Skill 03 documenta; en este experimento NO se aplicó."))
def test_baseline_logout_revokes_in_the_skill_table(baseline):
    assert baseline.module.revocar_token("jti-123", 9999999999) is True
    assert "jti-123" in baseline.table.items
