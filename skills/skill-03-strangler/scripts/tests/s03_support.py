"""Constantes y ayudantes de las pruebas del Skill 03 (nombre único para evitar choques de módulo)."""
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = SCRIPTS_DIR.parent.parent
REPO = SKILLS_DIR.parent
GENERATOR = SCRIPTS_DIR / "generate_strangler.py"
PERSISTENCE_GENERATOR = SKILLS_DIR / "skill-02-persistence" / "scripts" / "generate_persistence.py"
MANIFEST = REPO / "monolith" / "migration-manifest.json"

# Secreto de prueba: debe ser reconocible para poder buscarlo en las salidas.
SENTINEL_SECRET = "SENTINEL-jwt-secret-7f3a9c-do-not-leak"
JWT_SECRET = "unit-test-signing-secret-0123456789abcdef"
METHOD_ARN = "arn:aws:execute-api:us-east-1:123456789012:abc123/prod/GET/api/clientes"


def run_generator(manifest: Path, output: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--manifest", str(manifest), "--output", str(output), *extra],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO),
    )


class FakeBlacklistTable:
    """
    Tabla DynamoDB simulada. Como la real, rechaza una clave cuyo nombre no coincide con
    el esquema (ValidationException): así un error de nombre de clave no queda oculto.
    """

    def __init__(self, key_name: str):
        self.key_name = key_name
        self.revoked: set = set()
        self.calls: list = []
        self.error: Exception = None

    def get_item(self, Key):
        self.calls.append(dict(Key))
        if self.error is not None:
            raise self.error
        if set(Key) != {self.key_name}:
            raise RuntimeError(
                f"ValidationException: The provided key element does not match the schema "
                f"(esquema={self.key_name!r}, recibido={sorted(Key)})"
            )
        value = Key[self.key_name]
        return {"Item": {self.key_name: value}} if value in self.revoked else {}


class FakeDynamoResource:
    def __init__(self, table):
        self._table = table

    def Table(self, name):  # noqa: N802 (API de boto3)
        self.table_name = name
        return self._table
