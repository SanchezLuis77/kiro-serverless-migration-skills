"""
Especificación funcional de cada Skill y su relación con Kiro (R24.4, R24.5; OE2, FAS-2).

Cada Skill registrado tiene `.kiro/specs/<skill>/requirements.md` y `design.md`, y el `design.md`
documenta en la sección «Relación con Kiro» (tabla T2 de `design.md` de este spec):
  - Steering: al menos un archivo de `.kiro/steering/` que exista, nombrado en la sección;
  - Hooks: al menos un archivo de `.kiro/hooks/` que exista, nombrado en la sección;
  - Powers: si el Skill se empaqueta como Power o no, y el motivo cuando no se empaqueta
    («Motivo», «porque», «ya que» o «dado que»).
"""
import re
from typing import Iterable, List

import pytest

from _test_support.markdown_text import fold, markdown_sections
from _test_support.skill_registry import REPO, gated_params

STEERING_DIR = REPO / ".kiro" / "steering"
HOOKS_DIR = REPO / ".kiro" / "hooks"

RELATION_SECTION = r"relacion con kiro"
_NOT_PACKAGED = re.compile(r"\bno se empaquet\w*")
_PACKAGED = re.compile(r"\b(se empaquet\w*|empaquetad\w*)")
_MOTIVE = re.compile(r"\b(motivo|porque|ya que|dado que)\b")


def file_names(directory, pattern: str) -> List[str]:
    return sorted(path.name for path in directory.glob(pattern)) if directory.is_dir() else []


def kiro_relation_problems(design: str, steering_files: Iterable[str], hook_files: Iterable[str]) -> List[str]:
    """Lo que le falta a la sección «Relación con Kiro» de un `design.md` (vacío si está completa)."""
    sections = markdown_sections(design, RELATION_SECTION)
    if not sections:
        return ["falta la sección «Relación con Kiro»"]
    body = "\n".join(sections)
    folded = fold(body)
    problems = []

    if "steering" not in folded:
        problems.append("la sección no trata el steering")
    elif not any(name in body for name in steering_files):
        problems.append("la sección no nombra ningún archivo existente de .kiro/steering/")

    if "hook" not in folded:
        problems.append("la sección no trata los hooks")
    elif not any(name in body for name in hook_files):
        problems.append("la sección no nombra ningún archivo existente de .kiro/hooks/")

    if "power" not in folded:
        problems.append("la sección no trata los Powers")
    elif _NOT_PACKAGED.search(folded):
        if not _MOTIVE.search(folded):
            problems.append("la sección dice que el Skill no se empaqueta como Power, pero no da el motivo")
    elif not _PACKAGED.search(folded):
        problems.append("la sección no dice si el Skill se empaqueta como Power")
    return problems


@pytest.mark.parametrize("entry", gated_params())
def test_each_skill_has_requirements_and_design_in_its_spec_folder(entry):
    """**Validates: Requirements 24.4**"""
    if entry is None:
        return
    missing = [name for name in ("requirements.md", "design.md") if not (entry.spec_dir / name).is_file()]
    assert missing == [], f"{entry.folder}: faltan en {entry.spec_dir.relative_to(REPO).as_posix()}/: {missing}"


@pytest.mark.parametrize("entry", gated_params())
def test_design_documents_the_relation_with_steering_hooks_and_powers(entry):
    """**Validates: Requirements 24.5**"""
    if entry is None:
        return
    design_path = entry.spec_dir / "design.md"
    assert design_path.is_file(), f"{entry.folder}: no existe {design_path}"
    problems = kiro_relation_problems(design_path.read_text(encoding="utf-8-sig"),
                                      file_names(STEERING_DIR, "*.md"), file_names(HOOKS_DIR, "*.json"))
    assert problems == [], f"{entry.folder}: «Relación con Kiro» incompleta: {problems}"


# ---------------------------------------------------------------------------
# La comprobación de la sección, con textos mínimos
# ---------------------------------------------------------------------------

STEERING = ["skills-development.md", "project-context.md"]
HOOKS = ["validate-skill-md.json", "python-script-lint.json"]

COMPLETE = """\
# Diseño

## Relación con Kiro

| Elemento | Qué acompaña al Skill | Motivo |
|----------|-----------------------|--------|
| Steering | `.kiro/steering/skills-development.md` | Fija el formato de `SKILL.md`. |
| Hooks | `validate-skill-md.json` (al editar `SKILL.md`) | Automatiza la validación. |
| Powers | No se empaqueta como Power. | Un Power agrupa servidores MCP y el Skill no usa ninguno. |

## Otra sección
"""


def test_a_complete_section_has_no_problems():
    assert kiro_relation_problems(COMPLETE, STEERING, HOOKS) == []


def test_the_section_may_be_a_subsection_with_any_heading_level():
    assert kiro_relation_problems(COMPLETE.replace("## Relación", "### Relación"), STEERING, HOOKS) == []


def test_a_design_without_the_section_is_reported():
    assert kiro_relation_problems("# Diseño\n\n## Overview\ntexto\n", STEERING, HOOKS) == [
        "falta la sección «Relación con Kiro»"]


def test_unknown_steering_and_hook_files_are_reported():
    text = COMPLETE.replace("skills-development.md", "inventado.md").replace("validate-skill-md.json", "otro.json")
    assert kiro_relation_problems(text, STEERING, HOOKS) == [
        "la sección no nombra ningún archivo existente de .kiro/steering/",
        "la sección no nombra ningún archivo existente de .kiro/hooks/",
    ]


def test_the_powers_decision_is_required_and_the_motive_when_it_is_not_packaged():
    without_powers = COMPLETE.replace("| Powers | No se empaqueta como Power. | Un Power agrupa servidores MCP y el Skill no usa ninguno. |\n", "")
    assert kiro_relation_problems(without_powers, STEERING, HOOKS) == ["la sección no trata los Powers"]

    no_motive = COMPLETE.replace("Motivo", "Detalle").replace("Un Power agrupa servidores MCP y el Skill no usa ninguno.", "Ninguno.")
    assert kiro_relation_problems(no_motive, STEERING, HOOKS) == [
        "la sección dice que el Skill no se empaqueta como Power, pero no da el motivo"]

    undecided = COMPLETE.replace("No se empaqueta como Power.", "Pendiente de decidir si es un Power.")
    assert kiro_relation_problems(undecided, STEERING, HOOKS) == ["la sección no dice si el Skill se empaqueta como Power"]

    packaged = COMPLETE.replace("No se empaqueta como Power.", "Se empaqueta como Power.")
    assert kiro_relation_problems(packaged, STEERING, HOOKS) == []
