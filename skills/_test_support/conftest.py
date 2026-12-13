"""Fixture compartido por las pruebas transversales de `skills/_test_support/`.

`standard_run(entry)` ejecuta cada Skill registrado una sola vez por sesión, con sus argumentos
estándar (ver `skill_registry.py`), y entrega el mismo `SkillRun` a todas las pruebas que lo
necesitan (salida declarada, política de salida, plantillas de referencia). Las pruebas que
necesitan otra ejecución (determinismo, red bloqueada) llaman a `run_skill` por su cuenta.
"""
from typing import Dict

import pytest

from _test_support.skill_registry import SkillEntry, SkillRun, run_skill


@pytest.fixture(scope="session")
def standard_run(tmp_path_factory):
    """Función `standard_run(entry) -> SkillRun`, con una ejecución por Skill y por sesión."""
    runs: Dict[str, SkillRun] = {}

    def get(entry: SkillEntry) -> SkillRun:
        if entry.folder not in runs:
            runs[entry.folder] = run_skill(entry, tmp_path_factory.mktemp(entry.folder))
        return runs[entry.folder].require_success()

    return get
