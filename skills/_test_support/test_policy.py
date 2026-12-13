"""
Pruebas del propio `policy.py` (T5, R28): cada detector con casos positivos y negativos.

Usan plantillas y textos mínimos escritos aquí. No ejecutan ningún Skill ni leen su salida:
aplicar la política a la salida de los Skills es trabajo de `test_generated_output_policy.py`
y de las pruebas de cada Skill.
"""
import json
import re
import unicodedata

import pytest
from hypothesis import assume, given, settings, strategies as st

from _test_support import policy

BOM = b"\xef\xbb\xbf"


def _statement(actions, resource="*", effect="Allow"):
    return {"Effect": effect, "Action": actions, "Resource": resource}


def _role_template(*statements):
    """Plantilla mínima con un rol IAM cuyas políticas en línea llevan las sentencias dadas."""
    return {
        "Resources": {
            "FunctionRole": {
                "Type": "AWS::IAM::Role",
                "Properties": {"Policies": [{
                    "PolicyName": "inline",
                    "PolicyDocument": {"Version": "2012-10-17", "Statement": list(statements)},
                }]},
            }
        }
    }


# ---------------------------------------------------------------------------
# Transform SAM (R28.1)
# ---------------------------------------------------------------------------

def test_sam_transform_is_detected_as_text_list_and_mapping():
    assert policy.has_sam_transform({"Transform": policy.SAM_TRANSFORM})
    assert policy.has_sam_transform({"Transform": ["AWS::Include", policy.SAM_TRANSFORM]})
    assert policy.has_sam_transform({"Transform": [{"Name": policy.SAM_TRANSFORM}]})
    # Texto con funciones intrínsecas de CloudFormation: se carga con el cargador de cfn.py.
    assert policy.has_sam_transform(
        "Transform: AWS::Serverless-2016-10-31\n"
        "Resources:\n"
        "  Bucket:\n"
        "    Type: AWS::S3::Bucket\n"
        "    Properties:\n"
        "      BucketName: !Sub '${AWS::StackName}-data'\n")


@pytest.mark.parametrize("template", [
    {},
    {"Transform": "AWS::Include"},
    {"Transform": ["AWS::Include"]},
    {"Transform": "AWS::Serverless-2010-01-01"},
    {"Resources": {"Transform": policy.SAM_TRANSFORM}},  # solo cuenta el nivel superior
    ["Transform", policy.SAM_TRANSFORM],
    "AWSTemplateFormatVersion: '2010-09-09'\nResources: {}\n",
    "# Transform: AWS::Serverless-2016-10-31\nResources: {}\n",  # un comentario no declara nada
])
def test_sam_transform_is_not_detected_when_missing(template):
    assert not policy.has_sam_transform(template)


# ---------------------------------------------------------------------------
# Identificadores fijos de cuenta y de región (R28.2)
# ---------------------------------------------------------------------------

def test_account_id_is_found_in_values_but_not_in_descriptions():
    template = {
        "Description": "Cuenta de ejemplo 123456789012",
        "Parameters": {"Env": {
            "Type": "String",
            "Description": "Como 123456789012",
            "ConstraintDescription": "No uses 123456789012",
        }},
        "Resources": {"Role": {"Type": "AWS::IAM::Role", "Properties": {
            "Description": "Rol de la cuenta 123456789012",
            "RoleName": {"Fn::Sub": "arn:aws:iam::123456789012:role/app"},
        }}},
    }
    found = policy.fixed_account_ids(template)
    assert [(f.where, f.values) for f in found] == [
        ("Resources/Role/Properties/RoleName/Fn::Sub", ("123456789012",))]


def test_account_id_written_as_yaml_number_is_found():
    found = policy.fixed_account_ids("Resources:\n  Topic:\n    Properties:\n      OwnerId: 123456789012\n")
    assert [f.values for f in found] == [("123456789012",)]


@pytest.mark.parametrize("value", [
    {"Fn::Sub": "arn:aws:iam::${AWS::AccountId}:role/app"},
    "1234567890123",       # 13 dígitos
    "12345678901",         # 11 dígitos
    "abc123456789012",     # pegado a letras: un hash, no una cuenta
    "build-20261211",
    {"Ref": "AWS::AccountId"},
])
def test_account_id_is_not_found_in_parameterised_or_other_numbers(value):
    template = {"Resources": {"R": {"Properties": {"Value": value}}}}
    assert policy.fixed_account_ids(template) == []


def test_region_is_found_in_values_zones_and_keys_but_not_in_descriptions():
    template = {
        "Description": "Se despliega en us-east-1",
        "Mappings": {"RegionMap": {"eu-west-3": {"Ami": "x"}}},
        "Resources": {
            "Topic": {"Properties": {"Description": "us-west-2", "Zone": "us-east-1a"}},
            "Log": {"Properties": {"Arn": {"Fn::Sub": "arn:aws:logs:ap-southeast-2:${AWS::AccountId}:*"}}},
        },
    }
    found = policy.fixed_regions(template)
    assert sorted((f.where, f.values) for f in found) == [
        ("Mappings/RegionMap/eu-west-3", ("eu-west-3",)),
        ("Resources/Log/Properties/Arn/Fn::Sub", ("ap-southeast-2",)),
        ("Resources/Topic/Properties/Zone", ("us-east-1",)),
    ]


@pytest.mark.parametrize("value", [
    {"Fn::Sub": "arn:aws:logs:${AWS::Region}:${AWS::AccountId}:log-group:/aws/lambda/app"},
    "bus-east-1",          # parte de otra palabra
    "us-east",             # sin número
    "arn:aws:execute-api:*:*:*",
    {"Ref": "AWS::Region"},
])
def test_region_is_not_found_in_parameterised_values(value):
    template = {"Resources": {"R": {"Properties": {"Value": value}}}}
    assert policy.fixed_regions(template) == []


@given(digits=st.text(alphabet="0123456789", min_size=1, max_size=20),
       left=st.sampled_from([":", "-", " ", "/", "="]),
       right=st.sampled_from([":", "-", " ", "/", ","]))
@settings(max_examples=100, deadline=None)
def test_account_id_detection_is_exactly_twelve_digits(digits, left, right):
    """**Validates: Requirements 28.2**"""
    found = policy.find_account_ids(f"x{left}{digits}{right}y")
    assert found == ([digits] if len(digits) == 12 else [])


# ---------------------------------------------------------------------------
# Lista de IAM y Resource '*' (R28.3)
# ---------------------------------------------------------------------------

def test_iam_allowlist_file_is_versioned_and_justified():
    raw = policy.IAM_ALLOWLIST_PATH.read_bytes()
    assert not raw.startswith(BOM)
    assert json.loads(raw.decode("utf-8"))["version"] == 1

    allowlist = policy.load_iam_allowlist()
    for required in ("ec2:CreateNetworkInterface", "xray:PutTraceSegments", "cloudwatch:PutMetricData"):
        assert required in allowlist
    assert all(re.fullmatch(r"[a-z0-9-]+:[A-Za-z0-9]+", action) for action in allowlist), "sin comodines"
    assert all(len(why.split()) >= 8 for why in allowlist.values()), "cada acción explica su motivo"
    assert len({a.lower() for a in allowlist}) == len(allowlist), "sin duplicados"
    assert list(allowlist) == sorted(allowlist)
    # La acción que R28.3 pide corregir no puede estar aceptada.
    assert "rds-db:connect" not in allowlist


def test_iam_allowlist_loader_rejects_wildcards_and_missing_justification(tmp_path):
    def write(entry):
        path = tmp_path / "list.json"
        path.write_text(json.dumps({"actions": [entry]}), encoding="utf-8")
        return path

    with pytest.raises(ValueError, match="comodín"):
        policy.load_iam_allowlist(write({"action": "ec2:*", "justification": "motivo cualquiera"}))
    with pytest.raises(ValueError, match="justification"):
        policy.load_iam_allowlist(write({"action": "ec2:DescribeVpcs", "justification": "  "}))
    with pytest.raises(ValueError, match="action"):
        policy.load_iam_allowlist(write({"justification": "sin acción"}))


def test_wildcard_resource_with_listed_actions_is_accepted():
    template = _role_template(
        _statement(["ec2:CreateNetworkInterface", "ec2:DescribeNetworkInterfaces", "ec2:DeleteNetworkInterface"]),
        _statement("xray:PutTraceSegments"),
        _statement(["cloudwatch:PutMetricData"], resource=["*"]),
    )
    assert policy.wildcard_iam_resources(template) == []


def test_wildcard_resource_with_unlisted_action_is_reported_with_its_location():
    template = _role_template(_statement("secretsmanager:GetSecretValue", resource={"Ref": "Secret"}),
                              _statement(["rds-db:connect"]))
    found = policy.wildcard_iam_resources(template)
    assert [(f.where, f.values) for f in found] == [
        ("Resources/FunctionRole/Properties/Policies/0/PolicyDocument/Statement/1", ("rds-db:connect",))]
    assert "FunctionRole" in str(found[0]) and "rds-db:connect" in str(found[0])


def test_only_the_unlisted_actions_of_a_mixed_statement_are_reported():
    template = _role_template(_statement(["ec2:CreateNetworkInterface", "s3:GetObject"]))
    assert [f.values for f in policy.wildcard_iam_resources(template)] == [("s3:GetObject",)]


@pytest.mark.parametrize("statement", [
    _statement("*"),
    _statement("ec2:*"),
    _statement(["xray:PutTraceSegments", "xray:*"]),
    {"Effect": "Allow", "NotAction": "iam:*", "Resource": "*"},
    _statement([]),
    _statement("s3:GetObject", resource=["arn:aws:s3:::fixed", "*"]),
    _statement("s3:GetObject", resource={"Fn::If": ["Cond", "*", {"Fn::Sub": "${Bucket.Arn}/*"}]}),
])
def test_wildcard_resource_is_reported_for_wildcard_or_other_unlisted_actions(statement):
    assert len(policy.wildcard_iam_resources(_role_template(statement))) == 1


@pytest.mark.parametrize("statement", [
    _statement("s3:GetObject", resource={"Fn::Sub": "${UploadBucket.Arn}/uploads/*"}),
    _statement("s3:GetObject", resource={"Fn::GetAtt": ["Bucket", "Arn"]}),
    _statement("secretsmanager:GetSecretValue", resource={"Ref": "DBSecret"}),
    _statement("s3:GetObject", resource="arn:aws:execute-api:*:*:*"),   # comodín parcial, no es '*'
    _statement("s3:*", resource="*", effect="Deny"),                    # un Deny no concede permisos
    {"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "lambda.amazonaws.com"}},
])
def test_concrete_resources_and_deny_statements_are_not_reported(statement):
    assert policy.wildcard_iam_resources(_role_template(statement)) == []


def test_wildcard_resource_is_found_in_sam_function_policies_and_in_text_templates():
    text = (
        "Transform: AWS::Serverless-2016-10-31\n"
        "Resources:\n"
        "  Fn:\n"
        "    Type: AWS::Serverless::Function\n"
        "    Properties:\n"
        "      Policies:\n"
        "        - AWSXRayDaemonWriteAccess\n"
        "        - Statement:\n"
        "            - Effect: Allow\n"
        "              Action: dynamodb:Scan\n"
        "              Resource: '*'\n"
    )
    found = policy.wildcard_iam_resources(text)
    assert [(f.where, f.values) for f in found] == [
        ("Resources/Fn/Properties/Policies/1/Statement/0", ("dynamodb:Scan",))]


def test_a_custom_allowlist_replaces_the_versioned_one():
    template = _role_template(_statement("dynamodb:ListTables"))
    assert len(policy.wildcard_iam_resources(template)) == 1
    assert policy.wildcard_iam_resources(template, allowlist=["DynamoDB:listtables"]) == []
    assert len(policy.wildcard_iam_resources(_role_template(_statement("xray:PutTraceSegments")),
                                             allowlist={"dynamodb:ListTables": "motivo"})) == 1


_LISTED = sorted(policy.load_iam_allowlist())
_LOWER_LISTED = {name.lower() for name in _LISTED}


@given(listed=st.lists(st.sampled_from(_LISTED), min_size=1, max_size=4),
       extra=st.from_regex(r"[a-z]{2,8}:[A-Z][A-Za-z]{2,10}", fullmatch=True))
@settings(max_examples=60, deadline=None)
def test_wildcard_resource_is_accepted_exactly_when_every_action_is_listed(listed, extra):
    """**Validates: Requirements 28.3**"""
    assume(extra.lower() not in _LOWER_LISTED)
    allowlist = policy.load_iam_allowlist()
    only_listed = _role_template(_statement([name.lower() for name in listed]))
    assert policy.wildcard_iam_resources(only_listed, allowlist) == []

    with_extra = _role_template(_statement(listed + [extra]))
    assert [f.values for f in policy.wildcard_iam_resources(with_extra, allowlist)] == [(extra,)]


# Guía mínima con la forma de la que genera hoy el Skill 02 (bloque YAML con tres sentencias).
_GUIDE = """\
## IAM requerida

```yaml
Policies:
  - Statement:
      - Effect: Allow
        Action:
          - secretsmanager:GetSecretValue
        Resource: !ImportValue taller-DBSecretArn
      - Effect: Allow
        Action:
          - rds-db:connect
        Resource: '*'
      - Effect: Allow
        Action:
          - ec2:CreateNetworkInterface
          - ec2:DescribeNetworkInterfaces
          - ec2:DeleteNetworkInterface
        Resource: '*'
```
"""


def test_wildcard_resource_in_a_guide_code_block_is_reported_by_action():
    found = policy.wildcard_iam_resources_in_text(_GUIDE)
    assert [(f.where, f.values) for f in found] == [("bloque 1/Policies/0/Statement/1", ("rds-db:connect",))]


def test_guide_with_concrete_resources_is_clean():
    guide = (
        "Texto previo.\n\n"
        "```json\n"
        '{"Statement": [{"Effect": "Allow", "Action": "execute-api:Invoke",'
        ' "Resource": "arn:aws:execute-api:*:*:*"}]}\n'
        "```\n\n"
        "```yaml\n"
        "Statement:\n"
        "  - Effect: Allow\n"
        "    Action: s3:PutObject\n"
        "    Resource: !Sub '${UploadBucket.Arn}/uploads/*'\n"
        "```\n"
    )
    assert policy.wildcard_iam_resources_in_text(guide) == []


def test_wildcard_resource_outside_an_analyzable_block_is_always_reported_with_its_line():
    guide = (
        "Primera línea.\n"
        '  "Resource": "*"\n'
        "\n"
        "```yaml\n"
        "Effect: Allow\n"
        "---\n"                      # dos documentos: no se puede leer como una plantilla
        "Resource: '*'\n"
        "```\n"
    )
    found = policy.wildcard_iam_resources_in_text(guide)
    assert sorted(f.where for f in found) == ["línea 2", "línea 7"]
    assert all(f.values == () for f in found)


# ---------------------------------------------------------------------------
# Advertencia y nota (R28.4, R28.5)
# ---------------------------------------------------------------------------

def test_canonical_texts_carry_their_phrase_and_their_required_content():
    warning, note = policy.PROFESSIONAL_REVIEW_WARNING, policy.PROPRIETARY_DEPENDENCY_NOTE
    assert warning.startswith(policy.PROFESSIONAL_REVIEW_PHRASE)
    assert note.startswith(policy.PROPRIETARY_DEPENDENCY_PHRASE)
    assert policy.PROFESSIONAL_REVIEW_PHRASE == "ADVERTENCIA DE REVISIÓN PROFESIONAL"
    assert policy.PROPRIETARY_DEPENDENCY_PHRASE == "NOTA DE DEPENDENCIA DE SERVICIOS PROPIETARIOS"
    for topic in ("IAM", "CORS", "costos", "autenticación", "productivo", "profesional"):
        assert topic in warning, topic
    assert "servicios propietarios de AWS" in note and "rediseñar" in note
    # Una sola línea: se copian tal cual como comentario YAML, línea Markdown o valor JSON.
    assert "\n" not in warning and "\n" not in note
    # Cada texto se reconoce solo por su propia frase.
    assert policy.has_professional_review_warning(warning) and not policy.has_proprietary_dependency_note(warning)
    assert policy.has_proprietary_dependency_note(note) and not policy.has_professional_review_warning(note)


def test_warning_and_note_are_recognised_inside_comments_and_markdown():
    yaml_text = f"# {policy.PROFESSIONAL_REVIEW_WARNING}\nTransform: {policy.SAM_TRANSFORM}\n"
    guide = f"# Guía\n\n> **{policy.PROFESSIONAL_REVIEW_PHRASE}**\n\n> {policy.PROPRIETARY_DEPENDENCY_NOTE}\n"
    assert policy.has_professional_review_warning(yaml_text)
    assert policy.has_professional_review_warning(guide) and policy.has_proprietary_dependency_note(guide)


@pytest.mark.parametrize("text", [
    "",
    "Transform: AWS::Serverless-2016-10-31\n",
    "Advertencia de revisión profesional",           # otra grafía: no es la frase estable
    "ADVERTENCIA DE REVISION PROFESIONAL",           # sin tilde
    "ADVERTENCIA DE REVISIÓN\n# PROFESIONAL",        # partida en dos líneas
])
def test_warning_is_not_recognised_without_its_exact_phrase(text):
    assert not policy.has_professional_review_warning(text)


def test_note_is_not_recognised_without_its_exact_phrase():
    assert not policy.has_proprietary_dependency_note("")
    assert not policy.has_proprietary_dependency_note("Esta guía usa servicios propietarios de AWS.")
    assert not policy.has_proprietary_dependency_note(policy.PROFESSIONAL_REVIEW_WARNING)


def test_phrase_with_decomposed_accent_is_recognised():
    decomposed = unicodedata.normalize("NFD", policy.PROFESSIONAL_REVIEW_PHRASE)
    assert decomposed != policy.PROFESSIONAL_REVIEW_PHRASE
    assert policy.has_professional_review_warning(decomposed)


def test_json_report_carries_the_warning_in_the_warning_field():
    ok = json.dumps({policy.WARNING_FIELD: policy.PROFESSIONAL_REVIEW_WARNING, "total": 1})
    assert policy.WARNING_FIELD == "_warning"
    assert policy.json_warning(ok) == policy.PROFESSIONAL_REVIEW_WARNING
    assert policy.json_warning(json.dumps({"_warning": ["a", "b"]})) == "a\nb"

    for content in (
        json.dumps({"description": policy.PROFESSIONAL_REVIEW_WARNING}),  # frase en otro campo
        json.dumps({"_warning": 3}),
        json.dumps([policy.PROFESSIONAL_REVIEW_WARNING]),                  # no es un objeto
        "{ no es json",
        "",
    ):
        assert policy.json_warning(content) == ""


def test_files_are_judged_by_kind_markdown_and_yaml_by_text_json_by_its_field(tmp_path):
    texts = {
        "template.yaml": f"# {policy.PROFESSIONAL_REVIEW_WARNING}\nResources: {{}}\n",
        "guide.md": f"{policy.PROFESSIONAL_REVIEW_WARNING}\n\n{policy.PROPRIETARY_DEPENDENCY_NOTE}\n",
        "report.json": json.dumps({"_warning": f"{policy.PROFESSIONAL_REVIEW_WARNING} {policy.PROPRIETARY_DEPENDENCY_NOTE}"}),
    }
    bare = {
        "template.yaml": "Resources: {}\n",
        "guide.md": "# Guía\n",
        "report.json": json.dumps({"summary": policy.PROFESSIONAL_REVIEW_WARNING}),  # frase fuera de _warning
    }
    for name, content in texts.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
        assert policy.file_has_professional_review_warning(tmp_path / name), name
    assert policy.file_has_proprietary_dependency_note(tmp_path / "guide.md")
    assert policy.file_has_proprietary_dependency_note(tmp_path / "report.json")
    assert not policy.file_has_proprietary_dependency_note(tmp_path / "template.yaml")

    for name, content in bare.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
        assert not policy.file_has_professional_review_warning(tmp_path / name), name


def test_a_json_report_saved_with_bom_is_still_read(tmp_path):
    report = tmp_path / "report.json"
    report.write_bytes(BOM + json.dumps({"_warning": policy.PROFESSIONAL_REVIEW_WARNING}).encode("utf-8"))
    assert policy.file_has_professional_review_warning(report)


@pytest.mark.parametrize("path", [
    "operations/env.json",
    "operations/events/get_clientes.json",
    "serverless-output/operations/events/post_ordenes.json",
    "C:\\tmp\\serverless-output\\operations\\env.json",
])
def test_pure_data_files_are_exempt_and_do_not_require_the_warning(path):
    assert policy.is_exempt_data_file(path)
    assert not policy.requires_professional_review_warning(path)


@pytest.mark.parametrize("path", [
    "persistence/template-vpc.yaml",
    "strangler/phases/template-api-phase-1.yaml",
    "uploads/MIGRATION_GUIDE.md",
    "persistence/DEPLOYMENT_GUIDE.md",
    "strangler/routing-rules.json",
    "validation/validation-report.json",
    "persistence/sql-portability-report.json",
    "operations/events/nested/otro.json",      # la lista nombra solo los eventos directos
    "strangler/events/otro.json",              # y solo los de `operations/`
    "operations/LOCAL_DEV.md",
])
def test_templates_guides_and_reports_require_the_warning(path):
    assert not policy.is_exempt_data_file(path)
    assert policy.requires_professional_review_warning(path)


@pytest.mark.parametrize("path", [
    "strangler/authorizer/lambda_function.py",
    "strangler/authorizer/requirements.txt",
    "persistence/alembic.ini",
    "operations/seed_dev_data.py",
])
def test_code_and_plain_configuration_files_do_not_require_the_warning(path):
    assert not policy.requires_professional_review_warning(path)
