"""
Plan de despliegue de MET-3 y tarifas (tarea 25.2; R22.7, R22.10, R22.14 a R22.17).
  - el plan despliega, en el orden de las guias de los Skills, VPC, RDS, SSM, authorizer, S3, API de la fase final, funcion
    prefirmada y observabilidad; las fases 0 a 4 se declaran no desplegadas;
  - cada plantilla existe en la salida de T3 y pasa cfn-lint; el plan solo pasa parametros que la plantilla declara y
    suministra todos los que no tienen valor por defecto; los secretos no se escriben en el plan;
  - cada ImportValue de una plantilla lo exporta un stack anterior del plan y la limpieza borra en el orden inverso;
  - ninguna plantilla exige una imagen de contenedor propia;
  - las tarifas tienen fuente, fecha y estado (`verificada` o `no verificada`), y cubren los recursos con costo por hora.
"""
import json
import re
from pathlib import Path

import pytest

from _test_support import cfn

REPO = Path(__file__).resolve().parents[3]
PLAN_FILE = REPO / "experiment" / "treatment-3" / "deploy-plan.json"
RATES_FILE = REPO / "experiment" / "cost-rates.json"
CLEANUP = REPO / "experiment" / "treatment-3" / "cleanup_infrastructure.ps1"
OUTPUT = REPO / "experiment" / "treatment-3" / "output"
PLAN = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
RATES = json.loads(RATES_FILE.read_text(encoding="utf-8"))
PREFIX = "kiro-migration"
EXPECTED_ORDER = ["vpc", "rds", "ssm", "authorizer", "s3", "api", "presigned-lambda", "observability"]
STACKS = {stack["name"]: stack for stack in PLAN["stacks"]}
TEMPLATES = {name: cfn.load_template(REPO / stack["template"]) for name, stack in STACKS.items()}
ORIGINS = {"literal", "env", "stack_output"}
BILLABLE = {"AWS::EC2::NatGateway", "AWS::EC2::EIP", "AWS::RDS::DBInstance", "AWS::RDS::DBProxy",
            "AWS::ElasticLoadBalancingV2::LoadBalancer", "AWS::SecretsManager::Secret", "AWS::CloudWatch::Alarm",
            "AWS::CloudWatch::Dashboard"}


def literal_parameters(name):
    return {key: item["value"] for key, item in STACKS[name]["parameters"].items() if item["origin"] == "literal"}


# --- Estructura del plan ---------------------------------------------------------------------------
def test_the_plan_names_the_project_environment_bucket_and_session_length():
    assert PLAN["project_prefix"] == PREFIX and PLAN["environment_name"] == "taller"
    assert re.fullmatch(r"kiro-lambda-code-<cuenta>-<n>", PLAN["code_bucket"])
    assert PLAN["session_hours"] > 0 and PLAN["deploy_tool"] == "sam deploy"


def test_the_stacks_are_in_the_order_of_the_guides():
    assert [name.removeprefix(PREFIX + "-") for name in STACKS] == EXPECTED_ORDER
    assert all(name.startswith(PREFIX + "-") for name in STACKS)


def test_each_stack_has_template_build_capabilities_parameters_and_container_flag():
    for name, stack in STACKS.items():
        assert {"name", "template", "build", "capabilities", "parameters", "requires_container_image"} <= set(stack), name
        assert isinstance(stack["build"], bool) and isinstance(stack["capabilities"], list)
        assert all(item["origin"] in ORIGINS for item in stack["parameters"].values()), name
        assert (REPO / stack["template"]).is_file(), stack["template"]


def test_no_template_requires_a_container_image():
    assert not any(stack["requires_container_image"] for stack in STACKS.values())
    container_types = {"AWS::ECS::Service", "AWS::ECS::TaskDefinition", "AWS::AppRunner::Service"}
    for template_path in OUTPUT.rglob("template-*.yaml"):
        types = {resource["Type"] for resource in cfn.load_template(template_path).get("Resources", {}).values()}
        assert not types & container_types, template_path.name


def test_the_final_phase_is_deployed_and_the_earlier_phases_are_declared_not_deployed():
    assert PLAN["final_phase"] == 5 and PLAN["phases_not_deployed"] == [0, 1, 2, 3, 4]
    assert STACKS[f"{PREFIX}-api"]["template"].endswith("phases/template-api-phase-5.yaml")
    for phase in range(1, 5):
        assert (OUTPUT / "strangler" / "phases" / f"template-api-phase-{phase}.yaml").is_file()
    assert (OUTPUT / "strangler" / "template-api-gateway.yaml").is_file()


@pytest.mark.parametrize("name", list(STACKS))
def test_each_planned_template_passes_cfn_lint(name):
    assert cfn.lint_errors(REPO / STACKS[name]["template"]) == []


# --- Parametros ------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", list(STACKS))
def test_the_plan_passes_only_declared_parameters_and_all_the_required_ones(name):
    declared = TEMPLATES[name].get("Parameters", {})
    supplied = set(STACKS[name]["parameters"])
    assert supplied <= set(declared), f"{name}: parametros que la plantilla no declara: {supplied - set(declared)}"
    required = {key for key, value in declared.items() if "Default" not in value}
    assert required <= supplied, f"{name}: faltan los obligatorios {required - supplied}"


@pytest.mark.parametrize("name", list(STACKS))
def test_secret_parameters_are_never_written_in_the_plan(name):
    for key, item in STACKS[name]["parameters"].items():
        declared = TEMPLATES[name]["Parameters"][key]
        if declared.get("NoEcho"):
            assert item["origin"] == "env" and item.get("secret") is True, f"{name}.{key}"
        assert "value" not in item or not declared.get("NoEcho")


def test_stack_outputs_come_from_an_earlier_stack_that_declares_that_output():
    names = list(STACKS)
    for position, name in enumerate(names):
        for key, item in STACKS[name]["parameters"].items():
            if item["origin"] != "stack_output":
                continue
            assert item["stack"] in names[:position], f"{name}.{key} usa un stack que aun no existe"
            assert item["output"] in TEMPLATES[item["stack"]]["Outputs"], f"{name}.{key}"


def test_the_function_packages_match_the_final_phase_code_keys():
    modules = PLAN["function_packages"]["modules"]
    assert [m["module"] for m in modules] == ["auth", "clientes", "servicios", "transacciones", "reportes"]
    api = STACKS[f"{PREFIX}-api"]["parameters"]
    for entry in modules:
        parameter = entry["module"].capitalize() + "CodeKey"
        assert api[parameter] == {"origin": "literal", "value": entry["key"]}
        assert (REPO / PLAN["function_packages"]["handlers_root"] / "functions" / entry["module"] / "handler.py").is_file()


# --- Dependencias y limpieza -----------------------------------------------------------------------
def _exports_and_imports():
    exported_by, imports = {}, {}
    for name in STACKS:
        extra = literal_parameters(name)
        for export in cfn.exports(TEMPLATES[name], dict(extra, **{"AWS::StackName": name})):
            exported_by[export] = name
        imports[name] = cfn.imports(TEMPLATES[name], extra)
    return exported_by, imports


def test_every_imported_value_is_exported_by_an_earlier_stack_of_the_plan():
    exported_by, imports = _exports_and_imports()
    names = list(STACKS)
    for name, needed in imports.items():
        for value in needed:
            assert value in exported_by, f"{name} importa {value}, que ningun stack del plan exporta"
            assert names.index(exported_by[value]) < names.index(name), f"{name} debe ir despues de {exported_by[value]}"


def test_the_order_respects_the_dependencies_the_guides_describe():
    order = [name.removeprefix(PREFIX + "-") for name in STACKS]
    for first, second in (("vpc", "rds"), ("rds", "ssm"), ("ssm", "api"), ("authorizer", "api"), ("s3", "api"),
                          ("s3", "presigned-lambda"), ("authorizer", "presigned-lambda"), ("api", "observability"),
                          ("rds", "observability")):
        assert order.index(first) < order.index(second), (first, second)


def test_cleanup_deletes_every_planned_stack_dependents_first():
    text = CLEANUP.read_text(encoding="utf-8")
    block = text.split("$StacksToDelete = @(")[1].split(")")[0]
    deleted = re.findall(r'"\$ProjectPrefix-([a-z0-9-]+)"', block)
    exported_by, imports = _exports_and_imports()
    for name in STACKS:
        short = name.removeprefix(PREFIX + "-")
        assert short in deleted, f"la limpieza no borra {short}"
    for name, needed in imports.items():
        for value in needed:
            dependency = exported_by[value]
            assert deleted.index(name.removeprefix(PREFIX + "-")) < deleted.index(dependency.removeprefix(PREFIX + "-")), (
                f"{name} importa de {dependency}: debe borrarse antes")


def test_cleanup_verifies_every_stack_state_the_code_bucket_and_the_final_cluster_snapshot():
    text = CLEANUP.read_text(encoding="utf-8")
    verification = text[text.index("PHASE 3: VERIFY"):]
    assert "DELETE_COMPLETE" in verification and "--stack-status-filter" not in verification
    assert "kiro-lambda-code-*" in verification
    assert "delete-db-cluster-snapshot" in text


# --- Tarifas ---------------------------------------------------------------------------------------
def test_each_rate_has_a_source_a_date_a_status_and_a_number():
    assert RATES["region"] == "us-east-1" and RATES["currency"] == "USD" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", RATES["consulted"])
    for rate in RATES["rates"]:
        assert rate["source"].startswith("https://") and rate["source_detail"], rate["id"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", rate["consulted"]), rate["id"]
        assert rate["status"] in ("verificada", "no verificada"), rate["id"]
        assert rate["unit"] in ("hora", "ACU-hora", "mes") and isinstance(rate["usd_per_unit"], (int, float)) and rate["usd_per_unit"] > 0
        if rate["status"] == "verificada":
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", rate["price_list_published"]), rate["id"]
        else:
            assert rate["unverified"], rate["id"]


def test_the_rates_cover_every_billable_resource_type_in_the_planned_templates():
    present = {resource["Type"] for template in TEMPLATES.values() for resource in template.get("Resources", {}).values()} & BILLABLE
    covered = {resource_type for rate in RATES["rates"] for resource_type in rate["resource_types"]}
    assert present <= covered, present - covered
    assert {"AWS::EC2::NatGateway", "AWS::RDS::DBInstance", "AWS::RDS::DBProxy"} <= present


def test_unverified_assumptions_and_unverified_rates_are_flagged_not_hidden():
    unverified = [rate["id"] for rate in RATES["rates"] if rate["status"] == "no verificada"]
    assert unverified == ["cloudwatch_dashboard"]
    proxy = next(rate for rate in RATES["rates"] if rate["id"] == "rds_proxy_serverless_v2")
    assert "8 ACU" in proxy["assumption"] and "8 ACU" in proxy["unverified"][0]
    assert RATES["usage_based_not_estimated"]["reason"]