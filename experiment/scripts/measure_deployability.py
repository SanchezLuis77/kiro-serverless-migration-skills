"""Medidor de desplegabilidad de MET-3 (tareas 25.3 a 25.6; E4; R22).

    python experiment/scripts/measure_deployability.py --dry-run              # simulacro: no llama a AWS
    python experiment/scripts/measure_deployability.py --deploy               # medicion de T3 (despliega en AWS; solo con la orden de Luis)
    python experiment/scripts/measure_deployability.py --treatment baseline --dry-run | --deploy   # intento sobre el Baseline

Protocolo (cada paso termina sin tocar AWS si falla): autorizacion vigente (`experiment/DEPLOY_AUTHORIZATION.md`) ->
`sam --version` y `sam validate --lint` de cada plantilla -> cuenta y region de AWS CLI -> simulacro sin AWS -> lista de
recursos con costo y estimacion (tope de 10 USD) -> una sola pasada con `sam deploy` en el orden del plan, sin editar archivos
-> eventos de cada stack -> `cleanup_infrastructure.ps1` el mismo dia (aunque falle el despliegue) y verificacion -> tasa.

La unidad de conteo es el recurso logico que ve CloudFormation tras la transformacion SAM; un recurso no creado, revertido o
fallido cuenta como no desplegado; una falla externa (cuota, permisos, colision de nombre) tambien, se anota aparte y se
publica la tasa que la excluye. Las funciones puras del conteo y del costo no llaman a nada externo.
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_info  # noqa: E402

REPO = HERE.parents[1]
PLAN_FILE = REPO / "experiment" / "treatment-3" / "deploy-plan.json"
RATES_FILE = REPO / "experiment" / "cost-rates.json"
AUTHORIZATION_FILE = REPO / "experiment" / "DEPLOY_AUTHORIZATION.md"
CLEANUP_SCRIPT = REPO / "experiment" / "treatment-3" / "cleanup_infrastructure.ps1"
RESULT_FILE = REPO / "experiment" / "results" / "deployability.json"
PACKAGING_FILE = REPO / "experiment" / "results" / "baseline-packaging.json"
COST_CAP_USD = 10.0
THRESHOLD_PERCENT = 80
EXTERNAL_PATTERNS = ("limitexceeded", "limit exceeded", "quota", "accessdenied", "access denied", "not authorized",
                     "unauthorizedoperation", "already exists", "alreadyexists", "is not authorized to perform")
SAM_INSTALL_HELP = ("Instala SAM CLI con el instalador oficial de AWS para Windows (ver `experiment/REPRODUCIR.md`, "
                    "precondicion 4) y comprueba `sam --version`.")
FAKE_CODE_URI = "s3://codigo-de-prueba/paquete.zip"
DEFAULT_REGION = "us-east-1"  # region con la que se transforma si no se indica otra: el simulacro no depende de ~/.aws


class Stop(Exception):
    """El protocolo termina sin desplegar (o sin seguir): lleva el motivo que se informa."""


# --- Plantillas: carga y transformacion SAM sin AWS ----------------------------------------------
def load_template(path: Path) -> Dict[str, Any]:
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    def intrinsic(loader, suffix, node):
        key = suffix if suffix == "Ref" else ("Fn::" + suffix)
        if isinstance(node, yaml.ScalarNode):
            value = loader.construct_scalar(node)
            if suffix == "GetAtt" and isinstance(value, str):
                value = value.split(".", 1)
        elif isinstance(node, yaml.SequenceNode):
            value = loader.construct_sequence(node, deep=True)
        else:
            value = loader.construct_mapping(node, deep=True)
        return {key: value}

    Loader.add_multi_constructor("!", intrinsic)
    return yaml.load(Path(path).read_text(encoding="utf-8"), Loader=Loader)


@contextlib.contextmanager
def _aws_region(region: str):
    """Fija `AWS_DEFAULT_REGION` mientras dura el bloque y despues deja el entorno como estaba (o sin la variable si no existia).

    `samtranslator` pide a boto3 la region (para el `AWS::Region` y la particion de los ARN) y falla con `NoRegionFound` si ni el
    entorno ni `~/.aws/config` la tienen. Se fija siempre, tambien si ya hay otra, para que el resultado no cambie de una maquina a otra."""
    previous = os.environ.get("AWS_DEFAULT_REGION")
    os.environ["AWS_DEFAULT_REGION"] = region
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("AWS_DEFAULT_REGION", None)
        else:
            os.environ["AWS_DEFAULT_REGION"] = previous


def transformed_resources(template: Mapping[str, Any], region: str = DEFAULT_REGION) -> Dict[str, Dict[str, Any]]:
    """Recursos logicos tal como los ve CloudFormation tras la transformacion SAM (sin llamar a AWS y sin leer la configuracion local de AWS)."""
    transform = template.get("Transform")
    if not transform or "AWS::Serverless-2016-10-31" not in (transform if isinstance(transform, list) else [transform]):
        return json.loads(json.dumps(template.get("Resources", {})))
    from samtranslator.translator.managed_policy_translator import ManagedPolicyLoader
    from samtranslator.translator.transform import transform as sam_transform

    class OfflineIam:
        def get_paginator(self, name):
            class Pages:
                def paginate(self, **kwargs):
                    return iter([{"Policies": []}])
            return Pages()

    document = json.loads(json.dumps(template))
    for resource in document.get("Resources", {}).values():
        properties = resource.get("Properties") or {}
        if resource.get("Type") == "AWS::Serverless::Function" and isinstance(properties.get("CodeUri"), str) \
                and not properties["CodeUri"].startswith("s3://"):
            properties["CodeUri"] = FAKE_CODE_URI
        if resource.get("Type") == "AWS::Serverless::LayerVersion" and isinstance(properties.get("ContentUri"), str):
            properties["ContentUri"] = FAKE_CODE_URI
    with _aws_region(region):
        return sam_transform(document, {}, ManagedPolicyLoader(OfflineIam()))["Resources"]


# --- Autorizacion --------------------------------------------------------------------------------
@dataclass
class Authorization:
    valid: bool
    reason: Optional[str] = None
    account: Optional[str] = None
    region: Optional[str] = None
    registered: Optional[str] = None
    valid_until: Optional[str] = None


def read_authorization(path: Path, today: Optional[datetime.date] = None) -> Authorization:
    """Autorizacion vigente en `DEPLOY_AUTHORIZATION.md`; sin ella MET-3 es `no medida` y no se llama a AWS (R22.2)."""
    today = today or datetime.date.today()
    path = Path(path)
    if not path.is_file():
        return Authorization(False, f"no hay autorizacion de despliegue vigente: falta {path.name}")
    text = " ".join(path.read_text(encoding="utf-8").split())
    account = re.search(r"Cuenta de AWS `(\d{12})` y región `([a-z0-9-]+)`", text)
    state = re.search(r"Estado:\*\* (\w+)", text)
    until = re.search(r"Vigencia:\*\* hasta (\d{4}-\d{2}-\d{2})", text)
    registered = re.search(r"Fecha de registro:\*\* (\d{4}-\d{2}-\d{2})", text)
    if not (account and state and until and registered):
        return Authorization(False, f"{path.name} no tiene cuenta, region, estado, vigencia y fecha de registro")
    info = dict(account=account.group(1), region=account.group(2), registered=registered.group(1), valid_until=until.group(1))
    if state.group(1) != "vigente":
        return Authorization(False, f"la autorizacion de despliegue no esta vigente (estado: {state.group(1)})", **info)
    if datetime.date.fromisoformat(until.group(1)) < today:
        return Authorization(False, f"la autorizacion de despliegue vencio el {until.group(1)}", **info)
    return Authorization(True, None, **info)


# --- Costo ---------------------------------------------------------------------------------------
def count_types(resources_by_stack: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for resources in resources_by_stack.values():
        for resource in resources.values():
            counts[resource["Type"]] = counts.get(resource["Type"], 0) + 1
    return counts


def _max_capacity(resources_by_stack: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> float:
    for resources in resources_by_stack.values():
        for resource in resources.values():
            if resource["Type"] == "AWS::RDS::DBCluster":
                scaling = (resource.get("Properties") or {}).get("ServerlessV2ScalingConfiguration") or {}
                if "MaxCapacity" in scaling:
                    return float(scaling["MaxCapacity"])
    return 0.0


def estimate_cost(resources_by_stack: Mapping[str, Mapping[str, Mapping[str, Any]]], rates: Mapping[str, Any],
                  session_hours: float) -> Dict[str, Any]:
    """Recursos con costo, estimacion por hora y total de la sesion (tarifa por hora por la duracion prevista)."""
    counts = count_types(resources_by_stack)
    by_type = {resource_type: rate for rate in rates["rates"] for resource_type in rate["resource_types"]}
    hours = rates["hours_per_month"]
    items = []
    for resource_type, rate in sorted(by_type.items()):
        quantity = counts.get(resource_type, 0)
        if resource_type == "AWS::RDS::DBInstance":
            quantity = counts.get(resource_type, 0) and _max_capacity(resources_by_stack) * counts[resource_type]
        if not quantity:
            continue
        unit_cost = rate["usd_per_unit"] * (rate.get("assumed_units", 1) if rate["unit"] == "ACU-hora" and resource_type == "AWS::RDS::DBProxy" else 1)
        hourly = unit_cost / hours if rate["unit"] == "mes" else unit_cost
        hourly += rate.get("extra_usd_per_hour", 0.0)
        quantity_billed = quantity
        items.append({"id": rate["id"], "resource_type": resource_type, "quantity": quantity_billed, "unit": rate["unit"],
                      "usd_per_hour": round(hourly * quantity_billed, 6), "rate_status": rate["status"], "source": rate["source"],
                      "consulted": rate["consulted"], "price_list_published": rate.get("price_list_published")})
    per_hour = round(sum(item["usd_per_hour"] for item in items), 4)
    return {"items": items, "per_hour": per_hour, "session_hours": session_hours, "total": round(per_hour * session_hours, 2),
            "unverified": [f"{rate['id']}: {note}" for rate in rates["rates"] for note in rate.get("unverified", [])],
            "usage_based_not_estimated": rates.get("usage_based_not_estimated", {}).get("reason")}


def format_cost_list(estimate: Mapping[str, Any]) -> str:
    lines = ["Recursos con costo (estimacion por hora, cota superior):"]
    for item in estimate["items"]:
        lines.append(f"  - {item['resource_type']} x {item['quantity']:g} ({item['id']}): {item['usd_per_hour']:.4f} USD/h "
                     f"[tarifa {item['rate_status']}, consultada el {item['consulted']}; {item['source']}]")
    lines.append(f"Estimacion: {estimate['per_hour']:.4f} USD por hora x {estimate['session_hours']:g} h = {estimate['total']:.2f} USD "
                 f"(tope {COST_CAP_USD:g} USD)")
    for note in estimate["unverified"]:
        lines.append(f"  Aviso, dato no verificado: {note}")
    return "\n".join(lines)


# --- Conteo (funciones puras) ----------------------------------------------------------------------
def classify_reason(reason: Optional[str]) -> str:
    """`externa` si el fallo viene de la cuenta o del servicio (cuota, permisos, colision de nombre); si no, `plantilla`."""
    text = (reason or "").lower()
    return "externa" if any(pattern in text for pattern in EXTERNAL_PATTERNS) else "plantilla"


def resource_outcomes(logical_resources: Mapping[str, Mapping[str, Any]], events: List[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Estado final de cada recurso logico: el del evento mas reciente; sin eventos es `NO_CREADO`."""
    latest: Dict[str, Mapping[str, Any]] = {}
    failures: Dict[str, str] = {}
    for event in sorted(events, key=lambda e: e["at"]):
        latest[event["logical_id"]] = event
        if event["status"].endswith("_FAILED") and event.get("reason"):
            failures[event["logical_id"]] = event["reason"]
    outcomes = []
    for logical_id, resource in logical_resources.items():
        event = latest.get(logical_id)
        status = event["status"] if event else "NO_CREADO"
        item = {"logical_id": logical_id, "type": resource["Type"], "final_status": status, "at": event["at"] if event else None,
                "deployed": status == "CREATE_COMPLETE"}
        if not item["deployed"] and logical_id in failures:
            item["failure_cause"] = classify_reason(failures[logical_id])
            item["failure_reason"] = failures[logical_id][:300]
        outcomes.append(item)
    return outcomes


def _rate(deployed: int, total: int) -> Dict[str, Any]:
    return {"deployed": deployed, "total": total, "percent": round(100 * deployed / total, 1) if total else 0.0}


def tally(stacks: List[Mapping[str, Any]]) -> Dict[str, Any]:
    """Tasa_Desplegabilidad y sus variantes a partir de `stacks[*].resources` y `stacks[*].requires_container_image`."""
    every = [r for stack in stacks for r in stack["resources"]]
    external = [r for r in every if not r["deployed"] and r.get("failure_cause") == "externa"]
    without_container = [r for stack in stacks if not stack.get("requires_container_image") for r in stack["resources"]]
    return {
        "rate": _rate(sum(r["deployed"] for r in every), len(every)),
        "rate_excluding_external_causes": _rate(sum(r["deployed"] for r in every), len(every) - len(external)),
        "rate_excluding_container_image_templates": _rate(sum(r["deployed"] for r in without_container), len(without_container)),
        "external_failures": [{"logical_id": r["logical_id"], "type": r["type"], "cause": r.get("failure_reason", "")} for r in external],
    }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


# --- Ejecucion de comandos -----------------------------------------------------------------------
@dataclass
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class Runner:
    """Lanza `aws`, `sam`, `serverless` y PowerShell; el ejecutable se resuelve con `shutil.which` (PATH y PATHEXT)."""

    def __init__(self, env: Optional[Mapping[str, str]] = None):
        self.env = dict(env) if env is not None else None

    def run(self, argv: List[str], timeout: float = 7200, cwd: Optional[Path] = None) -> Result:
        executable = shutil.which(argv[0])
        if executable is None:
            return Result(127, "", f"no se encontro {argv[0]}")
        try:
            done = subprocess.run([executable, *argv[1:]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout, cwd=str(cwd) if cwd else None, env=self.env)
        except subprocess.TimeoutExpired:
            return Result(124, "", f"{argv[0]} no termino en {timeout:g} s")
        return Result(done.returncode, done.stdout, done.stderr)


def offline_run_block() -> Dict[str, Any]:
    """Bloque `run` sin invocar herramientas (solo git): se usa cuando no hay autorizacion y no se llama a nada."""
    return run_info.run_block(runner=lambda command, timeout=30: run_info.run_tool(command, timeout) if command[0] == "git" else None)


# --- Parametros ----------------------------------------------------------------------------------
class Unresolved(Exception):
    pass


def resolve_parameters(stack: Mapping[str, Any], env: Mapping[str, str], outputs: Mapping[str, Mapping[str, str]]):
    """Lista `K=V` para `--parameter-overrides` y lo que se registra (los secretos no se registran)."""
    overrides, recorded = [], {}
    for key, item in stack["parameters"].items():
        if item["origin"] == "literal":
            value = item["value"]
        elif item["origin"] == "env":
            if item["env"] not in env:
                raise Unresolved(f"falta la variable de entorno {item['env']}")
            value = env[item["env"]]
        else:
            value = (outputs.get(item["stack"]) or {}).get(item["output"])
            if value is None:
                raise Unresolved(f"el stack {item['stack']} no produjo la salida {item['output']}")
        overrides.append(f"{key}={value}")
        recorded[key] = "<secreto: no registrado>" if item.get("secret") else value
    return overrides, recorded


# --- Simulacro (sin AWS) -------------------------------------------------------------------------
def lint_errors(path: Path, region: str = "us-east-1") -> List[str]:
    """Errores de cfn-lint en la region de la autorizacion (`lint_all` revisa todas las regiones y falla con tipos que no existen en alguna)."""
    from cfnlint.api import lint

    matches = lint(Path(path).read_text(encoding="utf-8"), regions=[region])
    return [f"{m.rule.id} linea {m.linenumber}: {m.message}" for m in matches if str(m.rule.id).startswith("E")]


def simulacro(plan: Mapping[str, Any], rates: Mapping[str, Any], repo: Path = REPO, region: str = DEFAULT_REGION) -> Dict[str, Any]:
    """Simulacro previo: valida el plan, las plantillas y el costo sin invocar ninguna CLI (R22.6)."""
    problems: List[str] = []
    resources_by_stack: Dict[str, Dict[str, Dict[str, Any]]] = {}
    templates: Dict[str, Mapping[str, Any]] = {}
    exported: Dict[str, str] = {}
    names = [stack["name"] for stack in plan["stacks"]]
    for position, stack in enumerate(plan["stacks"]):
        path = Path(repo) / stack["template"]
        if not path.is_file():
            problems.append(f"{stack['name']}: no existe {stack['template']}")
            continue
        templates[stack["name"]] = load_template(path)
        problems += [f"{stack['name']}: {error}" for error in lint_errors(path)]
        declared = templates[stack["name"]].get("Parameters", {})
        for key in stack["parameters"]:
            if key not in declared:
                problems.append(f"{stack['name']}: la plantilla no declara el parametro {key}")
        for key, value in declared.items():
            if "Default" not in value and key not in stack["parameters"]:
                problems.append(f"{stack['name']}: falta el parametro obligatorio {key}")
        for key, item in stack["parameters"].items():
            if item["origin"] == "stack_output" and item["stack"] not in names[:position]:
                problems.append(f"{stack['name']}.{key}: depende de {item['stack']}, que no va antes")
        try:
            resources_by_stack[stack["name"]] = transformed_resources(templates[stack["name"]], region)
        except Exception as error:  # una plantilla que no se transforma tampoco se despliega
            problems.append(f"{stack['name']}: la transformacion SAM falla: {str(error)[:160]}")
    for module in plan.get("function_packages", {}).get("modules", []):
        handler = Path(repo) / plan["function_packages"]["handlers_root"] / "functions" / module["module"] / "handler.py"
        if not handler.is_file():
            problems.append(f"falta el handler de {module['module']}: {handler}")
    estimate = estimate_cost(resources_by_stack, rates, plan["session_hours"])
    return {"ok": not problems, "problems": problems, "estimate": estimate,
            "logical_resources": {name: len(resources) for name, resources in resources_by_stack.items()},
            "resources_by_stack": resources_by_stack}


# --- Despliegue ----------------------------------------------------------------------------------
def build_function_packages(plan: Mapping[str, Any], repo: Path, destination: Path) -> Dict[str, Path]:
    """Un .zip por modulo con `handler.py` en la raiz y `shared/`, tal como los entrego el Baseline (sin editarlos)."""
    root = Path(repo) / plan["function_packages"]["handlers_root"]
    Path(destination).mkdir(parents=True, exist_ok=True)
    packages = {}
    for module in plan["function_packages"]["modules"]:
        target = Path(destination) / f"{module['module']}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(root / "functions" / module["module"] / "handler.py", "handler.py")
            for path in sorted((root / "shared").rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    archive.write(path, "shared/" + path.relative_to(root / "shared").as_posix())
        packages[module["key"]] = target
    return packages


def describe_stack(runner: Runner, name: str, region: str):
    done = runner.run(["aws", "cloudformation", "describe-stacks", "--stack-name", name, "--region", region, "--output", "json"])
    if done.returncode != 0:
        return None, {}
    stack = json.loads(done.stdout)["Stacks"][0]
    return stack.get("StackStatus"), {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def read_events(runner: Runner, name: str, region: str) -> List[Dict[str, Any]]:
    done = runner.run(["aws", "cloudformation", "describe-stack-events", "--stack-name", name, "--region", region, "--output", "json"])
    if done.returncode != 0:
        return []
    return [{"logical_id": e["LogicalResourceId"], "status": e["ResourceStatus"], "reason": e.get("ResourceStatusReason", ""),
             "at": str(e["Timestamp"]), "type": e.get("ResourceType", "")}
            for e in json.loads(done.stdout)["StackEvents"] if e.get("ResourceType") != "AWS::CloudFormation::Stack"]


def deploy_stack(runner: Runner, stack: Mapping[str, Any], template: Path, bucket: str, region: str, overrides: List[str],
                 build_dir: Path) -> Result:
    if stack.get("build"):
        built = runner.run(["sam", "build", "--template-file", str(template), "--build-dir", str(build_dir)])
        if built.returncode != 0:
            return built
        template = Path(build_dir) / "template.yaml"
    command = ["sam", "deploy", "--template-file", str(template), "--stack-name", stack["name"], "--s3-bucket", bucket,
               "--s3-prefix", stack["name"], "--no-confirm-changeset", "--no-fail-on-empty-changeset", "--region", region]
    if stack.get("capabilities"):
        command += ["--capabilities", *stack["capabilities"]]
    if overrides:
        command += ["--parameter-overrides", *overrides]
    return runner.run(command)


def deploy_pass(runner: Runner, plan: Mapping[str, Any], stacks: List[Mapping[str, Any]], resources_by_stack: Mapping[str, Any],
                work: Path, repo: Path, region: str, bucket: str, env: Dict[str, str],
                hooks: Mapping[str, Callable[..., None]], out: Callable[[str], None]):
    """Primera pasada, una sola vez, en el orden del plan y sin editar ningun archivo generado."""
    outputs: Dict[str, Dict[str, str]] = {}
    results, supplied = [], {}
    secret = env.get("MET3_JWT_SECRET", "")
    for stack in stacks:
        logical = resources_by_stack[stack["name"]]
        entry: Dict[str, Any] = {"name": stack["name"], "template": stack["template"],
                                 "requires_container_image": bool(stack.get("requires_container_image")), "deploy_exit": None,
                                 "stack_status": None}
        try:
            overrides, recorded = resolve_parameters(stack, env, outputs)
        except Unresolved as problem:
            entry["not_attempted"] = str(problem)
            entry["resources"] = resource_outcomes(logical, [])
            results.append(entry)
            out(f"  {stack['name']}: no se intenta ({problem})")
            continue
        supplied[stack["name"]] = recorded
        if stack.get("prepare") in hooks:
            hooks[stack["prepare"]](stack=stack, work=work, plan=plan, repo=repo, runner=runner, bucket=bucket, region=region)
        template = Path(work) / Path(stack["template"]).relative_to("experiment/treatment-3") if str(stack["template"]).startswith("experiment/treatment-3/") else Path(repo) / stack["template"]
        done = deploy_stack(runner, stack, template, bucket, region, overrides, Path(work) / ".build" / stack["name"])
        entry["deploy_exit"] = done.returncode
        if done.returncode != 0:
            entry["error_excerpt"] = (done.stderr or done.stdout)[-500:].replace(secret, "<secreto>") if secret else (done.stderr or done.stdout)[-500:]
        status, stack_outputs = describe_stack(runner, stack["name"], region)
        entry["stack_status"] = status
        outputs[stack["name"]] = stack_outputs
        entry["resources"] = resource_outcomes(logical, read_events(runner, stack["name"], region))
        results.append(entry)
        out(f"  {stack['name']}: sam deploy termino con codigo {done.returncode}; estado {status}")
    return results, supplied


def cleanup(runner: Runner, region: str, script: Path = CLEANUP_SCRIPT, prefix: str = "kiro-migration") -> Dict[str, Any]:
    """Borra todo con `cleanup_infrastructure.ps1` y verifica que no quedan stacks del experimento ni el bucket de codigo."""
    shell = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
    done = runner.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Force", "-Region", region])
    stacks = runner.run(["aws", "cloudformation", "list-stacks", "--region", region, "--output", "json"])
    buckets = runner.run(["aws", "s3api", "list-buckets", "--output", "json"])
    remaining_stacks = sorted(s["StackName"] for s in (json.loads(stacks.stdout).get("StackSummaries", []) if stacks.returncode == 0 else [])
                              if s["StackName"].startswith(prefix) and s["StackStatus"] != "DELETE_COMPLETE")
    remaining_buckets = sorted(b["Name"] for b in (json.loads(buckets.stdout).get("Buckets", []) if buckets.returncode == 0 else [])
                               if b["Name"].startswith("kiro-lambda-code-"))
    verified = stacks.returncode == 0 and buckets.returncode == 0
    return {"script_exit": done.returncode, "verified": verified, "stacks_remaining": remaining_stacks,
            "buckets_remaining": remaining_buckets, "clean": verified and not remaining_stacks and not remaining_buckets}


def _default_hooks() -> Dict[str, Callable[..., None]]:
    def pip_install_authorizer(stack, work, plan, repo, runner, bucket, region):
        folder = Path(work) / "output" / "strangler" / "authorizer"
        runner.run([sys.executable, "-m", "pip", "install", "-r", str(folder / "requirements.txt"), "-t", str(folder), "--quiet"])

    def upload_function_packages(stack, work, plan, repo, runner, bucket, region):
        packages = build_function_packages(plan, repo, Path(work) / "packages")
        for key, archive in packages.items():
            runner.run(["aws", "s3", "cp", str(archive), f"s3://{bucket}/{key}", "--region", region])

    return {"pip_install_authorizer": pip_install_authorizer, "upload_function_packages": upload_function_packages}


# --- Medicion ------------------------------------------------------------------------------------
def _not_measured(result: Dict[str, Any], reason: str, **extra: Any) -> Dict[str, Any]:
    result.update({"status": "no medido", "reason": reason, **extra})
    return result


def measure(*, treatment: str = "t3", repo: Path = REPO, plan_path: Path = PLAN_FILE, rates_path: Path = RATES_FILE,
            authorization_path: Path = AUTHORIZATION_FILE, runner: Optional[Runner] = None, today: Optional[datetime.date] = None,
            confirm: bool = False, env: Optional[Mapping[str, str]] = None, out: Callable[[str], None] = print,
            run: Optional[Mapping[str, Any]] = None, hooks: Optional[Mapping[str, Callable[..., None]]] = None,
            work_dir: Optional[Path] = None, cleanup_script: Path = CLEANUP_SCRIPT, previous_cost: float = 0.0,
            baseline_stack: Optional[Mapping[str, Any]] = None, now: Optional[datetime.datetime] = None) -> Dict[str, Any]:
    """Protocolo completo. Devuelve el resultado (`deployability.json`); no escribe archivos en `experiment/results`."""
    runner = runner or Runner()
    env_vars = dict(os.environ if env is None else env)
    result: Dict[str, Any] = {"run": dict(run or offline_run_block()), "metric": "MET-3", "treatment": treatment}
    # A. autorizacion
    authorization = read_authorization(authorization_path, today)
    if not authorization.valid:
        return _not_measured(result, authorization.reason)
    result["authorization"] = {"file": "experiment/DEPLOY_AUTHORIZATION.md", "account": authorization.account, "region": authorization.region}
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    rates = json.loads(Path(rates_path).read_text(encoding="utf-8"))
    stacks = [dict(baseline_stack)] if treatment == "baseline" else list(plan["stacks"])
    if treatment == "baseline" and not baseline_stack:
        return _not_measured(result, "no hay Plantilla_Baseline_Empaquetada que desplegar")
    result["plan_sha256"] = sha256_file(plan_path)
    # B. SAM CLI y sam validate --lint
    version = runner.run(["sam", "--version"])
    if version.returncode != 0:
        return _not_measured(result, "SAM CLI no esta instalado o no responde. " + SAM_INSTALL_HELP)
    for stack in stacks:
        template = Path(repo) / stack["template"]
        linted = runner.run(["sam", "validate", "--lint", "--template-file", str(template), "--region", authorization.region])
        if linted.returncode != 0:
            return _not_measured(result, f"{stack['template']} no pasa `sam validate --lint`: {(linted.stderr or linted.stdout).strip()[:300]}")
    # C. cuenta y region de AWS CLI
    account = runner.run(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"])
    region = runner.run(["aws", "configure", "get", "region"])
    active_region = env_vars.get("AWS_DEFAULT_REGION") or env_vars.get("AWS_REGION") or region.stdout.strip()
    if account.returncode != 0 or account.stdout.strip() != authorization.account or active_region != authorization.region:
        return _not_measured(result, f"la cuenta o la region activas de AWS CLI no son las de la autorizacion "
                                     f"({authorization.account} y {authorization.region}); no se crea ningun recurso")
    # D. simulacro (sin AWS)
    plan_for_run = dict(plan, stacks=stacks)
    simulation = simulacro(plan_for_run, rates, repo, region=authorization.region)
    if not simulation["ok"]:
        return _not_measured(result, "el simulacro fallo: " + "; ".join(simulation["problems"][:3]), simulacro_problems=simulation["problems"])
    # E. costo
    estimate = simulation["estimate"]
    out(format_cost_list(estimate))
    total = round(previous_cost + estimate["total"], 2)
    result["cost_estimate_usd"] = {"per_hour": estimate["per_hour"], "session_hours": estimate["session_hours"], "total": estimate["total"],
                                   "shared_cap_total": total, "cap": COST_CAP_USD, "items": estimate["items"], "unverified": estimate["unverified"]}
    if total > COST_CAP_USD and not confirm:
        return _not_measured(result, f"la estimacion total ({total:.2f} USD) supera el tope de {COST_CAP_USD:g} USD: falta la confirmacion del investigador")
    # G. primera pasada, con limpieza el mismo dia aunque falle
    moment = now or datetime.datetime.now()
    bucket = f"kiro-lambda-code-{authorization.account}-{moment.strftime('%m%d%H%M')}"
    env_vars.setdefault("MET3_JWT_SECRET", secrets.token_urlsafe(32))
    env_vars["MET3_CODE_BUCKET"] = bucket
    created = False
    work = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="met3-"))
    deployed: List[Dict[str, Any]] = []
    supplied: Dict[str, Any] = {}
    try:
        shutil.copytree(Path(repo) / "experiment" / "treatment-3" / "output", work / "output", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        make = runner.run(["aws", "s3", "mb", f"s3://{bucket}", "--region", authorization.region])
        created = make.returncode == 0
        if not created:
            raise Stop(f"no se pudo crear el bucket de codigo: {make.stderr.strip()[:200]}")
        deployed, supplied = deploy_pass(runner, plan_for_run, stacks, simulation["resources_by_stack"], work, repo, authorization.region,
                                         bucket, env_vars, hooks if hooks is not None else _default_hooks(), out)
    except Stop as stop:
        result["stop_reason"] = str(stop)
    finally:
        cleaned = cleanup(runner, authorization.region, cleanup_script)
        if work_dir is None:
            shutil.rmtree(work, ignore_errors=True)
    result["cleanup"] = {"stacks_remaining": cleaned["stacks_remaining"], "buckets_remaining": cleaned["buckets_remaining"],
                         "script_exit": cleaned["script_exit"], "verified": cleaned["verified"], "clean": cleaned["clean"]}
    if not deployed:
        return _not_measured(result, result.get("stop_reason", "no se desplego ningun stack"))
    result["stacks"] = [{"name": s["name"], "template": s["template"], "stack_status": s["stack_status"], "deploy_exit": s["deploy_exit"],
                         **({"not_attempted": s["not_attempted"]} if "not_attempted" in s else {}),
                         **({"error_excerpt": s["error_excerpt"]} if "error_excerpt" in s else {}),
                         "resources": [{k: r[k] for k in ("logical_id", "type", "final_status", "at")}
                                       | ({"failure_cause": r["failure_cause"], "failure_reason": r["failure_reason"]} if "failure_cause" in r else {})
                                       for r in s["resources"]]} for s in deployed]
    result.update(tally(deployed))
    result.update({"status": "medido", "parameters_supplied": supplied, "phases_not_deployed": plan.get("phases_not_deployed", []),
                   "threshold_percent": THRESHOLD_PERCENT, "threshold_applies_to": "t3"})
    return result


# --- CLI -----------------------------------------------------------------------------------------
T3_NOT_MEASURED = "T3 todavia no se mide: falta la primera pasada con `sam deploy` (`measure_deployability.py --deploy`)"


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def baseline_block_from_packaging(packaging: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Bloque `baseline` cuando no hay plantilla que desplegar: `no aplicable` con motivo y evidencia, o `no medido` (nunca 0 %)."""
    if not packaging:
        return {"status": "no medido", "reason": "el intento sobre el Baseline no se ha hecho: falta "
                                                  "experiment/results/baseline-packaging.json (ejecuta `package_baseline.py`)"}
    attempt = dict(packaging.get("attempt") or {})
    if packaging.get("status") == "no aplicable":
        return {"status": "no aplicable", "reason": packaging.get("reason", ""), "attempt": attempt}
    return {"status": "no medido", "attempt": attempt, "reason": "el Baseline se empaqueto, pero no hay `baseline_stack` en el plan "
                                                                  "o todavia no se despliega (`--treatment baseline --deploy`)"}


def _stacks_estimate(plan: Mapping[str, Any], rates: Mapping[str, Any], stacks: List[Mapping[str, Any]],
                     region: str = DEFAULT_REGION) -> Dict[str, Any]:
    return simulacro(dict(plan, stacks=list(stacks)), rates, REPO, region=region)


def _t3_total(plan: Mapping[str, Any], rates: Mapping[str, Any], existing: Optional[Mapping[str, Any]],
              region: str = DEFAULT_REGION) -> float:
    """Estimacion de T3 que ya ocupa el tope compartido: la registrada en la medicion o, si no hay, la del simulacro."""
    recorded = ((existing or {}).get("cost_estimate_usd") or {}).get("total")
    if recorded is not None:
        return float(recorded)
    return float(_stacks_estimate(plan, rates, plan["stacks"], region)["estimate"]["total"])


def dry_run(args: argparse.Namespace, out: Callable[[str], None] = print) -> int:
    """Simulacro: no llama a AWS ni escribe la medicion; imprime la lista de recursos con costo y la estimacion."""
    plan = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
    rates = json.loads(RATES_FILE.read_text(encoding="utf-8"))
    authorization = read_authorization(AUTHORIZATION_FILE)
    region = authorization.region if authorization.valid and authorization.region else DEFAULT_REGION
    out("Simulacro sin llamadas a AWS (no es la medicion).")
    out("Autorizacion de despliegue: " + (f"vigente hasta {authorization.valid_until} (cuenta {authorization.account}, region {authorization.region})"
                                          if authorization.valid else f"NO vigente: {authorization.reason}"))
    previous = 0.0
    if args.treatment == "baseline":
        packaging = _read_json(PACKAGING_FILE)
        stack = plan.get("baseline_stack")
        if not stack or (packaging or {}).get("status") != "empaquetado":
            block = baseline_block_from_packaging(packaging)
            out(f"Baseline: {block['status']}: {block['reason']}")
            out("No hay plantilla del Baseline que desplegar; el total es solo el de T3.")
            return 0
        stacks = [stack]
        previous = _t3_total(plan, rates, _read_json(RESULT_FILE), region)
    else:
        stacks = plan["stacks"]
    simulation = _stacks_estimate(plan, rates, stacks, region)
    estimate = simulation["estimate"]
    out(format_cost_list(estimate))
    counts = simulation["logical_resources"]
    out(f"Recursos logicos tras la transformacion SAM: {sum(counts.values())} en {len(counts)} stacks "
        + "(" + ", ".join(f"{name}: {count}" for name, count in counts.items()) + ")")
    total = round(previous + estimate["total"], 2)
    out(f"Total bajo el tope compartido: {total:.2f} USD de {COST_CAP_USD:g} USD "
        + ("(hasta el tope se despliega sin pedir autorizacion nueva)" if total <= COST_CAP_USD
           else "(supera el tope: hace falta la confirmacion del investigador, `--confirm-over-cap`)"))
    if not simulation["ok"]:
        out("El simulacro fallo; no se desplegaria:")
        for problem in simulation["problems"]:
            out(f"  - {problem}")
        return 1
    out("El simulacro paso: plan, plantillas, parametros y costo son coherentes.")
    if args.output:
        note = {"metric": "MET-3", "kind": "simulacro (no es la medicion)", "treatment": args.treatment,
                "date": datetime.date.today().isoformat(), "run": offline_run_block(), "logical_resources": counts,
                "cost_estimate_usd": {"per_hour": estimate["per_hour"], "session_hours": estimate["session_hours"],
                                      "total": estimate["total"], "shared_cap_total": total, "cap": COST_CAP_USD,
                                      "items": estimate["items"], "unverified": estimate["unverified"]}}
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((json.dumps(note, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        out(f"Estimacion anotada en {target}")
    return 0


def deploy(args: argparse.Namespace, out: Callable[[str], None] = print) -> int:
    """Medicion con despliegue (solo con la orden explicita de Luis); escribe `deployability.json` fusionando T3 y Baseline."""
    target = Path(args.output) if args.output else RESULT_FILE
    existing = _read_json(target)
    if args.treatment == "t3" and (existing or {}).get("status") == "medido":
        out(f"Ya existe una medicion de T3 en {target}: MET-3 es el primer intento y no se repite. No se hace nada.")
        return 2
    if args.treatment == "baseline" and ((existing or {}).get("baseline") or {}).get("status") == "medido":
        out(f"Ya existe una medicion del Baseline en {target}: MET-3 es el primer intento y no se repite. No se hace nada.")
        return 2
    plan = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
    rates = json.loads(RATES_FILE.read_text(encoding="utf-8"))
    authorized = read_authorization(AUTHORIZATION_FILE).valid
    run = run_info.run_block() if authorized else offline_run_block()
    packaging = _read_json(PACKAGING_FILE)
    payload: Dict[str, Any] = dict(existing) if existing else {"run": run, "metric": "MET-3", "treatment": "t3",
                                                               "status": "no medido", "reason": T3_NOT_MEASURED}
    if args.treatment == "t3":
        payload = measure(treatment="t3", repo=REPO, plan_path=PLAN_FILE, rates_path=RATES_FILE, authorization_path=AUTHORIZATION_FILE,
                          confirm=args.confirm_over_cap, run=run, out=out)
        previous_block = (existing or {}).get("baseline")
        payload["baseline"] = previous_block if (previous_block or {}).get("status") == "medido" else baseline_block_from_packaging(packaging)
    else:
        stack = plan.get("baseline_stack")
        if not stack or (packaging or {}).get("status") != "empaquetado":
            payload["baseline"] = baseline_block_from_packaging(packaging)
        else:
            measured = measure(treatment="baseline", repo=REPO, plan_path=PLAN_FILE, rates_path=RATES_FILE,
                               authorization_path=AUTHORIZATION_FILE, confirm=args.confirm_over_cap, run=run, out=out,
                               previous_cost=_t3_total(plan, rates, existing), baseline_stack=stack)
            block = {key: value for key, value in measured.items() if key not in ("run", "metric", "treatment")}
            attempt = dict(packaging.get("attempt") or {})
            attempt["template"] = packaging.get("template")
            block["attempt"] = attempt
            payload["baseline"] = block
    run_info.write_result(target, payload)
    status = payload["status"] if args.treatment == "t3" else payload["baseline"]["status"]
    out(f"Resultado escrito en {target}: MET-3 de {args.treatment}: {status}.")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Medidor de desplegabilidad de MET-3 (T3 y, con --treatment baseline, el Baseline).")
    parser.add_argument("--treatment", choices=("t3", "baseline"), default="t3", help="tratamiento a medir (por defecto t3)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="simulacro: no llama a AWS ni escribe la medicion")
    mode.add_argument("--deploy", action="store_true", help="medicion con despliegue en AWS (solo con la orden explicita de Luis)")
    parser.add_argument("--confirm-over-cap", action="store_true",
                        help="confirma el despliegue cuando la estimacion supera el tope de 10 USD")
    parser.add_argument("--output", help="archivo de salida (con --deploy, por defecto experiment/results/deployability.json; "
                                         "con --dry-run solo se escribe si se indica)")
    args = parser.parse_args(argv)
    if not (args.dry_run or args.deploy):
        parser.error("indica --dry-run (simulacro sin AWS) o --deploy (medicion con despliegue; solo con la orden explicita de Luis)")
    return dry_run(args) if args.dry_run else deploy(args)


if __name__ == "__main__":
    raise SystemExit(main())