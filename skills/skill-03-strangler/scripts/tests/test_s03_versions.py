"""
test_s03_versions.py: la versión que declara el código del Skill 03 es la de `SKILL.md` (tarea 10.21; R29.1, R24.2, ETI).

`SKILL.md` declara `metadata.version`. El script y la guía que genera no pueden afirmar otra: una guía que dice
«Skill Version: 1.0.0» junto a un `SKILL.md` en 1.1.0 describe a un Skill que no es el instalado. Los Skills 01 y 02
pasaron a 1.1.0 al corregirse; el Skill 03 también, porque su salida cambió (fases 1 a N, rollback, cómputo y
`routing-rules.json` 1.1.0).

Qué fija cada prueba:

  SKILL.md       `metadata.version` es una versión semántica (`N.N.N`) y vale 1.1.0.
  Script         `generate_strangler.py` declara `SKILL_VERSION`, vale lo mismo que `metadata.version` y vale 1.1.0. La
                 constante se lee por AST: el módulo no se importa.
  Otros módulos  Ningún script del Skill (`generate_strangler.py`, `phase_builder.py` y `compute_templates.py`) declara
                 una constante `*_VERSION` distinta de `metadata.version`. No cuentan las que no son la versión del
                 Skill: `ROUTING_RULES_VERSION` es la versión del formato de `routing-rules.json` (1.1.0, aditivo
                 respecto de 1.0.0) y evoluciona por separado; las de motor no existen aquí, pero se excluyen igual
                 que en el Skill 02.
  Guía           `DEPLOYMENT_GUIDE.md` imprime esa versión en su línea `**Skill Version:**`.

Uso:
    python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_versions.py -v
"""
import ast
import re
from pathlib import Path
from typing import Dict

import pytest
import yaml

from _test_support.skill_registry import SKILL_03, SkillRun, run_skill

SKILL_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = SKILL_DIR / "scripts"
SKILL_MD = SKILL_DIR / "SKILL.md"
GENERATOR = SCRIPTS_DIR / "generate_strangler.py"

#: Versión que el Skill 03 declara tras la iteración (los Skills 01 y 02 ya están en 1.1.0).
EXPECTED_VERSION = "1.1.0"

SEMVER = re.compile(r"\d+\.\d+\.\d+")
#: `SKILL_VERSION`, `ROUTING_RULES_VERSION`...; solo se excluyen las que no son la versión del Skill.
VERSION_NAME = re.compile(r"(?:^|_)VERSION$")
NOT_THE_SKILL_VERSION = ("ENGINE", "ROUTING_RULES")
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
    """Constantes `*_VERSION` de nivel de módulo que declaran la versión del Skill."""
    return {
        name: value for name, value in string_constants(source).items()
        if VERSION_NAME.search(name) and not any(excluded in name for excluded in NOT_THE_SKILL_VERSION)
    }


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con las opciones por defecto sobre el Monolito_Referencia."""
    return run_skill(SKILL_03, tmp_path_factory.mktemp("s03-versions")).require_success()


def test_skill_md_declares_a_semantic_version():
    """**Validates: Requirements 29.1**"""
    assert SEMVER.fullmatch(skill_md_version()), skill_md_version()


def test_skill_md_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    assert skill_md_version() == EXPECTED_VERSION, (
        f"SKILL.md declara metadata.version = {skill_md_version()!r} y el Skill 03 debe declarar {EXPECTED_VERSION!r}"
    )


def test_script_skill_version_equals_the_version_in_skill_md():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(GENERATOR.read_text(encoding="utf-8"))
    assert "SKILL_VERSION" in constants, "generate_strangler.py no declara SKILL_VERSION"
    assert constants["SKILL_VERSION"] == skill_md_version(), (
        f"generate_strangler.py declara SKILL_VERSION = {constants['SKILL_VERSION']!r} y SKILL.md "
        f"declara metadata.version = {skill_md_version()!r}"
    )


def test_script_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(GENERATOR.read_text(encoding="utf-8"))
    assert constants.get("SKILL_VERSION") == EXPECTED_VERSION, (
        f"generate_strangler.py declara SKILL_VERSION = {constants.get('SKILL_VERSION')!r} y el Skill 03 "
        f"debe declarar {EXPECTED_VERSION!r}"
    )


@pytest.mark.parametrize("script", sorted(SCRIPTS_DIR.glob("*.py")), ids=lambda path: path.name)
def test_no_script_of_the_skill_declares_another_version(script):
    """**Validates: Requirements 29.1**"""
    declared = version_constants(script.read_text(encoding="utf-8"))
    different = {name: value for name, value in declared.items() if value != skill_md_version()}
    assert not different, f"{script.name} declara versiones distintas de {skill_md_version()!r}: {different}"


def test_the_three_scripts_of_the_skill_are_the_ones_checked():
    """La comprobación anterior cubre el script de entrada y sus dos módulos hermanos."""
    assert sorted(path.name for path in SCRIPTS_DIR.glob("*.py")) == [
        "compute_templates.py", "generate_strangler.py", "phase_builder.py"]


def test_generated_guide_prints_the_version_of_skill_md(reference_run):
    """**Validates: Requirements 29.1**"""
    printed = GUIDE_VERSION_LINE.findall(reference_run.read("DEPLOYMENT_GUIDE.md"))
    assert printed == [skill_md_version()], (
        f"la guía imprime {printed} en «**Skill Version:**» y SKILL.md declara {skill_md_version()!r}"
    )


def test_generated_guide_prints_version_1_1_0(reference_run):
    """**Validates: Requirements 29.1**"""
    printed = GUIDE_VERSION_LINE.findall(reference_run.read("DEPLOYMENT_GUIDE.md"))
    assert printed == [EXPECTED_VERSION], (
        f"la guía imprime {printed} en «**Skill Version:**» y el Skill 03 debe declarar {EXPECTED_VERSION!r}"
    )


def test_constant_reader_sees_the_module_literal_and_executes_nothing():
    """El lector de constantes no importa el módulo: una instrucción que lanzaría al ejecutarse no se ejecuta."""
    source = (
        'SKILL_VERSION = "9.9.9"\n'
        'ANALYZER_VERSION: str = "8.8.8"\n'
        'ROUTING_RULES_VERSION = "1.1.0"\n'
        'AURORA_ENGINE_VERSION = "15.19"\n'
        "def fabricar():\n"
        '    SKILL_VERSION = "0.0.0"\n'
        '    OTRA_VERSION = "7.7.7"\n'
        'raise RuntimeError("el módulo se importó")\n'
    )
    assert string_constants(source)["SKILL_VERSION"] == "9.9.9"
    assert version_constants(source) == {"SKILL_VERSION": "9.9.9", "ANALYZER_VERSION": "8.8.8"}
