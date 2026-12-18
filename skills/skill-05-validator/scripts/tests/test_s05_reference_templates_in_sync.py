"""
test_s05_reference_templates_in_sync.py: las Plantillas_Referencia del Skill 05 son la salida del Validador (R24.3).

`skills/skill-05-validator/templates/` guarda tres referencias, una por artefacto que el Validador genera con
`--generate all`, más `gap-matrix.json` (copia de `docs/MATRIZ_BRECHAS.json`, que comprueba `test_gap_matrix.py`):

    template-observability.reference.yaml  = `observability/template-observability.yaml` del Monolito_Referencia
    seed_dev_data.reference.py             = `operations/seed_dev_data.py` del Monolito_Referencia
    env.reference.json                     = `operations/env.json` del Monolito_Referencia

Cada una es el archivo que el Validador escribe con las opciones por defecto, las mismas que usa `SKILL_05` en el
registro: la cadena 01 a 04 del Monolito_Referencia con la disposición por defecto (`monolith/migration-manifest.json` y
`serverless-output/{persistence,strangler,uploads}/`, construida con `prepare_upstream`, con los argumentos estándar de los
Skills 01 a 04) y `validate_infrastructure.py --manifest <ws>/monolith/migration-manifest.json --output
<ws>/serverless-output/validation --generate all`. Se genera ejecutando el script y no se escribe a mano. Los Skills 01 a 04
no reciben `--bucket-name` (el nombre del bucket sale de un hash del manifiesto sin `metadata`) y el Skill 01 recibe la
fecha de análisis fija de `SKILL_01`, de modo que la cadena y las referencias son reproducibles.

Esta prueba lo hace verificable: ejecuta la cadena y el Validador en una carpeta temporal fuera del repositorio, con un
`sam` falso al principio del `PATH` (cada `sam validate --lint` real tarda unos 8 s y esta prueba no lo mide; no afecta a
lo que se genera) y la carpeta del intérprete al final (donde pip instala cfn-lint), y exige que cada referencia sea
IDÉNTICA, byte a byte, al archivo generado correspondiente. Si se cambia el generador sin regenerar las referencias (o se
edita una referencia a mano), la prueba falla.

Los tres archivos no llevan marcas de tiempo ni la versión del script (`SKILL_VERSION` solo se imprime en la
consola): la única línea que cambia entre ejecuciones es la que empieza por `Fecha de generación:` (D-16) y solo está en los `.md`. La prueba exige que ningún archivo de referencia ni
su salida la contenga ni incruste la versión del script, porque con una marca así la comparación byte a byte no sería
válida y subir la versión obligaría a regenerar las referencias sin que lo generado cambiara.

Para regenerar las referencias tras cambiar el generador, construye la cadena 01 a 04 y ejecuta el Validador en una carpeta
temporal fuera del repositorio (`<TEMP>/ws/monolith/migration-manifest.json` y `<TEMP>/ws/serverless-output/...` con los
argumentos estándar de `SKILL_01` a `SKILL_04`; después `python skills/skill-05-validator/scripts/validate_infrastructure.py
--manifest <TEMP>/ws/monolith/migration-manifest.json --output <TEMP>/ws/serverless-output/validation --generate all`, con
`sam` y `cfn-lint` en el `PATH`) y copia, sin modificarlos y con finales de línea LF, `observability/template-observability.yaml`,
`operations/seed_dev_data.py` y `operations/env.json` a `templates/` con los nombres `template-observability.reference.yaml`,
`seed_dev_data.reference.py` y `env.reference.json`.

Los controles (`test_control_*`) demuestran que la comparación detecta una diferencia de un carácter, de un final de
línea y de un salto de línea final, para que la prueba no pase en vacío.

Reutiliza `_test_support.skill_registry.prepare_upstream` y `_test_support.test_reference_templates.covering_type`.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_reference_templates_in_sync.py -v
"""
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Optional

import pytest

from _test_support.skill_registry import (
    SKILL_05, WORKSPACE_MANIFEST, SkillRun, child_env, prepare_upstream, skill_env)
from _test_support.test_reference_templates import REFERENCE_SUFFIX, covering_type

# __file__ está en skills/skill-05-validator/scripts/tests/
TESTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = TESTS_DIR.parents[1]
TEMPLATES_DIR = SKILL_DIR / "templates"
REPO = SKILL_DIR.parents[1]
MONOLITH = REPO / "monolith"

#: Archivo generado (ruta relativa a `serverless-output/`) que cada referencia guarda.
REFERENCE_SOURCES = {
    "template-observability.reference.yaml": "observability/template-observability.yaml",
    "seed_dev_data.reference.py": "operations/seed_dev_data.py",
    "env.reference.json": "operations/env.json",
}
REFERENCE_NAMES = tuple(REFERENCE_SOURCES)

#: D-16: la única línea de la salida que depende del reloj empieza por este prefijo.
TIMESTAMP_PHRASE = "Fecha de generación:".encode("utf-8")


def script_version() -> str:
    """`SKILL_VERSION` del Validador, leída del texto del script (sin importarlo)."""
    text = SKILL_05.script_path.read_text(encoding="utf-8")
    match = re.search(r'^SKILL_VERSION\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match, "no se encontró SKILL_VERSION en validate_infrastructure.py"
    return match.group(1)


def _fake_sam(directory: Path) -> Path:
    """`sam` falso que termina bien al instante: cada `sam validate --lint` real tarda unos 8 s y esta prueba no lo mide."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sam.cmd").write_bytes(b"@echo off\r\necho valid SAM Template\r\nexit /b 0\r\n")
    posix = directory / "sam"
    posix.write_bytes(b"#!/bin/sh\necho 'valid SAM Template'\nexit 0\n")
    posix.chmod(posix.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return directory


@pytest.fixture(scope="module")
def generated_default(tmp_path_factory) -> SkillRun:
    """Salida del Validador (`--generate all`) con las opciones por defecto sobre la cadena 01 a 04 del Monolito_Referencia."""
    if not MONOLITH.exists():
        pytest.skip("monolito de referencia ausente")
    work = tmp_path_factory.mktemp("s05-reference-sync")
    inputs = prepare_upstream(SKILL_05, work, timeout=SKILL_05.timeout)
    out = SKILL_05.output_dir(work)
    fake_sam = _fake_sam(tmp_path_factory.mktemp("s05-reference-sync-sam"))
    path = os.pathsep.join([str(fake_sam), child_env().get("PATH", "")])
    argv = [sys.executable, str(SKILL_05.script_path), *SKILL_05.command_args(work, out)]
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          cwd=str(work), env=skill_env(SKILL_05, {"PATH": path}), timeout=SKILL_05.timeout)
    return SkillRun(SKILL_05, work, out, tuple(argv), proc.returncode, proc.stdout, proc.stderr, inputs).require_success()


def first_difference(reference: bytes, generated: bytes) -> Optional[str]:
    """Descripción de la primera diferencia entre dos contenidos, o None si son idénticos byte a byte."""
    if reference == generated:
        return None
    limit = min(len(reference), len(generated))
    offset = next((index for index in range(limit) if reference[index] != generated[index]), limit)
    line = generated.count(b"\n", 0, offset) + 1
    return (f"difieren desde el byte {offset} (línea {line}): referencia {reference[offset:offset + 40]!r}, "
            f"generada {generated[offset:offset + 40]!r}; tamaños {len(reference)} y {len(generated)} bytes")


# ---------------------------------------------------------------------------
# Las referencias son la salida del Validador
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", REFERENCE_NAMES)
def test_each_reference_is_byte_identical_to_the_generated_file(generated_default, name):
    """**Validates: Requirements 24.3**"""
    reference_path = TEMPLATES_DIR / name
    assert reference_path.is_file(), f"Falta {reference_path}"
    relative = REFERENCE_SOURCES[name]
    generated = generated_default.path(relative).read_bytes()
    assert TIMESTAMP_PHRASE not in generated, (
        f"{relative} lleva una línea «Fecha de generación:»: la comparación byte a byte no es válida (D-16)")
    difference = first_difference(reference_path.read_bytes(), generated)
    assert difference is None, (
        f"{name} no coincide con {relative} generado por {SKILL_05.script}: {difference}. "
        f"Regenera la referencia ejecutando el script (sin editarla a mano).")


@pytest.mark.parametrize("name", REFERENCE_NAMES)
def test_each_reference_is_utf8_without_bom_and_uses_lf_line_endings(name):
    """**Validates: Requirements 24.3**"""
    content = (TEMPLATES_DIR / name).read_bytes()
    assert not content.startswith(b"\xef\xbb\xbf"), f"{name} lleva BOM"
    assert b"\r" not in content, f"{name} lleva CR: debe usar finales de línea LF"
    # La referencia es idéntica a la salida del script; por eso aquí no se exige un salto de línea final: la
    # comparación byte a byte ya fija cómo termina.
    content.decode("utf-8")


@pytest.mark.parametrize("name", REFERENCE_NAMES)
def test_the_generated_files_do_not_embed_the_script_version(generated_default, name):
    """
    La versión del script (`SKILL_VERSION`) no está en los archivos de referencia: subirla no cambia lo generado ni
    obliga a regenerar las referencias (**Validates: Requirements 24.3**).
    """
    version = script_version()
    assert version, "SKILL_VERSION vacío: la comprobación no tendría sentido"
    generated = generated_default.read(REFERENCE_SOURCES[name])
    assert version not in generated, f"{REFERENCE_SOURCES[name]} incrusta la versión {version}"
    reference = (TEMPLATES_DIR / name).read_text(encoding="utf-8")
    assert version not in reference, f"{name} incrusta la versión {version}"


def test_templates_folder_has_a_reference_for_each_generated_file_and_nothing_else_unchecked():
    """Todo archivo de referencia de `templates/` es de un tipo que esta prueba compara con la salida del Validador."""
    found = sorted(path.name for path in TEMPLATES_DIR.iterdir() if path.is_file() and ".reference." in path.name)
    assert found == sorted(REFERENCE_NAMES)


def test_the_registry_declares_exactly_these_reference_files():
    assert sorted(name for name in SKILL_05.templates if ".reference." in name) == sorted(REFERENCE_NAMES)


def test_the_registry_runs_the_validator_with_the_same_default_options_as_this_test():
    """Las referencias se generan con `--manifest`, `--output` y `--generate all` y ninguna otra opción."""
    assert SKILL_05.args == ("--manifest", "{ws}/" + WORKSPACE_MANIFEST, "--output", "{out}/validation",
                             "--generate", "all")


def test_every_yaml_template_of_the_run_is_covered_by_the_reference_of_its_type(generated_default):
    """La convención `<tipo>.reference.yaml` cubre la única plantilla YAML que crea el Validador."""
    types = [name[:-len(REFERENCE_SUFFIX)] for name in REFERENCE_NAMES if name.endswith(REFERENCE_SUFFIX)]
    generated = sorted(rel for rel in generated_default.files if rel.endswith(".yaml"))
    assert generated == ["observability/template-observability.yaml"]
    for relative in generated:
        assert covering_type(relative, types) == "template-observability"


# ---------------------------------------------------------------------------
# Controles: la comparación detecta lo que debe detectar
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sample() -> bytes:
    """Una referencia real, como contenido de partida de los controles."""
    return (TEMPLATES_DIR / "template-observability.reference.yaml").read_bytes()


def test_control_identical_contents_have_no_difference(sample):
    assert first_difference(sample, bytes(sample)) is None


def test_control_a_one_character_change_is_detected(sample):
    middle = len(sample) // 2
    changed = sample[:middle] + (b"X" if sample[middle:middle + 1] != b"X" else b"Y") + sample[middle + 1:]
    assert len(changed) == len(sample)
    assert first_difference(sample, changed) is not None


def test_control_a_missing_or_extra_trailing_newline_is_detected(sample):
    base = sample.rstrip(b"\n")
    assert first_difference(base, base + b"\n") is not None
    assert first_difference(base + b"\n", base) is not None


def test_control_converting_line_endings_to_crlf_is_detected(sample):
    assert first_difference(sample, sample.replace(b"\n", b"\r\n")) is not None


def test_control_the_references_are_different_files(sample):
    """Las tres referencias son archivos distintos: la del entorno local no es idéntica a la de observabilidad."""
    other = (TEMPLATES_DIR / "env.reference.json").read_bytes()
    assert first_difference(sample, other) is not None
