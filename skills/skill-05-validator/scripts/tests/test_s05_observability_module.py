"""
test_s05_observability_module.py: API de `observability.py` (tarea 16.19, C05.4; R17.1 a R17.4; cláusulas OG, OE3, ALC-T
y ALC-X; fila 10 de `docs/ITERACION_SKILL_05.md`).
`ObservabilityBuilder` lee el Manifiesto (un diccionario, opcional) y las plantillas de la salida de los Skills 02 a 04
(con `template_inventory.py`) y devuelve los archivos de `observability/` como bytes; `write` los escribe. No modifica
nada fuera de esa carpeta (ni los handlers) y no ejecuta nada. El contrato de `--generate observability` sobre la salida
real del Monolito_Referencia (7 funciones, alarmas, tableros, cfn-lint, GAP-09, Property 31) lo fija
`test_s05_observability.py` con el Validador como subproceso; este archivo no lo repite y fija la API del módulo con
entradas sintéticas y pequeñas (sin ejecutar los Skills 01 a 04 ni cfn-lint).
Qué fija este archivo
  * API: `ObservabilityBuilder(manifest, serverless_dir).build(observability_dir=None)` devuelve `ObservabilityOutput`
    (`files`: ruta relativa a `observability/` -> bytes, con `template-observability.yaml` y `OBSERVABILITY_GUIDE.md`;
    `notes`: avisos en español; `destination`) y no toca el disco; `write(observability_dir=None)` escribe exactamente
    esos archivos (UTF-8 sin BOM, LF) en `<serverless_dir>/observability` por defecto;
    `generate_observability(ruta_del_manifiesto, serverless_dir, observability_dir=None)` lee el Manifiesto (con o sin
    BOM), escribe y devuelve lo mismo; un Manifiesto ilegible lanza `ObservabilityError` (subclase de `ValueError`) con
    el nombre del archivo y sin la carpeta. Con el Manifiesto `None` el módulo trabaja solo con las plantillas.
  * Qué plantillas cuentan: la plantilla de la última fase del API (el número de fase se compara como número), las demás
    plantillas de la salida que definen funciones (authorizer, prefirmada...) y la de la base de datos; no cuentan las
    fases anteriores ni el rollback ni lo ya generado en `observability/`, `operations/` o `validation/`.
  * Nombres de las funciones: un módulo exporta `<Id>Name` (se importa con `Fn::ImportValue`); una función de apoyo usa
    su `FunctionName` fijo, y los parámetros de esa expresión se heredan con su valor por defecto (`EnvironmentName` se
    comparte; los demás se renombran con el prefijo de la función). Sin ninguna de las dos, la función se informa en
    `notes` y no se cubre. Una función cuya plantilla ya define su grupo de logs no recibe un segundo grupo.
  * Recursos: por función tres alarmas, un grupo de logs con retención (salvo el propio) y un filtro de métricas; las
    alarmas del API (5XX y latencia, con `ApiName` y etapa; `ApiId` se importa) y de la base (proxy y capacidad de
    Aurora, con los nombres derivados de los exports); un tablero por módulo y uno de plataforma; un tema SNS con una
    suscripción condicional. Cada umbral es un parámetro `Number` propio con valor por defecto; solo se declaran los
    parámetros que algo usa.
  * Guía: nombra cada parámetro con su valor por defecto, el orden de despliegue (antes de la primera invocación), las
    advertencias comunes y los límites (sin registro de ejecución ni de acceso del API, handlers intactos).
  * Higiene del módulo y de lo generado: solo biblioteca estándar y el inventario hermano, sin programas externos ni
    red, Python 3.9, sin datos personales, bloque común `professional-review` con los textos de `_test_support/policy.py`,
    determinista (sin reloj).
Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_observability_module.py -q
"""
import ast
import copy
import hashlib
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

from _test_support import cfn, policy

SCRIPTS = Path(__file__).resolve().parent.parent
MODULE_PATH = SCRIPTS / "observability.py"

TEMPLATE_NAME = "template-observability.yaml"
GUIDE_NAME = "OBSERVABILITY_GUIDE.md"

ALLOWED_IMPORTS = {"dataclasses", "json", "pathlib", "re", "typing", "template_inventory"}
FORBIDDEN_IMPORTS = {"subprocess", "runpy", "importlib", "socket", "urllib", "http", "shutil", "ctypes", "multiprocessing",
                     "os", "datetime", "time"}
FORBIDDEN_BUILTINS = {"exec", "eval", "compile", "input", "__import__"}
FORBIDDEN_METHODS = {"system", "popen", "run", "Popen", "urlopen", "connect", "exec_module", "spec_from_file_location",
                     "import_module", "run_path", "run_module", "unlink", "rmdir", "rmtree", "rename", "replace", "now",
                     "today", "utcnow"}
# Cadenas privadas armadas por partes: este archivo es público y no debe contenerlas completas.
PRIVATE = ("lsan" + "cheor", "C:" + "\\Users", "Desk" + "top", "/ho" + "me/")
BEGIN_MARK, END_MARK = "# BEGIN common:professional-review", "# END common:professional-review"

#: Parámetros de umbral con el valor por defecto que fija la API (los documenta la guía).
THRESHOLDS = {"ErrorsThreshold": 1, "ThrottlesThreshold": 1, "DurationP95ThresholdMs": 5000, "Api5xxThreshold": 1,
              "ApiLatencyP95ThresholdMs": 3000, "ProxyConnectionsThreshold": 80, "AuroraCapacityThreshold": 1.5}


# ---------------------------------------------------------------------------
# Entradas sintéticas: una salida pequeña de los Skills 02 a 04
# ---------------------------------------------------------------------------

def function_block(name: str, extra: str = "") -> str:
    return (f"  {name}:\n    Type: AWS::Serverless::Function\n    Properties:\n      Handler: handler.handler\n"
            f"      Tracing: Active\n{extra}")


def name_output(name: str) -> str:
    return (f"  {name}Name:\n    Value: !Ref {name}\n    Export:\n      Name: !Sub '${{EnvironmentName}}-{name}Name'\n")


API_TEMPLATE = (
    "AWSTemplateFormatVersion: '2010-09-09'\nTransform: AWS::Serverless-2016-10-31\n"
    "Parameters:\n  EnvironmentName:\n    Type: String\n    Default: demo\n"
    "  ApiStageName:\n    Type: String\n    Default: v1\n"
    "Resources:\n"
    "  RestAPI:\n    Type: AWS::ApiGateway::RestApi\n    Properties:\n      Name: !Sub '${EnvironmentName}-api'\n"
    "  ApiStage:\n    Type: AWS::ApiGateway::Stage\n    Properties:\n      StageName: !Ref ApiStageName\n"
    "      RestApiId: !Ref RestAPI\n"
    + function_block("ClientesFunction") + function_block("MiModuloFunction") +
    "Outputs:\n  ApiId:\n    Value: !Ref RestAPI\n    Export:\n      Name: !Sub '${EnvironmentName}-ApiId'\n"
    + name_output("ClientesFunction") + name_output("MiModuloFunction"))

#: Fase anterior (número 2) y rollback: definen una función que la última fase no tiene; no deben contarse.
OLD_PHASE = API_TEMPLATE.replace("Resources:\n", "Resources:\n" + function_block("SoloFase2Function"), 1) \
    + name_output("SoloFase2Function")
ROLLBACK = API_TEMPLATE.replace("Resources:\n", "Resources:\n" + function_block("SoloRollbackFunction"), 1) \
    + name_output("SoloRollbackFunction")

AUTHORIZER_TEMPLATE = (
    "AWSTemplateFormatVersion: '2010-09-09'\nTransform: AWS::Serverless-2016-10-31\n"
    "Parameters:\n  EnvironmentName:\n    Type: String\n    Default: demo\n"
    "Resources:\n"
    + function_block("AuthorizerFunction", "      FunctionName: !Sub '${EnvironmentName}-jwt-authorizer'\n") +
    "  AuthorizerLogGroup:\n    Type: AWS::Logs::LogGroup\n    Properties:\n"
    "      LogGroupName: !Sub '/aws/lambda/${AuthorizerFunction}'\n      RetentionInDays: 7\n"
    "Outputs:\n  AuthorizerFunctionArn:\n    Value: !GetAtt AuthorizerFunction.Arn\n    Export:\n"
    "      Name: !Sub '${EnvironmentName}-AuthorizerFunctionArn'\n")

PRESIGNED_TEMPLATE = (
    "AWSTemplateFormatVersion: '2010-09-09'\nTransform: AWS::Serverless-2016-10-31\n"
    "Parameters:\n  Environment:\n    Type: String\n    Default: dev\n"
    "Resources:\n"
    + function_block("PresignedUrlFunction", "      FunctionName: !Sub 'upload-presigned-url-${Environment}'\n") +
    "Outputs:\n  PresignedUrlFunctionArn:\n    Value: !GetAtt PresignedUrlFunction.Arn\n    Export:\n"
    "      Name: !Sub '${AWS::StackName}-FunctionArn'\n")

RDS_TEMPLATE = (
    "AWSTemplateFormatVersion: '2010-09-09'\nTransform: AWS::Serverless-2016-10-31\n"
    "Parameters:\n  EnvironmentName:\n    Type: String\n    Default: demo\n"
    "Resources:\n  DBCluster:\n    Type: AWS::RDS::DBCluster\n    Properties:\n      Engine: aurora-postgresql\n"
    "Outputs:\n  DBClusterEndpoint:\n    Value: !GetAtt DBCluster.Endpoint.Address\n    Export:\n"
    "      Name: !Sub '${EnvironmentName}-DBClusterEndpoint'\n"
    "  DBProxyEndpoint:\n    Value: !GetAtt DBCluster.Endpoint.Address\n    Export:\n"
    "      Name: !Sub '${EnvironmentName}-DBProxyEndpoint'\n")

MANIFEST = {"modules": [{"name": "mi-modulo", "endpoints": []}, {"name": "clientes", "endpoints": []}]}


def put(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def make_serverless(root: Path, rds: bool = True, api: bool = True, authorizer: bool = True,
                    presigned: bool = True) -> Path:
    """`serverless-output/` sintético; cada pieza se puede omitir para probar las salidas parciales."""
    serverless = root / "serverless-output"
    serverless.mkdir(parents=True)
    if api:
        put(serverless, "strangler/phases/template-api-phase-2.yaml", OLD_PHASE)
        put(serverless, "strangler/phases/template-api-phase-10.yaml", API_TEMPLATE)
        put(serverless, "strangler/rollback/template-api-phase-10-without-clientes.yaml", ROLLBACK)
    if authorizer:
        put(serverless, "strangler/template-authorizer.yaml", AUTHORIZER_TEMPLATE)
    if presigned:
        put(serverless, "uploads/template-presigned-lambda.yaml", PRESIGNED_TEMPLATE)
    if rds:
        put(serverless, "persistence/template-rds.yaml", RDS_TEMPLATE)
    put(serverless, "uploads/presigned-function/handler.py", "def handler(event, context):\n    return {}\n")
    return serverless


@pytest.fixture(scope="module")
def ob():
    """El módulo bajo prueba, importado desde `scripts/`."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module("observability")


@pytest.fixture
def serverless(tmp_path) -> Path:
    return make_serverless(tmp_path)


def build(ob, serverless_dir: Path, manifest: Any = "default", destination: Any = None):
    chosen = copy.deepcopy(MANIFEST) if manifest == "default" else manifest
    return ob.ObservabilityBuilder(chosen, serverless_dir).build(destination)


def text_of(output, name: str) -> str:
    assert name in output.files, f"falta {name}; hay {sorted(output.files)}"
    return output.files[name].decode("utf-8")


def template_of(output) -> Dict[str, Any]:
    return cfn.load_template_text(text_of(output, TEMPLATE_NAME))


def files_on_disk(root: Path) -> List[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()) if root.exists() else []


def digests(root: Path) -> Dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def typed(tpl: Dict[str, Any], resource_type: str) -> Dict[str, Dict[str, Any]]:
    """Propiedades de los recursos de un tipo, por id lógico."""
    return {lid: (res.get("Properties") or {}) for lid, res in (tpl.get("Resources") or {}).items()
            if res.get("Type") == resource_type}


def alarms_of(tpl: Dict[str, Any], namespace: str, metric: str) -> Dict[str, Dict[str, Any]]:
    return {lid: props for lid, props in typed(tpl, "AWS::CloudWatch::Alarm").items()
            if props.get("Namespace") == namespace and props.get("MetricName") == metric}


def dimension(props: Dict[str, Any], name: str) -> Any:
    return {d["Name"]: d["Value"] for d in props.get("Dimensions") or []}.get(name)


def export_import(name: str) -> Dict[str, Any]:
    return {"Fn::ImportValue": {"Fn::Sub": "${EnvironmentName}-" + name}}


# ---------------------------------------------------------------------------
# API: build, write y generate_observability
# ---------------------------------------------------------------------------

def test_build_returns_the_template_and_the_guide_as_bytes_and_does_not_touch_the_disk(ob, serverless):
    before = files_on_disk(serverless)
    output = build(ob, serverless)
    assert sorted(output.files) == [GUIDE_NAME, TEMPLATE_NAME]
    assert all(isinstance(data, bytes) for data in output.files.values())
    assert output.destination == serverless / "observability"
    assert output.notes == []
    assert files_on_disk(serverless) == before


def test_build_can_aim_at_another_destination_without_changing_the_content(ob, serverless, tmp_path):
    default = build(ob, serverless)
    elsewhere = build(ob, serverless, destination=tmp_path / "otra" / "obs")
    assert elsewhere.destination == tmp_path / "otra" / "obs"
    assert elsewhere.files[TEMPLATE_NAME] == default.files[TEMPLATE_NAME]


def test_write_writes_exactly_the_built_files_with_utf8_without_bom_and_lf_and_nothing_else(ob, serverless):
    before = digests(serverless)
    output = ob.ObservabilityBuilder(copy.deepcopy(MANIFEST), serverless).write()
    folder = serverless / "observability"
    assert files_on_disk(folder) == sorted(output.files)
    for name, data in output.files.items():
        raw = (folder / name).read_bytes()
        assert raw == data and not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
        raw.decode("utf-8")
    after = digests(serverless)
    assert {p: h for p, h in after.items() if not p.startswith("observability/")} == before, "se tocó algo fuera de la carpeta"


def test_write_to_another_folder_leaves_the_serverless_folder_untouched(ob, serverless, tmp_path):
    before = digests(serverless)
    output = ob.ObservabilityBuilder(copy.deepcopy(MANIFEST), serverless).write(tmp_path / "salida" / "obs")
    assert output.destination == tmp_path / "salida" / "obs"
    assert files_on_disk(tmp_path / "salida" / "obs") == sorted(output.files)
    assert digests(serverless) == before


def test_the_same_inputs_give_the_same_bytes_whatever_the_manifest_order(ob, serverless):
    first = build(ob, serverless)
    reversed_manifest = {"modules": list(reversed(MANIFEST["modules"]))}
    assert build(ob, serverless, reversed_manifest).files == first.files
    assert build(ob, serverless).files == first.files


def test_generate_observability_reads_a_manifest_with_bom_writes_and_returns_the_output(ob, serverless, tmp_path):
    manifest = tmp_path / "migration-manifest.json"
    manifest.write_bytes(b"\xef\xbb\xbf" + json.dumps(MANIFEST).encode("utf-8"))
    output = ob.generate_observability(manifest, serverless)
    assert files_on_disk(serverless / "observability") == sorted(output.files) == [GUIDE_NAME, TEMPLATE_NAME]
    assert output.files == build(ob, serverless).files


@pytest.mark.parametrize("content", [None, "", "{no es json", "[1, 2]"], ids=["missing", "empty", "broken", "not-an-object"])
def test_an_unreadable_manifest_is_a_controlled_error_that_names_only_the_file(ob, serverless, tmp_path, content):
    manifest = tmp_path / "carpeta-privada" / "migration-manifest.json"
    if content is not None:
        put(tmp_path, "carpeta-privada/migration-manifest.json", content)
    with pytest.raises(ob.ObservabilityError) as raised:
        ob.generate_observability(manifest, serverless)
    message = str(raised.value)
    assert isinstance(raised.value, ValueError) and "migration-manifest.json" in message
    assert "carpeta-privada" not in message and str(tmp_path) not in message
    assert not (serverless / "observability").exists()


def test_without_a_manifest_the_modules_come_from_the_templates(ob, serverless):
    with_manifest = template_of(build(ob, serverless))
    for manifest in (None, {}, {"modules": []}):
        tpl = template_of(build(ob, serverless, manifest))
        assert sorted(typed(tpl, "AWS::CloudWatch::Dashboard")) == ["ClientesDashboard", "MiModuloDashboard",
                                                                    "PlatformDashboard"]
    names = {lid: props["DashboardName"] for lid, props in typed(with_manifest, "AWS::CloudWatch::Dashboard").items()}
    assert names["MiModuloDashboard"] == {"Fn::Sub": "${EnvironmentName}-mi-modulo"}
    assert names["ClientesDashboard"] == {"Fn::Sub": "${EnvironmentName}-clientes"}
    bare = {lid: props["DashboardName"] for lid, props in typed(template_of(build(ob, serverless, None)),
                                                                "AWS::CloudWatch::Dashboard").items()}
    assert bare["MiModuloDashboard"] == {"Fn::Sub": "${EnvironmentName}-mimodulo"}


# ---------------------------------------------------------------------------
# Qué plantillas cuentan
# ---------------------------------------------------------------------------

def function_ids(tpl: Dict[str, Any]) -> List[str]:
    """Bases de las funciones cubiertas, por las alarmas de errores de `AWS/Lambda`."""
    return sorted(lid[:-len("ErrorsAlarm")] for lid in alarms_of(tpl, "AWS/Lambda", "Errors"))


def test_only_the_last_phase_counts_and_phase_numbers_compare_as_numbers(ob, serverless):
    tpl = template_of(build(ob, serverless))
    assert function_ids(tpl) == ["Authorizer", "Clientes", "MiModulo", "PresignedUrl"]
    text = text_of(build(ob, serverless), TEMPLATE_NAME)
    assert "SoloFase2" not in text and "SoloRollback" not in text


def test_without_numbered_phases_the_initial_api_template_is_used(ob, tmp_path):
    serverless = make_serverless(tmp_path, api=False)
    put(serverless, "strangler/template-api-gateway.yaml", API_TEMPLATE)
    tpl = template_of(build(ob, serverless))
    assert function_ids(tpl) == ["Authorizer", "Clientes", "MiModulo", "PresignedUrl"]
    assert alarms_of(tpl, "AWS/ApiGateway", "5XXError")


def test_what_was_already_generated_is_not_read_back(ob, serverless):
    clean = build(ob, serverless)
    put(serverless, "observability/template-observability.yaml", API_TEMPLATE.replace("Clientes", "Previo"))
    put(serverless, "operations/template-extra.yaml", API_TEMPLATE.replace("Clientes", "Operaciones"))
    put(serverless, "validation/template-extra.yaml", API_TEMPLATE.replace("Clientes", "Validacion"))
    put(serverless, ".aws-sam/build/template.yaml", API_TEMPLATE.replace("Clientes", "Construida"))
    assert build(ob, serverless).files == clean.files


# ---------------------------------------------------------------------------
# Funciones: de dónde sale su nombre y qué recursos recibe cada una
# ---------------------------------------------------------------------------

def test_module_functions_are_imported_by_export_and_supporting_functions_use_their_fixed_name(ob, serverless):
    tpl = template_of(build(ob, serverless))
    errors = alarms_of(tpl, "AWS/Lambda", "Errors")
    assert dimension(errors["ClientesErrorsAlarm"], "FunctionName") == export_import("ClientesFunctionName")
    assert dimension(errors["MiModuloErrorsAlarm"], "FunctionName") == export_import("MiModuloFunctionName")
    assert dimension(errors["AuthorizerErrorsAlarm"], "FunctionName") == {"Fn::Sub": "${EnvironmentName}-jwt-authorizer"}
    assert dimension(errors["PresignedUrlErrorsAlarm"], "FunctionName") == {
        "Fn::Sub": "upload-presigned-url-${PresignedUrlEnvironment}"}


def test_the_environment_name_default_comes_from_the_api_template_and_a_foreign_parameter_keeps_its_default(ob, serverless):
    parameters = template_of(build(ob, serverless))["Parameters"]
    assert parameters["EnvironmentName"]["Default"] == "demo"
    assert parameters["PresignedUrlEnvironment"]["Default"] == "dev" and parameters["PresignedUrlEnvironment"]["Type"] == "String"
    assert "Environment" not in parameters, "el parámetro de la plantilla prefirmada se renombra con el prefijo de su función"
    assert parameters["ApiStageName"]["Default"] == "v1"


def test_every_function_gets_three_alarms_with_the_agreed_shape_and_its_own_threshold_parameter(ob, serverless):
    tpl = template_of(build(ob, serverless))
    expected = {"Errors": ("Errors", "Sum", "ErrorsThreshold"), "Throttles": ("Throttles", "Sum", "ThrottlesThreshold"),
                "Duration": ("Duration", None, "DurationP95ThresholdMs")}
    for base in ("Authorizer", "Clientes", "MiModulo", "PresignedUrl"):
        for signal, (metric, statistic, parameter) in expected.items():
            props = typed(tpl, "AWS::CloudWatch::Alarm")[f"{base}{signal}Alarm"]
            assert props["Namespace"] == "AWS/Lambda" and props["MetricName"] == metric
            assert props["Threshold"] == {"Ref": parameter}
            assert props["Period"] == 300 and props["EvaluationPeriods"] == 1
            assert props["ComparisonOperator"] == "GreaterThanOrEqualToThreshold" and props["TreatMissingData"] == "notBreaching"
            assert props["AlarmActions"] == [{"Ref": "AlertTopic"}]
            assert props.get("Statistic") == statistic
            assert props.get("ExtendedStatistic") == (None if statistic else "p95")


def test_module_log_groups_import_the_name_and_take_the_retention_from_a_parameter(ob, serverless):
    groups = typed(template_of(build(ob, serverless)), "AWS::Logs::LogGroup")
    assert sorted(groups) == ["ClientesLogGroup", "MiModuloLogGroup", "PresignedUrlLogGroup"]
    assert groups["ClientesLogGroup"]["LogGroupName"] == {"Fn::Sub": [
        "/aws/lambda/${FunctionName}", {"FunctionName": export_import("ClientesFunctionName")}]}
    assert groups["PresignedUrlLogGroup"]["LogGroupName"] == {"Fn::Sub": "/aws/lambda/upload-presigned-url-${PresignedUrlEnvironment}"}
    assert all(props["RetentionInDays"] == {"Ref": "LogRetentionDays"} for props in groups.values())


def test_a_function_whose_template_already_defines_its_log_group_gets_a_filter_but_no_second_group(ob, serverless):
    tpl = template_of(build(ob, serverless))
    assert "AuthorizerLogGroup" not in tpl["Resources"] and not [g for g in typed(tpl, "AWS::Logs::LogGroup") if "Authorizer" in g]
    filters = typed(tpl, "AWS::Logs::MetricFilter")
    assert filters["AuthorizerErrorLogsFilter"]["LogGroupName"] == {"Fn::Sub": "/aws/lambda/${EnvironmentName}-jwt-authorizer"}


def test_metric_filters_use_a_custom_namespace_a_pattern_and_a_distinct_metric_per_function(ob, serverless):
    filters = typed(template_of(build(ob, serverless)), "AWS::Logs::MetricFilter")
    assert sorted(filters) == ["AuthorizerErrorLogsFilter", "ClientesErrorLogsFilter", "MiModuloErrorLogsFilter",
                               "PresignedUrlErrorLogsFilter"]
    names = set()
    for lid, props in filters.items():
        assert props["FilterPattern"] and len(props["MetricTransformations"]) == 1
        (transformation,) = props["MetricTransformations"]
        assert transformation["MetricNamespace"] == {"Ref": "LogMetricsNamespace"} and transformation["MetricValue"] == "1"
        names.add(transformation["MetricName"])
    assert len(names) == len(filters)
    assert filters["ClientesErrorLogsFilter"]["LogGroupName"] == {"Ref": "ClientesLogGroup"}


def test_a_function_with_neither_an_exported_name_nor_a_fixed_name_is_noted_and_not_covered(ob, serverless):
    put(serverless, "strangler/phases/template-api-phase-10.yaml",
        API_TEMPLATE.replace("Resources:\n", "Resources:\n" + function_block("SinNombreFunction"), 1))
    output = build(ob, serverless)
    assert "SinNombre" not in text_of(output, TEMPLATE_NAME) and function_ids(template_of(output)) == [
        "Authorizer", "Clientes", "MiModulo", "PresignedUrl"]
    assert len(output.notes) == 1 and "SinNombreFunction" in output.notes[0] and "template-api-phase-10.yaml" in output.notes[0]
    assert "SinNombreFunction" in text_of(output, GUIDE_NAME)


def test_an_export_named_after_the_stack_cannot_be_imported_and_is_noted(ob, serverless):
    stack_named = API_TEMPLATE.replace("${EnvironmentName}-ClientesFunctionName", "${AWS::StackName}-ClientesFunctionName")
    put(serverless, "strangler/phases/template-api-phase-10.yaml", stack_named)
    output = build(ob, serverless)
    assert "Clientes" not in " ".join(function_ids(template_of(output)))
    assert any("ClientesFunction" in note and "AWS::StackName" in note for note in output.notes), output.notes


def test_a_fixed_name_that_uses_a_parameter_without_default_declares_it_without_default(ob, serverless):
    put(serverless, "uploads/template-presigned-lambda.yaml",
        PRESIGNED_TEMPLATE.replace("    Default: dev\n", ""))
    parameters = template_of(build(ob, serverless))["Parameters"]
    assert parameters["PresignedUrlEnvironment"]["Type"] == "String" and "Default" not in parameters["PresignedUrlEnvironment"]


# ---------------------------------------------------------------------------
# API, capa de datos, tablero y tema SNS
# ---------------------------------------------------------------------------

def test_api_alarms_use_the_api_name_and_stage_of_the_template_and_import_the_api_id(ob, serverless):
    tpl = template_of(build(ob, serverless))
    five_xx, latency = alarms_of(tpl, "AWS/ApiGateway", "5XXError"), alarms_of(tpl, "AWS/ApiGateway", "Latency")
    assert list(five_xx) == ["Api5xxAlarm"] and list(latency) == ["ApiLatencyAlarm"]
    for props, parameter in ((five_xx["Api5xxAlarm"], "Api5xxThreshold"), (latency["ApiLatencyAlarm"], "ApiLatencyP95ThresholdMs")):
        assert dimension(props, "ApiName") == {"Fn::Sub": "${EnvironmentName}-api"}
        assert dimension(props, "Stage") == {"Ref": "ApiStageName"} and dimension(props, "ApiId") is None
        assert props["Threshold"] == {"Ref": parameter} and props["AlarmActions"] == [{"Ref": "AlertTopic"}]
        description, variables = props["AlarmDescription"]["Fn::Sub"]
        assert "${ApiId}" in description and variables == {"ApiId": export_import("ApiId")}
    assert five_xx["Api5xxAlarm"]["Statistic"] == "Sum" and latency["ApiLatencyAlarm"]["ExtendedStatistic"] == "p95"


def test_data_layer_alarms_take_the_proxy_and_cluster_names_from_the_first_segment_of_the_exports(ob, serverless):
    tpl = template_of(build(ob, serverless))

    def first_segment(export: str) -> Dict[str, Any]:
        return {"Fn::Select": [0, {"Fn::Split": [".", export_import(export)]}]}

    proxy = alarms_of(tpl, "AWS/RDS", "DatabaseConnections")
    aurora = alarms_of(tpl, "AWS/RDS", "ServerlessDatabaseCapacity")
    assert list(proxy) == ["ProxyConnectionsAlarm"] and list(aurora) == ["AuroraCapacityAlarm"]
    assert dimension(proxy["ProxyConnectionsAlarm"], "ProxyName") == first_segment("DBProxyEndpoint")
    assert dimension(aurora["AuroraCapacityAlarm"], "DBClusterIdentifier") == first_segment("DBClusterEndpoint")
    assert proxy["ProxyConnectionsAlarm"]["Threshold"] == {"Ref": "ProxyConnectionsThreshold"}
    assert aurora["AuroraCapacityAlarm"]["Threshold"] == {"Ref": "AuroraCapacityThreshold"}
    assert proxy["ProxyConnectionsAlarm"]["Statistic"] == aurora["AuroraCapacityAlarm"]["Statistic"] == "Maximum"


def test_an_export_name_that_uses_another_parameter_of_its_template_declares_it_with_its_default(ob, serverless):
    put(serverless, "persistence/template-rds.yaml", RDS_TEMPLATE
        .replace("Parameters:\n", "Parameters:\n  DBPrefix:\n    Type: String\n    Default: bd\n", 1)
        .replace("Name: !Sub '${EnvironmentName}-DBProxyEndpoint'", "Name: !Sub '${DBPrefix}-DBProxyEndpoint'"))
    tpl = template_of(build(ob, serverless))
    assert tpl["Parameters"]["DBProxyEndpointDBPrefix"]["Default"] == "bd"
    proxy = alarms_of(tpl, "AWS/RDS", "DatabaseConnections")["ProxyConnectionsAlarm"]
    assert dimension(proxy, "ProxyName")["Fn::Select"][1]["Fn::Split"][1] == {
        "Fn::ImportValue": {"Fn::Sub": "${DBProxyEndpointDBPrefix}-DBProxyEndpoint"}}
    assert used_names(tpl) <= set(tpl["Parameters"]) | set(tpl["Resources"]) | {"FunctionName", "ProxyName", "ClusterName", "ApiId"} | {
        f"{base}Name" for base in ("Authorizer", "PresignedUrl")}


def test_without_the_database_or_the_api_those_alarms_and_their_parameters_are_left_out_with_a_note(ob, tmp_path):
    serverless = make_serverless(tmp_path, rds=False, api=False)
    output = build(ob, serverless)
    tpl = template_of(output)
    assert not alarms_of(tpl, "AWS/RDS", "DatabaseConnections") and not alarms_of(tpl, "AWS/ApiGateway", "5XXError")
    assert not set(tpl["Parameters"]) & {"ProxyConnectionsThreshold", "AuroraCapacityThreshold", "Api5xxThreshold",
                                         "ApiLatencyP95ThresholdMs", "ApiStageName"}
    assert function_ids(tpl) == ["Authorizer", "PresignedUrl"]
    joined = " ".join(output.notes)
    assert "API" in joined and "base de datos" in joined


def test_a_database_template_without_the_exports_gives_a_note_and_no_data_alarms(ob, serverless):
    put(serverless, "persistence/template-rds.yaml", RDS_TEMPLATE.replace("DBProxyEndpoint:", "OtraSalida:"))
    output = build(ob, serverless)
    assert not alarms_of(template_of(output), "AWS/RDS", "DatabaseConnections")
    assert any("DBProxyEndpoint" in note for note in output.notes), output.notes


def test_dashboards_show_the_functions_of_their_module_and_the_platform_dashboard_the_api_and_the_data_layer(ob, serverless):
    tpl = template_of(build(ob, serverless))
    dashboards = typed(tpl, "AWS::CloudWatch::Dashboard")
    assert sorted(dashboards) == ["ClientesDashboard", "MiModuloDashboard", "PlatformDashboard"]
    assert dashboards["PlatformDashboard"]["DashboardName"] == {"Fn::Sub": "${EnvironmentName}-plataforma"}

    def body(lid: str) -> Dict[str, Any]:
        text, variables = dashboards[lid]["DashboardBody"]["Fn::Sub"]
        assert isinstance(variables, dict)
        return {"text": text, "json": json.loads(re.sub(r"\$\{[^}]+\}", "x", text)), "variables": variables}

    clientes = body("ClientesDashboard")
    assert clientes["variables"]["FunctionName"] == export_import("ClientesFunctionName")
    assert clientes["json"]["widgets"] and all(w["type"] in ("metric", "alarm", "text") for w in clientes["json"]["widgets"])
    for token in ("Errors", "Throttles", "Duration", "Invocations", "${LogMetricsNamespace}", "${AWS::Region}",
                  "alarm:${EnvironmentName}-clientes-errores", "alarm:${EnvironmentName}-clientes-limitacion",
                  "alarm:${EnvironmentName}-clientes-duracion"):
        assert token in clientes["text"], token
    platform = body("PlatformDashboard")["text"]
    for token in ("5XXError", "Latency", "DatabaseConnections", "ServerlessDatabaseCapacity", "${EnvironmentName}-jwt-authorizer",
                  "upload-presigned-url-${PresignedUrlEnvironment}"):
        assert token in platform, token


def test_dashboards_name_their_alarms_by_arn_text_so_removing_an_alarm_from_the_template_leaves_them_valid(ob, serverless):
    """Un tablero no puede apuntar con `${Alarma.Arn}` a un recurso: quien quite una alarma dejaría la plantilla inválida (E1019)."""
    tpl = template_of(build(ob, serverless))
    alarm_ids = set(typed(tpl, "AWS::CloudWatch::Alarm"))
    for lid, props in typed(tpl, "AWS::CloudWatch::Dashboard").items():
        text = props["DashboardBody"]["Fn::Sub"] if isinstance(props["DashboardBody"]["Fn::Sub"], str) \
            else props["DashboardBody"]["Fn::Sub"][0]
        assert ".Arn}" not in text and not set(re.findall(r"\$\{([A-Za-z0-9]+)", text)) & alarm_ids, lid
        assert "alarm:${EnvironmentName}-" in text, lid
    assert used_names(tpl) & alarm_ids == set(), "ningún recurso apunta a una alarma por Ref ni por ${...}"


def test_one_topic_receives_every_alarm_and_the_email_subscription_is_conditional(ob, serverless):
    tpl = template_of(build(ob, serverless))
    assert list(typed(tpl, "AWS::SNS::Topic")) == ["AlertTopic"]
    alarms = typed(tpl, "AWS::CloudWatch::Alarm")
    assert len(alarms) == 3 * 4 + 2 + 2
    assert all(props["AlarmActions"] == [{"Ref": "AlertTopic"}] for props in alarms.values())
    subscription = tpl["Resources"]["AlertSubscription"]
    assert subscription["Type"] == "AWS::SNS::Subscription" and subscription["Condition"] == "HasAlertEmail"
    assert subscription["Properties"] == {"TopicArn": {"Ref": "AlertTopic"}, "Protocol": "email", "Endpoint": {"Ref": "AlertEmail"}}
    assert tpl["Conditions"] == {"HasAlertEmail": {"Fn::Not": [{"Fn::Equals": [{"Ref": "AlertEmail"}, ""]}]}}


def test_an_output_without_functions_or_templates_still_gives_the_topic_and_a_note(ob, tmp_path):
    empty = tmp_path / "serverless-output"
    empty.mkdir()
    output = build(ob, empty)
    tpl = template_of(output)
    assert list(tpl["Resources"]) in (["AlertTopic", "AlertSubscription"], ["AlertTopic"])
    assert not typed(tpl, "AWS::CloudWatch::Alarm") and "LogRetentionDays" not in tpl["Parameters"]
    assert output.notes and sorted(output.files) == [GUIDE_NAME, TEMPLATE_NAME]


def test_an_unreadable_template_is_named_in_the_notes_and_the_rest_is_generated(ob, serverless):
    put(serverless, "uploads/template-presigned-lambda.yaml", "Resources:\n\tTabulado: {}\n")
    output = build(ob, serverless)
    assert function_ids(template_of(output)) == ["Authorizer", "Clientes", "MiModulo"]
    assert len(output.notes) == 1 and "template-presigned-lambda.yaml" in output.notes[0]
    assert str(serverless) not in output.notes[0] and "uploads/" not in output.notes[0]


# ---------------------------------------------------------------------------
# Parámetros: solo los que algo usa, con los valores por defecto de la API
# ---------------------------------------------------------------------------

def walk(node: Any):
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def used_names(tpl: Dict[str, Any]) -> set:
    """Nombres a los que apunta la plantilla con `Ref` o `${Nombre}` (sin las variables locales de `Fn::Sub`)."""
    used, local = set(), set()
    for node in walk({key: value for key, value in tpl.items() if key != "Parameters"}):
        if not isinstance(node, dict):
            continue
        if isinstance(node.get("Ref"), str):
            used.add(node["Ref"])
        if "Fn::Sub" in node:
            spec = node["Fn::Sub"]
            text = spec if isinstance(spec, str) else spec[0]
            if isinstance(spec, list):
                local |= set(spec[1])
            used |= set(re.findall(r"\$\{([A-Za-z0-9]+)\}", text))
    return used - local


def test_every_declared_parameter_is_used_and_every_used_name_is_declared_or_a_resource(ob, serverless, tmp_path):
    for output in (build(ob, serverless), build(ob, make_serverless(tmp_path / "parcial", rds=False, api=False))):
        tpl = template_of(output)
        used = used_names(tpl)
        assert sorted(set(tpl["Parameters"]) - used) == []
        assert sorted(used - set(tpl["Parameters"]) - set(tpl["Resources"])) == []


def test_the_parameters_have_the_documented_types_defaults_and_descriptions(ob, serverless):
    parameters = template_of(build(ob, serverless))["Parameters"]
    for name, default in THRESHOLDS.items():
        spec = parameters[name]
        assert spec["Type"] == "Number" and spec["Default"] == default and spec["Description"], name
    assert parameters["LogRetentionDays"]["Type"] == "Number" and parameters["LogRetentionDays"]["Default"] == 14
    assert parameters["LogRetentionDays"]["Default"] in parameters["LogRetentionDays"]["AllowedValues"]
    assert parameters["LogMetricsNamespace"]["Default"] == "ServerlessMigration/Logs"
    assert not parameters["LogMetricsNamespace"]["Default"].startswith("AWS/")
    assert parameters["AlertEmail"]["Type"] == "String" and parameters["AlertEmail"]["Default"] == ""


def test_the_template_has_the_sam_transform_the_review_warning_and_only_monitoring_resources(ob, serverless):
    output = build(ob, serverless)
    text, tpl = text_of(output, TEMPLATE_NAME), template_of(output)
    assert tpl["Transform"] == "AWS::Serverless-2016-10-31" and text.startswith("# " + policy.PROFESSIONAL_REVIEW_WARNING + "\n")
    assert {res["Type"] for res in tpl["Resources"].values()} == {
        "AWS::SNS::Topic", "AWS::SNS::Subscription", "AWS::CloudWatch::Alarm", "AWS::CloudWatch::Dashboard",
        "AWS::Logs::LogGroup", "AWS::Logs::MetricFilter"}
    assert policy.fixed_account_ids(tpl) == [] and policy.fixed_regions(tpl) == []
    assert "Tracing" not in text and "Layers" not in text, "la plantilla no instrumenta ni cambia ninguna función"


def test_the_template_exports_and_outputs_never_import_values(ob, serverless):
    """Un `Output` con `Fn::ImportValue` da W6001 en cfn-lint: el tema se informa con `Ref`."""
    outputs = template_of(build(ob, serverless))["Outputs"]
    assert outputs and "Fn::ImportValue" not in json.dumps(outputs)
    assert outputs["AlertTopicArn"]["Value"] == {"Ref": "AlertTopic"}


# ---------------------------------------------------------------------------
# Guía
# ---------------------------------------------------------------------------

def guide_rows(guide: str) -> List[str]:
    return [line for line in guide.splitlines() if line.startswith("|")]


def test_the_guide_documents_every_parameter_of_the_template_in_one_row_with_its_default(ob, serverless):
    output = build(ob, serverless)
    parameters, rows = template_of(output)["Parameters"], guide_rows(text_of(output, GUIDE_NAME))
    for name, spec in parameters.items():
        matching = [row for row in rows if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", row)]
        assert matching, f"la guía no tiene una fila para {name}"
        if spec.get("Default") not in (None, ""):
            assert any(re.search(rf"(?<![\w.]){re.escape(str(spec['Default']))}(?![\w.])", row) for row in matching), name


def test_the_guide_states_the_deployment_order_the_existing_groups_and_the_limits(ob, serverless):
    guide = " ".join(text_of(build(ob, serverless), GUIDE_NAME).split())
    assert "antes de la primera invocación" in guide
    assert "AuthorizerLogGroup" in guide and "sam deploy --template-file observability/template-observability.yaml" in guide
    assert "cloudwatchRoleArn" in guide and "AWS::ApiGateway::Account" in guide
    assert "no modifica el código de los handlers" in guide
    assert "Tracing: Active" in guide and "X-Ray" in guide
    assert "Fn::ImportValue" in guide or "ImportValue" in guide


def test_the_guide_lists_each_covered_function_and_each_dashboard(ob, serverless):
    guide = text_of(build(ob, serverless), GUIDE_NAME)
    for token in ("ClientesFunction", "MiModuloFunction", "AuthorizerFunction", "PresignedUrlFunction", "ClientesDashboard",
                  "PlatformDashboard", "AlertTopic"):
        assert token in guide, token


def test_the_guide_carries_the_common_warnings_and_no_generation_date(ob, serverless):
    guide = text_of(build(ob, serverless), GUIDE_NAME)
    assert policy.PROFESSIONAL_REVIEW_WARNING in guide and policy.PROPRIETARY_DEPENDENCY_NOTE in guide
    assert not re.search(r"\d{4}-\d{2}-\d{2}", guide) and "Fecha de generación" not in guide


# ---------------------------------------------------------------------------
# Higiene del módulo y de lo generado
# ---------------------------------------------------------------------------

def module_tree() -> ast.AST:
    return ast.parse(MODULE_PATH.read_bytes().decode("utf-8"), feature_version=(3, 9))


def test_the_module_imports_only_the_standard_library_and_the_sibling_inventory(ob):
    imported = set()
    for node in ast.walk(module_tree()):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported and imported <= ALLOWED_IMPORTS, sorted(imported - ALLOWED_IMPORTS)
    assert not imported & FORBIDDEN_IMPORTS


def test_the_module_never_launches_programs_reads_the_clock_loads_code_or_deletes_files(ob):
    calls = [node.func for node in ast.walk(module_tree()) if isinstance(node, ast.Call)]
    assert not {func.id for func in calls if isinstance(func, ast.Name)} & FORBIDDEN_BUILTINS
    assert not {func.attr for func in calls if isinstance(func, ast.Attribute)} & FORBIDDEN_METHODS


def test_the_module_runs_on_python_3_9_and_has_no_private_data(ob):
    raw = MODULE_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    text = raw.decode("utf-8")
    module_tree()
    assert [item for item in PRIVATE if item.lower() in text.lower()] == []
    assert [a for a in policy.find_account_ids(text) if a != "123456789012"] == []


def test_the_common_block_texts_are_the_ones_the_policy_fixes(ob):
    assert ob.PROFESSIONAL_REVIEW_WARNING == policy.PROFESSIONAL_REVIEW_WARNING
    assert ob.PROPRIETARY_DEPENDENCY_NOTE == policy.PROPRIETARY_DEPENDENCY_NOTE
    source = MODULE_PATH.read_bytes().decode("utf-8")
    assert source.count(BEGIN_MARK) == 1 and source.count(END_MARK) == 1
    assert source.index(BEGIN_MARK) < source.index("PROFESSIONAL_REVIEW_WARNING = (") \
        < source.index("PROPRIETARY_DEPENDENCY_NOTE = (") < source.index(END_MARK)


def test_generated_files_have_lf_no_bom_no_private_data_and_no_account_ids(ob, serverless):
    for name, data in build(ob, serverless).files.items():
        text = data.decode("utf-8")
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data and text.endswith("\n") and not text.endswith("\n\n"), name
        assert [item for item in PRIVATE if item.lower() in text.lower()] == [], name
        assert [a for a in policy.find_account_ids(text) if a != "123456789012"] == [], name
        assert str(serverless) not in text and "serverless-output" not in text, name
