"""Ejecutables simulados `aws`, `sam`, `serverless`, `powershell` y `pwsh` para probar MET-3 sin AWS (tareas 25.3 y 25.9).

`FakeCli(directory).install(monkeypatch)` crea los cuatro ejecutables al inicio del `PATH`. Cada llamada se registra
(`calls()`), con una marca `mutating` si crearia, modificaria o eliminaria algo en AWS, y se contesta con la
configuracion de `set(...)`. Los ejecutables son archivos pequenos que lanzan este mismo modulo con el interprete de
Python: `aws` y compañia en Linux, `aws.cmd` y compañia en Windows (`shutil.which` los encuentra por PATHEXT).

Configuracion (todas las claves son opcionales):
  account, region                   respuesta de `aws sts get-caller-identity` y `aws configure get region`
  aws_version, sam_version          texto de `--version`
  sam_version_exit                  codigo de salida de `sam --version` (distinto de 0 simula "SAM CLI no instalado")
  sam_validate_exit                 codigo de salida de `sam validate` (numero, o {nombre de plantilla: codigo})
  deploy_exit                       {stack: codigo} de `sam deploy` (por defecto 0)
  stacks                            {stack: {"status", "events": [...], "outputs": {...}}} para describe-stacks/events
  remaining_stacks, remaining_buckets   lo que ve la verificacion posterior a la limpieza
  cleanup_exit                      codigo de salida de powershell/pwsh
  serverless                        {"version_exit", "package_exit", "stdout", "stderr", "template", "ssm_reads"}
                                    `serverless package` escribe `template` en `--package <carpeta>` o, sin esa opcion, en `.serverless/`
                                    del directorio actual (como el Framework real) y, por cada nombre de `ssm_reads`, registra la
                                    lectura `aws ssm get-parameter --name <nombre>` que el Framework real haria para resolver `${ssm:...}`
                                    (la lectura no es de escritura: `mutating` es falso)
"""
import json
import os
import stat
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

TOOLS = ("aws", "sam", "serverless", "powershell", "pwsh")
ENV_CONFIG = "FAKE_CLI_CONFIG"
ENV_LOG = "FAKE_CLI_LOG"
MUTATING_CLOUDFORMATION = {"create-stack", "update-stack", "delete-stack", "deploy", "create-change-set", "execute-change-set"}
MUTATING_S3 = {"mb", "cp", "mv", "rm", "rb", "sync"}
MUTATING_PREFIXES = ("create-", "put-", "delete-", "update-", "remove-", "empty-", "copy-", "upload-")
READ_ONLY_PREFIXES = ("describe-", "list-", "get-", "head-")
DEFAULTS: Dict[str, Any] = {
    "account": "123677442970", "region": "us-east-1", "aws_version": "aws-cli/2.43.7 Python/3.14.10 Windows/11 exe/AMD64",
    "sam_version": "SAM CLI, version 1.175.0", "sam_validate_exit": 0, "deploy_exit": {}, "stacks": {},
    "remaining_stacks": [], "remaining_buckets": [], "cleanup_exit": 0,
    "serverless": {"version_exit": 0, "package_exit": 0, "stdout": "", "stderr": "", "template": None, "ssm_reads": []},
}


def is_mutating(tool: str, args: List[str]) -> bool:
    """True si la llamada crearia, modificaria o eliminaria recursos (o ejecuta la limpieza)."""
    if tool in ("powershell", "pwsh"):
        return True
    if tool == "sam":
        return bool(args) and args[0] in ("deploy", "delete")
    if tool == "serverless":  # `package`, `print`, `info` y `--version` solo leen; estos tres crean, modifican o eliminan recursos
        return bool(args) and args[0] in ("deploy", "remove", "rollback")
    if tool != "aws" or not args:
        return False
    service, command = args[0], (args[1] if len(args) > 1 else "")
    if service == "s3":
        return command in MUTATING_S3
    if service == "cloudformation":
        return command in MUTATING_CLOUDFORMATION
    if command.startswith(READ_ONLY_PREFIXES):
        return False
    return command.startswith(MUTATING_PREFIXES)


class FakeCli:
    def __init__(self, directory: Path, **config: Any):
        self.directory = Path(directory)
        self.bin = self.directory / "bin"
        self.config_file = self.directory / "fake-cli-config.json"
        self.log_file = self.directory / "fake-cli-calls.jsonl"
        self.config: Dict[str, Any] = {key: (dict(value) if isinstance(value, dict) else value) for key, value in DEFAULTS.items()}
        self.set(**config)

    def set(self, **config: Any) -> "FakeCli":
        self.config.update(config)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.config_file.write_text(json.dumps(self.config), encoding="utf-8")
        return self

    def install(self, monkeypatch) -> "FakeCli":
        self.bin.mkdir(parents=True, exist_ok=True)
        self.log_file.write_text("", encoding="utf-8")
        for tool in TOOLS:
            if os.name == "nt":
                (self.bin / f"{tool}.cmd").write_text(f'@echo off\r\n"{sys.executable}" "{__file__}" {tool} %*\r\n', encoding="utf-8")
            else:
                path = self.bin / tool
                path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{__file__}" {tool} "$@"\n', encoding="utf-8")
                path.chmod(path.stat().st_mode | stat.S_IEXEC)
        monkeypatch.setenv("PATH", str(self.bin) + os.pathsep + os.environ.get("PATH", ""))
        monkeypatch.setenv(ENV_CONFIG, str(self.config_file))
        monkeypatch.setenv(ENV_LOG, str(self.log_file))
        for variable in ("AWS_PROFILE", "AWS_DEFAULT_REGION", "AWS_REGION"):
            monkeypatch.delenv(variable, raising=False)
        return self

    def calls(self, tool: Optional[str] = None) -> List[Dict[str, Any]]:
        if not self.log_file.is_file():
            return []
        found = [json.loads(line) for line in self.log_file.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [call for call in found if tool is None or call["tool"] == tool]

    def mutating_calls(self) -> List[Dict[str, Any]]:
        return [call for call in self.calls() if call["mutating"]]

    def commands(self, tool: Optional[str] = None) -> List[str]:
        return [" ".join([call["tool"], *call["args"]]) for call in self.calls(tool)]


# --- Proceso simulado -----------------------------------------------------------------------------
def _option(args: List[str], name: str) -> Optional[str]:
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None


def _events(stack: Dict[str, Any], name: str) -> Dict[str, Any]:
    rows = [{"StackId": name, "LogicalResourceId": e["logical_id"], "ResourceType": e.get("type", "AWS::Fake::Resource"),
             "ResourceStatus": e["status"], "ResourceStatusReason": e.get("reason", ""), "Timestamp": e.get("at", "2026-12-24T10:00:00+00:00")}
            for e in stack.get("events", [])]
    return {"StackEvents": list(reversed(rows))}


def handle(tool: str, args: List[str], config: Dict[str, Any]) -> (int, str, str):
    if tool in ("powershell", "pwsh"):
        return int(config["cleanup_exit"]), "limpieza simulada\n", ""
    if tool == "serverless":
        sls = dict(DEFAULTS["serverless"], **config.get("serverless", {}))
        if "--version" in args or "-v" in args:
            return int(sls["version_exit"]), "Framework Core: 3.40.0 (local)\n", sls["stderr"] if sls["version_exit"] else ""
        if args and args[0] == "package":
            for name in sls.get("ssm_reads", []):  # el Framework real resuelve `${ssm:...}` con lecturas de AWS (SDK, no la CLI)
                _record("aws", ["ssm", "get-parameter", "--name", name, "--with-decryption"])
            target = _option(args, "--package") or ".serverless"  # sin `--package`, el Framework escribe en `.serverless/`
            if int(sls["package_exit"]) == 0 and sls.get("template"):
                Path(target).mkdir(parents=True, exist_ok=True)
                (Path(target) / "cloudformation-template-update-stack.json").write_text(json.dumps(sls["template"]), encoding="utf-8")
            return int(sls["package_exit"]), sls["stdout"], sls["stderr"]
        return 0, "", ""
    if tool == "sam":
        if "--version" in args:
            code = int(config.get("sam_version_exit", 0))
            return code, "" if code else config["sam_version"] + "\n", "sam: SAM CLI no esta instalado (simulado)\n" if code else ""
        if args and args[0] == "validate":
            exit_code = config["sam_validate_exit"]
            if isinstance(exit_code, dict):
                template = Path(_option(args, "--template-file") or _option(args, "-t") or "").name
                exit_code = exit_code.get(template, 0)
            return int(exit_code), "", "error de validacion simulado\n" if exit_code else ""
        if args and args[0] == "build":
            build_dir = _option(args, "--build-dir")
            template = _option(args, "--template-file") or _option(args, "-t")
            if build_dir and template:
                Path(build_dir).mkdir(parents=True, exist_ok=True)
                (Path(build_dir) / "template.yaml").write_bytes(Path(template).read_bytes())  # copia fiel: sam build no reescribe la plantilla
            return 0, "", ""
        if args and args[0] == "deploy":
            stack = _option(args, "--stack-name") or ""
            code = int(config["deploy_exit"].get(stack, 0))
            return code, f"sam deploy simulado: {stack}\n", "Error: stack simulado\n" if code else ""
        return 0, "", ""
    # aws
    if "--version" in args:
        return 0, config["aws_version"] + "\n", ""
    if args[:2] == ["sts", "get-caller-identity"]:
        if "--query" in args:
            return 0, config["account"] + "\n", ""
        return 0, json.dumps({"UserId": "AIDAFAKE", "Account": config["account"], "Arn": "arn:aws:iam::" + config["account"] + ":user/prueba"}), ""
    if args[:3] == ["configure", "get", "region"]:
        return 0, config["region"] + "\n", ""
    if args[:2] == ["cloudformation", "describe-stack-events"]:
        stack = _option(args, "--stack-name") or ""
        data = config["stacks"].get(stack)
        return (0, json.dumps(_events(data, stack)), "") if data else (255, "", f"Stack [{stack}] does not exist\n")
    if args[:2] == ["cloudformation", "describe-stacks"]:
        stack = _option(args, "--stack-name") or ""
        data = config["stacks"].get(stack)
        if not data:
            return 255, "", f"Stack with id {stack} does not exist\n"
        outputs = [{"OutputKey": k, "OutputValue": v} for k, v in data.get("outputs", {}).items()]
        return 0, json.dumps({"Stacks": [{"StackName": stack, "StackStatus": data.get("status", "CREATE_COMPLETE"), "Outputs": outputs}]}), ""
    if args[:2] == ["cloudformation", "list-stacks"]:
        rows = [{"StackName": name, "StackStatus": status} for name, status in config["remaining_stacks"]]
        return 0, json.dumps({"StackSummaries": rows}), ""
    if args[:2] == ["s3api", "list-buckets"]:
        return 0, json.dumps({"Buckets": [{"Name": name} for name in config["remaining_buckets"]]}), ""
    return 0, "{}", ""


def _record(tool: str, args: List[str]) -> None:
    if os.environ.get(ENV_LOG):
        with open(os.environ[ENV_LOG], "a", encoding="utf-8") as log:
            log.write(json.dumps({"tool": tool, "args": args, "mutating": is_mutating(tool, args), "cwd": os.getcwd(),
                                  "at": time.time()}) + "\n")


def main(argv: List[str]) -> int:
    tool, args = argv[0], argv[1:]
    config = json.loads(Path(os.environ[ENV_CONFIG]).read_text(encoding="utf-8")) if os.environ.get(ENV_CONFIG) else dict(DEFAULTS)
    _record(tool, args)
    code, out, err = handle(tool, args, config)
    sys.stdout.write(out)
    sys.stderr.write(err)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))