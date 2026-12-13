"""
Política de salida de todo lo que generan los Skills (T5; R28.1 a R28.5; Property 39 y la parte de
IAM de la Property 22).

Sobre los archivos que crea cada Skill registrado con sus argumentos estándar:

  R28.1  toda plantilla declara `Transform: AWS::Serverless-2016-10-31`;
  R28.2  ninguna plantilla escribe un identificador de cuenta ni una región fijos (fuera de las
         descripciones) ni un bloque CIDR o un origen permitido como texto de un recurso: esos
         valores llegan por `Parameters`. El nombre del entorno no tiene una forma genérica que
         se pueda detectar; lo cubre la prueba de plantillas de cada Skill;
  R28.3  todo `Resource` de IAM en plantillas y guías es un ARN concreto, salvo las acciones de
         `iam_no_resource_level.json` (Property 22, parte de IAM);
  R28.4  toda plantilla, guía y reporte lleva la advertencia de revisión profesional (Property 39);
         los reportes JSON la llevan en el campo `_warning`, y solo los datos puros de
         `policy.EXEMPT_DATA_FILES` están exentos;
  R28.5  toda guía (archivo `.md` cuyo nombre contiene `GUIDE`) lleva la nota de dependencia de
         servicios propietarios (Property 39).

Los detectores están en `policy.py` (tarea 2.7). Aquí solo se añade la detección de CIDR y de
orígenes escritos en la plantilla, que es específica de R28.2.

`sam validate --lint` (R28.1) no se ejecuta aquí: depende de que SAM CLI esté instalado y su
resultado se registra en la puerta de salida de cada Skill ("no ejecutado" si falta).
"""
from pathlib import PurePosixPath
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Tuple

import pytest

from _test_support import cfn, policy
from _test_support.skill_registry import SkillRun, gated_params

#: Claves de CloudFormation cuyo valor es un bloque CIDR.
CIDR_KEYS = frozenset({"CidrBlock", "CidrIp", "CidrIpv6", "DestinationCidrBlock", "DestinationIpv6CidrBlock"})

#: CIDR que no identifican una red concreta: ruta o regla abierta por defecto.
OPEN_CIDRS = frozenset({"0.0.0.0/0", "::/0"})

#: Claves de CloudFormation y de SAM cuyo valor son orígenes permitidos (CORS).
ORIGIN_KEYS = frozenset({"AllowedOrigins", "AllowedOrigin", "AllowOrigin", "AllowOrigins"})


# ---------------------------------------------------------------------------
# Detectores propios de R28.2: CIDR y orígenes escritos en la plantilla
# ---------------------------------------------------------------------------

def _pairs_outside_parameters(template: Mapping[str, Any]) -> Iterator[Tuple[Tuple[str, ...], str, Any]]:
    """(ruta, clave, valor) de cada par clave-valor de la plantilla, sin entrar en `Parameters`."""
    def walk(node: Any, path: Tuple[str, ...]):
        if isinstance(node, dict):
            for key, value in node.items():
                here = path + (str(key),)
                yield here, str(key), value
                yield from walk(value, here)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                yield from walk(value, path + (str(index),))

    yield from walk({key: value for key, value in template.items() if key != "Parameters"}, ())


def literal_cidrs(template: Mapping[str, Any]) -> List[policy.Finding]:
    """Bloques CIDR escritos como texto en un recurso (el valor por defecto de un parámetro no cuenta)."""
    return [
        policy.Finding("/".join(path), "bloque CIDR escrito en la plantilla; debe recibirse como parámetro", (value,))
        for path, key, value in _pairs_outside_parameters(template)
        if key in CIDR_KEYS and isinstance(value, str) and value not in OPEN_CIDRS
    ]


def literal_origins(template: Mapping[str, Any]) -> List[policy.Finding]:
    """Orígenes permitidos escritos como texto (también `'*'`); un `Ref`, `Fn::Split` o `Fn::Sub` es válido."""
    findings = []
    for path, key, value in _pairs_outside_parameters(template):
        if key not in ORIGIN_KEYS:
            continue
        if isinstance(value, str):
            texts = [value]
        elif isinstance(value, list):
            texts = [item for item in value if isinstance(item, str)]
        else:
            texts = []              # `Ref`, `Fn::Split`, `Fn::Sub`: el valor llega por un parámetro
        if texts:
            findings.append(policy.Finding("/".join(path),
                                           "origen permitido escrito en la plantilla; debe recibirse como parámetro",
                                           tuple(texts)))
    return findings


# ---------------------------------------------------------------------------
# Clasificación de los archivos generados
# ---------------------------------------------------------------------------

def _suffix(relative: str) -> str:
    return PurePosixPath(relative).suffix.lower()


def template_files(files: Iterable[str]) -> List[str]:
    return [rel for rel in files if _suffix(rel) in (".yaml", ".yml")]


def markdown_files(files: Iterable[str]) -> List[str]:
    return [rel for rel in files if _suffix(rel) == ".md"]


def guide_files(files: Iterable[str]) -> List[str]:
    """Guías: archivos `.md` cuyo nombre contiene `GUIDE` (`DEPLOYMENT_GUIDE.md`, `MIGRATION_GUIDE.md`)."""
    return [rel for rel in markdown_files(files) if "guide" in PurePosixPath(rel).stem.lower()]


def _load_templates(run: SkillRun) -> Dict[str, Any]:
    return {rel: cfn.load_template_text(run.read(rel)) for rel in template_files(run.files)}


# ---------------------------------------------------------------------------
# R28 sobre cada Skill registrado
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("entry", gated_params())
def test_every_template_declares_the_sam_transform(entry, standard_run):
    """**Validates: Requirements 28.1**"""
    if entry is None:
        return
    run = standard_run(entry)
    without = [rel for rel in template_files(run.files) if not policy.has_sam_transform(run.read(rel))]
    assert without == [], f"{entry.folder}: plantillas sin `Transform: {policy.SAM_TRANSFORM}`: {without}"


@pytest.mark.parametrize("entry", gated_params())
def test_templates_fix_no_account_region_cidr_or_origin(entry, standard_run):
    """**Validates: Requirements 28.2**"""
    if entry is None:
        return
    findings = []
    for rel, template in _load_templates(standard_run(entry)).items():
        for finding in (policy.fixed_account_ids(template) + policy.fixed_regions(template)
                        + literal_cidrs(template) + literal_origins(template)):
            findings.append(f"{rel}: {finding}")
    assert findings == [], f"{entry.folder}: identificadores fijos en las plantillas:\n" + "\n".join(findings)


@pytest.mark.parametrize("entry", gated_params())
def test_iam_resources_in_templates_and_guides_are_concrete_arns(entry, standard_run):
    """**Validates: Requirements 28.3** (Property 22, parte de IAM)"""
    if entry is None:
        return
    run = standard_run(entry)
    findings = [f"{rel}: {finding}"
                for rel, template in _load_templates(run).items()
                for finding in policy.wildcard_iam_resources(template)]
    findings += [f"{rel}: {finding}"
                 for rel in markdown_files(run.files)
                 for finding in policy.wildcard_iam_resources_in_text(run.read(rel))]
    assert findings == [], f"{entry.folder}: `Resource: '*'` fuera de la lista versionada:\n" + "\n".join(findings)


@pytest.mark.parametrize("entry", gated_params())
def test_every_template_guide_and_report_carries_the_professional_review_warning(entry, standard_run):
    """**Validates: Requirements 28.4** (Property 39)"""
    if entry is None:
        return
    run = standard_run(entry)
    without = [rel for rel in run.files
               if policy.requires_professional_review_warning(rel)
               and not policy.file_has_professional_review_warning(run.path(rel))]
    assert without == [], (f"{entry.folder}: archivos sin «{policy.PROFESSIONAL_REVIEW_PHRASE}» "
                           f"(en los JSON, en el campo `{policy.WARNING_FIELD}`): {without}")


@pytest.mark.parametrize("entry", gated_params())
def test_every_guide_carries_the_proprietary_dependency_note(entry, standard_run):
    """**Validates: Requirements 28.5** (Property 39)"""
    if entry is None:
        return
    run = standard_run(entry)
    without = [rel for rel in guide_files(run.files)
               if not policy.file_has_proprietary_dependency_note(run.path(rel))]
    assert without == [], f"{entry.folder}: guías sin «{policy.PROPRIETARY_DEPENDENCY_PHRASE}»: {without}"


# ---------------------------------------------------------------------------
# Los detectores propios y la clasificación, con plantillas mínimas
# ---------------------------------------------------------------------------

def _template(text: str) -> Dict[str, Any]:
    return cfn.load_template_text(text)


VPC_WITH_LITERAL_CIDR = """\
Parameters:
  VpcCidr:
    Type: String
    Default: 10.0.0.0/16
Resources:
  Vpc:
    Type: AWS::EC2::VPC
    Properties:
      CidrBlock: 10.0.0.0/16
  Subnet:
    Type: AWS::EC2::Subnet
    Properties:
      CidrBlock: !Ref VpcCidr
  Route:
    Type: AWS::EC2::Route
    Properties:
      DestinationCidrBlock: 0.0.0.0/0
  Ingress:
    Type: AWS::EC2::SecurityGroupIngress
    Properties:
      CidrIp: 192.168.0.0/24
"""


def test_literal_cidrs_are_reported_but_parameters_and_open_routes_are_not():
    findings = literal_cidrs(_template(VPC_WITH_LITERAL_CIDR))
    assert sorted(f.values for f in findings) == [("10.0.0.0/16",), ("192.168.0.0/24",)]
    assert {f.where for f in findings} == {"Resources/Vpc/Properties/CidrBlock",
                                           "Resources/Ingress/Properties/CidrIp"}


def test_literal_origins_are_reported_but_parameter_references_are_not():
    template = _template(
        "Parameters:\n"
        "  AllowedOrigins:\n"
        "    Type: CommaDelimitedList\n"
        "    Default: 'https://app.example.org'\n"
        "Resources:\n"
        "  Bucket:\n"
        "    Type: AWS::S3::Bucket\n"
        "    Properties:\n"
        "      CorsConfiguration:\n"
        "        CorsRules:\n"
        "          - AllowedOrigins: ['https://tu-app.com']\n"
        "          - AllowedOrigins: !Ref AllowedOrigins\n"
        "  Api:\n"
        "    Type: AWS::Serverless::Api\n"
        "    Properties:\n"
        "      Cors:\n"
        "        AllowOrigin: \"'*'\"\n"
        "  Api2:\n"
        "    Type: AWS::Serverless::Api\n"
        "    Properties:\n"
        "      Cors:\n"
        "        AllowOrigin: !Sub \"'${Origin}'\"\n")
    findings = literal_origins(template)
    assert sorted(f.values for f in findings) == [("'*'",), ("https://tu-app.com",)]


def test_guides_are_the_markdown_files_with_guide_in_their_name():
    files = ["DEPLOYMENT_GUIDE.md", "docs/MIGRATION_GUIDE.md", "deployment-checklist.md",
             "validation-report.md", "guide.yaml", "template-vpc.yaml", "gap-coverage.json"]
    assert guide_files(files) == ["DEPLOYMENT_GUIDE.md", "docs/MIGRATION_GUIDE.md"]
    assert template_files(files) == ["guide.yaml", "template-vpc.yaml"]
    assert markdown_files(files) == ["DEPLOYMENT_GUIDE.md", "docs/MIGRATION_GUIDE.md",
                                     "deployment-checklist.md", "validation-report.md"]
