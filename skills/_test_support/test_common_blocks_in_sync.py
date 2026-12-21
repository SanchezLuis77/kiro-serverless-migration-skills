"""
Los bloques `# BEGIN common:<nombre>` ... `# END common:<nombre>` de los scripts de los Skills se
copian en lugar de importarse (D-2: un Skill no depende de otro). Esta prueba comprueba que:

- todo BEGIN tiene su END con el mismo nombre (y todo END su BEGIN);
- las copias de cada bloque coinciden entre los scripts donde aparecen. En el bloque
  `professional-review` se compara CADA CONSTANTE por separado (el texto de la asignación, sin
  más normalización que CRLF/LF; un espacio de más ya cuenta como diferencia). Los demás
  bloques se comparan enteros;
- cada Skill lleva una copia del bloque de revisión profesional (R28.4);
- cada constante del bloque `professional-review*` coincide con `policy.py`
  (`PROFESSIONAL_REVIEW_WARNING` y `PROPRIETARY_DEPENDENCY_NOTE`) y todas las copias definen
  `PROFESSIONAL_REVIEW_WARNING`;
- el conjunto de constantes de cada copia es una de las dos variantes admitidas y los scripts que
  escriben guías llevan la nota de dependencia de servicios propietarios (R28.5).

Por qué hay dos variantes del bloque `professional-review`:

- Variante corta, solo `PROFESSIONAL_REVIEW_WARNING`: la usan los scripts del Skill 01
  (`analyze_monolith.py`), el Skill 02 (`sql_portability.py`) y el Skill 03 (`compute_templates.py`).
  El Skill 01 solo escribe un manifiesto, no guías, y no necesita la nota. Su prueba
  (`test_s01_analyzed_at.py`) fija el conjunto exacto de constantes de ese bloque en
  {`PROFESSIONAL_REVIEW_WARNING`} y localiza el marcador `common:professional-review`, por lo que ni el
  contenido ni el nombre del bloque pueden cambiar sin tocar esa prueba.
- Variante larga, `PROFESSIONAL_REVIEW_WARNING` y `PROPRIETARY_DEPENDENCY_NOTE`: la llevan el resto de
  los scripts. Los que escriben guías (`generate_persistence.py`, `generate_strangler.py`,
  `generate_uploads.py`) están obligados a incluirla.

Dentro de cada variante las copias son idénticas, así que la comparación se hace por constante: una
constante debe ser igual en todas las copias donde aparece, aunque no aparezca en todas.

Los controles sintéticos del final comprueban que la propia prueba detecta una constante alterada
en una sola copia, un BEGIN sin END y una variante no admitida, y que no marca como error la
variante corta.
"""
import ast
import difflib
import re
import textwrap
from pathlib import Path
from typing import Dict, FrozenSet, List, Tuple

import pytest

from _test_support import policy

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / "skills"

_BEGIN = re.compile(r"^\s*# BEGIN common:(\S+)\s*$")
_END = re.compile(r"^\s*# END common:(\S+)\s*$")
_REVIEW_PREFIX = "professional-review"
_WARNING = "PROFESSIONAL_REVIEW_WARNING"
_NOTE = "PROPRIETARY_DEPENDENCY_NOTE"
_POLICY_CONSTANTS = {
    _WARNING: policy.PROFESSIONAL_REVIEW_WARNING,
    _NOTE: policy.PROPRIETARY_DEPENDENCY_NOTE,
}
# Variantes admitidas del conjunto de constantes del bloque `professional-review` (ver docstring).
ADMITTED_VARIANTS = (frozenset({_WARNING}), frozenset({_WARNING, _NOTE}))
# Scripts que escriben guías: deben llevar la nota de dependencia de servicios propietarios (R28.5).
GUIDE_WRITERS = ("generate_persistence.py", "generate_strangler.py", "generate_uploads.py")


def parse_blocks(text: str) -> Tuple[Dict[str, str], List[str]]:
    """Devuelve ({nombre: cuerpo}, problemas). El cuerpo excluye las líneas de marcador."""
    blocks: Dict[str, str] = {}
    problems: List[str] = []
    open_name, open_line, body = None, 0, []
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        begin, end = _BEGIN.match(line), _END.match(line)
        if begin:
            if open_name is not None:
                problems.append(
                    f"BEGIN common:{open_name} (línea {open_line}) sin END antes del BEGIN de la línea {number}"
                )
            open_name, open_line, body = begin.group(1), number, []
        elif end:
            if open_name is None:
                problems.append(f"END common:{end.group(1)} (línea {number}) sin BEGIN")
            elif end.group(1) != open_name:
                problems.append(
                    f"END common:{end.group(1)} (línea {number}) no coincide con BEGIN common:{open_name} "
                    f"(línea {open_line})"
                )
                open_name = None
            else:
                if open_name in blocks:
                    problems.append(f"bloque common:{open_name} repetido dentro del mismo archivo (línea {number})")
                blocks[open_name] = "\n".join(body)
                open_name = None
        elif open_name is not None:
            body.append(line)
    if open_name is not None:
        problems.append(f"BEGIN common:{open_name} (línea {open_line}) sin END")
    return blocks, problems


def differences(copies: Dict[str, str]) -> List[str]:
    """Una descripción por cada grupo de copias que difiere del grupo mayoritario; [] si son idénticas."""
    groups: Dict[str, List[str]] = {}
    for file, body in copies.items():
        groups.setdefault(body, []).append(file)
    if len(groups) <= 1:
        return []
    ordered = sorted(groups.items(), key=lambda item: (-len(item[1]), sorted(item[1])[0]))
    reference_body, reference_files = ordered[0]
    report = []
    for body, files in ordered[1:]:
        diff = "\n".join(difflib.unified_diff(
            reference_body.split("\n"), body.split("\n"),
            fromfile=sorted(reference_files)[0], tofile=sorted(files)[0], lineterm="", n=0))
        report.append(f"{', '.join(sorted(files))} difieren de {', '.join(sorted(reference_files))}:\n{diff}")
    return report


def read_constants(body: str) -> Tuple[Dict[str, str], Dict[str, object], List[str]]:
    """Lee las constantes de un bloque: ({nombre: texto de la asignación}, {nombre: valor}, problemas).

    El texto de la asignación son sus líneas completas (nombre, paréntesis y literales), sin las líneas
    en blanco ni los comentarios que la rodean.
    """
    source = textwrap.dedent(body)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {}, {}, [f"el bloque no es Python válido ({exc.msg})"]
    lines = source.split("\n")
    texts: Dict[str, str] = {}
    values: Dict[str, object] = {}
    problems: List[str] = []
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            problems.append(f"línea {node.lineno}: el bloque solo admite asignaciones NOMBRE = valor")
            continue
        name = node.targets[0].id
        if name in texts:
            problems.append(f"{name} está definida dos veces en el bloque")
        texts[name] = "\n".join(lines[node.lineno - 1:node.end_lineno])
        try:
            values[name] = ast.literal_eval(node.value)
        except ValueError:
            problems.append(f"{name} no es un literal")
    return texts, values, problems


def block_differences(name: str, copies: Dict[str, str]) -> List[str]:
    """Diferencias entre las copias de un bloque: por constante si es de revisión profesional, si no, enteras."""
    units: Dict[str, Dict[str, str]] = {}
    for file, body in copies.items():
        if name.startswith(_REVIEW_PREFIX):
            for constant, text in read_constants(body)[0].items():
                units.setdefault(constant, {})[file] = text
        else:
            units.setdefault("(bloque completo)", {})[file] = body
    return [f"{unit}: {item}" for unit, unit_copies in sorted(units.items()) for item in differences(unit_copies)]


def policy_problems(name: str, body: str) -> List[str]:
    """Compara las constantes del bloque con las de `policy.py` (la fuente fija)."""
    _, values, found = read_constants(body)
    problems = [f"{name}: {problem}" for problem in found]
    if _WARNING not in values:
        problems.append(f"{name}: falta {_WARNING}")
    for constant, expected in _POLICY_CONSTANTS.items():
        if constant in values and values[constant] != expected:
            problems.append(f"{name}: {constant} no coincide con policy.{constant}")
    return problems


def variant_problems(variants: Dict[str, FrozenSet[str]]) -> List[str]:
    """`variants` es {archivo: nombres de las constantes de su copia}. Comprueba variante admitida y R28.5."""
    problems = []
    for file, names in sorted(variants.items()):
        if names not in ADMITTED_VARIANTS:
            problems.append(f"{file}: las constantes {sorted(names)} no son una variante admitida")
        if Path(file).name in GUIDE_WRITERS and _NOTE not in names:
            problems.append(f"{file}: escribe guías y debe definir {_NOTE} (R28.5)")
    present = {Path(file).name for file in variants}
    problems += [f"{writer}: no aparece entre las copias del bloque" for writer in GUIDE_WRITERS if writer not in present]
    return problems


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _script_paths() -> List[Path]:
    return sorted(SKILLS.glob("skill-0*/scripts/*.py"))


def _collect() -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    copies: Dict[str, Dict[str, str]] = {}
    problems: List[str] = []
    for path in _script_paths():
        blocks, found = parse_blocks(path.read_bytes().decode("utf-8-sig"))
        problems += [f"{_rel(path)}: {problem}" for problem in found]
        for name, body in blocks.items():
            copies.setdefault(name, {})[_rel(path)] = body
    return copies, problems


COPIES, STRUCTURE_PROBLEMS = _collect()
REVIEW_NAMES = sorted(name for name in COPIES if name.startswith(_REVIEW_PREFIX))


def test_every_begin_has_its_end():
    assert STRUCTURE_PROBLEMS == []


def test_every_skill_carries_a_professional_review_block():
    skills = {path.relative_to(SKILLS).parts[0] for path in _script_paths()}
    with_block = {Path(file).parts[1] for name in REVIEW_NAMES for file in COPIES[name]}
    assert skills and skills <= with_block, f"Skills sin bloque {_REVIEW_PREFIX}*: {sorted(skills - with_block)}"


@pytest.mark.parametrize("name", sorted(COPIES))
def test_copies_of_each_block_are_identical(name):
    report = block_differences(name, COPIES[name])
    assert report == [], f"copias distintas del bloque common:{name}:\n" + "\n".join(report)


@pytest.mark.parametrize("name", REVIEW_NAMES)
def test_review_block_matches_policy(name):
    problems = [f"{file}: {p}" for file, body in sorted(COPIES[name].items()) for p in policy_problems(name, body)]
    assert problems == []


def test_review_block_uses_an_admitted_variant():
    variants = {file: frozenset(read_constants(body)[0]) for file, body in COPIES.get(_REVIEW_PREFIX, {}).items()}
    assert variant_problems(variants) == []


# --- Controles sintéticos: la prueba detecta lo que debe detectar --------------------------------

_DEMO = "# BEGIN common:demo\nX = 1\nY = 2\n# END common:demo\n"


def test_synthetic_altered_copy_is_detected():
    altered = _DEMO.replace("Y = 2", "Y = 3")
    report = differences({"a.py": parse_blocks(_DEMO)[0]["demo"], "b.py": parse_blocks(altered)[0]["demo"]})
    assert len(report) == 1 and "-Y = 2" in report[0] and "+Y = 3" in report[0]
    same = {"a.py": parse_blocks(_DEMO)[0]["demo"], "b.py": parse_blocks(_DEMO)[0]["demo"]}
    assert differences(same) == []


def test_synthetic_only_line_endings_are_normalized():
    assert parse_blocks(_DEMO.replace("\n", "\r\n")) == parse_blocks(_DEMO)
    assert parse_blocks(_DEMO.replace("X = 1", "X = 1 "))[0] != parse_blocks(_DEMO)[0]


@pytest.mark.parametrize("text, fragment", [
    ("# BEGIN common:demo\nX = 1\n", "sin END"),
    ("X = 1\n# END common:demo\n", "sin BEGIN"),
    ("# BEGIN common:a\nX = 1\n# END common:b\n", "no coincide"),
    ("# BEGIN common:a\n# BEGIN common:b\n# END common:b\n", "sin END"),
])
def test_synthetic_unbalanced_markers_are_detected(text, fragment):
    assert any(fragment in problem for problem in parse_blocks(text)[1])
    assert parse_blocks(_DEMO)[1] == []


def test_synthetic_policy_mismatch_is_detected():
    warning = f"{_WARNING} = {policy.PROFESSIONAL_REVIEW_WARNING!r}\n"
    note = f"{_NOTE} = {policy.PROPRIETARY_DEPENDENCY_NOTE!r}\n"
    assert policy_problems(_REVIEW_PREFIX, warning) == []
    assert policy_problems(_REVIEW_PREFIX, warning + note) == []
    assert policy_problems(_REVIEW_PREFIX, warning.replace("ADVERTENCIA", "AVISO")) != []
    assert policy_problems(_REVIEW_PREFIX, warning + note.replace("NOTA", "AVISO")) != []
    assert policy_problems(_REVIEW_PREFIX, "X = 1\n") != []


def test_synthetic_altered_constant_in_one_copy_is_detected_and_short_variant_is_not_an_error():
    warning = f"{_WARNING} = (\n    {policy.PROFESSIONAL_REVIEW_WARNING!r}\n)\n"
    note = f"\n{_NOTE} = (\n    {policy.PROPRIETARY_DEPENDENCY_NOTE!r}\n)\n"
    long_copies = {writer: warning + note for writer in GUIDE_WRITERS}

    # Variante corta junto a la larga: cada constante coincide donde aparece, no hay error.
    mixed = {**long_copies, "analyze_monolith.py": warning}
    assert block_differences(_REVIEW_PREFIX, mixed) == []
    mixed_variants = {file: frozenset(read_constants(body)[0]) for file, body in mixed.items()}
    assert variant_problems(mixed_variants) == []

    # Una constante alterada en una sola copia se detecta, sea la de la variante corta o la larga.
    for altered_file, altered_body in (
        ("analyze_monolith.py", warning.replace("ADVERTENCIA", "AVISO")),
        ("generate_uploads.py", warning + note.replace("NOTA", "AVISO")),
    ):
        report = block_differences(_REVIEW_PREFIX, {**mixed, altered_file: altered_body})
        assert len(report) == 1 and altered_file in report[0], report
        assert "AVISO" in report[0]

    # Una variante fuera de las dos admitidas y un escritor de guías sin la nota sí son errores.
    only_note = {**long_copies, "analyze_monolith.py": note.lstrip()}
    assert variant_problems({f: frozenset(read_constants(b)[0]) for f, b in only_note.items()}) != []
    guide_without_note = {**mixed, "generate_persistence.py": warning}
    assert any("R28.5" in p for p in variant_problems(
        {f: frozenset(read_constants(b)[0]) for f, b in guide_without_note.items()}))
