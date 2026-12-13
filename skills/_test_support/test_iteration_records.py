"""
Formato del Registro_Iteración (R25.3, R25.6): un archivo por Skill, `docs/ITERACION_SKILL_0N.md`,
que lista cada defecto hallado, su corrección, la prueba que falla antes y pasa después, y la
cláusula del anteproyecto o el requisito de este spec que motivó el cambio.

Formato obligatorio (el nombre y el orden de las cuatro columnas no cambian):

    # Registro de iteración: Skill 0N (nombre)

    ## Decisiones aplicadas
    - P-14: valor por defecto confirmado por Luis (una línea por decisión que afecta al Skill).

    ## Línea base de la suite           <- opcional; el formato no la exige
    ...

    ## Defectos y correcciones
    | Defecto o brecha | Corrección | Prueba (falla antes, pasa después) | Cláusula o requisito |
    |------------------|------------|------------------------------------|----------------------|
    | ...              | ...        | ...                                | R1.5; FAS-3          |

Reglas que verifica esta prueba en cada `docs/ITERACION_SKILL_0N.md` que exista:
  1. hay un encabezado "Decisiones aplicadas" con contenido;
  2. hay una tabla con exactamente esas cuatro columnas, en ese orden;
  3. cada fila tiene las cuatro celdas con contenido;
  4. la última columna cita un requisito `R<n>` (por ejemplo `R25.6`) o una cláusula del
     anteproyecto del Glosario (OG, OE1 a OE4, ALC-T, ALC-X, ALC-S, PLA, RES, MAR, ETI,
     FAS-1 a FAS-4, MET-1 a MET-3).

Una tabla sin filas es válida: el archivo se crea al abrir la iteración y las filas se añaden
conforme se detectan los defectos. Si todavía no existe ningún registro, la prueba pasa.
"""
import re
import unicodedata
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"

DECISIONS_HEADING = "decisiones aplicadas"
COLUMNS = (
    "defecto o brecha",
    "correccion",
    "prueba (falla antes, pasa despues)",
    "clausula o requisito",
)
# `R25.6`, `R19`; o una cláusula del Glosario del spec (sensible a mayúsculas: `res` no cuenta).
CLAUSE = re.compile(
    r"\bR\d+(?:\.\d+)?\b"
    r"|\b(?:OG|OE[1-4]|ALC-[TXS]|PLA|RES|MAR|ETI|FAS-[1-4]|MET-[1-3])\b"
)


def _norm(text):
    """Minúsculas, sin acentos, sin marcas de formato y con espacios colapsados."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("`", "").replace("*", "")
    return re.sub(r"\s+", " ", text).strip().lower()


def _tables(text):
    """Tablas markdown como (encabezado, filas). Se descarta la fila separadora `|---|---|`."""
    blocks, block = [], []
    for line in text.splitlines() + [""]:
        stripped = line.strip()
        if stripped.startswith("|"):
            body = stripped[1:]
            if body.endswith("|"):
                body = body[:-1]
            block.append([cell.strip() for cell in body.split("|")])
        elif block:
            blocks.append(block)
            block = []
    return [
        (b[0], [r for r in b[1:] if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)])
        for b in blocks
    ]


def _heading_body(text, title):
    """Cuerpo de la sección cuyo encabezado normalizado es `title`, o None si no existe.
    Termina en el siguiente encabezado del mismo nivel o de uno superior."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match and _norm(match.group(2)).rstrip(":") == title:
            level, body = len(match.group(1)), []
            for nxt in lines[i + 1:]:
                other = re.match(r"^(#{1,6})\s+", nxt)
                if other and len(other.group(1)) <= level:
                    break
                body.append(nxt)
            return "\n".join(body).strip()
    return None


def cites_clause(cell):
    return CLAUSE.search(cell) is not None


def record_problems(text):
    """Lista de incumplimientos del formato del Registro_Iteración en `text` (vacía si es válido)."""
    problems = []
    body = _heading_body(text, DECISIONS_HEADING)
    if body is None:
        problems.append("falta el encabezado 'Decisiones aplicadas'")
    elif not body:
        problems.append("la sección 'Decisiones aplicadas' está vacía")

    tables = [t for t in _tables(text) if t[0] and _norm(t[0][0]).startswith("defecto")]
    if not tables:
        problems.append("falta la tabla con la columna 'Defecto o brecha'")
    for header, rows in tables:
        if tuple(_norm(c) for c in header) != COLUMNS:
            problems.append(
                f"las columnas deben ser {' | '.join(COLUMNS)}; hay {' | '.join(_norm(c) for c in header)}"
            )
            continue
        for n, cells in enumerate(rows, start=1):
            label = f"fila {n} ({cells[0][:40]!r})" if cells else f"fila {n}"
            if len(cells) != len(COLUMNS):
                problems.append(f"{label}: tiene {len(cells)} celdas y debe tener {len(COLUMNS)}")
                continue
            for name, cell in zip(COLUMNS, cells):
                if not cell:
                    problems.append(f"{label}: la celda '{name}' está vacía")
            if cells[-1] and not cites_clause(cells[-1]):
                problems.append(
                    f"{label}: la última columna debe citar un R<n> o una cláusula del anteproyecto "
                    f"(OG, OE1-4, ALC-T/X/S, PLA, RES, MAR, ETI, FAS-1-4, MET-1-3); dice {cells[-1]!r}"
                )
    return problems


def validate_file(path):
    return record_problems(path.read_text(encoding="utf-8-sig"))


# --- Registros del repositorio ----------------------------------------------------------------

def test_existing_iteration_records_follow_the_format():
    """Hoy puede no existir ninguno (cada Skill crea el suyo): entonces no hay nada que validar."""
    failures = {}
    for path in sorted(DOCS.glob("ITERACION_SKILL_0[1-5].md")):
        problems = validate_file(path)
        if problems:
            failures[path.name] = problems
    assert not failures, "\n".join(f"{n}: {p}" for n, ps in failures.items() for p in ps)


# --- Comprobación del verificador con un registro de ejemplo ----------------------------------

EXAMPLE = """\
# Registro de iteración: Skill 01 (analizador)

## Decisiones aplicadas

- P-14: secuencia por acoplamiento con desempate por nombre.

## Defectos y correcciones

| Defecto o brecha | Corrección | Prueba (falla antes, pasa después) | Cláusula o requisito |
|------------------|------------|------------------------------------|----------------------|
| Falta `recommended_pattern` en cada endpoint | Se añade la regla por complejidad | `test_recommended_pattern.py::test_rule` | R3.2; OE3 |
| Orden de la secuencia depende del descubrimiento | Desempate por nombre de módulo | `test_sequence.py::test_tie_break` | R1.5 |
"""


def test_example_record_is_valid(tmp_path):
    path = tmp_path / "ITERACION_SKILL_01.md"
    path.write_text(EXAMPLE, encoding="utf-8")
    assert validate_file(path) == []


def test_record_with_an_empty_table_is_valid(tmp_path):
    header_only = EXAMPLE.split("| Falta")[0]
    path = tmp_path / "ITERACION_SKILL_02.md"
    path.write_text(header_only, encoding="utf-8")
    assert validate_file(path) == []


@pytest.mark.parametrize(
    "mutate, expected",
    [
        (lambda t: t.replace("## Decisiones aplicadas", "## Notas"), "Decisiones aplicadas"),
        (lambda t: t.replace("- P-14: secuencia por acoplamiento con desempate por nombre.\n", ""), "vacía"),
        (lambda t: t.replace("| Corrección |", "| Arreglo |"), "las columnas deben ser"),
        (lambda t: t.replace(" (falla antes, pasa después)", ""), "las columnas deben ser"),
        (lambda t: t.replace("| R3.2; OE3 |", "| pendiente de revisar |"), "última columna"),
        (lambda t: t.replace("| R1.5 |", "| res |"), "última columna"),
        (lambda t: t.replace("| Desempate por nombre de módulo |", "|  |"), "vacía"),
        (lambda t: t.replace("| R1.5 |", "| R1.5 | sobra |"), "celdas"),
        (lambda t: t.split("| Defecto")[0], "falta la tabla"),
    ],
    ids=[
        "sin-decisiones-aplicadas",
        "decisiones-vacias",
        "columna-renombrada",
        "columna-sin-falla-antes",
        "clausula-ausente",
        "clausula-en-minusculas",
        "celda-vacia",
        "celda-de-mas",
        "sin-tabla",
    ],
)
def test_format_violations_are_reported(tmp_path, mutate, expected):
    path = tmp_path / "ITERACION_SKILL_03.md"
    mutated = mutate(EXAMPLE)
    assert mutated != EXAMPLE
    path.write_text(mutated, encoding="utf-8")
    problems = validate_file(path)
    assert problems, "el formato inválido pasó sin avisos"
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize(
    "cell",
    ["R25.6", "R19", "FAS-3", "OE3; ETI", "ALC-X (sin refactorización)", "MET-1 a MET-3", "PLA", "OG"],
)
def test_clause_column_accepts_requirements_and_anteproyecto_clauses(cell):
    assert cites_clause(cell)


@pytest.mark.parametrize("cell", ["", "pendiente", "ver anteproyecto", "res", "FAS-5", "OE5", "R", "PR2"])
def test_clause_column_rejects_text_without_a_citation(cell):
    assert not cites_clause(cell)
