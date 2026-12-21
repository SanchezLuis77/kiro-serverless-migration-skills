"""
Cadena completa 01 a 05 sobre la salida combinada (tarea 19.1; T3, T5).

Las pruebas por Skill (`test_generated_output_policy.py`, `test_determinism.py`) ejecutan cada Skill con sus
argumentos estandar y revisan lo que ese Skill crea. Aqui se ejecuta la cadena completa con la disposicion por
defecto (`<ws>/monolith/migration-manifest.json` y `<ws>/serverless-output/`) y `--generate all` en el Skill 05, y
se revisa todo el arbol que deja, el de los Skills 01 a 05 a la vez. Son dos cadenas:

  standard  los argumentos estandar del registro (la ejecucion `standard_run(SKILL_05)`);
  options   los mismos pasos con opciones distintas de las de por defecto en los Skills 02, 03 y 04.

Property 7 (R5.2, R12.4, R26.5, R28.1), Property 22 en su parte de IAM (R28.3), Property 38 (R27.1) y
Property 39 (R28.2, R28.4, R28.5). Los detectores son los de `policy.py`, `cfn.py` y
`test_generated_output_policy.py`; la comparacion de dos ejecuciones es la de `test_determinism.py`.
"""
import json
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List

import pytest

from _test_support import cfn, policy
from _test_support.skill_registry import (
    SKILL_02, SKILL_03, SKILL_04, SKILL_05, SkillRun, created_files, run_skill, snapshot)
from _test_support.test_determinism import differences
from _test_support.test_generated_output_policy import (
    guide_files, literal_cidrs, literal_origins, markdown_files, template_files)

#: Opciones de los Skills 02 a 04 distintas de las de por defecto (R5.2: opciones variadas).
OPTIONS = {
    SKILL_02.folder: ("--db-name", "inventario_db", "--vpc-cidr", "172.16.0.0/16"),
    SKILL_03.folder: ("--api-stage", "dev", "--monolith-url", "https://legado.example.org:8443/taller",
                      "--uploads-integration", "uploads"),
    SKILL_04.folder: ("--bucket-name", "archivos-taller", "--max-file-size", "5", "--allowed-extensions", "pdf,png",
                      "--allowed-origins", "https://app.example.org,https://admin.example.org"),
}

#: El Skill 05 con la preparacion (Skills 01 a 04) hecha con esas opciones.
OPTIONS_ENTRY = replace(SKILL_05, upstream=tuple(
    (replace(step, args=step.args + OPTIONS.get(step.folder, ())), relative) for step, relative in SKILL_05.upstream))

#: Carpeta de la salida de cada Skill que genera plantillas (disposicion por defecto).
TEMPLATE_FOLDERS = {
    "skill-02": "serverless-output/persistence/",
    "skill-03": "serverless-output/strangler/",
    "skill-04": "serverless-output/uploads/",
    "skill-05": "serverless-output/observability/",
}


@dataclass
class Chain:
    """Arbol que deja la cadena 01 a 05: el manifiesto (`monolith/`) y `serverless-output/`."""
    name: str
    work: Path
    root: Path
    files: List[str]
    contents: Dict[str, bytes] = field(repr=False)

    @classmethod
    def of(cls, name: str, run: SkillRun) -> "Chain":
        root = run.entry.workspace_dir(run.work)
        return cls(name, run.work, root, created_files(root), snapshot(root))

    def path(self, relative: str) -> Path:
        return self.root / relative

    def read(self, relative: str) -> str:
        return self.path(relative).read_text(encoding="utf-8-sig")


@pytest.fixture(scope="module")
def options_chain(tmp_path_factory):
    run = run_skill(OPTIONS_ENTRY, tmp_path_factory.mktemp("chain-options")).require_success()
    return Chain.of("options", run)


@pytest.fixture(scope="module", params=["standard", "options"])
def chain(request, standard_run):
    if request.param == "standard":
        return Chain.of("standard", standard_run(SKILL_05))
    return request.getfixturevalue("options_chain")


# ---------------------------------------------------------------------------
# La salida combinada
# ---------------------------------------------------------------------------

def test_the_chain_leaves_the_manifest_and_the_templates_of_skills_02_to_05(chain):
    """**Validates: Requirements 26.5, 29.1**"""
    assert "monolith/migration-manifest.json" in chain.files
    templates = template_files(chain.files)
    missing = [skill for skill, folder in TEMPLATE_FOLDERS.items()
               if not any(rel.startswith(folder) for rel in templates)]
    assert missing == [], f"{chain.name}: la cadena no dejo plantillas de {missing}"


def test_every_template_of_the_chain_declares_the_sam_transform(chain):
    """**Validates: Requirements 28.1**"""
    without = [rel for rel in template_files(chain.files) if not policy.has_sam_transform(chain.read(rel))]
    assert without == [], f"{chain.name}: plantillas sin `Transform: {policy.SAM_TRANSFORM}`: {without}"


def test_every_template_of_the_chain_passes_cfn_lint_without_errors(chain):
    """**Validates: Requirements 5.2, 12.4, 28.1** (Property 7)"""
    findings = [f"{rel}: {error}" for rel in template_files(chain.files) for error in cfn.lint_errors(chain.path(rel))]
    assert findings == [], f"{chain.name}: cfn-lint da errores:\n" + "\n".join(findings)


def test_the_templates_of_the_chain_fix_no_account_region_cidr_or_origin(chain):
    """**Validates: Requirements 28.2** (Property 39)"""
    findings = []
    for rel in template_files(chain.files):
        template = cfn.load_template_text(chain.read(rel))
        for finding in (policy.fixed_account_ids(template) + policy.fixed_regions(template)
                        + literal_cidrs(template) + literal_origins(template)):
            findings.append(f"{rel}: {finding}")
    assert findings == [], f"{chain.name}: identificadores fijos en las plantillas:\n" + "\n".join(findings)


def test_iam_resources_in_the_chain_are_concrete_arns(chain):
    """**Validates: Requirements 28.3** (Property 22, parte de IAM)"""
    findings = [f"{rel}: {finding}"
                for rel in template_files(chain.files)
                for finding in policy.wildcard_iam_resources(cfn.load_template_text(chain.read(rel)))]
    findings += [f"{rel}: {finding}"
                 for rel in markdown_files(chain.files)
                 for finding in policy.wildcard_iam_resources_in_text(chain.read(rel))]
    assert findings == [], f"{chain.name}: `Resource: '*'` fuera de la lista versionada:\n" + "\n".join(findings)


def test_every_template_guide_and_report_of_the_chain_carries_the_professional_review_warning(chain):
    """**Validates: Requirements 28.4** (Property 39)"""
    without = [rel for rel in chain.files
               if policy.requires_professional_review_warning(rel)
               and not policy.file_has_professional_review_warning(chain.path(rel))]
    assert without == [], f"{chain.name}: archivos sin la advertencia de revision profesional: {without}"


def test_every_guide_of_the_chain_carries_the_proprietary_dependency_note(chain):
    """**Validates: Requirements 28.5** (Property 39)"""
    guides = guide_files(chain.files)
    assert guides, f"{chain.name}: la cadena no dejo ninguna guia"
    without = [rel for rel in guides if not policy.file_has_proprietary_dependency_note(chain.path(rel))]
    assert without == [], f"{chain.name}: guias sin la nota de dependencia de servicios propietarios: {without}"


def test_the_validation_report_of_the_chain_passes_every_step(chain):
    """**Validates: Requirements 5.2, 12.4, 26.5** (Property 7: `sam validate --lint` pasa si SAM CLI esta instalado)"""
    report = json.loads(chain.read("serverless-output/validation/validation-report.json"))
    not_approved = [step["name"] for step in report["steps"] if step["status"] != "aprobado"]
    if shutil.which("sam"):
        assert not_approved == [], f"{chain.name}: pasos del reporte sin aprobar: {not_approved}"
        assert report["deployment_ready"] is True
    else:
        assert [name for name in not_approved if "sam validate" not in name] == []


def test_the_options_chain_uses_the_non_default_options(options_chain):
    """Control: las opciones llegan a la salida; si no, la cadena `options` repetiria la estandar."""
    text = "\n".join(options_chain.read(rel) for rel in options_chain.files
                     if rel.endswith((".yaml", ".md", ".json", ".py")))
    absent = [value for value in ("inventario_db", "172.16.0.0/16", "archivos-taller", "https://admin.example.org",
                                  "legado.example.org") if value not in text]
    assert absent == [], f"las opciones no llegaron a la salida de la cadena `options`: {absent}"


# ---------------------------------------------------------------------------
# Reproducibilidad de la cadena con opciones distintas de las de por defecto
# ---------------------------------------------------------------------------

def test_two_runs_of_the_chain_with_the_same_options_give_identical_files(options_chain):
    """**Validates: Requirements 27.1** (Property 38)

    La cadena con las opciones estandar la cubren `test_determinism.py` (Skill 01, manifiesto, y Skill 05, todo
    `serverless-output/`). Aqui, la segunda ejecucion usa el mismo directorio de trabajo (como en esa prueba) y se
    compara con la instantanea que se tomo al terminar la primera.
    """
    second = run_skill(OPTIONS_ENTRY, options_chain.work).require_success()
    assert differences(options_chain.contents, snapshot(second.entry.workspace_dir(second.work))) == []