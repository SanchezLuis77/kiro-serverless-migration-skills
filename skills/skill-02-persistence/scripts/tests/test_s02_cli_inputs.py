"""
test_s02_cli_inputs.py: validación de `--db-name` y `--vpc-cidr` (código de salida 4) y higiene de las plantillas
de persistencia (C02.4; R5.4, R28.1, R28.2).

Qué fija cada bloque:

  Entradas       `--db-name` debe cumplir ^[A-Za-z][A-Za-z0-9_]{0,62}$ y `--vpc-cidr` debe ser un CIDR IPv4 /16
                 canónico. Un valor inválido termina con código 4, con un mensaje en stderr que nombra la opción y SIN
                 escribir ningún archivo (antes, `--db-name "a'b"` dejaba un YAML inválido con código 0).
  Secreto        `template-rds.yaml` no declara parámetros secretos (ni `DBUsername` ni `DBPassword`), todos sus
                 parámetros tienen valor por defecto (la plantilla se despliega sin parámetros obligatorios) y las
                 credenciales las genera el stack en Secrets Manager y las lee el clúster por referencia dinámica.
  cfn-lint       Las tres plantillas no tienen NINGÚN hallazgo de cfn-lint (tampoco advertencias, que `sam validate
                 --lint` trata como fallo) y no silencian reglas con `Metadata`.
  Motor          `EngineVersion` es una 15.x (misma versión mayor que PostgreSQL_Prueba, D-10) y no la 15.4 retirada.

Las pruebas de entradas no dependen de SAM CLI ni de Docker. Reutilizan `_test_support.skill_registry.run_skill` y
`_test_support.cfn`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_cli_inputs.py -v
"""
import json
import sys
from pathlib import Path
from typing import Any, Dict

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from _test_support import cfn
from _test_support.skill_registry import DEFAULT_MANIFEST, SkillEntry, SkillRun, run_skill

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS_DIR))

import generate_persistence as gp  # noqa: E402

TEMPLATES = ("template-vpc.yaml", "template-rds.yaml", "template-ssm.yaml")


def _entry(*options: str) -> SkillEntry:
    """El Skill 02 con `--manifest`, `--monolith` y `--output` estándar más las `options` dadas."""
    return SkillEntry(
        folder="skill-02-persistence",
        script="generate_persistence.py",
        args=("--manifest", "{manifest}", "--monolith", "{monolith}", "--output", "{out}", *options),
        manifest=DEFAULT_MANIFEST,
    )


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con las opciones por defecto sobre el Monolito_Referencia."""
    return run_skill(_entry(), tmp_path_factory.mktemp("s02-inputs-default")).require_success()


def _load(run: SkillRun, name: str) -> Dict[str, Any]:
    return cfn.load_template_text(run.read(name))


# ---------------------------------------------------------------------------
# Entradas inválidas: código 4 y ningún archivo
# ---------------------------------------------------------------------------

INVALID_OPTIONS = [
    ("--db-name", "a'b"),
    ("--db-name", "1base"),
    ("--db-name", ""),
    ("--db-name", "x" * 64),
    ("--db-name", "con espacio"),
    ("--db-name", "a-b"),
    ("--db-name", 'a"b'),
    ("--vpc-cidr", "10.0.0.0/24"),
    ("--vpc-cidr", "10.0.1.0/16"),
    ("--vpc-cidr", "300.0.0.0/16"),
    ("--vpc-cidr", "10.0.0.0/255.255.0.0"),
    ("--vpc-cidr", "fd00::/16"),
    ("--vpc-cidr", "10.0.0.0"),
    ("--vpc-cidr", ""),
]


@pytest.mark.parametrize("option, value", INVALID_OPTIONS, ids=lambda item: repr(item)[:24])
def test_invalid_option_exits_4_names_the_option_and_writes_nothing(tmp_path, option, value):
    """**Validates: Requirements 28.2**"""
    run = run_skill(_entry(option, value), tmp_path)
    assert run.returncode == 4, f"{option} {value!r}: código {run.returncode}\n{run.output_tail()}"
    assert option in run.stderr, run.stderr
    assert not run.out.exists() and run.files == [], f"El generador escribió archivos: {run.files}"


@pytest.mark.parametrize("options", [
    ("--db-name", "a", "--vpc-cidr", "172.16.0.0/16"),
    ("--db-name", "A" + "_9" * 31, "--vpc-cidr", "192.168.0.0/16"),     # 63 caracteres: el máximo
])
def test_valid_boundary_options_are_accepted_and_become_parameter_defaults(tmp_path, options):
    """**Validates: Requirements 28.2**"""
    run = run_skill(_entry(*options), tmp_path).require_success()
    db_name, vpc_cidr = options[1], options[3]
    assert len(db_name) <= 63
    assert cfn.parameter_defaults(_load(run, "template-rds.yaml"))["DBName"] == db_name
    assert cfn.parameter_defaults(_load(run, "template-vpc.yaml"))["VpcCidr"] == vpc_cidr


_SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@_SETTINGS
@given(name=st.from_regex(r"[A-Za-z][A-Za-z0-9_]{0,62}", fullmatch=True))
def test_property_valid_db_names_round_trip_through_the_rds_template(name):
    """
    Todo nombre válido llega intacto a `Default` de `DBName`; una comilla, un espacio o un salto de línea
    en cualquier posición lo invalidan.

    **Validates: Requirements 28.2**
    """
    template = cfn.load_template_text(gp.RDSTemplateGenerator.generate(name))
    assert template["Parameters"]["DBName"]["Default"] == name
    for spoiled in (name + "'", name + " x", name + "\n", "'" + name):
        with pytest.raises(ValueError):
            gp.RDSTemplateGenerator.generate(spoiled)


#: CIDR /16 privados (RFC 1918) con los bits de host en cero.
_PRIVATE_SLASH_16 = st.one_of(
    st.integers(0, 255).map(lambda octet: f"10.{octet}.0.0/16"),
    st.integers(16, 31).map(lambda octet: f"172.{octet}.0.0/16"),
    st.just("192.168.0.0/16"),
)


@_SETTINGS
@given(cidr=_PRIVATE_SLASH_16, prefix=st.integers(0, 32).filter(lambda n: n != 16))
def test_property_only_a_slash_16_cidr_reaches_the_vpc_template(cidr, prefix):
    """
    Todo CIDR /16 válido llega intacto a `Default` de `VpcCidr`, y la plantilla deriva de él las cuatro subredes
    con Fn::Cidr; con cualquier otro prefijo el generador rechaza el valor.

    **Validates: Requirements 28.2**
    """
    template = cfn.load_template_text(gp.VPCTemplateGenerator.generate(cidr))
    assert template["Parameters"]["VpcCidr"]["Default"] == cidr
    subnets = cfn.resources_of_type(template, "AWS::EC2::Subnet")
    assert len(subnets) == 4 and all("Fn::Cidr" in str(spec["Properties"]["CidrBlock"]) for spec in subnets.values())
    with pytest.raises(ValueError):
        gp.VPCTemplateGenerator.generate(f"{cidr.split('/')[0]}/{prefix}")


# ---------------------------------------------------------------------------
# Secreto: lo genera el stack; ningún parámetro secreto
# ---------------------------------------------------------------------------

def test_rds_template_has_no_secret_parameters_and_every_parameter_has_a_default(reference_run):
    """**Validates: Requirements 5.4**"""
    rds = _load(reference_run, "template-rds.yaml")
    parameters = rds["Parameters"]
    assert set(parameters) == {"EnvironmentName", "DBName"}, sorted(parameters)
    assert all("Default" in spec for spec in parameters.values()), "Un parámetro obligatorio rompe un despliegue sin parámetros"
    assert not any(spec.get("NoEcho") for spec in parameters.values())


def test_the_stack_generates_the_secret_and_the_cluster_reads_it_by_dynamic_reference(reference_run):
    """**Validates: Requirements 5.4**"""
    rds = _load(reference_run, "template-rds.yaml")
    (secret,) = cfn.resources_of_type(rds, "AWS::SecretsManager::Secret").values()
    generate = secret["Properties"]["GenerateSecretString"]
    assert generate["GenerateStringKey"] == "password" and "SecretString" not in secret["Properties"]
    assert cfn.resources_of_type(rds, "AWS::SecretsManager::SecretTargetAttachment")
    (cluster,) = cfn.resources_of_type(rds, "AWS::RDS::DBCluster").values()
    for field in ("MasterUsername", "MasterUserPassword"):
        value = str(cluster["Properties"][field])
        assert "{{resolve:secretsmanager:" in value, f"{field} no es una referencia dinámica: {value}"
    username = json.loads(generate["SecretStringTemplate"])["username"]
    assert username != "admin", "`admin` es una palabra reservada de Aurora PostgreSQL"


# ---------------------------------------------------------------------------
# cfn-lint sin hallazgos y sin reglas silenciadas
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", TEMPLATES)
def test_templates_have_no_cfn_lint_findings_at_any_level_and_silence_no_rule(reference_run, name):
    """
    `sam validate --lint` trata cualquier hallazgo de cfn-lint, también las advertencias, como fallo: la plantilla
    no puede tener ninguno ni ocultarlos con `Metadata: cfn-lint: config: ignore_checks`.

    **Validates: Requirements 5.2, 28.1**
    """
    findings = cfn.lint_findings(reference_run.path(name))
    assert findings == [], [(f["Rule"]["Id"], f["Message"][:100]) for f in findings]
    assert "cfn-lint" not in (_load(reference_run, name).get("Metadata") or {})


def test_engine_version_is_a_15x_release_and_not_the_retired_15_4(reference_run):
    """**Validates: Requirements 28.1**"""
    rds = _load(reference_run, "template-rds.yaml")
    (cluster,) = cfn.resources_of_type(rds, "AWS::RDS::DBCluster").values()
    version = cluster["Properties"]["EngineVersion"]
    assert isinstance(version, str) and version.startswith("15.") and version != "15.4", version
    assert version == gp.AURORA_ENGINE_VERSION
