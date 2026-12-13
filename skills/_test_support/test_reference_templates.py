"""
Plantillas de referencia de cada Skill (R24.3, OE2).

Todo Skill que genera IaC lleva en su carpeta `templates/` una Plantilla_Referencia por tipo de
artefacto IaC que genera, y cada una pasa cfn-lint sin errores (validación real con `cfn.py`).

Convención de nombres: una Plantilla_Referencia es `<tipo>.reference.yaml` y cubre a toda plantilla
generada llamada `<tipo>.yaml` o `<tipo>-<variante>.yaml`, en cualquier carpeta de la salida. Por
ejemplo, `template-api-phase.reference.yaml` cubre `phases/template-api-phase-1.yaml` y
`rollback/template-api-phase-1-without-auth.yaml`.

Las plantillas esperadas de cada Skill son las que declara su entrada en `skill_registry.py`
(`templates`): las de IaC (`*.reference.yaml`) y los demás archivos de referencia (por ejemplo el
esquema JSON del manifiesto del Skill 01). Un Skill que no genera IaC no necesita plantillas YAML.
"""
from pathlib import PurePosixPath
from typing import Iterable, List, Optional

import pytest

from _test_support import cfn
from _test_support.skill_registry import gated_params

REFERENCE_SUFFIX = ".reference.yaml"


def reference_types(templates: Iterable[str]) -> List[str]:
    """Tipos de artefacto que cubren las Plantillas_Referencia entre los archivos dados."""
    return [name[:-len(REFERENCE_SUFFIX)] for name in templates if name.endswith(REFERENCE_SUFFIX)]


def covering_type(generated: str, types: Iterable[str]) -> Optional[str]:
    """Tipo de referencia que cubre la plantilla generada (ruta relativa a la salida), o None."""
    stem = PurePosixPath(generated).stem
    return next((kind for kind in types if stem == kind or stem.startswith(kind + "-")), None)


def generated_templates(files: Iterable[str]) -> List[str]:
    return [rel for rel in files if PurePosixPath(rel).suffix.lower() in (".yaml", ".yml")]


@pytest.mark.parametrize("entry", gated_params())
def test_the_expected_reference_files_exist_in_templates(entry):
    """**Validates: Requirements 24.3**"""
    if entry is None:
        return
    missing = [name for name in entry.templates if not (entry.templates_dir / name).is_file()]
    assert missing == [], f"{entry.folder}/templates/ no contiene: {missing}"


@pytest.mark.parametrize("entry", gated_params())
def test_reference_templates_pass_cfn_lint(entry):
    """**Validates: Requirements 24.3**"""
    if entry is None:
        return
    errors = {}
    for name in entry.templates:
        path = entry.templates_dir / name
        # Una plantilla esperada que no existe la informa `test_the_expected_reference_files_exist_in_templates`.
        if PurePosixPath(name).suffix.lower() in (".yaml", ".yml") and path.is_file():
            found = cfn.lint_errors(path)
            if found:
                errors[name] = found
    assert errors == {}, f"{entry.folder}: cfn-lint informa errores en las plantillas de referencia: {errors}"


@pytest.mark.parametrize("entry", gated_params())
def test_every_generated_iac_artifact_type_has_a_reference_template(entry, standard_run):
    """**Validates: Requirements 24.3**"""
    if entry is None:
        return
    types = reference_types(entry.templates)
    uncovered = [rel for rel in generated_templates(standard_run(entry).files) if covering_type(rel, types) is None]
    assert uncovered == [], (
        f"{entry.folder}: plantillas generadas sin Plantilla_Referencia `<tipo>{REFERENCE_SUFFIX}` en "
        f"templates/ (tipos con referencia: {types}): {uncovered}")


# ---------------------------------------------------------------------------
# La convención de nombres, con rutas mínimas
# ---------------------------------------------------------------------------

TYPES = ["template-api-gateway", "template-api-phase", "template-vpc"]


@pytest.mark.parametrize("generated, expected", [
    ("template-vpc.yaml", "template-vpc"),
    ("template-api-gateway.yaml", "template-api-gateway"),
    ("phases/template-api-phase-1.yaml", "template-api-phase"),
    ("rollback/template-api-phase-1-without-auth.yaml", "template-api-phase"),
    ("template-vpc-extra.yml", "template-vpc"),
    ("template-rds.yaml", None),
    ("template-vpcx.yaml", None),            # `<tipo>x` no es `<tipo>-<variante>`
    ("compute/template-fargate.yaml", None),
])
def test_a_reference_covers_its_type_and_the_variants_named_after_it(generated, expected):
    assert covering_type(generated, TYPES) == expected


def test_only_reference_yaml_files_define_types():
    names = ["template-vpc.reference.yaml", "migration-manifest.schema.json", "template-rds.yaml",
             "template-api-phase.reference.yaml", "notes.reference.md"]
    assert reference_types(names) == ["template-vpc", "template-api-phase"]
