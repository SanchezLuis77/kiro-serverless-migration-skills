"""
test_s02_templates.py: plantillas de persistencia del Skill 02 verificadas con herramientas reales
(R5.1, R5.2, R5.4, R5.5, R28.1, R28.2; Property 7 de design.md; componente C02.4).

El generador se ejecuta como subproceso sobre el Manifiesto versionado del Monolito_Referencia
(`monolith/migration-manifest.json`) y sobre `monolith/`, con la salida en un directorio temporal.
Ninguna prueba depende de la salida en disco de otro Skill (R5.5).

Nombres de archivo y parámetros, tomados de design.md (C02.4):

    template-vpc.yaml    VPC, subredes públicas y privadas, grupos de seguridad. El CIDR es el parámetro
                         `VpcCidr` (su `Default` es el valor de `--vpc-cidr`) y las subredes se derivan
                         con `!Cidr`.
    template-rds.yaml    Aurora Serverless v2 y RDS Proxy. `DBName` toma el valor de `--db-name`.
    template-ssm.yaml    `AWS::SSM::Parameter` para `/${EnvironmentName}/db/proxy-endpoint`, `/db/name`,
                         `/db/secret-arn` y `/db/port`, con valores importados de las exportaciones del
                         stack RDS (solo referencias, ningún valor secreto).

Las tres plantillas declaran `Transform: AWS::Serverless-2016-10-31` (R28.1), que `sam validate --lint`
exige. SAM CLI se usa solo si `sam` está en el PATH: sin él se omite únicamente esa comprobación, con
su motivo, y todo lo demás se ejecuta.

Reutiliza `_test_support`: `cfn` (cfn-lint y lectura de plantillas), `policy` (Transform, cuentas y
regiones fijas), `generators.manifests()` y `skill_registry.run_skill`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_templates.py -v
"""
import shutil
import subprocess
import tempfile
import uuid
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest
from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import strategies as st

from _test_support import cfn, policy
from _test_support.generators import manifest_bytes, manifests
from _test_support.skill_registry import DEFAULT_MANIFEST, SkillEntry, SkillRun, child_env, run_skill, snapshot

# __file__ está en skills/skill-02-persistence/scripts/tests/
SKILL_DIR = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[4]
VERSIONED_MANIFEST = REPO / DEFAULT_MANIFEST

#: Las tres plantillas que el generador debe crear (design.md, C02.4).
TEMPLATES = ("template-vpc.yaml", "template-rds.yaml", "template-ssm.yaml")

#: Opciones no predeterminadas. Con este CIDR el generador actual escribe un CIDR de VPC y cuatro
#: subredes de otro rango (cfn-lint: cuatro E3059).
CUSTOM_DB_NAME = "mi_base"
CUSTOM_VPC_CIDR = "10.1.0.0/16"

SAM = shutil.which("sam")
SAM_MISSING_REASON = (
    "SAM CLI no está en el PATH: se omite solo `sam validate --lint` (R28.1 lo exige WHERE SAM_CLI está "
    "instalado). El Transform y cfn-lint sí se comprueban."
)


def _entry(*options: str, manifest: str = DEFAULT_MANIFEST) -> SkillEntry:
    """El Skill 02 con `--manifest`, `--monolith` y `--output` estándar más las `options` dadas."""
    return SkillEntry(
        folder="skill-02-persistence",
        script="generate_persistence.py",
        args=("--manifest", "{manifest}", "--monolith", "{monolith}", "--output", "{out}", *options),
        manifest=manifest,
    )


def _template_path(run: SkillRun, name: str) -> Path:
    path = run.path(name)
    assert path.is_file(), f"El generador no creó {name}. Archivos creados: {run.files}"
    return path


def _template(run: SkillRun, name: str) -> Dict[str, Any]:
    return cfn.load_template(_template_path(run, name))


def _sam_validate(template: Path) -> Tuple[int, str]:
    """`sam validate --lint` sobre la plantilla local: sin credenciales, sin telemetría ni metadatos de EC2."""
    proc = subprocess.run(
        [SAM, "validate", "--lint", "-t", str(template)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(template.parent),
        env=child_env({"SAM_CLI_TELEMETRY": "0", "AWS_EC2_METADATA_DISABLED": "true"}), timeout=300,
    )
    return proc.returncode, (proc.stdout + proc.stderr).strip()


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con las opciones por defecto sobre el Monolito_Referencia."""
    return run_skill(_entry(), tmp_path_factory.mktemp("s02-default")).require_success()


@pytest.fixture(scope="module")
def custom_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con `--db-name` y `--vpc-cidr` distintos de los valores por defecto."""
    entry = _entry("--db-name", CUSTOM_DB_NAME, "--vpc-cidr", CUSTOM_VPC_CIDR)
    return run_skill(entry, tmp_path_factory.mktemp("s02-custom")).require_success()


# ---------------------------------------------------------------------------
# R5.5: sin depender de la salida de otro Skill
# ---------------------------------------------------------------------------

def test_runs_on_the_versioned_manifest_without_the_output_of_another_skill(tmp_path):
    """
    El generador recibe el Manifiesto versionado y el monolito, y se ejecuta desde un directorio de
    trabajo vacío: no hay `serverless-output/` ni salida alguna de los Skills 01, 03, 04 o 05.

    **Validates: Requirements 5.5**
    """
    run = run_skill(_entry(), tmp_path).require_success()
    assert VERSIONED_MANIFEST.is_file()
    assert str(VERSIONED_MANIFEST) in run.command
    assert sorted(item.name for item in tmp_path.iterdir()) == ["out"], "El generador escribió fuera de --output"


# ---------------------------------------------------------------------------
# R5.1: VPC, Aurora Serverless v2, RDS Proxy y parámetros SSM
# ---------------------------------------------------------------------------

def test_generator_creates_the_vpc_rds_and_ssm_templates(reference_run):
    """**Validates: Requirements 5.1**"""
    missing = [name for name in TEMPLATES if not reference_run.path(name).is_file()]
    assert not missing, f"El generador no creó {missing}. Archivos creados: {reference_run.files}"


def test_vpc_template_has_public_and_private_subnets_and_security_groups(reference_run):
    """**Validates: Requirements 5.1**"""
    vpc = _template(reference_run, "template-vpc.yaml")
    assert len(cfn.resources_of_type(vpc, "AWS::EC2::VPC")) == 1
    subnets = cfn.resources_of_type(vpc, "AWS::EC2::Subnet")
    public = [name for name, spec in subnets.items() if spec.get("Properties", {}).get("MapPublicIpOnLaunch") is True]
    private = [name for name in subnets if name not in public]
    assert len(public) >= 2, f"Subredes públicas: {public}"
    assert len(private) >= 2, f"Subredes privadas: {private}"
    assert len(cfn.resources_of_type(vpc, "AWS::EC2::SecurityGroup")) >= 2


def test_rds_template_has_aurora_serverless_v2_and_rds_proxy(reference_run):
    """**Validates: Requirements 5.1**"""
    rds = _template(reference_run, "template-rds.yaml")
    clusters = cfn.resources_of_type(rds, "AWS::RDS::DBCluster")
    assert len(clusters) == 1
    properties = next(iter(clusters.values()))["Properties"]
    assert properties["Engine"] == "aurora-postgresql"
    assert "ServerlessV2ScalingConfiguration" in properties
    instances = cfn.resources_of_type(rds, "AWS::RDS::DBInstance")
    assert any(spec["Properties"].get("DBInstanceClass") == "db.serverless" for spec in instances.values())
    assert cfn.resources_of_type(rds, "AWS::RDS::DBProxy")
    assert cfn.resources_of_type(rds, "AWS::RDS::DBProxyTargetGroup")


def _ssm_parameters(template: Dict[str, Any]) -> Dict[str, Any]:
    """Nombre resuelto con los valores por defecto de la plantilla -> `Value` de cada `AWS::SSM::Parameter`."""
    defaults = cfn.parameter_defaults(template)
    return {
        cfn.resolve(spec["Properties"]["Name"], defaults): spec["Properties"].get("Value")
        for spec in cfn.resources_of_type(template, "AWS::SSM::Parameter").values()
    }


def test_ssm_template_declares_the_connection_parameters(reference_run):
    """**Validates: Requirements 5.1**"""
    ssm = _template(reference_run, "template-ssm.yaml")
    environment = cfn.parameter_defaults(ssm).get("EnvironmentName")
    assert environment, "template-ssm.yaml no declara el parámetro EnvironmentName con un valor por defecto"
    expected = {f"/{environment}/db/{leaf}" for leaf in ("proxy-endpoint", "name", "secret-arn", "port")}
    found = _ssm_parameters(ssm)
    assert expected <= set(found), f"Faltan parámetros SSM {sorted(expected - set(found))}; hay {sorted(found)}"


# ---------------------------------------------------------------------------
# R5.4: el Proxy, el nombre de la base y el secreto, sin valores secretos
# ---------------------------------------------------------------------------

#: Parámetro SSM (hoja del nombre) -> hoja de la exportación del stack RDS que debe importar (design.md).
SSM_IMPORTS = {
    "proxy-endpoint": "DBProxyEndpoint",
    "name": "DBName",
    "secret-arn": "DBSecretArn",
}


def test_ssm_parameters_import_the_proxy_endpoint_database_name_and_secret_reference(reference_run):
    """
    Cada valor es un `Fn::ImportValue` de una exportación que `template-rds.yaml` sí declara: son
    referencias, no valores escritos en el archivo.

    **Validates: Requirements 5.4**
    """
    ssm = _template(reference_run, "template-ssm.yaml")
    rds = _template(reference_run, "template-rds.yaml")
    environment = cfn.parameter_defaults(ssm)["EnvironmentName"]
    defaults = cfn.parameter_defaults(ssm)
    rds_exports = set(cfn.exports(rds))
    found = _ssm_parameters(ssm)

    for leaf, export_leaf in SSM_IMPORTS.items():
        name = f"/{environment}/db/{leaf}"
        assert name in found, f"template-ssm.yaml no declara {name}; hay {sorted(found)}"
        value = found[name]
        assert isinstance(value, dict) and "Fn::ImportValue" in value, f"{name} no importa una exportación: {value!r}"
        imported = cfn.resolve(value["Fn::ImportValue"], defaults)
        assert imported == f"{environment}-{export_leaf}", f"{name} importa {imported}"
        assert imported in rds_exports, f"{imported} no es una exportación de template-rds.yaml: {sorted(rds_exports)}"

    assert set(cfn.imports(ssm)) <= rds_exports, "template-ssm.yaml importa algo que template-rds.yaml no exporta"


def test_secret_values_in_the_environment_never_reach_a_generated_file(tmp_path):
    """
    Con `DB_PASSWORD` y `JWT_SECRET_KEY` en el entorno del subproceso, ningún archivo de la salida
    (subcarpetas incluidas) contiene sus valores.

    **Validates: Requirements 5.4**
    """
    sentinels = {
        "DB_PASSWORD": f"SENTINEL-DB-PASSWORD-{uuid.uuid4().hex}",
        "JWT_SECRET_KEY": f"SENTINEL-JWT-SECRET-{uuid.uuid4().hex}",
    }
    run = run_skill(_entry(), tmp_path, env=sentinels).require_success()
    leaks = [
        f"{relative} contiene el valor de {variable}"
        for relative, content in snapshot(run.out).items()
        for variable, value in sentinels.items()
        if value.encode("utf-8") in content
    ]
    assert not leaks, f"Archivos revisados: {run.files}\n" + "\n".join(leaks)


# ---------------------------------------------------------------------------
# R5.2 y R28.1: cfn-lint, Transform SAM y `sam validate --lint`
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", TEMPLATES)
def test_default_templates_have_no_cfn_lint_errors(reference_run, name):
    """**Validates: Requirements 5.2**"""
    assert cfn.lint_errors(_template_path(reference_run, name)) == []


@pytest.mark.parametrize("name", TEMPLATES)
def test_templates_declare_the_sam_transform(reference_run, name):
    """**Validates: Requirements 28.1**"""
    template = _template(reference_run, name)
    assert policy.has_sam_transform(template), f"{name} no declara Transform: {policy.SAM_TRANSFORM}"


@pytest.mark.skipif(SAM is None, reason=SAM_MISSING_REASON)
@pytest.mark.parametrize("name", TEMPLATES)
def test_sam_validate_lint_passes_on_each_default_template(reference_run, name):
    """**Validates: Requirements 28.1**"""
    code, output = _sam_validate(_template_path(reference_run, name))
    assert code == 0, f"sam validate --lint terminó con código {code} sobre {name}:\n{output[-900:]}"


# ---------------------------------------------------------------------------
# R28.2: entorno y CIDR como parámetros, sin cuenta ni región fijas
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", TEMPLATES)
def test_templates_take_the_environment_as_a_parameter_and_fix_no_account_or_region(reference_run, name):
    """**Validates: Requirements 28.2**"""
    template = _template(reference_run, name)
    assert "EnvironmentName" in template.get("Parameters", {}), f"{name} no declara EnvironmentName"
    assert policy.fixed_account_ids(template) == []
    assert policy.fixed_regions(template) == []


def test_vpc_cidr_option_is_the_default_of_the_vpccidr_parameter(custom_run):
    """**Validates: Requirements 28.2**"""
    vpc = _template(custom_run, "template-vpc.yaml")
    parameters = vpc.get("Parameters", {})
    assert "VpcCidr" in parameters, f"template-vpc.yaml no declara el parámetro VpcCidr; declara {sorted(parameters)}"
    assert parameters["VpcCidr"].get("Default") == CUSTOM_VPC_CIDR
    (vpc_resource,) = cfn.resources_of_type(vpc, "AWS::EC2::VPC").values()
    assert vpc_resource["Properties"]["CidrBlock"] == {"Ref": "VpcCidr"}


def test_subnets_are_derived_from_the_vpc_cidr_with_fn_cidr(custom_run):
    """**Validates: Requirements 28.2**"""
    vpc = _template(custom_run, "template-vpc.yaml")
    subnets = cfn.resources_of_type(vpc, "AWS::EC2::Subnet")
    assert len(subnets) >= 4
    literal = {name: spec["Properties"]["CidrBlock"] for name, spec in subnets.items()
               if isinstance(spec["Properties"]["CidrBlock"], str)}
    assert not literal, f"Subredes con un CIDR escrito en la plantilla: {literal}"
    not_derived = [name for name, spec in subnets.items() if "Fn::Cidr" not in str(spec["Properties"]["CidrBlock"])]
    assert not not_derived, f"Subredes cuyo CIDR no se deriva con !Cidr: {not_derived}"


def test_db_name_option_is_the_default_of_the_dbname_parameter(custom_run):
    """**Validates: Requirements 28.2**"""
    rds = _template(custom_run, "template-rds.yaml")
    assert rds["Parameters"]["DBName"]["Default"] == CUSTOM_DB_NAME


@pytest.mark.parametrize("name", TEMPLATES)
def test_custom_vpc_cidr_and_db_name_keep_the_templates_free_of_cfn_lint_errors(custom_run, name):
    """**Validates: Requirements 5.2, 28.2**"""
    assert cfn.lint_errors(_template_path(custom_run, name)) == []


# ---------------------------------------------------------------------------
# Property 7: las plantillas generadas son desplegables de verdad (Skill 02)
# ---------------------------------------------------------------------------

# Identificadores SQL simples y CIDR /16 válidos (rangos privados con los bits de host en cero). La
# validación de entradas peligrosas no forma parte de esta propiedad.
_DB_NAMES = st.from_regex(r"[a-z][a-z0-9_]{2,14}", fullmatch=True)
_VPC_CIDRS = st.one_of(
    st.integers(0, 255).map(lambda octet: f"10.{octet}.0.0/16"),
    st.integers(16, 31).map(lambda octet: f"172.{octet}.0.0/16"),
    st.just("192.168.0.0/16"),
)

# max_examples=15: cada ejemplo ejecuta el generador, cfn-lint sobre tres plantillas (≈ 2 s, en paralelo)
# y, con SAM CLI, `sam validate --lint` sobre las tres (≈ 7 s cada una, en paralelo). Sin la fase de
# reducción: reducir un contraejemplo repetiría ese costo cientos de veces, y el mensaje de fallo ya
# nombra las opciones y la plantilla.
_PROPERTY_7_SETTINGS = settings(
    max_examples=15,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
    phases=(Phase.explicit, Phase.reuse, Phase.generate),
)


def _deployability_problems(run: SkillRun, sam: Optional[str]) -> List[str]:
    """Incumplimientos de la Property 7 en las tres plantillas de una ejecución (lista vacía si cumple)."""
    problems: List[str] = []
    present = []
    for name in TEMPLATES:
        path = run.path(name)
        if path.is_file():
            present.append(path)
        else:
            problems.append(f"{name}: el generador no lo creó")

    with ThreadPoolExecutor(max_workers=len(TEMPLATES)) as pool:
        lint_results = list(pool.map(cfn.lint_errors, present))

    ready = []
    for path, errors in zip(present, lint_results):
        clean = True
        if not policy.has_sam_transform(cfn.load_template(path)):
            problems.append(f"{path.name}: no declara Transform: {policy.SAM_TRANSFORM}")
            clean = False
        if errors:
            problems.append(f"{path.name}: cfn-lint da {len(errors)} error(es): {errors[:4]}")
            clean = False
        if clean:
            ready.append(path)

    # `sam validate --lint` solo se ejecuta sobre lo que ya pasó las comprobaciones baratas.
    if sam and ready:
        with ThreadPoolExecutor(max_workers=len(ready)) as pool:
            sam_results = list(pool.map(_sam_validate, ready))
        for path, (code, output) in zip(ready, sam_results):
            if code != 0:
                problems.append(f"{path.name}: sam validate --lint terminó con código {code}: {output[-900:]}")
    return problems


@_PROPERTY_7_SETTINGS
@given(manifest=manifests(max_modules=2, max_endpoints=2), db_name=_DB_NAMES, vpc_cidr=_VPC_CIDRS)
def _check_property_7(manifest, db_name, vpc_cidr):
    with tempfile.TemporaryDirectory(prefix="s02-property7-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        manifest_path = work / "manifest.json"
        manifest_path.write_bytes(manifest_bytes(manifest))
        entry = _entry("--db-name", db_name, "--vpc-cidr", vpc_cidr, manifest=str(manifest_path))
        run = run_skill(entry, work / "run").require_success()
        problems = _deployability_problems(run, SAM)
        assert not problems, (
            f"Con --db-name {db_name} --vpc-cidr {vpc_cidr} (manifiesto de {len(manifest['modules'])} "
            f"módulo(s)) las plantillas no son desplegables:\n" + "\n".join(problems))


def test_property_7_generated_templates_are_deployable():
    """
    Property 7 (Skill 02): para opciones `--db-name` y `--vpc-cidr` generadas y manifiestos de
    `manifests()`, cada plantilla declara `Transform: AWS::Serverless-2016-10-31`, cfn-lint no da
    errores y, si `sam` está instalado, `sam validate --lint` pasa.

    **Validates: Requirements 5.2, 28.1**
    """
    if SAM is None:
        warnings.warn(SAM_MISSING_REASON, UserWarning, stacklevel=1)
    _check_property_7()
