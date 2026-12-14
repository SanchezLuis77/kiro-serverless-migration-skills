"""
test_s02_reference_templates_in_sync.py: las Plantillas_Referencia del Skill 02 son la salida del generador (R24.3, R28.1).

`skills/skill-02-persistence/templates/` guarda `template-vpc.reference.yaml`, `template-rds.reference.yaml` y
`template-ssm.reference.yaml`. Cada una es la plantilla que el generador escribe para el Monolito_Referencia con
las opciones por defecto (`--manifest monolith/migration-manifest.json --monolith monolith`, sin `--db-name` ni
`--vpc-cidr`), generada ejecutando el script y no escrita a mano. Esta prueba lo hace verificable: ejecuta el
generador y exige que cada referencia sea IDÉNTICA, byte a byte, a la plantilla generada. Si se cambia el
generador sin regenerar las referencias (o se edita una referencia a mano), la prueba falla.

Las plantillas YAML no llevan marcas de tiempo: la única línea que cambia entre ejecuciones es la que empieza por
`Fecha de generación:` (D-16) y solo está en `DEPLOYMENT_GUIDE.md`. La prueba exige que ninguna plantilla la
contenga, porque con una línea así la comparación byte a byte no sería válida.

Para regenerar las referencias tras cambiar el generador, ejecuta el script con esas mismas opciones, escribiendo
la salida en una carpeta temporal, y copia `template-vpc.yaml`, `template-rds.yaml` y `template-ssm.yaml` a
`templates/` como `<tipo>.reference.yaml`, sin modificarlas.

Los controles (`test_control_*`) demuestran que la comparación detecta una diferencia de un carácter, de un
final de línea y de un salto de línea final, para que la prueba no pase en vacío.

Reutiliza `_test_support.skill_registry` (`run_skill` y `SKILL_02`).

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_reference_templates_in_sync.py -v
"""
from pathlib import Path
from typing import Optional

import pytest

from _test_support.skill_registry import SKILL_02, SkillRun, run_skill

# __file__ está en skills/skill-02-persistence/scripts/tests/
TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"
REFERENCE_SUFFIX = ".reference.yaml"

#: Tipos de artefacto IaC que genera el Skill 02: `<tipo>.yaml` en la salida y `<tipo>.reference.yaml` aquí.
TEMPLATE_TYPES = ("template-vpc", "template-rds", "template-ssm")

#: D-16: la única línea de la salida que depende del reloj empieza por este prefijo.
TIMESTAMP_PREFIX = "Fecha de generación:".encode("utf-8")


@pytest.fixture(scope="module")
def generated_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con los argumentos estándar del registro (`SKILL_02`): opciones por defecto, Monolito_Referencia."""
    return run_skill(SKILL_02, tmp_path_factory.mktemp("s02-reference-sync")).require_success()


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
# Las referencias son la salida del generador
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", TEMPLATE_TYPES)
def test_each_reference_template_is_byte_identical_to_the_generated_template(generated_run, kind):
    """**Validates: Requirements 24.3**"""
    reference_path = TEMPLATES_DIR / f"{kind}{REFERENCE_SUFFIX}"
    assert reference_path.is_file(), f"Falta {reference_path}"
    generated = generated_run.path(f"{kind}.yaml").read_bytes()
    assert not any(line.startswith(TIMESTAMP_PREFIX) for line in generated.splitlines()), (
        f"{kind}.yaml lleva una línea «Fecha de generación:»: la comparación byte a byte no es válida (D-16)")
    difference = first_difference(reference_path.read_bytes(), generated)
    assert difference is None, (
        f"{reference_path.name} no coincide con {kind}.yaml generado por {SKILL_02.script}: {difference}. "
        f"Regenera la referencia ejecutando el script (sin editarla a mano).")


def test_templates_folder_has_a_reference_for_each_generated_template_and_nothing_else_unchecked():
    """Toda `*.reference.yaml` de `templates/` es de un tipo que esta prueba compara con la salida del generador."""
    found = sorted(path.name for path in TEMPLATES_DIR.glob(f"*{REFERENCE_SUFFIX}"))
    assert found == sorted(f"{kind}{REFERENCE_SUFFIX}" for kind in TEMPLATE_TYPES)


def test_the_registry_declares_exactly_these_reference_templates():
    assert sorted(name for name in SKILL_02.templates if name.endswith(REFERENCE_SUFFIX)) == sorted(
        f"{kind}{REFERENCE_SUFFIX}" for kind in TEMPLATE_TYPES)


# ---------------------------------------------------------------------------
# Controles: la comparación detecta lo que debe detectar
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sample() -> bytes:
    """Una referencia real, como contenido de partida de los controles."""
    return (TEMPLATES_DIR / f"template-vpc{REFERENCE_SUFFIX}").read_bytes()


def test_control_identical_contents_have_no_difference(sample):
    assert first_difference(sample, bytes(sample)) is None


def test_control_a_one_character_change_is_detected(sample):
    middle = len(sample) // 2
    changed = sample[:middle] + (b"X" if sample[middle:middle + 1] != b"X" else b"Y") + sample[middle + 1:]
    assert len(changed) == len(sample)
    assert first_difference(sample, changed) is not None


def test_control_a_missing_or_extra_trailing_newline_is_detected(sample):
    assert first_difference(sample, sample.rstrip(b"\n")) is not None
    assert first_difference(sample, sample + b"\n") is not None


def test_control_converting_line_endings_to_crlf_is_detected(sample):
    assert first_difference(sample, sample.replace(b"\n", b"\r\n")) is not None
