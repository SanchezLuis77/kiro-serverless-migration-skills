"""
test_s05_template_inventory.py: lector de plantillas `template_inventory.py` (tarea 16.15, C05.1; R16.3 y R17.4;
cláusula RES, Skill 5; `docs/ITERACION_SKILL_05.md`, filas 1, 8 y 10).

`TemplateInventory` lee una plantilla CloudFormation/SAM en YAML o JSON con la biblioteca estándar y devuelve
`Transform`, parámetros, recursos (id lógico, `Type` y bloque `Properties` como texto) y salidas. No valida ni
sustituye a cfn-lint: sirve a las reglas de brecha (16.18), a la observabilidad (16.19) y a la operación (16.20).

Qué fija este archivo (ejemplos concretos, sin Hypothesis)
  * Fragmentos sintéticos: `Transform` ausente, cadena y lista; parámetros con y sin `Default`; recursos con etiquetas
    cortas (`!Ref`, `!Sub`, `!GetAtt`, `!ImportValue`, `!Join`, `!Select`, `!If`) y `Fn::` en forma larga; escalares de
    bloque `|` y `>` cuyo contenido parece YAML; comentarios y cadenas con comillas; salidas con y sin `Export`; JSON
    equivalente a YAML.
  * El bloque de propiedades como texto conserva el contenido exacto del recurso (`Tracing: Active`, `DBProxy`, los
    comentarios y las comillas), con sangría relativa y fin de línea LF. La búsqueda `contains` ignora los comentarios:
    la plantilla del authorizer comenta «con Tracing: Active» dentro de las propiedades de la función, de modo que
    una búsqueda de texto sin más daría `Tracing: Active` aunque la propiedad ya valga `PassThrough` (la mutación de
    `test_s05_gap_tracking.py`).
  * Errores controlados: una excepción propia (`TemplateInventoryError`, subclase de `ValueError`) con un mensaje de
    una línea que nombra el archivo (solo el nombre, nunca la carpeta) para un texto que no es YAML ni JSON, un
    archivo vacío o ausente, un JSON roto, una sangría con tabuladores, un recurso sin `Type`, un identificador
    repetido y un valor de estilo de flujo que el lector no admite. Un identificador repetido es un error y no se
    elige uno de los dos: el inventario no puede contar dos veces ni callar un recurso.
  * Oráculo: PyYAML (`_test_support/cfn.py`, solo en pruebas) lee las `*.reference.yaml` de los Skills 02 a 04 y las 27
    plantillas que la cadena genera con la disposición por defecto en una carpeta temporal; los ids lógicos, los `Type`,
    los parámetros, la `Transform`, las salidas, las claves de propiedades de cada recurso y las variables de entorno de
    cada función deben coincidir exactamente con las del inventario.
  * Higiene del módulo: solo biblioteca estándar (recorrido AST de sus importaciones), sintaxis y API de Python 3.9,
    sin red ni programas externos ni escritura de archivos, UTF-8 sin BOM y LF, sin datos personales.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_template_inventory.py -q
"""
import ast
import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

from _test_support import cfn
from _test_support.skill_registry import SKILL_05, prepare_upstream

SCRIPTS = Path(__file__).resolve().parent.parent
SKILLS = SCRIPTS.parents[1]
REPO = SKILLS.parent
MODULE_PATH = SCRIPTS / "template_inventory.py"
MONOLITH = REPO / "monolith"
SAM = "AWS::Serverless-2016-10-31"

REFERENCE_TEMPLATES = sorted(
    path for pattern in ("skill-02-persistence", "skill-03-strangler", "skill-04-uploads")
    for path in (SKILLS / pattern / "templates").glob("*.reference.yaml")
)
AUTHORIZER_REFERENCE = SKILLS / "skill-03-strangler" / "templates" / "template-authorizer.reference.yaml"
PRESIGNED_REFERENCE = SKILLS / "skill-04-uploads" / "templates" / "template-presigned-lambda.reference.yaml"


@pytest.fixture(scope="module")
def ti():
    """El módulo bajo prueba, importado desde `scripts/` (rojo mientras no exista)."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    return importlib.import_module("template_inventory")


def parse(ti, text: str, source: str = "plantilla-de-prueba.yaml"):
    return ti.TemplateInventory.parse(text, source)


# ---------------------------------------------------------------------------
# Fragmentos sintéticos
# ---------------------------------------------------------------------------

#: Plantilla con todas las construcciones que leen los Skills 02 a 05. `Resources:` y `Type:` aparecen también donde
#: no son YAML (un comentario, un escalar `>`, un escalar `|` con código) para que el lector no los confunda.
FRAGMENT = """\
# Comentario inicial con Resources: y Type: AWS::Fake::Thing
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: >
  Plantilla de prueba: lleva dos puntos y una línea
  Resources:
  que parece una sección, pero es texto.

Parameters:
  EnvironmentName:
    Type: String
    Default: 'taller'   # comentario final
    Description: 'Nombre: del ambiente # no es un comentario'
  Retention:
    Type: Number
    Default: 7
    AllowedValues: [1, 3, 7, 14]
  Secret:
    Type: String
    NoEcho: true
  Empty:
    Type: String
    Default: ''
  Quoted:
    Type: String
    Default: "dijo \\"hola\\" # y adiós"
  Url:
    Type: String
    Default: http://internal.local:5000/x
  ListDefault:
    Type: CommaDelimitedList
    Default:
      - a
      - b
  Flag:
    Type: String
    Default: true

Conditions:
  IsProd: !Equals [!Ref EnvironmentName, prod]

Resources:
  # Función con etiquetas cortas
  ApiFunction:
    Type: AWS::Serverless::Function
    Properties:
      FunctionName: !Sub '${EnvironmentName}-api'
      CodeUri: ./api/
      Handler: app.handler
      Tracing: Active
      Environment:
        Variables:
          TABLE: !Ref Table
          ROLE_ARN: !GetAtt Role.Arn
          BUCKET: !ImportValue
            Fn::Sub: '${EnvironmentName}-bucket'
          JOINED: !Join ['-', [!Ref EnvironmentName, x]]
          PICK: !Select [0, !Split [',', !Ref Retention]]
          COND: !If [IsProd, 'a', !Ref 'AWS::NoValue']
      # comentario dentro de las propiedades
      Events:
        Get:
          Type: Api
          Properties:
            Path: /x
            Method: GET
  Table:
    Type: AWS::DynamoDB::Table
    Condition: IsProd
    DependsOn:
      - ApiFunction
    Properties:
      BillingMode: PAY_PER_REQUEST   # barato
  InlineFunction:
    Type: AWS::Lambda::Function
    Properties:
      Handler: index.handler
      Code:
        ZipFile: |
          import json
          # este comentario es código, no YAML
          Resources:
            Fake:
              Type: AWS::Fake::Thing
          def handler(event, context):
              return {"statusCode": 200}
      Runtime: python3.11
  Role:
    Properties:
      AssumeRolePolicyDocument: {}
    Type: AWS::IAM::Role
  Authorizer:
    Type: AWS::ApiGateway::Authorizer
    Properties:
      Name: !Sub '${EnvironmentName}-jwt-authorizer'
      Type: TOKEN
      AuthorizerUri:
        Fn::Sub:
          - 'arn:${AWS::Partition}:x/${AuthorizerArn}/invocations'
          - AuthorizerArn:
              Fn::ImportValue: !Sub '${EnvironmentName}-AuthorizerFunctionArn'
  # Viejo:
  #   Type: AWS::RDS::DBProxy
  DBProxy:
    Type: AWS::SNS::Topic
    Properties:
      DisplayName: 'Un tema que se llama DBProxy pero no lo es'

Outputs:
  ApiFunctionName:
    Description: 'Nombre'
    Value: !Ref ApiFunction
    Export:
      Name: !Sub '${EnvironmentName}-ApiFunctionName'
  Plain:
    Value: !Ref Table
  LongForm:
    Value: x
    Export:
      Name:
        Fn::Sub: '${EnvironmentName}-LongForm'
"""

#: Expectativa escrita a mano para `FRAGMENT` (la prueba del oráculo comprueba además que PyYAML coincide).
FRAGMENT_RESOURCES = [
    ("ApiFunction", "AWS::Serverless::Function"),
    ("Table", "AWS::DynamoDB::Table"),
    ("InlineFunction", "AWS::Lambda::Function"),
    ("Role", "AWS::IAM::Role"),
    ("Authorizer", "AWS::ApiGateway::Authorizer"),
    ("DBProxy", "AWS::SNS::Topic"),
]

#: Recurso con comentarios, comillas y un escalar de bloque: su `properties_text` debe quedar tal cual, con la sangría
#: relativa a la primera propiedad.
PROBE = """\
Resources:
  Probe:
    Type: AWS::Serverless::Function   # tipo de la función
    # comentario antes de Properties
    Properties:
      # primera línea: comentario
      Tracing: Active
      Timeout: 8   # segundos
      Environment:
        Variables:
          A: 'uno'
          B: "dos"
      Description: |
        Línea 1
        # no es un comentario

        Línea 3
    DependsOn: Other
  Other:
    Type: AWS::SNS::Topic
"""

PROBE_PROPERTIES = (
    "# primera línea: comentario\n"
    "Tracing: Active\n"
    "Timeout: 8   # segundos\n"
    "Environment:\n"
    "  Variables:\n"
    "    A: 'uno'\n"
    "    B: \"dos\"\n"
    "Description: |\n"
    "  Línea 1\n"
    "  # no es un comentario\n"
    "\n"
    "  Línea 3"
)

#: La misma plantilla en JSON, con las construcciones intrínsecas en forma larga.
EQUIVALENT_YAML = """\
Transform:
  - AWS::Serverless-2016-10-31
Parameters:
  Stage:
    Type: String
    Default: dev
  Memory:
    Type: Number
    Default: 256
  Token:
    Type: String
Resources:
  Fn:
    Type: AWS::Serverless::Function
    Properties:
      Handler: app.handler
      Tracing: Active
      Environment:
        Variables:
          STAGE: !Ref Stage
  Topic:
    Type: AWS::SNS::Topic
Outputs:
  FnName:
    Value: !Ref Fn
    Export:
      Name: !Sub '${Stage}-FnName'
  TopicArn:
    Value: !Ref Topic
"""

EQUIVALENT_JSON = json.dumps({
    "Transform": ["AWS::Serverless-2016-10-31"],
    "Parameters": {
        "Stage": {"Type": "String", "Default": "dev"},
        "Memory": {"Type": "Number", "Default": 256},
        "Token": {"Type": "String"},
    },
    "Resources": {
        "Fn": {"Type": "AWS::Serverless::Function",
               "Properties": {"Handler": "app.handler", "Tracing": "Active",
                              "Environment": {"Variables": {"STAGE": {"Ref": "Stage"}}}}},
        "Topic": {"Type": "AWS::SNS::Topic"},
    },
    "Outputs": {
        "FnName": {"Value": {"Ref": "Fn"}, "Export": {"Name": {"Fn::Sub": "${Stage}-FnName"}}},
        "TopicArn": {"Value": {"Ref": "Topic"}},
    },
}, indent=2)


# ---------------------------------------------------------------------------
# Vistas comparables (inventario frente a PyYAML)
# ---------------------------------------------------------------------------

def oracle_default(spec: Any) -> Any:
    """`Default` como texto si es escalar (el inventario no lo lee si es lista o mapa)."""
    value = spec.get("Default") if isinstance(spec, dict) else None
    if value is None or isinstance(value, (list, dict)):
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value).rstrip("\n")


def oracle_view(document: Dict[str, Any]) -> Dict[str, Any]:
    transform = document.get("Transform")
    resources = document.get("Resources") or {}
    shared = ((((document.get("Globals") or {}).get("Function") or {}).get("Environment") or {}).get("Variables")) or {}
    functions = {}
    for lid, spec in resources.items():
        if spec.get("Type") in ("AWS::Serverless::Function", "AWS::Lambda::Function"):
            own = (((spec.get("Properties") or {}).get("Environment") or {}).get("Variables")) or {}
            functions[lid] = tuple(sorted(set(shared) | set(own)))
    return {
        "transform": tuple([transform] if isinstance(transform, str) else (transform or ())),
        "parameters": {name: (spec.get("Type"), oracle_default(spec))
                       for name, spec in (document.get("Parameters") or {}).items()},
        "resources": [(lid, spec.get("Type")) for lid, spec in resources.items()],
        "property_keys": {lid: tuple(spec["Properties"]) if isinstance(spec.get("Properties"), dict) else ()
                          for lid, spec in resources.items()},
        "outputs": [(lid, bool(spec.get("Export"))) for lid, spec in (document.get("Outputs") or {}).items()],
        "function_environment": functions,
    }


def inventory_view(inventory) -> Dict[str, Any]:
    return {
        "transform": tuple(inventory.transform),
        "parameters": {name: (p.type, p.default) for name, p in inventory.parameters.items()},
        "resources": [(r.logical_id, r.type) for r in inventory.resources],
        "property_keys": {r.logical_id: tuple(r.property_keys()) for r in inventory.resources},
        "outputs": [(o.logical_id, o.export_name is not None) for o in inventory.outputs],
        "function_environment": {r.logical_id: inventory.function_environment(r) for r in inventory.functions()},
    }


def differences(expected: Dict[str, Any], actual: Dict[str, Any]) -> List[str]:
    return [f"{key}: PyYAML={expected[key]!r} inventario={actual[key]!r}" for key in expected if expected[key] != actual[key]]


# ---------------------------------------------------------------------------
# Transform
# ---------------------------------------------------------------------------

def test_transform_is_empty_when_the_template_does_not_declare_it(ti):
    inventory = parse(ti, "Resources:\n  T:\n    Type: AWS::SNS::Topic\n")
    assert tuple(inventory.transform) == ()


@pytest.mark.parametrize("line", [
    "Transform: AWS::Serverless-2016-10-31",
    "Transform: 'AWS::Serverless-2016-10-31'",
    'Transform: "AWS::Serverless-2016-10-31"   # SAM',
])
def test_transform_as_a_string(ti, line):
    inventory = parse(ti, f"AWSTemplateFormatVersion: '2010-09-09'\n{line}\nResources:\n  T:\n    Type: AWS::SNS::Topic\n")
    assert tuple(inventory.transform) == (SAM,)


@pytest.mark.parametrize("block", [
    "Transform: [AWS::Serverless-2016-10-31, AWS::LanguageExtensions]",
    "Transform: ['AWS::Serverless-2016-10-31', \"AWS::LanguageExtensions\"]   # lista de flujo",
    "Transform:\n  - AWS::Serverless-2016-10-31\n  - AWS::LanguageExtensions",
    "Transform:\n- AWS::Serverless-2016-10-31   # secuencia sin sangría\n- 'AWS::LanguageExtensions'",
])
def test_transform_as_a_list(ti, block):
    inventory = parse(ti, f"{block}\nResources:\n  T:\n    Type: AWS::SNS::Topic\n")
    assert tuple(inventory.transform) == (SAM, "AWS::LanguageExtensions")


# ---------------------------------------------------------------------------
# Parámetros
# ---------------------------------------------------------------------------

def test_parameters_report_type_and_scalar_default_and_none_when_there_is_no_scalar_default(ti):
    inventory = parse(ti, FRAGMENT)
    assert {name: (p.type, p.default) for name, p in inventory.parameters.items()} == {
        "EnvironmentName": ("String", "taller"),          # comillas simples y comentario final fuera
        "Retention": ("Number", "7"),
        "Secret": ("String", None),                       # sin Default
        "Empty": ("String", ""),                          # Default vacío no es «sin Default»
        "Quoted": ("String", 'dijo "hola" # y adiós'),    # comillas dobles con escapes; el # entre comillas no comenta
        "Url": ("String", "http://internal.local:5000/x"),
        "ListDefault": ("CommaDelimitedList", None),      # lista de bloque: no es escalar
        "Flag": ("String", "true"),
    }
    assert list(inventory.parameters) == ["EnvironmentName", "Retention", "Secret", "Empty", "Quoted", "Url",
                                          "ListDefault", "Flag"]
    assert inventory.parameters["Secret"].name == "Secret"


def test_a_block_scalar_default_is_a_scalar(ti):
    text = "Parameters:\n  P:\n    Type: String\n    Default: >\n      uno\n      dos\nResources:\n  T:\n    Type: AWS::SNS::Topic\n"
    assert parse(ti, text).parameters["P"].default == "uno dos"


# ---------------------------------------------------------------------------
# Recursos
# ---------------------------------------------------------------------------

def test_resources_come_in_file_order_with_logical_id_and_type(ti):
    inventory = parse(ti, FRAGMENT)
    assert [(r.logical_id, r.type) for r in inventory.resources] == FRAGMENT_RESOURCES


def test_the_fragment_is_valid_yaml_and_the_inventory_matches_pyyaml(ti):
    """Control del propio fragmento (PyYAML solo como oráculo de pruebas): lo que lee el inventario es lo que lee un parser completo."""
    expected = oracle_view(cfn.load_template_text(FRAGMENT))
    assert differences(expected, inventory_view(parse(ti, FRAGMENT))) == []


def test_text_that_looks_like_yaml_inside_scalars_and_comments_creates_no_resource(ti):
    inventory = parse(ti, FRAGMENT)
    ids = [r.logical_id for r in inventory.resources]
    assert "Fake" not in ids and "Viejo" not in ids
    assert "AWS::Fake::Thing" not in {r.type for r in inventory.resources}
    assert inventory.find(type="AWS::RDS::DBProxy") == []   # el recurso comentado no existe


def test_a_logical_id_named_like_a_type_keeps_its_own_type(ti):
    inventory = parse(ti, FRAGMENT)
    assert [r.logical_id for r in inventory.find(type="AWS::SNS::Topic")] == ["DBProxy"]
    topic = inventory.find(type="AWS::SNS::Topic")[0]
    assert "DBProxy" in topic.properties_text           # el texto de las propiedades conserva el contenido
    assert not any(r.contains("AWS::RDS::DBProxy") for r in inventory.resources)


def test_the_type_is_the_one_of_the_resource_and_not_a_property_called_type(ti):
    inventory = parse(ti, FRAGMENT)
    by_id = {r.logical_id: r for r in inventory.resources}
    assert by_id["Authorizer"].type == "AWS::ApiGateway::Authorizer"          # la propiedad `Type: TOKEN` no cuenta
    assert by_id["Authorizer"].property("Type") == "TOKEN"
    assert by_id["Role"].type == "AWS::IAM::Role"                             # `Properties` antes de `Type`
    assert by_id["Role"].properties_text == "AssumeRolePolicyDocument: {}"


def test_properties_text_keeps_the_exact_content_of_the_resource(ti):
    probe = {r.logical_id: r for r in parse(ti, PROBE).resources}["Probe"]
    assert probe.type == "AWS::Serverless::Function"
    assert probe.properties_text == PROBE_PROPERTIES
    assert "Tracing: Active" in probe.properties_text


def test_properties_text_is_the_same_with_crlf_line_endings(ti):
    lf = parse(ti, PROBE).resources[0].properties_text
    crlf = parse(ti, PROBE.replace("\n", "\r\n")).resources[0].properties_text
    assert crlf == lf and "\r" not in crlf


def test_properties_text_of_a_function_with_short_tags_keeps_every_line_and_the_relative_indentation(ti):
    api = parse(ti, FRAGMENT).find(type="AWS::Serverless::Function")[0]
    lines = api.properties_text.split("\n")
    assert lines[0] == "FunctionName: !Sub '${EnvironmentName}-api'"
    assert "Tracing: Active" in lines
    assert "  Variables:" in lines and "    TABLE: !Ref Table" in lines
    assert "    BUCKET: !ImportValue" in lines and "      Fn::Sub: '${EnvironmentName}-bucket'" in lines
    assert "    JOINED: !Join ['-', [!Ref EnvironmentName, x]]" in lines
    assert "# comentario dentro de las propiedades" in lines
    assert lines[-1] == "      Method: GET"


def test_a_resource_without_properties_has_an_empty_text(ti):
    inventory = parse(ti, "Resources:\n  Q:\n    Type: AWS::SQS::Queue\n    DependsOn: X\n  X:\n    Type: AWS::SNS::Topic\n")
    assert [r.properties_text for r in inventory.resources] == ["", ""]


def test_contains_ignores_comments_and_collapses_spaces_but_not_scalar_content(ti):
    probe = parse(ti, PROBE).resources[0]
    assert probe.contains("Tracing: Active")
    assert probe.contains("Tracing:    Active") and probe.contains("Timeout: 8")
    assert not probe.contains("segundos")                  # comentario al final de una línea
    assert not probe.contains("primera línea")             # línea de comentario
    assert probe.contains("# no es un comentario")         # contenido de un escalar `|`, no un comentario YAML
    assert not probe.contains("Tracing: PassThrough")


def test_property_reads_scalars_and_blocks_as_text_and_property_keys_lists_the_keys(ti):
    probe = parse(ti, PROBE).resources[0]
    assert probe.property("Tracing") == "Active"
    assert probe.property("Timeout") == "8"                # sin el comentario final
    assert probe.property("Environment", "Variables", "B") == "dos"
    assert probe.property("Environment", "Variables") == "A: 'uno'\nB: \"dos\""
    assert probe.property("Description") == "Línea 1\n# no es un comentario\n\nLínea 3"
    assert probe.property("Memory") is None and probe.property("Environment", "Nada") is None
    assert probe.property_keys() == ("Tracing", "Timeout", "Environment", "Description")
    assert probe.property_keys("Environment", "Variables") == ("A", "B")
    assert probe.property_keys("Nada") == ()
    api = parse(ti, FRAGMENT).resources[0]
    assert api.property("FunctionName") == "!Sub '${EnvironmentName}-api'"   # con etiqueta, el texto tal cual


def test_find_returns_the_resources_of_a_type_and_functions_the_lambda_ones(ti):
    inventory = parse(ti, FRAGMENT)
    assert [r.logical_id for r in inventory.find(type="AWS::Serverless::Function")] == ["ApiFunction"]
    assert inventory.find(type="AWS::S3::Bucket") == []
    assert [r.logical_id for r in inventory.find()] == [lid for lid, _ in FRAGMENT_RESOURCES]
    assert [r.logical_id for r in inventory.functions()] == ["ApiFunction", "InlineFunction"]


def test_function_environment_joins_globals_and_the_function_own_variables(ti):
    text = (
        "Transform: AWS::Serverless-2016-10-31\n"
        "Globals:\n"
        "  Function:\n"
        "    Timeout: 10\n"
        "    Environment:\n"
        "      Variables:\n"
        "        SHARED: x\n"
        "        BUCKET_NAME: !ImportValue\n"
        "          Fn::Sub: '${Stack}-BucketName'\n"
        "Resources:\n"
        "  A:\n"
        "    Type: AWS::Serverless::Function\n"
        "    Properties:\n"
        "      Handler: a.h\n"
        "      Environment:\n"
        "        Variables:\n"
        "          OWN: 1\n"
        "          SHARED: y\n"
        "  B:\n"
        "    Type: AWS::Serverless::Function\n"
        "    Properties:\n"
        "      Handler: b.h\n"
        "  Topic:\n"
        "    Type: AWS::SNS::Topic\n"
    )
    inventory = parse(ti, text)
    by_id = {r.logical_id: r for r in inventory.resources}
    assert inventory.function_environment(by_id["A"]) == ("BUCKET_NAME", "OWN", "SHARED")
    assert inventory.function_environment(by_id["B"]) == ("BUCKET_NAME", "SHARED")
    assert inventory.globals_text.startswith("Function:\n  Timeout: 10")


def test_globals_do_not_reach_a_plain_lambda_function_because_sam_does_not_apply_them(ti):
    text = (
        "Transform: AWS::Serverless-2016-10-31\n"
        "Globals:\n  Function:\n    Environment:\n      Variables:\n        SHARED: x\n"
        "Resources:\n"
        "  Sam:\n    Type: AWS::Serverless::Function\n    Properties:\n      Handler: a.h\n"
        "  Plain:\n    Type: AWS::Lambda::Function\n    Properties:\n      Handler: b.h\n"
        "      Environment:\n        Variables:\n          OWN: 1\n"
    )
    inventory = parse(ti, text)
    assert {r.logical_id: inventory.function_environment(r) for r in inventory.functions()} == {
        "Sam": ("SHARED",), "Plain": ("OWN",)}


# ---------------------------------------------------------------------------
# Salidas
# ---------------------------------------------------------------------------

def test_outputs_report_the_export_name_expression_or_none(ti):
    outputs = {o.logical_id: o.export_name for o in parse(ti, FRAGMENT).outputs}
    assert list(outputs) == ["ApiFunctionName", "Plain", "LongForm"]
    assert outputs["ApiFunctionName"] == "!Sub '${EnvironmentName}-ApiFunctionName'"
    assert outputs["Plain"] is None
    assert outputs["LongForm"] == "Fn::Sub: '${EnvironmentName}-LongForm'"


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def test_json_gives_the_same_inventory_as_the_equivalent_yaml(ti):
    from_yaml = inventory_view(parse(ti, EQUIVALENT_YAML, "equivalente.yaml"))
    from_json = inventory_view(parse(ti, EQUIVALENT_JSON, "equivalente.json"))
    assert from_json == from_yaml
    assert from_json["transform"] == (SAM,)
    assert from_json["parameters"]["Memory"] == ("Number", "256")
    assert from_json["parameters"]["Token"] == ("String", None)
    assert from_json["function_environment"] == {"Fn": ("STAGE",)}


def test_json_properties_are_rendered_as_key_value_lines_so_text_searches_work(ti):
    function = parse(ti, EQUIVALENT_JSON, "equivalente.json").find(type="AWS::Serverless::Function")[0]
    assert function.contains("Tracing: Active")
    assert function.property("Tracing") == "Active"
    assert function.property_keys() == ("Handler", "Tracing", "Environment")


def test_read_decodes_utf8_with_or_without_bom_from_a_file(ti, tmp_path):
    body = "Resources:\n  T:\n    Type: AWS::SNS::Topic\n    Properties:\n      DisplayName: 'Aviso: ñandú'\n"
    plain, bom = tmp_path / "sin-bom.yaml", tmp_path / "con-bom.yaml"
    plain.write_bytes(body.encode("utf-8"))
    bom.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))
    read_plain, read_bom = ti.TemplateInventory.read(plain), ti.TemplateInventory.read(bom)
    assert read_plain.resources[0].properties_text == "DisplayName: 'Aviso: ñandú'"
    assert read_bom.resources == read_plain.resources and read_bom.source == "con-bom.yaml"


# ---------------------------------------------------------------------------
# Errores controlados
# ---------------------------------------------------------------------------

def assert_controlled(ti, error, name: str) -> None:
    assert isinstance(error, ti.TemplateInventoryError) and isinstance(error, ValueError)
    message = str(error)
    assert name in message, f"el mensaje no nombra el archivo: {message!r}"
    assert "\n" not in message and "Traceback" not in message


def test_text_that_is_neither_yaml_nor_json_gives_a_controlled_error(ti):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, "esto no es una plantilla\ny tampoco lo es esta línea\n", "no-es-plantilla.txt")
    assert_controlled(ti, caught.value, "no-es-plantilla.txt")


def test_yaml_without_any_template_section_is_not_a_template(ti):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, "nombre: algo\nvalor: otro\n", "datos.yaml")
    assert_controlled(ti, caught.value, "datos.yaml")


@pytest.mark.parametrize("text", ["", "   \n\n  \n"])
def test_an_empty_file_gives_a_controlled_error(ti, text):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, text, "vacia.yaml")
    assert_controlled(ti, caught.value, "vacia.yaml")


@pytest.mark.parametrize("text", ['{"Resources": {', '{"Resources": [1, 2]}', "[1, 2]"])
def test_a_broken_json_or_a_json_that_is_not_a_template_gives_a_controlled_error(ti, text):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, text, "rota.json")
    assert_controlled(ti, caught.value, "rota.json")


def test_tab_indentation_is_reported(ti):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, "Resources:\n\tT:\n\t\tType: AWS::SNS::Topic\n", "tabs.yaml")
    assert_controlled(ti, caught.value, "tabs.yaml")
    assert "tabulador" in str(caught.value) and "2" in str(caught.value)


def test_tabs_inside_a_block_scalar_are_content_and_not_an_error(ti):
    text = (
        "Resources:\n  F:\n    Type: AWS::Lambda::Function\n    Properties:\n      Code:\n        ZipFile: |\n"
        "          if x:\n          \treturn 1\n"      # 10 espacios de sangría del escalar y después un tabulador de contenido
    )
    function = parse(ti, text).resources[0]
    assert function.logical_id == "F" and function.properties_text.endswith("\treturn 1")


def test_a_missing_file_names_the_file_and_not_its_folder(ti, tmp_path):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        ti.TemplateInventory.read(tmp_path / "no-existe.yaml")
    assert_controlled(ti, caught.value, "no-existe.yaml")
    assert str(tmp_path) not in str(caught.value)


def test_a_file_that_is_not_utf8_names_the_file(ti, tmp_path):
    path = tmp_path / "latin1.yaml"
    path.write_bytes("Description: señor\nResources:\n  T:\n    Type: AWS::SNS::Topic\n".encode("latin-1"))
    with pytest.raises(ti.TemplateInventoryError) as caught:
        ti.TemplateInventory.read(path)
    assert_controlled(ti, caught.value, "latin1.yaml")


DUPLICATED_RESOURCE = "Resources:\n  A:\n    Type: AWS::SNS::Topic\n  B:\n    Type: AWS::SNS::Topic\n  A:\n    Type: AWS::SQS::Queue\n"


def test_a_repeated_resource_id_is_an_error_naming_the_id_and_both_lines(ti):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, DUPLICATED_RESOURCE, "duplicada.yaml")
    assert_controlled(ti, caught.value, "duplicada.yaml")
    assert "'A'" in str(caught.value) and "líneas 2 y 6" in str(caught.value)


def test_a_repeated_parameter_or_output_id_is_an_error(ti):
    params = "Parameters:\n  P:\n    Type: String\n  P:\n    Type: Number\nResources:\n  T:\n    Type: AWS::SNS::Topic\n"
    outputs = "Resources:\n  T:\n    Type: AWS::SNS::Topic\nOutputs:\n  O:\n    Value: a\n  O:\n    Value: b\n"
    for text, what in ((params, "parámetro"), (outputs, "salida")):
        with pytest.raises(ti.TemplateInventoryError) as caught:
            parse(ti, text, "repetido.yaml")
        assert_controlled(ti, caught.value, "repetido.yaml")
        assert what in str(caught.value)


def test_a_repeated_key_in_json_is_an_error(ti):
    text = '{"Resources": {"A": {"Type": "AWS::SNS::Topic"}, "A": {"Type": "AWS::SQS::Queue"}}}'
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, text, "repetida.json")
    assert_controlled(ti, caught.value, "repetida.json")
    assert "'A'" in str(caught.value)


@pytest.mark.parametrize("text, name", [
    ("Resources:\n  NoType:\n    Properties:\n      A: 1\n", "yaml"),
    ('{"Resources": {"NoType": {"Properties": {"A": 1}}}}', "json"),
])
def test_a_resource_without_type_is_an_error_naming_the_resource(ti, text, name):
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, text, f"sin-type.{name}")
    assert_controlled(ti, caught.value, f"sin-type.{name}")
    assert "'NoType'" in str(caught.value)


def test_a_flow_style_resource_is_reported_as_not_supported_with_its_line(ti):
    text = "Resources:\n  T: {Type: AWS::SNS::Topic, Properties: {DisplayName: x}}\n"
    with pytest.raises(ti.TemplateInventoryError) as caught:
        parse(ti, text, "flujo.yaml")
    assert_controlled(ti, caught.value, "flujo.yaml")
    assert "línea 2" in str(caught.value)


# ---------------------------------------------------------------------------
# Plantillas reales
# ---------------------------------------------------------------------------

def test_there_are_reference_templates_from_skills_02_to_04():
    names = {path.name for path in REFERENCE_TEMPLATES}
    assert len(REFERENCE_TEMPLATES) == 10
    assert {"template-vpc.reference.yaml", "template-api-phase.reference.yaml", "template-s3.reference.yaml"} <= names


@pytest.mark.parametrize("path", REFERENCE_TEMPLATES, ids=lambda path: path.name)
def test_reference_templates_read_like_pyyaml_reads_them(ti, path):
    expected = oracle_view(cfn.load_template(path))
    inventory = ti.TemplateInventory.read(path)
    assert differences(expected, inventory_view(inventory)) == []
    assert tuple(inventory.transform) == (SAM,)
    assert inventory.resources, f"{path.name}: sin recursos"


def test_the_authorizer_reference_reads_function_table_and_log_group(ti):
    inventory = ti.TemplateInventory.read(AUTHORIZER_REFERENCE)
    assert [(r.logical_id, r.type) for r in inventory.resources] == [
        ("AuthorizerFunction", "AWS::Serverless::Function"),
        ("TokenBlacklistTable", "AWS::DynamoDB::Table"),
        ("AuthorizerLogGroup", "AWS::Logs::LogGroup"),
    ]
    assert inventory.parameters["RevocationFailMode"].default == "open"
    assert inventory.parameters["JWTSecretKey"].default is None
    function = inventory.functions()[0]
    assert function.contains("Tracing: Active") and function.property("Tracing") == "Active"
    assert inventory.find(type="AWS::DynamoDB::Table")[0].contains("TimeToLiveSpecification")
    assert [o.logical_id for o in inventory.outputs] == ["AuthorizerFunctionArn", "TokenBlacklistTableName",
                                                         "TokenBlacklistTableArn"]
    assert inventory.outputs[0].export_name == "!Sub '${EnvironmentName}-AuthorizerFunctionArn'"
    assert inventory.function_environment(function) == ("BLACKLIST_TABLE_NAME", "JWT_SECRET_KEY", "LOG_LEVEL",
                                                        "REVOCATION_FAIL_MODE")


def test_a_tracing_comment_does_not_keep_a_function_traced_once_the_property_changes(ti):
    """El authorizer real comenta «con Tracing: Active» dentro de las propiedades de su función; con la propiedad en `PassThrough` no hay trazado."""
    text = AUTHORIZER_REFERENCE.read_text(encoding="utf-8")
    assert text.count("Tracing: Active") == 2, "control: una propiedad y un comentario con el mismo texto"
    mutated = text.replace("      Tracing: Active\n", "      Tracing: PassThrough\n")
    assert mutated != text
    function = parse(ti, mutated, "authorizer-mutada.yaml").functions()[0]
    assert "con Tracing: Active" in function.properties_text   # el texto exacto conserva el comentario
    assert not function.contains("Tracing: Active")
    assert function.property("Tracing") == "PassThrough"


def test_the_presigned_reference_shares_its_environment_through_globals(ti):
    inventory = ti.TemplateInventory.read(PRESIGNED_REFERENCE)
    function = inventory.functions()[0]
    assert function.logical_id == "PresignedUrlFunction"
    assert function.property_keys("Environment") == ()   # las variables están en Globals
    assert inventory.function_environment(function) == ("ALLOWED_EXTENSIONS", "ALLOWED_ORIGIN", "BUCKET_NAME",
                                                        "MAX_FILE_SIZE_MB", "URL_EXPIRATION_SECONDS")
    assert inventory.find(type="AWS::Serverless::Api")[0].contains("TracingEnabled: true")


@pytest.fixture(scope="module")
def chain(tmp_path_factory):
    """Salida de los Skills 01 a 04 con la disposición por defecto, en una carpeta temporal (una vez por módulo)."""
    if not MONOLITH.exists():
        pytest.skip("monolito de referencia ausente")
    work = tmp_path_factory.mktemp("s05_inventory_chain")
    prepare_upstream(SKILL_05, work)
    return SKILL_05.output_dir(work)


def test_the_27_templates_of_the_default_chain_read_like_pyyaml_reads_them(ti, chain):
    templates = sorted(chain.rglob("*.yaml"))
    assert len(templates) == 27
    problems = {}
    for path in templates:
        expected = oracle_view(cfn.load_template(path))
        found = differences(expected, inventory_view(ti.TemplateInventory.read(path)))
        if found:
            problems[path.relative_to(chain).as_posix()] = found
    assert problems == {}


def test_the_chain_inventory_finds_the_evidence_the_gap_rules_look_for(ti, chain):
    rds = ti.TemplateInventory.read(chain / "persistence" / "template-rds.yaml")
    assert len(rds.find(type="AWS::RDS::DBProxy")) == 1 and len(rds.find(type="AWS::RDS::DBCluster")) == 1
    final_phase = ti.TemplateInventory.read(chain / "strangler" / "phases" / "template-api-phase-5.yaml")
    assert len(final_phase.functions()) == 5
    assert all(function.contains("Tracing: Active") for function in final_phase.functions())
    exports = [o.logical_id for o in final_phase.outputs if o.export_name is not None]
    assert "ApiId" in exports and {f"{m}FunctionName" for m in ("Auth", "Clientes", "Servicios", "Transacciones",
                                                                "Reportes")} <= set(exports)
    assert len(final_phase.find(type="AWS::ApiGateway::Method")) >= 29


# ---------------------------------------------------------------------------
# Higiene del módulo
# ---------------------------------------------------------------------------

ALLOWED_IMPORTS = {"dataclasses", "json", "pathlib", "re", "typing"}
FORBIDDEN_BUILTINS = {"open", "exec", "eval", "compile", "print", "input", "__import__"}
FORBIDDEN_METHODS = {"write_text", "write_bytes", "mkdir", "unlink", "touch", "rename", "rmdir", "system", "popen",
                     "run", "Popen", "urlopen", "connect"}
# Cadenas privadas armadas por partes: este archivo es público y no debe contenerlas completas.
PRIVATE = ("lsan" + "cheor", "C:" + "\\Users", "Desk" + "top", "/ho" + "me/")


def module_source() -> str:
    assert MODULE_PATH.is_file(), f"no existe {MODULE_PATH.name}"
    return MODULE_PATH.read_bytes().decode("utf-8")


def test_the_module_imports_only_the_standard_library(ti):
    tree = ast.parse(module_source())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "importación relativa: el módulo no depende de otros del Skill"
            imported.add((node.module or "").split(".")[0])
    assert imported <= ALLOWED_IMPORTS, f"importaciones fuera de la lista: {sorted(imported - ALLOWED_IMPORTS)}"
    assert "yaml" not in imported


def test_the_module_does_not_use_the_network_run_programs_or_write_files(ti):
    calls = [node.func for node in ast.walk(ast.parse(module_source())) if isinstance(node, ast.Call)]
    builtins_called = {func.id for func in calls if isinstance(func, ast.Name)}
    methods_called = {func.attr for func in calls if isinstance(func, ast.Attribute)}
    assert not (builtins_called & FORBIDDEN_BUILTINS), sorted(builtins_called & FORBIDDEN_BUILTINS)
    assert not (methods_called & FORBIDDEN_METHODS), sorted(methods_called & FORBIDDEN_METHODS)
    assert {"read_bytes", "loads"} <= methods_called, "control: el detector ve las llamadas del módulo"


def test_the_module_runs_on_python_3_9(ti):
    """Sin `match`, sin `X | Y` ni `sys.stdlib_module_names` y sin las opciones de `dataclass` y `zip` que llegaron después."""
    source = module_source()
    tree = ast.parse(source, feature_version=(3, 9))       # `match`, `with (a, b):` y similares fallan aquí
    assert "stdlib_module_names" not in source
    for node in ast.walk(tree):
        assert not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr)), f"línea {node.lineno}: `X | Y`"
        if isinstance(node, ast.Call):
            names = {keyword.arg for keyword in node.keywords}
            assert not ({"slots", "kw_only"} & names) and "strict" not in names, f"línea {node.lineno}"


def test_the_module_is_utf8_without_bom_with_lf_and_has_no_private_data(ti):
    raw = MODULE_PATH.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    text = raw.decode("utf-8")
    assert not [p for p in PRIVATE if p in text]
    assert not [n for n in re.findall(r"\b\d{12}\b", text) if n != "123456789012"]
    assert re.search(r"[áéíóúñ]", text), "documentación en español"


def test_reading_twice_gives_equal_inventories(ti):
    assert parse(ti, FRAGMENT) == parse(ti, FRAGMENT)
    assert parse(ti, FRAGMENT) != parse(ti, PROBE)
