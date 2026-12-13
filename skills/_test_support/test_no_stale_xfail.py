"""
Ningún `xfail` en las pruebas de un Skill con puerta de salida (R25.5).

Una prueba `xfail` estricta documenta un defecto conocido de un Skill. Cuando el bloque del Skill
corrige el defecto, el mismo cambio convierte la prueba en una prueba normal; si permaneciera
marcada, pasaría a `XPASS` y, al ser estricta, fallaría. Al registrar un Skill, su puerta de salida
exige que ninguna de sus pruebas conserve un `xfail`.

El único `xfail` que se conserva a propósito en el repositorio es el del contrato de revocación del
Baseline (`experiment/treatment-3/tests/test_blacklist_contract.py`): documenta código que ningún
Skill genera y está fuera de `skills/`.

Se buscan, con análisis AST, el uso de `xfail` en las pruebas del Skill (`pytest.mark.xfail`,
`pytest.xfail`, `pytest.param(..., marks=pytest.mark.xfail)` e `from pytest import xfail`) en todo
`.py` de su carpeta que esté en una carpeta `tests`, empiece por `test_` o sea un `conftest.py`.
"""
import ast
from pathlib import Path
from typing import List

import pytest

from _test_support.skill_registry import gated_params


def skill_test_files(skill_dir: Path) -> List[Path]:
    """Archivos de pruebas de la carpeta de un Skill."""
    return sorted(
        path for path in Path(skill_dir).rglob("*.py")
        if not {"__pycache__", ".hypothesis"} & set(path.relative_to(skill_dir).parts)
        and ("tests" in path.relative_to(skill_dir).parts[:-1]
             or path.name.startswith("test_") or path.name == "conftest.py")
    )


def xfail_uses(source: str) -> List[str]:
    """Descripciones ("línea N: ...") de cada uso de `xfail` en el código fuente."""
    uses = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr == "xfail":
            uses.append(f"línea {node.lineno}: ....xfail")
        elif isinstance(node, ast.Name) and node.id == "xfail":
            uses.append(f"línea {node.lineno}: xfail")
        elif isinstance(node, ast.ImportFrom) and any(alias.name == "xfail" for alias in node.names):
            uses.append(f"línea {node.lineno}: import xfail")
    return sorted(set(uses))


@pytest.mark.parametrize("entry", gated_params())
def test_the_tests_of_a_registered_skill_have_no_xfail(entry):
    """**Validates: Requirements 25.5**"""
    if entry is None:
        return
    files = skill_test_files(entry.skill_dir)
    assert files, f"{entry.folder}: no hay archivos de pruebas bajo {entry.skill_dir}"
    offenders = {path.relative_to(entry.skill_dir).as_posix(): uses
                 for path in files if (uses := xfail_uses(path.read_text(encoding="utf-8-sig")))}
    assert offenders == {}, f"{entry.folder}: pruebas con xfail (conviértelas en pruebas normales): {offenders}"


# ---------------------------------------------------------------------------
# El detector, con código fuente mínimo
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("source", [
    "import pytest\n@pytest.mark.xfail(strict=True, reason='x')\ndef test_a():\n    assert False\n",
    "import pytest\npytestmark = pytest.mark.xfail\n",
    "import pytest\ndef test_a():\n    pytest.xfail('todavía no')\n",
    "import pytest\nCASES = [pytest.param(1, marks=pytest.mark.xfail(reason='x'))]\n",
    "from pytest import xfail\ndef test_a():\n    xfail('x')\n",
])
def test_detector_finds_every_form_of_xfail(source):
    assert xfail_uses(source) != []


@pytest.mark.parametrize("source", [
    "import pytest\n@pytest.mark.skipif(True, reason='x')\ndef test_a():\n    pass\n",
    "def test_a():\n    '''Antes era xfail; ya no.'''\n    assert True\n",
    "# xfail en un comentario\nVALUE = 'xfail'\n",
])
def test_detector_ignores_comments_strings_and_other_markers(source):
    assert xfail_uses(source) == []
