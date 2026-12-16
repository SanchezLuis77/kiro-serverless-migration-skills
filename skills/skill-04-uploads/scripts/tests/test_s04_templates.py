"""
Plantillas CloudFormation/SAM del Skill 04, validadas con cfn-lint, en sus propiedades de
seguridad y entre sí.

Las secciones del final cubren R14 y R28.1: los orígenes CORS como parámetros, el authorizer de
`/upload-url`, el trazado X-Ray, el permiso `s3:PutObject` limitado al prefijo `uploads/`, la
transformación SAM, `sam validate --lint`, la advertencia con un origen `*` y el nombre de
bucket por defecto determinista.
"""
import ast
import base64
import fnmatch
import json
import re
import shutil
import subprocess

import pytest

from _test_support import cfn, policy
from _test_support.markdown_text import fold
from _test_support.skill_registry import child_env
from s04_support import BUCKET, DEFAULT_ORIGINS, run_generator, run_generator_default_bucket

pytest.importorskip("cfnlint")

SAM = shutil.which("sam")
SAM_MISSING_REASON = (
    "SAM CLI no está en el PATH: se omite solo `sam validate --lint` (R28.1 lo exige WHERE SAM_CLI está "
    "instalado). El Transform y cfn-lint sí se comprueban."
)
TEMPLATE_NAMES = ["template-s3.yaml", "template-presigned-lambda.yaml"]


@pytest.fixture(scope="module")
def s3_template(generated):
    return cfn.load_template(generated / "template-s3.yaml")


@pytest.fixture(scope="module")
def lambda_template(generated):
    return cfn.load_template(generated / "template-presigned-lambda.yaml")


def bucket_props(template):
    return next(iter(cfn.resources_of_type(template, "AWS::S3::Bucket").values()))["Properties"]


def origin_list(value):
    """Lista de orígenes de un valor `CommaDelimitedList` (texto con comas, o ya una lista)."""
    items = value if isinstance(value, list) else str(value).split(",")
    return [item.strip() for item in items if item.strip()]


def cors_origins(template):
    """
    Orígenes efectivos de la regla CORS del bucket. Si la regla es `!Ref AllowedOrigins` se
    resuelve el parámetro con su valor por defecto (la lista que pasó `--allowed-origins`).
    """
    allowed = bucket_props(template)["CorsConfiguration"]["CorsRules"][0]["AllowedOrigins"]
    if allowed == {"Ref": "AllowedOrigins"}:
        return origin_list(template["Parameters"]["AllowedOrigins"]["Default"])
    return allowed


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
# R14.2, R14.8: `/upload-url` exige el authorizer del Skill 03
#
# Antes era un defecto conocido con marca estricta («Hay que conectar el authorizer del Skill 03»).
# Ahora es una prueba normal, sin marca: la plantilla debe asociar un authorizer al método, de modo
# que una petición sin token no invoque la Lambda_Presigned_Generada. El ARN llega por el parámetro
# `AuthorizerFunctionArn` (sin valor por defecto), así que el Skill 04 no importa nada del Skill 03
# (R25.2).
# ---------------------------------------------------------------------------

def _api(template):
    return next(iter(cfn.resources_of_type(template, "AWS::Serverless::Api").values()))["Properties"]


def _default_authorizer(template):
    auth = _api(template).get("Auth") or {}
    name = auth.get("DefaultAuthorizer")
    return name, (auth.get("Authorizers") or {}).get(name)


def test_presign_endpoint_requires_authorization(lambda_template):
    """El API declara `Auth` con un authorizer por defecto y la ruta `/upload-url` no lo desactiva."""
    api = _api(lambda_template)
    assert "Auth" in api, f"PresignedApi no declara Auth (solo {sorted(api)})"
    name, authorizer = _default_authorizer(lambda_template)
    assert name and authorizer, f"Auth.DefaultAuthorizer no nombra un authorizer de Auth.Authorizers: {api['Auth']}"
    routes = [e["Properties"] for e in _function(lambda_template)["Events"].values()
              if e["Type"] == "Api" and e["Properties"]["Path"] == "/upload-url"]
    assert routes, "ningún evento Api publica /upload-url"
    for route in routes:
        assert (route.get("Auth") or {}).get("Authorizer", name) not in ("NONE", None), route


def test_authorizer_arn_is_a_parameter_without_a_default_and_feeds_the_authorizer(lambda_template):
    """El ARN llega por `AuthorizerFunctionArn`, sin valor por defecto (R25.2: sin acoplar al Skill 03)."""
    parameter = lambda_template["Parameters"].get("AuthorizerFunctionArn")
    assert parameter is not None, f"parámetros declarados: {sorted(lambda_template['Parameters'])}"
    assert "Default" not in parameter
    _, authorizer = _default_authorizer(lambda_template)
    assert authorizer and authorizer.get("FunctionArn") == {"Ref": "AuthorizerFunctionArn"}, authorizer
    # El tipo del authorizer lo define el diseño y no se fija aquí. Si fuese REQUEST, sin fuente de
    # identidad API Gateway invocaría al authorizer aunque no haya token (R14.2); con TOKEN (el valor
    # por defecto de SAM) la cabecera de identidad ya es obligatoria.
    if authorizer.get("FunctionPayloadType", "TOKEN") == "REQUEST":
        assert authorizer.get("Identity"), authorizer


def test_authorizer_is_not_applied_to_the_cors_preflight(lambda_template):
    """Un navegador no envía `Authorization` en la petición OPTIONS previa: no puede pasar por el authorizer."""
    auth = _api(lambda_template).get("Auth") or {}
    assert auth.get("AddDefaultAuthorizerToCorsPreflight") is False, auth


# ---------------------------------------------------------------------------
# R14.6: trazado X-Ray
#
# El API no lleva registro de ejecución ni de acceso: la cuenta no tiene `cloudwatchRoleArn` y el
# Skill no crea `AWS::ApiGateway::Account` (decisión de la iteración). El trazado sí es obligatorio.
# ---------------------------------------------------------------------------

def _global(template, section, key):
    return ((template.get("Globals") or {}).get(section) or {}).get(key)


def test_function_has_active_tracing(lambda_template):
    tracing = _function(lambda_template).get("Tracing", _global(lambda_template, "Function", "Tracing"))
    assert tracing == "Active", f"Tracing={tracing!r}"


def test_api_stage_has_tracing_enabled(lambda_template):
    enabled = _api(lambda_template).get("TracingEnabled", _global(lambda_template, "Api", "TracingEnabled"))
    assert enabled is True, f"TracingEnabled={enabled!r}"


def test_api_stage_has_no_execution_or_access_logging_and_no_account_resource(generated):
    for name in TEMPLATE_NAMES:
        template = cfn.load_template(generated / name)
        assert cfn.resources_of_type(template, "AWS::ApiGateway::Account") == {}, name
    api = _api(cfn.load_template(generated / "template-presigned-lambda.yaml"))
    assert "AccessLogSetting" not in api
    assert not [s for s in api.get("MethodSettings") or [] if s.get("LoggingLevel") not in (None, "OFF")]


# ---------------------------------------------------------------------------
# R14.1, R14.3, R28.2: los orígenes son parámetros de las plantillas, no listas literales
#
# El valor por defecto de `--allowed-origins` es `https://localhost:3000,https://example.com`
# (localhost y un dominio reservado), nunca `tu-app.com`. El CORS del bucket sale del parámetro
# `AllowedOrigins` (CommaDelimitedList) y el origen de la función (la cabecera del handler y el CORS
# del API) sale del parámetro `AllowedOrigin`, ambos con la lista de `--allowed-origins` como valor
# por defecto. El ayudante `cors_origins` resuelve el parámetro antes de comparar con
# `DEFAULT_ORIGINS`, de modo que las pruebas de lista efectiva de arriba se conservan.
# ---------------------------------------------------------------------------

def _mentions(node, parameter):
    """True si el nodo contiene `!Ref <parámetro>` o `${<parámetro>}` dentro de un `Fn::Sub`."""
    if isinstance(node, dict):
        if node.get("Ref") == parameter:
            return True
        sub = node.get("Fn::Sub")
        if sub is not None and "${" + parameter + "}" in (sub if isinstance(sub, str) else sub[0]):
            return True
        return any(_mentions(value, parameter) for value in node.values())
    if isinstance(node, list):
        return any(_mentions(value, parameter) for value in node)
    return False


def _environment_variables(template):
    """Variables de entorno efectivas de la función: las de `Globals.Function` y las propias."""
    merged = dict(((_global(template, "Function", "Environment") or {}).get("Variables")) or {})
    merged.update((_function(template).get("Environment") or {}).get("Variables") or {})
    return merged


def test_templates_do_not_carry_the_placeholder_domain(generated):
    carrying = [name for name in TEMPLATE_NAMES if "tu-app.com" in (generated / name).read_text(encoding="utf-8")]
    assert carrying == []


def _parameter_default(template, name):
    parameter = (template.get("Parameters") or {}).get(name)
    assert parameter is not None, f"parámetro {name} no declarado; hay {sorted(template.get('Parameters') or {})}"
    return parameter["Default"]


def test_bucket_cors_comes_from_the_allowed_origins_parameter(s3_template):
    assert origin_list(_parameter_default(s3_template, "AllowedOrigins")) == DEFAULT_ORIGINS
    assert s3_template["Parameters"]["AllowedOrigins"]["Type"] == "CommaDelimitedList"
    rule = bucket_props(s3_template)["CorsConfiguration"]["CorsRules"][0]
    assert rule["AllowedOrigins"] == {"Ref": "AllowedOrigins"}, (
        f"las reglas CORS del bucket llevan una lista literal: {rule['AllowedOrigins']!r}")


def test_function_origin_comes_from_the_allowed_origin_parameter(lambda_template):
    assert origin_list(_parameter_default(lambda_template, "AllowedOrigin")) == DEFAULT_ORIGINS
    variables = _environment_variables(lambda_template)
    assert _mentions(variables.get("ALLOWED_ORIGIN"), "AllowedOrigin"), (
        f"ALLOWED_ORIGIN no sale del parámetro AllowedOrigin: {variables.get('ALLOWED_ORIGIN')!r}")
    allow_origin = (_api(lambda_template).get("Cors") or {}).get("AllowOrigin")
    assert _mentions(allow_origin, "AllowedOrigin"), f"Cors.AllowOrigin no sale del parámetro: {allow_origin!r}"
    assert "*" not in str(allow_origin), f"Cors.AllowOrigin conserva un comodín: {allow_origin!r}"


def test_custom_origins_become_the_default_of_both_origin_parameters(tmp_path, manifest_path):
    origins = ["https://a.example.org", "https://b.example.org"]
    out = tmp_path / "origins"
    proc = run_generator(manifest_path, out, "--allowed-origins", " , ".join(origins))
    assert proc.returncode == 0, proc.stdout[-600:]
    s3 = cfn.load_template(out / "template-s3.yaml")
    function = cfn.load_template(out / "template-presigned-lambda.yaml")
    assert origin_list(_parameter_default(s3, "AllowedOrigins")) == origins
    assert origin_list(_parameter_default(function, "AllowedOrigin")) == origins
    assert cfn.lint_errors(out / "template-presigned-lambda.yaml") == []


# ---------------------------------------------------------------------------
# R14.3: un origen `*` se acepta, pero advierte en la consola y en la guía
#
# `test_s04_detection_cli_guides.py` fija el texto de la advertencia en la consola y en cada guía
# (tarea 13.8). Aquí se comprueba el contrato desde el lado de las plantillas: la opción no se
# rechaza (la plantilla sigue válida y el `*` queda en el CORS) y la misma ejecución advierte.
# ---------------------------------------------------------------------------

_BARE_WILDCARD = re.compile(r"(?<![\w*.])\*(?![\w*.])")


def _warns_about_the_wildcard(text):
    """True si algún párrafo nombra la advertencia, el comodín `*` y CORS u orígenes."""
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        plain = fold(" ".join(block.split()).replace("**", ""))
        if (re.search(r"advertencia|warning", plain) and (_BARE_WILDCARD.search(plain) or "comod" in plain)
                and re.search(r"cors|origen|origin", plain)):
            return True
    return False


@pytest.fixture(scope="module")
def wildcard_run(tmp_path_factory, manifest_path):
    out = tmp_path_factory.mktemp("s04-wildcard-templates") / "uploads"
    proc = run_generator(manifest_path, out, "--allowed-origins", "*")
    assert proc.returncode == 0, proc.stdout[-600:] + proc.stderr[-600:]
    return proc, out


def test_wildcard_origin_is_not_rejected_and_stays_a_valid_template(wildcard_run):
    _, out = wildcard_run
    assert cfn.lint_errors(out / "template-s3.yaml") == []
    assert cors_origins(cfn.load_template(out / "template-s3.yaml")) == ["*"]


def test_wildcard_origin_warns_in_the_console(wildcard_run):
    proc, _ = wildcard_run
    assert _warns_about_the_wildcard(proc.stdout + proc.stderr), (
        "con `--allowed-origins '*'` la consola no advierte del comodín en CORS:\n" + proc.stdout[-500:])


def test_wildcard_origin_warns_in_the_guide(wildcard_run):
    _, out = wildcard_run
    guides = {name: (out / name).read_text(encoding="utf-8") for name in ("MIGRATION_GUIDE.md", "DEPLOYMENT_GUIDE.md")}
    assert any(_warns_about_the_wildcard(text) for text in guides.values()), (
        "con `--allowed-origins '*'` ninguna guía advierte del comodín en CORS")


# ---------------------------------------------------------------------------
# R14.4: la Lambda solo concede `s3:PutObject` y solo sobre el prefijo de subida (`uploads/`)
#
# `test_lambda_may_only_put_objects` (arriba) fija la acción; aquí se fija el recurso. El prefijo es
# el de `generate_s3_key` del handler: `uploads/{AAAAMMDD}/{uuid}/{nombre}`.
# ---------------------------------------------------------------------------

def _allow_statements(template):
    return [s for p in _function(template)["Policies"] for s in p["Statement"] if s.get("Effect") == "Allow"]


def _object_paths(statement):
    """Ruta de cada `Resource` con el ARN del bucket (`${...}`) sustituido por `<bucket>`."""
    resources = statement["Resource"] if isinstance(statement["Resource"], list) else [statement["Resource"]]
    paths = []
    for resource in resources:
        spec = resource.get("Fn::Sub") if isinstance(resource, dict) else None
        text = spec[0] if isinstance(spec, list) else spec if isinstance(spec, str) else resource
        assert isinstance(text, str), f"Resource no es texto ni Fn::Sub: {resource!r}"
        paths.append(re.sub(r"\$\{[^}]+\}", "<bucket>", text))
    return paths


def test_lambda_grants_put_object_only_on_the_upload_prefix(lambda_template):
    statements = _allow_statements(lambda_template)
    assert statements
    for statement in statements:
        assert statement["Action"] in ("s3:PutObject", ["s3:PutObject"]), statement["Action"]
    paths = [path for statement in statements for path in _object_paths(statement)]
    assert paths == ["<bucket>/uploads/*"], f"el permiso alcanza {paths}, no solo el prefijo de subida"


def test_the_permitted_prefix_covers_every_key_the_handler_issues(presigner, lambda_template):
    """El prefijo del rol y el de las claves que firma el handler no pueden separarse sin que falle algo."""
    (path,) = {p for s in _allow_statements(lambda_template) for p in _object_paths(s)}
    pattern = path.split("/", 1)[1]
    keys = []
    for _ in range(3):
        response = presigner.module.lambda_handler({"queryStringParameters": {"filename": "informe.pdf"}}, None)
        assert response["statusCode"] == 200, response["body"]
        keys.append(json.loads(response["body"])["file_key"])
    assert all(fnmatch.fnmatchcase(key, pattern) for key in keys), (pattern, keys)


# ---------------------------------------------------------------------------
# R28.1: Transform SAM en ambas plantillas y `sam validate --lint` (WHERE SAM_CLI está instalado)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", TEMPLATE_NAMES)
def test_templates_declare_the_sam_transform(generated, name):
    template = cfn.load_template(generated / name)
    assert policy.has_sam_transform(template), f"{name} no declara Transform: {policy.SAM_TRANSFORM}"


def _sam_validate(template_path):
    """`sam validate --lint` sobre la plantilla local: sin credenciales, sin telemetría ni metadatos de EC2."""
    proc = subprocess.run(
        [SAM, "validate", "--lint", "-t", str(template_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(template_path.parent),
        env=child_env({"SAM_CLI_TELEMETRY": "0", "AWS_EC2_METADATA_DISABLED": "true",
                       "AWS_DEFAULT_REGION": "us-east-1"}),
        timeout=300,
    )
    return proc.returncode, (proc.stdout + proc.stderr).strip()


@pytest.mark.skipif(SAM is None, reason=SAM_MISSING_REASON)
@pytest.mark.parametrize("name", TEMPLATE_NAMES)
def test_sam_validate_lint_passes_on_each_template(generated, name):
    code, output = _sam_validate(generated / name)
    assert code == 0, f"sam validate --lint terminó con código {code} sobre {name}:\n{output[-900:]}"


# ---------------------------------------------------------------------------
# Secretos del entorno: ningún archivo de la salida los contiene (ETI, privacidad)
# ---------------------------------------------------------------------------

def _encodings(value):
    """El valor tal cual y codificado de forma trivial (base64, base64 URL-safe y hexadecimal)."""
    raw = value.encode("utf-8")
    return {
        "texto": raw,
        "base64": base64.b64encode(raw).rstrip(b"="),
        "base64 URL-safe": base64.urlsafe_b64encode(raw).rstrip(b"="),
        "hexadecimal": raw.hex().encode(),
        "hexadecimal en mayúsculas": raw.hex().upper().encode(),
    }


def test_no_generated_file_contains_a_secret_from_the_environment(tmp_path, manifest_path, monkeypatch):
    """
    Con secretos centinela en el entorno del generador, ningún archivo de la salida (recursivo)
    contiene su valor, ni su base64 o hexadecimal, ni lo lleva en el nombre del archivo.
    """
    db_url_password = "S04-SENTINEL-dburl-3be0f1d2-no-filtrar"
    secrets = {
        "JWT_SECRET_KEY": "S04-SENTINEL-jwt-5d1e8b3c-no-filtrar",
        "DB_PASSWORD": "S04-SENTINEL-dbpw-a94c2710-no-filtrar",
        "AWS_SECRET_ACCESS_KEY": "S04-SENTINEL-aws-7c3f09e1-no-filtrar",
        "AWS_SESSION_TOKEN": "S04-SENTINEL-sts-b21d6a58-no-filtrar",
        "DATABASE_URL": f"postgresql://app_user:{db_url_password}@db.internal.invalid:5432/taller",
    }
    for name, value in secrets.items():
        monkeypatch.setenv(name, value)  # el subproceso del generador hereda el entorno
    needles = {**secrets, "contraseña dentro de DATABASE_URL": db_url_password}

    out = tmp_path / "with-env-secrets"
    proc = run_generator(manifest_path, out)
    assert proc.returncode == 0, proc.stdout[-600:] + proc.stderr[-600:]
    files = [p for p in out.rglob("*") if p.is_file()]
    assert files
    leaks = []
    for path in files + [None]:  # `None`: la consola del generador
        if path is None:
            relative, content = "(consola)", (proc.stdout + proc.stderr).encode("utf-8")
        else:
            relative, content = path.relative_to(out).as_posix(), path.read_bytes()
        for label, value in needles.items():
            for encoding, needle in _encodings(value).items():
                if needle in content or needle in relative.encode("utf-8"):
                    leaks.append(f"{relative}: {label} ({encoding})")
    assert leaks == []


# ---------------------------------------------------------------------------
# R27.1: sin `--bucket-name`, el nombre de bucket por defecto es determinista
#
# Decisión 4 de «Hallazgos sin fila» (aprobada): el nombre se deriva de un hash del manifiesto, no
# de `uuid4`. La suite siempre pasa `--bucket-name`; estas pruebas no.
# ---------------------------------------------------------------------------

#: Reglas de nombres de bucket de S3: 3 a 63 caracteres, minúsculas, números, puntos y guiones; empieza y
#: termina con letra o número; sin puntos seguidos ni forma de dirección IP.
BUCKET_NAME_RULES = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")


def _default_bucket_name(template):
    """Nombre de bucket sin el sufijo `-${Environment}` de la plantilla."""
    text = bucket_props(template)["BucketName"]["Fn::Sub"]
    suffix = "-${Environment}"
    assert text.endswith(suffix), f"BucketName inesperado: {text!r}"
    return text[: -len(suffix)]


@pytest.fixture(scope="module")
def default_bucket_runs(tmp_path_factory, manifest_path):
    """Tres ejecuciones sin `--bucket-name`: el manifiesto, una copia idéntica en otra ruta y uno distinto."""
    root = tmp_path_factory.mktemp("s04-default-bucket")
    text = manifest_path.read_text(encoding="utf-8-sig")
    copy = root / "copy" / "migration-manifest.json"
    copy.parent.mkdir()
    copy.write_text(text, encoding="utf-8")

    changed = json.loads(text)
    endpoints = [ep for module in changed["modules"] for ep in module["endpoints"]
                 if any(ap.get("code") == "AP-local-filesystem" for ap in ep.get("anti_patterns", []))]
    assert endpoints, "el Manifiesto_Referencia debe tener un endpoint con AP-local-filesystem"
    endpoints[0]["path"] += "-otro"
    different = root / "different" / "migration-manifest.json"
    different.parent.mkdir()
    different.write_text(json.dumps(changed, ensure_ascii=False, indent=2), encoding="utf-8")

    runs = {}
    for label, manifest in (("first", manifest_path), ("second", copy), ("different", different)):
        out = root / label / "uploads"
        proc = run_generator_default_bucket(manifest, out)
        assert proc.returncode == 0, proc.stdout[-600:] + proc.stderr[-600:]
        runs[label] = out
    return runs


def test_default_bucket_name_is_the_same_for_the_same_manifest(default_bucket_runs):
    first = (default_bucket_runs["first"] / "template-s3.yaml").read_text(encoding="utf-8")
    second = (default_bucket_runs["second"] / "template-s3.yaml").read_text(encoding="utf-8")
    assert first == second, (
        "dos ejecuciones sin --bucket-name con el mismo manifiesto dan plantillas distintas: "
        f"{_default_bucket_name(cfn.load_template_text(first))!r} frente a "
        f"{_default_bucket_name(cfn.load_template_text(second))!r}")


def test_default_bucket_name_changes_with_the_manifest(default_bucket_runs):
    """Control: el nombre depende del manifiesto (no es una constante)."""
    names = {label: _default_bucket_name(cfn.load_template(out / "template-s3.yaml"))
             for label, out in default_bucket_runs.items()}
    assert names["different"] != names["first"], names


@pytest.mark.parametrize("label", ["first", "different"])
def test_default_bucket_name_follows_the_s3_naming_rules_in_every_environment(default_bucket_runs, label):
    template = cfn.load_template(default_bucket_runs[label] / "template-s3.yaml")
    name = _default_bucket_name(template)
    for environment in template["Parameters"]["Environment"]["AllowedValues"]:
        full = f"{name}-{environment}"
        assert 3 <= len(full) <= 63, f"{full!r} tiene {len(full)} caracteres"
        assert BUCKET_NAME_RULES.match(full), f"{full!r} no cumple las reglas de nombres de bucket de S3"
        assert ".." not in full and not re.fullmatch(r"\d+\.\d+\.\d+\.\d+", full), full


# ---------------------------------------------------------------------------
# R27.1 (precisión del punto de control 14): el nombre de bucket por defecto no depende de `metadata`
#
# El hash se calcula sobre el manifiesto SIN el bloque `metadata` (fecha de análisis, ruta del monolito, versión del
# analizador, etc.). Así, volver a analizar el mismo monolito con el Skill 01 y volver a desplegar actualiza el bucket
# existente en lugar de crear uno nuevo. El contenido de `modules` sí cuenta, y el orden de las claves del JSON no.
# ---------------------------------------------------------------------------

def _changed_value(value):
    """Un valor distinto del mismo tipo (o uno nuevo si el tipo no es escalar ni lista)."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1000
    if isinstance(value, str):
        return value + "-cambiado"
    if isinstance(value, list):
        return value + ["valor-nuevo"]
    return "valor-nuevo"


def _reversed_keys(value):
    """Copia del JSON con las claves de todos los objetos en orden inverso (el contenido es el mismo)."""
    if isinstance(value, dict):
        return {key: _reversed_keys(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [_reversed_keys(item) for item in value]
    return value


def _metadata_bucket_variants(text):
    """
    Manifiestos derivados del de referencia. `base` es el original; el resto cambia solo `metadata`, solo el orden de
    las claves o el contenido de `modules` (solo o junto con `metadata`).
    """
    def fresh():
        data = json.loads(text)
        assert isinstance(data.get("metadata"), dict) and data["metadata"], (
            "el Manifiesto_Referencia debe tener un bloque `metadata` con campos")
        assert data["modules"] and data["modules"][0]["endpoints"], "el Manifiesto_Referencia debe tener endpoints"
        return data

    def change_metadata(data):
        data["metadata"] = {key: _changed_value(value) for key, value in data["metadata"].items()}

    variants = {"base": fresh()}

    data = fresh()
    data["metadata"]["analyzed_at"] = "2031-01-02T03:04:05.678901+00:00"
    variants["analyzed_at"] = data

    data = fresh()
    data["metadata"]["monolith_path"] = "otra/ruta/del/monolito"
    variants["monolith_path"] = data

    data = fresh()
    change_metadata(data)
    variants["every_metadata_field"] = data

    data = fresh()
    data["metadata"]["campo_nuevo_del_analizador"] = {"anidado": [1, 2, 3]}
    variants["extra_metadata_field"] = data

    data = fresh()
    del data["metadata"]
    variants["metadata_absent"] = data

    variants["keys_reversed"] = _reversed_keys(fresh())

    data = fresh()
    data["modules"][0]["endpoints"].append(
        {**data["modules"][0]["endpoints"][0], "path": data["modules"][0]["endpoints"][0]["path"] + "-nuevo"})
    variants["endpoint_added"] = data

    data = fresh()
    data["modules"][0]["endpoints"][0]["path"] += "-otra-ruta"
    variants["route_changed"] = data

    data = fresh()
    change_metadata(data)
    data["modules"][0]["endpoints"][0]["path"] += "-otra-ruta"
    variants["metadata_and_route_changed"] = data

    return variants


@pytest.fixture(scope="module")
def default_bucket_metadata_runs(tmp_path_factory, manifest_path):
    """Una ejecución sin `--bucket-name` por cada variante de `_metadata_bucket_variants`."""
    root = tmp_path_factory.mktemp("s04-default-bucket-metadata")
    runs = {}
    for label, data in _metadata_bucket_variants(manifest_path.read_text(encoding="utf-8-sig")).items():
        source = root / label / "migration-manifest.json"
        source.parent.mkdir()
        # `keys_reversed` también cambia el formato del JSON (compacto en lugar de con sangría).
        layout = {"separators": (",", ":")} if label == "keys_reversed" else {"indent": 2}
        source.write_text(json.dumps(data, ensure_ascii=False, **layout), encoding="utf-8")
        out = root / label / "uploads"
        proc = run_generator_default_bucket(source, out)
        assert proc.returncode == 0, f"{label}: " + proc.stdout[-600:] + proc.stderr[-600:]
        runs[label] = out
    return runs


def _bucket_name_and_template(runs, label):
    text = (runs[label] / "template-s3.yaml").read_text(encoding="utf-8")
    return _default_bucket_name(cfn.load_template_text(text)), text


def _assert_same_default_bucket(runs, label):
    base_name, base_text = _bucket_name_and_template(runs, "base")
    name, text = _bucket_name_and_template(runs, label)
    assert name == base_name, (
        f"con la variante {label!r} el nombre de bucket por defecto cambió de {base_name!r} a {name!r}")
    assert text == base_text, f"con la variante {label!r} cambió template-s3.yaml"


@pytest.mark.parametrize("label", [
    "analyzed_at", "monolith_path", "every_metadata_field", "extra_metadata_field", "metadata_absent"])
def test_default_bucket_name_does_not_depend_on_the_metadata_block(default_bucket_metadata_runs, label):
    """Cambiar, añadir o quitar campos de `metadata` no cambia el nombre ni `template-s3.yaml`."""
    _assert_same_default_bucket(default_bucket_metadata_runs, label)


def test_default_bucket_name_does_not_depend_on_the_key_order_of_the_manifest(default_bucket_metadata_runs):
    """Mismas claves y valores con otro orden (y otro formato de JSON): mismo nombre y misma plantilla."""
    _assert_same_default_bucket(default_bucket_metadata_runs, "keys_reversed")


@pytest.mark.parametrize("label", ["endpoint_added", "route_changed", "metadata_and_route_changed"])
def test_default_bucket_name_changes_when_the_modules_change(default_bucket_metadata_runs, label):
    """El contenido de `modules` sí cuenta, también cuando `metadata` cambia a la vez."""
    base_name, _ = _bucket_name_and_template(default_bucket_metadata_runs, "base")
    name, _ = _bucket_name_and_template(default_bucket_metadata_runs, label)
    assert name != base_name, f"con la variante {label!r} el nombre no cambió: {name!r}"


def test_default_bucket_name_function_does_not_modify_the_manifest_it_receives(manifest):
    """`main` sigue usando el manifiesto después de calcular el nombre: la función no debe quitarle `metadata`."""
    import generate_uploads as gu

    before = json.dumps(manifest, sort_keys=True)
    gu.default_bucket_name(manifest)
    assert json.dumps(manifest, sort_keys=True) == before
    assert "metadata" in manifest
