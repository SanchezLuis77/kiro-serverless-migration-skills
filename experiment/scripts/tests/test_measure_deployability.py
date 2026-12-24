"""
Protocolo del Medidor de MET-3 con `aws`, `sam`, `serverless`, `powershell` y `pwsh` simulados (tarea 25.3; R22.2, R22.4 a R22.21).

Los ejecutables falsos (`skills/_test_support/fake_cli.py`) quedan al inicio del PATH, registran cada llamada y contestan
con respuestas de ejemplo; ninguna prueba llama a AWS ni instala nada. Casi todas las pruebas usan un repositorio sintetico
(tres plantillas, una de ellas SAM, mas una de imagen de contenedor y una plantilla del Baseline) con tarifas propias, para
que las cifras sean exactas y la prueba rapida; unas pocas leen el plan, las tarifas y la autorizacion reales.

  - R22.2     sin autorizacion vigente (ausente, revocada, vencida o incompleta) no hay ni una llamada y MET-3 es `no medido`;
  - R22.4     sin SAM CLI o con una plantilla que no pasa `sam validate --lint`, termina sin desplegar y dice por que;
  - R22.5     cuenta o region distintas de 123677442970 / us-east-1 terminan sin crear nada;
  - R22.6     el simulacro precede a todo despliegue, no invoca ninguna CLI y, si falla, no se despliega;
  - R22.7     lista de recursos con costo, estimacion por hora y total, con fuente y fecha, antes de crear nada;
  - R22.8     hasta 10 USD se despliega sin confirmar; mas de 10 USD espera la confirmacion;
  - R22.9     la limpieza se ejecuta aunque falle el despliegue y verifica que no quedan stacks ni bucket de codigo;
  - R22.10    una sola pasada, en el orden del plan, sin editar archivos y con los parametros declarados (secretos sin registrar);
  - R22.11-16 reglas de conteo (funciones puras y de extremo a extremo);
  - R22.17-18 Baseline con el mismo protocolo y el tope de 10 USD compartido con T3;
  - R22.20-21 `no aplicable` con motivo y evidencia, nunca 0 %; el umbral de 80 % solo para T3.

Rojo esperado (tarea 25.6): las tres pruebas `test_cli_*` llaman a `measure_deployability.main(argv)`, que aun no existe.
Su contrato: `main(argv)` devuelve 0, lee las rutas de las constantes del modulo (`REPO`, `PLAN_FILE`, `RATES_FILE`,
`AUTHORIZATION_FILE`, `RESULT_FILE`, `PACKAGING_FILE`) en el momento de ejecutarse, `--dry-run` no llama a `aws` ni escribe
`deployability.json`, y el bloque `baseline` de `deployability.json` copia `reason` y `attempt` de `baseline-packaging.json`
cuando el intento no es factible.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import pytest

import measure_deployability as md
import run_info
from _test_support.fake_cli import FakeCli

REPO = Path(__file__).resolve().parents[3]
REAL_PLAN = REPO / "experiment" / "treatment-3" / "deploy-plan.json"
REAL_RATES = REPO / "experiment" / "cost-rates.json"
REAL_AUTHORIZATION = REPO / "experiment" / "DEPLOY_AUTHORIZATION.md"
AUTH_TEXT = REAL_AUTHORIZATION.read_text(encoding="utf-8")

ACCOUNT, REGION = "123677442970", "us-east-1"
PREFIX = "kiro-migration"
NET, APP, OBS = f"{PREFIX}-net", f"{PREFIX}-app", f"{PREFIX}-obs"
CONTAINER, BASELINE = f"{PREFIX}-container", f"{PREFIX}-baseline"
OUT = "experiment/treatment-3/output"
BASELINE_TEMPLATE_PATH = "experiment/results/baseline-work/.serverless/cloudformation-template-update-stack.json"
TODAY = datetime.date(2026, 12, 24)
NOW = datetime.datetime(2026, 12, 24, 9, 5)
BUCKET = f"kiro-lambda-code-{ACCOUNT}-12240905"
SECRET = "valor-secreto-que-no-debe-registrarse-7f3a"
SECRET_MASK = "<secreto: no registrado>"
SECRET_ARN = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:app-AbCdEf"
HANDLER_ARN = f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:app-handler"
IMAGE = f"{ACCOUNT}.dkr.ecr.{REGION}.amazonaws.com/app:1"
RUN = {"commit": "a" * 40, "date": "2026-12-24", "python": "3.12.0",
       "tools": {"cfn-lint": "1.61.0", "sam": "1.175.0", "aws": "2.43.7", "docker": {"client": "29.0.0", "engine": None}},
       "postgres_image": "postgres:16-alpine"}
NET_IDS, APP_IDS, OBS_IDS, CONTAINER_IDS, BASELINE_IDS = (
    ["Address", "AppSecret", "Panel"], ["Handler", "HandlerRole"], ["Topic", "Param"], ["Image"], ["BaselineAddress", "BaselineParam"])
QUOTA = "Resource limit exceeded: concurrent executions quota (LimitExceededException)"
TEMPLATE_FAILURE = "Property validation failure: [Value of property {/Handler} does not match type {String}]"

# --- Plantillas sinteticas (validas para cfn-lint) ------------------------------------------------------------------
NET_TEMPLATE = """AWSTemplateFormatVersion: '2010-09-09'
Description: Red sintetica del Medidor (tres recursos con costo por hora)
Parameters:
  EnvironmentName:
    Type: String
Resources:
  Address:
    Type: AWS::EC2::EIP
    Properties:
      Domain: vpc
  AppSecret:
    Type: AWS::SecretsManager::Secret
    Properties:
      Description: !Sub '${EnvironmentName} secreto'
      GenerateSecretString:
        PasswordLength: 20
  Panel:
    Type: AWS::CloudWatch::Dashboard
    Properties:
      DashboardName: !Sub '${EnvironmentName}-panel'
      DashboardBody: '{"widgets": []}'
Outputs:
  SecretArn:
    Value: !Ref AppSecret
"""
APP_TEMPLATE = """AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: Aplicacion sintetica del Medidor (una funcion SAM son dos recursos logicos tras la transformacion)
Parameters:
  EnvironmentName:
    Type: String
  SecretArn:
    Type: String
  JwtKey:
    Type: String
    NoEcho: true
  CodeBucket:
    Type: String
Resources:
  Handler:
    Type: AWS::Serverless::Function
    Properties:
      Runtime: python3.12
      Handler: index.handler
      InlineCode: "def handler(event, context): return {}"
      Environment:
        Variables:
          SECRET_ARN: !Ref SecretArn
          JWT_KEY: !Ref JwtKey
          CODE_BUCKET: !Ref CodeBucket
          ENVIRONMENT: !Ref EnvironmentName
Outputs:
  HandlerArn:
    Value: !GetAtt Handler.Arn
"""
OBS_TEMPLATE = """AWSTemplateFormatVersion: '2010-09-09'
Description: Observabilidad sintetica del Medidor (depende de la salida del stack de la aplicacion)
Parameters:
  HandlerArn:
    Type: String
Resources:
  Topic:
    Type: AWS::SNS::Topic
    Properties:
      DisplayName: alarmas
  Param:
    Type: AWS::SSM::Parameter
    Properties:
      Type: String
      Value: !Ref HandlerArn
"""
CONTAINER_TEMPLATE = """AWSTemplateFormatVersion: '2010-09-09'
Description: Servicio sintetico que exige una imagen de contenedor propia (se representa con un parametro)
Parameters:
  ImageUri:
    Type: String
Resources:
  Image:
    Type: AWS::SSM::Parameter
    Properties:
      Type: String
      Value: !Ref ImageUri
"""
BASELINE_TEMPLATE = json.dumps({
    "AWSTemplateFormatVersion": "2010-09-09",
    "Resources": {"BaselineAddress": {"Type": "AWS::EC2::EIP", "Properties": {"Domain": "vpc"}},
                  "BaselineParam": {"Type": "AWS::SSM::Parameter", "Properties": {"Type": "String", "Value": "x"}}}}, indent=2)
TEMPLATE_FILES = {f"{OUT}/net/template-net.yaml": NET_TEMPLATE, f"{OUT}/app/template-app.yaml": APP_TEMPLATE,
                  f"{OUT}/obs/template-obs.yaml": OBS_TEMPLATE, f"{OUT}/container/template-container.yaml": CONTAINER_TEMPLATE,
                  BASELINE_TEMPLATE_PATH: BASELINE_TEMPLATE}

# Tarifas propias: EIP 0,40 USD/h; secreto y panel 36,50 USD/mes = 0,05 USD/h cada uno (730 h/mes); el panel no esta verificado.
RATES = {
    "version": "1.0.0", "region": REGION, "currency": "USD", "hours_per_month": 730, "consulted": "2026-12-01",
    "rates": [
        {"id": "eip_prueba", "resource_types": ["AWS::EC2::EIP"], "unit": "hora", "usd_per_unit": 0.4,
         "source": "https://precios.example/eip", "consulted": "2026-12-01", "status": "verificada",
         "price_list_published": "2026-11-30T00:00:00Z"},
        {"id": "secreto_prueba", "resource_types": ["AWS::SecretsManager::Secret"], "unit": "mes", "usd_per_unit": 36.5,
         "source": "https://precios.example/secretos", "consulted": "2026-12-01", "status": "verificada",
         "price_list_published": "2026-11-30T00:00:00Z"},
        {"id": "panel_prueba", "resource_types": ["AWS::CloudWatch::Dashboard"], "unit": "mes", "usd_per_unit": 36.5,
         "source": "https://precios.example/panel", "consulted": "2026-12-02", "status": "no verificada",
         "price_list_published": None, "unverified": ["valor sin confirmar en la fuente oficial"]}],
    "usage_based_not_estimated": {"reason": "se cobran por uso y la medicion no genera trafico"}}


def literal(value: str) -> Dict[str, Any]:
    return {"origin": "literal", "value": value}


def plan_dict(container: bool = False) -> Dict[str, Any]:
    stacks = [
        {"name": NET, "template": f"{OUT}/net/template-net.yaml", "build": False, "capabilities": [],
         "parameters": {"EnvironmentName": literal("taller")}, "requires_container_image": False},
        {"name": APP, "template": f"{OUT}/app/template-app.yaml", "build": False, "capabilities": ["CAPABILITY_IAM"],
         "parameters": {"EnvironmentName": literal("taller"),
                        "SecretArn": {"origin": "stack_output", "stack": NET, "output": "SecretArn"},
                        "JwtKey": {"origin": "env", "env": "MET3_JWT_SECRET", "secret": True},
                        "CodeBucket": {"origin": "env", "env": "MET3_CODE_BUCKET"}}, "requires_container_image": False},
        {"name": OBS, "template": f"{OUT}/obs/template-obs.yaml", "build": True, "capabilities": [],
         "parameters": {"HandlerArn": {"origin": "stack_output", "stack": APP, "output": "HandlerArn"}},
         "requires_container_image": False}]
    if container:
        stacks.append({"name": CONTAINER, "template": f"{OUT}/container/template-container.yaml", "build": False,
                       "capabilities": [], "parameters": {"ImageUri": {"origin": "env", "env": "MET3_IMAGE_URI"}},
                       "requires_container_image": True})
    return {"project_prefix": PREFIX, "environment_name": "taller", "code_bucket": "kiro-lambda-code-<cuenta>-<n>",
            "session_hours": 6, "deploy_tool": "sam deploy", "stacks": stacks, "final_phase": 5,
            "phases_not_deployed": [0, 1, 2, 3, 4]}


BASELINE_STACK = {"name": BASELINE, "template": BASELINE_TEMPLATE_PATH, "build": False, "capabilities": ["CAPABILITY_IAM"],
                  "parameters": {}, "requires_container_image": False}
PACKAGING_NOT_APPLICABLE = {
    "status": "no aplicable",
    "reason": "serverless package exige iniciar sesion en el Serverless Dashboard (cuenta o licencia); no se editaron archivos del Baseline",
    "attempt": {"procedure": "serverless package sobre una copia de trabajo y sam deploy con el mismo protocolo que T3",
                "time_box_hours": 4, "source_tree_sha256_before": "ab" * 32, "source_tree_sha256_after": "ab" * 32,
                "evidence": [{"command": "serverless package --stage taller", "exit_code": 1,
                              "output_excerpt": "Serverless Framework: login required (license)", "date": "2026-12-24"}]}}


# --- Eventos y respuestas del CloudFormation falso ----------------------------------------------------------------------
def event(logical_id: str, status: str, minute: int, reason: str = "") -> Dict[str, Any]:
    return {"logical_id": logical_id, "status": status, "reason": reason, "at": f"2026-12-24T10:{minute:02d}:00+00:00"}


def created(ids: List[str], start: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for position, logical_id in enumerate(ids):
        rows += [event(logical_id, "CREATE_IN_PROGRESS", start + 2 * position), event(logical_id, "CREATE_COMPLETE", start + 2 * position + 1)]
    return rows


def healthy_stacks() -> Dict[str, Any]:
    return {NET: {"status": "CREATE_COMPLETE", "events": created(NET_IDS, 0), "outputs": {"SecretArn": SECRET_ARN}},
            APP: {"status": "CREATE_COMPLETE", "events": created(APP_IDS, 10), "outputs": {"HandlerArn": HANDLER_ARN}},
            OBS: {"status": "CREATE_COMPLETE", "events": created(OBS_IDS, 20), "outputs": {}},
            CONTAINER: {"status": "CREATE_COMPLETE", "events": created(CONTAINER_IDS, 30), "outputs": {}},
            BASELINE: {"status": "CREATE_COMPLETE", "events": created(BASELINE_IDS, 40), "outputs": {}}}


def failed_app(reason: str) -> Dict[str, Any]:
    """El stack de la aplicacion falla: `Handler` queda en CREATE_FAILED y `HandlerRole`, ya creado, se borra al revertir."""
    return {"status": "ROLLBACK_COMPLETE", "outputs": {}, "events": [
        event("Handler", "CREATE_IN_PROGRESS", 10), event("HandlerRole", "CREATE_IN_PROGRESS", 11),
        event("HandlerRole", "CREATE_COMPLETE", 12), event("Handler", "CREATE_FAILED", 13, reason),
        event("HandlerRole", "DELETE_IN_PROGRESS", 15), event("HandlerRole", "DELETE_COMPLETE", 16)]}


# --- Banco de pruebas: repositorio sintetico, CLI falsas y espias ------------------------------------------------------
_REAL_LINT = md.lint_errors
_LINT_MEMO: Dict[Tuple[str, str], List[str]] = {}


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def authorization_text(kind: Optional[str] = None) -> str:
    text = AUTH_TEXT
    if kind == "revoked":
        return re.sub(r"(\*\*Estado:\*\* )\w+", r"\g<1>revocada", text)
    if kind == "incomplete":
        return re.sub(r"- \*\*Vigencia:\*\*[^\n]*\n", "", text)
    until = str(TODAY - datetime.timedelta(days=1)) if kind == "expired" else "2999-12-31"
    return re.sub(r"(\*\*Vigencia:\*\* hasta )\d{4}-\d{2}-\d{2}", r"\g<1>" + until, text)


CLI_NAMES = re.compile(r"(^|[\\/\s\"'])(aws|sam|serverless|pwsh|powershell|docker)(\.\w+)?([\s\"']|$)", re.IGNORECASE)


def forbid_processes(guard: pytest.MonkeyPatch) -> None:
    """Dentro del simulacro no se lanza ninguna CLI (`aws`, `sam`, `serverless`, PowerShell, Docker) por ninguna via.

    El registro de las CLI falsas no basta: en Windows un `subprocess.run(["aws", ...])` resolveria `aws.exe` y se saltaria el falso.
    Otros procesos del sistema (por ejemplo `ver`, que consulta `platform` al cargar el traductor SAM) no se bloquean."""
    real_popen, real_system = subprocess.Popen, os.system

    def guarded(args: Any, *more: Any, **options: Any) -> Any:
        command = args if isinstance(args, str) else " ".join(str(part) for part in args)
        if CLI_NAMES.search(command):
            raise AssertionError(f"el simulacro lanzo una CLI: {command[:80]}")
        return real_popen(args, *more, **options)

    def guarded_system(command: str) -> int:
        if CLI_NAMES.search(str(command)):
            raise AssertionError(f"el simulacro lanzo una CLI: {str(command)[:80]}")
        return real_system(command)
    guard.setattr(subprocess, "Popen", guarded)
    guard.setattr(os, "system", guarded_system)


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in Path(root).rglob("*") if p.is_file()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def hours(count: float) -> Callable[[Dict[str, Any]], None]:
    return lambda plan: plan.__setitem__("session_hours", count)


def values(args: List[str], flag: str) -> List[str]:
    index, found = args.index(flag) + 1, []
    while index < len(args) and not args[index].startswith("--"):
        found.append(args[index])
        index += 1
    return found


def option(args: List[str], flag: str) -> str:
    return args[args.index(flag) + 1]


class Lab:
    """Repositorio sintetico + ejecutables falsos al inicio del PATH + espias (lint, simulacro, salida impresa)."""

    def __init__(self, base: Path, monkeypatch, container: bool = False):
        self.base, self.mp = Path(base), monkeypatch
        self.repo, self.work = self.base / "repo", self.base / "work"
        self.plan = plan_dict(container)
        self.plan_path = self.repo / "experiment" / "treatment-3" / "deploy-plan.json"
        self.rates_path = self.repo / "experiment" / "cost-rates.json"
        self.auth_path = self.repo / "experiment" / "DEPLOY_AUTHORIZATION.md"
        self.result_path = self.repo / "experiment" / "results" / "deployability.json"
        self.packaging_path = self.repo / "experiment" / "results" / "baseline-packaging.json"
        self.output_dir = self.repo / "experiment" / "treatment-3" / "output"
        self.out: List[Tuple[str, int]] = []
        self.lint_calls: List[str] = []
        self.simulacro_calls: List[Tuple[int, int]] = []
        self.cli: FakeCli

    def write(self, auth: Optional[str] = None) -> None:
        for relative, text in TEMPLATE_FILES.items():
            put(self.repo / relative, text)
        put(self.plan_path, json.dumps(self.plan, indent=2))
        put(self.rates_path, json.dumps(RATES, indent=2))
        if auth != "absent":
            put(self.auth_path, authorization_text(auth))

    def install(self, fake: Optional[Dict[str, Any]] = None) -> None:
        config = dict(fake or {})
        config["stacks"] = {**healthy_stacks(), **config.get("stacks", {})}  # los stacks indicados sustituyen a los sanos
        self.cli = FakeCli(self.base / "fake", **config).install(self.mp)
        for tool in ("aws", "sam", "serverless", "pwsh", "powershell"):  # nada de esto puede resolverse fuera de la carpeta falsa
            assert Path(shutil.which(tool)).parent == self.cli.bin, tool

        def cached_lint(path: Path, region: str = REGION) -> List[str]:
            self.lint_calls.append(Path(path).name)
            key = (Path(path).read_text(encoding="utf-8"), region)
            if key not in _LINT_MEMO:  # cfn-lint real; solo se memoriza su resultado por contenido de plantilla
                _LINT_MEMO[key] = _REAL_LINT(path, region)
            return _LINT_MEMO[key]

        real_simulacro = md.simulacro

        def spy_simulacro(*args: Any, **kwargs: Any) -> Dict[str, Any]:
            """El simulacro no lanza ningun proceso (ni la CLI de AWS) ni deja rastro en el registro de llamadas."""
            start = len(self.cli.calls())
            try:
                with pytest.MonkeyPatch.context() as guard:
                    forbid_processes(guard)
                    return real_simulacro(*args, **kwargs)
            finally:
                self.simulacro_calls.append((start, len(self.cli.calls())))

        self.mp.setattr(md, "lint_errors", cached_lint)
        self.mp.setattr(md, "simulacro", spy_simulacro)

    def emit(self, text: str) -> None:
        self.out.append((text, len(self.cli.mutating_calls())))

    def measure_kwargs(self, treatment: str, env: Optional[Dict[str, str]], extra: Dict[str, Any]) -> Dict[str, Any]:
        noop = lambda **kwargs: None  # noqa: E731
        kwargs: Dict[str, Any] = dict(
            treatment=treatment, repo=self.repo, plan_path=self.plan_path, rates_path=self.rates_path,
            authorization_path=self.auth_path, today=TODAY, confirm=False, env={"MET3_JWT_SECRET": SECRET, **(env or {})},
            out=self.emit, run=dict(RUN), hooks={"pip_install_authorizer": noop, "upload_function_packages": noop},
            work_dir=self.work, now=NOW)
        if treatment == "baseline":
            kwargs["baseline_stack"] = dict(BASELINE_STACK)
        kwargs.update(extra)
        return kwargs

    def patch_module(self) -> None:
        """Las rutas que `main()` debe leer de las constantes del modulo, y el bloque `run` sin invocar herramientas."""
        for name, value in dict(REPO=self.repo, PLAN_FILE=self.plan_path, RATES_FILE=self.rates_path,
                                AUTHORIZATION_FILE=self.auth_path, RESULT_FILE=self.result_path,
                                PACKAGING_FILE=self.packaging_path).items():
            self.mp.setattr(md, name, value)
        self.mp.setattr(run_info, "run_block", lambda *args, **kwargs: dict(RUN))
        self.mp.delenv("MET3_JWT_SECRET", raising=False)


def make_lab(base: Path, monkeypatch, *, fake: Optional[Dict[str, Any]] = None, auth: Optional[str] = None,
             edit_plan: Optional[Callable[[Dict[str, Any]], None]] = None, setup: Optional[Callable[[Lab], None]] = None,
             container: bool = False) -> Lab:
    lab = Lab(base, monkeypatch, container)
    if edit_plan:
        edit_plan(lab.plan)
    lab.write(auth)
    if setup:
        setup(lab)
    lab.install(fake)
    return lab


@dataclass
class Scenario:
    lab: Lab
    result: Optional[Dict[str, Any]]
    error: Optional[BaseException]
    calls: List[Dict[str, Any]]
    tree_before: str
    tree_after: str

    @property
    def out(self) -> List[Tuple[str, int]]:
        return self.lab.out

    @property
    def lint_calls(self) -> List[str]:
        return self.lab.lint_calls

    @property
    def simulacro_calls(self) -> List[Tuple[int, int]]:
        return self.lab.simulacro_calls

    @property
    def commands(self) -> List[str]:
        return [" ".join([call["tool"], *call["args"]]) for call in self.calls]

    @property
    def mutating(self) -> List[Dict[str, Any]]:
        return [call for call in self.calls if call["mutating"]]

    @property
    def deploys(self) -> List[Dict[str, Any]]:
        return [call for call in self.calls if call["tool"] == "sam" and call["args"][:1] == ["deploy"]]

    @property
    def cleanup_calls(self) -> List[Dict[str, Any]]:
        return [call for call in self.calls if call["tool"] in ("pwsh", "powershell")]

    def positions(self, tool: str, *prefix: str) -> List[int]:
        return [i for i, call in enumerate(self.calls) if call["tool"] == tool and call["args"][:len(prefix)] == list(prefix)]

    def deploy_of(self, stack: str) -> Dict[str, Any]:
        return next(call for call in self.deploys if option(call["args"], "--stack-name") == stack)


def run_scenario(base: Path, *, treatment: str = "t3", fake: Optional[Dict[str, Any]] = None, auth: Optional[str] = None,
                 edit_plan: Optional[Callable[[Dict[str, Any]], None]] = None, setup: Optional[Callable[[Lab], None]] = None,
                 container: bool = False, env: Optional[Dict[str, str]] = None, **measure_kwargs: Any) -> Scenario:
    """Ejecuta `measure()` una vez dentro de su propio PATH falso y devuelve lo que paso (el PATH se restaura al salir)."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        lab = make_lab(base, monkeypatch, fake=fake, auth=auth, edit_plan=edit_plan, setup=setup, container=container)
        before = tree_hash(lab.output_dir)
        result, error = None, None
        try:
            result = md.measure(**lab.measure_kwargs(treatment, env, measure_kwargs))
        except Exception as problem:  # pylint: disable=broad-except
            error = problem
        return Scenario(lab, result, error, lab.cli.calls(), before, tree_hash(lab.output_dir))


def boom(**kwargs: Any) -> None:
    raise RuntimeError("falla simulada al preparar el stack")


def break_net_template(lab: Lab) -> None:
    path = lab.repo / f"{OUT}/net/template-net.yaml"
    put(path, NET_TEMPLATE.replace("Domain: vpc", "Domain: vpc\n      PropiedadInexistente: 1"))


def edit_stack(index: int, **changes: Any) -> Callable[[Dict[str, Any]], None]:
    return lambda plan: plan["stacks"][index].update(changes)


def drop_parameter(index: int, key: str) -> Callable[[Dict[str, Any]], None]:
    return lambda plan: plan["stacks"][index]["parameters"].pop(key)


def add_parameter(index: int, key: str, item: Dict[str, Any]) -> Callable[[Dict[str, Any]], None]:
    return lambda plan: plan["stacks"][index]["parameters"].__setitem__(key, item)


FAILING_BASELINE = {"deploy_exit": {BASELINE: 1}, "stacks": {BASELINE: {"status": "ROLLBACK_COMPLETE", "outputs": {}, "events": [
    event("BaselineAddress", "CREATE_FAILED", 40, TEMPLATE_FAILURE), event("BaselineParam", "DELETE_COMPLETE", 42)]}}}
SCENARIOS: Dict[str, Dict[str, Any]] = {
    "happy": {},
    # R22.2
    "auth_absent": dict(auth="absent"), "auth_revoked": dict(auth="revoked"), "auth_expired": dict(auth="expired"),
    "auth_incomplete": dict(auth="incomplete"), "baseline_auth_absent": dict(treatment="baseline", auth="absent"),
    # R22.4
    "sam_missing": dict(fake={"sam_version_exit": 127}),
    "baseline_sam_missing": dict(treatment="baseline", fake={"sam_version_exit": 127}),
    "sam_lint_fails": dict(fake={"sam_validate_exit": {"template-net.yaml": 1}}),
    "baseline_sam_lint_fails": dict(treatment="baseline", fake={"sam_validate_exit": {"cloudformation-template-update-stack.json": 1}}),
    # R22.5
    "account_differs": dict(fake={"account": "999999999999"}), "region_differs": dict(fake={"region": "eu-west-1"}),
    "region_env_differs": dict(env={"AWS_DEFAULT_REGION": "eu-west-1"}),
    "both_differ": dict(fake={"account": "999999999999", "region": "eu-west-1"}),
    "baseline_account_differs": dict(treatment="baseline", fake={"account": "999999999999"}),
    # R22.6: el simulacro falla
    "sim_undeclared_parameter": dict(edit_plan=add_parameter(0, "Bogus", literal("x"))),
    "sim_missing_parameter": dict(edit_plan=drop_parameter(1, "CodeBucket")),
    "sim_bad_order": dict(edit_plan=add_parameter(1, "SecretArn", {"origin": "stack_output", "stack": OBS, "output": "X"})),
    "sim_lint_error": dict(setup=break_net_template),
    # R22.8
    "cap_boundary": dict(edit_plan=hours(20)), "over_cap": dict(edit_plan=hours(21)),
    "over_cap_confirmed": dict(edit_plan=hours(21), confirm=True),
    # R22.9
    "app_fails": dict(fake={"deploy_exit": {APP: 1}, "stacks": {APP: failed_app(TEMPLATE_FAILURE)}}),
    "hook_raises": dict(edit_plan=edit_stack(1, prepare="boom"), hooks={"boom": boom}),
    "leftovers": dict(fake={"cleanup_exit": 1, "remaining_stacks": [
        [f"{PREFIX}-vpc", "DELETE_FAILED"], [BASELINE, "DELETE_FAILED"], ["otro-sistema", "CREATE_COMPLETE"],
        [f"{PREFIX}-viejo", "DELETE_COMPLETE"]], "remaining_buckets": [BUCKET, "otro-bucket"]}),
    # R22.13
    "app_external": dict(fake={"deploy_exit": {APP: 1}, "stacks": {APP: failed_app(QUOTA)}}),
    # R22.14, R22.15
    "container_without_image": dict(container=True),
    "container_with_image": dict(container=True, env={"MET3_IMAGE_URI": IMAGE}),
    # R22.17, R22.18, R22.21
    "baseline": dict(treatment="baseline"),
    "baseline_fails": dict(treatment="baseline", fake=FAILING_BASELINE),
}


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    """`scenarios("nombre")`: cada escenario se ejecuta una sola vez por modulo y lo comparten las pruebas que lo usan."""
    cache: Dict[str, Scenario] = {}

    def get(name: str) -> Scenario:
        if name not in cache:
            cache[name] = run_scenario(tmp_path_factory.mktemp(name), **SCENARIOS[name])
        return cache[name]
    return get


def stack_result(result: Dict[str, Any], name: str) -> Dict[str, Any]:
    return next(stack for stack in result["stacks"] if stack["name"] == name)


# =====================================================================================================================
# R22.2: sin Autorizacion_Despliegue vigente no se llama a nada y MET-3 es `no medido`
# =====================================================================================================================
def test_the_real_authorization_document_is_read_with_account_region_and_inclusive_validity():
    registered = datetime.date.fromisoformat(md.read_authorization(REAL_AUTHORIZATION, TODAY).registered)
    auth = md.read_authorization(REAL_AUTHORIZATION, registered)
    assert auth.valid and (auth.account, auth.region) == (ACCOUNT, REGION)
    last = datetime.date.fromisoformat(auth.valid_until)
    assert last >= registered
    assert md.read_authorization(REAL_AUTHORIZATION, last).valid  # `hasta ... (inclusive)`
    expired = md.read_authorization(REAL_AUTHORIZATION, last + datetime.timedelta(days=1))
    assert not expired.valid and "vencio" in expired.reason


@pytest.mark.parametrize("name, needle", [
    ("auth_absent", "falta DEPLOY_AUTHORIZATION.md"), ("auth_revoked", "revocada"), ("auth_expired", "vencio"),
    ("auth_incomplete", "no tiene cuenta"), ("baseline_auth_absent", "falta DEPLOY_AUTHORIZATION.md")])
def test_without_a_valid_authorization_nothing_is_called_and_met3_is_not_measured(scenarios, name, needle):
    run = scenarios(name)
    assert run.error is None
    result = run.result
    assert result["status"] == "no medido" and needle in result["reason"]
    assert run.calls == [] and run.mutating == []  # ni lecturas: el protocolo termina antes de tocar nada
    assert run.lint_calls == [] and run.simulacro_calls == []  # y no se estima con cfn-lint ni con sam validate
    assert not {"rate", "stacks", "cost_estimate_usd", "parameters_supplied"} & set(result)
    assert run_info.validate_result(result) == []


def test_the_offline_run_block_used_without_authorization_calls_only_git(tmp_path, monkeypatch):
    lab = make_lab(tmp_path, monkeypatch)
    block = md.offline_run_block()
    assert run_info.validate_run(block) == [] and lab.cli.calls() == []


# =====================================================================================================================
# R22.4: sin SAM CLI o con una plantilla que no pasa `sam validate --lint`
# =====================================================================================================================
@pytest.mark.parametrize("name", ["sam_missing", "baseline_sam_missing"])
def test_without_sam_cli_it_stops_with_the_reason_and_the_install_instructions(scenarios, name):
    run = scenarios(name)
    reason = run.result["reason"]
    assert run.result["status"] == "no medido" and "SAM CLI no esta instalado" in reason
    assert "Instala SAM CLI" in reason and "sam --version" in reason and "REPRODUCIR.md" in reason
    assert run.mutating == [] and run.commands == ["sam --version"]  # ni validate ni AWS
    assert run_info.validate_result(run.result) == []


@pytest.mark.parametrize("name, template", [("sam_lint_fails", "template-net.yaml"),
                                            ("baseline_sam_lint_fails", "cloudformation-template-update-stack.json")])
def test_a_template_that_fails_sam_validate_lint_stops_without_deploying(scenarios, name, template):
    run = scenarios(name)
    assert run.result["status"] == "no medido"
    assert template in run.result["reason"] and "sam validate --lint" in run.result["reason"]
    assert run.mutating == [] and not run.positions("aws") and not run.deploys
    assert run.lint_calls == [] and run.simulacro_calls == []


def test_every_planned_template_is_validated_with_sam_validate_lint_before_anything_else(scenarios):
    run = scenarios("happy")
    plan = json.loads(run.lab.plan_path.read_text(encoding="utf-8"))
    validations = [call["args"] for call in run.calls if call["tool"] == "sam" and call["args"][:1] == ["validate"]]
    assert [option(args, "--template-file") for args in validations] == [str(run.lab.repo / s["template"]) for s in plan["stacks"]]
    assert all("--lint" in args and option(args, "--region") == REGION for args in validations)
    assert run.commands[0] == "sam --version"
    assert max(run.positions("sam", "validate")) < min(run.positions("aws"))


# =====================================================================================================================
# R22.5: cuenta o region distintas
# =====================================================================================================================
@pytest.mark.parametrize("name", ["account_differs", "region_differs", "region_env_differs", "both_differ", "baseline_account_differs"])
def test_a_different_account_or_region_stops_without_creating_anything(scenarios, name):
    run = scenarios(name)
    result = run.result
    assert result["status"] == "no medido" and ACCOUNT in result["reason"] and REGION in result["reason"]
    assert "no se crea ningun recurso" in result["reason"]
    assert run.mutating == [] and not run.deploys and not run.positions("aws", "s3")
    assert {tuple(call["args"][:2]) for call in run.calls if call["tool"] == "aws"} <= {("sts", "get-caller-identity"), ("configure", "get")}
    assert run.simulacro_calls == [] and not {"rate", "stacks"} & set(result)


# =====================================================================================================================
# R22.6: el simulacro precede al despliegue, no invoca ninguna CLI y, si falla, no se despliega
# =====================================================================================================================
def test_the_dry_run_makes_no_cli_call_and_precedes_the_first_creation(scenarios):
    run = scenarios("happy")
    assert len(run.simulacro_calls) == 1
    start, end = run.simulacro_calls[0]
    assert start == end, "el simulacro llamo a una CLI"
    assert all(not call["mutating"] for call in run.calls[:start])
    assert run.calls[start]["mutating"] and run.commands[start].startswith(f"aws s3 mb s3://{BUCKET}")  # lo primero que crea algo
    assert {"sts", "configure"} <= {call["args"][0] for call in run.calls[:start] if call["tool"] == "aws"}  # tras comprobar cuenta y region


def test_the_dry_run_of_the_planned_stacks_invokes_no_cli_and_counts_the_sam_transformation(tmp_path, monkeypatch):
    lab = make_lab(tmp_path, monkeypatch)
    simulation = md.simulacro(lab.plan, RATES, lab.repo)
    assert simulation["ok"], simulation["problems"]
    assert lab.cli.calls() == []
    assert simulation["logical_resources"] == {NET: 3, APP: 2, OBS: 2}  # la funcion SAM son dos recursos logicos
    assert {r["Type"] for r in simulation["resources_by_stack"][APP].values()} == {"AWS::Lambda::Function", "AWS::IAM::Role"}


@pytest.mark.parametrize("name, problem", [
    ("sim_undeclared_parameter", f"{NET}: la plantilla no declara el parametro Bogus"),
    ("sim_missing_parameter", f"{APP}: falta el parametro obligatorio CodeBucket"),
    ("sim_bad_order", f"{APP}.SecretArn: depende de {OBS}, que no va antes"),
    ("sim_lint_error", f"{NET}: E")])
def test_when_the_dry_run_fails_nothing_is_deployed(scenarios, name, problem):
    run = scenarios(name)
    result = run.result
    assert result["status"] == "no medido" and result["reason"].startswith("el simulacro fallo")
    assert any(item.startswith(problem) for item in result["simulacro_problems"]), result["simulacro_problems"]
    assert len(run.simulacro_calls) == 1 and run.simulacro_calls[0][0] == run.simulacro_calls[0][1]
    assert run.mutating == [] and not run.deploys and not run.cleanup_calls
    assert not {"rate", "stacks"} & set(result)


# =====================================================================================================================
# R22.7: lista de recursos con costo y estimacion por hora y total, con fuente y fecha, antes de crear nada
# =====================================================================================================================
def test_the_cost_list_and_the_estimate_are_shown_before_anything_is_created(scenarios):
    run = scenarios("happy")
    shown = [(text, created_before) for text, created_before in run.out if "Recursos con costo" in text]
    assert len(shown) == 1 and shown[0][1] == 0
    text = shown[0][0]
    for resource_type in ("AWS::EC2::EIP", "AWS::SecretsManager::Secret", "AWS::CloudWatch::Dashboard"):
        assert resource_type in text
    for source in ("https://precios.example/eip", "https://precios.example/secretos", "https://precios.example/panel"):
        assert source in text
    assert "consultada el 2026-12-01" in text and "consultada el 2026-12-02" in text and "tarifa no verificada" in text
    assert "0.5000 USD por hora x 6 h = 3.00 USD" in text and "tope 10 USD" in text
    assert "Aviso, dato no verificado: panel_prueba" in text
    estimate = run.result["cost_estimate_usd"]
    assert (estimate["per_hour"], estimate["session_hours"], estimate["total"]) == (0.5, 6, 3.0)
    assert {item["id"]: item["usd_per_hour"] for item in estimate["items"]} == {"eip_prueba": 0.4, "secreto_prueba": 0.05, "panel_prueba": 0.05}
    assert all(item["source"].startswith("https://") and item["consulted"] for item in estimate["items"])


def test_estimate_cost_converts_monthly_rates_and_multiplies_by_the_session_hours():
    resources = {"s": {"A": {"Type": "AWS::EC2::EIP"}, "B": {"Type": "AWS::SecretsManager::Secret"}, "C": {"Type": "AWS::Lambda::Function"}}}
    estimate = md.estimate_cost(resources, RATES, 6)
    assert {i["resource_type"]: i["usd_per_hour"] for i in estimate["items"]} == {"AWS::EC2::EIP": 0.4, "AWS::SecretsManager::Secret": 0.05}
    assert (estimate["per_hour"], estimate["total"]) == (0.45, 2.7)  # la funcion no tiene tarifa por hora: no se estima
    assert estimate["usage_based_not_estimated"] == RATES["usage_based_not_estimated"]["reason"]


def test_aurora_and_rds_proxy_are_priced_per_acu_and_nat_gateway_per_hour_with_the_real_rates():
    real = json.loads(REAL_RATES.read_text(encoding="utf-8"))
    rate = {item["id"]: item for item in real["rates"]}
    resources = {"rds": {
        "Cluster": {"Type": "AWS::RDS::DBCluster", "Properties": {"ServerlessV2ScalingConfiguration": {"MinCapacity": 0.5, "MaxCapacity": 4}}},
        "Writer": {"Type": "AWS::RDS::DBInstance"}, "Reader": {"Type": "AWS::RDS::DBInstance"},
        "Proxy": {"Type": "AWS::RDS::DBProxy"}, "Nat": {"Type": "AWS::EC2::NatGateway"}}}
    per_type = {i["resource_type"]: i["usd_per_hour"] for i in md.estimate_cost(resources, real, 1)["items"]}
    assert per_type["AWS::RDS::DBInstance"] == pytest.approx(2 * 4 * rate["aurora_serverless_v2_postgresql"]["usd_per_unit"])
    assert per_type["AWS::RDS::DBProxy"] == pytest.approx(rate["rds_proxy_serverless_v2"]["usd_per_unit"] * rate["rds_proxy_serverless_v2"]["assumed_units"])
    assert per_type["AWS::EC2::NatGateway"] == pytest.approx(rate["nat_gateway"]["usd_per_unit"])


@pytest.fixture(scope="module")
def real_simulation(tmp_path_factory):
    plan = json.loads(REAL_PLAN.read_text(encoding="utf-8"))
    rates = json.loads(REAL_RATES.read_text(encoding="utf-8"))
    with pytest.MonkeyPatch.context() as monkeypatch:
        cli = FakeCli(tmp_path_factory.mktemp("real-plan-cli")).install(monkeypatch)
        forbid_processes(monkeypatch)
        simulation = md.simulacro(plan, rates, REPO)
        calls = cli.calls()
    return plan, rates, simulation, calls


def test_the_real_plan_passes_the_dry_run_without_cli_calls_and_counts_resources_after_the_sam_transformation(real_simulation):
    plan, _, simulation, calls = real_simulation
    assert simulation["ok"], simulation["problems"]
    assert calls == []
    assert list(simulation["logical_resources"]) == [stack["name"] for stack in plan["stacks"]]
    declared = {s["name"]: md.load_template(REPO / s["template"])["Resources"] for s in plan["stacks"]}
    assert all(simulation["logical_resources"][name] >= len(resources) for name, resources in declared.items())
    assert sum(simulation["logical_resources"].values()) > sum(len(resources) for resources in declared.values())  # AWS::Serverless::* se expande
    presigned = f"{PREFIX}-presigned-lambda"
    assert simulation["logical_resources"][presigned] > len(declared[presigned])  # funcion y API de SAM: de 2 a 7 recursos logicos
    types = {r["Type"] for resources in simulation["resources_by_stack"].values() for r in resources.values()}
    assert not {t for t in types if t.startswith("AWS::Serverless::")}


def test_the_real_plan_cost_list_names_nat_gateway_aurora_and_rds_proxy_with_source_and_date(real_simulation):
    plan, _, simulation, _ = real_simulation
    estimate = simulation["estimate"]
    by_type = {item["resource_type"]: item for item in estimate["items"]}
    assert {"AWS::EC2::NatGateway", "AWS::RDS::DBInstance", "AWS::RDS::DBProxy"} <= set(by_type)
    for item in estimate["items"]:
        assert item["source"].startswith("https://") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", item["consulted"]), item["id"]
    assert estimate["total"] == round(estimate["per_hour"] * plan["session_hours"], 2)
    text = md.format_cost_list(estimate)
    assert "AWS::EC2::NatGateway" in text and "AWS::RDS::DBProxy" in text and "USD por hora" in text


# =====================================================================================================================
# R22.8: hasta 10 USD despliega sin pedir autorizacion nueva; mas de 10 USD espera la confirmacion
# =====================================================================================================================
@pytest.mark.parametrize("name, total", [("happy", 3.0), ("cap_boundary", 10.0)])
def test_up_to_the_cap_it_deploys_without_asking_for_a_new_authorization(scenarios, name, total):
    run = scenarios(name)
    assert run.result["cost_estimate_usd"]["total"] == total and total <= md.COST_CAP_USD
    assert run.result["status"] == "medido" and len(run.deploys) == 3


def test_over_the_cap_it_waits_for_the_confirmation_and_creates_nothing(scenarios):
    run = scenarios("over_cap")
    result = run.result
    assert result["cost_estimate_usd"]["total"] == 10.5 and result["cost_estimate_usd"]["total"] > md.COST_CAP_USD
    assert result["status"] == "no medido" and "supera el tope de 10 USD" in result["reason"] and "confirmacion" in result["reason"]
    assert any("Recursos con costo" in text for text, _ in run.out)  # la lista se presento antes de esperar
    assert run.mutating == [] and not run.deploys and not run.cleanup_calls
    assert not {"rate", "stacks"} & set(result)


def test_with_the_users_confirmation_it_deploys_above_the_cap(scenarios):
    run = scenarios("over_cap_confirmed")
    assert run.result["cost_estimate_usd"]["total"] == 10.5 and run.result["status"] == "medido" and len(run.deploys) == 3
    assert not any(call["mutating"] for call in run.calls[:run.simulacro_calls[0][1]])


# =====================================================================================================================
# R22.9: limpieza el mismo dia, aunque falle el despliegue, con verificacion
# =====================================================================================================================
def test_cleanup_runs_after_the_deployment_and_verifies_stacks_and_the_code_bucket(scenarios):
    run = scenarios("happy")
    assert len(run.cleanup_calls) == 1
    args = run.cleanup_calls[0]["args"]
    assert option(args, "-File").endswith("cleanup_infrastructure.ps1") and "-Force" in args and option(args, "-Region") == REGION
    cleanup_at = run.positions(run.cleanup_calls[0]["tool"])[0]
    assert cleanup_at > max(run.positions("sam", "deploy"))
    listing = run.positions("aws", "cloudformation", "list-stacks") + run.positions("aws", "s3api", "list-buckets")
    assert len(listing) == 2 and min(listing) > cleanup_at  # la verificacion lee despues de borrar
    assert run.result["cleanup"] == {"stacks_remaining": [], "buckets_remaining": [], "script_exit": 0, "verified": True, "clean": True}


@pytest.mark.parametrize("name", ["app_fails", "hook_raises"])
def test_cleanup_runs_even_when_the_deployment_fails(scenarios, name):
    run = scenarios(name)
    assert len(run.cleanup_calls) == 1
    cleanup_at = run.positions(run.cleanup_calls[0]["tool"])[0]
    assert run.positions("aws", "s3", "mb")[0] < cleanup_at  # el bucket de codigo ya existia: la limpieza lo cubre
    assert min(run.positions("aws", "cloudformation", "list-stacks") + run.positions("aws", "s3api", "list-buckets")) > cleanup_at


def test_cleanup_runs_when_a_hook_raises_and_the_error_is_not_swallowed(scenarios):
    run = scenarios("hook_raises")
    assert isinstance(run.error, RuntimeError) and "falla simulada" in str(run.error)
    assert [option(call["args"], "--stack-name") for call in run.deploys] == [NET]  # el stack de la aplicacion no llego a desplegarse


def test_cleanup_reports_the_kiro_migration_stacks_and_the_code_bucket_that_remain(scenarios):
    cleanup = scenarios("leftovers").result["cleanup"]
    assert cleanup["stacks_remaining"] == sorted([f"{PREFIX}-vpc", BASELINE])  # `otro-sistema` y los DELETE_COMPLETE no cuentan
    assert cleanup["buckets_remaining"] == [BUCKET]
    assert cleanup["script_exit"] == 1 and cleanup["verified"] is True and cleanup["clean"] is False


# =====================================================================================================================
# R22.10: una sola pasada, en el orden del plan, sin editar archivos, con los parametros declarados
# =====================================================================================================================
def test_the_first_attempt_is_a_single_pass_in_the_order_of_the_plan(scenarios):
    run = scenarios("happy")
    assert [option(call["args"], "--stack-name") for call in run.deploys] == [NET, APP, OBS]  # una vez cada uno, sin reintentos
    assert len(run.positions("aws", "s3", "mb")) == 1 and run.positions("aws", "s3", "mb")[0] < run.positions("sam", "deploy")[0]
    assert run.positions("sam", "build") and run.positions("sam", "build")[0] < run.positions("sam", "deploy")[2]  # `build: true` del ultimo stack
    for stack in (NET, APP, OBS):  # tras cada despliegue, estado y eventos del stack
        assert any(c["args"][:2] == ["cloudformation", "describe-stack-events"] and option(c["args"], "--stack-name") == stack
                   for c in run.calls if c["tool"] == "aws")


def test_a_failing_stack_is_not_retried_and_the_next_stacks_follow_the_plan(scenarios):
    run = scenarios("app_fails")
    assert [option(call["args"], "--stack-name") for call in run.deploys] == [NET, APP]  # APP una sola vez; OBS no se intenta
    assert not any(call["args"][:1] == ["deploy"] and OBS in call["args"] for call in run.calls)


def test_sam_deploy_uses_the_declared_flags_the_code_bucket_and_only_the_declared_parameters(scenarios):
    run = scenarios("happy")
    plan = json.loads(run.lab.plan_path.read_text(encoding="utf-8"))
    for stack in plan["stacks"]:
        args = run.deploy_of(stack["name"])["args"]
        assert option(args, "--s3-bucket") == BUCKET and option(args, "--region") == REGION and "--no-confirm-changeset" in args
        assert (values(args, "--capabilities") if "--capabilities" in args else []) == stack["capabilities"]
        supplied = dict(item.split("=", 1) for item in values(args, "--parameter-overrides"))
        assert set(supplied) == set(stack["parameters"])  # ni mas ni menos que los declarados
    app = dict(item.split("=", 1) for item in values(run.deploy_of(APP)["args"], "--parameter-overrides"))
    assert app == {"EnvironmentName": "taller", "SecretArn": SECRET_ARN, "JwtKey": SECRET, "CodeBucket": BUCKET}  # SecretArn viene del stack previo
    assert run.calls[run.positions("aws", "s3", "mb")[0]]["args"][2] == f"s3://{BUCKET}"  # `kiro-lambda-code-<cuenta>-<n>`


def test_no_generated_file_is_edited_and_each_template_is_deployed_as_generated(scenarios):
    run = scenarios("happy")
    assert run.tree_before == run.tree_after
    plan = json.loads(run.lab.plan_path.read_text(encoding="utf-8"))
    for stack in plan["stacks"]:
        deployed = Path(option(run.deploy_of(stack["name"])["args"], "--template-file"))
        assert deployed.read_bytes() == (run.lab.repo / stack["template"]).read_bytes(), stack["name"]
        assert run.lab.work in deployed.parents  # se despliega la copia de trabajo, no el original


def test_the_supplied_parameter_values_are_recorded_and_secrets_are_not(scenarios):
    run = scenarios("happy")
    supplied = run.result["parameters_supplied"]
    assert supplied[NET] == {"EnvironmentName": "taller"} and supplied[OBS] == {"HandlerArn": HANDLER_ARN}
    assert supplied[APP] == {"EnvironmentName": "taller", "SecretArn": SECRET_ARN, "JwtKey": SECRET_MASK, "CodeBucket": BUCKET}
    assert SECRET not in json.dumps(run.result) and not any(SECRET in text for text, _ in run.out)
    assert run_info.validate_result(run.result) == []


# =====================================================================================================================
# R22.11 a R22.16: reglas de conteo (funciones puras y de extremo a extremo)
# =====================================================================================================================
LOGICAL = {name: {"Type": "AWS::Fake::" + name} for name in "ABCDE"}


def outcome_map(logical, events):
    return {item["logical_id"]: item for item in md.resource_outcomes(logical, events)}


def test_the_unit_of_counting_is_the_logical_resource_after_the_sam_transformation(tmp_path):
    put(tmp_path / "app.yaml", APP_TEMPLATE)
    put(tmp_path / "net.yaml", NET_TEMPLATE)
    app, net = md.load_template(tmp_path / "app.yaml"), md.load_template(tmp_path / "net.yaml")
    after = md.transformed_resources(app)
    assert len(app["Resources"]) == 1 and set(after) == {"Handler", "HandlerRole"}
    assert {r["Type"] for r in after.values()} == {"AWS::Lambda::Function", "AWS::IAM::Role"}
    assert md.transformed_resources(net) == net["Resources"]  # sin Transform no se expande nada


# La transformacion SAM no depende de la configuracion local de AWS (CI limpio: sin region en el entorno ni en ~/.aws)
def clean_aws_environment(monkeypatch, base: Path) -> None:
    for name in ("AWS_DEFAULT_REGION", "AWS_REGION", "AWS_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(base / "no-existe-config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(base / "no-existe-cred"))


def load_app(base: Path) -> Dict[str, Any]:
    put(base / "app.yaml", APP_TEMPLATE)
    return md.load_template(base / "app.yaml")


def test_the_sam_transformation_needs_no_aws_region_in_the_environment_or_in_the_aws_config(tmp_path, monkeypatch):
    import boto3

    app = load_app(tmp_path)
    clean_aws_environment(monkeypatch, tmp_path)
    assert boto3.session.Session().region_name is None  # control: es el entorno de un CI limpio, samtranslator solo no transformaria
    after = md.transformed_resources(app)
    assert set(after) == {"Handler", "HandlerRole"}
    assert {r["Type"] for r in after.values()} == {"AWS::Lambda::Function", "AWS::IAM::Role"}


@pytest.mark.parametrize("previous", [None, "eu-west-1"])
def test_the_transformation_leaves_the_environment_as_it_found_it(tmp_path, monkeypatch, previous):
    app = load_app(tmp_path)
    clean_aws_environment(monkeypatch, tmp_path)
    if previous:
        monkeypatch.setenv("AWS_DEFAULT_REGION", previous)
    before = dict(os.environ)
    md.transformed_resources(app)
    assert dict(os.environ) == before and os.environ.get("AWS_DEFAULT_REGION") == previous


def test_the_environment_is_restored_even_when_the_sam_transformation_fails(tmp_path, monkeypatch):
    broken = load_app(tmp_path)
    broken["Resources"]["Handler"]["Properties"].pop("InlineCode")  # una funcion SAM sin codigo no se transforma
    clean_aws_environment(monkeypatch, tmp_path)
    before = dict(os.environ)
    with pytest.raises(Exception) as caught:
        md.transformed_resources(broken)
    assert "Region" not in str(caught.value), caught.value  # falla por la plantilla, no por la region
    assert dict(os.environ) == before and "AWS_DEFAULT_REGION" not in os.environ


def test_the_transformation_uses_the_requested_region_and_not_the_one_already_set(tmp_path, monkeypatch):
    import samtranslator.translator.transform as sam_module

    app = load_app(tmp_path)
    clean_aws_environment(monkeypatch, tmp_path)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")  # otra region ya fijada no manda: el resultado no depende de la maquina
    seen: List[Optional[str]] = []
    real_transform = sam_module.transform

    def spy_transform(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        seen.append(os.environ.get("AWS_DEFAULT_REGION"))  # la region que ve samtranslator (boto3) dentro de la llamada
        return real_transform(*args, **kwargs)

    monkeypatch.setattr(sam_module, "transform", spy_transform)
    east = md.transformed_resources(app, region="us-east-1")
    west = md.transformed_resources(app, region="us-west-2")
    default = md.transformed_resources(app)
    assert md.DEFAULT_REGION == "us-east-1"
    assert seen == ["us-east-1", "us-west-2", md.DEFAULT_REGION]
    assert set(east) == set(west) == set(default) == {"Handler", "HandlerRole"}
    assert {k: v["Type"] for k, v in east.items()} == {k: v["Type"] for k, v in west.items()}
    assert os.environ["AWS_DEFAULT_REGION"] == "eu-west-1"


def test_the_final_state_and_the_instant_of_each_resource_come_from_its_latest_event():
    events = [event("A", "CREATE_COMPLETE", 12), event("A", "CREATE_IN_PROGRESS", 11), event("B", "CREATE_FAILED", 13, "motivo")]
    found = outcome_map({k: LOGICAL[k] for k in "ABC"}, events)
    assert (found["A"]["final_status"], found["A"]["at"], found["A"]["deployed"]) == ("CREATE_COMPLETE", "2026-12-24T10:12:00+00:00", True)
    assert (found["B"]["final_status"], found["B"]["deployed"]) == ("CREATE_FAILED", False)
    assert (found["C"]["final_status"], found["C"]["at"], found["C"]["deployed"]) == ("NO_CREADO", None, False)  # fallo previo: nunca se creo
    assert all(found[name]["type"] == LOGICAL[name]["Type"] for name in "ABC")


def test_a_resource_reverted_with_the_stack_counts_as_not_deployed():
    events = [event("A", "CREATE_COMPLETE", 1), event("A", "DELETE_IN_PROGRESS", 5), event("A", "DELETE_COMPLETE", 6)]
    found = outcome_map({"A": LOGICAL["A"]}, events)["A"]
    assert found["final_status"] == "DELETE_COMPLETE" and found["deployed"] is False and "failure_cause" not in found


@pytest.mark.parametrize("reason, cause", [
    (QUOTA, "externa"), ("User: arn:aws:iam::123677442970:user/x is not authorized to perform: lambda:CreateFunction", "externa"),
    ("API: s3:CreateBucket Access Denied", "externa"),
    ("Resource of type 'AWS::Lambda::Function' with identifier 'app-handler' already exists.", "externa"),
    (TEMPLATE_FAILURE, "plantilla"), ("Template format error: Unresolved resource dependencies [X]", "plantilla"), ("", "plantilla"), (None, "plantilla")])
def test_quota_permission_and_name_collision_failures_are_external_and_the_rest_are_not(reason, cause):
    assert md.classify_reason(reason) == cause


def test_a_failure_cause_is_kept_when_the_rollback_later_deletes_the_failed_resource():
    events = [event("A", "CREATE_FAILED", 1, QUOTA), event("A", "DELETE_COMPLETE", 4)]
    found = outcome_map({"A": LOGICAL["A"]}, events)["A"]
    assert found["deployed"] is False and found["failure_cause"] == "externa" and found["failure_reason"].startswith("Resource limit")


def _stack(deployed, failed=(), external=(), container=False):
    logical = {f"R{i}": {"Type": "AWS::Fake::R"} for i in range(deployed + len(failed) + len(external))}
    ids, events = list(logical), []
    for position, logical_id in enumerate(ids):
        if position < deployed:
            events.append(event(logical_id, "CREATE_COMPLETE", position))
        elif position < deployed + len(failed):
            events.append(event(logical_id, "CREATE_FAILED", position, TEMPLATE_FAILURE))
        else:
            events.append(event(logical_id, "CREATE_FAILED", position, QUOTA))
    return {"requires_container_image": container, "resources": md.resource_outcomes(logical, events)}


def test_the_rate_is_deployed_over_total_in_zero_to_one_and_external_failures_are_reported_aside():
    stacks = [_stack(3, failed=["x"], external=["y"])]
    tallied = md.tally(stacks)
    assert tallied["rate"] == {"deployed": 3, "total": 5, "percent": 60.0}
    assert tallied["rate_excluding_external_causes"] == {"deployed": 3, "total": 4, "percent": 75.0}  # sensibilidad
    assert [(f["logical_id"], f["cause"]) for f in tallied["external_failures"]] == [("R4", QUOTA)]
    for key in ("rate", "rate_excluding_external_causes", "rate_excluding_container_image_templates"):
        assert 0 <= tallied[key]["deployed"] <= tallied[key]["total"] and 0.0 <= tallied[key]["percent"] <= 100.0
    assert md.tally([_stack(0, failed=["x", "y"])])["rate"] == {"deployed": 0, "total": 2, "percent": 0.0}


def test_excluding_the_container_image_templates_is_reported_next_to_the_rate_with_them():
    tallied = md.tally([_stack(3), _stack(0, failed=["x", "y"], container=True)])
    assert tallied["rate"] == {"deployed": 3, "total": 5, "percent": 60.0}
    assert tallied["rate_excluding_container_image_templates"] == {"deployed": 3, "total": 3, "percent": 100.0}
    assert tallied["rate_excluding_container_image_templates"]["percent"] >= tallied["rate"]["percent"]


def test_more_failed_resources_never_raise_the_rate():
    base = md.tally([_stack(4)])["rate"]["percent"]
    worse = md.tally([_stack(4, failed=["x"])])["rate"]["percent"]
    worst = md.tally([_stack(4, failed=["x"], external=["y"])])["rate"]["percent"]
    assert base >= worse >= worst


def test_a_failure_in_one_stack_leaves_the_dependent_stack_not_attempted_and_its_resources_not_deployed(scenarios):
    run = scenarios("app_fails")
    result = run.result
    app, obs = stack_result(result, APP), stack_result(result, OBS)
    assert {r["logical_id"]: r["final_status"] for r in app["resources"]} == {"Handler": "CREATE_FAILED", "HandlerRole": "DELETE_COMPLETE"}
    assert all(r["at"] for r in app["resources"]) and app["deploy_exit"] == 1 and app["stack_status"] == "ROLLBACK_COMPLETE"
    assert {r["logical_id"]: r["final_status"] for r in obs["resources"]} == {"Topic": "NO_CREADO", "Param": "NO_CREADO"}
    assert "HandlerArn" in obs["not_attempted"] and obs["deploy_exit"] is None
    assert result["status"] == "medido" and result["rate"] == {"deployed": 3, "total": 7, "percent": 42.9}
    assert result["external_failures"] == [] and result["rate_excluding_external_causes"] == result["rate"]  # causa de plantilla: no se excluye
    assert {"Address", "AppSecret", "Panel"} == {r["logical_id"] for r in stack_result(result, NET)["resources"] if r["final_status"] == "CREATE_COMPLETE"}


def test_an_external_cause_is_not_deployed_is_listed_aside_and_the_rate_without_it_is_reported(scenarios):
    result = scenarios("app_external").result
    assert result["rate"] == {"deployed": 3, "total": 7, "percent": 42.9}
    assert result["external_failures"] == [{"logical_id": "Handler", "type": "AWS::Lambda::Function", "cause": QUOTA}]
    assert result["rate_excluding_external_causes"] == {"deployed": 3, "total": 6, "percent": 50.0}
    handler = next(r for r in stack_result(result, APP)["resources"] if r["logical_id"] == "Handler")
    assert handler["failure_cause"] == "externa" and handler["final_status"] == "CREATE_FAILED"


def test_the_container_image_template_is_validated_statically_and_not_deployed_without_an_image(scenarios):
    run = scenarios("container_without_image")
    result = run.result
    assert str(run.lab.repo / f"{OUT}/container/template-container.yaml") in [
        option(c["args"], "--template-file") for c in run.calls if c["tool"] == "sam" and c["args"][:1] == ["validate"]]  # sam validate --lint
    assert "template-container.yaml" in run.lint_calls  # y cfn-lint en el simulacro
    assert [option(c["args"], "--stack-name") for c in run.deploys] == [NET, APP, OBS]
    assert "MET3_IMAGE_URI" in stack_result(result, CONTAINER)["not_attempted"]
    assert result["rate"] == {"deployed": 7, "total": 8, "percent": 87.5}
    assert result["rate_excluding_container_image_templates"] == {"deployed": 7, "total": 7, "percent": 100.0}  # con y sin la exclusion


def test_the_container_image_template_is_deployed_when_the_image_is_parameterized(scenarios):
    run = scenarios("container_with_image")
    assert option(run.deploy_of(CONTAINER)["args"], "--stack-name") == CONTAINER
    assert dict(i.split("=", 1) for i in values(run.deploy_of(CONTAINER)["args"], "--parameter-overrides")) == {"ImageUri": IMAGE}
    assert run.result["rate"] == {"deployed": 8, "total": 8, "percent": 100.0}
    assert run.result["rate_excluding_container_image_templates"] == {"deployed": 7, "total": 7, "percent": 100.0}  # la variante sin imagen siempre se informa


def test_the_phases_not_deployed_and_the_threshold_of_t3_are_declared(scenarios):
    result = scenarios("happy").result
    assert result["phases_not_deployed"] == [0, 1, 2, 3, 4]
    assert result["rate"] == {"deployed": 7, "total": 7, "percent": 100.0}
    assert (result["threshold_percent"], result["threshold_applies_to"]) == (80, "t3") == (md.THRESHOLD_PERCENT, "t3")



# =====================================================================================================================
# R22.17, R22.18, R22.20, R22.21: el Baseline
# =====================================================================================================================
PROTOCOL = ["sam --version", "sam validate", "aws sts get-caller-identity", "aws configure get", "aws s3 mb", "sam deploy",
            "aws cloudformation describe-stacks", "aws cloudformation describe-stack-events", "limpieza",
            "aws cloudformation list-stacks", "aws s3api list-buckets"]


def milestones(run: Scenario) -> List[str]:
    """Pasos del protocolo en el orden en que aparecen por primera vez (sin `sam build`, que solo piden algunos stacks)."""
    labels: List[str] = []
    for call in run.calls:
        tool, args = call["tool"], call["args"]
        label = "limpieza" if tool in ("pwsh", "powershell") else f"sam {args[0]}" if tool == "sam" else " ".join(["aws", *args[:2]])
        if label != "sam build" and label not in labels:
            labels.append(label)
    return labels


def test_the_baseline_follows_the_same_protocol_as_t3_on_the_packaged_template(scenarios):
    run, t3 = scenarios("baseline"), scenarios("happy")
    assert milestones(t3) == PROTOCOL and milestones(run) == PROTOCOL
    assert run.result["status"] == "medido" and run.result["treatment"] == "baseline"
    assert [option(c["args"], "--stack-name") for c in run.deploys] == [BASELINE] and BASELINE.startswith(f"{PREFIX}-baseline")
    assert option(run.deploy_of(BASELINE)["args"], "--template-file").endswith("cloudformation-template-update-stack.json")
    assert len(run.cleanup_calls) == 1 and run.result["cleanup"]["clean"] is True
    assert run.result["rate"] == {"deployed": 2, "total": 2, "percent": 100.0}
    assert [e["logical_id"] for e in stack_result(run.result, BASELINE)["resources"]] == BASELINE_IDS


def test_the_cleanup_check_that_covers_t3_also_covers_the_baseline_stack_prefix(scenarios):
    assert BASELINE.startswith(PREFIX) and BASELINE in scenarios("leftovers").result["cleanup"]["stacks_remaining"]


def test_the_threshold_of_80_percent_applies_only_to_t3_even_in_the_baseline_result(scenarios):
    for name in ("happy", "baseline"):
        result = scenarios(name).result
        assert (result["threshold_percent"], result["threshold_applies_to"]) == (80, "t3"), name


def test_a_baseline_attempted_and_failed_is_a_measured_rate_not_a_not_applicable_result(scenarios):
    result = scenarios("baseline_fails").result
    assert result["status"] == "medido" and result["rate"] == {"deployed": 0, "total": 2, "percent": 0.0}
    assert run_info.validate_result(result) == []


def test_the_baseline_estimate_is_added_to_the_t3_estimate_under_the_same_cap_of_10_usd(scenarios, tmp_path):
    t3_total = scenarios("happy").result["cost_estimate_usd"]["total"]
    baseline = run_scenario(tmp_path, treatment="baseline", previous_cost=t3_total)
    estimate = baseline.result["cost_estimate_usd"]
    assert (t3_total, estimate["total"], estimate["shared_cap_total"], estimate["cap"]) == (3.0, 2.4, 5.4, 10.0)
    assert baseline.result["status"] == "medido" and len(baseline.deploys) == 1


@pytest.mark.parametrize("session_hours, previous, deploys", [(17, 8.5, False), (17, 3.2, True), (6, 7.6, True), (6, 7.7, False)])
def test_the_baseline_waits_for_confirmation_when_both_estimates_together_exceed_the_cap(tmp_path, session_hours, previous, deploys):
    """Cada estimacion por separado cabe en el tope (T3: 0,5 USD/h; Baseline: 0,4 USD/h); la suma es lo que se compara con 10 USD."""
    run = run_scenario(tmp_path, treatment="baseline", edit_plan=hours(session_hours), previous_cost=previous)
    estimate = run.result["cost_estimate_usd"]
    assert estimate["total"] == round(0.4 * session_hours, 2) and estimate["shared_cap_total"] == round(previous + estimate["total"], 2)
    if deploys:
        assert run.result["status"] == "medido" and len(run.deploys) == 1
    else:
        assert estimate["total"] <= md.COST_CAP_USD < estimate["shared_cap_total"]
        assert run.result["status"] == "no medido" and "supera el tope" in run.result["reason"]
        assert run.mutating == [] and not run.deploys


def test_the_baseline_confirmed_by_the_user_deploys_above_the_shared_cap(tmp_path):
    run = run_scenario(tmp_path, treatment="baseline", edit_plan=hours(17), previous_cost=8.5, confirm=True)
    assert run.result["status"] == "medido" and run.result["cost_estimate_usd"]["shared_cap_total"] == 15.3 and len(run.deploys) == 1


# =====================================================================================================================
# La CLI (tarea 25.6): rojo hasta que exista `main()`
# =====================================================================================================================
def test_cli_dry_run_calls_no_aws_and_prints_the_cost_list_without_writing_the_measurement(tmp_path, monkeypatch, capsys):
    lab = make_lab(tmp_path, monkeypatch)
    lab.patch_module()
    code = md.main(["--dry-run"])
    shown = capsys.readouterr().out
    assert code == 0
    assert lab.cli.calls("aws") == [] and lab.cli.mutating_calls() == []
    assert "Recursos con costo" in shown and "AWS::EC2::EIP" in shown and "USD por hora" in shown
    assert not lab.result_path.exists()  # el simulacro no es la medicion


def test_cli_baseline_without_a_packaged_template_is_not_applicable_with_reason_and_evidence_and_never_zero(tmp_path, monkeypatch):
    lab = make_lab(tmp_path, monkeypatch)
    lab.patch_module()
    put(lab.packaging_path, json.dumps(PACKAGING_NOT_APPLICABLE))
    assert "baseline_stack" not in lab.plan
    code = md.main(["--treatment", "baseline", "--deploy"])
    block = json.loads(lab.result_path.read_text(encoding="utf-8"))["baseline"]
    assert code == 0
    assert block["status"] == "no aplicable" and block["reason"] == PACKAGING_NOT_APPLICABLE["reason"]
    assert block["attempt"]["evidence"] == PACKAGING_NOT_APPLICABLE["attempt"]["evidence"]
    assert not {"rate", "improvement"} & set(block) and "percent" not in json.dumps(block)  # nunca 0 %
    assert run_info.validate_status_block(block, "baseline") == []
    assert not [c for c in lab.cli.calls() if c["tool"] == "sam" and c["args"][:1] == ["deploy"]]  # no hay nada que desplegar
    assert not [c for c in lab.cli.calls("aws") if c["mutating"]]


def test_cli_deploy_writes_deployability_json_with_the_t3_rate_and_a_valid_baseline_block(tmp_path, monkeypatch):
    lab = make_lab(tmp_path, monkeypatch)
    lab.patch_module()
    code = md.main(["--deploy"])
    data = json.loads(lab.result_path.read_text(encoding="utf-8"))
    assert code == 0 and data["status"] == "medido" and data["rate"] == {"deployed": 7, "total": 7, "percent": 100.0}
    assert (data["threshold_percent"], data["threshold_applies_to"]) == (80, "t3")
    assert run_info.validate_result(data) == []
    assert run_info.validate_status_block(data["baseline"], "baseline") == []


# =====================================================================================================================
# Empaquetado de funciones del hook `upload_function_packages` (defecto encontrado en la primera pasada real del 2026-12-24)
# =====================================================================================================================
def test_build_function_packages_creates_the_destination_folder_and_one_zip_per_module(tmp_path):
    """La primera pasada real fallo con FileNotFoundError: la carpeta `packages` no existia y los hooks de las pruebas eran no-op."""
    import zipfile

    plan = json.loads(md.PLAN_FILE.read_text(encoding="utf-8"))
    destination = tmp_path / "work" / "packages"
    assert not destination.exists()
    packages = md.build_function_packages(plan, md.REPO, destination)
    modules = plan["function_packages"]["modules"]
    assert sorted(packages) == sorted(module["key"] for module in modules)
    for module in modules:
        archive = packages[module["key"]]
        assert archive == destination / f"{module['module']}.zip" and archive.is_file()
        names = zipfile.ZipFile(archive).namelist()
        assert "handler.py" in names and any(name.startswith("shared/") for name in names)
        assert not any("__pycache__" in name for name in names)


def test_the_default_upload_hook_builds_the_packages_and_copies_each_one_to_the_code_bucket(tmp_path):
    class Recorder:
        def __init__(self):
            self.calls = []

        def run(self, argv, timeout=7200, cwd=None):
            self.calls.append(list(argv))
            return md.Result(0, "", "")

    plan = json.loads(md.PLAN_FILE.read_text(encoding="utf-8"))
    runner, work = Recorder(), tmp_path / "work"
    md._default_hooks()["upload_function_packages"](stack={}, work=work, plan=plan, repo=md.REPO, runner=runner,
                                                   bucket="kiro-lambda-code-test", region="us-east-1")
    keys = [module["key"] for module in plan["function_packages"]["modules"]]
    assert [call[:3] for call in runner.calls] == [["aws", "s3", "cp"]] * len(keys)
    assert [call[4] for call in runner.calls] == [f"s3://kiro-lambda-code-test/{key}" for key in keys]
    assert all(Path(call[3]).is_file() for call in runner.calls)