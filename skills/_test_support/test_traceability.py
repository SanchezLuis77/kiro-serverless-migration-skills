"""
Matriz de trazabilidad verificable (tarea 19.7; R26.3; T4).

`docs/TRAZABILIDAD.md` relaciona cada requisito R1 a R29 y cada objetivo del anteproyecto con su evidencia. Esta
prueba comprueba la matriz contra el repositorio:

  - R1 a R29 figuran, cada uno en una sola fila de "Por requisito";
  - todo archivo citado como evidencia o como evidencia de usuario existe, por ruta desde la raiz;
  - toda funcion de prueba citada esta definida (`def nombre(`) en un archivo `.py` citado en su misma fila;
  - la evidencia pendiente solo aparece en las filas de evaluacion (R19 a R23 y R27), lleva la marca
    `PENDIENTE (tarea 28.2)` y solo se exige que exista con `REQUIRE_EVAL_EVIDENCE=1` (tareas 28.2 y 29);
  - la tabla "Por objetivo del anteproyecto" cita solo requisitos que existen y no deja ninguno sin objetivo.

Si un archivo o una funcion cambia de nombre, la prueba falla y hay que actualizar la matriz.
"""
import os
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MATRIX = REPO / "docs" / "TRAZABILIDAD.md"

REQUIREMENTS = [f"R{number}" for number in range(1, 30)]
EVALUATION_ROWS = {"R19", "R20", "R21", "R22", "R23", "R27"}
SKILL_ROWS = {f"R{number}" for number in range(1, 19)}
SESSIONS_FILE = "docs/SESIONES_KIRO.md"
PENDING_MARK = "PENDIENTE (tarea 28.2)"
NO_ENTRY = "\u2014"
PATH_SUFFIXES = (".py", ".md", ".json", ".yml", ".yaml", ".ps1", ".sh")

#: Posicion de cada columna de "Por requisito".
REQ, FILES, FUNCTIONS, PENDING, USER = 0, 3, 4, 5, 6
COLUMN_WORDS = {FILES: "archivos", FUNCTIONS: "funciones", PENDING: "pendiente", USER: "usuario"}


# ---------------------------------------------------------------------------
# Lectura de la matriz
# ---------------------------------------------------------------------------

def split_row(line: str):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def section_rows(text: str, title: str):
    """(encabezado, filas) de la primera tabla bajo `## <title>`."""
    lines = text.splitlines()
    start = next((index for index, line in enumerate(lines) if line.strip() == f"## {title}"), None)
    assert start is not None, f"falta la seccion `## {title}`"
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            rows.append(split_row(line))
    assert len(rows) >= 3, f"la seccion `{title}` no tiene tabla"
    return rows[0], rows[2:]


def backticked(cell: str):
    return re.findall(r"`([^`]+)`", cell)


def is_path(token: str) -> bool:
    return "/" in token or token.endswith(PATH_SUFFIXES)


def paths_of(cell: str):
    return [token for token in backticked(cell) if is_path(token)]


def function_names_of(cell: str):
    return [token for token in backticked(cell) if re.fullmatch(r"test_\w+", token)]


def missing_files(tokens, root: Path):
    return [token for token in tokens if not (root / token).exists()]


def undefined_functions(files, functions, root: Path):
    """Funciones que no estan definidas en ningun archivo `.py` de `files`."""
    sources = [(root / name).read_text(encoding="utf-8") for name in files
               if name.endswith(".py") and (root / name).is_file()]
    return [function for function in functions
            if not any(re.search(rf"^\s*(?:async\s+)?def {re.escape(function)}\(", source, re.MULTILINE)
                       for source in sources)]


@pytest.fixture(scope="module")
def matrix_text():
    assert MATRIX.is_file(), "falta docs/TRAZABILIDAD.md"
    return MATRIX.read_text(encoding="utf-8-sig")


@pytest.fixture(scope="module")
def requirement_rows(matrix_text):
    header, rows = section_rows(matrix_text, "Por requisito")
    assert len(header) == 7, f"la tabla `Por requisito` debe tener 7 columnas y tiene {len(header)}"
    for column, word in COLUMN_WORDS.items():
        assert word in header[column].lower(), f"la columna {column + 1} debe ser la de `{word}`: {header[column]}"
    for row in rows:
        assert len(row) == 7, f"fila con {len(row)} celdas en lugar de 7: {row[0]}"
    return {row[REQ]: row for row in rows}


# ---------------------------------------------------------------------------
# La matriz contra el repositorio
# ---------------------------------------------------------------------------

def test_every_requirement_has_exactly_one_row(matrix_text):
    """**Validates: Requirements 26.3**"""
    _, rows = section_rows(matrix_text, "Por requisito")
    ids = [row[REQ] for row in rows]
    assert sorted(ids, key=lambda value: int(value[1:])) == REQUIREMENTS, f"filas de la matriz: {ids}"


def test_every_cited_file_exists(requirement_rows):
    """**Validates: Requirements 26.3**"""
    problems = []
    for requirement, row in requirement_rows.items():
        files = paths_of(row[FILES])
        if not files:
            problems.append(f"{requirement}: no cita ningun archivo de evidencia")
        problems += [f"{requirement}: no existe {path}" for path in missing_files(files + paths_of(row[USER]), REPO)]
    assert problems == [], "\n".join(problems)


def test_every_cited_test_function_is_defined_in_a_file_of_its_row(requirement_rows):
    """**Validates: Requirements 26.3**"""
    problems = []
    for requirement, row in requirement_rows.items():
        functions = function_names_of(row[FUNCTIONS])
        problems += [f"{requirement}: {name} no esta definida en los archivos de su fila"
                     for name in undefined_functions(paths_of(row[FILES]), functions, REPO)]
    assert problems == [], "\n".join(problems)


def test_a_row_of_a_skill_cites_its_session_in_the_sessions_record(requirement_rows):
    """**Validates: Requirements 26.3** (evidencia de usuario: sesiones de Kiro IDE)"""
    without = [requirement for requirement in sorted(SKILL_ROWS | {"R25"})
               if SESSIONS_FILE not in paths_of(requirement_rows[requirement][USER])]
    assert without == [], f"filas sin la sesion en {SESSIONS_FILE}: {without}"


def test_every_row_fills_the_user_evidence_column(requirement_rows):
    """**Validates: Requirements 26.3**"""
    empty = [requirement for requirement, row in requirement_rows.items() if not row[USER]]
    assert empty == [], f"filas con la columna de evidencia de usuario vacia: {empty}"


def test_pending_evidence_is_marked_and_only_in_the_evaluation_rows(requirement_rows):
    """**Validates: Requirements 26.3**"""
    problems = []
    for requirement, row in requirement_rows.items():
        cell = row[PENDING]
        pending = paths_of(cell)
        if cell == NO_ENTRY:
            continue
        if not cell.startswith(PENDING_MARK):
            problems.append(f"{requirement}: la evidencia pendiente debe empezar por `{PENDING_MARK}`")
        if requirement not in EVALUATION_ROWS:
            problems.append(f"{requirement}: solo las filas de evaluacion {sorted(EVALUATION_ROWS)} pueden tener evidencia pendiente")
        if not pending:
            problems.append(f"{requirement}: la marca no cita ningun archivo pendiente")
    assert problems == [], "\n".join(problems)


def test_pending_evaluation_evidence_exists_when_required(requirement_rows):
    """**Validates: Requirements 26.3**: se exige con REQUIRE_EVAL_EVIDENCE=1 (tareas 28.2 y 29)."""
    if os.environ.get("REQUIRE_EVAL_EVIDENCE") != "1":
        pytest.skip("la evidencia de la evaluacion se exige con REQUIRE_EVAL_EVIDENCE=1 (tareas 28.2 y 29)")
    problems = [f"{requirement}: no existe {path}"
                for requirement, row in requirement_rows.items()
                for path in missing_files(paths_of(row[PENDING]), REPO)]
    assert problems == [], "\n".join(problems)


def test_the_objectives_table_cites_only_existing_requirements_and_leaves_none_out(matrix_text):
    """**Validates: Requirements 26.3**"""
    header, rows = section_rows(matrix_text, "Por objetivo del anteproyecto")
    assert len(header) == 3
    cited = set()
    for row in rows:
        assert len(row) == 3, f"fila con {len(row)} celdas en lugar de 3: {row[0]}"
        ids = re.findall(r"\bR\d+\b", row[2])
        assert ids, f"{row[0]}: no cita ningun requisito"
        cited.update(ids)
    assert sorted(cited - set(REQUIREMENTS)) == [], "requisitos que no existen"
    assert sorted(set(REQUIREMENTS) - cited, key=lambda value: int(value[1:])) == [], "requisitos sin objetivo"


# ---------------------------------------------------------------------------
# Los detectores, con una carpeta minima
# ---------------------------------------------------------------------------

def test_the_checkers_detect_a_missing_file_and_an_undefined_function(tmp_path):
    (tmp_path / "pruebas").mkdir()
    (tmp_path / "pruebas" / "test_uno.py").write_text("def test_existe():\n    pass\n\nclass T:\n    def test_en_clase(self):\n        pass\n", encoding="utf-8")
    assert missing_files(["pruebas/test_uno.py", "pruebas/test_dos.py"], tmp_path) == ["pruebas/test_dos.py"]
    files = ["pruebas/test_uno.py", "pruebas/test_dos.py"]
    assert undefined_functions(files, ["test_existe", "test_en_clase", "test_no_existe"], tmp_path) == ["test_no_existe"]


def test_a_function_name_that_only_appears_in_a_comment_is_not_defined(tmp_path):
    (tmp_path / "test_uno.py").write_text("# def test_comentada():\nvalor = 'def test_texto('\n", encoding="utf-8")
    assert undefined_functions(["test_uno.py"], ["test_comentada", "test_texto"], tmp_path) == ["test_comentada", "test_texto"]


def test_the_cell_readers_separate_paths_from_function_names():
    cell = "`docs/a.md`; `test_x`; `.github/workflows/validate.yml`; `Transform`"
    assert paths_of(cell) == ["docs/a.md", ".github/workflows/validate.yml"]
    assert function_names_of(cell) == ["test_x"]