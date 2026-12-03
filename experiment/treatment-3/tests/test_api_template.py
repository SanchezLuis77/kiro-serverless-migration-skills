"""
Pruebas de deploy/template-api-complete.yaml (generada por build_api_template.py).

cfn-lint solo dice que la plantilla es sintácticamente correcta; la versión de noviembre también lo
era y aun así tenía el authorizer sin conectar y las Lambdas sin las variables que sus handlers leen.
Aquí se comprueba el COMPORTAMIENTO de enrutamiento y seguridad contra el manifiesto.
"""
import json
import re
import sys
from pathlib import Path

import pytest

from _test_support import cfn

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import build_api_template as bat  # noqa: E402

TEMPLATE = HERE / "deploy" / "template-api-complete.yaml"
AUTHORIZER_TEMPLATE = HERE / "deploy" / "template-authorizer-cf.yaml"

pytest.importorskip("cfnlint")


@pytest.fixture(scope="module")
def manifest():
    return json.loads((HERE / "migration-manifest.json").read_text(encoding="utf-8-sig"))


@pytest.fixture(scope="module")
def template():
    return cfn.load_template(TEMPLATE)


@pytest.fixture(scope="module")
def routes(template):
    """Resuelve el árbol de recursos de API Gateway: {ruta: {método: (autorización, función)}}."""
    resources = cfn.resources_of_type(template, "AWS::ApiGateway::Resource")
    methods = cfn.resources_of_type(template, "AWS::ApiGateway::Method")

    def path_of(logical_id):
        spec = resources[logical_id]["Properties"]
        parent = spec["ParentId"]
        part = spec["PathPart"]
        if isinstance(parent, dict) and "Ref" in parent:
            return path_of(parent["Ref"]) + "/" + part
        return "/" + part   # cuelga de la raíz del API

    table = {}
    for method in methods.values():
        props = method["Properties"]
        rid = props["ResourceId"]["Ref"]
        uri = json.dumps(props["Integration"]["Uri"])
        function = re.search(r"\$\{(\w+Function)\.Arn\}", uri).group(1)
        table.setdefault(path_of(rid), {})[props["HttpMethod"]] = (props["AuthorizationType"], function)
    return table


# ---------------------------------------------------------------------------
# Validez y coherencia entre plantillas
# ---------------------------------------------------------------------------

def test_template_has_no_cfn_lint_findings():
    assert cfn.lint_errors(TEMPLATE) == []
    assert [f for f in cfn.lint_findings(TEMPLATE) if f.get("Level") == "Warning"] == []


def test_authorizer_template_has_no_cfn_lint_findings():
    assert cfn.lint_errors(AUTHORIZER_TEMPLATE) == []


def test_committed_template_is_what_the_generator_produces(manifest):
    current = TARGET_TEXT = TEMPLATE.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert current == bat.render(manifest), "ejecuta experiment/treatment-3/build_api_template.py"


def test_every_import_is_exported_by_the_authorizer_stack(template):
    exported = set(cfn.exports(cfn.load_template(AUTHORIZER_TEMPLATE)))
    assert set(cfn.imports(template)) <= exported


# ---------------------------------------------------------------------------
# Secretos
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [TEMPLATE, AUTHORIZER_TEMPLATE])
def test_jwt_secret_has_no_default_value(path):
    template = cfn.load_template(path)
    parameter = template["Parameters"]["JWTSecretKey"]
    assert "Default" not in parameter
    assert parameter["NoEcho"] is True
    assert parameter["MinLength"] >= 32


def test_no_known_placeholder_secret_remains_in_deploy_files():
    for path in HERE.joinpath("deploy").glob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        assert "change-in-production" not in text and "kiro-migration-secret" not in text, path.name


# ---------------------------------------------------------------------------
# Seguridad de rutas
# ---------------------------------------------------------------------------

def test_exactly_the_manifest_public_endpoints_skip_the_authorizer(routes, manifest):
    public_paths = {(ep["method"], ep["path"].rstrip("/")) for m in manifest["modules"]
                    for ep in m["endpoints"] if not ep["auth_required"]}
    unauthenticated = {(method, re.sub(r"\{[^}]+\}", "{}", path)) for path, verbs in routes.items()
                       for method, (auth, _) in verbs.items() if auth == "NONE"}
    expected = {(m, re.sub(r"\{[^}]+\}", "{}", p)) for m, p in public_paths}
    assert unauthenticated == expected


def test_every_module_proxy_is_behind_the_authorizer(routes):
    for module in bat.MODULES:
        auth, _ = routes[f"/api/{module}/{{proxy+}}"]["ANY"]
        assert auth == "CUSTOM", module


def test_nothing_is_left_with_a_method_without_an_authorization_decision(routes):
    kinds = {auth for verbs in routes.values() for auth, _ in verbs.values()}
    assert kinds <= {"NONE", "CUSTOM"}


def test_protected_methods_reference_the_authorizer(template):
    authorizer_ids = set(cfn.resources_of_type(template, "AWS::ApiGateway::Authorizer"))
    assert len(authorizer_ids) == 1
    for name, method in cfn.resources_of_type(template, "AWS::ApiGateway::Method").items():
        props = method["Properties"]
        if props["AuthorizationType"] == "CUSTOM":
            assert props["AuthorizerId"]["Ref"] in authorizer_ids, name
        else:
            assert "AuthorizerId" not in props, name


def test_public_servicios_routes_dispatch_to_the_servicios_function(routes):
    for path, verbs in routes.items():
        if path.startswith("/api/servicios") and "{proxy+}" not in path:
            assert {fn for _, fn in verbs.values()} == {"ServiciosFunction"}


def test_authorizer_cache_is_off_by_default(template):
    """El authorizer del Skill 03 devuelve una política de una sola ruta: con caché fallaría en otras rutas."""
    assert template["Parameters"]["AuthorizerResultTtl"]["Default"] == 0


def test_the_api_uses_the_authorizer_function_exported_by_the_authorizer_stack(template):
    """El ARN del authorizer debe venir del stack del Skill 03, no de un valor fijo."""
    assert "taller-AuthorizerFunctionArn" in cfn.imports(template)
    assert "AuthorizerFunctionArn" in json.dumps(template["Resources"]["JwtAuthorizer"])
    assert "arn:aws:lambda" not in json.dumps(template["Resources"]["JwtAuthorizer"])


def test_the_authorizer_may_only_be_invoked_by_this_api(template):
    permission = template["Resources"]["AuthorizerInvokePermission"]["Properties"]
    assert permission["Principal"] == "apigateway.amazonaws.com"
    source = json.dumps(permission["SourceArn"])
    assert "RestApi" in source and "JwtAuthorizer" in source


# ---------------------------------------------------------------------------
# Lambdas: configuración que los handlers necesitan
# ---------------------------------------------------------------------------

def _function_env(template, name):
    return template["Resources"][name]["Properties"]["Environment"]["Variables"]


def test_every_function_receives_the_variables_its_code_reads(template):
    """Las variables que leen los handlers y el código compartido (os.environ.get / os.environ[...])."""
    baseline = HERE / "monolith" / "serverless_taller"
    required = set()
    for path in list(baseline.glob("functions/*/handler.py")) + list(baseline.glob("shared/auth_utils.py")):
        required |= set(re.findall(r"os\.environ\.get\('([A-Z_]+)'", path.read_text(encoding="utf-8")))
    # Se excluyen las que solo existen con RDS/Redis/SES (no se despliegan en esta demo) y las de AWS.
    not_deployed = {"DATABASE_URL", "REDIS_URL", "SES_SENDER_EMAIL", "AWS_REGION", "SQL_ECHO", "JWT_EXPIRES_HOURS"}
    for function in (f"{bat.pascal(m)}Function" for m in bat.MODULES):
        env = _function_env(template, function)
        missing = (required - not_deployed) - set(env)
        assert not missing, f"{function} no define {sorted(missing)}"


def test_token_table_name_matches_the_table_the_authorizer_stack_creates(template):
    env = _function_env(template, "AuthFunction")
    assert env["TOKENS_TABLE"] == {"Fn::ImportValue": {"Fn::Sub": "${EnvironmentName}-TokenBlacklistTableName"}}
    assert "TokenBlacklistTableName" in "".join(cfn.exports(cfn.load_template(AUTHORIZER_TEMPLATE)))


def test_functions_do_not_declare_unused_vpc_or_wildcard_dynamodb(template):
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "dynamodb:*" not in text
    assert "VPCId" not in text and "PrivateSubnet" not in text and "LambdaSecurityGroup" not in text


def test_role_is_limited_to_the_blacklist_table(template):
    role = template["Resources"]["LambdaExecutionRole"]["Properties"]["Policies"][0]["PolicyDocument"]
    statement = role["Statement"][0]
    assert sorted(statement["Action"]) == ["dynamodb:GetItem", "dynamodb:PutItem"]
    assert statement["Resource"] != "*"


def test_deployment_waits_for_every_method(template):
    depends = set(template["Resources"]["ApiDeployment"]["DependsOn"])
    methods = set(cfn.resources_of_type(template, "AWS::ApiGateway::Method"))
    assert methods == depends
