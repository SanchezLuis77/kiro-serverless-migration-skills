"""
test_s02_security_groups.py: reglas del grupo de seguridad de la base de datos del Skill 02 (R5.1, R5.2, R28.1; C02.4).

`template-rds.yaml` crea el clúster Aurora y el RDS Proxy con el mismo grupo de seguridad, el que exporta
`template-vpc.yaml` como `<ENTORNO>-RDSSG` (recurso `RDSSecurityGroup`). El proxy abre sus conexiones hacia el
clúster desde ese grupo, de modo que el grupo debe admitir TCP 5432 desde sí mismo además de desde las Lambdas
(`LambdaSecurityGroup`). La regla hacia sí mismo va en un recurso `AWS::EC2::SecurityGroupIngress` aparte: escrita
dentro del grupo, el grupo dependería de sí mismo (dependencia circular).

Qué comprueba:

  1. El grupo compartido por el proxy y el clúster tiene una regla de entrada TCP 5432 cuyo origen es él mismo, con
     descripción, y es un recurso aparte.
  2. La regla desde `LambdaSecurityGroup` se conserva.
  3. Ninguna regla de entrada del grupo de la base usa un CIDR (`CidrIp`, `CidrIpv6`) ni `0.0.0.0/0`.
  4. `template-vpc.yaml` no da hallazgos de cfn-lint (de ningún nivel) y, si `sam` está instalado,
     `sam validate --lint` pasa.

Estas pruebas leen las plantillas: demuestran que la regla existe y valida. Que la conectividad real funcione
solo se puede probar desplegando, y no se hace aquí.

Los analizadores tienen controles (`test_control_*`) que no dependen del Skill: aceptan una plantilla mínima que
cumple y rechazan una variante por criterio, para que las pruebas sobre la salida real no pasen en vacío.

Reutiliza `_test_support`: `cfn` (lectura de plantillas y cfn-lint) y `skill_registry.run_skill`.

Uso:
    python -m pytest skills/skill-02-persistence/scripts/tests/test_s02_security_groups.py -v
"""
import copy
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import pytest

from _test_support import cfn
from _test_support.skill_registry import DEFAULT_MANIFEST, SkillEntry, SkillRun, child_env, run_skill

DB_PORT = 5432

#: Descripción de una regla de grupo de seguridad que EC2 acepta: hasta 255 caracteres entre a-z, A-Z, 0-9,
#: espacios y `._-:/()#,@[]+=&;{}!$*` (documentación de la API de EC2). No admite tildes ni eñes.
RULE_DESCRIPTION = re.compile(r"[a-zA-Z0-9 ._\-:/()#,@\[\]+=&;{}!$*]{1,255}")

VPC_TEMPLATE = "template-vpc.yaml"
RDS_TEMPLATE = "template-rds.yaml"
LAMBDA_GROUP = "LambdaSecurityGroup"
DB_GROUP = "RDSSecurityGroup"

SAM = shutil.which("sam")
SAM_MISSING_REASON = (
    "SAM CLI no está en el PATH: se omite solo `sam validate --lint` (R28.1 lo exige WHERE SAM_CLI está "
    "instalado). La comprobación de cfn-lint y las reglas del grupo sí se ejecutan."
)


def _entry() -> SkillEntry:
    """El Skill 02 con `--manifest`, `--monolith` y `--output` estándar (opciones por defecto)."""
    return SkillEntry(
        folder="skill-02-persistence",
        script="generate_persistence.py",
        args=("--manifest", "{manifest}", "--monolith", "{monolith}", "--output", "{out}"),
        manifest=DEFAULT_MANIFEST,
    )


@pytest.fixture(scope="module")
def default_run(tmp_path_factory) -> SkillRun:
    """Una ejecución con las opciones por defecto sobre el Monolito_Referencia."""
    return run_skill(_entry(), tmp_path_factory.mktemp("s02-security-groups")).require_success()


@pytest.fixture(scope="module")
def vpc(default_run) -> Dict[str, Any]:
    return cfn.load_template(default_run.path(VPC_TEMPLATE))


@pytest.fixture(scope="module")
def rds(default_run) -> Dict[str, Any]:
    return cfn.load_template(default_run.path(RDS_TEMPLATE))


# ---------------------------------------------------------------------------
# Lectura de las plantillas
# ---------------------------------------------------------------------------

def _target(value: Any) -> Optional[str]:
    """Recurso al que apunta `!Ref X` o `!GetAtt X.GroupId`; None si el valor es otra cosa."""
    if isinstance(value, dict) and set(value) == {"Ref"}:
        return value["Ref"]
    if isinstance(value, dict) and set(value) == {"Fn::GetAtt"} and isinstance(value["Fn::GetAtt"], list):
        return value["Fn::GetAtt"][0]
    return None


def _imported_names(value: Any, defaults: Dict[str, str]) -> Set[str]:
    """Nombres de exportación (resueltos con los valores por defecto) que importa una lista de `Fn::ImportValue`."""
    items = value if isinstance(value, list) else [value]
    return {cfn.resolve(item["Fn::ImportValue"], defaults)
            for item in items if isinstance(item, dict) and "Fn::ImportValue" in item}


def vpc_export_targets(vpc_template: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """Nombre de exportación de `template-vpc.yaml` -> recurso de la plantilla al que apunta su salida."""
    defaults = cfn.parameter_defaults(vpc_template)
    return {
        cfn.resolve(output["Export"]["Name"], defaults): _target(output.get("Value"))
        for output in (vpc_template.get("Outputs") or {}).values()
        if isinstance(output, dict) and output.get("Export")
    }


def groups_of(rds_template: Dict[str, Any], vpc_template: Dict[str, Any], resource_type: str) -> Set[str]:
    """Grupos de seguridad de `template-vpc.yaml` que usan los recursos de ese tipo de `template-rds.yaml`."""
    defaults = cfn.parameter_defaults(rds_template)
    exports = vpc_export_targets(vpc_template)
    groups: Set[str] = set()
    for spec in cfn.resources_of_type(rds_template, resource_type).values():
        for name in _imported_names(spec["Properties"].get("VpcSecurityGroupIds"), defaults):
            assert name in exports, f"{resource_type} importa {name}, que {VPC_TEMPLATE} no exporta: {sorted(exports)}"
            groups.add(exports[name])
    return groups


def ingress_rules(vpc_template: Dict[str, Any], group: str) -> List[Dict[str, Any]]:
    """Reglas de entrada del grupo: las escritas dentro de él y las de recursos `AWS::EC2::SecurityGroupIngress` aparte."""
    resource = (vpc_template.get("Resources") or {}).get(group)
    assert resource is not None, f"{VPC_TEMPLATE} no declara el grupo {group}"
    rules = [{"_where": f"{group}.SecurityGroupIngress", **rule}
             for rule in resource.get("Properties", {}).get("SecurityGroupIngress") or []]
    for name, spec in cfn.resources_of_type(vpc_template, "AWS::EC2::SecurityGroupIngress").items():
        if _target(spec["Properties"].get("GroupId")) == group:
            rules.append({"_where": name, **spec["Properties"]})
    return rules


def admits_tcp_port(rule: Dict[str, Any], port: int = DB_PORT) -> bool:
    protocol = str(rule.get("IpProtocol")).lower()
    if protocol == "-1":
        return True
    if protocol not in ("tcp", "6"):
        return False
    return int(rule.get("FromPort", -1)) <= port <= int(rule.get("ToPort", -1))


def rules_from(rules: List[Dict[str, Any]], source: str) -> List[Dict[str, Any]]:
    """Reglas de TCP 5432 cuyo origen es el grupo de seguridad `source`."""
    return [rule for rule in rules
            if admits_tcp_port(rule) and _target(rule.get("SourceSecurityGroupId")) == source]


def self_rule_findings(vpc_template: Dict[str, Any], group: str = DB_GROUP) -> List[str]:
    """Qué le falta a la regla TCP 5432 del grupo hacia sí mismo (lista vacía si cumple)."""
    rules = rules_from(ingress_rules(vpc_template, group), group)
    if not rules:
        return [f"{group} no tiene una regla de entrada TCP {DB_PORT} cuyo origen sea {group}: el RDS Proxy y el "
                f"clúster comparten ese grupo y el tráfico del proxy al clúster no está permitido"]
    findings = []
    separate = [rule for rule in rules if not rule["_where"].endswith(".SecurityGroupIngress")]
    if not separate:
        findings.append(f"la regla de {group} hacia sí mismo está escrita dentro del grupo (dependencia circular); "
                        f"debe ser un recurso AWS::EC2::SecurityGroupIngress aparte")
    descriptions = [rule["Description"] for rule in rules if isinstance(rule.get("Description"), str)]
    if not any(text.strip() for text in descriptions):
        findings.append(f"la regla de {group} hacia sí mismo no tiene Description (texto)")
    elif not any(RULE_DESCRIPTION.fullmatch(text) for text in descriptions):
        findings.append(f"la Description de la regla de {group} hacia sí mismo usa caracteres que EC2 no admite "
                        f"(sin tildes ni eñes; solo letras, dígitos, espacios y ._-:/()#,@[]+=&;{{}}!$*): {descriptions}")
    return findings


def cidr_findings(vpc_template: Dict[str, Any], group: str = DB_GROUP) -> List[str]:
    """Reglas de entrada del grupo de la base que usan un CIDR o abren a todo internet."""
    return [f"{rule['_where']}: la regla de entrada usa {key}={rule[key]!r}"
            for rule in ingress_rules(vpc_template, group)
            for key in ("CidrIp", "CidrIpv6") if key in rule]


def groups_admitting_database_port(vpc_template: Dict[str, Any]) -> Set[str]:
    """Grupos de seguridad de la plantilla con alguna regla de entrada que admite TCP 5432."""
    groups = cfn.resources_of_type(vpc_template, "AWS::EC2::SecurityGroup")
    return {group for group in groups if any(admits_tcp_port(rule) for rule in ingress_rules(vpc_template, group))}


# ---------------------------------------------------------------------------
# El diseño de partida: el proxy y el clúster comparten el grupo de la base
# ---------------------------------------------------------------------------

def test_the_rds_proxy_and_the_cluster_share_the_database_security_group(vpc, rds):
    """
    Si el diseño cambiara (grupos distintos para el proxy y el clúster), la regla hacia sí mismo dejaría de ser la
    correcta y esta prueba falla para que se adapte.

    **Validates: Requirements 5.1**
    """
    assert groups_of(rds, vpc, "AWS::RDS::DBCluster") == {DB_GROUP}
    assert groups_of(rds, vpc, "AWS::RDS::DBProxy") == {DB_GROUP}


def test_the_database_group_is_the_only_one_with_ingress_rules_to_the_database_port(vpc):
    """**Validates: Requirements 5.1**"""
    assert groups_admitting_database_port(vpc) == {DB_GROUP}


# ---------------------------------------------------------------------------
# 1. Regla del grupo de la base hacia sí mismo (proxy -> clúster)
# ---------------------------------------------------------------------------

def test_the_database_group_admits_tcp_5432_from_itself(vpc):
    """
    El RDS Proxy y el clúster usan el mismo grupo: sin una regla cuyo origen sea el propio grupo, el proxy no puede
    abrir conexiones hacia el clúster.

    **Validates: Requirements 5.1**
    """
    assert self_rule_findings(vpc) == []


# ---------------------------------------------------------------------------
# 2. La regla desde las Lambdas se conserva
# ---------------------------------------------------------------------------

def test_the_database_group_still_admits_tcp_5432_from_the_lambda_group(vpc):
    """**Validates: Requirements 5.1**"""
    assert rules_from(ingress_rules(vpc, DB_GROUP), LAMBDA_GROUP), (
        f"{DB_GROUP} ya no admite TCP {DB_PORT} desde {LAMBDA_GROUP}: {ingress_rules(vpc, DB_GROUP)}")


# ---------------------------------------------------------------------------
# 3. Ninguna regla de entrada de la base usa un CIDR
# ---------------------------------------------------------------------------

def test_no_ingress_rule_of_the_database_group_uses_a_cidr(vpc):
    """Mínimo privilegio (ETI): la base solo admite tráfico de otros grupos de seguridad, nunca de un CIDR."""
    assert cidr_findings(vpc) == []


# ---------------------------------------------------------------------------
# 4. cfn-lint y sam validate --lint sobre la plantilla
# ---------------------------------------------------------------------------

def test_the_vpc_template_has_no_cfn_lint_findings(default_run):
    """**Validates: Requirements 5.2**"""
    findings = [f"{f['Rule']['Id']} línea {f['Location']['Start']['LineNumber']}: {f['Message']}"
                for f in cfn.lint_findings(default_run.path(VPC_TEMPLATE))]
    assert findings == []


@pytest.mark.skipif(SAM is None, reason=SAM_MISSING_REASON)
def test_sam_validate_lint_passes_on_the_vpc_template(default_run):
    """**Validates: Requirements 28.1**"""
    template = default_run.path(VPC_TEMPLATE)
    proc = subprocess.run(
        [SAM, "validate", "--lint", "-t", str(template)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(template.parent),
        env=child_env({"SAM_CLI_TELEMETRY": "0", "AWS_EC2_METADATA_DISABLED": "true"}), timeout=300,
    )
    output = (proc.stdout + proc.stderr).strip()
    assert proc.returncode == 0, f"sam validate --lint terminó con código {proc.returncode}:\n{output[-900:]}"


# ---------------------------------------------------------------------------
# Controles: los analizadores marcan lo que deben marcar
# ---------------------------------------------------------------------------

def _minimal_vpc() -> Dict[str, Any]:
    """Plantilla mínima que cumple los criterios 1 a 3."""
    return {"Resources": {
        LAMBDA_GROUP: {"Type": "AWS::EC2::SecurityGroup", "Properties": {}},
        DB_GROUP: {"Type": "AWS::EC2::SecurityGroup", "Properties": {"SecurityGroupIngress": [
            {"IpProtocol": "tcp", "FromPort": DB_PORT, "ToPort": DB_PORT,
             "SourceSecurityGroupId": {"Ref": LAMBDA_GROUP}}]}},
        "DBSelfIngress": {"Type": "AWS::EC2::SecurityGroupIngress", "Properties": {
            "GroupId": {"Ref": DB_GROUP}, "SourceSecurityGroupId": {"Ref": DB_GROUP},
            "IpProtocol": "tcp", "FromPort": DB_PORT, "ToPort": DB_PORT, "Description": "Proxy al cluster"}},
    }}


def test_control_the_minimal_template_meets_the_criteria():
    template = _minimal_vpc()
    assert self_rule_findings(template) == []
    assert cidr_findings(template) == []
    assert rules_from(ingress_rules(template, DB_GROUP), LAMBDA_GROUP)
    assert groups_admitting_database_port(template) == {DB_GROUP}


def test_control_a_missing_self_rule_is_reported():
    template = _minimal_vpc()
    del template["Resources"]["DBSelfIngress"]
    assert self_rule_findings(template) != []


def test_control_a_self_rule_with_another_port_or_without_a_description_is_reported():
    wrong_port = _minimal_vpc()
    wrong_port["Resources"]["DBSelfIngress"]["Properties"].update(FromPort=3306, ToPort=3306)
    assert self_rule_findings(wrong_port) != []

    no_description = _minimal_vpc()
    del no_description["Resources"]["DBSelfIngress"]["Properties"]["Description"]
    assert self_rule_findings(no_description) != []

    accented = _minimal_vpc()
    accented["Resources"]["DBSelfIngress"]["Properties"]["Description"] = "Del proxy al clúster"
    assert self_rule_findings(accented) != []


def test_control_a_self_rule_written_inside_the_group_is_reported_as_circular():
    template = _minimal_vpc()
    inline = copy.deepcopy(template["Resources"]["DBSelfIngress"]["Properties"])
    del template["Resources"]["DBSelfIngress"]
    del inline["GroupId"]
    template["Resources"][DB_GROUP]["Properties"]["SecurityGroupIngress"].append(inline)
    assert any("circular" in finding for finding in self_rule_findings(template))


@pytest.mark.parametrize("key, value", [("CidrIp", "10.0.0.0/16"), ("CidrIp", "0.0.0.0/0"), ("CidrIpv6", "::/0")])
def test_control_a_cidr_ingress_rule_is_reported_inline_and_as_a_separate_resource(key, value):
    inline = _minimal_vpc()
    inline["Resources"][DB_GROUP]["Properties"]["SecurityGroupIngress"].append(
        {"IpProtocol": "tcp", "FromPort": DB_PORT, "ToPort": DB_PORT, key: value})
    assert cidr_findings(inline) != []

    separate = _minimal_vpc()
    separate["Resources"]["PublicIngress"] = {"Type": "AWS::EC2::SecurityGroupIngress", "Properties": {
        "GroupId": {"Fn::GetAtt": [DB_GROUP, "GroupId"]}, "IpProtocol": "tcp",
        "FromPort": DB_PORT, "ToPort": DB_PORT, key: value}}
    assert cidr_findings(separate) != []


def test_control_a_rule_from_a_cidr_on_another_group_is_not_attributed_to_the_database_group():
    template = _minimal_vpc()
    template["Resources"][LAMBDA_GROUP]["Properties"]["SecurityGroupIngress"] = [
        {"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443, "CidrIp": "0.0.0.0/0"}]
    assert cidr_findings(template) == []
    assert groups_admitting_database_port(template) == {DB_GROUP}
