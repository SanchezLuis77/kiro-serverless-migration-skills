"""
test_s05_gap_tracking_module.py: API de `gap_tracking.py` (tarea 16.18, C05.3; R16.3 a R16.7; cláusulas OE1, MET-2 y RES;
fila 7 de `docs/ITERACION_SKILL_05.md`).

`GapTracker` lee `templates/gap-matrix.json`, evalúa las reglas `closed_when` y `partial_when` de cada brecha sobre las
plantillas y los archivos de `serverless-output/` y devuelve el documento de `gap-coverage.json`. El contrato del
archivo que escribe el Validador con la salida real del Monolito_Referencia (14 brechas, evidencia, `verifying_tests`,
tope `parcial` de GAP-03 y GAP-14, mutaciones, Property 30) lo fija `test_s05_gap_tracking.py` con el Validador como
subproceso; este archivo no lo repite y fija la API del módulo y la semántica de las reglas con entradas sintéticas y
pequeñas, sin subprocesos y sin cfn-lint.

Qué fija este archivo
  * Matriz: se lee de `templates/gap-matrix.json` por defecto; una matriz o una regla mal formada lanza `GapTrackerError`
    con el nombre del archivo y la brecha (las reglas son datos y no se ignoran en silencio); el total sale de la matriz.
  * Estado: `cerrada` si se cumplen todas las reglas de `closed_when`, si no `parcial` si se cumplen las de
    `partial_when`, si no `sin_automatizar`; una lista vacía nunca se cumple; el estado nunca supera `max_status`.
  * Reglas: recursos por tipo (no texto: un comentario o un id lógico parecido no es evidencia), `property` sin contar
    comentarios, `parameter`, `at_least`, archivos con patrón y `contains`, y `per` (cada función, módulo o endpoint
    necesita un elemento que lo nombre; contar no basta). Una plantilla rechazada por la validación no cierra una brecha.
  * Evidencia y `missing` en lenguaje llano, sin rutas absolutas; documento determinista, `_warning` primero y sin marca
    de tiempo; `write` escribe UTF-8 sin BOM y con LF.
  * Propiedad: con las funciones de una salida de prueba y un subconjunto de alarmas y de filtros, el estado de la
    brecha es el que fijan las reglas y `missing` nombra exactamente las funciones sin cubrir.
  * Higiene del módulo: solo biblioteca estándar y el lector hermano, sin programas externos, red ni reloj, Python 3.9,
    sin datos personales y con el bloque común `professional-review` de la política.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_gap_tracking_module.py -q
"""
import ast
import copy
import importlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from _test_support import policy

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL_DIR = SCRIPTS.parent
MODULE_PATH = SCRIPTS / "gap_tracking.py"
MATRIX_PATH = SKILL_DIR / "templates" / "gap-matrix.json"

ALLOWED_IMPORTS = {"fnmatch", "json", "os", "re", "dataclasses", "pathlib", "typing", "template_inventory"}
FORBIDDEN_IMPORTS = {"subprocess", "runpy", "importlib", "socket", "urllib", "http", "shutil", "ctypes", "multiprocessing",
                     "datetime", "time", "random", "uuid"}
FORBIDDEN_BUILTINS = {"exec", "eval", "compile", "input", "__import__"}
FORBIDDEN_METHODS = {"system", "popen", "run", "Popen", "urlopen", "connect", "exec_module", "spec_from_file_location",
                     "import_module", "run_path", "run_module", "unlink", "rmdir", "rmtree", "rename", "now", "today",
                     "utcnow"}
# Cadenas privadas armadas por partes: este archivo es público y no debe contenerlas completas.
PRIVATE = ("lsan" + "cheor", "C:" + "\\Users", "Desk" + "top", "/ho" + "me/")
BEGIN_MARK, END_MARK = "# BEGIN common:professional-review", "# END common:professional-review"
STATUS_RANK = {"sin_automatizar": 0, "parcial": 1, "cerrada": 2}

OBS_TEMPLATE = "observability/template-observability.yaml"
PHASE_TEMPLATE = "strangler/phases/template-api-phase-1.yaml"
NAMES = ("Alpha", "Beta", "Gamma", "Delta")


@pytest.fixture(scope="module")
def gt():
    """El módulo bajo prueba, importado desde `scripts/`."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module("gap_tracking")


# ---------------------------------------------------------------------------
# Entradas sintéticas: una salida pequeña de los Skills 02 a 04 y una matriz a la medida
# ---------------------------------------------------------------------------

def put(root: Path, relative: str, text: str) -> Path:
    path = root / "serverless-output" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def phase_template(names: Iterable[str], tracing: str = "Active", comment_only: Iterable[str] = ()) -> str:
    """Plantilla de la fase final con una función por nombre (y su export `<Nombre>FunctionName`)."""
    lines = ["AWSTemplateFormatVersion: '2010-09-09'", "Transform: AWS::Serverless-2016-10-31", "Parameters:",
             "  EnvironmentName:", "    Type: String", "    Default: demo", "Resources:"]
    names = list(names)
    for name in names:
        trace = f"      # con Tracing: Active\n      Tracing: PassThrough" if name in comment_only else f"      Tracing: {tracing}"
        lines += [f"  {name}Function:", "    Type: AWS::Serverless::Function", "    Properties:", "      Handler: app.handler",
                  "      Runtime: python3.11", trace]
    lines.append("Outputs:")
    for name in names:
        lines += [f"  {name}FunctionName:", f"    Value: !Ref {name}Function", "    Export:",
                  f"      Name: !Sub '${{EnvironmentName}}-{name}FunctionName'"]
    return "\n".join(lines) + "\n"


def observability_template(alarms: Iterable[str] = (), filters: Iterable[str] = (), dashboards: Iterable[str] = ()) -> str:
    """Plantilla de observabilidad con las formas de la real: alarmas con `ImportValue`; filtros por su grupo de logs."""
    lines = ["AWSTemplateFormatVersion: '2010-09-09'", "Parameters:", "  EnvironmentName:", "    Type: String",
             "    Default: demo", "Resources:", "  AlertTopic:", "    Type: AWS::SNS::Topic"]
    for name in alarms:
        lines += [f"  {name}ErrorsAlarm:", "    Type: AWS::CloudWatch::Alarm", "    Properties:", "      Namespace: AWS/Lambda",
                  "      MetricName: Errors", "      Dimensions:", "        - Name: FunctionName", "          Value:",
                  f"            Fn::ImportValue: !Sub '${{EnvironmentName}}-{name}FunctionName'", "      AlarmActions:",
                  "        - !Ref AlertTopic"]
    for name in filters:
        lines += [f"  {name}LogGroup:", "    Type: AWS::Logs::LogGroup", "    Properties:", "      LogGroupName: !Sub",
                  "        - '/aws/lambda/${FunctionName}'", "        - FunctionName:",
                  f"            Fn::ImportValue: !Sub '${{EnvironmentName}}-{name}FunctionName'",
                  f"  {name}ErrorFilter:", "    Type: AWS::Logs::MetricFilter", "    Properties:",
                  f"      LogGroupName: !Ref {name}LogGroup", "      FilterPattern: ERROR"]
    for name in dashboards:
        lines += [f"  {name}Dashboard:", "    Type: AWS::CloudWatch::Dashboard", "    Properties:",
                  f"      DashboardName: !Sub '${{EnvironmentName}}-{name.lower()}'", "      DashboardBody: !Sub",
                  "        - '{\"widgets\": []}'", "        - FunctionName:",
                  f"            Fn::ImportValue: !Sub '${{EnvironmentName}}-{name}FunctionName'"]
    return "\n".join(lines) + "\n"


def gap(gap_id: str = "GAP-01", max_status: str = "cerrada", closed: Optional[list] = None, partial: Optional[list] = None,
        tests: Iterable[str] = ("tests/test_x.py",), title: str = "Brecha de prueba") -> Dict[str, Any]:
    return {"id": gap_id, "title": title, "max_status": max_status, "closed_when": closed if closed is not None else [],
            "partial_when": partial if partial is not None else [], "verifying_tests": list(tests)}


def matrix_of(*gaps: Dict[str, Any], version: str = "1.0.0") -> Dict[str, Any]:
    return {"version": version, "gaps": list(gaps)}


ALARM_PER_FUNCTION = {"template": OBS_TEMPLATE, "resource_type": "AWS::CloudWatch::Alarm", "per": "lambda_function"}
FILTER_PER_FUNCTION = {"template": OBS_TEMPLATE, "resource_type": "AWS::Logs::MetricFilter", "per": "lambda_function"}
TRACING_PER_FUNCTION = {"property": "Tracing: Active", "per": "lambda_function"}
ANY_ALARM = {"template": OBS_TEMPLATE, "resource_type": "AWS::CloudWatch::Alarm", "at_least": 1}
OBSERVABILITY_GAP = gap("GAP-09", closed=[ALARM_PER_FUNCTION, FILTER_PER_FUNCTION, TRACING_PER_FUNCTION], partial=[ANY_ALARM])


def evaluate(gt, matrix: Dict[str, Any], root: Path, manifest: Any = None, results: Any = None,
             manifest_path: Any = None) -> Dict[str, Any]:
    return gt.GapTracker(copy.deepcopy(matrix)).evaluate(root, manifest, manifest_path, results)


def entries(document: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {item["id"]: item for item in document["gaps"]}


def status_of(gt, gap_: Dict[str, Any], root: Path, **kwargs) -> Dict[str, Any]:
    return entries(evaluate(gt, matrix_of(gap_), root, **kwargs))[gap_["id"]]


# ---------------------------------------------------------------------------
# La matriz: lectura, total y reglas mal formadas
# ---------------------------------------------------------------------------

def test_the_default_matrix_is_the_skill_copy_and_the_total_comes_from_it(gt, tmp_path):
    tracker = gt.GapTracker.load()
    matrix = json.loads(MATRIX_PATH.read_bytes().decode("utf-8-sig"))
    assert gt.GapTracker.default_matrix_path().resolve() == MATRIX_PATH.resolve()
    assert list(tracker.titles) == [g["id"] for g in matrix["gaps"]] and len(tracker.titles) == len(matrix["gaps"])
    document = tracker.evaluate(tmp_path, None)
    assert document["total_gaps"] == len(matrix["gaps"]) == len(document["gaps"])
    assert document["generated_from"]["matrix_version"] == matrix["version"]


@pytest.mark.parametrize("count", [0, 1, 3, 17])
def test_the_total_follows_the_matrix_it_loaded(gt, tmp_path, count):
    matrix = matrix_of(*[gap(f"GAP-{n:02d}") for n in range(1, count + 1)])
    document = evaluate(gt, matrix, tmp_path)
    assert document["total_gaps"] == count and [g["id"] for g in document["gaps"]] == [g["id"] for g in matrix["gaps"]]


def test_a_matrix_that_is_missing_or_not_json_raises_with_the_file_name_and_no_folder(gt, tmp_path):
    with pytest.raises(gt.GapTrackerError, match=r"^gap-matrix\.json: ") as missing:
        gt.GapTracker.load(tmp_path / "gap-matrix.json")
    assert str(tmp_path) not in str(missing.value)
    (tmp_path / "bad.json").write_bytes(b"{ no es json")
    with pytest.raises(gt.GapTrackerError, match=r"^bad\.json: .*JSON"):
        gt.GapTracker.load(tmp_path / "bad.json")
    (tmp_path / "latin.json").write_bytes("{\"version\": \"1.0.0\", \"gaps\": [], \"x\": \"é\"}".encode("latin-1"))
    with pytest.raises(gt.GapTrackerError, match="UTF-8"):
        gt.GapTracker.load(tmp_path / "latin.json")


def test_a_matrix_with_a_bom_loads(gt, tmp_path):
    (tmp_path / "bom.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(matrix_of(gap())).encode("utf-8"))
    assert gt.GapTracker.load(tmp_path / "bom.json").titles == {"GAP-01": "Brecha de prueba"}


BAD_MATRICES = {
    "no-es-objeto": ([], "objeto"),
    "version-mal-formada": ({"version": "uno", "gaps": []}, "version"),
    "gaps-no-es-lista": ({"version": "1.0.0", "gaps": {}}, "gaps"),
    "brecha-sin-id": (matrix_of({"max_status": "parcial"}), "id"),
    "id-repetido": (matrix_of(gap("GAP-01"), gap("GAP-01")), "repetida"),
    "tope-fuera-del-dominio": (matrix_of(gap(max_status="resuelta")), "max_status"),
    "closed-when-no-es-lista": (matrix_of({**gap(), "closed_when": {}}), "closed_when"),
    "regla-vacia": (matrix_of(gap(closed=[{}])), "closed_when[0]"),
    "clave-desconocida": (matrix_of(gap(closed=[{"file": "a.txt", "contian": "x"}])), "contian"),
    "per-desconocido": (matrix_of(gap(closed=[{"template": "t.yaml", "per": "stage"}])), "per"),
    "at-least-cero": (matrix_of(gap(closed=[{"file": "a", "at_least": 0}])), "at_least"),
    "at-least-booleano": (matrix_of(gap(closed=[{"file": "a", "at_least": True}])), "at_least"),
    "file-con-template": (matrix_of(gap(closed=[{"file": "a", "template": "t.yaml"}])), "mezcla"),
    "contains-sin-file": (matrix_of(gap(closed=[{"template": "t.yaml", "contains": "x"}])), "contains"),
    "resource-type-sin-template": (matrix_of(gap(closed=[{"resource_type": "AWS::SNS::Topic"}])), "template"),
    "parameter-con-resource-type": (matrix_of(gap(closed=[{"template": "t.yaml", "parameter": "P",
                                                           "resource_type": "AWS::SNS::Topic"}])), "parameter"),
    "regla-sin-objetivo": (matrix_of(gap(closed=[{"per": "module"}])), "necesita"),
    "pruebas-no-son-textos": (matrix_of({**gap(), "verifying_tests": [1]}), "verifying_tests"),
}


@pytest.mark.parametrize("name", sorted(BAD_MATRICES))
def test_a_badly_formed_matrix_or_rule_is_rejected_and_not_ignored(gt, name):
    matrix, fragment = BAD_MATRICES[name]
    with pytest.raises(gt.GapTrackerError, match=re.escape(fragment)) as error:
        gt.GapTracker(copy.deepcopy(matrix))
    assert isinstance(error.value, ValueError)


# ---------------------------------------------------------------------------
# Estado: cerrada, parcial, sin_automatizar y el tope
# ---------------------------------------------------------------------------

def test_status_is_closed_partial_or_not_automated_by_the_rules_that_hold(gt, tmp_path):
    put(tmp_path, "persistence/a.txt", "a")
    a, b = {"file": "persistence/a.txt"}, {"file": "persistence/b.txt"}
    assert status_of(gt, gap(closed=[a], partial=[a]), tmp_path)["status"] == "cerrada"
    assert status_of(gt, gap(closed=[a, b], partial=[a]), tmp_path)["status"] == "parcial"
    assert status_of(gt, gap(closed=[b], partial=[b]), tmp_path)["status"] == "sin_automatizar"
    # Una lista vacía nunca se cumple: sin reglas de cierre no hay `cerrada` y sin reglas de parcial no hay `parcial`.
    assert status_of(gt, gap(closed=[], partial=[a]), tmp_path)["status"] == "parcial"
    assert status_of(gt, gap(closed=[a], partial=[]), tmp_path)["status"] == "cerrada"
    assert status_of(gt, gap(closed=[], partial=[]), tmp_path)["status"] == "sin_automatizar"


@pytest.mark.parametrize("cap, expected", [("cerrada", "cerrada"), ("parcial", "parcial"), ("sin_automatizar", "sin_automatizar")])
def test_the_reported_status_never_exceeds_max_status(gt, tmp_path, cap, expected):
    put(tmp_path, "persistence/a.txt", "a")
    rule = {"file": "persistence/a.txt"}
    entry = status_of(gt, gap(max_status=cap, closed=[rule], partial=[rule]), tmp_path)
    assert entry["status"] == expected and entry["max_status"] == cap
    assert entry["missing"] == [], "con todas las reglas de cierre cumplidas no falta nada, aunque el tope impida `cerrada`"
    assert entry["evidence"], "la evidencia se informa aunque el tope baje el estado"


def test_missing_lists_the_unmet_closing_rules_in_plain_language_without_absolute_paths(gt, tmp_path):
    put(tmp_path, "persistence/a.txt", "a")
    rules = [{"file": "persistence/a.txt"}, {"file": "persistence/b.txt", "contains": "texto"},
             {"template": "persistence/t.yaml", "resource_type": "AWS::RDS::DBProxy"}]
    entry = status_of(gt, gap(closed=rules, partial=rules[:1]), tmp_path)
    assert entry["status"] == "parcial" and len(entry["missing"]) == 2
    assert "persistence/b.txt" in entry["missing"][0] and "«texto»" in entry["missing"][0]
    assert "AWS::RDS::DBProxy" in entry["missing"][1] and "la plantilla no existe" in entry["missing"][1]
    assert str(tmp_path) not in json.dumps(entry, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Recursos y plantillas: la evidencia es un recurso, no una palabra
# ---------------------------------------------------------------------------

DECOY_RDS = """\
AWSTemplateFormatVersion: '2010-09-09'
Description: >-
  El texto AWS::RDS::DBProxy de esta descripcion no es un recurso.
# DBProxy
Resources:
  # DBProxy:
  #   Type: AWS::RDS::DBProxy
  DBProxy:
    Type: AWS::SNS::Topic
  Cluster:
    Type: AWS::RDS::DBCluster
    Properties:
      Engine: aurora-postgresql
"""
RDS_RULES = [{"template": "persistence/template-rds.yaml", "resource_type": "AWS::RDS::DBCluster"},
             {"template": "persistence/template-rds.yaml", "resource_type": "AWS::RDS::DBProxy"}]


def test_a_comment_a_commented_resource_or_a_lookalike_id_is_not_a_resource(gt, tmp_path):
    put(tmp_path, "persistence/template-rds.yaml", DECOY_RDS)
    entry = status_of(gt, gap(max_status="parcial", closed=RDS_RULES, partial=RDS_RULES), tmp_path)
    assert entry["status"] == "sin_automatizar"
    assert [e["found"] for e in entry["evidence"]] == ["AWS::RDS::DBCluster x1"]
    assert "AWS::RDS::DBProxy" in json.dumps(entry["missing"]) and "no se halló" in entry["missing"][0]


def test_a_real_proxy_resource_is_found_and_counted(gt, tmp_path):
    text = DECOY_RDS.replace("  DBProxy:\n    Type: AWS::SNS::Topic\n", "  Proxy:\n    Type: AWS::RDS::DBProxy\n")
    put(tmp_path, "persistence/template-rds.yaml", text)
    entry = status_of(gt, gap(max_status="parcial", closed=RDS_RULES, partial=RDS_RULES), tmp_path)
    assert entry["status"] == "parcial" and entry["missing"] == []
    assert [e["found"] for e in entry["evidence"]] == ["AWS::RDS::DBCluster x1", "AWS::RDS::DBProxy x1"]
    assert {e["file"] for e in entry["evidence"]} == {"serverless-output/persistence/template-rds.yaml"}


def test_the_same_condition_in_both_lists_is_cited_once(gt, tmp_path):
    put(tmp_path, "persistence/template-rds.yaml", DECOY_RDS)
    rule = RDS_RULES[0]
    entry = status_of(gt, gap(closed=[rule], partial=[rule]), tmp_path)
    assert len(entry["evidence"]) == 1


def test_property_text_is_searched_in_the_resource_block_and_comments_do_not_count(gt, tmp_path):
    template = ("AWSTemplateFormatVersion: '2010-09-09'\nResources:\n  Table:\n    Type: AWS::DynamoDB::Table\n    Properties:\n"
                "      # TimeToLiveSpecification: pendiente\n      TableName: t\n")
    put(tmp_path, "strangler/template-authorizer.yaml", template)
    rule = {"template": "strangler/template-authorizer.yaml", "resource_type": "AWS::DynamoDB::Table",
            "property": "TimeToLiveSpecification"}
    assert status_of(gt, gap(closed=[rule], partial=[]), tmp_path)["status"] == "sin_automatizar"
    put(tmp_path, "strangler/template-authorizer.yaml",
        template.replace("      # TimeToLiveSpecification: pendiente\n", "      TimeToLiveSpecification:\n        Enabled: true\n"))
    entry = status_of(gt, gap(closed=[rule], partial=[]), tmp_path)
    assert entry["status"] == "cerrada" and entry["evidence"][0]["found"] == "AWS::DynamoDB::Table x1 con «TimeToLiveSpecification»"


def test_parameter_and_template_only_rules(gt, tmp_path):
    put(tmp_path, "uploads/template-s3.yaml", "Parameters:\n  AllowedOrigins:\n    Type: String\nResources:\n  B:\n    Type: AWS::S3::Bucket\n")
    parameter = {"template": "uploads/template-s3.yaml", "parameter": "AllowedOrigins"}
    other = {"template": "uploads/template-s3.yaml", "parameter": "Origen"}
    assert status_of(gt, gap(closed=[parameter]), tmp_path)["status"] == "cerrada"
    assert status_of(gt, gap(closed=[parameter, other]), tmp_path)["status"] == "sin_automatizar"
    assert status_of(gt, gap(closed=[{"template": "uploads/template-s3.yaml"}]), tmp_path)["status"] == "cerrada"
    missing = status_of(gt, gap(closed=[{"template": "uploads/ausente.yaml"}]), tmp_path)["missing"]
    assert missing and "la plantilla no existe" in missing[0]


def test_an_unreadable_template_is_reported_as_missing_and_never_raises(gt, tmp_path):
    put(tmp_path, "uploads/rota.yaml", "esto no es una plantilla\n")
    entry = status_of(gt, gap(closed=[{"template": "uploads/rota.yaml", "resource_type": "AWS::S3::Bucket"}]), tmp_path)
    assert entry["status"] == "sin_automatizar" and "no se pudo leer la plantilla" in entry["missing"][0]
    assert "rota.yaml:" in entry["missing"][0]


def test_at_least_counts_the_elements_found(gt, tmp_path):
    put(tmp_path, "persistence/template-ssm.yaml",
        "Resources:\n" + "".join(f"  P{n}:\n    Type: AWS::SSM::Parameter\n" for n in range(3)))
    rule = {"template": "persistence/template-ssm.yaml", "resource_type": "AWS::SSM::Parameter"}
    assert status_of(gt, gap(closed=[{**rule, "at_least": 3}]), tmp_path)["status"] == "cerrada"
    entry = status_of(gt, gap(closed=[{**rule, "at_least": 4}], partial=[{**rule, "at_least": 1}]), tmp_path)
    assert entry["status"] == "parcial" and "se hallaron 3 y se exigen 4" in entry["missing"][0]


# ---------------------------------------------------------------------------
# `per`: cada función, módulo o endpoint necesita un elemento que lo nombre
# ---------------------------------------------------------------------------

def build_output(root: Path, names: Iterable[str] = NAMES, alarms: Iterable[str] = (), filters: Iterable[str] = (),
                 dashboards: Iterable[str] = ()) -> None:
    put(root, PHASE_TEMPLATE, phase_template(names))
    put(root, OBS_TEMPLATE, observability_template(alarms, filters, dashboards))


def function_labels(item: str) -> List[str]:
    return sorted(set(re.findall(r"\b([A-Z][a-z]+Function)\b", item)))


def test_per_function_needs_a_resource_for_each_function_and_counting_is_not_enough(gt, tmp_path):
    build_output(tmp_path, alarms=NAMES[:3])           # 3 alarmas para 4 funciones
    entry = status_of(gt, OBSERVABILITY_GAP, tmp_path)
    assert entry["status"] == "parcial"
    alarm_item = next(item for item in entry["missing"] if "AWS::CloudWatch::Alarm" in item)
    assert function_labels(alarm_item) == ["DeltaFunction"]
    # 4 alarmas con ids distintos, pero las 4 de la misma función: hay tantas como funciones y aun así faltan tres.
    base = observability_template(["Alpha"])
    block = base[base.index("  AlphaErrorsAlarm:"):]
    extra = "".join(block.replace("AlphaErrorsAlarm", f"Alpha{n}ErrorsAlarm") for n in range(2, 5))
    put(tmp_path, OBS_TEMPLATE, base + extra)
    again = status_of(gt, OBSERVABILITY_GAP, tmp_path)
    assert again["status"] == "parcial"
    assert again["evidence"][0]["found"].startswith("AWS::CloudWatch::Alarm x4 (1 de 4 funciones Lambda)")
    assert function_labels(next(i for i in again["missing"] if "AWS::CloudWatch::Alarm" in i)) == [
        "BetaFunction", "DeltaFunction", "GammaFunction"]


def test_an_alarm_that_only_mentions_a_function_in_a_comment_does_not_cover_it(gt, tmp_path):
    build_output(tmp_path, alarms=NAMES)
    text = (tmp_path / "serverless-output" / OBS_TEMPLATE).read_bytes().decode("utf-8")
    broken = text.replace("            Fn::ImportValue: !Sub '${EnvironmentName}-DeltaFunctionName'",
                          "            # Fn::ImportValue: !Sub '${EnvironmentName}-DeltaFunctionName'\n            Fn::ImportValue: !Sub '${EnvironmentName}-AlphaFunctionName'")
    assert broken != text
    put(tmp_path, OBS_TEMPLATE, broken)
    entry = status_of(gt, gap(closed=[ALARM_PER_FUNCTION], partial=[ANY_ALARM]), tmp_path)
    assert entry["status"] == "parcial" and "DeltaFunction" in entry["missing"][0]


def test_a_metric_filter_reaches_its_function_through_its_log_group(gt, tmp_path):
    build_output(tmp_path, filters=("Alpha", "Beta", "Gamma"))
    entry = status_of(gt, gap(closed=[FILTER_PER_FUNCTION], partial=[]), tmp_path)
    assert entry["status"] == "sin_automatizar"
    assert function_labels(entry["missing"][0]) == ["DeltaFunction"]
    assert "filtro de métricas sobre el grupo de logs" in entry["missing"][0]
    assert entry["evidence"][0]["found"] == "AWS::Logs::MetricFilter x3 (3 de 4 funciones Lambda)"


def test_a_property_per_function_is_met_only_by_the_functions_that_have_it(gt, tmp_path):
    put(tmp_path, PHASE_TEMPLATE, phase_template(NAMES, comment_only=("Beta",)))
    entry = status_of(gt, gap(closed=[TRACING_PER_FUNCTION], partial=[]), tmp_path)
    assert entry["status"] == "sin_automatizar" and function_labels(entry["missing"][0]) == ["BetaFunction"]
    assert "«Tracing: Active»" in entry["missing"][0]
    put(tmp_path, PHASE_TEMPLATE, phase_template(NAMES))
    done = status_of(gt, gap(closed=[TRACING_PER_FUNCTION]), tmp_path)
    assert done["status"] == "cerrada" and done["evidence"][0]["found"] == "Tracing: Active en 4 funciones (4 de 4 funciones Lambda)"


def test_per_module_uses_the_functions_named_like_the_module(gt, tmp_path):
    build_output(tmp_path, dashboards=("Alpha", "Beta", "Gamma"))
    manifest = {"modules": [{"name": n.lower(), "endpoints": []} for n in NAMES]}
    rule = {"template": OBS_TEMPLATE, "resource_type": "AWS::CloudWatch::Dashboard", "per": "module"}
    entry = status_of(gt, gap(closed=[rule], partial=[]), tmp_path, manifest=manifest)
    assert entry["status"] == "sin_automatizar" and entry["missing"][0].endswith("sin cubrir 1 módulos: delta")
    put(tmp_path, OBS_TEMPLATE, observability_template(dashboards=NAMES))
    assert status_of(gt, gap(closed=[rule]), tmp_path, manifest=manifest)["status"] == "cerrada"


def test_a_per_rule_is_not_met_when_there_is_nothing_to_cover(gt, tmp_path):
    entry = status_of(gt, gap(closed=[ALARM_PER_FUNCTION]), tmp_path)
    assert entry["status"] == "sin_automatizar" and "la plantilla no existe" in entry["missing"][0]
    put(tmp_path, OBS_TEMPLATE, observability_template())
    entry = status_of(gt, gap(closed=[ALARM_PER_FUNCTION]), tmp_path)
    assert entry["status"] == "sin_automatizar" and "no se halló" in entry["missing"][0]
    put(tmp_path, OBS_TEMPLATE, observability_template(alarms=("Zeta",)))
    assert status_of(gt, gap(closed=[ALARM_PER_FUNCTION]), tmp_path)["status"] == "cerrada", "sin funciones no hay nada que cubrir"


def test_only_the_last_phase_and_the_other_templates_define_the_functions(gt, tmp_path):
    put(tmp_path, "strangler/phases/template-api-phase-2.yaml", phase_template(["Old"]))
    put(tmp_path, "strangler/phases/template-api-phase-10.yaml", phase_template(["Alpha"]))
    put(tmp_path, "strangler/rollback/template-api-phase-10-without-alpha.yaml", phase_template(["Rollback"]))
    put(tmp_path, "observability/extra.yaml", phase_template(["Observed"]))
    put(tmp_path, "uploads/template-presigned-lambda.yaml", phase_template(["Presigned"]))
    put(tmp_path, OBS_TEMPLATE, observability_template(alarms=("Alpha", "Presigned")))
    entry = status_of(gt, gap(closed=[ALARM_PER_FUNCTION], partial=[ANY_ALARM]), tmp_path)
    assert entry["status"] == "cerrada", entry["missing"]
    assert entry["evidence"][0]["found"] == "AWS::CloudWatch::Alarm x2 (2 de 2 funciones Lambda)"


@pytest.mark.parametrize("names", [("Alpha",), NAMES])
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(alarm_pick=st.sets(st.sampled_from(NAMES)), filter_pick=st.sets(st.sampled_from(NAMES)))
def test_property_status_and_missing_follow_the_functions_left_without_alarm_or_filter(gt, names, alarm_pick, filter_pick):
    """
    **Validates: Requirements 16.3, 16.5**

    Con las funciones de la salida y un subconjunto de alarmas y de filtros de métricas: el estado es `cerrada` si y solo
    si todas tienen las dos cosas, `parcial` si hay al menos una alarma y `sin_automatizar` si no; `missing` nombra
    exactamente las funciones sin cubrir, y añadir una alarma nunca baja el estado.
    """
    alarms = [n for n in names if n in alarm_pick]
    filters = [n for n in names if n in filter_pick]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        build_output(root, names=names, alarms=alarms, filters=filters)
        entry = status_of(gt, gap("GAP-09", closed=[ALARM_PER_FUNCTION, FILTER_PER_FUNCTION], partial=[ANY_ALARM]), root)
        everything = set(names)
        expected = "cerrada" if set(alarms) == everything == set(filters) else ("parcial" if alarms else "sin_automatizar")
        assert entry["status"] == expected, (alarms, filters, entry)
        named = {}
        for item in entry["missing"]:
            kind = "alarm" if "AWS::CloudWatch::Alarm" in item else "filter"
            named[kind] = {label[:-len("Function")] for label in function_labels(item)}
        assert named.get("alarm", set()) == (everything - set(alarms) if alarms else everything) or not alarms
        assert named.get("filter", set()) == (everything - set(filters) if filters else everything) or not filters
        if alarms and set(alarms) != everything:
            more = alarms + [n for n in names if n not in alarms][:1]
            build_output(root, names=names, alarms=more, filters=filters)
            after = status_of(gt, gap("GAP-09", closed=[ALARM_PER_FUNCTION, FILTER_PER_FUNCTION], partial=[ANY_ALARM]), root)
            assert STATUS_RANK[after["status"]] >= STATUS_RANK[entry["status"]]


# ---------------------------------------------------------------------------
# Plantillas rechazadas, archivos y endpoints
# ---------------------------------------------------------------------------

def test_a_template_the_validation_rejects_does_not_close_a_gap_but_still_gives_partial(gt, tmp_path):
    build_output(tmp_path, alarms=NAMES, filters=NAMES)
    path = "serverless-output/" + OBS_TEMPLATE
    assert status_of(gt, OBSERVABILITY_GAP, tmp_path, results=[{"path": path, "status": "aprobado"}])["status"] == "cerrada"
    assert status_of(gt, OBSERVABILITY_GAP, tmp_path, results=[{"path": "serverless-output/otra.yaml", "status": "inválido"}]
                     )["status"] == "cerrada"
    for state in ("inválido", "no verificado"):
        entry = status_of(gt, OBSERVABILITY_GAP, tmp_path, results=[{"path": path.replace("/", "\\"), "status": state}])
        assert entry["status"] == "parcial" and entry["evidence"], state
        assert entry["missing"] and all(f"estado {state}" in item for item in entry["missing"]), entry["missing"]


def test_file_rules_support_patterns_contains_and_per_endpoint_and_module(gt, tmp_path):
    for name in ("alpha.list", "alpha.get", "beta.list"):
        put(tmp_path, f"operations/events/{name}.json", "{}")
    put(tmp_path, "operations/tests/test_handlers_alpha.py", "x")
    put(tmp_path, "operations/LOCAL_DEV.md", "Ejecuta `sam local start-api`.\n")
    manifest = {"modules": [
        {"name": "alpha", "endpoints": [
            {"id": "alpha.list", "method": "GET", "path": "/api/alpha/"}, {"id": "alpha.get", "method": "GET", "path": "/api/alpha/{id}"},
            {"id": "alpha.up", "method": "POST", "path": "/api/alpha/up", "requires_architectural_transformation": True}]},
        {"name": "beta", "endpoints": [{"id": "beta.list", "method": "GET", "path": "/api/beta/"}]}]}
    events = {"file": "operations/events/*.json", "per": "direct_endpoint"}
    entry = status_of(gt, gap(closed=[events]), tmp_path, manifest=manifest)
    assert entry["status"] == "cerrada" and entry["evidence"][0]["found"] == (
        "3 archivos que coinciden con operations/events/*.json (3 de 3 endpoints de despliegue directo)")
    every = status_of(gt, gap(closed=[{**events, "per": "endpoint"}]), tmp_path, manifest=manifest)
    assert every["status"] == "sin_automatizar" and every["missing"][0].endswith("sin cubrir 1 endpoints: alpha.up")
    tests = {"file": "operations/tests/test_handlers_*.py", "per": "module"}
    entry = status_of(gt, gap(closed=[tests]), tmp_path, manifest=manifest)
    assert entry["status"] == "sin_automatizar" and entry["missing"][0].endswith("sin cubrir 1 módulos: beta")
    guide = {"file": "operations/LOCAL_DEV.md", "contains": "sam local start-api"}
    assert status_of(gt, gap(closed=[guide]), tmp_path)["status"] == "cerrada"
    put(tmp_path, "operations/LOCAL_DEV.md", "")
    emptied = status_of(gt, gap(closed=[guide]), tmp_path)
    assert emptied["status"] == "sin_automatizar" and "«sam local start-api»" in emptied["missing"][0]


def test_an_event_name_that_only_starts_like_the_endpoint_does_not_cover_it(gt, tmp_path):
    put(tmp_path, "operations/events/alpha.list_all.json", "{}")
    manifest = {"modules": [{"name": "alpha", "endpoints": [{"id": "alpha.list", "method": "GET", "path": "/a/"}]}]}
    entry = status_of(gt, gap(closed=[{"file": "operations/events/*.json", "per": "endpoint"}]), tmp_path, manifest=manifest)
    assert entry["status"] == "sin_automatizar" and entry["missing"][0].endswith("sin cubrir 1 endpoints: alpha.list")


@pytest.mark.parametrize("pattern", ["../outside.txt", "..\\outside.txt", "/etc/hosts", "C:/Windows/win.ini", "a/../../b.txt"])
def test_rule_paths_that_leave_the_output_folder_never_match(gt, tmp_path, pattern):
    (tmp_path / "outside.txt").write_bytes(b"fuera")
    put(tmp_path, "inside.txt", "dentro")
    entry = status_of(gt, gap(closed=[{"file": pattern}], partial=[]), tmp_path)
    assert entry["status"] == "sin_automatizar" and entry["evidence"] == []


def test_api_methods_are_matched_to_endpoints_by_http_method_and_path(gt, tmp_path):
    methods = [("ListGet", "GET", "/api/clientes/"), ("OneGet", "GET", "/api/clientes/{cliente_id}"),
               ("HistGet", "GET", "/api/clientes/{cliente_id}/historial"), ("NewPost", "POST", "/api/clientes/")]
    body = "".join(f"  {name}Method:\n    Type: AWS::ApiGateway::Method\n    Properties:\n      HttpMethod: {method}\n"
                   f"      Integration:\n        Uri: !Sub '${{MonolithURL}}{path}'\n" for name, method, path in methods)
    manifest = {"modules": [{"name": "clientes", "endpoints": [
        {"id": "clientes.listar", "method": "GET", "path": "/api/clientes/"},
        {"id": "clientes.obtener", "method": "GET", "path": "/api/clientes/{cliente_id}"},
        {"id": "clientes.historial", "method": "GET", "path": "/api/clientes/{cliente_id}/historial"},
        {"id": "clientes.crear", "method": "POST", "path": "/api/clientes/"},
        {"id": "clientes.borrar", "method": "DELETE", "path": "/api/clientes/{cliente_id}"}]}]}
    put(tmp_path, "strangler/template-api-gateway.yaml", "Resources:\n" + body)
    rule = {"template": "strangler/template-api-gateway.yaml", "resource_type": "AWS::ApiGateway::Method", "per": "endpoint"}
    entry = status_of(gt, gap(max_status="parcial", closed=[rule], partial=[{**rule, "per": None}][:0] or [
        {"template": "strangler/template-api-gateway.yaml", "resource_type": "AWS::ApiGateway::Method"}]), tmp_path,
        manifest=manifest)
    assert entry["status"] == "parcial"
    assert entry["missing"] == ["método del API (AWS::ApiGateway::Method) en strangler/template-api-gateway.yaml, por cada una "
                                "de las endpoints: sin cubrir 1 endpoints: clientes.borrar"]
    assert entry["evidence"][0]["found"] == "AWS::ApiGateway::Method x4 (4 de 5 endpoints)"


def test_many_uncovered_units_are_summarized(gt, tmp_path):
    manifest = {"modules": [{"name": "m", "endpoints": [{"id": f"m.e{n:02d}", "method": "GET", "path": f"/p{n}"} for n in range(12)]}]}
    put(tmp_path, "operations/events/other.json", "{}")
    entry = status_of(gt, gap(closed=[{"file": "operations/events/*.json", "per": "endpoint"}]), tmp_path, manifest=manifest)
    assert entry["missing"][0].endswith("sin cubrir 12 endpoints: " + ", ".join(f"m.e{n:02d}" for n in range(8)) + " y 4 más")


# ---------------------------------------------------------------------------
# El documento: forma, determinismo y serialización
# ---------------------------------------------------------------------------

def test_the_document_has_the_warning_first_no_timestamp_and_a_relative_manifest_path(gt, tmp_path):
    put(tmp_path, "persistence/a.txt", "a")
    manifest_path = tmp_path / "monolith" / "migration-manifest.json"
    document = evaluate(gt, matrix_of(gap(closed=[{"file": "persistence/a.txt"}])), tmp_path, manifest_path=manifest_path)
    assert list(document) == ["_warning", "schema_version", "generated_from", "total_gaps", "gaps"]
    assert document["_warning"] == policy.PROFESSIONAL_REVIEW_WARNING and document["schema_version"] == "1.0.0"
    assert document["generated_from"] == {"manifest": "monolith/migration-manifest.json", "matrix_version": "1.0.0"}
    assert list(document["gaps"][0]) == ["id", "status", "max_status", "evidence", "verifying_tests", "missing"]
    text = gt.GapTracker.dumps(document)
    assert "timestamp" not in text and not re.search(r"\d{4}-\d{2}-\d{2}", text) and str(tmp_path) not in text
    outside = evaluate(gt, matrix_of(gap()), tmp_path, manifest_path=tmp_path.parent / "elsewhere" / "manifest.json")
    assert outside["generated_from"]["manifest"] == "manifest.json"


def test_two_evaluations_of_the_same_output_give_the_same_document(gt, tmp_path):
    build_output(tmp_path, alarms=NAMES[:2], filters=NAMES)
    first = gt.GapTracker.dumps(evaluate(gt, matrix_of(OBSERVABILITY_GAP, gap("GAP-02")), tmp_path))
    second = gt.GapTracker.dumps(evaluate(gt, matrix_of(OBSERVABILITY_GAP, gap("GAP-02")), tmp_path))
    assert first == second


def test_write_creates_the_folder_and_writes_utf8_without_bom_and_with_lf(gt, tmp_path):
    document = evaluate(gt, matrix_of(gap()), tmp_path)
    target = tmp_path / "a" / "b" / "gap-coverage.json"
    gt.GapTracker.write(target, document)
    raw = target.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and raw.endswith(b"}\n") and not raw.endswith(b"\n\n")
    assert json.loads(raw.decode("utf-8")) == document
    assert "ADVERTENCIA DE REVISIÓN PROFESIONAL" in raw.decode("utf-8"), "los acentos no se escapan"


def test_summarize_and_label(gt):
    document = {"gaps": [{"status": "cerrada"}, {"status": "parcial"}, {"status": "parcial"}, {"status": "sin_automatizar"}]}
    assert gt.GapTracker.summarize(document) == {"total": 4, "cerrada": 1, "parcial": 2, "sin_automatizar": 1}
    assert gt.GapTracker.label({"status": "parcial", "max_status": "parcial"}) == "parcial (cobertura prevista)"
    assert gt.GapTracker.label({"status": "sin_automatizar", "max_status": "parcial"}) == "sin_automatizar"
    assert gt.GapTracker.label({"status": "cerrada", "max_status": "cerrada"}) == "cerrada"
    assert gt.GapTracker.label({"status": "parcial", "max_status": "cerrada"}) == "parcial"


# ---------------------------------------------------------------------------
# Higiene del módulo
# ---------------------------------------------------------------------------

def module_tree() -> ast.AST:
    return ast.parse(MODULE_PATH.read_bytes().decode("utf-8"), feature_version=(3, 9))


def test_the_module_imports_only_the_standard_library_and_the_sibling_inventory(gt):
    imported = set()
    for node in ast.walk(module_tree()):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported and imported <= ALLOWED_IMPORTS, sorted(imported - ALLOWED_IMPORTS)
    assert not imported & FORBIDDEN_IMPORTS


def test_the_module_never_launches_programs_reads_the_clock_loads_code_or_deletes_files(gt):
    calls = [node.func for node in ast.walk(module_tree()) if isinstance(node, ast.Call)]
    assert not {func.id for func in calls if isinstance(func, ast.Name)} & FORBIDDEN_BUILTINS
    assert not {func.attr for func in calls if isinstance(func, ast.Attribute)} & FORBIDDEN_METHODS


def test_the_module_runs_on_python_3_9_has_lf_no_bom_and_no_private_data(gt):
    raw = MODULE_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    text = raw.decode("utf-8")
    module_tree()
    assert [item for item in PRIVATE if item.lower() in text.lower()] == []
    assert [a for a in policy.find_account_ids(text) if a != "123456789012"] == []


def test_the_common_block_texts_are_the_ones_the_policy_fixes_and_match_the_sibling_modules(gt):
    assert gt.PROFESSIONAL_REVIEW_WARNING == policy.PROFESSIONAL_REVIEW_WARNING
    assert gt.PROPRIETARY_DEPENDENCY_NOTE == policy.PROPRIETARY_DEPENDENCY_NOTE
    blocks = []
    for name in ("gap_tracking.py", "observability.py", "operations.py"):
        source = (SCRIPTS / name).read_bytes().decode("utf-8")
        assert source.count(BEGIN_MARK) == 1 and source.count(END_MARK) == 1, name
        blocks.append(source[source.index(BEGIN_MARK):source.index(END_MARK) + len(END_MARK)])
    assert blocks[0] == blocks[1] == blocks[2]


def test_the_default_matrix_and_the_sources_have_no_clock_constant_for_the_number_of_gaps(gt):
    tree = module_tree()
    assigned = [node for node in ast.walk(tree) if isinstance(node, ast.Constant) and type(node.value) is int and node.value == 14]
    assert assigned == [], "el número de brechas sale de la matriz, no de una constante"
