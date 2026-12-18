"""
test_s05_versions.py: la versión que declara el código del Skill 05 es la de `SKILL.md`, la de `README.md` y la que
imprime la consola (tarea 16.23; R29.1, R24.2, ETI; punto 10 de «Hallazgos sin fila» de docs/ITERACION_SKILL_05.md).

`SKILL.md` declara `metadata.version`. El script, la consola y el README no pueden afirmar otra: un README que dice
«Versión: 1.0.0» junto a un `SKILL.md` en 1.1.0 describe a un Skill que no es el instalado. Los Skills 01 a 04
pasaron a 1.1.0 al corregirse; el Skill 05 también, porque su salida cambió (cfn-lint y `sam validate` reales, las
cuatro verificaciones por endpoint, el estado de las 14 brechas con evidencia, `--generate` y `--workspace`, los
códigos de salida 0 a 3 y la observabilidad y la operación generadas).

Qué fija cada prueba:

  SKILL.md       `metadata.version` es una versión semántica (`N.N.N`) y vale 1.1.0.
  README.md      La línea `**Versión:**` y la línea «Versión: N.N.N» del ejemplo de consola valen lo mismo que
                 `metadata.version`, y valen 1.1.0.
  Script         `validate_infrastructure.py` declara `SKILL_VERSION`, vale lo mismo que `metadata.version` y vale
                 1.1.0. La constante se lee por AST: el módulo no se importa.
  Otros módulos  Ningún script del Skill (`validate_infrastructure.py`, `gap_tracking.py`, `observability.py`,
                 `operations.py` y `template_inventory.py`) declara una constante `*_VERSION` distinta de
                 `metadata.version`. No cuentan las que no son la versión del Skill: `SCHEMA_VERSION` de
                 `gap_tracking.py` es la versión del formato de `gap-matrix.json` (1.0.0) y evoluciona por separado;
                 las de motor no existen aquí, pero se excluyen igual que en los Skills 02 a 04.
  Consola        El encabezado que imprime el Validador («Versión: N.N.N») es el de `metadata.version`. El encabezado
                 sale antes de leer el manifiesto: se obtiene con un manifiesto inexistente, que termina con el código
                 1 al instante y no ejecuta cfn-lint ni `sam` (una validación completa tarda más de 14 s).
  Plantillas     Las Plantillas_Referencia de `templates/` (`*.reference.*`) no declaran ninguna versión del Skill: la
                 versión no forma parte de la salida, de modo que subirla no cambia lo que compara
                 `test_s05_reference_templates_in_sync.py`.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_versions.py -v
"""
import ast
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict

import pytest
import yaml

SKILL_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = SKILL_DIR / "scripts"
TEMPLATES_DIR = SKILL_DIR / "templates"
SKILL_MD = SKILL_DIR / "SKILL.md"
README = SKILL_DIR / "README.md"
VALIDATOR = SCRIPTS_DIR / "validate_infrastructure.py"

#: Versión que el Skill 05 declara tras la iteración (los Skills 01 a 04 ya están en 1.1.0).
EXPECTED_VERSION = "1.1.0"

SEMVER = re.compile(r"\d+\.\d+\.\d+")
#: `SKILL_VERSION`, `ANALYZER_VERSION`...; solo se excluyen las que no son la versión del Skill.
VERSION_NAME = re.compile(r"(?:^|_)VERSION$")
NOT_THE_SKILL_VERSION = ("ENGINE", "ROUTING_RULES", "SCHEMA")
README_VERSION_LINE = re.compile(r"^\*\*Versión:\*\*[ \t]*(\S+)[ \t]*$", re.MULTILINE)
#: El encabezado de la consola, que el README reproduce en su ejemplo de uso: «Versión: 1.1.0». Se acepta cualquier
#: carácter en lugar de la «ó», porque la codificación de la consola de Windows no es UTF-8 y la tubería se decodifica
#: con `errors="replace"`.
CONSOLE_VERSION_LINE = re.compile(r"^Versi.n: (\S+)[ \t]*$", re.MULTILINE)
#: Una afirmación de versión del Skill dentro de un archivo generado («Skill Version: 1.0.0», «Versión del Skill: 1.0.0»).
GENERATED_VERSION_CLAIM = re.compile(
    r"(?:skill[ _]version|versi.n(?: del skill)?)\W{0,6}(\d+\.\d+\.\d+)", re.IGNORECASE)
#: Variables que el Validador no hereda del entorno de las pruebas (R26.1): fijan la codificación y el path del hijo.
ENV_NOT_TO_INHERIT = ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")


def skill_md_version() -> str:
    """`metadata.version` del frontmatter de `SKILL.md`."""
    text = SKILL_MD.read_text(encoding="utf-8").replace("\r\n", "\n")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, "SKILL.md no tiene frontmatter"
    metadata = yaml.safe_load(match.group(1)).get("metadata") or {}
    assert "version" in metadata, f"SKILL.md no declara metadata.version; declara {sorted(metadata)}"
    return metadata["version"]


def readme_text() -> str:
    return README.read_text(encoding="utf-8").replace("\r\n", "\n")


def readme_header_versions() -> list:
    """Valores de las líneas `**Versión:**` del README."""
    return README_VERSION_LINE.findall(readme_text())


def readme_console_sample_versions() -> list:
    """Valores de las líneas «Versión: N.N.N» del ejemplo de consola del README."""
    return CONSOLE_VERSION_LINE.findall(readme_text())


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
def console_banner(tmp_path_factory) -> str:
    """
    La salida estándar del Validador ante un manifiesto inexistente. El encabezado se imprime antes de cargar el
    manifiesto, y el Validador termina con el código 1 sin ejecutar cfn-lint ni `sam`. El directorio de trabajo es
    una carpeta temporal: la ejecución no deja nada en el repositorio.
    """
    work = tmp_path_factory.mktemp("s05-versions")
    env = {key: value for key, value in os.environ.items() if key not in ENV_NOT_TO_INHERIT}
    proc = subprocess.run(
        [sys.executable, str(VALIDATOR), "--manifest", str(work / "monolith" / "migration-manifest.json")],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(work), env=env, timeout=120)
    assert proc.returncode == 1, (
        f"un manifiesto inexistente debe terminar con el código 1 y terminó con {proc.returncode}\n{proc.stderr[-400:]}")
    return proc.stdout


def test_skill_md_declares_a_semantic_version():
    """**Validates: Requirements 29.1**"""
    assert SEMVER.fullmatch(skill_md_version()), skill_md_version()


def test_skill_md_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    assert skill_md_version() == EXPECTED_VERSION, (
        f"SKILL.md declara metadata.version = {skill_md_version()!r} y el Skill 05 debe declarar {EXPECTED_VERSION!r}"
    )


def test_readme_header_declares_the_version_of_skill_md():
    """**Validates: Requirements 29.1**"""
    assert readme_header_versions() == [skill_md_version()], (
        f"README.md declara {readme_header_versions()} en «**Versión:**» y SKILL.md declara {skill_md_version()!r}"
    )


def test_readme_header_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    assert readme_header_versions() == [EXPECTED_VERSION], (
        f"README.md declara {readme_header_versions()} en «**Versión:**» y el Skill 05 debe declarar {EXPECTED_VERSION!r}"
    )


def test_readme_console_sample_prints_the_version_of_skill_md():
    """**Validates: Requirements 29.1**"""
    assert readme_console_sample_versions() == [skill_md_version()], (
        f"el ejemplo de consola del README imprime {readme_console_sample_versions()} en «Versión:» "
        f"y SKILL.md declara {skill_md_version()!r}"
    )


def test_readme_console_sample_prints_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    assert readme_console_sample_versions() == [EXPECTED_VERSION], (
        f"el ejemplo de consola del README imprime {readme_console_sample_versions()} en «Versión:» "
        f"y el Skill 05 debe declarar {EXPECTED_VERSION!r}"
    )


def test_script_skill_version_equals_the_version_in_skill_md():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(VALIDATOR.read_text(encoding="utf-8"))
    assert "SKILL_VERSION" in constants, "validate_infrastructure.py no declara SKILL_VERSION"
    assert constants["SKILL_VERSION"] == skill_md_version(), (
        f"validate_infrastructure.py declara SKILL_VERSION = {constants['SKILL_VERSION']!r} y SKILL.md "
        f"declara metadata.version = {skill_md_version()!r}"
    )


def test_script_declares_version_1_1_0():
    """**Validates: Requirements 29.1**"""
    constants = string_constants(VALIDATOR.read_text(encoding="utf-8"))
    assert constants.get("SKILL_VERSION") == EXPECTED_VERSION, (
        f"validate_infrastructure.py declara SKILL_VERSION = {constants.get('SKILL_VERSION')!r} y el Skill 05 "
        f"debe declarar {EXPECTED_VERSION!r}"
    )


@pytest.mark.parametrize("script", sorted(SCRIPTS_DIR.glob("*.py")), ids=lambda path: path.name)
def test_no_script_of_the_skill_declares_another_version(script):
    """**Validates: Requirements 29.1**"""
    declared = version_constants(script.read_text(encoding="utf-8"))
    different = {name: value for name, value in declared.items() if value != skill_md_version()}
    assert not different, f"{script.name} declara versiones distintas de {skill_md_version()!r}: {different}"


def test_the_five_scripts_of_the_skill_are_the_ones_checked():
    """La comprobación anterior cubre el script de entrada y sus cuatro módulos hermanos."""
    assert sorted(path.name for path in SCRIPTS_DIR.glob("*.py")) == [
        "gap_tracking.py", "observability.py", "operations.py", "template_inventory.py", "validate_infrastructure.py"]


def test_console_banner_prints_the_version_of_skill_md(console_banner):
    """**Validates: Requirements 29.1**"""
    printed = CONSOLE_VERSION_LINE.findall(console_banner)
    assert printed == [skill_md_version()], (
        f"la consola imprime {printed} en «Versión:» y SKILL.md declara {skill_md_version()!r}"
    )


def test_console_banner_prints_version_1_1_0(console_banner):
    """**Validates: Requirements 29.1**"""
    printed = CONSOLE_VERSION_LINE.findall(console_banner)
    assert printed == [EXPECTED_VERSION], (
        f"la consola imprime {printed} en «Versión:» y el Skill 05 debe declarar {EXPECTED_VERSION!r}"
    )


def test_no_reference_template_claims_another_skill_version():
    """
    Ninguna Plantilla_Referencia de `templates/` afirma una versión del Skill distinta de `metadata.version`. Hoy
    ninguna afirma una (la versión no forma parte de la salida), así que subirla no obliga a regenerarlas; si una
    la imprimiera algún día, tendría que ser la de `SKILL.md`.

    **Validates: Requirements 29.1**
    """
    references = sorted(TEMPLATES_DIR.glob("*.reference.*"))
    assert references, "templates/ no contiene Plantillas_Referencia (*.reference.*)"
    claims = {path.name: GENERATED_VERSION_CLAIM.findall(path.read_text(encoding="utf-8-sig")) for path in references}
    different = {name: found for name, found in claims.items()
                 if any(version != skill_md_version() for version in found)}
    assert not different, f"plantillas con otra versión del Skill que {skill_md_version()!r}: {different}"


def test_constant_reader_sees_the_module_literal_and_executes_nothing():
    """El lector de constantes no importa el módulo: una instrucción que lanzaría al ejecutarse no se ejecuta."""
    source = (
        'SKILL_VERSION = "9.9.9"\n'
        'ANALYZER_VERSION: str = "8.8.8"\n'
        'SCHEMA_VERSION = "1.0.0"\n'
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
