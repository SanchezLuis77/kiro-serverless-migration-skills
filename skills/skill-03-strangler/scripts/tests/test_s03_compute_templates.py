"""
IaC de Fargate y App Runner (tarea 10.10, rojo): R12.1 a R12.5, con apoyo de R28.1 a R28.3.

Fija, sobre la salida real del generador, lo que `compute_templates.py` (C03.4, tarea 10.18) debe producir. Hoy el
generador ignora `compute_target` y solo escribe las dos plantillas de la fase 0 y el authorizer, de modo que las
pruebas de plantilla fallan porque `compute/template-fargate.yaml` y `compute/template-app-runner.yaml` no existen.

Salida que esperan estas pruebas (design.md, «Skill 03 / Contrato»; los nombres del diseño mandan):

    compute/template-fargate.yaml      solo si el manifiesto tiene endpoints `fargate`
    compute/template-app-runner.yaml   solo si el manifiesto tiene endpoints `app_runner`

Entrada: `fixtures/manifest-three-targets.json`, derivado del manifiesto real del Monolito_Referencia con 2 endpoints
`fargate` (regla `unbounded-loop`), 3 `app_runner` (regla `readonly-public-module`, todo el módulo `servicios`) y 20
`lambda`. El CLI no cambia: el manifiesto entra por `--manifest`.

Contrato que las pruebas fijan (decisiones del orquestador y del diseño):

  * Fargate: clúster ECS, definición de tarea (Fargate, `awsvpc`), servicio Fargate detrás del grupo de destino, grupo
    de destino y grupo de logs al que escribe el contenedor. Los parámetros de red se llaman como las salidas de la
    plantilla de VPC del Skill 02 sin el prefijo del entorno (`PrivateSubnet1`, `PrivateSubnet2`, `LambdaSG`, y
    `VPCId` para el grupo de destino): los nombres se leen de `template-vpc.reference.yaml` con `cfn.exports`.
  * App Runner: `AWS::AppRunner::Service` con `AWS::AppRunner::ObservabilityConfiguration` (trazado `AWSXRAY`)
    activada en el servicio.
  * La imagen y el puerto son parámetros (la imagen sin valor por defecto); ningún secreto va como variable literal.
  * Mínimo privilegio (R12.5, R28.3): el rol de ejecución (en Fargate el `ExecutionRoleArn`; en App Runner el rol de
    acceso, que extrae la imagen, y el rol de instancia, que lee SSM) concede solo `ecr:GetAuthorizationToken`,
    `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` y `ecr:BatchCheckLayerAvailability` (las tres últimas sobre el ARN
    del repositorio), `logs:CreateLogStream` y `logs:PutLogEvents` (Fargate, sobre el grupo de logs de la plantilla) y
    `ssm:GetParameters` sobre los parámetros SSM que la plantilla declara. «Declara» se interpreta como los parámetros SSM
    que la plantilla entrega al servicio en ejecución: `Secrets[].ValueFrom` de ECS y `RuntimeEnvironmentSecrets[].Value`
    de App Runner, que son los que el rol de ejecución debe poder leer. Sin políticas administradas (son opacas y
    amplias), sin `Resource: '*'` fuera de `iam_no_resource_level.json`, sin cuentas ni regiones fijas. Excepción
    documentada: el rol de instancia de App Runner puede conceder `xray:PutTraceSegments` y `xray:PutTelemetryRecords`
    (AWS exige esos permisos en el rol de instancia para que la observabilidad X-Ray de R12.2 funcione).
  * Ampliación de contrato (tarea 10.18, con evidencia de AWS): el rol de acceso de App Runner (`build.apprunner.amazonaws.com`)
    concede además `ecr:DescribeImages`, la quinta acción de la política administrada `AWSAppRunnerServicePolicyForECRAccess`
    (que AWS concede con `Resource: '*'`); aquí es obligatoria y va sobre el ARN concreto del repositorio, sin comodines. El
    rol de ejecución de Fargate conserva sus cuatro acciones de ECR (`AmazonECSTaskExecutionRolePolicy` no incluye
    `ecr:DescribeImages`) y ningún otro rol puede recibirla.

Cada comprobación es una función que devuelve la lista de incumplimientos con una etiqueta (`check_all`). Las pruebas
de la salida real exigen que esas listas estén vacías; la sección final alimenta las mismas funciones con plantillas
de muestra conformes (válidas para cfn-lint y para `sam validate --lint`) y con variantes rotas, para demostrar que un
fallo de las pruebas anteriores se debe al generador y no a una comprobación que pasa en vacío.
"""
import copy
import json
import re
import shutil
import subprocess
import types
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import pytest

from _test_support import cfn, manifest_schema, policy
from _test_support.skill_registry import child_env
from s03_support import MANIFEST, REPO, run_generator

TESTS_DIR = Path(__file__).resolve().parent
FIXTURE = TESTS_DIR / "fixtures" / "manifest-three-targets.json"
VPC_REFERENCE = REPO / "skills" / "skill-02-persistence" / "templates" / "template-vpc.reference.yaml"

COMPUTE_FILES = {"fargate": "compute/template-fargate.yaml", "app_runner": "compute/template-app-runner.yaml"}
TARGETS = tuple(COMPUTE_FILES)
LABEL = {"fargate": "Fargate", "app_runner": "App Runner"}

SAM = shutil.which("sam")
SAM_MISSING_REASON = (
    "SAM CLI no está en el PATH: se omite solo `sam validate --lint` de las plantillas de cómputo (R28.1 lo exige "
    "WHERE SAM_CLI está instalado). cfn-lint y el resto de las comprobaciones sí se ejecutan."
)

#: Hallazgos de cfn-lint que no se pueden evitar al cumplir P-8 (App Runner es un destino pedido por ALC-T).
TOLERATED_LINT_RULES = {
    "W3697": "AWS::AppRunner::* está en modo de mantenimiento desde 2026-03-31 (cfn-lint 1.61.0); no hay alternativa en CloudFormation",
}

NETWORK_NAMES = ("PrivateSubnet1", "PrivateSubnet2", "LambdaSG")

ECR_AUTH = "ecr:getauthorizationtoken"
ECR_PULL = ("ecr:batchchecklayeravailability", "ecr:batchgetimage", "ecr:getdownloadurlforlayer")
ECR_DESCRIBE = "ecr:describeimages"  # solo el rol de acceso de App Runner (`ACCESS_PRINCIPAL`); no Fargate
LOG_WRITE = ("logs:createlogstream", "logs:putlogevents")
SSM_READ = ("ssm:getparameters", "ssm:getparameter")
XRAY_WRITE = ("xray:puttracesegments", "xray:puttelemetryrecords")
ACCESS_PRINCIPAL = "build.apprunner.amazonaws.com"
INSTANCE_PRINCIPAL = "tasks.apprunner.amazonaws.com"

SECRET_NAME = re.compile(r"SECRET|PASSWORD|PASSWD|TOKEN|PRIVATE|API_?KEY|CREDENTIAL|JWT", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Lectura de plantillas y del manifiesto
# ---------------------------------------------------------------------------

def _as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _dig(node: Any, *keys: str) -> Any:
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
    return node


def _props(template: Dict[str, Any], logical_id: str) -> Dict[str, Any]:
    return template["Resources"][logical_id]["Properties"]


def _report(problems: List[str], limit: int = 8) -> str:
    more = f"\n  ... y {len(problems) - limit} más" if len(problems) > limit else ""
    return f"{len(problems)} incumplimiento(s):\n  - " + "\n  - ".join(problems[:limit]) + more


_SUB_VARIABLE = re.compile(r"\$\{([^}!]+)\}")


def _referenced_ids(node: Any) -> Set[str]:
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
            found |= _referenced_ids(extra)
        else:
            for value in node.values():
                found |= _referenced_ids(value)
    elif isinstance(node, list):
        for value in node:
            found |= _referenced_ids(value)
    return found


def _render(node: Any) -> str:
    """Texto canónico de una expresión: `Ref` y `GetAtt` pasan a `${...}` y `Fn::Sub` y `Fn::Join` se expanden."""
    if isinstance(node, str):
        return node
    if isinstance(node, dict) and len(node) == 1:
        (key, value), = node.items()
        if key == "Ref":
            return "${%s}" % value
        if key == "Fn::GetAtt":
            parts = value if isinstance(value, list) else str(value).split(".", 1)
            return "${%s}" % ".".join(parts)
        if key == "Fn::Sub":
            text, extra = (value, {}) if isinstance(value, str) else (value[0], value[1] if len(value) > 1 else {})
            return _SUB_VARIABLE.sub(lambda m: _render(extra[m.group(1)]) if m.group(1) in extra else m.group(0), text)
        if key == "Fn::Join" and isinstance(value, list) and len(value) == 2:
            return str(value[0]).join(_render(item) for item in _as_list(value[1]))
    return json.dumps(node, sort_keys=True)


def _ssm_key(text: str) -> str:
    """Nombre de un parámetro SSM sin barra inicial, tanto si se escribió como ARN como si se escribió como nombre."""
    text = text.replace("${AWS::Partition}", "aws")
    match = re.search(r":parameter(.*)$", text)
    return (match.group(1) if match else text).lstrip("/")


@lru_cache(maxsize=1)
def fixture_manifest() -> Dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def endpoints_of(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [endpoint for module in manifest["modules"] for endpoint in module["endpoints"]]


def count_target(manifest: Dict[str, Any], target: str) -> int:
    return sum(1 for endpoint in endpoints_of(manifest) if endpoint["compute_target"] == target)


def recount_summary(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """`summary` que el Analizador calcularía para los módulos y servicios del manifiesto (I-1 a I-3)."""
    endpoints = endpoints_of(manifest)
    anti = Counter(ap["code"] for e in endpoints for ap in e["anti_patterns"])
    anti.update(ap["code"] for service in manifest["services"] for ap in service["anti_patterns"])
    patterns = Counter(e["recommended_pattern"] for e in endpoints)
    return {
        "total_endpoints": len(endpoints),
        "lambda_candidates": sum(
            1 for e in endpoints if e["compute_target"] == "lambda" and not e["requires_architectural_transformation"]),
        "fargate_candidates": count_target(manifest, "fargate"),
        "app_runner_candidates": count_target(manifest, "app_runner"),
        "requires_transformation": sum(1 for e in endpoints if e["requires_architectural_transformation"]),
        "critical_blockers": sum(1 for e in endpoints for ap in e["anti_patterns"] if ap["severity"] == "critical"),
        "anti_pattern_summary": dict(anti),
        "pattern_summary": {"capas_simples": patterns["capas_simples"], "hexagonal": patterns["hexagonal"]},
    }


def without_target(manifest: Dict[str, Any], target: str) -> Dict[str, Any]:
    """Copia del manifiesto sin los endpoints de `target` (y sin los módulos que se quedan vacíos), con el resumen al día."""
    data = copy.deepcopy(manifest)
    for module in data["modules"]:
        module["endpoints"] = [e for e in module["endpoints"] if e["compute_target"] != target]
        counts = Counter(e["recommended_pattern"] for e in module["endpoints"])
        module["pattern_summary"] = {"capas_simples": counts["capas_simples"], "hexagonal": counts["hexagonal"]}
    data["modules"] = [module for module in data["modules"] if module["endpoints"]]
    kept = {module["name"] for module in data["modules"]}
    steps = [step for step in data["migration_sequence"] if step["module"] in kept]
    data["migration_sequence"] = [
        dict(step, phase=number, prerequisites=[f"Completar Fase {number - 1}"] if number > 1 else [])
        for number, step in enumerate(steps, start=1)
    ]
    data["summary"] = recount_summary(data)
    data["metadata"]["total_endpoints"] = data["summary"]["total_endpoints"]
    return data


@lru_cache(maxsize=1)
def vpc_export_names() -> frozenset:
    """Nombres de las salidas exportadas por la VPC del Skill 02 sin el prefijo del entorno (`taller-LambdaSG` -> `LambdaSG`)."""
    template = cfn.load_template(VPC_REFERENCE)
    prefix = f"{cfn.parameter_defaults(template)['EnvironmentName']}-"
    exported = cfn.exports(template)
    assert exported and all(name.startswith(prefix) for name in exported), exported
    return frozenset(name[len(prefix):] for name in exported)


# ---------------------------------------------------------------------------
# Comprobaciones: cada una devuelve la lista de incumplimientos con su etiqueta
# ---------------------------------------------------------------------------

def structure_problems(template: Dict[str, Any], target: str) -> List[str]:
    """R12.1 (Fargate) y R12.2 (App Runner): los recursos que el requisito nombra y su conexión entre sí."""
    problems: List[str] = []
    if target == "fargate":
        clusters = cfn.resources_of_type(template, "AWS::ECS::Cluster")
        tasks = cfn.resources_of_type(template, "AWS::ECS::TaskDefinition")
        services = cfn.resources_of_type(template, "AWS::ECS::Service")
        groups = cfn.resources_of_type(template, "AWS::ElasticLoadBalancingV2::TargetGroup")
        logs = cfn.resources_of_type(template, "AWS::Logs::LogGroup")
        for type_name, found in (("AWS::ECS::Cluster", clusters), ("AWS::ECS::TaskDefinition", tasks),
                                 ("AWS::ECS::Service", services), ("AWS::ElasticLoadBalancingV2::TargetGroup", groups),
                                 ("AWS::Logs::LogGroup", logs)):
            if not found:
                problems.append(f"estructura: falta un recurso {type_name}")
        for task_id, spec in tasks.items():
            props = spec.get("Properties") or {}
            if "FARGATE" not in _as_list(props.get("RequiresCompatibilities")):
                problems.append(f"estructura: {task_id}: RequiresCompatibilities debe incluir FARGATE")
            if props.get("NetworkMode") != "awsvpc":
                problems.append(f"estructura: {task_id}: NetworkMode debe ser awsvpc (Fargate)")
            for container in _as_list(props.get("ContainerDefinitions")):
                options = _dig(container, "LogConfiguration", "Options")
                if not (_referenced_ids(_dig(options, "awslogs-group")) & set(logs)):
                    problems.append(
                        f"estructura: {task_id}: el contenedor {_dig(container, 'Name')} no escribe en el grupo de logs de "
                        f"la plantilla (LogConfiguration.Options.awslogs-group)")
        for service_id, spec in services.items():
            props = spec.get("Properties") or {}
            strategies = _as_list(props.get("CapacityProviderStrategy"))
            if props.get("LaunchType") != "FARGATE" and not any(
                    _dig(s, "CapacityProvider") in ("FARGATE", "FARGATE_SPOT") for s in strategies):
                problems.append(f"estructura: {service_id}: el servicio debe ser Fargate (LaunchType o CapacityProviderStrategy)")
            if not (_referenced_ids(props.get("Cluster")) & set(clusters)):
                problems.append(f"estructura: {service_id}: Cluster no apunta al clúster de la plantilla")
            if not (_referenced_ids(props.get("TaskDefinition")) & set(tasks)):
                problems.append(f"estructura: {service_id}: TaskDefinition no apunta a la definición de tarea de la plantilla")
            wired = {name for lb in _as_list(props.get("LoadBalancers")) for name in _referenced_ids(_dig(lb, "TargetGroupArn"))}
            if not (wired & set(groups)):
                problems.append(f"estructura: {service_id}: LoadBalancers no registra el servicio en el grupo de destino de la plantilla")
    else:
        services = cfn.resources_of_type(template, "AWS::AppRunner::Service")
        observability = cfn.resources_of_type(template, "AWS::AppRunner::ObservabilityConfiguration")
        if not services:
            problems.append("estructura: falta un recurso AWS::AppRunner::Service")
        if not observability:
            problems.append("estructura: falta un recurso AWS::AppRunner::ObservabilityConfiguration")
        for obs_id, spec in observability.items():
            vendor = _dig(spec.get("Properties"), "TraceConfiguration", "Vendor")
            if vendor != "AWSXRAY":
                problems.append(f"estructura: {obs_id}: TraceConfiguration.Vendor debe ser AWSXRAY (tiene {vendor!r})")
        for service_id, spec in services.items():
            config = _dig(spec.get("Properties"), "ObservabilityConfiguration")
            if _dig(config, "ObservabilityEnabled") not in (True, "true"):
                problems.append(f"estructura: {service_id}: ObservabilityConfiguration.ObservabilityEnabled debe ser true")
            if not (_referenced_ids(_dig(config, "ObservabilityConfigurationArn")) & set(observability)):
                problems.append(f"estructura: {service_id}: el servicio no usa la configuración de observabilidad de la plantilla")
    return problems


def network_problems(template: Dict[str, Any], vpc_names: Iterable[str]) -> List[str]:
    """R12.1: subredes y grupo de seguridad llegan como parámetros con los nombres de las salidas de la VPC del Skill 02."""
    vpc_names = set(vpc_names)
    params = template.get("Parameters") or {}
    problems: List[str] = []
    for name in NETWORK_NAMES:
        if name not in vpc_names:
            problems.append(f"red: la VPC de referencia del Skill 02 no exporta <entorno>-{name} (el contrato no se puede fijar)")
        if name not in params:
            problems.append(f"red: falta el parámetro {name}, que coincide con la salida <entorno>-{name} de la VPC del Skill 02")
        elif "Default" in params[name]:
            problems.append(f"red: el parámetro {name} trae un identificador fijo por defecto ({params[name]['Default']!r})")
    for name, spec in params.items():
        if re.match(r"(List<)?AWS::EC2::", str((spec or {}).get("Type", ""))) and name not in vpc_names:
            problems.append(f"red: el parámetro {name} es un recurso de red que no se llama como una salida de la VPC {sorted(vpc_names)}")
    for service_id, spec in cfn.resources_of_type(template, "AWS::ECS::Service").items():
        used = _referenced_ids(_dig(spec.get("Properties"), "NetworkConfiguration"))
        for name in NETWORK_NAMES:
            if name not in used:
                problems.append(f"red: {service_id}: NetworkConfiguration no usa el parámetro {name}")
    for group_id, spec in cfn.resources_of_type(template, "AWS::ElasticLoadBalancingV2::TargetGroup").items():
        if not (_referenced_ids(_dig(spec.get("Properties"), "VpcId")) & set(params) & vpc_names):
            problems.append(f"red: {group_id}: VpcId debe ser un parámetro con el nombre de una salida de la VPC (VPCId)")
    return problems


def _parameter_ref(node: Any, params: Dict[str, Any]) -> Optional[str]:
    if isinstance(node, dict) and set(node) == {"Ref"} and node["Ref"] in params:
        return node["Ref"]
    return None


def image_and_secret_problems(template: Dict[str, Any], target: str) -> List[str]:
    """Imagen y puerto como parámetros (imagen sin valor por defecto) y ningún secreto como variable literal."""
    params = template.get("Parameters") or {}
    problems: List[str] = []

    def image(where: str, node: Any) -> None:
        name = _parameter_ref(node, params)
        if name is None:
            problems.append(f"parametros: {where}: la imagen debe ser un parámetro de la plantilla, no un valor escrito ({_render(node)!r})")
        elif "Default" in params[name]:
            problems.append(f"parametros: {where}: el parámetro de imagen {name} no debe traer valor por defecto")

    def port(where: str, node: Any) -> None:
        if _parameter_ref(node, params) is None:
            problems.append(f"parametros: {where}: el puerto debe ser un parámetro de la plantilla ({_render(node)!r})")

    def plain_variables(where: str, variables: Any) -> None:
        for item in _as_list(variables):
            name, value = _dig(item, "Name"), _dig(item, "Value")
            if isinstance(name, str) and SECRET_NAME.search(name) and isinstance(value, str) and value:
                problems.append(f"parametros: {where}: la variable {name} lleva un valor literal; un secreto va por Secrets/SSM")

    if target == "fargate":
        for task_id, spec in cfn.resources_of_type(template, "AWS::ECS::TaskDefinition").items():
            for container in _as_list((spec.get("Properties") or {}).get("ContainerDefinitions")):
                where = f"{task_id}/{_dig(container, 'Name')}"
                image(where, _dig(container, "Image"))
                mappings = _as_list(_dig(container, "PortMappings"))
                if not mappings:
                    problems.append(f"parametros: {where}: el contenedor no declara PortMappings")
                for mapping in mappings:
                    port(where, _dig(mapping, "ContainerPort"))
                plain_variables(where, _dig(container, "Environment"))
    else:
        for service_id, spec in cfn.resources_of_type(template, "AWS::AppRunner::Service").items():
            repository = _dig(spec.get("Properties"), "SourceConfiguration", "ImageRepository")
            image(service_id, _dig(repository, "ImageIdentifier"))
            port(service_id, _dig(repository, "ImageConfiguration", "Port"))
            plain_variables(service_id, _dig(repository, "ImageConfiguration", "RuntimeEnvironmentVariables"))
    return problems


def declared_ssm(template: Dict[str, Any]) -> Tuple[Set[str], List[str]]:
    """Parámetros SSM que la plantilla entrega al servicio en ejecución (`Secrets` de ECS y `RuntimeEnvironmentSecrets` de App Runner)."""
    nodes: List[Tuple[str, Any]] = []
    for task_id, spec in cfn.resources_of_type(template, "AWS::ECS::TaskDefinition").items():
        for container in _as_list((spec.get("Properties") or {}).get("ContainerDefinitions")):
            nodes += [(task_id, _dig(secret, "ValueFrom")) for secret in _as_list(_dig(container, "Secrets"))]
    for service_id, spec in cfn.resources_of_type(template, "AWS::AppRunner::Service").items():
        configuration = _dig(spec.get("Properties"), "SourceConfiguration", "ImageRepository", "ImageConfiguration")
        nodes += [(service_id, _dig(secret, "Value")) for secret in _as_list(_dig(configuration, "RuntimeEnvironmentSecrets"))]
    keys: Set[str] = set()
    problems: List[str] = []
    for where, node in nodes:
        text = _render(node)
        if "secretsmanager" in text:
            problems.append(f"permisos: {where}: {text!r} es un secreto de Secrets Manager; el rol de ejecución solo lee parámetros SSM (R12.5)")
        else:
            keys.add(_ssm_key(text))
    return keys, problems


def execution_roles(template: Dict[str, Any], target: str) -> Dict[str, str]:
    """{rol de la plantilla: servicio de AWS que debe asumirlo} para los roles con que el servicio extrae la imagen y lee SSM."""
    resources = template.get("Resources") or {}
    wanted: List[Tuple[Any, str]] = []
    if target == "fargate":
        for spec in cfn.resources_of_type(template, "AWS::ECS::TaskDefinition").values():
            wanted.append((_dig(spec.get("Properties"), "ExecutionRoleArn"), "ecs-tasks.amazonaws.com"))
    else:
        for spec in cfn.resources_of_type(template, "AWS::AppRunner::Service").values():
            props = spec.get("Properties")
            wanted.append((_dig(props, "SourceConfiguration", "AuthenticationConfiguration", "AccessRoleArn"),
                           ACCESS_PRINCIPAL))
            wanted.append((_dig(props, "InstanceConfiguration", "InstanceRoleArn"), INSTANCE_PRINCIPAL))
    roles: Dict[str, str] = {}
    for node, principal in wanted:
        for logical_id in _referenced_ids(node):
            if (resources.get(logical_id) or {}).get("Type") == "AWS::IAM::Role":
                roles[logical_id] = principal
    return roles


def _role_statements(template: Dict[str, Any], role_id: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Sentencias Allow del rol (en línea o de una Policy/ManagedPolicy que lo adjunta) y los motivos de opacidad."""
    resources = template.get("Resources") or {}
    props = resources[role_id].get("Properties") or {}
    documents = [_dig(policy_, "PolicyDocument") for policy_ in _as_list(props.get("Policies"))]
    opaque = []
    if _as_list(props.get("ManagedPolicyArns")):
        opaque.append("usa ManagedPolicyArns (políticas administradas): son opacas y amplias; usar sentencias explícitas")
    for spec in resources.values():
        if spec.get("Type") in ("AWS::IAM::Policy", "AWS::IAM::ManagedPolicy") and \
                role_id in _referenced_ids(_dig(spec.get("Properties"), "Roles")):
            documents.append(_dig(spec.get("Properties"), "PolicyDocument"))
    statements = [st for doc in documents for st in _as_list(_dig(doc, "Statement"))
                  if isinstance(st, dict) and st.get("Effect") == "Allow"]
    return statements, opaque


def _trusted_services(role: Dict[str, Any]) -> Set[str]:
    services: Set[str] = set()
    for statement in _as_list(_dig(role.get("Properties"), "AssumeRolePolicyDocument", "Statement")):
        principal = _dig(statement, "Principal")
        if isinstance(principal, dict):
            services |= {f"{kind}:{value}" if kind != "Service" else str(value)
                         for kind, values in principal.items() for value in _as_list(values)}
        else:
            services.add(str(principal))
    return services


def permission_problems(template: Dict[str, Any], target: str) -> List[str]:
    """R12.5: el rol de ejecución concede solo extracción de imagen, escritura de logs y lectura de los parámetros SSM declarados."""
    resources = template.get("Resources") or {}
    log_groups = set(cfn.resources_of_type(template, "AWS::Logs::LogGroup"))
    declared, problems = declared_ssm(template)
    roles = execution_roles(template, target)
    if not roles:
        problems.append("permisos: el rol de ejecución no es un AWS::IAM::Role de la plantilla (R12.5 exige definirlo y limitarlo)")
    granted: Set[str] = set()
    granted_ssm: Set[str] = set()
    for role_id, principal in roles.items():
        trusted = _trusted_services(resources[role_id])
        if trusted != {principal}:
            problems.append(f"permisos: {role_id}: la relación de confianza debe nombrar solo {principal} (tiene {sorted(trusted)})")
        statements, opaque = _role_statements(template, role_id)
        problems += [f"permisos: {role_id}: {reason}" for reason in opaque]
        for statement in statements:
            if "NotAction" in statement or "NotResource" in statement:
                problems.append(f"permisos: {role_id}: NotAction/NotResource concede más de lo que enumera")
                continue
            nodes = _as_list(statement.get("Resource"))
            for action in _as_list(statement.get("Action")):
                key, where = str(action).lower(), f"{role_id}: {action}"
                if key == ECR_AUTH:
                    granted.add(key)
                elif key in ECR_PULL or (key == ECR_DESCRIBE and target == "app_runner" and principal == ACCESS_PRINCIPAL):
                    granted.add(key)
                    if not nodes or any("*" in _render(node) for node in nodes):
                        problems.append(f"permisos: {where} debe limitarse al ARN concreto del repositorio de ECR, no a un comodín")
                elif key in LOG_WRITE:
                    granted.add(key)
                    for node in nodes:
                        if "*" in re.sub(r":\*$", "", _render(node)) or not (_referenced_ids(node) & log_groups):
                            problems.append(f"permisos: {where} debe limitarse al grupo de logs de la plantilla ({_render(node)!r})")
                elif key in SSM_READ:
                    granted.add(key)
                    for node in nodes:
                        text = _render(node)
                        if "*" in text:
                            problems.append(f"permisos: {where} sobre {text!r}: debe nombrar ARN concretos de parámetros, sin comodines")
                        elif _ssm_key(text) not in declared:
                            problems.append(f"permisos: {where} sobre {text!r}: el parámetro no está entre los que la plantilla declara")
                        else:
                            granted_ssm.add(_ssm_key(text))
                elif key in XRAY_WRITE and target == "app_runner" and principal == INSTANCE_PRINCIPAL:
                    continue
                else:
                    problems.append(f"permisos: {where}: no es extracción de imagen, escritura de logs ni lectura de SSM declarada")
    required = {ECR_AUTH, *ECR_PULL} | (set(LOG_WRITE) if target == "fargate" else {ECR_DESCRIBE})
    if roles and required - granted:
        problems.append(f"permisos: el rol de ejecución no concede {sorted(required - granted)}, que el servicio necesita para arrancar")
    if not declared:
        problems.append("permisos: la plantilla no declara parámetros SSM (Secrets de ECS o RuntimeEnvironmentSecrets de App Runner) "
                        "que el rol deba leer")
    elif roles and "ssm:getparameters" not in granted:
        problems.append("permisos: el rol de ejecución no concede ssm:GetParameters sobre los parámetros SSM declarados")
    if roles and declared - granted_ssm:
        problems.append(f"permisos: la plantilla declara parámetros SSM sin permiso de lectura: {sorted(declared - granted_ssm)}")
    return problems


def identifier_problems(template: Dict[str, Any]) -> List[str]:
    """R28.2: nombre de entorno como parámetro y ninguna cuenta ni región escritas."""
    problems = [f"identificadores: {finding}" for finding in policy.fixed_account_ids(template)]
    problems += [f"identificadores: {finding}" for finding in policy.fixed_regions(template)]
    if "EnvironmentName" not in (template.get("Parameters") or {}):
        problems.append("identificadores: falta el parámetro EnvironmentName (nombre del entorno)")
    return problems


def check_all(template: Dict[str, Any], target: str, vpc_names: Iterable[str],
              allowlist: Optional[Iterable[str]] = None) -> Dict[str, List[str]]:
    """Todas las comprobaciones sobre una plantilla ya cargada, por etiqueta. `allowlist=None` usa la lista versionada de IAM."""
    return {
        "structure": structure_problems(template, target),
        "network": network_problems(template, vpc_names) if target == "fargate" else [],
        "params": image_and_secret_problems(template, target),
        "permissions": permission_problems(template, target),
        "wildcard": [str(finding) for finding in policy.wildcard_iam_resources(template, allowlist)],
        "identifiers": identifier_problems(template),
        "transform": [] if policy.has_sam_transform(template) else ["transform: falta Transform: AWS::Serverless-2016-10-31"],
    }


def lint_warning_problems(path: Path) -> List[str]:
    return [
        f"{f['Rule']['Id']} línea {f['Location']['Start']['LineNumber']}: {f['Message']}"
        for f in cfn.lint_findings(path)
        if f.get("Level") in ("Error", "Warning") and f["Rule"]["Id"] not in TOLERATED_LINT_RULES
    ]


def _sam_validate(template: Path) -> Tuple[int, str]:
    """`sam validate --lint` sobre la plantilla local: sin credenciales, sin telemetría ni metadatos de EC2."""
    proc = subprocess.run(
        [SAM, "validate", "--lint", "-t", str(template)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(template.parent),
        env=child_env({"SAM_CLI_TELEMETRY": "0", "AWS_EC2_METADATA_DISABLED": "true"}), timeout=300,
    )
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


_NO_ENDPOINT = re.compile(r"\bningun(?:a)?\s+endpoint|\bno\s+hay\s+endpoints?|\bsin\s+endpoints?|\bno\s+(?:contiene|tiene)\s+endpoints?|\b0\s+endpoints?")
_TARGET_WORD = {"fargate": re.compile(r"fargate"), "app_runner": re.compile(r"app[\s_-]?runner")}


def omission_notice_targets(text: str) -> Set[str]:
    """Destinos (`fargate`, `app_runner`) de los que el texto dice que ningún endpoint los requiere (ventanas de dos líneas)."""
    lines = _plain(text).splitlines()
    found: Set[str] = set()
    for index in range(len(lines)):
        window = " ".join(lines[index:index + 2])
        if _NO_ENDPOINT.search(window):
            found |= {name for name, pattern in _TARGET_WORD.items() if pattern.search(window)}
    return found


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def three_run(tmp_path_factory):
    """Salida del generador sobre el manifiesto de tres destinos."""
    out = tmp_path_factory.mktemp("s03-three-targets") / "strangler"
    proc = run_generator(FIXTURE, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return types.SimpleNamespace(out=out, console=proc.stdout + proc.stderr)


@pytest.fixture(scope="module")
def reference_run(tmp_path_factory):
    """Salida del generador sobre el manifiesto real del Monolito_Referencia (29 endpoints, todos `lambda`)."""
    out = tmp_path_factory.mktemp("s03-reference-compute") / "strangler"
    proc = run_generator(MANIFEST, out)
    assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
    return types.SimpleNamespace(out=out, console=proc.stdout + proc.stderr)


@pytest.fixture(scope="module")
def partial_runs(tmp_path_factory):
    """Una ejecución por destino, con un manifiesto derivado que conserva ese destino y no tiene endpoints del otro."""
    runs = {}
    for target in TARGETS:
        other = next(name for name in TARGETS if name != target)
        data = without_target(fixture_manifest(), other)
        directory = tmp_path_factory.mktemp(f"s03-only-{target}")
        manifest_file = directory / "manifest.json"
        manifest_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        out = directory / "strangler"
        proc = run_generator(manifest_file, out)
        assert proc.returncode == 0, proc.stdout[-1200:] + proc.stderr[-1200:]
        runs[target] = (data, out)
    return runs


def _generated_path(run, target: str) -> Path:
    path = run.out / COMPUTE_FILES[target]
    assert path.is_file(), (
        f"El generador no creó {COMPUTE_FILES[target]} aunque el manifiesto tiene "
        f"{count_target(fixture_manifest(), target)} endpoint(s) con compute_target = {target} "
        f"(hoy `generate_strangler.py` ignora compute_target; ComputeTemplateBuilder, C03.4, tarea 10.18)")
    return path


def _template(three_run, target: str) -> Dict[str, Any]:
    return cfn.load_template(_generated_path(three_run, target))


# ---------------------------------------------------------------------------
# Manifiesto de tres destinos: entrada válida del Skill 01 (R12.4)
# ---------------------------------------------------------------------------

def test_three_target_manifest_validates_against_the_skill_01_schema():
    """**Validates: Requirements 12.4**"""
    manifest_schema.assert_valid(fixture_manifest(), "fixtures/manifest-three-targets.json")


def test_three_target_manifest_satisfies_invariants_i1_to_i4_and_its_summary_is_the_recount():
    """
    I-1 a I-4 del esquema del Skill 01 y, además, que el `summary` escrito en el fixture es el que se obtiene al
    contar sus endpoints (así el fixture no puede quedar inconsistente tras una edición manual).

    **Validates: Requirements 12.4**
    """
    manifest = fixture_manifest()
    summary = manifest["summary"]
    assert summary["total_endpoints"] == sum(len(m["endpoints"]) for m in manifest["modules"])                 # I-1
    assert (summary["lambda_candidates"] + summary["fargate_candidates"] + summary["app_runner_candidates"]
            + summary["requires_transformation"]) == summary["total_endpoints"]                                  # I-2
    assert sum(summary["pattern_summary"].values()) == summary["total_endpoints"]                              # I-3
    assert all(sum(m["pattern_summary"].values()) == len(m["endpoints"]) for m in manifest["modules"])         # I-4
    assert manifest["metadata"]["total_endpoints"] == summary["total_endpoints"]
    assert summary == recount_summary(manifest)


def test_three_target_manifest_has_endpoints_for_each_target_with_coherent_rules():
    """
    Al menos un endpoint por destino; `fargate` por `unbounded-loop` o `temp-filesystem-state`; `app_runner` solo por
    `readonly-public-module` y solo en módulos donde TODOS los endpoints son GET públicos (regla L2 del Skill 01).

    **Validates: Requirements 12.4**
    """
    manifest = fixture_manifest()
    for target in ("lambda", *TARGETS):
        assert count_target(manifest, target) >= 1, f"el manifiesto de tres destinos no tiene endpoints {target}"
    endpoints = endpoints_of(manifest)
    assert {e["compute_target_rule"] for e in endpoints if e["compute_target"] == "fargate"} <= {"unbounded-loop", "temp-filesystem-state"}
    assert {e["compute_target_rule"] for e in endpoints if e["compute_target"] == "app_runner"} == {"readonly-public-module"}
    for module in manifest["modules"]:
        if any(e["compute_target"] == "app_runner" for e in module["endpoints"]):
            assert all(e["compute_target"] == "app_runner" and e["method"] == "GET" and not e["auth_required"]
                       for e in module["endpoints"]), f"el módulo {module['name']} no es de solo lectura pública"


def test_three_target_manifest_is_portable_and_carries_no_personal_data():
    raw = FIXTURE.read_bytes()
    text = raw.decode("utf-8")
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw and raw.endswith(b"\n")
    assert fixture_manifest()["metadata"]["monolith_path"] == "monolith"
    assert not re.search(r"[A-Za-z]:[\\/]|/Users/|/home/|@|\\\\", text), "el fixture contiene una ruta local o un dato personal"


def test_vpc_reference_exports_the_names_the_compute_contract_uses():
    """Premisa del contrato entre los Skills 02 y 03: la VPC exporta `PrivateSubnet1`, `PrivateSubnet2`, `LambdaSG` y `VPCId`."""
    assert {*NETWORK_NAMES, "VPCId"} <= vpc_export_names()


def test_generator_accepts_the_three_target_manifest(three_run):
    """El generador no rechaza el manifiesto de tres destinos: lo que falla más abajo es la salida, no la entrada."""
    assert (three_run.out / "template-api-gateway.yaml").is_file()
    assert (three_run.out / "routing-rules.json").is_file()


# ---------------------------------------------------------------------------
# R12.1 y R12.2: plantillas de Fargate y de App Runner
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("target", TARGETS)
def test_generator_writes_the_compute_template_for_each_target_present(three_run, target):
    """**Validates: Requirements 12.1, 12.2**"""
    assert _generated_path(three_run, target).is_file()


def test_fargate_template_has_cluster_task_definition_service_target_group_and_log_group(three_run):
    """**Validates: Requirements 12.1**"""
    problems = structure_problems(_template(three_run, "fargate"), "fargate")
    assert not problems, _report(problems)


def test_fargate_network_parameters_match_the_skill_02_vpc_outputs(three_run):
    """
    Subredes y grupo de seguridad (y la VPC del grupo de destino) son parámetros con los nombres de las salidas de la
    VPC del Skill 02 (`<entorno>-PrivateSubnet1`, `-PrivateSubnet2`, `-LambdaSG`, `-VPCId`) y sin identificadores fijos.

    **Validates: Requirements 12.1**
    """
    problems = network_problems(_template(three_run, "fargate"), vpc_export_names())
    assert not problems, _report(problems)


def test_app_runner_template_has_the_service_and_its_observability_configuration(three_run):
    """**Validates: Requirements 12.2**"""
    problems = structure_problems(_template(three_run, "app_runner"), "app_runner")
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# R12.4: cfn-lint y SAM
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("target", TARGETS)
def test_compute_template_has_no_cfn_lint_errors(three_run, target):
    """**Validates: Requirements 12.4**"""
    assert cfn.lint_errors(_generated_path(three_run, target)) == []


@pytest.mark.parametrize("target", TARGETS)
def test_compute_template_has_no_cfn_lint_warnings_besides_the_tolerated_ones(three_run, target):
    """
    SAM CLI trata como fallo cualquier hallazgo de cfn-lint (también una advertencia). Solo se tolera lo que no se puede
    evitar al cumplir P-8, con el identificador de la regla (`TOLERATED_LINT_RULES`).

    **Validates: Requirements 12.4, 28.1**
    """
    problems = lint_warning_problems(_generated_path(three_run, target))
    assert not problems, _report(problems)


@pytest.mark.skipif(SAM is None, reason=SAM_MISSING_REASON)
@pytest.mark.parametrize("target", TARGETS)
def test_sam_validate_lint_passes_on_the_compute_template(three_run, target):
    """**Validates: Requirements 12.4, 28.1**"""
    code, output = _sam_validate(_generated_path(three_run, target))
    assert code == 0, f"sam validate --lint terminó con código {code} sobre {COMPUTE_FILES[target]}:\n{output[-900:]}"


# ---------------------------------------------------------------------------
# Imagen, secretos, identificadores y SAM (R28.1, R28.2)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("target", TARGETS)
def test_compute_template_declares_the_sam_transform(three_run, target):
    """**Validates: Requirements 28.1**"""
    problems = check_all(_template(three_run, target), target, vpc_export_names())["transform"]
    assert not problems, _report(problems)


@pytest.mark.parametrize("target", TARGETS)
def test_image_and_port_are_parameters_and_no_secret_is_written(three_run, target):
    """**Validates: Requirements 12.1, 12.2, 28.2**"""
    problems = check_all(_template(three_run, target), target, vpc_export_names())["params"]
    assert not problems, _report(problems)


@pytest.mark.parametrize("target", TARGETS)
def test_compute_template_takes_the_environment_name_and_writes_no_account_or_region(three_run, target):
    """**Validates: Requirements 28.2**"""
    problems = check_all(_template(three_run, target), target, vpc_export_names())["identifiers"]
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# R12.5 y R28.3: mínimo privilegio del rol de ejecución
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("target", TARGETS)
def test_execution_role_grants_only_image_pull_log_writes_and_the_declared_ssm_parameters(three_run, target):
    """**Validates: Requirements 12.5**"""
    problems = check_all(_template(three_run, target), target, vpc_export_names())["permissions"]
    assert not problems, _report(problems)


@pytest.mark.parametrize("target", TARGETS)
def test_no_iam_resource_star_outside_the_versioned_list(three_run, target):
    """
    `Resource: '*'` solo con acciones de `skills/_test_support/iam_no_resource_level.json`. `ecr:GetAuthorizationToken`
    no admite permisos a nivel de recurso y hace falta para extraer la imagen: si la lista versionada no la admite, esta
    prueba falla y la entrada nueva (con su justificación, criterio de admisión (a)) es un cambio de seguridad a revisar.

    **Validates: Requirements 12.5, 28.3**
    """
    problems = check_all(_template(three_run, target), target, vpc_export_names())["wildcard"]
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# R12.3: sin endpoints de esos destinos, se omiten las plantillas y se informa
# ---------------------------------------------------------------------------

def test_reference_manifest_has_only_lambda_endpoints():
    reference = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    assert {e["compute_target"] for e in endpoints_of(reference)} == {"lambda"}


def test_no_compute_template_is_written_when_the_manifest_has_no_fargate_or_app_runner_endpoint(reference_run):
    """**Validates: Requirements 12.3**"""
    written = sorted(
        path.relative_to(reference_run.out).as_posix() for path in reference_run.out.rglob("*")
        if path.is_file() and ("compute" in path.relative_to(reference_run.out).parts
                               or re.search(r"fargate|app[-_]?runner", path.name, re.IGNORECASE)))
    assert written == []


def test_console_says_that_no_endpoint_needs_fargate_or_app_runner(reference_run):
    """**Validates: Requirements 12.3**"""
    told = omission_notice_targets(reference_run.console)
    assert told == {"fargate", "app_runner"}, (
        f"La consola no informa que ningún endpoint requiere Fargate ni App Runner (informa de: {sorted(told) or 'ninguno'})")


def test_deployment_guide_says_that_no_endpoint_needs_fargate_or_app_runner(reference_run):
    """**Validates: Requirements 12.3**"""
    guide = (reference_run.out / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    told = omission_notice_targets(guide)
    assert told == {"fargate", "app_runner"}, (
        f"DEPLOYMENT_GUIDE.md no informa que ningún endpoint requiere Fargate ni App Runner (informa de: {sorted(told) or 'ninguno'})")


def test_partial_manifests_are_valid_inputs():
    for target in TARGETS:
        data = without_target(fixture_manifest(), target)
        assert manifest_schema.validation_errors(data) == []
        assert count_target(data, target) == 0 and data["summary"] == recount_summary(data)


@pytest.mark.parametrize("target", TARGETS)
def test_each_template_is_written_only_when_its_own_target_has_endpoints(partial_runs, target):
    """Un manifiesto con endpoints de un solo destino produce la plantilla de ese destino y no la del otro."""
    data, out = partial_runs[target]
    other = next(name for name in TARGETS if name != target)
    assert count_target(data, target) >= 1 and count_target(data, other) == 0
    assert (out / COMPUTE_FILES[target]).is_file(), (
        f"El generador no creó {COMPUTE_FILES[target]} con {count_target(data, target)} endpoint(s) {target} en el manifiesto")
    assert not (out / COMPUTE_FILES[other]).exists(), f"El generador creó {COMPUTE_FILES[other]} sin endpoints {other}"


# ---------------------------------------------------------------------------
# Comprobación de las comprobaciones: plantillas de muestra conformes y variantes rotas (pasan hoy)
# ---------------------------------------------------------------------------

FARGATE_SAMPLE = r"""
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: Muestra conforme de la plantilla de Fargate (control de las pruebas, no es una plantilla del Skill)

Parameters:
  EnvironmentName:
    Type: String
    Default: taller
  ImageUri:
    Type: String
    Description: URI de la imagen del contenedor en ECR
  ImageRepositoryArn:
    Type: String
    Description: ARN del repositorio de ECR que contiene la imagen
  ContainerPort:
    Type: Number
    Default: 8080
  VPCId:
    Type: AWS::EC2::VPC::Id
  PrivateSubnet1:
    Type: AWS::EC2::Subnet::Id
  PrivateSubnet2:
    Type: AWS::EC2::Subnet::Id
  LambdaSG:
    Type: AWS::EC2::SecurityGroup::Id
  DbNameParameterName:
    Type: String
    Default: /taller/db/name

Resources:
  Cluster:
    Type: AWS::ECS::Cluster
    Properties:
      ClusterName: !Sub '${EnvironmentName}-compute'

  LogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: !Sub '/ecs/${EnvironmentName}-compute'
      RetentionInDays: 30

  TaskExecutionRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: ecs-tasks.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: ExecutionAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: EcrAuthorization
                Effect: Allow
                Action: ecr:GetAuthorizationToken
                Resource: '*'
              - Sid: EcrImagePull
                Effect: Allow
                Action:
                  - ecr:BatchCheckLayerAvailability
                  - ecr:BatchGetImage
                  - ecr:GetDownloadUrlForLayer
                Resource: !Ref ImageRepositoryArn
              - Sid: LogsWrite
                Effect: Allow
                Action:
                  - logs:CreateLogStream
                  - logs:PutLogEvents
                Resource: !GetAtt LogGroup.Arn
              - Sid: SsmRead
                Effect: Allow
                Action:
                  - ssm:GetParameters
                Resource: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter${DbNameParameterName}'

  TaskDefinition:
    Type: AWS::ECS::TaskDefinition
    Properties:
      Family: !Sub '${EnvironmentName}-compute'
      Cpu: '256'
      Memory: '512'
      NetworkMode: awsvpc
      RequiresCompatibilities:
        - FARGATE
      ExecutionRoleArn: !GetAtt TaskExecutionRole.Arn
      ContainerDefinitions:
        - Name: app
          Image: !Ref ImageUri
          Essential: true
          PortMappings:
            - ContainerPort: !Ref ContainerPort
              Protocol: tcp
          LogConfiguration:
            LogDriver: awslogs
            Options:
              awslogs-group: !Ref LogGroup
              awslogs-region: !Ref AWS::Region
              awslogs-stream-prefix: app
          Secrets:
            - Name: DB_NAME
              ValueFrom: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter${DbNameParameterName}'

  TargetGroup:
    Type: AWS::ElasticLoadBalancingV2::TargetGroup
    Properties:
      Port: !Ref ContainerPort
      Protocol: HTTP
      TargetType: ip
      VpcId: !Ref VPCId
      HealthCheckPath: /

  Service:
    Type: AWS::ECS::Service
    Properties:
      Cluster: !Ref Cluster
      TaskDefinition: !Ref TaskDefinition
      DesiredCount: 1
      LaunchType: FARGATE
      NetworkConfiguration:
        AwsvpcConfiguration:
          AssignPublicIp: DISABLED
          Subnets:
            - !Ref PrivateSubnet1
            - !Ref PrivateSubnet2
          SecurityGroups:
            - !Ref LambdaSG
      LoadBalancers:
        - ContainerName: app
          ContainerPort: !Ref ContainerPort
          TargetGroupArn: !Ref TargetGroup
"""

APP_RUNNER_SAMPLE = r"""
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: Muestra conforme de la plantilla de App Runner (control de las pruebas, no es una plantilla del Skill)

Parameters:
  EnvironmentName:
    Type: String
    Default: taller
  ImageUri:
    Type: String
    Description: URI de la imagen del contenedor en ECR
  ImageRepositoryArn:
    Type: String
    Description: ARN del repositorio de ECR que contiene la imagen
  ContainerPort:
    Type: String
    Default: '8080'
  DbNameParameterName:
    Type: String
    Default: /taller/db/name

Resources:
  AccessRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: build.apprunner.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: EcrImagePull
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: EcrAuthorization
                Effect: Allow
                Action: ecr:GetAuthorizationToken
                Resource: '*'
              - Sid: EcrImagePull
                Effect: Allow
                Action:
                  - ecr:BatchCheckLayerAvailability
                  - ecr:BatchGetImage
                  - ecr:DescribeImages
                  - ecr:GetDownloadUrlForLayer
                Resource: !Ref ImageRepositoryArn

  InstanceRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: tasks.apprunner.amazonaws.com
            Action: sts:AssumeRole
      Policies:
        - PolicyName: RuntimeAccess
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: SsmRead
                Effect: Allow
                Action:
                  - ssm:GetParameters
                Resource: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter${DbNameParameterName}'
              - Sid: XrayWrite
                Effect: Allow
                Action:
                  - xray:PutTelemetryRecords
                  - xray:PutTraceSegments
                Resource: '*'

  Observability:
    Type: AWS::AppRunner::ObservabilityConfiguration
    Properties:
      ObservabilityConfigurationName: !Sub '${EnvironmentName}-obs'
      TraceConfiguration:
        Vendor: AWSXRAY

  Service:
    Type: AWS::AppRunner::Service
    Properties:
      ServiceName: !Sub '${EnvironmentName}-readonly'
      SourceConfiguration:
        AutoDeploymentsEnabled: false
        AuthenticationConfiguration:
          AccessRoleArn: !GetAtt AccessRole.Arn
        ImageRepository:
          ImageIdentifier: !Ref ImageUri
          ImageRepositoryType: ECR
          ImageConfiguration:
            Port: !Ref ContainerPort
            RuntimeEnvironmentSecrets:
              - Name: DB_NAME
                Value: !Sub 'arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter${DbNameParameterName}'
      InstanceConfiguration:
        InstanceRoleArn: !GetAtt InstanceRole.Arn
      ObservabilityConfiguration:
        ObservabilityEnabled: true
        ObservabilityConfigurationArn: !GetAtt Observability.ObservabilityConfigurationArn
"""

SAMPLES = {"fargate": FARGATE_SAMPLE, "app_runner": APP_RUNNER_SAMPLE}

#: Lista versionada más `ecr:GetAuthorizationToken`, que las muestras necesitan y que la lista real aún no admite.
SAMPLE_ALLOWLIST = frozenset(policy.load_iam_allowlist()) | {"ecr:GetAuthorizationToken"}

_FIXED_SSM = "arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter"


def _statement(template: Dict[str, Any], role_id: str, sid: str) -> Dict[str, Any]:
    for policy_ in template["Resources"][role_id]["Properties"]["Policies"]:
        for statement in policy_["PolicyDocument"]["Statement"]:
            if statement.get("Sid") == sid:
                return statement
    raise KeyError(sid)


def _drop_statement(template: Dict[str, Any], role_id: str, sid: str) -> None:
    for policy_ in template["Resources"][role_id]["Properties"]["Policies"]:
        statements = policy_["PolicyDocument"]["Statement"]
        policy_["PolicyDocument"]["Statement"] = [s for s in statements if s.get("Sid") != sid]


def _container(template: Dict[str, Any]) -> Dict[str, Any]:
    return _props(template, "TaskDefinition")["ContainerDefinitions"][0]


def _app_runner_configuration(template: Dict[str, Any]) -> Dict[str, Any]:
    return _props(template, "Service")["SourceConfiguration"]["ImageRepository"]["ImageConfiguration"]


def _rename_subnet_parameter(template: Dict[str, Any]) -> None:
    template["Parameters"]["SubnetA"] = template["Parameters"].pop("PrivateSubnet1")
    _props(template, "Service")["NetworkConfiguration"]["AwsvpcConfiguration"]["Subnets"][0] = {"Ref": "SubnetA"}


def _drop_security_group_parameter(template: Dict[str, Any]) -> None:
    template["Parameters"].pop("LambdaSG")
    _props(template, "Service")["NetworkConfiguration"]["AwsvpcConfiguration"]["SecurityGroups"] = []


def _not_action(template: Dict[str, Any]) -> None:
    statement = _statement(template, "TaskExecutionRole", "SsmRead")
    statement["NotAction"] = statement.pop("Action")


def _describe_images_on_star(template: Dict[str, Any]) -> None:
    """Saca `ecr:DescribeImages` de la sentencia del repositorio y la concede sobre `*` en otra sentencia."""
    _statement(template, "AccessRole", "EcrImagePull")["Action"].remove("ecr:DescribeImages")
    template["Resources"]["AccessRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"].append(
        {"Sid": "EcrDescribe", "Effect": "Allow", "Action": "ecr:DescribeImages", "Resource": "*"})


def _describe_images_for_the_instance_role(template: Dict[str, Any]) -> None:
    """Concede `ecr:DescribeImages` sobre el repositorio al rol de instancia, que no extrae la imagen."""
    template["Resources"]["InstanceRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"].append(
        {"Sid": "EcrDescribe", "Effect": "Allow", "Action": "ecr:DescribeImages", "Resource": {"Ref": "ImageRepositoryArn"}})


def _set(owner: Dict[str, Any], **values: Any) -> None:
    owner.update(values)


# (nombre, mutación, etiqueta de la comprobación que debe detectarla)
FARGATE_MUTATIONS = [
    ("no-cluster", lambda t: t["Resources"].pop("Cluster"), "structure"),
    ("no-task-definition", lambda t: t["Resources"].pop("TaskDefinition"), "structure"),
    ("no-service", lambda t: t["Resources"].pop("Service"), "structure"),
    ("no-target-group", lambda t: t["Resources"].pop("TargetGroup"), "structure"),
    ("no-log-group", lambda t: t["Resources"].pop("LogGroup"), "structure"),
    ("task-without-fargate", lambda t: _set(_props(t, "TaskDefinition"), RequiresCompatibilities=["EC2"]), "structure"),
    ("service-not-behind-the-target-group", lambda t: _set(_props(t, "Service"), LoadBalancers=[]), "structure"),
    ("container-logs-to-another-group",
     lambda t: _container(t)["LogConfiguration"]["Options"].update({"awslogs-group": "/otro"}), "structure"),
    ("subnet-parameter-renamed", _rename_subnet_parameter, "network"),
    ("security-group-parameter-missing", _drop_security_group_parameter, "network"),
    ("subnet-parameter-with-a-fixed-default",
     lambda t: t["Parameters"]["PrivateSubnet1"].update(Default="subnet-0123456789abcdef0"), "network"),
    ("network-parameter-outside-the-vpc-outputs",
     lambda t: t["Parameters"].update(OtraSubred={"Type": "AWS::EC2::Subnet::Id"}), "network"),
    ("target-group-vpc-written", lambda t: _set(_props(t, "TargetGroup"), VpcId="vpc-0123456789abcdef0"), "network"),
    ("image-written", lambda t: _set(_container(t), Image="registry.example/app:1"), "params"),
    ("image-parameter-with-a-default", lambda t: t["Parameters"]["ImageUri"].update(Default="registry.example/app:1"), "params"),
    ("port-written", lambda t: _container(t)["PortMappings"][0].update(ContainerPort=8080), "params"),
    ("secret-as-a-plain-variable",
     lambda t: _set(_container(t), Environment=[{"Name": "JWT_SECRET_KEY", "Value": "no-debe-estar-aqui"}]), "params"),
    ("extra-s3-permission", lambda t: _statement(t, "TaskExecutionRole", "SsmRead")["Action"].append("s3:GetObject"), "permissions"),
    ("image-pull-on-star", lambda t: _set(_statement(t, "TaskExecutionRole", "EcrImagePull"), Resource="*"), "permissions"),
    ("logs-on-star", lambda t: _set(_statement(t, "TaskExecutionRole", "LogsWrite"), Resource="*"), "permissions"),
    ("logs-on-another-resource",
     lambda t: _set(_statement(t, "TaskExecutionRole", "LogsWrite"), Resource={"Ref": "ImageRepositoryArn"}), "permissions"),
    ("ssm-on-star", lambda t: _set(_statement(t, "TaskExecutionRole", "SsmRead"), Resource="*"), "permissions"),
    ("ssm-on-a-prefix-wildcard",
     lambda t: _set(_statement(t, "TaskExecutionRole", "SsmRead"), Resource={"Fn::Sub": _FIXED_SSM + "/taller/*"}), "permissions"),
    ("ssm-parameter-not-declared",
     lambda t: _set(_statement(t, "TaskExecutionRole", "SsmRead"), Resource={"Fn::Sub": _FIXED_SSM + "/taller/db/otro"}), "permissions"),
    ("ssm-declared-without-read-permission", lambda t: _drop_statement(t, "TaskExecutionRole", "SsmRead"), "permissions"),
    ("ssm-read-without-declared-parameters", lambda t: _set(_container(t), Secrets=[]), "permissions"),
    ("image-pull-action-missing",
     lambda t: _statement(t, "TaskExecutionRole", "EcrImagePull")["Action"].remove("ecr:GetDownloadUrlForLayer"), "permissions"),
    ("describe-images-granted-to-the-execution-role",
     lambda t: _statement(t, "TaskExecutionRole", "EcrImagePull")["Action"].append("ecr:DescribeImages"), "permissions"),
    ("log-write-action-missing",
     lambda t: _set(_statement(t, "TaskExecutionRole", "LogsWrite"), Action=["logs:CreateLogStream"]), "permissions"),
    ("authorization-token-missing", lambda t: _drop_statement(t, "TaskExecutionRole", "EcrAuthorization"), "permissions"),
    ("managed-policy-attached",
     lambda t: _set(t["Resources"]["TaskExecutionRole"]["Properties"],
                    ManagedPolicyArns=["arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"]), "permissions"),
    ("role-trusts-another-service",
     lambda t: t["Resources"]["TaskExecutionRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]["Principal"].update(
         Service="lambda.amazonaws.com"), "permissions"),
    ("secret-from-secrets-manager",
     lambda t: _container(t)["Secrets"].append(
         {"Name": "DB_SECRET", "ValueFrom": {"Fn::Sub": "arn:${AWS::Partition}:secretsmanager:${AWS::Region}:${AWS::AccountId}:secret:db"}}),
     "permissions"),
    ("not-action", _not_action, "permissions"),
    ("execution-role-not-in-the-template",
     lambda t: _set(_props(t, "TaskDefinition"), ExecutionRoleArn={"Ref": "ImageRepositoryArn"}), "permissions"),
    ("iam-star-outside-the-list",
     lambda t: t["Resources"]["TaskExecutionRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"].append(
         {"Effect": "Allow", "Action": "s3:GetObject", "Resource": "*"}), "wildcard"),
    ("region-written",
     lambda t: _container(t)["LogConfiguration"]["Options"].update({"awslogs-region": "us-east-1"}), "identifiers"),
    ("account-written",
     lambda t: _set(_statement(t, "TaskExecutionRole", "SsmRead"),
                    Resource="arn:aws:ssm:eu-west-1:123456789012:parameter/taller/db/name"), "identifiers"),
    ("environment-name-parameter-missing", lambda t: t["Parameters"].pop("EnvironmentName"), "identifiers"),
    ("no-transform", lambda t: t.pop("Transform"), "transform"),
]

APP_RUNNER_MUTATIONS = [
    ("no-service", lambda t: t["Resources"].pop("Service"), "structure"),
    ("no-observability-configuration", lambda t: t["Resources"].pop("Observability"), "structure"),
    ("observability-disabled",
     lambda t: _set(_props(t, "Service")["ObservabilityConfiguration"], ObservabilityEnabled=False), "structure"),
    ("tracing-vendor-is-not-xray",
     lambda t: _set(_props(t, "Observability"), TraceConfiguration={"Vendor": "OTHER"}), "structure"),
    ("service-uses-another-observability-configuration",
     lambda t: _set(_props(t, "Service")["ObservabilityConfiguration"], ObservabilityConfigurationArn="arn-escrito"), "structure"),
    ("image-written",
     lambda t: _props(t, "Service")["SourceConfiguration"]["ImageRepository"].update(ImageIdentifier="registry.example/app:1"), "params"),
    ("image-parameter-with-a-default", lambda t: t["Parameters"]["ImageUri"].update(Default="registry.example/app:1"), "params"),
    ("port-written", lambda t: _set(_app_runner_configuration(t), Port="8080"), "params"),
    ("secret-as-a-plain-variable",
     lambda t: _set(_app_runner_configuration(t), RuntimeEnvironmentVariables=[{"Name": "API_KEY", "Value": "no-debe-estar-aqui"}]), "params"),
    ("extra-s3-permission", lambda t: _statement(t, "InstanceRole", "SsmRead")["Action"].append("s3:GetObject"), "permissions"),
    ("image-pull-on-star", lambda t: _set(_statement(t, "AccessRole", "EcrImagePull"), Resource="*"), "permissions"),
    ("ssm-on-star", lambda t: _set(_statement(t, "InstanceRole", "SsmRead"), Resource="*"), "permissions"),
    ("ssm-parameter-not-declared",
     lambda t: _set(_statement(t, "InstanceRole", "SsmRead"), Resource={"Fn::Sub": _FIXED_SSM + "/taller/db/otro"}), "permissions"),
    ("ssm-declared-without-read-permission", lambda t: _drop_statement(t, "InstanceRole", "SsmRead"), "permissions"),
    ("image-pull-missing", lambda t: _drop_statement(t, "AccessRole", "EcrImagePull"), "permissions"),
    ("describe-images-missing",
     lambda t: _statement(t, "AccessRole", "EcrImagePull")["Action"].remove("ecr:DescribeImages"), "permissions"),
    ("describe-images-on-star", _describe_images_on_star, "permissions"),
    ("describe-images-granted-to-the-instance-role", _describe_images_for_the_instance_role, "permissions"),
    ("xray-granted-to-the-access-role",
     lambda t: t["Resources"]["AccessRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"].append(
         {"Effect": "Allow", "Action": "xray:PutTraceSegments", "Resource": "*"}), "permissions"),
    ("managed-policy-attached",
     lambda t: _set(t["Resources"]["AccessRole"]["Properties"],
                    ManagedPolicyArns=["arn:aws:iam::aws:policy/service-role/AWSAppRunnerServicePolicyForECRAccess"]), "permissions"),
    ("instance-role-trusts-another-service",
     lambda t: t["Resources"]["InstanceRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]["Principal"].update(
         Service="lambda.amazonaws.com"), "permissions"),
    ("iam-star-outside-the-list",
     lambda t: t["Resources"]["InstanceRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"].append(
         {"Effect": "Allow", "Action": "s3:GetObject", "Resource": "*"}), "wildcard"),
    ("region-written", lambda t: _set(_props(t, "Service"), ServiceName="servicio-us-east-1"), "identifiers"),
    ("environment-name-parameter-missing", lambda t: t["Parameters"].pop("EnvironmentName"), "identifiers"),
    ("no-transform", lambda t: t.pop("Transform"), "transform"),
]


def _sample(target: str) -> Dict[str, Any]:
    return cfn.load_template_text(SAMPLES[target])


@pytest.mark.parametrize("target", TARGETS)
def test_checks_accept_a_conforming_sample(target):
    """La muestra conforme no produce ningún incumplimiento en ninguna comprobación (con la excepción de ECR declarada)."""
    found = check_all(_sample(target), target, vpc_export_names(), allowlist=SAMPLE_ALLOWLIST)
    assert {tag: problems for tag, problems in found.items() if problems} == {}


@pytest.mark.parametrize("name,mutate,tag", FARGATE_MUTATIONS, ids=[m[0] for m in FARGATE_MUTATIONS])
def test_checks_reject_a_broken_fargate_template(name, mutate, tag):
    template = _sample("fargate")
    mutate(template)
    found = check_all(template, "fargate", vpc_export_names(), allowlist=SAMPLE_ALLOWLIST)
    assert found[tag], f"la variante «{name}» no la detecta la comprobación «{tag}»: {found}"


@pytest.mark.parametrize("name,mutate,tag", APP_RUNNER_MUTATIONS, ids=[m[0] for m in APP_RUNNER_MUTATIONS])
def test_checks_reject_a_broken_app_runner_template(name, mutate, tag):
    template = _sample("app_runner")
    mutate(template)
    found = check_all(template, "app_runner", vpc_export_names(), allowlist=SAMPLE_ALLOWLIST)
    assert found[tag], f"la variante «{name}» no la detecta la comprobación «{tag}»: {found}"


def test_wildcard_check_reports_the_ecr_token_action_unless_the_list_admits_it():
    """Control de la lista versionada: sin la acción en la lista, la muestra se marca; con ella, no."""
    template = _sample("fargate")
    without = policy.wildcard_iam_resources(template, ["xray:PutTraceSegments"])
    assert [f.values for f in without] == [("ecr:GetAuthorizationToken",)]
    assert policy.wildcard_iam_resources(template, ["ecr:GetAuthorizationToken"]) == []


@pytest.mark.parametrize("target", TARGETS)
def test_cfn_lint_accepts_the_conforming_sample_and_rejects_a_broken_one(tmp_path, target):
    good = tmp_path / "good.yaml"
    good.write_text(SAMPLES[target].lstrip(), encoding="utf-8")
    assert cfn.lint_errors(good) == []
    assert lint_warning_problems(good) == []

    template = _sample(target)
    resource_id = "Cluster" if target == "fargate" else "Observability"
    template["Resources"][resource_id]["Properties"]["PropiedadInexistente"] = 1
    broken = tmp_path / "broken.yaml"
    broken.write_text(json.dumps(template), encoding="utf-8")
    assert cfn.lint_errors(broken), "cfn-lint no detectó una propiedad inexistente: la comprobación de R12.4 pasaría en vacío"


@pytest.mark.skipif(SAM is None, reason=SAM_MISSING_REASON)
@pytest.mark.parametrize("target", TARGETS)
def test_sam_validate_lint_accepts_the_conforming_sample_and_rejects_a_broken_one(tmp_path, target):
    good = tmp_path / "good.yaml"
    good.write_text(SAMPLES[target].lstrip(), encoding="utf-8")
    code, output = _sam_validate(good)
    assert code == 0, output[-900:]

    template = _sample(target)
    template["Resources"]["Cluster" if target == "fargate" else "Observability"]["Properties"]["PropiedadInexistente"] = 1
    broken = tmp_path / "broken.yaml"
    broken.write_text(json.dumps(template), encoding="utf-8")
    assert _sam_validate(broken)[0] != 0, "sam validate --lint aceptó una plantilla rota: la comprobación de R28.1 pasaría en vacío"


def test_partial_manifest_builder_drops_the_other_target_and_keeps_the_summary_consistent():
    data = without_target(fixture_manifest(), "app_runner")
    assert [m["name"] for m in data["modules"]] == ["auth", "clientes", "transacciones", "reportes"]
    original = [s["module"] for s in fixture_manifest()["migration_sequence"]]
    assert [s["module"] for s in data["migration_sequence"]] == [name for name in original if name != "servicios"]
    assert [s["phase"] for s in data["migration_sequence"]] == [1, 2, 3, 4]
    assert data["summary"]["total_endpoints"] == 23 and data["summary"]["app_runner_candidates"] == 0


@pytest.mark.parametrize("text,expected", [
    ("ℹ Ningún endpoint requiere Fargate ni App Runner: se omiten las plantillas de cómputo.", {"fargate", "app_runner"}),
    ("Fargate: ningún endpoint lo requiere\nApp Runner: ningún endpoint lo requiere", {"fargate", "app_runner"}),
    ("No hay endpoints con destino fargate o app_runner; no se generan plantillas de cómputo.", {"fargate", "app_runner"}),
    ("Ningún endpoint requiere Fargate.", {"fargate"}),
    ("Plantillas generadas: Fargate y App Runner.", set()),
    ("Se generó compute/template-fargate.yaml para 2 endpoints.", set()),
], ids=["both-in-one-line", "one-line-each", "no-hay-endpoints", "only-fargate", "templates-generated", "file-written"])
def test_omission_notice_detector(text, expected):
    assert omission_notice_targets(text) == expected
