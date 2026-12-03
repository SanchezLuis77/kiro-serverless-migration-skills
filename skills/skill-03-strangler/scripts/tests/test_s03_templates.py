"""
Plantillas CloudFormation/SAM del Skill 03, validadas con cfn-lint y entre sí.

Una plantilla "válida" aquí significa que cfn-lint no reporta errores, no que contenga
una palabra clave.
"""
import ast

import pytest

from _test_support import cfn
from s03_support import run_generator

cfn_lint = pytest.importorskip("cfnlint")


@pytest.fixture(scope="module")
def api_template(generated):
    return cfn.load_template(generated / "template-api-gateway.yaml")


@pytest.fixture(scope="module")
def authorizer_template(generated):
    return cfn.load_template(generated / "template-authorizer.yaml")


# ---------------------------------------------------------------------------
# Validez (cfn-lint)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["template-authorizer.yaml", "template-api-gateway.yaml"])
def test_template_has_no_cfn_lint_errors(generated, name):
    assert cfn.lint_errors(generated / name) == []


def test_custom_stage_and_monolith_url_keep_the_template_valid(tmp_path, manifest_path):
    out = tmp_path / "custom"
    proc = run_generator(manifest_path, out, "--api-stage", "dev", "--monolith-url", "http://10.0.5.12:5000")
    assert proc.returncode == 0, proc.stdout[-600:]
    assert cfn.lint_errors(out / "template-api-gateway.yaml") == []
    api = cfn.load_template(out / "template-api-gateway.yaml")
    assert api["Parameters"]["ApiStageName"]["Default"] == "dev"
    assert api["Parameters"]["MonolithURL"]["Default"] == "http://10.0.5.12:5000"


# ---------------------------------------------------------------------------
# Coherencia entre plantillas
# ---------------------------------------------------------------------------

def test_every_import_is_exported_by_some_template(api_template, authorizer_template, vpc_template_text):
    """El API Gateway sólo puede importar lo que exportan el authorizer (Skill 03) o la VPC (Skill 02)."""
    available = set(cfn.exports(authorizer_template)) | set(cfn.exports(cfn.load_template_text(vpc_template_text)))
    missing = [name for name in cfn.imports(api_template) if name not in available]
    assert missing == []


def test_api_gateway_reaches_the_authorizer_through_an_export(api_template, authorizer_template):
    """El authorizer vive en otra plantilla: el API debe importar su ARN, no referenciarlo directamente."""
    assert "taller-AuthorizerFunctionArn" in cfn.imports(api_template)
    assert "taller-AuthorizerFunctionArn" in cfn.exports(authorizer_template)


def test_authorizer_template_is_the_one_that_owns_the_blacklist_table(authorizer_template):
    tables = cfn.resources_of_type(authorizer_template, "AWS::DynamoDB::Table")
    assert len(tables) == 1
    props = next(iter(tables.values()))["Properties"]
    assert props["BillingMode"] == "PAY_PER_REQUEST"
    assert props["KeySchema"] == [{"AttributeName": "token_jti", "KeyType": "HASH"}]
    assert props["TimeToLiveSpecification"] == {"AttributeName": "expires_at", "Enabled": True}


def test_lambda_environment_provides_every_variable_the_code_reads(generated, authorizer_template):
    """Toda os.environ['X'] del código debe estar definida en la plantilla."""
    tree = ast.parse((generated / "authorizer" / "lambda_function.py").read_text(encoding="utf-8"))
    required = {
        node.slice.value for node in ast.walk(tree)
        if isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Attribute) and node.value.attr == "environ"
        and isinstance(node.slice, ast.Constant)
    }
    function = next(iter(cfn.resources_of_type(authorizer_template, "AWS::Serverless::Function").values()))
    provided = set(function["Properties"]["Environment"]["Variables"])
    assert required and required <= provided, f"faltan {required - provided}"


def test_lambda_handler_declared_in_template_exists_in_the_code(generated, authorizer_template):
    function = next(iter(cfn.resources_of_type(authorizer_template, "AWS::Serverless::Function").values()))
    module, _, handler = function["Properties"]["Handler"].partition(".")
    code_dir = generated / function["Properties"]["CodeUri"].strip("./")
    tree = ast.parse((code_dir / f"{module}.py").read_text(encoding="utf-8"))
    assert handler in {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}


def test_authorizer_only_needs_read_access_to_the_blacklist(authorizer_template):
    function = next(iter(cfn.resources_of_type(authorizer_template, "AWS::Serverless::Function").values()))
    policies = function["Properties"]["Policies"]
    assert [list(p)[0] for p in policies] == ["DynamoDBReadPolicy"]


def test_third_party_imports_are_declared_in_requirements(generated):
    """boto3 lo provee el runtime de Lambda; cualquier otra dependencia debe estar en requirements.txt."""
    tree = ast.parse((generated / "authorizer" / "lambda_function.py").read_text(encoding="utf-8"))
    imported = {
        (n.names[0].name if isinstance(n, ast.Import) else n.module).split(".")[0]
        for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
    }
    stdlib = set(__import__("sys").stdlib_module_names)
    runtime = {"boto3", "botocore"}
    third_party = imported - stdlib - runtime
    requirements = (generated / "authorizer" / "requirements.txt").read_text(encoding="utf-8").lower()
    package_for = {"jwt": "pyjwt"}
    assert all(package_for.get(m, m) in requirements for m in third_party), (third_party, requirements)


# ---------------------------------------------------------------------------
# Defectos conocidos que quedan fuera del alcance de esta corrección
# ---------------------------------------------------------------------------

@pytest.mark.xfail(strict=True, reason=(
    "Fase 0 enruta TODO por un único método {proxy+} con AuthorizationType CUSTOM: el login "
    "(/api/auth/login) también exige token, así que no puede ser público. Requiere generar "
    "recursos sin autorizador para los endpoints con auth_required=false del manifiesto."))
def test_public_endpoints_are_not_behind_the_authorizer(api_template, manifest):
    has_public = any(not ep["auth_required"] for m in manifest["modules"] for ep in m["endpoints"])
    methods = cfn.resources_of_type(api_template, "AWS::ApiGateway::Method")
    unauthenticated = [n for n, m in methods.items() if m["Properties"].get("AuthorizationType") == "NONE"]
    assert has_public and unauthenticated
