"""
La documentación de cada Skill dice lo que el Skill hace (R5.3, R29.1, R29.2; Property 8).

**Property 8: La salida declarada es igual a la salida creada.** Para cada Skill registrado, el
conjunto de rutas que su `SKILL.md` declara como salida es igual al conjunto de archivos que el
script crea con sus argumentos estándar: toda ruta declarada existe tras la ejecución y toda ruta
creada figura en el `SKILL.md`. El `README.md` solo puede declarar salidas reales. Ambos documentos
declaran las restricciones de compatibilidad del anteproyecto (ALC-X, ETI-2).

Dónde se leen las salidas declaradas:
  - `SKILL.md`: la sección «Output generado» (con sus subsecciones).
  - `README.md`: las secciones «Output», «Output generado», «Salida», «Archivos generados»,
    «Infraestructura generada» y «¿Qué genera este Skill?». Si el README no tiene ninguna, no
    declara salidas y esa parte de la prueba no tiene nada que contradecir.

Cómo se leen las rutas declaradas (en la sección, fuera de bloques de código y dentro de ellos):
  - árbol con `├──`, `└──` y `│` (4 caracteres por nivel); la línea sin marcador es la raíz
    (`<output_dir>/`) y no cuenta; una carpeta sin hijos en el árbol declara todo lo que contiene;
  - rutas separadas por espacios, con llaves (`presigned-function/{a.py,b.txt}`);
  - elementos de lista o de tabla cuyo primer texto entre comillas invertidas es una ruta
    (`- **`migration-manifest.json`**: ...`).
  `<k>`, `<modulo>` y `*` sustituyen a una parte variable del nombre. Se ignoran los comentarios
  (`# ...`), las notas entre paréntesis y las líneas de comandos.

Las restricciones de compatibilidad (R29.2) se reconocen con las expresiones de `RESTRICTIONS`,
sobre el texto sin acentos ni mayúsculas.
"""
import re
from dataclasses import dataclass
from typing import Dict, Iterator, List, Pattern, Tuple

import pytest

from _test_support.markdown_text import fold, is_fence, markdown_sections
from _test_support.skill_registry import gated_params

# ---------------------------------------------------------------------------
# Rutas declaradas
# ---------------------------------------------------------------------------

_PLACEHOLDER = re.compile(r"<[^<>\n]*>")
_VARIABLE = "\x00"            # marca interna de «parte variable del nombre»
_TREE_LINE = re.compile(r"^([\s│|]*)[├└]──\s*(\S+)")
_LIST_OR_TABLE_PATH = re.compile(r"^\s*(?:[-*+]|\d+\.|\|)\s*\**`([^`\n]+)`")
_COMMAND_LINE = re.compile(r"^\s*(\$|>|python\b|pip\b|aws\b|sam\b|cd\b)")
_PATH_CHARS = re.compile(r"^[\w.\-*/\x00]+$")


@dataclass(frozen=True)
class Declared:
    """Una ruta declarada como salida: un archivo, o una carpeta (todo lo que contiene)."""
    text: str
    regex: Pattern
    is_dir: bool

    def matches(self, path: str) -> bool:
        return self.regex.fullmatch(path) is not None


def make_declared(path: str, is_dir: bool = False) -> Declared:
    """Declara una ruta; `\\x00` y `*` valen por una parte variable del nombre."""
    path = path.rstrip("/")
    parts = path.split(_VARIABLE)
    body = "[^/]+".join("[^/]*".join(re.escape(piece) for piece in part.split("*")) for part in parts)
    shown = path.replace(_VARIABLE, "<…>") + ("/" if is_dir else "")
    return Declared(shown, re.compile(body + (r"/.+" if is_dir else "")), is_dir)


def expand_braces(token: str) -> List[str]:
    """`a/{b,c}.py` -> `a/b.py`, `a/c.py`."""
    match = re.search(r"\{([^{}]*)\}", token)
    if not match:
        return [token]
    return [expanded for option in match.group(1).split(",")
            for expanded in expand_braces(token[:match.start()] + option + token[match.end():])]


def _clean(line: str) -> str:
    line = _PLACEHOLDER.sub(_VARIABLE, line)
    line = re.sub(r"\([^)]*\)", "", line)       # notas entre paréntesis
    line = re.sub(r"\s+#.*$", "", line)          # comentarios al final de la línea
    return line.rstrip()


def _is_path(token: str) -> bool:
    """Una ruta tiene extensión en su último elemento o termina en `/`; la raíz `<output_dir>/` no cuenta."""
    if not token or not _PATH_CHARS.match(token) or token.strip("/") == _VARIABLE:
        return False
    return token.endswith("/") or re.search(r"\.\w+$", token.rsplit("/", 1)[-1]) is not None


def _declared_from_token(token: str) -> Iterator[Declared]:
    token = token.strip("`'\"*,;")
    token = token[2:] if token.startswith("./") else token
    for expanded in expand_braces(_clean(token)):
        if _is_path(expanded):
            yield make_declared(expanded, is_dir=expanded.endswith("/"))


def _tree_declared(lines: List[str]) -> Iterator[Declared]:
    entries: List[Tuple[Tuple[str, ...], bool]] = []
    stack: List[str] = []
    for line in lines:
        match = _TREE_LINE.match(line)
        if not match:
            continue                              # la raíz y cualquier otra línea
        depth = len(match.group(1)) // 4
        name = match.group(2)
        stack = stack[:depth] + [name.rstrip("/")]
        entries.append((tuple(stack), name.endswith("/")))
    for position, (parts, is_dir) in enumerate(entries):
        has_children = any(later[:len(parts)] == parts and len(later) > len(parts)
                           for later, _ in entries[position + 1:])
        if is_dir and has_children:
            continue
        yield from _declared_from_token("/".join(parts) + ("/" if is_dir else ""))


def _flat_declared(lines: List[str]) -> Iterator[Declared]:
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#") or _COMMAND_LINE.match(line):
            continue
        for token in line.split():
            yield from _declared_from_token(token)


def declared_outputs(section: str) -> List[Declared]:
    """Rutas de salida que declara el texto de una sección (ver la descripción del módulo)."""
    block_lines: List[List[str]] = []
    prose_lines: List[str] = []
    in_fence = False
    for line in section.replace("\r\n", "\n").split("\n"):
        if is_fence(line):
            in_fence = not in_fence
            if in_fence:
                block_lines.append([])
        elif in_fence:
            block_lines[-1].append(_clean(line))
        else:
            prose_lines.append(line)

    found: List[Declared] = []
    for lines in block_lines:
        is_tree = any("├──" in line or "└──" in line for line in lines)
        found.extend(_tree_declared(lines) if is_tree else _flat_declared(lines))
    for line in prose_lines:
        match = _LIST_OR_TABLE_PATH.match(line)
        if match:
            found.extend(_declared_from_token(match.group(1)))

    unique: Dict[Tuple[str, bool], Declared] = {}
    for declared in found:
        unique.setdefault((declared.text, declared.is_dir), declared)
    return list(unique.values())


def compare_outputs(declared: List[Declared], created: List[str]) -> Tuple[List[str], List[str]]:
    """(creadas que no figuran en lo declarado, declaradas que no se crean)."""
    undeclared = sorted(path for path in created if not any(item.matches(path) for item in declared))
    missing = sorted(item.text for item in declared if not any(item.matches(path) for path in created))
    return undeclared, missing


# ---------------------------------------------------------------------------
# Restricciones de compatibilidad (R29.2, ALC-X, ETI-2)
# ---------------------------------------------------------------------------

#: Expresiones sobre el texto sin acentos ni mayúsculas. Cada una exige la restricción en una frase.
RESTRICTIONS: Dict[str, Pattern] = {
    "solo monolitos Python con Flask y SQLAlchemy": re.compile(
        r"\bsolo\b[^.]{0,60}\bpython\b[^.]{0,40}\bflask\b[^.]{0,40}\bsqlalchemy\b"),
    "solo AWS": re.compile(r"\bsolo\b[^.]{0,40}\baws\b"),
    "sin refactorizar la lógica de negocio": re.compile(
        r"\b(sin|no)\b[^.]{0,50}\brefactoriz\w*[^.]{0,40}\blogica de negocio\b"),
    "sin migrar datos de producción": re.compile(
        r"\b(sin|no)\b[^.]{0,40}\b(migrar|migra\w*|migracion)\b[^.]{0,30}\bdatos\b[^.]{0,20}\bproduccion\b"),
}


def missing_restrictions(text: str) -> List[str]:
    """Restricciones de compatibilidad que el texto no declara."""
    folded = fold(text)
    return [name for name, pattern in RESTRICTIONS.items() if not pattern.search(folded)]


# ---------------------------------------------------------------------------
# Pruebas sobre cada Skill registrado
# ---------------------------------------------------------------------------

SKILL_MD_OUTPUT_SECTION = r"output generado"
README_OUTPUT_SECTIONS = (r"output( generado)?|salidas?|archivos generados|infraestructura generada"
                          r"|que genera este skill")


def _read(path) -> str:
    return path.read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("entry", gated_params())
def test_skill_md_declares_exactly_the_paths_the_script_creates(entry, standard_run):
    """**Validates: Requirements 5.3, 29.1** (Property 8)"""
    if entry is None:
        return
    run = standard_run(entry)
    sections = markdown_sections(_read(entry.skill_dir / "SKILL.md"), SKILL_MD_OUTPUT_SECTION)
    assert sections, f"{entry.folder}: SKILL.md no tiene la sección «Output generado»"
    declared = declared_outputs("\n".join(sections))
    assert declared, f"{entry.folder}: «Output generado» no declara ninguna ruta"

    undeclared, missing = compare_outputs(declared, run.files)
    assert missing == [], f"{entry.folder}: SKILL.md declara rutas que el script no crea: {missing}"
    assert undeclared == [], f"{entry.folder}: el script crea rutas que SKILL.md no declara: {undeclared}"


@pytest.mark.parametrize("entry", gated_params())
def test_readme_declares_only_outputs_the_script_creates(entry, standard_run):
    """**Validates: Requirements 5.3, 29.1** (Property 8)"""
    if entry is None:
        return
    run = standard_run(entry)
    sections = markdown_sections(_read(entry.skill_dir / "README.md"), README_OUTPUT_SECTIONS)
    _, missing = compare_outputs(declared_outputs("\n".join(sections)), run.files)
    assert missing == [], f"{entry.folder}: README.md declara salidas que el script no crea: {missing}"


@pytest.mark.parametrize("entry", gated_params())
def test_skill_md_and_readme_declare_the_compatibility_restrictions(entry):
    """**Validates: Requirements 29.2**"""
    if entry is None:
        return
    absent = {document: missing_restrictions(_read(entry.skill_dir / document))
              for document in ("SKILL.md", "README.md")}
    assert {document: names for document, names in absent.items() if names} == {}, (
        f"{entry.folder}: faltan restricciones de compatibilidad en la documentación")


# ---------------------------------------------------------------------------
# El lector de rutas declaradas y el reconocimiento de restricciones, con textos mínimos
# ---------------------------------------------------------------------------

TREE = """\
### Estructura de directorios

```
<output_dir>/
├── template-vpc.yaml              # CloudFormation: VPC + networking
├── db-layer/                      # Lambda Layer con modelos adaptados
│   ├── python/
│   │   ├── sqlalchemy/           # SQLAlchemy 2.x
│   │   └── app/
│   │       └── models/           # Modelos adaptados
│   └── requirements.txt
├── alembic/
│   └── versions/
│       └── 0001_initial.py
└── DEPLOYMENT_GUIDE.md
```
"""


def _texts(section: str) -> List[str]:
    return sorted(item.text for item in declared_outputs(section))


def test_a_tree_declares_its_files_and_the_directories_without_children():
    assert _texts(TREE) == sorted([
        "template-vpc.yaml", "db-layer/requirements.txt", "alembic/versions/0001_initial.py",
        "DEPLOYMENT_GUIDE.md", "db-layer/python/sqlalchemy/", "db-layer/python/app/models/",
    ])


def test_a_flat_list_supports_braces_placeholders_notes_and_comments():
    section = (
        "```\n"
        "template-vpc.yaml  template-rds.yaml  DEPLOYMENT_GUIDE.md\n"
        "db-layer/models/<un módulo por archivo de modelos>.py  db-layer/connection.py\n"
        "authorizer/{lambda_function.py,requirements.txt}\n"
        "phases/template-api-phase-<k>.yaml            (k = 1..N, N = número de fases)\n"
        "# un comentario\n"
        "python <SKILL_DIR>/scripts/generate.py --manifest x.json\n"
        "```\n")
    assert _texts(section) == sorted([
        "template-vpc.yaml", "template-rds.yaml", "DEPLOYMENT_GUIDE.md",
        "db-layer/models/<…>.py", "db-layer/connection.py",
        "authorizer/lambda_function.py", "authorizer/requirements.txt",
        "phases/template-api-phase-<…>.yaml",
    ])


def test_list_items_and_table_rows_declare_the_first_quoted_path():
    section = ("- **`migration-manifest.json`**: archivo JSON con sangría de 2 espacios\n"
               "- Usa `--output` para elegir la ruta\n"
               "| `template-s3.yaml` | S3 |\n"
               "1. `MIGRATION_GUIDE.md`: guía\n")
    assert _texts(section) == ["MIGRATION_GUIDE.md", "migration-manifest.json", "template-s3.yaml"]


def test_declared_paths_and_created_files_are_compared_in_both_directions():
    declared = declared_outputs(TREE + "\n- `phases/template-api-phase-<k>.yaml`\n")
    created = ["template-vpc.yaml", "db-layer/requirements.txt", "alembic/versions/0001_initial.py",
               "DEPLOYMENT_GUIDE.md", "db-layer/python/sqlalchemy/six.py", "db-layer/python/app/models/user.py",
               "phases/template-api-phase-1.yaml", "phases/template-api-phase-2.yaml"]
    assert compare_outputs(declared, created) == ([], [])

    undeclared, missing = compare_outputs(declared, created[:-2] + ["MIGRATION_NOTES.md"])
    assert undeclared == ["MIGRATION_NOTES.md"]
    assert missing == ["phases/template-api-phase-<…>.yaml"]


def test_a_directory_with_no_files_inside_is_reported_as_missing():
    undeclared, missing = compare_outputs(declared_outputs(TREE), ["template-vpc.yaml"])
    assert "db-layer/python/sqlalchemy/" in missing and undeclared == []


def test_sections_include_subsections_and_ignore_headings_inside_code():
    markdown = (
        "# Skill\n"
        "## Prerrequisitos\n- Python\n"
        "## 📦 Output generado\n"
        "### Estructura\n```\n# esto no es un encabezado\n<out>/\n└── a.json\n```\n"
        "## Limitaciones\ntexto\n")
    sections = markdown_sections(markdown, r"output generado")
    assert len(sections) == 1
    assert "### Estructura" in sections[0] and "Limitaciones" not in sections[0]
    assert _texts(sections[0]) == ["a.json"]


@pytest.mark.parametrize("sentence", [
    "Solo monolitos Python con Flask y SQLAlchemy.",
    "Este Skill solo analiza aplicaciones Python que usan Flask y SQLAlchemy.",
    "Solo genera infraestructura para AWS.",
    "Solo AWS: no hay plantillas para otros proveedores.",
    "No refactoriza automáticamente la lógica de negocio.",
    "Sin refactorización automática de la lógica de negocio.",
    "No migra datos de producción.",
    "Sin migración de datos en producción.",
])
def test_each_compatibility_restriction_is_recognised(sentence):
    recognised = [name for name, pattern in RESTRICTIONS.items() if pattern.search(fold(sentence))]
    assert len(recognised) == 1, (sentence, recognised)


def test_all_four_restrictions_missing_from_a_text_that_declares_none():
    assert len(missing_restrictions("Genera plantillas para migrar a la nube. Compatible con Python.")) == 4
    complete = ("Solo monolitos Python con Flask y SQLAlchemy. Solo AWS. "
                "Sin refactorización de la lógica de negocio. Sin migración de datos en producción.")
    assert missing_restrictions(complete) == []
