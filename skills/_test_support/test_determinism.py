"""
Reproducibilidad de la generación (R27.1, D-16; Property 38).

**Property 38: La generación es reproducible byte a byte.** Para cada Skill registrado, ejecutar el
generador dos veces con el mismo manifiesto y las mismas opciones produce archivos idénticos, salvo
las líneas que llevan una marca de tiempo de generación.

D-16: las marcas de tiempo aparecen solo en líneas que empiezan por `Fecha de generación:`. La
prueba elimina esas líneas (y solo esas) antes de comparar. Una fecha en otro lugar de una línea
(un campo JSON, un comentario `# Fecha de generación:`) no se ignora y hace fallar la prueba.

Las dos ejecuciones usan el mismo directorio de salida (se borra entre una y otra), de modo que las
opciones son idénticas también en las rutas que la salida pueda mencionar.
"""
import difflib
import shutil

import pytest

from _test_support.skill_registry import gated_params, run_skill, snapshot

TIMESTAMP_PREFIX = "Fecha de generación:"


def normalize(raw: bytes) -> bytes:
    """Contenido sin las líneas que empiezan por `Fecha de generación:`; lo que no es UTF-8 se compara tal cual."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw
    kept = [line for line in text.splitlines(keepends=True) if not line.startswith(TIMESTAMP_PREFIX)]
    return "".join(kept).encode("utf-8")


def describe_difference(path: str, first: bytes, second: bytes) -> str:
    """Primeras líneas que difieren entre las dos ejecuciones de un archivo."""
    try:
        a, b = first.decode("utf-8").splitlines(), second.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return f"{path}: contenido binario distinto"
    diff = [line for line in difflib.unified_diff(a, b, "ejecución 1", "ejecución 2", lineterm="", n=0)
            if not line.startswith(("---", "+++", "@@"))]
    return f"{path}: " + " | ".join(line[:120] for line in diff[:4])


def differences(first: dict, second: dict) -> list:
    """Diferencias entre dos instantáneas (rutas -> bytes), con las marcas de tiempo ya excluidas."""
    problems = []
    for path in sorted(set(first) ^ set(second)):
        problems.append(f"{path}: solo existe en la ejecución {1 if path in first else 2}")
    for path in sorted(set(first) & set(second)):
        a, b = normalize(first[path]), normalize(second[path])
        if a != b:
            problems.append(describe_difference(path, a, b))
    return problems


@pytest.mark.parametrize("entry", gated_params())
def test_two_runs_with_the_same_manifest_and_options_give_identical_files(entry, tmp_path):
    """**Validates: Requirements 27.1**"""
    if entry is None:
        return
    first_run = run_skill(entry, tmp_path).require_success()
    first = snapshot(first_run.out)
    shutil.rmtree(first_run.out)

    second_run = run_skill(entry, tmp_path).require_success()
    second = snapshot(second_run.out)

    assert differences(first, second) == []


# ---------------------------------------------------------------------------
# La comparación, con contenidos mínimos
# ---------------------------------------------------------------------------

def test_lines_starting_with_the_timestamp_prefix_are_ignored():
    first = {"guia.md": "# Guía\nFecha de generación: 2026-12-01 10:00:00\nTexto\n".encode("utf-8")}
    second = {"guia.md": "# Guía\nFecha de generación: 2026-12-02 23:59:59\nTexto\n".encode("utf-8")}
    assert differences(first, second) == []


@pytest.mark.parametrize("line", [
    "  Fecha de generación: 2026-12-01",           # con sangría: no empieza por el prefijo
    "# Fecha de generación: 2026-12-01",           # comentario
    '"generated_at": "2026-12-01T10:00:00Z",',     # otra marca de tiempo
    "Texto distinto",
])
def test_any_other_difference_is_reported(line):
    first = {"a.yaml": b"Description: x\n" + b"valor\n"}
    second = {"a.yaml": b"Description: x\n" + line.encode("utf-8") + b"\n"}
    assert differences(first, second) != []


def test_files_present_in_only_one_run_are_reported():
    problems = differences({"a.md": b"x", "b.md": b"y"}, {"a.md": b"x"})
    assert problems == ["b.md: solo existe en la ejecución 1"]


def test_binary_files_are_compared_byte_by_byte():
    assert differences({"a.bin": b"\xff\xfe\x00"}, {"a.bin": b"\xff\xfe\x01"}) != []
    assert differences({"a.bin": b"\xff\xfe\x00"}, {"a.bin": b"\xff\xfe\x00"}) == []
