"""
Plantillas CloudFormation/SAM del Skill 04, validadas con cfn-lint, en sus propiedades de
seguridad y entre sí.
"""
import ast

import pytest

from _test_support import cfn
from s04_support import BUCKET, DEFAULT_ORIGINS, run_generator

pytest.importorskip("cfnlint")


@pytest.fixture(scope="module")
def s3_template(generated):
    return cfn.load_template(generated / "template-s3.yaml")


@pytest.fixture(scope="module")
def lambda_template(generated):
    return cfn.load_template(generated / "template-presigned-lambda.yaml")


def bucket_props(template):
    return next(iter(cfn.resources_of_type(template, "AWS::S3::Bucket").values()))["Properties"]


def cors_origins(template):
    return bucket_props(template)["CorsConfiguration"]["CorsRules"][0]["AllowedOrigins"]


# ---------------------------------------------------------------------------
# Validez (cfn-lint)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["template-s3.yaml", "template-presigned-lambda.yaml"])
def test_template_has_no_cfn_lint_errors(generated, name):
    assert cfn.lint_errors(generated / name) == []


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

def test_default_origins_are_all_listed(s3_template):
    assert cors_origins(s3_template) == DEFAULT_ORIGINS


@pytest.mark.parametrize("argument,expected", [
    ("https://app.com", ["https://app.com"]),
    ("https://a.com,https://b.com,https://c.com", ["https://a.com", "https://b.com", "https://c.com"]),
    ("https://a.com, https://b.com ", ["https://a.com", "https://b.com"]),
    ("https://a.com,,https://b.com,", ["https://a.com", "https://b.com"]),
])
def test_custom_origins_produce_valid_yaml_and_exact_list(tmp_path, manifest_path, argument, expected):
    out = tmp_path / "custom"
    proc = run_generator(manifest_path, out, "--allowed-origins", argument)
    assert proc.returncode == 0, proc.stdout[-600:]
    assert cfn.lint_errors(out / "template-s3.yaml") == []
    assert cors_origins(cfn.load_template(out / "template-s3.yaml")) == expected


def test_cors_allows_only_the_methods_a_browser_needs_for_a_post_upload(s3_template):
    rule = bucket_props(s3_template)["CorsConfiguration"]["CorsRules"][0]
    assert rule["AllowedMethods"] == ["POST"]


# ---------------------------------------------------------------------------
# Seguridad del bucket
# ---------------------------------------------------------------------------

def test_bucket_blocks_all_public_access(s3_template):
    block = bucket_props(s3_template)["PublicAccessBlockConfiguration"]
    assert block == {"BlockPublicAcls": True, "BlockPublicPolicy": True,
                     "IgnorePublicAcls": True, "RestrictPublicBuckets": True}


def test_bucket_is_encrypted_and_versioned(s3_template):
    props = bucket_props(s3_template)
    rule = props["BucketEncryptionConfiguration"] if "BucketEncryptionConfiguration" in props else props["BucketEncryption"]
    algorithm = rule["ServerSideEncryptionConfiguration"][0]["ServerSideEncryptionByDefault"]["SSEAlgorithm"]
    assert algorithm == "AES256"
    assert props["VersioningConfiguration"]["Status"] == "Enabled"


def test_bucket_policy_denies_insecure_transport(s3_template):
    policy = next(iter(cfn.resources_of_type(s3_template, "AWS::S3::BucketPolicy").values()))
    statement = policy["Properties"]["PolicyDocument"]["Statement"][0]
    assert statement["Effect"] == "Deny"
    assert statement["Condition"] == {"Bool": {"aws:SecureTransport": False}}


def test_lifecycle_cleans_up_old_versions_and_incomplete_uploads(s3_template):
    rules = {r["Id"]: r for r in bucket_props(s3_template)["LifecycleConfiguration"]["Rules"]}
    assert rules["DeleteOldVersionsAfter90Days"]["NoncurrentVersionExpirationInDays"] == 90
    assert rules["AbortIncompleteMultipartUpload"]["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] == 7


def test_bucket_name_uses_the_requested_prefix_and_environment(s3_template):
    assert bucket_props(s3_template)["BucketName"] == {"Fn::Sub": f"{BUCKET}-${{Environment}}"}


# ---------------------------------------------------------------------------
# Lambda: mínimo privilegio y configuración
# ---------------------------------------------------------------------------

def _function(template):
    return next(iter(cfn.resources_of_type(template, "AWS::Serverless::Function").values()))["Properties"]


def test_lambda_may_only_put_objects(lambda_template):
    """Una URL firmada de subida sólo necesita s3:PutObject; GetObject ampliaría el alcance sin necesidad."""
    statements = [s for p in _function(lambda_template)["Policies"] for s in p["Statement"]]
    actions = {a for s in statements for a in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]])}
    assert actions == {"s3:PutObject"}


def test_lambda_environment_follows_the_cli_arguments(tmp_path, manifest_path):
    out = tmp_path / "args"
    proc = run_generator(manifest_path, out, "--max-file-size", "5", "--allowed-extensions", "pdf,png")
    assert proc.returncode == 0
    env = cfn.load_template(out / "template-presigned-lambda.yaml")["Globals"]["Function"]["Environment"]["Variables"]
    assert env["MAX_FILE_SIZE_MB"] == "5"
    assert env["ALLOWED_EXTENSIONS"] == "pdf,png"


def test_allowed_extensions_are_normalized(tmp_path, manifest_path):
    out = tmp_path / "ext"
    proc = run_generator(manifest_path, out, "--allowed-extensions", " PDF, .png ,,JPG")
    assert proc.returncode == 0
    env = cfn.load_template(out / "template-presigned-lambda.yaml")["Globals"]["Function"]["Environment"]["Variables"]
    assert env["ALLOWED_EXTENSIONS"] == "pdf,png,jpg"


def test_lambda_requires_every_variable_the_code_reads(generated, lambda_template):
    tree = ast.parse((generated / "presigned-function" / "lambda_function.py").read_text(encoding="utf-8"))
    required = {
        node.slice.value for node in ast.walk(tree)
        if isinstance(node, ast.Subscript)
        and isinstance(node.value, ast.Attribute) and node.value.attr == "environ"
        and isinstance(node.slice, ast.Constant)
    }
    provided = set(cfn.load_template(generated / "template-presigned-lambda.yaml")
                   ["Globals"]["Function"]["Environment"]["Variables"])
    assert required and required <= provided


# ---------------------------------------------------------------------------
# Coherencia entre las dos plantillas y la guía
# ---------------------------------------------------------------------------

def test_lambda_template_imports_exactly_what_the_s3_template_exports(s3_template, lambda_template):
    stack_name = lambda_template["Parameters"]["BucketStackName"]["Default"]
    exported = set(cfn.exports(s3_template, {"AWS::StackName": stack_name}))
    imported = set(cfn.imports(lambda_template))
    assert imported and imported <= exported


def test_guide_deploys_the_s3_stack_under_the_name_the_lambda_template_expects(generated, lambda_template):
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    expected = lambda_template["Parameters"]["BucketStackName"]["Default"]
    assert f"--stack-name {expected}" in guide
    assert f"BucketStackName={expected}" in guide


def test_api_path_matches_the_documented_route(generated, lambda_template):
    api_events = [e for e in _function(lambda_template)["Events"].values() if e["Type"] == "Api"]
    assert [(e["Properties"]["Method"], e["Properties"]["Path"]) for e in api_events] == [("GET", "/upload-url")]


# ---------------------------------------------------------------------------
# Defecto conocido fuera del alcance de esta corrección
# ---------------------------------------------------------------------------

@pytest.mark.xfail(strict=True, reason=(
    "El endpoint /upload-url se publica sin autorizador (AWS::Serverless::Api sin Auth) y con CORS "
    "'*': cualquiera puede pedir URLs firmadas y subir hasta el tamaño máximo al bucket. En el "
    "monolito, el endpoint de adjuntos exigía JWT. Hay que conectar el authorizer del Skill 03."))
def test_presign_endpoint_requires_authorization(lambda_template):
    api = next(iter(cfn.resources_of_type(lambda_template, "AWS::Serverless::Api").values()))["Properties"]
    assert "Auth" in api
