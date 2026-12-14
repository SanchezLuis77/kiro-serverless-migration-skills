"""
manifest_schema.py: el esquema JSON del Manifiesto y cómo aplicarlo en las pruebas (C01.1, R1.2).

El esquema vive en `skills/skill-01-analyzer/templates/migration-manifest.schema.json`. Mientras el
archivo no exista, `load_schema()` falla con un mensaje que lo nombra, de modo que toda prueba que
dependa del esquema falla por esa causa y no por un error de importación.
"""
import json
from pathlib import Path
from typing import List

from jsonschema import validators

REPO = Path(__file__).resolve().parents[2]
SCHEMA_RELATIVE_PATH = "skills/skill-01-analyzer/templates/migration-manifest.schema.json"
SCHEMA_PATH = REPO / SCHEMA_RELATIVE_PATH


def load_schema() -> dict:
    """Esquema del Manifiesto; falla con `AssertionError` si el archivo no existe."""
    assert SCHEMA_PATH.is_file(), (
        f"Falta el esquema JSON del Manifiesto: {SCHEMA_RELATIVE_PATH} (C01.1, R1.2). "
        "Ruta esperada: templates/migration-manifest.schema.json dentro de skill-01-analyzer.")
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8-sig"))


def validator_class():
    """Clase de validador que corresponde al `$schema` declarado (por defecto, la más reciente)."""
    return validators.validator_for(load_schema())


def validation_errors(instance) -> List[str]:
    """Incumplimientos de `instance` frente al esquema, uno por línea (`ruta: mensaje`); [] si valida."""
    schema = load_schema()
    validator = validators.validator_for(schema)(schema)
    errors = sorted(validator.iter_errors(instance), key=lambda e: [str(part) for part in e.absolute_path])
    return [f"{'/'.join(str(part) for part in e.absolute_path) or '<raíz>'}: {e.message[:200]}" for e in errors]


def assert_valid(instance, what: str = "el manifiesto") -> None:
    """Falla con los primeros incumplimientos si `instance` no valida contra el esquema."""
    errors = validation_errors(instance)
    assert not errors, f"{what} no valida contra {SCHEMA_RELATIVE_PATH}:\n  " + "\n  ".join(errors[:8])
