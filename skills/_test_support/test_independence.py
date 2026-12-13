"""
Independencia de los Skills (R25.2; principios P3 y P5): ningún script de
`skills/skill-0N-*/scripts/` importa módulos de otro Skill.

Un Skill se instala solo en `.kiro/skills/<skill>/`; si importara un módulo del vecino, dejaría de
funcionar fuera de este repositorio y no se podría revisar, corregir y probar por separado (FAS-3).
La comprobación es estática (análisis AST): el script no se ejecuta.

Qué cuenta como importar un módulo de otro Skill:
  - `import x` o `from x import ...`, donde `x` es un módulo (archivo `.py` o carpeta) de `scripts/`
    de otro Skill y no del propio, o donde la ruta de importación menciona la carpeta de otro Skill
    (`skill_02_persistence`, `skill-02-persistence`);
  - una carga dinámica (`importlib.import_module`, `importlib.util.spec_from_file_location`,
    `__import__`, `runpy.run_path`, `sys.path.insert` y `sys.path.append`) cuyos argumentos nombran
    un módulo o la carpeta de otro Skill.
Las referencias a otro Skill como texto (por ejemplo la clave `"skill-02"` de una tabla de
plantillas esperadas) no son importaciones y no se cuentan. Los módulos hermanos del propio Skill
(D-3) y las importaciones relativas son válidos.

Se revisan los scripts de `scripts/`, sin la carpeta `tests/`.
"""
import ast
import re
from pathlib import Path
from typing import Iterable, List, Set

import pytest

from _test_support.skill_registry import SKILLS_DIR, gated_params

_SKILL_NUMBER = re.compile(r"skill[-_]0([1-9])")

#: Llamadas que cargan o enlazan módulos por nombre o por ruta.
_DYNAMIC_LOADERS = frozenset({
    "importlib.import_module", "__import__", "importlib.util.spec_from_file_location",
    "importlib.machinery.SourceFileLoader", "importlib.__import__", "imp.load_source",
    "runpy.run_path", "runpy.run_module", "sys.path.insert", "sys.path.append",
})


def script_files(skill_dir: Path) -> List[Path]:
    """Scripts de `scripts/` del Skill, sin la carpeta de pruebas ni `__pycache__`."""
    scripts = Path(skill_dir) / "scripts"
    return sorted(
        path for path in scripts.rglob("*.py")
        if not {"tests", "__pycache__"} & set(path.relative_to(scripts).parts)
    )


def module_names(skill_dir: Path) -> Set[str]:
    """Nombres con los que se importarían los módulos de `scripts/` del Skill (archivos y carpetas de primer nivel)."""
    scripts = Path(skill_dir) / "scripts"
    names = set()
    for path in script_files(skill_dir):
        relative = path.relative_to(scripts)
        names.add(relative.stem if len(relative.parts) == 1 else relative.parts[0])
    return names - {"__init__", "__main__"}


def foreign_module_names(own_folder: str) -> Set[str]:
    """Módulos de los demás Skills que el propio Skill no tiene con el mismo nombre."""
    own = module_names(SKILLS_DIR / own_folder)
    others: Set[str] = set()
    for skill_dir in SKILLS_DIR.glob("skill-0*-*"):
        if skill_dir.name != own_folder and skill_dir.is_dir():
            others |= module_names(skill_dir)
    return others - own


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted(node.value)
        return f"{prefix}.{node.attr}" if prefix else ""
    return ""


def _own_number(own_folder: str) -> str:
    match = _SKILL_NUMBER.search(own_folder)
    return match.group(1) if match else ""


def _names_another_skill(text: str, own_number: str, foreign_modules: Set[str]) -> bool:
    """True si el texto (ruta de módulo, ruta de archivo) nombra un módulo o la carpeta de otro Skill."""
    if any(match.group(1) != own_number for match in _SKILL_NUMBER.finditer(text)):
        return True
    parts = re.split(r"[./\\]", text)
    return any(part in foreign_modules for part in parts)


def foreign_imports(source: str, own_folder: str, foreign_modules: Iterable[str]) -> List[str]:
    """Descripciones ("línea N: ...") de las importaciones que alcanzan a otro Skill en el código fuente."""
    foreign = set(foreign_modules)
    own_number = _own_number(own_folder)
    findings: List[str] = []

    def check(text: str, line: int, what: str) -> None:
        if text and _names_another_skill(text, own_number, foreign):
            findings.append(f"línea {line}: {what} {text!r}")

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                check(alias.name, node.lineno, "import")
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            module = node.module or ""
            check(module, node.lineno, "from ... import")
            for alias in node.names:
                check(f"{module}.{alias.name}", node.lineno, "from ... import")
        elif isinstance(node, ast.Call) and _dotted(node.func) in _DYNAMIC_LOADERS:
            for argument in ast.walk(node):
                if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                    check(argument.value, node.lineno, f"{_dotted(node.func)}(...)")
    return findings


# ---------------------------------------------------------------------------
# R25.2 sobre cada Skill registrado
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("entry", gated_params())
def test_scripts_do_not_import_modules_of_another_skill(entry):
    """**Validates: Requirements 25.2**"""
    if entry is None:
        return
    scripts = script_files(entry.skill_dir)
    assert scripts, f"{entry.folder}: no hay scripts en {entry.scripts_dir}"
    foreign = foreign_module_names(entry.folder)
    offenders = {}
    for script in scripts:
        findings = foreign_imports(script.read_text(encoding="utf-8-sig"), entry.folder, foreign)
        if findings:
            offenders[script.relative_to(entry.skill_dir).as_posix()] = findings
    assert offenders == {}, f"{entry.folder} importa módulos de otro Skill: {offenders}"


# ---------------------------------------------------------------------------
# El detector, con código fuente mínimo
# ---------------------------------------------------------------------------

_FOREIGN = {"generate_persistence", "analyze_monolith"}


@pytest.mark.parametrize("source", [
    "import generate_persistence",
    "import analyze_monolith as a",
    "from generate_persistence import ModelAdapter",
    "from skill_02_persistence.scripts import generate_persistence",
    "import skills.skill_02_persistence.scripts.helpers",
    "import importlib\nimportlib.import_module('analyze_monolith')",
    "import sys\nsys.path.insert(0, str(HERE.parent.parent / 'skill-02-persistence' / 'scripts'))",
    "import importlib.util\nimportlib.util.spec_from_file_location('m', '../skill-01-analyzer/scripts/x.py')",
])
def test_detector_flags_imports_that_reach_another_skill(source):
    assert foreign_imports(source, "skill-03-strangler", _FOREIGN) != []


@pytest.mark.parametrize("source", [
    "import json\nfrom pathlib import Path",
    "from . import helpers",
    "from .routing import build_rules",
    "import routing",                                    # módulo hermano del propio Skill
    "EXPECTED = {'skill-02': ['template-vpc.yaml']}",    # texto, no una importación
    "import sys\nsys.path.insert(0, str(HERE / 'skill-03-strangler' / 'scripts'))",   # el propio Skill
    "import importlib\nimportlib.import_module('routing')",
])
def test_detector_accepts_standard_library_relative_and_own_modules(source):
    assert foreign_imports(source, "skill-03-strangler", _FOREIGN) == []
