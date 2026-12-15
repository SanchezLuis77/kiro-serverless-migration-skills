"""
Plantillas CloudFormation/SAM del Skill 03, validadas con cfn-lint y entre sí.

Una plantilla "válida" aquí significa que cfn-lint no reporta errores, no que contenga
una palabra clave.
"""
import ast
import base64
import re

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
    """
    Mínimo privilegio (R28.3, decisión de la tarea 10.3): el handler solo llama a `get_item`, así que los
    permisos de DynamoDB de la función son `dynamodb:GetItem` sobre el ARN de la tabla de revocación y nada más.
    Quedan fuera la plantilla de SAM `DynamoDBReadPolicy` (añade Scan, Query, BatchGetItem y DescribeTable), las
    políticas administradas de DynamoDB, toda escritura y todo `*` (acción o recurso). Puede haber varias
    sentencias, o un rol propio dentro de la plantilla, solo si TODAS cumplen eso. El recurso es
    `!GetAtt <Tabla>.Arn` o su forma equivalente con `!Sub` (la que ya admite la prueba de rol de la tarea 10.3).
    """
    function = next(iter(cfn.resources_of_type(authorizer_template, "AWS::Serverless::Function").values()))
    table_id, table = next(iter(cfn.resources_of_type(authorizer_template, "AWS::DynamoDB::Table").items()))
    params = {**cfn.parameter_defaults(authorizer_template),
              "AWS::Region": "us-east-1", "AWS::AccountId": "123456789012", "AWS::Partition": "aws"}
    table_name = cfn.resolve(table["Properties"]["TableName"], params)

    def as_list(value):
        return list(value) if isinstance(value, list) else [] if value is None else [value]

    def is_table_arn(resource):
        if resource == {"Fn::GetAtt": [table_id, "Arn"]}:
            return True
        try:
            return cfn.resolve(resource, {**params, table_id: table_name}) == (
                f"arn:aws:dynamodb:us-east-1:123456789012:table/{table_name}")
        except (KeyError, ValueError):
            return False

    properties = function["Properties"]
    entries = as_list(properties.get("Policies"))
    role = properties.get("Role")  # rol propio de la plantilla (`!GetAtt <Rol>.Arn`), si lo hubiera
    own_role = authorizer_template["Resources"].get(
        role["Fn::GetAtt"][0] if isinstance(role, dict) and "Fn::GetAtt" in role else None)
    if own_role:
        entries += as_list(own_role["Properties"].get("ManagedPolicyArns"))
        entries += [policy["PolicyDocument"] for policy in as_list(own_role["Properties"].get("Policies"))]

    granted = []
    for entry in entries:
        if not (isinstance(entry, dict) and "Statement" in entry):
            # Plantilla de política de SAM o política administrada: conceden más acciones que GetItem.
            assert "DynamoDB" not in str(entry), f"la función usa una política de DynamoDB más amplia: {entry!r}"
            continue
        for statement in as_list(entry["Statement"]):
            assert "NotAction" not in statement and "NotResource" not in statement, statement
            actions = as_list(statement.get("Action"))
            if statement.get("Effect") == "Allow" and any(a == "*" or a.startswith("dynamodb:") for a in actions):
                granted.append(statement)
                assert actions == ["dynamodb:GetItem"], f"acciones de DynamoDB distintas de GetItem: {actions}"
                resources = as_list(statement.get("Resource"))
                assert resources and all(is_table_arn(r) for r in resources), (
                    f"el recurso no es solo el ARN de {table_id}: {statement.get('Resource')!r}")
    assert granted, "la función no recibe ningún permiso de DynamoDB: no podría leer la lista de revocación"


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
# Fase 0 operativa: login público y autorización conforme al manifiesto (R9, R8.6)
# ---------------------------------------------------------------------------

def test_public_endpoints_are_not_behind_the_authorizer(api_template, manifest):
    has_public = any(not ep["auth_required"] for m in manifest["modules"] for ep in m["endpoints"])
    methods = cfn.resources_of_type(api_template, "AWS::ApiGateway::Method")
    unauthenticated = [n for n, m in methods.items() if m["Properties"].get("AuthorizationType") == "NONE"]
    assert has_public and unauthenticated

# La fase 0 es `template-api-gateway.yaml` (la escribe `generate_strangler.py`). Las fases 1 a N
# serán `phases/template-api-phase-<k>.yaml` (design.md, «Skill 03 / Contrato»; tarea 10.19).
PHASE_ZERO_TEMPLATE = "template-api-gateway.yaml"
PHASE_TEMPLATE = "phases/template-api-phase-{k}.yaml"
LOGIN_PATH = "/api/auth/login"


def _normalized(parts):
    """Segmentos de ruta sin vacíos; todo parámetro `{x}` se iguala a `{}` (su nombre no importa)."""
    return tuple("{}" if re.fullmatch(r"\{[^+}]+\}", part) else part for part in parts if part)


def _resource_segments(template):
    """Segmentos de ruta de cada AWS::ApiGateway::Resource, recorriendo la cadena de `ParentId`."""
    resources = cfn.resources_of_type(template, "AWS::ApiGateway::Resource")

    def segments_of(name):
        props = resources[name]["Properties"]
        parent = props["ParentId"]
        above = segments_of(parent["Ref"]) if isinstance(parent, dict) and parent.get("Ref") in resources else ()
        return above + (props["PathPart"],)

    return {name: _normalized(segments_of(name)) for name in resources}


def api_routes(template):
    """Un registro (método HTTP, segmentos, id lógico, propiedades) por cada AWS::ApiGateway::Method."""
    by_resource = _resource_segments(template)
    routes = []
    for name, spec in cfn.resources_of_type(template, "AWS::ApiGateway::Method").items():
        props = spec["Properties"]
        target = props["ResourceId"]
        # Un ResourceId que no es un Ref a un Resource de la plantilla es la raíz del API.
        segments = by_resource.get(target.get("Ref"), ()) if isinstance(target, dict) else ()
        routes.append((props["HttpMethod"], segments, name, props))
    return routes


def effective_method(routes, method, path):
    """
    Método de API Gateway que atiende (método, ruta). El recurso exacto gana al comodín `{proxy+}`
    (el de prefijo más largo gana entre comodines) y, dentro de un recurso, el método HTTP exacto
    gana a ANY. Devuelve None si ningún método la atiende.
    """
    segments = _normalized(path.split("/"))

    def pick(candidates):
        exact = [r for r in candidates if r[0] == method]
        anything = [r for r in candidates if r[0] == "ANY"]
        return (exact or anything or [None])[0]

    at_resource = [r for r in routes if r[1] == segments]
    if at_resource:
        return pick(at_resource)
    greedy = [
        r for r in routes
        if r[1] and r[1][-1] == "{proxy+}" and len(segments) >= len(r[1]) and segments[:len(r[1]) - 1] == r[1][:-1]
    ]
    for length in sorted({len(r[1]) for r in greedy}, reverse=True):
        found = pick([r for r in greedy if len(r[1]) == length])
        if found:
            return found
    return None


def access_of(template, route):
    """'public' (sin autorización), 'authorizer' (CUSTOM con el Authorizer de la plantilla), 'sin Method' u otro valor."""
    if route is None:
        return "sin Method"
    props = route[3]
    kind = props.get("AuthorizationType", "NONE")
    authorizer = props.get("AuthorizerId")
    if kind == "NONE" and authorizer is None:
        return "public"
    declared = cfn.resources_of_type(template, "AWS::ApiGateway::Authorizer")
    if kind == "CUSTOM" and isinstance(authorizer, dict) and authorizer.get("Ref") in declared:
        return "authorizer"
    return f"{kind} (AuthorizerId={authorizer})"


def describe_access(template, route):
    return access_of(template, route) + (f" por {route[2]}" if route else "")


def api_templates(output):
    """Plantillas YAML de la salida (recursivo) que declaran AWS::ApiGateway::Method, por ruta relativa."""
    found = {}
    for path in sorted(output.rglob("*.yaml")):
        template = cfn.load_template(path)
        if cfn.resources_of_type(template, "AWS::ApiGateway::Method"):
            found[path.relative_to(output).as_posix()] = template
    return found


def test_api_gateway_methods_follow_auth_required_in_every_api_template(generated, manifest):
    """
    R9.1 (Property 18, parte de autorización): en cada plantilla de API que escriba el generador (la
    fase 0 y, cuando existan, las fases 1 a N y los rollbacks), cada endpoint del manifiesto se
    resuelve a un método sin autorización si `auth_required` es falso y al Authorizer si es verdadero.

    **Validates: Requirements 9.1**
    """
    templates = api_templates(generated)
    assert templates, "ninguna plantilla de la salida declara AWS::ApiGateway::Method"
    endpoints = [ep for module in manifest["modules"] for ep in module["endpoints"]]
    mismatches = []
    for name, template in templates.items():
        routes = api_routes(template)
        for ep in endpoints:
            route = effective_method(routes, ep["method"], ep["path"])
            expected = "authorizer" if ep["auth_required"] else "public"
            if access_of(template, route) != expected:
                mismatches.append(
                    f"{name}: {ep['method']} {ep['path']} (auth_required={ep['auth_required']}, "
                    f"se esperaba {expected}) -> {describe_access(template, route)}"
                )
    assert mismatches == [], "\n" + "\n".join(mismatches)


def test_there_is_an_api_template_for_every_phase_0_to_n(generated, manifest):
    """
    R9.1 habla de «todas las fases 0 a N»: N es el número de módulos de `migration_sequence`. Sin esta
    comprobación, la prueba anterior pasaría en vacío para las fases que el generador no escribe.

    **Validates: Requirements 9.1**
    """
    phases = len(manifest["migration_sequence"])
    expected = [PHASE_ZERO_TEMPLATE] + [PHASE_TEMPLATE.format(k=k) for k in range(1, phases + 1)]
    assert phases >= 1
    missing = [name for name in expected if not (generated / name).is_file()]
    assert missing == []


def test_phase_zero_login_is_reachable_without_a_token(api_template, manifest):
    """
    R9.2: la fase 0 permite invocar `/api/auth/login` sin token, es decir, el método que lo atiende
    no usa autorización.

    **Validates: Requirements 9.2**
    """
    login = [ep for m in manifest["modules"] for ep in m["endpoints"] if ep["path"] == LOGIN_PATH]
    assert len(login) == 1 and not login[0]["auth_required"], "el manifiesto debe declarar el login como público"
    route = effective_method(api_routes(api_template), login[0]["method"], LOGIN_PATH)
    assert access_of(api_template, route) == "public", (
        f"{login[0]['method']} {LOGIN_PATH} -> {describe_access(api_template, route)}"
    )


def test_phase_zero_requires_a_token_on_every_non_public_route(api_template, manifest):
    """
    R9.2: la fase 0 exige token en el resto de rutas del monolito: los endpoints del manifiesto con
    `auth_required = true` y cualquier ruta que el manifiesto no lista (el catch-all `{proxy+}`).
    Los endpoints públicos del manifiesto (R9.1) quedan fuera de «el resto».

    **Validates: Requirements 9.2**
    """
    routes = api_routes(api_template)
    protected = [
        (ep["method"], ep["path"]) for m in manifest["modules"] for ep in m["endpoints"] if ep["auth_required"]
    ]
    assert protected
    unlisted = ("GET", "/api/ruta-que-el-manifiesto-no-lista/detalle")
    open_routes = []
    for method, path in protected + [unlisted]:
        route = effective_method(routes, method, path)
        if access_of(api_template, route) != "authorizer":
            open_routes.append(f"{method} {path} -> {describe_access(api_template, route)}")
    assert open_routes == [], "\n" + "\n".join(open_routes)


def test_every_generated_template_has_no_cfn_lint_errors(generated):
    """cfn-lint sin errores en cada plantilla que escriba el generador, en cualquier subcarpeta."""
    templates = sorted(generated.rglob("*.yaml"))
    assert templates
    errors = {
        path.relative_to(generated).as_posix(): found
        for path in templates if (found := cfn.lint_errors(path))
    }
    assert errors == {}


# ---------------------------------------------------------------------------
# Secretos del entorno (R8.6)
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
    R8.6 (Property 9): con secretos centinela en el entorno del generador, ningún archivo de la salida
    (recursivo) contiene su valor, ni su nombre de archivo, ni su base64 o hexadecimal.

    **Validates: Requirements 8.6**
    """
    db_url_password = "S03-SENTINEL-dburl-3be0f1d2-no-filtrar"
    secrets = {
        "JWT_SECRET_KEY": "S03-SENTINEL-jwt-5d1e8b3c-no-filtrar",
        "DB_PASSWORD": "S03-SENTINEL-dbpw-a94c2710-no-filtrar",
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
    for path in files:
        relative = path.relative_to(out).as_posix()
        content = path.read_bytes()
        for label, value in needles.items():
            for encoding, needle in _encodings(value).items():
                if needle in content or needle in relative.encode("utf-8"):
                    leaks.append(f"{relative}: {label} ({encoding})")
    assert leaks == []
