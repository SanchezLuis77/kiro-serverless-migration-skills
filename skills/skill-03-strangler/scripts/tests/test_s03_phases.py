"""
Fases 0 a N del Strangler Fig (tarea 10.7, rojo): funciones Lambda por módulo, API por fase y trazado X-Ray.

Fija R9.1 y R10.1 a R10.6 sobre la salida real del generador (un subproceso sobre el manifiesto versionado
del Monolito_Referencia; ver `conftest.py`). Salida que esperan estas pruebas (design.md, "Skill 03, contrato"):

    template-api-gateway.yaml                  plantilla de la fase 0 (todo al monolito, login público)
    phases/template-api-phase-<k>.yaml         plantilla de la fase k, para k = 1..N (N = fases del manifiesto)
    routing-rules.json                         versión 1.1.0, con una ruta por endpoint y fase

Contrato ADITIVO de `routing-rules.json`. Las pruebas existentes de `test_s03_routing_rules.py` fijan el formato
1.0.0 (`routes` por prefijo de módulo y un único catch-all al final de cada fase) y no se editan. Por eso el formato
1.1.0 conserva todos los campos de la versión 1.0.0 y añade: `uploads_integration` (raíz) y, por fase,
`migrated_modules`, `endpoint_routes` y `catch_all`. El diseño llama `routes` a la lista por endpoint; aquí se llama
`endpoint_routes` porque `routes` queda ocupada por el formato 1.0.0.

Cada comprobación es una función que devuelve la lista de incumplimientos. Las pruebas exigen que la lista esté
vacía; la sección final alimenta las mismas funciones con una plantilla de muestra conforme (válida para cfn-lint y
para `sam validate --lint`) y con variantes rotas, para que un fallo de estas pruebas se deba al generador y no a un
error de la propia prueba.

Alcance excluido a propósito: CORS y `OPTIONS` (GAP-08 los asigna a los Skills 04), la diferencia entre fases y el
rollback (tarea 10.8), las plantillas de Fargate y App Runner (tarea 10.10) y el cuerpo del authorizer (10.2, 10.3, 10.15).
"""
import copy
import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pytest
from hypothesis import HealthCheck, Phase, assume, given, settings

from _test_support import cfn, policy
from _test_support.generators import manifest_bytes, manifests
from _test_support.skill_registry import child_env
from s03_support import MANIFEST, run_generator

SAM = shutil.which("sam")
SAM_MISSING_REASON = (
    "SAM CLI no está en el PATH: se omite solo `sam validate --lint` por fase (R10.6 lo exige WHERE SAM_CLI está "
    "instalado). cfn-lint y el resto de las comprobaciones sí se ejecutan."
)

_REFERENCE_MANIFEST = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
SEQUENCE = [step["module"] for step in _REFERENCE_MANIFEST["migration_sequence"]]
PHASES = list(range(len(SEQUENCE) + 1))
LAST_PHASE = PHASES[-1]
FUNCTION_PHASES = PHASES[1:]

ENDPOINT_ROUTE_FIELDS = (
    "endpoint_id", "module", "method", "path", "target", "integration_type", "authorization", "deferred_target",
)
CATCH_ALL = {"path": "/{proxy+}", "method": "ANY", "target": "monolith", "authorization": "CUSTOM"}
SSM_PATH_SUFFIX = {
    "DB_PROXY_ENDPOINT": "/db/proxy-endpoint",
    "DB_NAME": "/db/name",
    "DB_SECRET_ARN": "/db/secret-arn",
}
ALWAYS_PRESENT_VARIABLES = ("ENVIRONMENT", "TOKENS_TABLE", "DB_PROXY_ENDPOINT", "DB_NAME", "DB_SECRET_ARN", "JWT_SECRET_KEY")


def phase_template_name(k: int) -> str:
    """Archivo de la plantilla de la fase k dentro de la salida del generador."""
    return "template-api-gateway.yaml" if k == 0 else f"phases/template-api-phase-{k}.yaml"


# ---------------------------------------------------------------------------
# Lectura de plantillas
# ---------------------------------------------------------------------------

def _as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _report(problems: List[str], limit: int = 8) -> str:
    more = f"\n  ... y {len(problems) - limit} más" if len(problems) > limit else ""
    return f"{len(problems)} incumplimiento(s):\n  - " + "\n  - ".join(problems[:limit]) + more


_SUB_VARIABLE = re.compile(r"\$\{([^}!]+)\}")


def referenced_ids(node: Any) -> Set[str]:
    """Identificadores lógicos y parámetros que nombra un fragmento: `Ref`, `Fn::GetAtt` y `${...}` de `Fn::Sub`."""
    found: Set[str] = set()
    if isinstance(node, dict):
        if len(node) == 1 and isinstance(node.get("Ref"), str):
            found.add(node["Ref"])
        elif len(node) == 1 and "Fn::GetAtt" in node:
            attr = node["Fn::GetAtt"]
            found.add(attr[0] if isinstance(attr, list) else str(attr).split(".")[0])
        elif len(node) == 1 and "Fn::Sub" in node:
            spec = node["Fn::Sub"]
            text, extra = (spec, {}) if isinstance(spec, str) else (spec[0], spec[1] if len(spec) > 1 else {})
            found.update(name.split(".")[0] for name in _SUB_VARIABLE.findall(text) if name not in extra)
            found |= referenced_ids(extra)
        else:
            for value in node.values():
                found |= referenced_ids(value)
    elif isinstance(node, list):
        for value in node:
            found |= referenced_ids(value)
    return found


def normalize_path(path: str) -> str:
    """`/api/clientes/` y `/api/clientes` son la misma ruta de API Gateway; la raíz es `/`."""
    return "/" + path.strip("/")


def module_key(name: str) -> str:
    """Nombre de módulo sin signos, en minúsculas: `<Modulo>CodeKey` se compara con él."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


class ApiModel:
    """Árbol de recursos de una plantilla de API y el destino de cada `AWS::ApiGateway::Method`."""

    def __init__(self, template: Dict[str, Any]):
        self.resources = template.get("Resources") or {}
        self._paths: Dict[str, Optional[str]] = {}

    def parent_path(self, node: Any) -> Optional[str]:
        """Ruta del recurso que nombra `ParentId` o `ResourceId`; `''` para la raíz del API."""
        if isinstance(node, dict):
            attr = node.get("Fn::GetAtt")
            if isinstance(attr, list) and len(attr) == 2 and attr[1] == "RootResourceId":
                return ""
            ref = node.get("Ref")
            if isinstance(ref, str) and (self.resources.get(ref) or {}).get("Type") == "AWS::ApiGateway::Resource":
                return self.resource_path(ref)
        return None

    def resource_path(self, resource_id: str) -> Optional[str]:
        if resource_id not in self._paths:
            self._paths[resource_id] = None  # corta ciclos
            props = (self.resources[resource_id].get("Properties")) or {}
            base, part = self.parent_path(props.get("ParentId")), props.get("PathPart")
            self._paths[resource_id] = None if base is None or not isinstance(part, str) else f"{base}/{part}"
        return self._paths[resource_id]

    def methods(self) -> List[Dict[str, Any]]:
        found = []
        for logical_id, resource in self.resources.items():
            if resource.get("Type") != "AWS::ApiGateway::Method":
                continue
            props = resource.get("Properties") or {}
            path = self.parent_path(props.get("ResourceId"))
            found.append({
                "id": logical_id,
                "http_method": props.get("HttpMethod"),
                "path": None if path is None else normalize_path(path),
                "props": props,
            })
        return found

    @staticmethod
    def destination(props: Dict[str, Any], functions: Dict[str, str]) -> str:
        """`monolith`, `lambda:<modulo>` o `lambda:uploads`; en otro caso `indeterminado(...)`."""
        integration = props.get("Integration") or {}
        kind = integration.get("Type")
        if kind in ("HTTP_PROXY", "HTTP"):
            return "monolith"
        if kind in ("AWS_PROXY", "AWS"):
            refs = referenced_ids(integration.get("Uri"))
            targets = sorted({f"lambda:{functions[ref]}" for ref in refs if ref in functions})
            if "UploadsFunctionArn" in refs:
                targets.append("lambda:uploads")
            return targets[0] if len(targets) == 1 else f"indeterminado({targets or sorted(refs)})"
        return f"indeterminado({kind})"


def find_methods(methods: List[Dict[str, Any]], endpoint: Dict[str, Any]) -> List[Dict[str, Any]]:
    wanted = (endpoint["method"], normalize_path(endpoint["path"]))
    return [m for m in methods if (m["http_method"], m["path"]) == wanted]


def effective(template: Dict[str, Any], props: Dict[str, Any], key: str) -> Any:
    """Valor de una propiedad de función, tomado de la función o, si falta, de `Globals.Function`."""
    if key in props:
        return props[key]
    return ((template.get("Globals") or {}).get("Function") or {}).get(key)


def serverless_functions(template: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return cfn.resources_of_type(template, "AWS::Serverless::Function")


def module_functions(template: Dict[str, Any], manifest: Dict[str, Any]) -> Tuple[Dict[str, str], List[str]]:
    """
    Función -> módulo, por el parámetro `<Modulo>CodeKey` de `CodeUri.Key` (D-7). Una función que no se puede
    atribuir a un módulo del manifiesto es un incumplimiento (la plantilla de fase solo define funciones de módulo).
    """
    by_parameter = {f"{module_key(m['name'])}codekey": m["name"] for m in manifest["modules"]}
    mapping: Dict[str, str] = {}
    problems: List[str] = []
    for function_id, resource in serverless_functions(template).items():
        code = (resource.get("Properties") or {}).get("CodeUri")
        key = code.get("Key") if isinstance(code, dict) else None
        parameter = key.get("Ref") if isinstance(key, dict) else None
        module = by_parameter.get(parameter.lower()) if isinstance(parameter, str) else None
        if module is None:
            problems.append(
                f"{function_id}: CodeUri no es un objeto S3 cuya Key sea el parámetro <Modulo>CodeKey de un módulo "
                f"del manifiesto (D-7); CodeUri={code!r}")
        else:
            mapping[function_id] = module
    return mapping, problems


def function_policies(template: Dict[str, Any], function_id: str) -> Tuple[List[dict], List[str], List[str]]:
    """Sentencias, políticas administradas (como texto JSON) y políticas SAM opacas de una función y de su rol."""
    props = (template["Resources"][function_id].get("Properties")) or {}
    statements: List[dict] = []
    managed: List[str] = []
    opaque: List[str] = []

    def add_document(document: Dict[str, Any]) -> None:
        statements.extend(s for s in _as_list(document.get("Statement")) if isinstance(s, dict))

    for item in _as_list(props.get("Policies")):
        if isinstance(item, str) or (isinstance(item, dict) and all(k == "Ref" or k.startswith("Fn::") for k in item)):
            managed.append(json.dumps(item, sort_keys=True))
        elif isinstance(item, dict) and "Statement" in item:
            add_document(item)
        else:
            opaque.append(next(iter(item)) if isinstance(item, dict) and item else repr(item))
    for role_id in referenced_ids(props.get("Role")):
        role = template["Resources"].get(role_id) or {}
        if role.get("Type") == "AWS::IAM::Role":
            role_props = role.get("Properties") or {}
            for inline in _as_list(role_props.get("Policies")):
                add_document((inline or {}).get("PolicyDocument") or {})
            managed.extend(json.dumps(item, sort_keys=True) for item in _as_list(role_props.get("ManagedPolicyArns")))
    return statements, managed, opaque


def expected_target(endpoint: Dict[str, Any], module: str, migrated: Set[str], uploads: bool = False) -> str:
    """Destino único del endpoint en una fase (R10.3, D-6)."""
    if module not in migrated or endpoint["compute_target"] != "lambda":
        return "monolith"
    if uploads and endpoint["requires_architectural_transformation"]:
        return "lambda:uploads"
    return f"lambda:{module}"


def migrated_modules(manifest: Dict[str, Any], k: int) -> List[str]:
    return [step["module"] for step in manifest["migration_sequence"]][:k]


def lambda_modules(manifest: Dict[str, Any]) -> Set[str]:
    return {
        m["name"] for m in manifest["modules"]
        if any(ep["compute_target"] == "lambda" for ep in m["endpoints"])
    }


def expected_route(endpoint: Dict[str, Any], module: str, migrated: Set[str], uploads: bool = False) -> Dict[str, Any]:
    """La entrada de `endpoint_routes` que el contrato exige para un endpoint en una fase."""
    target = expected_target(endpoint, module, migrated, uploads)
    return {
        "endpoint_id": endpoint["id"],
        "module": module,
        "method": endpoint["method"],
        "path": endpoint["path"],
        "target": target,
        "integration_type": "HTTP_PROXY" if target == "monolith" else "AWS_PROXY",
        "authorization": "CUSTOM" if endpoint["auth_required"] else "NONE",
        "deferred_target": endpoint["compute_target"] if endpoint["compute_target"] in ("fargate", "app_runner") else None,
    }


# ---------------------------------------------------------------------------
# Comprobaciones de routing-rules.json (contrato aditivo 1.1.0)
# ---------------------------------------------------------------------------

def rules_header_problems(rules: Dict[str, Any], manifest: Dict[str, Any], uploads: bool = False) -> List[str]:
    problems = []
    if rules.get("version") != "1.1.0":
        problems.append(f"version={rules.get('version')!r}; el contrato nuevo es '1.1.0'")
    wanted = "uploads" if uploads else "module"
    if rules.get("uploads_integration") != wanted:
        problems.append(f"uploads_integration={rules.get('uploads_integration')!r}; se esperaba {wanted!r}")
    if len(rules.get("phases") or []) != len(manifest["migration_sequence"]) + 1:
        problems.append(f"{len(rules.get('phases') or [])} fases; se esperaban {len(manifest['migration_sequence']) + 1}")
    return problems


def rules_phase_problems(rules: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """`migrated_modules` y `catch_all` de cada fase."""
    problems = []
    for k, phase in enumerate(rules.get("phases") or []):
        if phase.get("migrated_modules") != migrated_modules(manifest, k):
            problems.append(
                f"fase {k}: migrated_modules={phase.get('migrated_modules')!r}; "
                f"se esperaba {migrated_modules(manifest, k)!r}")
        catch_all = phase.get("catch_all")
        if not isinstance(catch_all, dict) or any(catch_all.get(key) != value for key, value in CATCH_ALL.items()):
            problems.append(f"fase {k}: catch_all={catch_all!r}; se esperaba {CATCH_ALL!r}")
    return problems


def rules_endpoint_listing_problems(rules: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """Cada endpoint del manifiesto aparece exactamente una vez por fase, con los campos documentados."""
    problems = []
    wanted = Counter(ep["id"] for m in manifest["modules"] for ep in m["endpoints"])
    for k, phase in enumerate(rules.get("phases") or []):
        routes = phase.get("endpoint_routes")
        if not isinstance(routes, list):
            problems.append(f"fase {k}: sin la lista endpoint_routes (el formato 1.0.0 solo tiene rutas por prefijo)")
            continue
        present = Counter(route.get("endpoint_id") for route in routes)
        if present != wanted:
            missing, extra = sorted((wanted - present).elements()), sorted((present - wanted).elements(), key=str)
            problems.append(f"fase {k}: endpoint_routes no lista cada endpoint una vez; faltan {missing[:3]}, sobran {extra[:3]}")
        for route in routes:
            absent = [field for field in ENDPOINT_ROUTE_FIELDS if field not in route]
            if absent:
                problems.append(f"fase {k}: {route.get('endpoint_id')} no tiene los campos {absent}")
    return problems


def rules_target_problems(rules: Dict[str, Any], manifest: Dict[str, Any], uploads: bool = False) -> List[str]:
    """Destino, tipo de integración, autorización y `deferred_target` de cada endpoint en cada fase."""
    problems = []
    for k, phase in enumerate(rules.get("phases") or []):
        migrated = set(migrated_modules(manifest, k))
        if not isinstance(phase.get("endpoint_routes"), list):
            problems.append(f"fase {k}: sin la lista endpoint_routes; no se puede comprobar el destino de ningún endpoint")
            continue
        routes = {r.get("endpoint_id"): r for r in phase["endpoint_routes"] if isinstance(r, dict)}
        for module in manifest["modules"]:
            for endpoint in module["endpoints"]:
                route = routes.get(endpoint["id"])
                if route is None:
                    problems.append(f"fase {k}: {endpoint['id']} no tiene entrada en endpoint_routes")
                    continue
                wanted = expected_route(endpoint, module["name"], migrated, uploads)
                for field, value in wanted.items():
                    if field == "deferred_target" and module["name"] not in migrated and route.get(field) in (None, value):
                        continue  # antes de migrar el módulo, el diseño no fija si el destino diferido ya se registra
                    if route.get(field) != value:
                        problems.append(f"fase {k}: {endpoint['id']}: {field}={route.get(field)!r}; se esperaba {value!r}")
    return problems


def routing_rules_problems(rules: Dict[str, Any], manifest: Dict[str, Any], uploads: bool = False) -> List[str]:
    return (rules_header_problems(rules, manifest, uploads) + rules_phase_problems(rules, manifest)
            + rules_endpoint_listing_problems(rules, manifest) + rules_target_problems(rules, manifest, uploads))


# ---------------------------------------------------------------------------
# Comprobaciones de la plantilla de una fase (R9.1, R10.1 a R10.3, R10.5)
# ---------------------------------------------------------------------------

def destination_problems(template: Dict[str, Any], manifest: Dict[str, Any], k: int, uploads: bool = False) -> List[str]:
    """Cada endpoint tiene exactamente un Method, con el destino y la autorización que le corresponden en la fase k."""
    model = ApiModel(template)
    functions, problems = module_functions(template, manifest)
    migrated = set(migrated_modules(manifest, k))
    authorizers = set(cfn.resources_of_type(template, "AWS::ApiGateway::Authorizer"))
    methods = model.methods()
    claimed: Set[str] = set()

    def authorization_problem(label: str, props: Dict[str, Any], wanted: str) -> Optional[str]:
        kind = props.get("AuthorizationType")
        if kind != wanted:
            return f"{label}: AuthorizationType={kind!r}; se esperaba {wanted!r}"
        if wanted == "CUSTOM":
            ref = (props.get("AuthorizerId") or {}).get("Ref") if isinstance(props.get("AuthorizerId"), dict) else None
            if ref not in authorizers:
                return f"{label}: AuthorizerId={props.get('AuthorizerId')!r} no es el Authorizer de la plantilla"
        return None

    for module in manifest["modules"]:
        for endpoint in module["endpoints"]:
            label = f"{endpoint['id']} ({endpoint['method']} {endpoint['path']})"
            found = find_methods(methods, endpoint)
            if len(found) != 1:
                problems.append(f"{label}: {len(found)} Method(s) en la plantilla; se esperaba exactamente 1")
                continue
            method = found[0]
            claimed.add(method["id"])
            target = model.destination(method["props"], functions)
            wanted = expected_target(endpoint, module["name"], migrated, uploads)
            if target != wanted:
                problems.append(f"{label}: destino {target}; se esperaba {wanted}")
            problem = authorization_problem(label, method["props"], "CUSTOM" if endpoint["auth_required"] else "NONE")
            if problem:
                problems.append(problem)

    catch_all = [m for m in methods if m["http_method"] == "ANY" and m["path"] == "/{proxy+}"]
    if len(catch_all) != 1:
        problems.append(f"catch-all ANY /{{proxy+}}: {len(catch_all)} Method(s); se esperaba 1 hacia el monolito")
    else:
        claimed.add(catch_all[0]["id"])
        if model.destination(catch_all[0]["props"], functions) != "monolith":
            problems.append("catch-all ANY /{proxy+}: no resuelve al monolito")
        problem = authorization_problem("catch-all ANY /{proxy+}", catch_all[0]["props"], "CUSTOM")
        if problem:
            problems.append(problem)
    for method in methods:
        if method["id"] not in claimed and method["http_method"] != "OPTIONS":
            problems.append(f"{method['id']}: Method {method['http_method']} {method['path']} que el manifiesto no lista")
    return problems


def rules_vs_template_problems(rules: Dict[str, Any], template: Dict[str, Any], manifest: Dict[str, Any], k: int) -> List[str]:
    """El destino y la autorización de la plantilla coinciden con `endpoint_routes` de la misma fase."""
    phases = rules.get("phases") or []
    if k >= len(phases) or not isinstance(phases[k].get("endpoint_routes"), list):
        return [f"routing-rules.json no tiene endpoint_routes para la fase {k}"]
    routes = {r.get("endpoint_id"): r for r in phases[k]["endpoint_routes"] if isinstance(r, dict)}
    model = ApiModel(template)
    functions, problems = module_functions(template, manifest)
    methods = model.methods()
    for module in manifest["modules"]:
        for endpoint in module["endpoints"]:
            found, route = find_methods(methods, endpoint), routes.get(endpoint["id"])
            if len(found) != 1 or route is None:
                problems.append(f"{endpoint['id']}: sin Method único o sin entrada en endpoint_routes")
                continue
            target = model.destination(found[0]["props"], functions)
            authorization = found[0]["props"].get("AuthorizationType")
            if target != route.get("target"):
                problems.append(f"{endpoint['id']}: la plantilla resuelve a {target} y routing-rules.json a {route.get('target')}")
            if authorization != route.get("authorization"):
                problems.append(
                    f"{endpoint['id']}: la plantilla usa {authorization} y routing-rules.json {route.get('authorization')}")
    return problems


def function_set_problems(template: Dict[str, Any], manifest: Dict[str, Any], k: int) -> List[str]:
    """Una función por cada módulo migrado hasta la fase k con endpoints `lambda`, y ninguna otra."""
    mapping, problems = module_functions(template, manifest)
    wanted = sorted(m for m in migrated_modules(manifest, k) if m in lambda_modules(manifest))
    got = sorted(mapping.values())
    if got != wanted:
        problems.append(f"funciones por módulo {got}; se esperaban {wanted}")
    return problems


def self_contained_problems(template: Dict[str, Any]) -> List[str]:
    """D-5: la plantilla de la fase trae el API, el VPC Link y el NLB, y importa el authorizer (no lo define)."""
    needed = (
        "AWS::ApiGateway::RestApi", "AWS::ApiGateway::Authorizer", "AWS::ApiGateway::VpcLink",
        "AWS::ElasticLoadBalancingV2::LoadBalancer", "AWS::ApiGateway::Deployment", "AWS::ApiGateway::Stage",
    )
    problems = [f"falta un recurso {kind}" for kind in needed if not cfn.resources_of_type(template, kind)]
    if "taller-AuthorizerFunctionArn" not in cfn.imports(template):
        problems.append("no importa taller-AuthorizerFunctionArn")
    return problems


def invoke_permission_problems(template: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """Cada función de módulo se puede invocar desde este API (`AWS::Lambda::Permission` con SourceArn del API)."""
    mapping, problems = module_functions(template, manifest)
    permissions = cfn.resources_of_type(template, "AWS::Lambda::Permission")
    apis = set(cfn.resources_of_type(template, "AWS::ApiGateway::RestApi"))
    for function_id in sorted(mapping):
        granted = [
            p for p in permissions.values()
            if function_id in referenced_ids((p.get("Properties") or {}).get("FunctionName"))
            and (p.get("Properties") or {}).get("Principal") == "apigateway.amazonaws.com"
            and (p.get("Properties") or {}).get("Action") == "lambda:InvokeFunction"
            and referenced_ids((p.get("Properties") or {}).get("SourceArn")) & apis
        ]
        if not granted:
            problems.append(f"{function_id}: sin AWS::Lambda::Permission para apigateway.amazonaws.com acotado a este API")
    return problems


# ---------------------------------------------------------------------------
# Comprobaciones de las funciones por módulo (R10.1, C03.2, D-7)
# ---------------------------------------------------------------------------

def _function_props(template: Dict[str, Any], function_id: str) -> Dict[str, Any]:
    return template["Resources"][function_id].get("Properties") or {}


def function_parameter_problems(template: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """Runtime, MemorySize, Timeout y Handler son parámetros; CodeUri es un objeto S3 de parámetros (D-7)."""
    params = template.get("Parameters") or {}
    mapping, problems = module_functions(template, manifest)
    if not mapping:
        return problems + ["la plantilla no define ninguna función de módulo (R10.1)"]
    for function_id in sorted(mapping):
        props = _function_props(template, function_id)
        for key in ("Runtime", "MemorySize", "Timeout", "Handler"):
            value = effective(template, props, key)
            if not (isinstance(value, dict) and value.get("Ref") in params):
                problems.append(f"{function_id}: {key} no es un parámetro declarado (valor: {value!r})")
        code = props.get("CodeUri")
        if isinstance(code, dict):
            if not (isinstance(code.get("Bucket"), dict) and code["Bucket"].get("Ref") == "LambdaCodeBucket"
                    and "LambdaCodeBucket" in params):
                problems.append(f"{function_id}: CodeUri.Bucket debe ser el parámetro LambdaCodeBucket")
            if code.get("Key", {}).get("Ref") not in params:
                problems.append(f"{function_id}: el parámetro de CodeUri.Key no está declarado")
    return problems


def function_environment_problems(template: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """Variables de entorno desde parámetros SSM; `JWT_SECRET_KEY` sin valor por defecto; `S3_BUCKET_ADJUNTOS` solo con transformación."""
    params = template.get("Parameters") or {}
    mapping, problems = module_functions(template, manifest)
    if not mapping:
        return problems + ["la plantilla no define ninguna función de módulo (R10.1)"]
    modules = {m["name"]: m for m in manifest["modules"]}
    for function_id, name in sorted(mapping.items()):
        variables = (effective(template, _function_props(template, function_id), "Environment") or {}).get("Variables") or {}
        for variable in ALWAYS_PRESENT_VARIABLES:
            if variable not in variables:
                problems.append(f"{function_id}: falta la variable {variable}")
        for variable, suffix in SSM_PATH_SUFFIX.items():
            ref = variables.get(variable, {}).get("Ref") if isinstance(variables.get(variable), dict) else None
            spec = params.get(ref) or {}
            if not str(spec.get("Type", "")).startswith("AWS::SSM::Parameter::Value<"):
                problems.append(f"{function_id}: {variable} no viene de un parámetro de tipo AWS::SSM::Parameter::Value<...>")
            elif not str(spec.get("Default", "")).endswith(suffix):
                problems.append(f"{function_id}: el parámetro de {variable} no apunta a la ruta SSM de template-ssm.yaml (*{suffix})")
        tokens = json.dumps(variables.get("TOKENS_TABLE"), sort_keys=True)
        if "Fn::ImportValue" not in tokens or "TokenBlacklistTableName" not in tokens:
            problems.append(f"{function_id}: TOKENS_TABLE no importa TokenBlacklistTableName del stack del authorizer")
        secret = variables.get("JWT_SECRET_KEY")
        secret_spec = params.get(secret.get("Ref")) if isinstance(secret, dict) else None
        if not secret_spec or secret_spec.get("NoEcho") is not True or "Default" in secret_spec:
            problems.append(f"{function_id}: JWT_SECRET_KEY debe ser un parámetro NoEcho sin valor por defecto")
        needs_bucket = any(ep["requires_architectural_transformation"] for ep in modules[name]["endpoints"])
        if needs_bucket != ("S3_BUCKET_ADJUNTOS" in variables):
            problems.append(
                f"{function_id}: S3_BUCKET_ADJUNTOS {'falta' if needs_bucket else 'sobra'} "
                f"(el módulo {'tiene' if needs_bucket else 'no tiene'} un endpoint de transformación)")
    return problems


def _allowed_actions(statements: List[dict]) -> Set[str]:
    return {str(a).lower() for s in statements if s.get("Effect") == "Allow" for a in _as_list(s.get("Action"))}


def function_permission_problems(template: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """Permisos mínimos derivados del manifiesto (C03.2): ni más acciones, ni `*`, ni recursos abiertos."""
    mapping, problems = module_functions(template, manifest)
    if not mapping:
        return problems + ["la plantilla no define ninguna función de módulo (R10.1)"]
    modules = {m["name"]: m for m in manifest["modules"]}
    xray_ok = {a.lower() for a in policy.load_iam_allowlist() if a.lower().startswith("xray:")}
    for function_id, name in sorted(mapping.items()):
        endpoints = modules[name]["endpoints"]
        wants_tokens = any(ap.get("code") == "AP-token-blacklist" for ep in endpoints for ap in ep.get("anti_patterns", []))
        wants_s3 = any(ep["requires_architectural_transformation"] for ep in endpoints)
        props = _function_props(template, function_id)
        statements, managed, opaque = function_policies(template, function_id)
        allow = [s for s in statements if s.get("Effect") == "Allow"]
        actions = _allowed_actions(statements)
        if opaque:
            problems.append(f"{function_id}: políticas SAM opacas {opaque}; usar sentencias explícitas para poder verificar el mínimo privilegio")
        if "secretsmanager:getsecretvalue" not in actions:
            problems.append(f"{function_id}: falta secretsmanager:GetSecretValue sobre el secreto de la base")
        want_ddb = {"dynamodb:getitem", "dynamodb:putitem"} if wants_tokens else set()
        if {a for a in actions if a.startswith("dynamodb:")} != want_ddb:
            problems.append(f"{function_id}: acciones de DynamoDB {sorted(a for a in actions if a.startswith('dynamodb:'))}; "
                            f"se esperaban {sorted(want_ddb)} (el módulo {'tiene' if wants_tokens else 'no tiene'} AP-token-blacklist)")
        want_s3 = {"s3:putobject"} if wants_s3 else set()
        if {a for a in actions if a.startswith("s3:")} != want_s3:
            problems.append(f"{function_id}: acciones de S3 {sorted(a for a in actions if a.startswith('s3:'))}; "
                            f"se esperaban {sorted(want_s3)} (el módulo {'tiene' if wants_s3 else 'no tiene'} un endpoint de transformación)")
        unexpected = sorted(actions - {"secretsmanager:getsecretvalue"} - want_ddb - want_s3 - xray_ok)
        if unexpected:
            problems.append(f"{function_id}: acciones que el manifiesto no justifica: {unexpected}")
        secret_ref = ((effective(template, props, "Environment") or {}).get("Variables") or {}).get("DB_SECRET_ARN")
        secret_param = secret_ref.get("Ref") if isinstance(secret_ref, dict) else None
        for statement in allow:
            names = {str(a).lower() for a in _as_list(statement.get("Action"))}
            resource = json.dumps(statement.get("Resource"), sort_keys=True)
            if "secretsmanager:getsecretvalue" in names and (not secret_param or secret_param not in referenced_ids(statement.get("Resource"))):
                problems.append(f"{function_id}: GetSecretValue no está acotado al parámetro DB_SECRET_ARN ({resource})")
            if "s3:putobject" in names and ("/*" not in resource or resource == '"*"'):
                problems.append(f"{function_id}: s3:PutObject debe acotarse a <bucket>/* ({resource})")
        problems.extend(f"{function_id}: {finding}" for finding in policy.wildcard_iam_resources({"Statement": statements}))
        if props.get("Role") is not None:
            text = " ".join(managed)
            if "AWSLambdaBasicExecutionRole" not in text:
                problems.append(f"{function_id}: con Role propio falta AWSLambdaBasicExecutionRole")
            if not ("AWSXRayDaemonWriteAccess" in text or "AWSXrayWriteOnlyAccess" in text or {"xray:puttracesegments", "xray:puttelemetryrecords"} <= actions):
                problems.append(f"{function_id}: con Role propio faltan los permisos de X-Ray (AWSXRayDaemonWriteAccess)")
    return problems


_CONDITIONAL = "<condicional>"


def _prune_conditional(node: Any, conditions: Set[str]) -> Any:
    """Copia del fragmento sin las ramas `Fn::If` cuya condición deriva de `AttachToVpc`."""
    if isinstance(node, dict):
        if len(node) == 1 and isinstance(node.get("Fn::If"), list) and node["Fn::If"][0] in conditions:
            return _CONDITIONAL
        return {key: _prune_conditional(value, conditions) for key, value in node.items()}
    if isinstance(node, list):
        return [_prune_conditional(value, conditions) for value in node]
    return node


def function_vpc_problems(template: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    """`VpcConfig` y el permiso de interfaces de red solo con `AttachToVpc = true` (C03.2)."""
    mapping, problems = module_functions(template, manifest)
    if not mapping:
        return problems + ["la plantilla no define ninguna función de módulo (R10.1)"]
    if "AttachToVpc" not in (template.get("Parameters") or {}):
        problems.append("la plantilla no declara el parámetro AttachToVpc")
    conditions = {n for n, c in (template.get("Conditions") or {}).items() if "AttachToVpc" in referenced_ids(c)}
    if not conditions:
        problems.append("ninguna condición de la plantilla deriva de AttachToVpc")
    imports = cfn.imports(template)
    for function_id in sorted(mapping):
        props = _function_props(template, function_id)
        vpc = props.get("VpcConfig")
        if not (isinstance(vpc, dict) and isinstance(vpc.get("Fn::If"), list) and len(vpc["Fn::If"]) == 3
                and vpc["Fn::If"][0] in conditions and vpc["Fn::If"][2] == {"Ref": "AWS::NoValue"}):
            problems.append(f"{function_id}: VpcConfig no es un Fn::If sobre una condición de AttachToVpc con AWS::NoValue en la rama falsa")
        scope = {"function": props, "role": [
            template["Resources"][r].get("Properties")
            for r in referenced_ids(props.get("Role")) if (template["Resources"].get(r) or {}).get("Type") == "AWS::IAM::Role"]}
        text = json.dumps(_prune_conditional(scope, conditions), sort_keys=True, default=str)
        if "AWSLambdaVPCAccessExecutionRole" in text or "ec2:" in text.lower():
            problems.append(f"{function_id}: concede permisos de VPC sin condicionarlos a AttachToVpc")
    for name in ("taller-PrivateSubnet1", "taller-PrivateSubnet2", "taller-LambdaSG"):
        if name not in imports:
            problems.append(f"la plantilla no importa {name} del Skill 02 para la VPC de las funciones")
    return problems


# ---------------------------------------------------------------------------
# Trazado X-Ray y ajustes de la etapa (R10.5; decisiones B y C del orquestador)
# ---------------------------------------------------------------------------

def tracing_problems(template: Dict[str, Any]) -> List[str]:
    return [
        f"{function_id}: Tracing={effective(template, resource.get('Properties') or {}, 'Tracing')!r}; se esperaba 'Active'"
        for function_id, resource in serverless_functions(template).items()
        if effective(template, resource.get("Properties") or {}, "Tracing") != "Active"
    ]


def xray_action_problems(template: Dict[str, Any]) -> List[str]:
    """Las acciones de X-Ray de los roles son solo las que no admiten permisos a nivel de recurso (lista versionada)."""
    allowed = {a.lower() for a in policy.load_iam_allowlist() if a.lower().startswith("xray:")}
    problems = []
    for function_id in serverless_functions(template):
        statements, _managed, _opaque = function_policies(template, function_id)
        extra = sorted(a for a in _allowed_actions(statements) if a.startswith("xray:") and a not in allowed)
        if extra:
            problems.append(f"{function_id}: acciones de X-Ray fuera de {sorted(allowed)}: {extra}")
    return problems


def stage_tracing_problems(template: Dict[str, Any]) -> List[str]:
    stages = cfn.resources_of_type(template, "AWS::ApiGateway::Stage")
    if not stages:
        return ["la plantilla no define ninguna etapa (AWS::ApiGateway::Stage)"]
    return [f"{stage_id}: TracingEnabled={(s.get('Properties') or {}).get('TracingEnabled')!r}; se esperaba true"
            for stage_id, s in stages.items() if (s.get("Properties") or {}).get("TracingEnabled") is not True]


def _method_settings(template: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    return [
        (stage_id, setting)
        for stage_id, stage in cfn.resources_of_type(template, "AWS::ApiGateway::Stage").items()
        for setting in _as_list((stage.get("Properties") or {}).get("MethodSettings"))
    ]


def data_trace_problems(template: Dict[str, Any]) -> List[str]:
    return [f"{stage_id}: DataTraceEnabled={s['DataTraceEnabled']!r} registra cuerpos completos (incluida la contraseña del login)"
            for stage_id, s in _method_settings(template) if s.get("DataTraceEnabled") not in (None, False)]


def execution_logging_problems(template: Dict[str, Any]) -> List[str]:
    return [f"{stage_id}: LoggingLevel={s['LoggingLevel']!r} exige el rol de CloudWatch Logs de la cuenta (`aws apigateway get-account` no lo trae)"
            for stage_id, s in _method_settings(template) if str(s.get("LoggingLevel", "OFF")).upper() in ("INFO", "ERROR")]


def account_resource_problems(template: Dict[str, Any]) -> List[str]:
    return [f"{resource_id}: AWS::ApiGateway::Account modifica la configuración de toda la cuenta"
            for resource_id in cfn.resources_of_type(template, "AWS::ApiGateway::Account")]


_DEPLOYMENT_ID = re.compile(r"ApiDeployment[0-9a-f]{8}")


def deployment_problems(template: Dict[str, Any]) -> List[str]:
    """D-4: `ApiDeployment<hash8>`, referenciado por la etapa y dependiente de todos los Method de la plantilla."""
    deployments = cfn.resources_of_type(template, "AWS::ApiGateway::Deployment")
    if len(deployments) != 1:
        return [f"{len(deployments)} recursos AWS::ApiGateway::Deployment; se esperaba 1"]
    ((deployment_id, deployment),) = deployments.items()
    problems = []
    if not _DEPLOYMENT_ID.fullmatch(deployment_id):
        problems.append(f"id lógico {deployment_id!r}; se esperaba ApiDeployment<hash8> (8 caracteres hexadecimales)")
    for stage_id, stage in cfn.resources_of_type(template, "AWS::ApiGateway::Stage").items():
        if (stage.get("Properties") or {}).get("DeploymentId") != {"Ref": deployment_id}:
            problems.append(f"{stage_id}: DeploymentId no referencia {deployment_id}")
    missing = sorted(set(cfn.resources_of_type(template, "AWS::ApiGateway::Method")) - set(_as_list(deployment.get("DependsOn"))))
    if missing:
        problems.append(f"{deployment_id}: no depende de los Method {missing[:4]}")
    return problems


def deployment_id(template: Dict[str, Any]) -> str:
    return next(iter(cfn.resources_of_type(template, "AWS::ApiGateway::Deployment")), "")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def phase_paths(generated) -> Dict[int, Path]:
    return {k: generated / phase_template_name(k) for k in PHASES}


@pytest.fixture(scope="module")
def phase_templates(phase_paths) -> Dict[int, Optional[Dict[str, Any]]]:
    return {k: (cfn.load_template(path) if path.is_file() else None) for k, path in phase_paths.items()}


@pytest.fixture(scope="module")
def lint_errors_by_phase(phase_paths) -> Dict[int, Optional[List[str]]]:
    existing = {k: path for k, path in phase_paths.items() if path.is_file()}
    with ThreadPoolExecutor(max_workers=max(1, len(existing))) as pool:
        results = dict(zip(existing, pool.map(cfn.lint_errors, existing.values())))
    return {k: results.get(k) for k in phase_paths}


def _sam_validate(template: Path) -> Tuple[int, str]:
    """`sam validate --lint` sobre la plantilla local: sin credenciales, sin telemetría ni metadatos de EC2."""
    proc = subprocess.run(
        [SAM, "validate", "--lint", "-t", str(template)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(template.parent),
        env=child_env({"SAM_CLI_TELEMETRY": "0", "AWS_EC2_METADATA_DISABLED": "true"}), timeout=300,
    )
    return proc.returncode, (proc.stdout + proc.stderr).strip()


@pytest.fixture(scope="module")
def sam_results(phase_paths) -> Dict[int, Optional[Tuple[int, str]]]:
    existing = {k: path for k, path in phase_paths.items() if path.is_file()}
    if SAM is None or not existing:
        return {k: None for k in phase_paths}
    with ThreadPoolExecutor(max_workers=len(existing)) as pool:
        results = dict(zip(existing, pool.map(_sam_validate, existing.values())))
    return {k: results.get(k) for k in phase_paths}


@pytest.fixture(scope="module")
def rules(generated) -> Dict[str, Any]:
    return json.loads((generated / "routing-rules.json").read_text(encoding="utf-8-sig"))


def _require_template(templates: Dict[int, Optional[Dict[str, Any]]], k: int) -> Dict[str, Any]:
    template = templates[k]
    assert template is not None, (
        f"El generador no creó {phase_template_name(k)}: la fase {k} no tiene plantilla de API "
        f"(las fases 1 a N solo existen como datos en routing-rules.json, H-2)")
    return template


def _existing_api_templates(phase_templates) -> Dict[str, Dict[str, Any]]:
    return {phase_template_name(k): t for k, t in phase_templates.items() if t is not None}


# ---------------------------------------------------------------------------
# routing-rules.json: contrato aditivo 1.1.0 (R10.3)
# ---------------------------------------------------------------------------

def test_routing_rules_declare_version_1_1_0_and_the_uploads_integration(rules, manifest):
    """**Validates: Requirements 10.3**"""
    problems = rules_header_problems(rules, manifest)
    assert not problems, _report(problems)


def test_routing_rules_list_every_endpoint_once_per_phase_with_the_documented_fields(rules, manifest):
    """
    `endpoint_routes` lleva `endpoint_id`, `module`, `method`, `path`, `target`, `integration_type`,
    `authorization` y `deferred_target`, una vez por endpoint del manifiesto y fase (la lista 1.0.0 `routes` se conserva).

    **Validates: Requirements 10.3**
    """
    problems = rules_endpoint_listing_problems(rules, manifest)
    assert not problems, _report(problems)


def test_routing_rules_send_each_endpoint_to_exactly_one_target_and_follow_auth_required(rules, manifest):
    """
    `target` es `monolith`, `lambda:<modulo>` o `lambda:uploads`; `authorization` es `NONE` si y solo si
    `auth_required` es falso; los endpoints `fargate` y `app_runner` quedan en el monolito con su `deferred_target`.

    **Validates: Requirements 9.1, 10.3**
    """
    problems = rules_target_problems(rules, manifest)
    assert not problems, _report(problems)


def test_routing_rules_list_the_migrated_modules_and_the_catch_all_of_each_phase(rules, manifest):
    """**Validates: Requirements 10.2, 10.3**"""
    problems = rules_phase_problems(rules, manifest)
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# Una plantilla de API por fase (R10.2, R10.6)
# ---------------------------------------------------------------------------

def test_generator_writes_one_api_template_per_phase(phase_paths):
    """
    La fase 0 es `template-api-gateway.yaml` y las fases 1 a N son `phases/template-api-phase-<k>.yaml`.

    **Validates: Requirements 10.2**
    """
    missing = [phase_template_name(k) for k, path in phase_paths.items() if not path.is_file()]
    assert not missing, f"El generador no creó {len(missing)} de {len(phase_paths)} plantillas de fase: {missing}"


@pytest.mark.parametrize("k", PHASES)
def test_phase_template_has_no_cfn_lint_errors(lint_errors_by_phase, k):
    """**Validates: Requirements 10.2**"""
    errors = lint_errors_by_phase[k]
    assert errors is not None, f"El generador no creó {phase_template_name(k)}"
    assert errors == []


@pytest.mark.skipif(SAM is None, reason=SAM_MISSING_REASON)
@pytest.mark.parametrize("k", PHASES)
def test_sam_validate_lint_passes_on_each_phase(sam_results, k):
    """**Validates: Requirements 10.6**"""
    result = sam_results[k]
    assert result is not None, f"El generador no creó {phase_template_name(k)}"
    code, output = result
    assert code == 0, f"sam validate --lint terminó con código {code} sobre {phase_template_name(k)}:\n{output[-900:]}"


@pytest.mark.parametrize("k", PHASES)
def test_phase_template_is_self_contained(phase_templates, k):
    """
    D-5: cada plantilla de fase trae el API, el VPC Link y el NLB al monolito, e importa el authorizer.

    **Validates: Requirements 10.2**
    """
    problems = self_contained_problems(_require_template(phase_templates, k))
    assert not problems, _report(problems)


@pytest.mark.parametrize("k", PHASES)
def test_phase_template_defines_only_the_functions_of_the_migrated_modules(phase_templates, manifest, k):
    """
    Los módulos migrados hasta la fase k tienen su función y los demás no (R10.2); la fase 0 no define ninguna.

    **Validates: Requirements 10.1, 10.2**
    """
    problems = function_set_problems(_require_template(phase_templates, k), manifest, k)
    assert not problems, _report(problems)


@pytest.mark.parametrize("k", PHASES)
def test_phase_template_resolves_every_endpoint_to_its_manifest_destination(phase_templates, manifest, k):
    """
    Exactamente un Method por endpoint del manifiesto: módulos migrados hasta k a su función, los demás al monolito, y
    `AuthorizationType` `NONE` si y solo si `auth_required` es falso. Más el catch-all `{proxy+}` al monolito con
    authorizer y ningún Method que el manifiesto no liste.

    **Validates: Requirements 9.1, 10.2, 10.3**
    """
    problems = destination_problems(_require_template(phase_templates, k), manifest, k)
    assert not problems, _report(problems)


@pytest.mark.parametrize("k", PHASES)
def test_phase_template_destinations_match_routing_rules(phase_templates, rules, manifest, k):
    """**Validates: Requirements 10.3**"""
    problems = rules_vs_template_problems(rules, _require_template(phase_templates, k), manifest, k)
    assert not problems, _report(problems)


@pytest.mark.parametrize("k", FUNCTION_PHASES)
def test_every_module_function_can_be_invoked_by_this_api(phase_templates, manifest, k):
    """**Validates: Requirements 10.1, 10.2**"""
    problems = invoke_permission_problems(_require_template(phase_templates, k), manifest)
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# Función Lambda por módulo (R10.1, C03.2, D-7): se comprueba en la plantilla de la última fase
# ---------------------------------------------------------------------------

def test_module_functions_take_runtime_memory_timeout_handler_and_code_location_as_parameters(phase_templates, manifest):
    """
    Un `AWS::Serverless::Function` por módulo con endpoints `lambda`: `Runtime`, `MemorySize`, `Timeout` y `Handler`
    son parámetros y `CodeUri` es un objeto S3 con `LambdaCodeBucket` y `<Modulo>CodeKey` (el Skill no empaqueta handlers).

    **Validates: Requirements 10.1**
    """
    problems = function_parameter_problems(_require_template(phase_templates, LAST_PHASE), manifest)
    assert not problems, _report(problems)


def test_module_functions_read_their_configuration_from_ssm_parameters(phase_templates, manifest):
    """
    `DB_PROXY_ENDPOINT`, `DB_NAME` y `DB_SECRET_ARN` salen de parámetros SSM con las rutas de `template-ssm.yaml`;
    `JWT_SECRET_KEY` es un parámetro `NoEcho` sin valor por defecto; `S3_BUCKET_ADJUNTOS` solo con transformación.

    **Validates: Requirements 10.1**
    """
    problems = function_environment_problems(_require_template(phase_templates, LAST_PHASE), manifest)
    assert not problems, _report(problems)


def test_module_function_roles_grant_only_the_permissions_the_manifest_requires(phase_templates, manifest):
    """
    GetSecretValue sobre el secreto; GetItem y PutItem solo en módulos con `AP-token-blacklist`; PutObject sobre
    `<bucket>/*` solo con transformación; ningún `Resource: '*'` fuera de la lista versionada ni acciones con comodín.

    **Validates: Requirements 10.1, 28.3**
    """
    problems = function_permission_problems(_require_template(phase_templates, LAST_PHASE), manifest)
    assert not problems, _report(problems)


def test_module_functions_attach_to_the_vpc_only_when_asked(phase_templates, manifest):
    """
    `VpcConfig` y los permisos de interfaces de red solo con el parámetro `AttachToVpc = true`, con subredes y
    grupo de seguridad importados de la VPC del Skill 02.

    **Validates: Requirements 10.1**
    """
    problems = function_vpc_problems(_require_template(phase_templates, LAST_PHASE), manifest)
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# Trazado X-Ray (R10.5) y etapa del API (decisiones B y C)
# ---------------------------------------------------------------------------

def test_every_api_stage_enables_xray_tracing(phase_templates):
    """**Validates: Requirements 10.5**"""
    templates = _existing_api_templates(phase_templates)
    assert templates, "No hay ninguna plantilla de API generada"
    problems = [f"{name}: {p}" for name, t in templates.items() for p in stage_tracing_problems(t)]
    assert not problems, _report(problems)


def test_every_generated_function_traces_with_xray(generated, phase_templates):
    """
    `Tracing: Active` (o `Globals.Function.Tracing`) en la función del authorizer y en las de los módulos. Hoy el
    authorizer no lo declara (V1).

    **Validates: Requirements 10.1, 10.5**
    """
    templates = {"template-authorizer.yaml": cfn.load_template(generated / "template-authorizer.yaml")}
    templates.update(_existing_api_templates(phase_templates))
    problems = [f"{name}: {p}" for name, t in templates.items() for p in tracing_problems(t)]
    assert not problems, _report(problems)


def test_function_roles_include_only_the_resource_free_xray_actions(generated, phase_templates):
    """
    Los roles solo concederían las acciones de X-Ray sin permisos a nivel de recurso de `iam_no_resource_level.json`
    (`xray:PutTraceSegments` y `xray:PutTelemetryRecords`), nunca `xray:*` ni lecturas.

    **Validates: Requirements 10.5, 28.3**
    """
    templates = {"template-authorizer.yaml": cfn.load_template(generated / "template-authorizer.yaml")}
    templates.update(_existing_api_templates(phase_templates))
    problems = [f"{name}: {p}" for name, t in templates.items() for p in xray_action_problems(t)]
    assert not problems, _report(problems)


def test_api_stages_do_not_log_request_and_response_bodies(phase_templates):
    """
    `DataTraceEnabled: true` registra los cuerpos completos de peticiones y respuestas, incluida la contraseña del login.

    **Validates: Requirements 10.5**
    """
    templates = _existing_api_templates(phase_templates)
    assert templates, "No hay ninguna plantilla de API generada"
    problems = [f"{name}: {p}" for name, t in templates.items() for p in data_trace_problems(t)]
    assert not problems, _report(problems)


def test_api_stages_do_not_enable_execution_logging_without_the_account_role(phase_templates):
    """
    `LoggingLevel` `INFO` o `ERROR` exige el rol de CloudWatch Logs de la cuenta (`aws apigateway get-account` no lo
    trae en la cuenta de evaluación) y la creación de la etapa fallaría; el Skill no lo asume.

    **Validates: Requirements 10.5**
    """
    templates = _existing_api_templates(phase_templates)
    assert templates, "No hay ninguna plantilla de API generada"
    problems = [f"{name}: {p}" for name, t in templates.items() for p in execution_logging_problems(t)]
    assert not problems, _report(problems)


def test_templates_do_not_create_the_account_wide_cloudwatch_role(generated, phase_templates):
    """`AWS::ApiGateway::Account` cambia la configuración de toda la cuenta: fuera del alcance del Skill."""
    templates = {"template-authorizer.yaml": cfn.load_template(generated / "template-authorizer.yaml")}
    templates.update(_existing_api_templates(phase_templates))
    problems = [f"{name}: {p}" for name, t in templates.items() for p in account_resource_problems(t)]
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# Despliegue por fase (D-4)
# ---------------------------------------------------------------------------

def test_every_phase_deploys_through_a_hashed_deployment_that_depends_on_all_its_methods(phase_templates):
    """
    El id lógico es `ApiDeployment<hash8>`, la etapa lo referencia y depende de todos los Method de la plantilla, de
    modo que cada fase fuerce un despliegue nuevo del stage.

    **Validates: Requirements 10.2, 10.4**
    """
    templates = _existing_api_templates(phase_templates)
    assert templates, "No hay ninguna plantilla de API generada"
    problems = [f"{name}: {p}" for name, t in templates.items() for p in deployment_problems(t)]
    assert not problems, _report(problems)


def test_deployment_ids_are_stable_between_runs_and_differ_between_phases(tmp_path, manifest_path, phase_templates):
    """**Validates: Requirements 10.4**"""
    again = tmp_path / "again"
    proc = run_generator(manifest_path, again)
    assert proc.returncode == 0, proc.stdout[-600:] + proc.stderr[-600:]
    first = {k: deployment_id(t) for k, t in phase_templates.items() if t is not None}
    second = {k: deployment_id(cfn.load_template(again / phase_template_name(k)))
              for k in PHASES if (again / phase_template_name(k)).is_file()}
    assert first == second, f"el id del despliegue cambia entre dos ejecuciones: {first} frente a {second}"
    assert all(_DEPLOYMENT_ID.fullmatch(i) for i in first.values()), f"ids sin hash de 8 caracteres hexadecimales: {first}"
    assert len(set(first.values())) == len(PHASES), f"las fases deben tener ids distintos entre sí: {first}"


# ---------------------------------------------------------------------------
# --uploads-integration uploads (D-6)
# ---------------------------------------------------------------------------

def test_uploads_integration_option_routes_the_attachment_endpoint_to_the_uploads_function(tmp_path, manifest_path, manifest):
    """
    Con `--uploads-integration uploads`, el endpoint con `requires_architectural_transformation` de un módulo migrado
    resuelve a la función de uploads (parámetro `UploadsFunctionArn`) en la plantilla y en `routing-rules.json`.

    **Validates: Requirements 10.3**
    """
    out = tmp_path / "uploads"
    proc = run_generator(manifest_path, out, "--uploads-integration", "uploads")
    assert proc.returncode == 0, f"código {proc.returncode}: {(proc.stdout + proc.stderr)[-500:]}"
    problems = phase_problems_from_output(out, manifest, uploads=True)
    last = cfn.load_template(out / phase_template_name(LAST_PHASE)) if (out / phase_template_name(LAST_PHASE)).is_file() else {}
    if "UploadsFunctionArn" not in (last.get("Parameters") or {}):
        problems.append("la plantilla de la última fase no declara el parámetro UploadsFunctionArn")
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# Property 18
# ---------------------------------------------------------------------------

def phase_problems_from_output(out: Path, manifest: Dict[str, Any], uploads: bool = False) -> List[str]:
    """routing-rules.json y las plantillas de las fases 0 a N de una salida del generador."""
    rules_path = out / "routing-rules.json"
    if not rules_path.is_file():
        return ["el generador no creó routing-rules.json"]
    rules = json.loads(rules_path.read_text(encoding="utf-8-sig"))
    problems = routing_rules_problems(rules, manifest, uploads)
    for k in range(len(manifest["migration_sequence"]) + 1):
        path = out / phase_template_name(k)
        if not path.is_file():
            problems.append(f"fase {k}: el generador no creó {phase_template_name(k)}")
            continue
        template = cfn.load_template(path)
        problems += [f"fase {k}: {p}" for p in destination_problems(template, manifest, k, uploads)]
        problems += [f"fase {k}: {p}" for p in rules_vs_template_problems(rules, template, manifest, k)]
    return problems


# max_examples=12: cada ejemplo ejecuta el generador y lee hasta cuatro plantillas. Sin la fase de reducción:
# reducir un contraejemplo repetiría ese costo cientos de veces y el mensaje de fallo ya nombra la fase y el endpoint.
_PROPERTY_18_SETTINGS = settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much],
    phases=(Phase.explicit, Phase.reuse, Phase.generate),
)


@_PROPERTY_18_SETTINGS
@given(manifest=manifests(max_modules=3, max_endpoints=3))
def _check_property_18(manifest):
    names = [m["name"] for m in manifest["modules"]]
    # Dos módulos cuyos nombres solo difieren en signos darían el mismo identificador lógico de CloudFormation.
    assume(len({module_key(n) for n in names}) == len(names))
    with tempfile.TemporaryDirectory(prefix="s03-property18-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        manifest_path = work / "manifest.json"
        manifest_path.write_bytes(manifest_bytes(manifest))
        proc = run_generator(manifest_path, work / "out")
        assert proc.returncode == 0, f"el generador terminó con código {proc.returncode}: {(proc.stdout + proc.stderr)[-500:]}"
        problems = phase_problems_from_output(work / "out", manifest)
        assert not problems, (
            f"Con un manifiesto de {len(manifest['modules'])} módulo(s) {names} y {len(manifest['migration_sequence'])} "
            f"fase(s): " + _report(problems))


def test_property_18_routing_and_authorization_follow_the_manifest_in_every_phase():
    """
    **Property 18: El enrutamiento y la autorización son consistentes con el manifiesto en cada fase**

    Para todo endpoint y fase 0 a N de manifiestos de `manifests()`, el endpoint resuelve a exactamente un destino
    (monolito, función de módulo o función de uploads) que coincide con `routing-rules.json`, y su tipo de
    autorización es `NONE` si y solo si `auth_required` es falso.

    **Validates: Requirements 9.1, 10.3**
    """
    _check_property_18()


# ---------------------------------------------------------------------------
# Comprobación de las comprobaciones: una plantilla de fase de muestra, conforme, y variantes rotas
# ---------------------------------------------------------------------------

def _sample_endpoint(module: str, name: str, method: str, path: str, auth: bool, tokens: bool = False, transform: bool = False):
    return {
        "id": f"{module}.{name}", "method": method, "path": path, "auth_required": auth, "compute_target": "lambda",
        "requires_architectural_transformation": transform,
        "anti_patterns": [{"code": "AP-token-blacklist"}] if tokens else [],
    }


SAMPLE_MANIFEST = {
    "modules": [
        {"name": "auth", "endpoints": [
            _sample_endpoint("auth", "login", "POST", "/api/auth/login", False, tokens=True),
            _sample_endpoint("auth", "perfil", "GET", "/api/auth/me", True, tokens=True)]},
        {"name": "ordenes", "endpoints": [
            _sample_endpoint("ordenes", "adjunto", "POST", "/api/ordenes/adjunto", True, transform=True)]},
        {"name": "clientes", "endpoints": [
            _sample_endpoint("clientes", "listar", "GET", "/api/clientes/", True)]},
    ],
    "migration_sequence": [{"module": "auth"}, {"module": "ordenes"}, {"module": "clientes"}],
}
SAMPLE_PHASE = 2

# Fase 2 del manifiesto de muestra: `auth` y `ordenes` migrados, `clientes` en el monolito. Pasa cfn-lint sin
# hallazgos y `sam validate --lint`; es la forma que las comprobaciones de arriba aceptan, no una plantilla del Skill.
SAMPLE_PHASE_TEMPLATE = r"""
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: Muestra mínima de la plantilla de una fase del API
Parameters:
  EnvironmentName: {Type: String, Default: taller}
  ApiStageName: {Type: String, Default: prod}
  MonolithURL: {Type: String, Default: 'http://internal-monolith.example.local'}
  AttachToVpc: {Type: String, Default: 'false', AllowedValues: ['true', 'false']}
  FunctionRuntime: {Type: String, Default: python3.11}
  FunctionMemorySize: {Type: Number, Default: 256}
  FunctionTimeout: {Type: Number, Default: 30}
  FunctionHandler: {Type: String, Default: lambda_function.lambda_handler}
  LambdaCodeBucket: {Type: String}
  AuthCodeKey: {Type: String}
  OrdenesCodeKey: {Type: String}
  JWTSecretKey: {Type: String, NoEcho: true}
  AttachmentsBucketName: {Type: String}
  DBProxyEndpoint: {Type: 'AWS::SSM::Parameter::Value<String>', Default: /taller/db/proxy-endpoint}
  DBName: {Type: 'AWS::SSM::Parameter::Value<String>', Default: /taller/db/name}
  DBSecretArn: {Type: 'AWS::SSM::Parameter::Value<String>', Default: /taller/db/secret-arn}
Conditions:
  AttachToVpcCondition: !Equals [!Ref AttachToVpc, 'true']
Resources:
  RestAPI:
    Type: AWS::ApiGateway::RestApi
    Properties:
      Name: !Sub '${EnvironmentName}-api'
      EndpointConfiguration: {Types: [REGIONAL]}
  Authorizer:
    Type: AWS::ApiGateway::Authorizer
    Properties:
      Name: !Sub '${EnvironmentName}-jwt-authorizer'
      Type: TOKEN
      AuthorizerUri:
        Fn::Sub:
          - 'arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${AuthorizerArn}/invocations'
          - AuthorizerArn:
              Fn::ImportValue: !Sub '${EnvironmentName}-AuthorizerFunctionArn'
      AuthorizerResultTtlInSeconds: 300
      IdentitySource: method.request.header.Authorization
      RestApiId: !Ref RestAPI
  MonolithNLB:
    Type: AWS::ElasticLoadBalancingV2::LoadBalancer
    Properties:
      Name: !Sub '${EnvironmentName}-monolith-nlb'
      Type: network
      Scheme: internal
      Subnets:
        - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
        - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
  VpcLink:
    Type: AWS::ApiGateway::VpcLink
    Properties:
      Name: !Sub '${EnvironmentName}-vpc-link'
      TargetArns: [!Ref MonolithNLB]
  ApiResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !GetAtt RestAPI.RootResourceId, PathPart: api, RestApiId: !Ref RestAPI}
  AuthResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !Ref ApiResource, PathPart: auth, RestApiId: !Ref RestAPI}
  AuthLoginResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !Ref AuthResource, PathPart: login, RestApiId: !Ref RestAPI}
  AuthMeResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !Ref AuthResource, PathPart: me, RestApiId: !Ref RestAPI}
  OrdenesResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !Ref ApiResource, PathPart: ordenes, RestApiId: !Ref RestAPI}
  OrdenesAdjuntoResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !Ref OrdenesResource, PathPart: adjunto, RestApiId: !Ref RestAPI}
  ClientesResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !Ref ApiResource, PathPart: clientes, RestApiId: !Ref RestAPI}
  ProxyResource:
    Type: AWS::ApiGateway::Resource
    Properties: {ParentId: !GetAtt RestAPI.RootResourceId, PathPart: '{proxy+}', RestApiId: !Ref RestAPI}
  AuthLoginMethod:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestAPI
      ResourceId: !Ref AuthLoginResource
      HttpMethod: POST
      AuthorizationType: NONE
      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        Uri: !Sub 'arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${AuthFunction.Arn}/invocations'
  AuthMeMethod:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestAPI
      ResourceId: !Ref AuthMeResource
      HttpMethod: GET
      AuthorizationType: CUSTOM
      AuthorizerId: !Ref Authorizer
      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        Uri: !Sub 'arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${AuthFunction.Arn}/invocations'
  OrdenesAdjuntoMethod:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestAPI
      ResourceId: !Ref OrdenesAdjuntoResource
      HttpMethod: POST
      AuthorizationType: CUSTOM
      AuthorizerId: !Ref Authorizer
      Integration:
        Type: AWS_PROXY
        IntegrationHttpMethod: POST
        Uri: !Sub 'arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${OrdenesFunction.Arn}/invocations'
  ClientesListMethod:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestAPI
      ResourceId: !Ref ClientesResource
      HttpMethod: GET
      AuthorizationType: CUSTOM
      AuthorizerId: !Ref Authorizer
      Integration:
        Type: HTTP_PROXY
        IntegrationHttpMethod: GET
        Uri: !Sub '${MonolithURL}/api/clientes'
        ConnectionType: VPC_LINK
        ConnectionId: !Ref VpcLink
  ProxyMethod:
    Type: AWS::ApiGateway::Method
    Properties:
      RestApiId: !Ref RestAPI
      ResourceId: !Ref ProxyResource
      HttpMethod: ANY
      AuthorizationType: CUSTOM
      AuthorizerId: !Ref Authorizer
      RequestParameters:
        method.request.path.proxy: true
      Integration:
        Type: HTTP_PROXY
        IntegrationHttpMethod: ANY
        Uri: !Sub '${MonolithURL}/{proxy}'
        ConnectionType: VPC_LINK
        ConnectionId: !Ref VpcLink
        RequestParameters:
          integration.request.path.proxy: method.request.path.proxy
  AuthFunction:
    Type: AWS::Serverless::Function
    Properties:
      Runtime: !Ref FunctionRuntime
      MemorySize: !Ref FunctionMemorySize
      Timeout: !Ref FunctionTimeout
      Handler: !Ref FunctionHandler
      CodeUri: {Bucket: !Ref LambdaCodeBucket, Key: !Ref AuthCodeKey}
      Tracing: Active
      Environment:
        Variables:
          ENVIRONMENT: !Ref EnvironmentName
          TOKENS_TABLE:
            Fn::ImportValue: !Sub '${EnvironmentName}-TokenBlacklistTableName'
          DB_PROXY_ENDPOINT: !Ref DBProxyEndpoint
          DB_NAME: !Ref DBName
          DB_SECRET_ARN: !Ref DBSecretArn
          JWT_SECRET_KEY: !Ref JWTSecretKey
      VpcConfig:
        Fn::If:
          - AttachToVpcCondition
          - SecurityGroupIds:
              - Fn::ImportValue: !Sub '${EnvironmentName}-LambdaSG'
            SubnetIds:
              - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
              - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
          - !Ref AWS::NoValue
      Policies:
        - Version: '2012-10-17'
          Statement:
            - Effect: Allow
              Action: secretsmanager:GetSecretValue
              Resource: !Ref DBSecretArn
            - Effect: Allow
              Action: [dynamodb:GetItem, dynamodb:PutItem]
              Resource:
                Fn::ImportValue: !Sub '${EnvironmentName}-TokenBlacklistTableArn'
  OrdenesFunction:
    Type: AWS::Serverless::Function
    Properties:
      Runtime: !Ref FunctionRuntime
      MemorySize: !Ref FunctionMemorySize
      Timeout: !Ref FunctionTimeout
      Handler: !Ref FunctionHandler
      CodeUri: {Bucket: !Ref LambdaCodeBucket, Key: !Ref OrdenesCodeKey}
      Tracing: Active
      Environment:
        Variables:
          ENVIRONMENT: !Ref EnvironmentName
          TOKENS_TABLE:
            Fn::ImportValue: !Sub '${EnvironmentName}-TokenBlacklistTableName'
          DB_PROXY_ENDPOINT: !Ref DBProxyEndpoint
          DB_NAME: !Ref DBName
          DB_SECRET_ARN: !Ref DBSecretArn
          JWT_SECRET_KEY: !Ref JWTSecretKey
          S3_BUCKET_ADJUNTOS: !Ref AttachmentsBucketName
      VpcConfig:
        Fn::If:
          - AttachToVpcCondition
          - SecurityGroupIds:
              - Fn::ImportValue: !Sub '${EnvironmentName}-LambdaSG'
            SubnetIds:
              - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet1'
              - Fn::ImportValue: !Sub '${EnvironmentName}-PrivateSubnet2'
          - !Ref AWS::NoValue
      Policies:
        - Version: '2012-10-17'
          Statement:
            - Effect: Allow
              Action: secretsmanager:GetSecretValue
              Resource: !Ref DBSecretArn
            - Effect: Allow
              Action: s3:PutObject
              Resource: !Sub 'arn:${AWS::Partition}:s3:::${AttachmentsBucketName}/*'
  AuthFunctionInvokePermission:
    Type: AWS::Lambda::Permission
    Properties:
      FunctionName: !Ref AuthFunction
      Action: lambda:InvokeFunction
      Principal: apigateway.amazonaws.com
      SourceArn: !Sub 'arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${RestAPI}/*/*/*'
  OrdenesFunctionInvokePermission:
    Type: AWS::Lambda::Permission
    Properties:
      FunctionName: !Ref OrdenesFunction
      Action: lambda:InvokeFunction
      Principal: apigateway.amazonaws.com
      SourceArn: !Sub 'arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${RestAPI}/*/*/*'
  ApiDeployment0a1b2c3d:
    Type: AWS::ApiGateway::Deployment
    DependsOn: [AuthLoginMethod, AuthMeMethod, OrdenesAdjuntoMethod, ClientesListMethod, ProxyMethod]
    Properties:
      RestApiId: !Ref RestAPI
  ApiStage:
    Type: AWS::ApiGateway::Stage
    Properties:
      StageName: !Ref ApiStageName
      RestApiId: !Ref RestAPI
      DeploymentId: !Ref ApiDeployment0a1b2c3d
      TracingEnabled: true
      MethodSettings:
        - {ResourcePath: '/*', HttpMethod: '*', MetricsEnabled: true}
"""


def _sample_template() -> Dict[str, Any]:
    return cfn.load_template_text(SAMPLE_PHASE_TEMPLATE)


def _sample_rules(uploads: bool = False) -> Dict[str, Any]:
    phases = []
    for k in range(len(SAMPLE_MANIFEST["migration_sequence"]) + 1):
        migrated = set(migrated_modules(SAMPLE_MANIFEST, k))
        phases.append({
            "phase": k,
            "migrated_modules": migrated_modules(SAMPLE_MANIFEST, k),
            "endpoint_routes": [
                expected_route(ep, m["name"], migrated, uploads) for m in SAMPLE_MANIFEST["modules"] for ep in m["endpoints"]],
            "catch_all": dict(CATCH_ALL),
        })
    return {"version": "1.1.0", "uploads_integration": "uploads" if uploads else "module", "phases": phases}


def _all_template_problems(template: Dict[str, Any]) -> List[str]:
    manifest, k = SAMPLE_MANIFEST, SAMPLE_PHASE
    return (
        destination_problems(template, manifest, k) + rules_vs_template_problems(_sample_rules(), template, manifest, k)
        + function_set_problems(template, manifest, k) + self_contained_problems(template)
        + invoke_permission_problems(template, manifest) + function_parameter_problems(template, manifest)
        + function_environment_problems(template, manifest) + function_permission_problems(template, manifest)
        + function_vpc_problems(template, manifest) + tracing_problems(template) + xray_action_problems(template)
        + stage_tracing_problems(template) + data_trace_problems(template) + execution_logging_problems(template)
        + account_resource_problems(template) + deployment_problems(template)
    )


def test_the_sample_phase_template_passes_cfn_lint(tmp_path):
    path = tmp_path / "sample.yaml"
    path.write_text(SAMPLE_PHASE_TEMPLATE, encoding="utf-8")
    assert cfn.lint_findings(path) == []


def test_the_checks_accept_a_conforming_phase_template():
    assert _all_template_problems(_sample_template()) == []


def test_the_rules_checks_accept_conforming_routing_rules():
    for uploads in (False, True):
        assert routing_rules_problems(_sample_rules(uploads), SAMPLE_MANIFEST, uploads) == []


def test_the_additive_contract_keeps_every_field_of_the_1_0_0_format(manifest):
    """
    El contrato 1.1.0 se puede satisfacer sin tocar la versión 1.0.0: el documento que `RoutingRulesGenerator` produce
    hoy, más los campos nuevos, cumple las comprobaciones de arriba y conserva intactas las `routes` por prefijo que
    fijan las pruebas de `test_s03_routing_rules.py` (y que lee `experiment/scripts/measure_coverage.py`).
    """
    import generate_strangler as gs

    legacy = gs.RoutingRulesGenerator(manifest).generate()
    rules = copy.deepcopy(legacy)
    rules.update({"version": "1.1.0", "uploads_integration": "module"})
    for k, phase in enumerate(rules["phases"]):
        migrated = set(migrated_modules(manifest, k))
        phase["migrated_modules"] = migrated_modules(manifest, k)
        phase["endpoint_routes"] = [
            expected_route(ep, m["name"], migrated) for m in manifest["modules"] for ep in m["endpoints"]]
        phase["catch_all"] = dict(CATCH_ALL)
    assert routing_rules_problems(rules, manifest) == []
    assert [p["routes"] for p in rules["phases"]] == [p["routes"] for p in legacy["phases"]]


def _drop_tracing(t):
    del t["Resources"]["AuthFunction"]["Properties"]["Tracing"]


def _open_a_protected_route(t):
    t["Resources"]["AuthMeMethod"]["Properties"]["AuthorizationType"] = "NONE"


def _lose_a_route(t):
    del t["Resources"]["ClientesListMethod"]


def _open_the_bucket(t):
    t["Resources"]["OrdenesFunction"]["Properties"]["Policies"][0]["Statement"][1]["Resource"] = "*"


def _route_to_the_wrong_function(t):
    t["Resources"]["OrdenesAdjuntoMethod"]["Properties"]["Integration"]["Uri"] = (
        t["Resources"]["AuthMeMethod"]["Properties"]["Integration"]["Uri"])


def _log_bodies(t):
    t["Resources"]["ApiStage"]["Properties"]["MethodSettings"][0].update({"LoggingLevel": "INFO", "DataTraceEnabled": True})


def _plain_deployment_id(t):
    t["Resources"]["ApiDeployment"] = t["Resources"].pop("ApiDeployment0a1b2c3d")


@pytest.mark.parametrize("mutate", [
    _drop_tracing, _open_a_protected_route, _lose_a_route, _open_the_bucket, _route_to_the_wrong_function,
    _log_bodies, _plain_deployment_id,
])
def test_the_checks_reject_a_broken_phase_template(mutate):
    template = copy.deepcopy(_sample_template())
    mutate(template)
    assert _all_template_problems(template), f"{mutate.__name__}: ninguna comprobación detectó el defecto"
