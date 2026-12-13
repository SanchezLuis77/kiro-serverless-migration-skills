"""
Registro de las sesiones de prueba en Kiro IDE (FAS-3, R25.4) y de la sesión T3 (R23.4).

Solo Luis ejecuta Kiro (S-8), así que el repositorio trae dos plantillas cuyas celdas llevan
`PENDIENTE (acción del usuario)`:

  - docs/SESIONES_KIRO.md: una fila por Skill (01 a 05) con fecha, versión de Kiro, prompt,
    activación, archivos producidos y transcripción o captura.
  - experiment/treatment-3/SESSION_RECORD.md: versión de Kiro, fecha, prompt, Skills activados
    y archivos producidos de la sesión T3.

La ESTRUCTURA se comprueba siempre, de modo que la suite normal no se rompe mientras la
evidencia falta. Con `REQUIRE_USER_EVIDENCE=1` (puerta final) se exige además que ninguna
celda de la tabla ni ninguna de las cinco secciones obligatorias conserve `PENDIENTE`:

    $env:REQUIRE_USER_EVIDENCE="1"; python -m pytest skills/_test_support/test_kiro_sessions_record.py -q
"""
import os
import re
import unicodedata
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SESIONES = REPO / "docs" / "SESIONES_KIRO.md"
SESSION_RECORD = REPO / "experiment" / "treatment-3" / "SESSION_RECORD.md"

PENDING = "PENDIENTE"
REQUIRE_USER_EVIDENCE = os.environ.get("REQUIRE_USER_EVIDENCE") == "1"

# Una fila por carpeta `skills/skill-0N-*` (R24.6 fija que son exactamente cinco).
SKILLS = sorted(p.name for p in (REPO / "skills").glob("skill-0[1-5]-*") if p.is_dir())
SKILL_ID = re.compile(r"skill-0[1-5]-[a-z0-9-]+")

# Columnas de datos de SESIONES_KIRO.md (la primera columna es el identificador del Skill).
SESSION_COLUMNS = (
    "fecha",
    "version de kiro",
    "prompt",
    "activacion",
    "archivos producidos",
    "transcripcion o captura",
)
# Secciones obligatorias de SESSION_RECORD.md (R23.4).
RECORD_SECTIONS = (
    "version de kiro",
    "fecha",
    "prompt",
    "skills activados",
    "archivos producidos",
)


def _norm(text):
    """Minúsculas, sin acentos, sin marcas de formato y con espacios colapsados."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("`", "").replace("*", "")
    return re.sub(r"\s+", " ", text).strip().lower()


def _read(path):
    return path.read_text(encoding="utf-8-sig")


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
    tables = []
    for b in blocks:
        rows = [r for r in b[1:] if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]
        tables.append((b[0], rows))
    return tables


def _sessions_table(text):
    return next(((h, r) for h, r in _tables(text) if any("fecha" in _norm(c) for c in h)), None)


def sessions_problems(text):
    """Problemas de estructura de SESIONES_KIRO.md: columnas, una fila por Skill y campos presentes."""
    table = _sessions_table(text)
    if table is None:
        return ["no hay una tabla con la columna 'Fecha'"]
    header, rows = table
    problems = []
    if not header or not _norm(header[0]).startswith("skill"):
        problems.append("la primera columna debe identificar el Skill ('Skill')")
    normalized = [_norm(c) for c in header]
    for column in SESSION_COLUMNS:
        if not any(h.startswith(column) for h in normalized):
            problems.append(f"falta la columna '{column}'")
    seen = []
    for cells in rows:
        match = SKILL_ID.search(cells[0]) if cells else None
        if match is None:
            problems.append(f"fila sin identificador de Skill: {cells[:1]}")
            continue
        skill = match.group(0)
        seen.append(skill)
        if len(cells) != len(header):
            problems.append(f"{skill}: tiene {len(cells)} celdas y el encabezado {len(header)}")
        for name, cell in zip(header[1:], cells[1:]):
            if not cell:
                problems.append(f"{skill}: la celda '{name}' está vacía")
    for skill in SKILLS:
        count = seen.count(skill)
        if count != 1:
            problems.append(f"{skill}: debe haber exactamente una fila y hay {count}")
    for skill in sorted(set(seen) - set(SKILLS)):
        problems.append(f"{skill}: fila de un Skill que no existe en skills/")
    return problems


def sessions_pending(text):
    """Celdas de SESIONES_KIRO.md que conservan `PENDIENTE`, como 'skill: columna'."""
    table = _sessions_table(text)
    if table is None:
        return []
    header, rows = table
    pending = []
    for cells in rows:
        for name, cell in zip(header[1:], cells[1:]):
            if PENDING in cell:
                pending.append(f"{cells[0]}: {name}")
    return pending


def _sections(text):
    """Secciones `## titulo` de SESSION_RECORD.md como [(titulo normalizado, cuerpo)]."""
    sections, title, body = [], None, []
    for line in text.splitlines():
        match = re.match(r"^##\s+(.+?)\s*$", line)
        if match:
            if title is not None:
                sections.append((title, "\n".join(body).strip()))
            title, body = _norm(match.group(1)), []
        elif title is not None:
            body.append(line)
    if title is not None:
        sections.append((title, "\n".join(body).strip()))
    return sections


def _required_sections(text):
    """{campo obligatorio: [cuerpos]} para cada sección de RECORD_SECTIONS."""
    sections = _sections(text)
    return {
        field: [body for title, body in sections if title.startswith(field)]
        for field in RECORD_SECTIONS
    }


def record_problems(text):
    """Problemas de estructura de SESSION_RECORD.md: cada campo obligatorio, una vez y con contenido."""
    problems = []
    for field, bodies in _required_sections(text).items():
        if len(bodies) != 1:
            problems.append(f"'{field}': debe haber exactamente una sección y hay {len(bodies)}")
        elif not bodies[0]:
            problems.append(f"'{field}': la sección está vacía")
    return problems


def record_pending(text):
    """Secciones obligatorias de SESSION_RECORD.md que conservan `PENDIENTE`."""
    return [
        field
        for field, bodies in _required_sections(text).items()
        if any(PENDING in body for body in bodies)
    ]


# --- Datos sintéticos -------------------------------------------------------------------------

_HEADER = (
    "| Skill | Fecha | Versión de Kiro | Prompt | Activación (automática o `/<skill>`) "
    "| Archivos producidos | Transcripción o captura |\n"
    "|---|---|---|---|---|---|---|\n"
)


def _row(skill, value):
    return f"| {skill} | " + " | ".join([value] * len(SESSION_COLUMNS)) + " |\n"


def _sessions_text(value="dato", skills=None, header=_HEADER):
    return "# Sesiones\n\nTexto previo.\n\n" + header + "".join(
        _row(s, value) for s in (SKILLS if skills is None else skills)
    )


def _record_text(value="dato", fields=RECORD_SECTIONS):
    return "# Sesión T3\n\nIntroducción.\n\n" + "".join(
        f"## {field.capitalize()}\n\n{value}\n\n" for field in fields
    )


# --- Plantillas del repositorio ---------------------------------------------------------------

def test_there_is_one_skill_folder_per_session_row():
    assert len(SKILLS) == 5, SKILLS


def test_sessions_template_has_one_row_per_skill_and_all_fields():
    assert SESIONES.is_file(), f"falta {SESIONES.relative_to(REPO)}"
    assert sessions_problems(_read(SESIONES)) == []


def test_session_record_template_has_all_required_sections():
    assert SESSION_RECORD.is_file(), f"falta {SESSION_RECORD.relative_to(REPO)}"
    assert record_problems(_read(SESSION_RECORD)) == []


def test_user_evidence_is_complete_when_required():
    """Puerta final: con REQUIRE_USER_EVIDENCE=1 ninguna celda ni sección conserva PENDIENTE."""
    pending = sessions_pending(_read(SESIONES)) + record_pending(_read(SESSION_RECORD))
    if REQUIRE_USER_EVIDENCE:
        assert not pending, (
            f"faltan {len(pending)} datos que solo Luis puede aportar (FAS-3, R23.4, R25.4); "
            f"primeros: {pending[:5]}"
        )


# --- Comprobación de los verificadores con datos sintéticos -----------------------------------

def test_a_complete_sessions_table_has_no_problems_and_nothing_pending():
    text = _sessions_text()
    assert sessions_problems(text) == []
    assert sessions_pending(text) == []


def test_a_placeholder_cell_is_structurally_valid_but_pending():
    text = _sessions_text(value="PENDIENTE (acción del usuario)")
    assert sessions_problems(text) == []
    assert len(sessions_pending(text)) == len(SKILLS) * len(SESSION_COLUMNS)


def test_sessions_structure_detects_missing_row_empty_cell_and_missing_column():
    missing_row = _sessions_text(skills=SKILLS[:-1])
    assert any(SKILLS[-1] in p for p in sessions_problems(missing_row))

    duplicated = _sessions_text(skills=SKILLS + SKILLS[:1])
    assert any(SKILLS[0] in p and "2" in p for p in sessions_problems(duplicated))

    empty_cell = _sessions_text().replace("| dato |", "|  |", 1)
    assert any("vacía" in p for p in sessions_problems(empty_cell))

    no_prompt_column = _sessions_text(header=_HEADER.replace("| Prompt ", "| Texto "))
    assert any("prompt" in p for p in sessions_problems(no_prompt_column))


def test_a_complete_session_record_has_no_problems_and_nothing_pending():
    text = _record_text()
    assert record_problems(text) == []
    assert record_pending(text) == []


def test_a_placeholder_section_is_structurally_valid_but_pending():
    text = _record_text(value="PENDIENTE (acción del usuario)")
    assert record_problems(text) == []
    assert record_pending(text) == list(RECORD_SECTIONS)


def test_record_structure_detects_missing_and_empty_sections():
    missing = _record_text(fields=RECORD_SECTIONS[:-1])
    assert any("archivos producidos" in p for p in record_problems(missing))

    empty = _record_text(value="")
    assert len(record_problems(empty)) == len(RECORD_SECTIONS)
