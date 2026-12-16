"""
test_s04_versions.py: la versión que declara el código del Skill 04 es la de `SKILL.md` y la de `README.md`
(tarea 13.14; R29.1, R24.2, ETI; hallazgo 3 de «Hallazgos sin fila» de docs/ITERACION_SKILL_04.md).

`SKILL.md` declara `metadata.version`. El script, la consola y el README no pueden afirmar otra: un README que dice
«Versión: 1.0.0» junto a un `SKILL.md` en 1.1.0 describe a un Skill que no es el instalado. Los Skills 01, 02 y 03
pasaron a 1.1.0 al corregirse; el Skill 04 también, porque su salida cambió (evaluación de estrategias, authorizer en
`/upload-url`, orígenes como parámetro, `Tracing`, permiso solo sobre `uploads/*`, nombre de bucket determinista y
`STORAGE_STRATEGY_EVALUATION.md`).

Qué fija cada prueba:

  SKILL.md       `metadata.version` es una versión semántica (`N.N.N`) y vale 1.1.0.
  README.md      La línea `**Versión:**` vale lo mismo que `metadata.version`.
  Script         `generate_uploads.py` declara `SKILL_VERSION`, vale lo mismo que `metadata.version` y vale 1.1.0. La
                 constante se lee por AST: el módulo no se importa.
  Otros módulos  Ningún script del Skill (`generate_uploads.py` y `strategy_evaluation.py`) declara una constante
                 `*_VERSION` distinta de `metadata.version`. No cuentan las que no son la versión del Skill (motores de
                 base de datos, formato de archivos): se excluyen igual que en los Skills 02 y 03.
  Consola        El encabezado que imprime el generador («Versión: N.N.N») es el de `metadata.version`.
  Salida         Las guías, la evaluación y las plantillas generadas no declaran ninguna versión del Skill distinta de
                 la de `SKILL.md`. Hoy no declaran ninguna: la versión no forma parte de la salida, de modo que subirla
                 no cambia las Plantillas_Referencia de `templates/`.

Uso:
    python -m pytest skills/skill-04-uploads/scripts/tests/test_s04_versions.py -v
"""
import ast
import re
from pathlib import Path
from typing import Dict

import pytest
import yaml

from _test_support.skill_registry import SKILL_04, SkillRun, run_skill

SKILL_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = SKILL_DIR / "scripts"
SKILL_MD = SKILL_DIR / "SKILL.md"
README = SKILL_DIR / "README.md"
GENERATOR = SCRIPTS_DIR / "generate_uploads.py"

#: Versión que el Skill 04 declara tras la iteración (los Skills 01, 02 y 03 ya están en 1.1.0).
EXPECTED_VERSION = "1.1.0"

SEMVER = re.compile(r"\d+\.\d+\.\d+")
#: `SKILL_VERSION`, `ANALYZER_VERSION`...; solo se excluyen las que no son la versión del Skill.
VERSION_NAME = re.compile(r"(?:^|_)VERSION$")
NOT_THE_SKILL_VERSION = ("ENGINE", "ROUTING_RULES")
README_VERSION_LINE = re.compile(r"^\*\*Versión:\*\*[ \t]*(\S+)[ \t]*$", re.MULTILINE)
#: El encabezado de la consola: «Versión: 1.1.0». Se acepta cualquier carácter en lugar de la «ó», porque la
#: codificación de la consola de Windows no es UTF-8 y el ayudante decodifica la tubería con `errors="replace"`.
CONSOLE_VERSION_LINE = re.compile(r"^Versi.n: (\S+)[ \t]*$", re.MULTILINE)
#: Una afirmación de versión del Skill dentro de un archivo generado («Skill Version: 1.0.0», «Versión del Skill: 1.0.0»).
GENERATED_VERSION_CLAIM = re.compile(
    r"(?:skill[ _]version|versi.n(?: del skill)?)\W{0,6}(\d+\.\d+\.\d+)", re.IGNORECASE)


def skill_md_version() -> str:
    """`metadata.version` del frontmatter de `SKILL.md`."""
    text = SKILL_MD.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md no tiene frontmatter"
    metadata = yaml.safe_load(match.group(1)).get("metadata") or {}
    assert "version" in metadata, f"SKILL.md no declara metadata.version; declara {sorted(metadata)}"
    return metadata["version"]


def readme_versions() -> list:
    """Valores de las líneas `**Versión:**` del README."""
    return README_VERSION_LINE.findall(README.read_text(encoding="utf-8").replace("\r\n", "\n"))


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
    return run_skill(SKILL_04, tmp_path_factory.mktemp("s04-versions")).require_success()


def test_skill_md_declares_a_semantic_version():
    """**Validates: Requirements 29.1**"""
    assert SEMVER.fullmatch(skill_md_version()), skill_md_version()


def test_skill_md_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    assert skill_md_version() == EXPECTED_VERSION, (
        f"SKILL.md declara metadata.version = {skill_md_version()!r} y el Skill 04 debe declarar {EXPECTED_VERSION!r}"
    )


def test_readme_declares_the_version_of_skill_md():
    """**Validates: Requirements 29.1**"""
    assert readme_versions() == [skill_md_version()], (
        f"README.md declara {readme_versions()} en «**Versión:**» y SKILL.md declara {skill_md_version()!r}"
    )


def test_readme_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    assert readme_versions() == [EXPECTED_VERSION], (
        f"README.md declara {readme_versions()} en «**Versión:**» y el Skill 04 debe declarar {EXPECTED_VERSION!r}"
    )


def test_script_skill_version_equals_the_version_in_skill_md():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(GENERATOR.read_text(encoding="utf-8"))
    assert "SKILL_VERSION" in constants, "generate_uploads.py no declara SKILL_VERSION"
    assert constants["SKILL_VERSION"] == skill_md_version(), (
        f"generate_uploads.py declara SKILL_VERSION = {constants['SKILL_VERSION']!r} y SKILL.md "
        f"declara metadata.version = {skill_md_version()!r}"
    )


def test_script_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(GENERATOR.read_text(encoding="utf-8"))
    assert constants.get("SKILL_VERSION") == EXPECTED_VERSION, (
        f"generate_uploads.py declara SKILL_VERSION = {constants.get('SKILL_VERSION')!r} y el Skill 04 "
        f"debe declarar {EXPECTED_VERSION!r}"
    )


@pytest.mark.parametrize("script", sorted(SCRIPTS_DIR.glob("*.py")), ids=lambda path: path.name)
def test_no_script_of_the_skill_declares_another_version(script):
    """**Validates: Requirements 29.1**"""
    declared = version_constants(script.read_text(encoding="utf-8"))
    different = {name: value for name, value in declared.items() if value != skill_md_version()}
    assert not different, f"{script.name} declara versiones distintas de {skill_md_version()!r}: {different}"


def test_the_two_scripts_of_the_skill_are_the_ones_checked():
    """La comprobación anterior cubre el script de entrada y su módulo hermano."""
    assert sorted(path.name for path in SCRIPTS_DIR.glob("*.py")) == ["generate_uploads.py", "strategy_evaluation.py"]


def test_console_banner_prints_the_version_of_skill_md(reference_run):
    """**Validates: Requirements 29.1**"""
    printed = CONSOLE_VERSION_LINE.findall(reference_run.stdout)
    assert printed == [skill_md_version()], (
        f"la consola imprime {printed} en «Versión:» y SKILL.md declara {skill_md_version()!r}"
    )


def test_console_banner_prints_version_1_1_0(reference_run):
    """**Validates: Requirements 29.1**"""
    printed = CONSOLE_VERSION_LINE.findall(reference_run.stdout)
    assert printed == [EXPECTED_VERSION], (
        f"la consola imprime {printed} en «Versión:» y el Skill 04 debe declarar {EXPECTED_VERSION!r}"
    )


def test_no_generated_file_claims_another_skill_version(reference_run):
    """
    Ningún archivo generado afirma una versión del Skill distinta de `metadata.version`. Hoy ninguno afirma una (la
    versión no forma parte de la salida), así que subirla no obliga a regenerar las Plantillas_Referencia; si una
    guía la imprimiera algún día, tendría que ser la de `SKILL.md`.

    **Validates: Requirements 29.1**
    """
    claims = {
        relative: GENERATED_VERSION_CLAIM.findall(reference_run.read(relative))
        for relative in reference_run.files
    }
    different = {relative: found for relative, found in claims.items()
                 if any(version != skill_md_version() for version in found)}
    assert not different, f"archivos generados con otra versión del Skill que {skill_md_version()!r}: {different}"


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


def test_version_claims_in_generated_text_are_recognised():
    """El reconocedor de afirmaciones de versión ve las formas habituales y no confunde otras versiones."""
    assert GENERATED_VERSION_CLAIM.findall("**Skill Version:** 1.0.0") == ["1.0.0"]
    assert GENERATED_VERSION_CLAIM.findall("Versión del Skill: 2.3.4") == ["2.3.4"]
    assert GENERATED_VERSION_CLAIM.findall("Versión: 1.1.0") == ["1.1.0"]
    assert GENERATED_VERSION_CLAIM.findall("AWSTemplateFormatVersion: '2010-09-09'  Version: '2012-10-17'") == []
