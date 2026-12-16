"""
test_s04_reference_templates_in_sync.py: las Plantillas_Referencia del Skill 04 son la salida del generador (R24.3).

`skills/skill-04-uploads/templates/` guarda dos referencias, una por tipo de artefacto IaC que genera el Skill:

    template-s3.reference.yaml                = `template-s3.yaml` del Monolito_Referencia
    template-presigned-lambda.reference.yaml  = `template-presigned-lambda.yaml` del Monolito_Referencia

Cada una es la plantilla que el generador escribe con las opciones por defecto (`--manifest
monolith/migration-manifest.json --output <carpeta>`, sin `--bucket-name`, `--max-file-size`, `--allowed-extensions` ni
`--allowed-origins`: las mismas que usa `SKILL_04` en el registro), generada ejecutando el script y no escrita a mano.
Sin `--bucket-name`, el nombre del bucket sale de un hash del contenido del manifiesto sin el bloque `metadata`
(`taller-uploads-<8 hexadecimales>`), de modo que la referencia es reproducible mientras ese contenido no cambie. Volver a
analizar el monolito con el Skill 01 (que solo cambia `metadata`, por ejemplo `metadata.analyzed_at`) no cambia el nombre ni
la referencia; si cambia el contenido de `modules` (o de otro bloque que no sea `metadata`), la referencia deja de coincidir
y hay que regenerarla.

Esta prueba lo hace verificable: ejecuta el generador y exige que cada referencia sea IDÉNTICA, byte a byte, a la
plantilla generada correspondiente. Si se cambia el generador sin regenerar las referencias (o se edita una referencia a
mano), la prueba falla.

Las plantillas YAML no llevan marcas de tiempo ni la versión del script (`SKILL_VERSION` solo se imprime en la consola):
la única línea que cambia entre ejecuciones es la que empieza por `Fecha de generación:` (D-16) y solo está en las guías y
en `STORAGE_STRATEGY_EVALUATION.md`. La prueba exige que ninguna plantilla contenga esa línea ni la versión del script,
porque con una línea así la comparación byte a byte no sería válida y subir la versión obligaría a regenerar las
referencias sin que el IaC cambiara.

Para regenerar las referencias tras cambiar el generador, ejecuta el script escribiendo la salida en una carpeta
temporal fuera del repositorio (`python skills/skill-04-uploads/scripts/generate_uploads.py --manifest
monolith/migration-manifest.json --output <TEMP>/out04`, sin `--bucket-name`) y copia, sin modificarlas y con finales de
línea LF, `template-s3.yaml` y `template-presigned-lambda.yaml` a `templates/` con el nombre `<tipo>.reference.yaml`.

Los controles (`test_control_*`) demuestran que la comparación detecta una diferencia de un carácter, de un final de
línea, de un salto de línea final y de otro nombre de bucket, para que la prueba no pase en vacío.

Reutiliza `s04_support.run_generator_default_bucket` y `_test_support.test_reference_templates.covering_type`.

Uso:
    python -m pytest skills/skill-04-uploads/scripts/tests/test_s04_reference_templates_in_sync.py -v
"""
from pathlib import Path
from typing import Optional

import pytest

import generate_uploads as gu
from _test_support.skill_registry import SKILL_04
from _test_support.test_reference_templates import REFERENCE_SUFFIX, covering_type
from s04_support import BUCKET, MANIFEST, run_generator, run_generator_default_bucket

# __file__ está en skills/skill-04-uploads/scripts/tests/
TESTS_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = TESTS_DIR.parents[1] / "templates"

#: Plantilla generada que cada tipo de artefacto IaC guarda como referencia (ruta relativa a la salida).
REFERENCE_SOURCES = {
    "template-s3": "template-s3.yaml",
    "template-presigned-lambda": "template-presigned-lambda.yaml",
}
TEMPLATE_TYPES = tuple(REFERENCE_SOURCES)

#: D-16: la única línea de la salida que depende del reloj empieza por este prefijo.
TIMESTAMP_PREFIX = "Fecha de generación:".encode("utf-8")


@pytest.fixture(scope="module")
def generated_default(tmp_path_factory) -> Path:
    """Salida del Skill 04 con las opciones por defecto (sin `--bucket-name`) sobre el Monolito_Referencia."""
    out = tmp_path_factory.mktemp("s04-reference-sync") / "uploads"
    proc = run_generator_default_bucket(MANIFEST, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return out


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
def test_each_reference_template_is_byte_identical_to_the_generated_template(generated_default, kind):
    """**Validates: Requirements 24.3**"""
    reference_path = TEMPLATES_DIR / f"{kind}{REFERENCE_SUFFIX}"
    assert reference_path.is_file(), f"Falta {reference_path}"
    relative = REFERENCE_SOURCES[kind]
    generated = (generated_default / relative).read_bytes()
    assert not any(line.startswith(TIMESTAMP_PREFIX) for line in generated.splitlines()), (
        f"{relative} lleva una línea «Fecha de generación:»: la comparación byte a byte no es válida (D-16)")
    difference = first_difference(reference_path.read_bytes(), generated)
    assert difference is None, (
        f"{reference_path.name} no coincide con {relative} generado por {SKILL_04.script}: {difference}. "
        f"Regenera la referencia ejecutando el script (sin editarla a mano).")


@pytest.mark.parametrize("kind", TEMPLATE_TYPES)
def test_each_reference_template_is_utf8_without_bom_and_uses_lf_line_endings(kind):
    """**Validates: Requirements 24.3**"""
    content = (TEMPLATES_DIR / f"{kind}{REFERENCE_SUFFIX}").read_bytes()
    assert not content.startswith(b"\xef\xbb\xbf"), f"{kind}{REFERENCE_SUFFIX} lleva BOM"
    assert b"\r" not in content, f"{kind}{REFERENCE_SUFFIX} lleva CR: debe usar finales de línea LF"
    # El generador escribe las dos plantillas con `.strip()` (sin salto de línea final) y la referencia es idéntica a
    # su salida; por eso aquí no se exige un salto final: la comparación byte a byte ya fija cómo termina.
    content.decode("utf-8")


@pytest.mark.parametrize("kind", TEMPLATE_TYPES)
def test_the_generated_templates_do_not_embed_the_script_version(generated_default, kind):
    """
    La versión del script (`SKILL_VERSION`) no está en las plantillas: subirla no cambia el IaC ni obliga a regenerar
    las referencias (**Validates: Requirements 24.3**).
    """
    assert gu.SKILL_VERSION, "SKILL_VERSION vacío: la comprobación no tendría sentido"
    generated = (generated_default / REFERENCE_SOURCES[kind]).read_text(encoding="utf-8")
    assert gu.SKILL_VERSION not in generated, f"{REFERENCE_SOURCES[kind]} incrusta la versión {gu.SKILL_VERSION}"
    reference = (TEMPLATES_DIR / f"{kind}{REFERENCE_SUFFIX}").read_text(encoding="utf-8")
    assert gu.SKILL_VERSION not in reference, f"{kind}{REFERENCE_SUFFIX} incrusta la versión {gu.SKILL_VERSION}"


def test_templates_folder_has_a_reference_for_each_generated_template_and_nothing_else_unchecked():
    """Todo archivo de referencia de `templates/` es de un tipo que esta prueba compara con la salida del generador."""
    found = sorted(path.name for path in TEMPLATES_DIR.iterdir() if path.is_file() and ".reference." in path.name)
    assert found == sorted(f"{kind}{REFERENCE_SUFFIX}" for kind in TEMPLATE_TYPES)


def test_the_registry_declares_exactly_these_reference_templates():
    assert sorted(name for name in SKILL_04.templates if name.endswith(REFERENCE_SUFFIX)) == sorted(
        f"{kind}{REFERENCE_SUFFIX}" for kind in TEMPLATE_TYPES)


def test_the_registry_runs_the_generator_with_the_same_default_options_as_this_test():
    """Las referencias se generan con `--manifest` y `--output` y ninguna otra opción (valores por defecto)."""
    assert SKILL_04.args == ("--manifest", "{manifest}", "--output", "{out}")


def test_every_template_of_the_run_is_covered_by_the_reference_of_its_type(generated_default):
    """La convención `<tipo>.reference.yaml` cubre las dos únicas plantillas YAML del contrato del Skill."""
    generated = sorted(path.relative_to(generated_default).as_posix()
                       for path in generated_default.rglob("*") if path.suffix == ".yaml")
    assert generated == sorted(REFERENCE_SOURCES.values())
    for kind, relative in REFERENCE_SOURCES.items():
        assert covering_type(relative, TEMPLATE_TYPES) == kind


def test_the_reference_bucket_is_the_default_name_derived_from_the_manifest(manifest):
    """Sin `--bucket-name`, el bucket de la referencia es `taller-uploads-<hash del manifiesto sin metadata>`."""
    expected = gu.default_bucket_name(manifest)
    assert expected.startswith(gu.DEFAULT_BUCKET_PREFIX + "-")
    text = (TEMPLATES_DIR / f"template-s3{REFERENCE_SUFFIX}").read_text(encoding="utf-8")
    assert f"BucketName: !Sub '{expected}-${{Environment}}'" in text


# ---------------------------------------------------------------------------
# Controles: la comparación detecta lo que debe detectar
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def sample() -> bytes:
    """Una referencia real, como contenido de partida de los controles."""
    return (TEMPLATES_DIR / f"template-s3{REFERENCE_SUFFIX}").read_bytes()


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


def test_control_the_lambda_template_is_not_taken_for_the_bucket_reference(generated_default):
    """Las dos referencias son plantillas distintas: la de la función generada no es idéntica a la del bucket."""
    reference = (TEMPLATES_DIR / f"template-s3{REFERENCE_SUFFIX}").read_bytes()
    other = (generated_default / REFERENCE_SOURCES["template-presigned-lambda"]).read_bytes()
    assert first_difference(reference, other) is not None


def test_control_a_run_with_a_fixed_bucket_name_does_not_match_the_reference(tmp_path):
    """Generar con `--bucket-name` (como el resto de las pruebas del Skill, con `BUCKET`) no da la referencia."""
    out = tmp_path / "uploads"
    proc = run_generator(MANIFEST, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    reference = (TEMPLATES_DIR / f"template-s3{REFERENCE_SUFFIX}").read_bytes()
    generated = (out / REFERENCE_SOURCES["template-s3"]).read_bytes()
    assert BUCKET.encode("utf-8") in generated
    assert first_difference(reference, generated) is not None
