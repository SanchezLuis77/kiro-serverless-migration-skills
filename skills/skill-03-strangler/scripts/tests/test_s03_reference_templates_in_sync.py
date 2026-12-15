"""
test_s03_reference_templates_in_sync.py: las Plantillas_Referencia del Skill 03 son la salida del generador (R24.3, R28.1).

`skills/skill-03-strangler/templates/` guarda cinco referencias, una por tipo de artefacto IaC que genera el Skill:

    template-api-gateway.reference.yaml    = `template-api-gateway.yaml` (la fase 0) del Monolito_Referencia
    template-api-phase.reference.yaml      = `phases/template-api-phase-2.yaml` del Monolito_Referencia
    template-authorizer.reference.yaml     = `template-authorizer.yaml` del Monolito_Referencia
    template-fargate.reference.yaml        = `compute/template-fargate.yaml` del manifiesto de tres destinos
    template-app-runner.reference.yaml     = `compute/template-app-runner.yaml` del manifiesto de tres destinos

Cada una es la plantilla que el generador escribe con las opciones por defecto (`--manifest <manifiesto> --output
<carpeta>`, sin `--api-stage`, `--monolith-url` ni `--uploads-integration`: las mismas que usa `SKILL_03` en el
registro), generada ejecutando el script y no escrita a mano. La del Monolito_Referencia usa
`monolith/migration-manifest.json` (26 archivos); las de Fargate y App Runner necesitan endpoints con esos destinos y
salen de `fixtures/manifest-three-targets.json` (28 archivos). La fase 2 ilustra el avance: es la primera con más de un
módulo migrado (`auth` y `clientes`); su referencia cubre a toda `phases/template-api-phase-<k>.yaml` y a toda
`rollback/template-api-phase-<k>-without-<modulo>.yaml` por la convención de `test_reference_templates.py`.

Esta prueba lo hace verificable: ejecuta el generador y exige que cada referencia sea IDÉNTICA, byte a byte, a la
plantilla generada correspondiente. Si se cambia el generador sin regenerar las referencias (o se edita una referencia a
mano), la prueba falla.

Las plantillas YAML no llevan marcas de tiempo ni la versión del script: la única línea que cambia entre ejecuciones es
la que empieza por `Fecha de generación:` (D-16) y solo está en `DEPLOYMENT_GUIDE.md`. La prueba exige que ninguna
plantilla la contenga, porque con una línea así la comparación byte a byte no sería válida.

Para regenerar las referencias tras cambiar el generador, ejecuta el script dos veces escribiendo cada salida en una
carpeta temporal fuera del repositorio (una con `--manifest monolith/migration-manifest.json` y otra con
`--manifest skills/skill-03-strangler/scripts/tests/fixtures/manifest-three-targets.json`) y copia, sin modificarlas y
con finales de línea LF, las plantillas de la tabla anterior a `templates/` con el nombre `<tipo>.reference.yaml`.

Los controles (`test_control_*`) demuestran que la comparación detecta una diferencia de un carácter, de un final de
línea y de un salto de línea final, para que la prueba no pase en vacío.

Reutiliza `s03_support.run_generator` y `_test_support.test_reference_templates.covering_type`.

Uso:
    python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_reference_templates_in_sync.py -v
"""
from pathlib import Path, PurePosixPath
from typing import Dict, Optional

import pytest

from _test_support.skill_registry import SKILL_03
from _test_support.test_reference_templates import REFERENCE_SUFFIX, covering_type
from s03_support import MANIFEST, run_generator

# __file__ está en skills/skill-03-strangler/scripts/tests/
TESTS_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = TESTS_DIR.parents[1] / "templates"
THREE_TARGETS_MANIFEST = TESTS_DIR / "fixtures" / "manifest-three-targets.json"

#: Plantilla generada que cada tipo de artefacto IaC guarda como referencia: (corrida, ruta relativa a la salida).
#: `default` es el Monolito_Referencia; `three` es el manifiesto de tres destinos (con Fargate y App Runner).
REFERENCE_SOURCES = {
    "template-api-gateway": ("default", "template-api-gateway.yaml"),
    "template-api-phase": ("default", "phases/template-api-phase-2.yaml"),
    "template-authorizer": ("default", "template-authorizer.yaml"),
    "template-fargate": ("three", "compute/template-fargate.yaml"),
    "template-app-runner": ("three", "compute/template-app-runner.yaml"),
}
TEMPLATE_TYPES = tuple(REFERENCE_SOURCES)

#: D-16: la única línea de la salida que depende del reloj empieza por este prefijo.
TIMESTAMP_PREFIX = "Fecha de generación:".encode("utf-8")


def _generate(tmp_path_factory, name: str, manifest: Path) -> Path:
    out = tmp_path_factory.mktemp(f"s03-reference-sync-{name}") / "strangler"
    proc = run_generator(manifest, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return out


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> Dict[str, Path]:
    """Las dos salidas con las opciones por defecto: Monolito_Referencia y manifiesto de tres destinos."""
    assert THREE_TARGETS_MANIFEST.is_file(), f"Falta {THREE_TARGETS_MANIFEST}"
    return {
        "default": _generate(tmp_path_factory, "default", MANIFEST),
        "three": _generate(tmp_path_factory, "three", THREE_TARGETS_MANIFEST),
    }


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
def test_each_reference_template_is_byte_identical_to_the_generated_template(runs, kind):
    """**Validates: Requirements 24.3**"""
    reference_path = TEMPLATES_DIR / f"{kind}{REFERENCE_SUFFIX}"
    assert reference_path.is_file(), f"Falta {reference_path}"
    run, relative = REFERENCE_SOURCES[kind]
    generated = (runs[run] / relative).read_bytes()
    assert not any(line.startswith(TIMESTAMP_PREFIX) for line in generated.splitlines()), (
        f"{relative} lleva una línea «Fecha de generación:»: la comparación byte a byte no es válida (D-16)")
    difference = first_difference(reference_path.read_bytes(), generated)
    assert difference is None, (
        f"{reference_path.name} no coincide con {relative} generado por {SKILL_03.script}: {difference}. "
        f"Regenera la referencia ejecutando el script (sin editarla a mano).")


@pytest.mark.parametrize("kind", TEMPLATE_TYPES)
def test_each_reference_template_is_utf8_without_bom_and_uses_lf_line_endings(kind):
    """**Validates: Requirements 24.3**"""
    content = (TEMPLATES_DIR / f"{kind}{REFERENCE_SUFFIX}").read_bytes()
    assert not content.startswith(b"\xef\xbb\xbf"), f"{kind}{REFERENCE_SUFFIX} lleva BOM"
    assert b"\r" not in content, f"{kind}{REFERENCE_SUFFIX} lleva CR: debe usar finales de línea LF"
    assert content.endswith(b"\n")
    content.decode("utf-8")


def test_templates_folder_has_a_reference_for_each_generated_template_and_nothing_else_unchecked():
    """Todo archivo de referencia de `templates/` es de un tipo que esta prueba compara con la salida del generador."""
    found = sorted(path.name for path in TEMPLATES_DIR.iterdir() if path.is_file() and ".reference." in path.name)
    assert found == sorted(f"{kind}{REFERENCE_SUFFIX}" for kind in TEMPLATE_TYPES)


def test_the_registry_declares_exactly_these_reference_templates():
    assert sorted(name for name in SKILL_03.templates if name.endswith(REFERENCE_SUFFIX)) == sorted(
        f"{kind}{REFERENCE_SUFFIX}" for kind in TEMPLATE_TYPES)


def test_the_registry_runs_the_generator_with_the_same_default_options_as_this_test():
    """Las referencias se generan con `--manifest` y `--output` y ninguna otra opción (valores por defecto)."""
    assert SKILL_03.args == ("--manifest", "{manifest}", "--output", "{out}")


def test_every_template_of_both_runs_is_covered_by_the_reference_of_its_type(runs):
    """
    La convención `<tipo>.reference.yaml` cubre las 24 plantillas YAML posibles del contrato: las de fase y rollback
    por `template-api-phase`, la de la fase 0 y la del authorizer por su nombre y las de cómputo por el suyo.
    """
    expected = {
        "template-api-gateway.yaml": "template-api-gateway",
        "template-authorizer.yaml": "template-authorizer",
        "compute/template-fargate.yaml": "template-fargate",
        "compute/template-app-runner.yaml": "template-app-runner",
    }
    generated = set()
    for out in runs.values():
        generated.update(path.relative_to(out).as_posix() for path in out.rglob("*") if path.suffix == ".yaml")
    assert len(generated) == 24, sorted(generated)
    for relative in sorted(generated):
        wanted = expected.get(relative, "template-api-phase")
        assert covering_type(relative, TEMPLATE_TYPES) == wanted, relative
        assert wanted in TEMPLATE_TYPES
        if wanted == "template-api-phase":
            assert PurePosixPath(relative).parent.name in ("phases", "rollback"), relative


# ---------------------------------------------------------------------------
# Controles: la comparación detecta lo que debe detectar
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sample() -> bytes:
    """Una referencia real, como contenido de partida de los controles."""
    return (TEMPLATES_DIR / f"template-authorizer{REFERENCE_SUFFIX}").read_bytes()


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


def test_control_another_phase_is_not_taken_for_the_phase_reference(runs):
    """La referencia de fase es la fase 2: la fase 1 (o la 3) generadas no le son idénticas."""
    reference = (TEMPLATES_DIR / f"template-api-phase{REFERENCE_SUFFIX}").read_bytes()
    for phase in (1, 3):
        other = (runs["default"] / "phases" / f"template-api-phase-{phase}.yaml").read_bytes()
        assert first_difference(reference, other) is not None
