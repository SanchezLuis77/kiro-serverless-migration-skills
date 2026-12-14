"""
test_s02_versions.py: la versión que declara el código del Skill 02 es la de `SKILL.md` (C02.4; R29.1, ETI).

`SKILL.md` declara `metadata.version`. El script y la guía que genera no pueden afirmar otra: una guía que dice
«Skill Version: 1.0.0» junto a un `SKILL.md` en 1.1.0 describe a un Skill que no es el instalado.

Qué fija cada prueba:

  SKILL.md       `metadata.version` es una versión semántica (`N.N.N`).
  Script         `generate_persistence.py` declara `SKILL_VERSION` y vale lo mismo que `metadata.version`. La constante
                 se lee por AST: el módulo no se importa.
  Otros módulos  Ningún script del Skill declara una constante `*_VERSION` distinta de `metadata.version` (las de
                 motor, como `AURORA_ENGINE_VERSION`, no son la versión del Skill y quedan fuera).
  Guía           `DEPLOYMENT_GUIDE.md` imprime esa versión en su línea `**Skill Version:**`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_versions.py -v
"""
import ast
import re
from pathlib import Path
from typing import Dict

import pytest
import yaml

from _test_support.skill_registry import SKILL_02, SkillRun, run_skill

SKILL_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = SKILL_DIR / "scripts"
SKILL_MD = SKILL_DIR / "SKILL.md"
GENERATOR = SCRIPTS_DIR / "generate_persistence.py"

SEMVER = re.compile(r"\d+\.\d+\.\d+")
#: `SKILL_VERSION`, `ANALYZER_VERSION`, `GENERATOR_VERSION`...; las de motor (`AURORA_ENGINE_VERSION`) no cuentan.
VERSION_NAME = re.compile(r"(?:^|_)VERSION$")
GUIDE_VERSION_LINE = re.compile(r"^\*\*Skill Version:\*\*[ \t]*(\S+)[ \t]*$", re.MULTILINE)


def skill_md_version() -> str:
    """`metadata.version` del frontmatter de `SKILL.md`."""
    text = SKILL_MD.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md no tiene frontmatter"
    metadata = yaml.safe_load(match.group(1)).get("metadata") or {}
    assert "version" in metadata, f"SKILL.md no declara metadata.version; declara {sorted(metadata)}"
    return metadata["version"]


def string_constants(source: str) -> Dict[str, str]:
    """
    Asignaciones de nivel de módulo `NOMBRE = "texto"` (o `NOMBRE: str = "texto"`), leídas por AST sin ejecutar ni
    importar nada. Una asignación dentro de una función o de una clase no es una constante del módulo.
    """
    found: Dict[str, str] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            targets, value = [t for t in node.targets if isinstance(t, ast.Name)], node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found.update({target.id: value.value for target in targets})
    return found


def version_constants(source: str) -> Dict[str, str]:
    return {
        name: value for name, value in string_constants(source).items()
        if VERSION_NAME.search(name) and "ENGINE" not in name
    }


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con las opciones por defecto sobre el Monolito_Referencia."""
    return run_skill(SKILL_02, tmp_path_factory.mktemp("s02-versions")).require_success()


def test_skill_md_declares_a_semantic_version():
    """**Validates: Requirements 29.1**"""
    assert SEMVER.fullmatch(skill_md_version()), skill_md_version()


def test_script_skill_version_equals_the_version_in_skill_md():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(GENERATOR.read_text(encoding="utf-8"))
    assert "SKILL_VERSION" in constants, "generate_persistence.py no declara SKILL_VERSION"
    assert constants["SKILL_VERSION"] == skill_md_version(), (
        f"generate_persistence.py declara SKILL_VERSION = {constants['SKILL_VERSION']!r} y SKILL.md "
        f"declara metadata.version = {skill_md_version()!r}"
    )


@pytest.mark.parametrize("script", sorted(SCRIPTS_DIR.glob("*.py")), ids=lambda path: path.name)
def test_no_script_of_the_skill_declares_another_version(script):
    """**Validates: Requirements 29.1**"""
    declared = version_constants(script.read_text(encoding="utf-8"))
    different = {name: value for name, value in declared.items() if value != skill_md_version()}
    assert not different, f"{script.name} declara versiones distintas de {skill_md_version()!r}: {different}"


def test_generated_guide_prints_the_version_of_skill_md(reference_run):
    """**Validates: Requirements 29.1**"""
    printed = GUIDE_VERSION_LINE.findall(reference_run.read("DEPLOYMENT_GUIDE.md"))
    assert printed == [skill_md_version()], (
        f"la guía imprime {printed} en «**Skill Version:**» y SKILL.md declara {skill_md_version()!r}"
    )


def test_constant_reader_sees_the_module_literal_and_executes_nothing():
    """El lector de constantes no importa el módulo: una instrucción que lanzaría al ejecutarse no se ejecuta."""
    source = (
        'SKILL_VERSION = "9.9.9"\n'
        'ANALYZER_VERSION: str = "8.8.8"\n'
        'AURORA_ENGINE_VERSION = "15.19"\n'
        "def fabricar():\n"
        '    SKILL_VERSION = "0.0.0"\n'
        '    OTRA_VERSION = "7.7.7"\n'
        'raise RuntimeError("el módulo se importó")\n'
    )
    assert string_constants(source)["SKILL_VERSION"] == "9.9.9"
    assert version_constants(source) == {"SKILL_VERSION": "9.9.9", "ANALYZER_VERSION": "8.8.8"}
