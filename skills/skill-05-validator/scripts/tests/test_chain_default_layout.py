"""
test_chain_default_layout.py — La cadena Skill 01 → 05 debe validar con la
disposición de carpetas por defecto.

Defecto corregido: el Skill 05 esperaba `strangler/template-dynamodb.yaml` y
`strangler/authorizer-function/`, pero el Skill 03 genera la tabla DynamoDB dentro de
`template-authorizer.yaml` y el código en `authorizer/`. Con las salidas por defecto, la
validación fallaba (2 errores, 2/3 gaps críticos) aunque la infraestructura estuviera bien.

Tarea 16.14 (R26.5, R25.1; `docs/ITERACION_SKILL_05.md`, filas 16 y 19): la clase `TestChainWithGenerateAll` ejecuta la
cadena 01 a 05 completa, con `--generate all` y la disposición por defecto, sobre una copia de la cadena de arriba:

  - el Validador termina con código 0 y escribe las cuatro salidas de validación, `observability/` y `operations/`;
  - cfn-lint no da ningún Error en NINGUNA plantilla de `serverless-output/` (las 27 de los Skills 02 a 04 y la de
    observabilidad), que es lo que pide R26.5 para la cadena completa; la comprobación la hace la prueba, no el Validador;
  - el `deployment-checklist.md` coincide con lo que generan los Skills 03 y 04: `/upload-url` se prueba con el método y la
    ruta de la plantilla de la función prefirmada (`GET`; el checklist decía `POST`), y cada comando `sam deploy` o
    `aws cloudformation deploy` lleva `--capabilities` con lo que exige la plantilla que despliega y con lo que documenta la guía
    de despliegue del Skill que la genera. Documentación oficial de CloudFormation (`Capabilities` de `CreateStack`): los
    recursos de IAM exigen `CAPABILITY_IAM` o `CAPABILITY_NAMED_IAM`; si alguno tiene nombre propio (`RoleName`, etc.) hace
    falta `CAPABILITY_NAMED_IAM`; `CAPABILITY_AUTO_EXPAND` solo cuando se crea la pila directamente desde una plantilla
    con macros (`AWS::Serverless` incluida) sin revisar antes un conjunto de cambios, que es lo que hace `sam deploy`. Las
    plantillas de la cadena no tienen IAM con nombre, de modo que las guías de los Skills 02 a 04 usan `CAPABILITY_IAM`.

Los ayudantes de lectura (`deploy_commands`, `acceptable_capabilities`, `upload_url_endpoints`, `checklist_upload_methods`)
tienen controles con textos mínimos, de modo que una prueba verde no puede ser vacía. Las aserciones de las cuatro pruebas
de `TestChainValidates` no se tocan, salvo las de `test_all_three_critical_gaps_are_resolved`, que la tarea 16.18 adaptó
al formato de `gap-coverage.json` y a la numeración de la matriz (véase el comentario de esa prueba).

Uso:
    pytest skills/skill-05-validator/scripts/tests -v
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

import pytest

from _test_support import cfn
from _test_support.skill_registry import child_env

SKILLS = Path(__file__).resolve().parents[3]
REPO = SKILLS.parent
MONOLITH = REPO / "monolith"

S01 = SKILLS / "skill-01-analyzer" / "scripts" / "analyze_monolith.py"
S02 = SKILLS / "skill-02-persistence" / "scripts" / "generate_persistence.py"
S03 = SKILLS / "skill-03-strangler" / "scripts" / "generate_strangler.py"
S04 = SKILLS / "skill-04-uploads" / "scripts" / "generate_uploads.py"
S05 = SKILLS / "skill-05-validator" / "scripts" / "validate_infrastructure.py"


def _run(*args):
    return subprocess.run(
        [sys.executable, *map(str, args)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO),
    )


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    """Espacio de trabajo con la disposición por defecto: <ws>/monolith y <ws>/serverless-output."""
    ws = tmp_path_factory.mktemp("chain")
    (ws / "monolith").mkdir()
    manifest = ws / "monolith" / "migration-manifest.json"
    out = ws / "serverless-output"

    steps = [
        ("skill-01", [S01, "--path", MONOLITH, "--output", manifest]),
        ("skill-02", [S02, "--manifest", manifest, "--monolith", MONOLITH,
                      "--output", out / "persistence"]),
        ("skill-03", [S03, "--manifest", manifest, "--output", out / "strangler",
                      "--jwt-secret", "test-secret"]),
        ("skill-04", [S04, "--manifest", manifest, "--output", out / "uploads",
                      "--bucket-name", "chain-test-bucket"]),
    ]
    for name, cmd in steps:
        proc = _run(*cmd)
        assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"

    proc = _run(S05, "--manifest", manifest, "--output", out / "validation")
    return {"ws": ws, "out": out, "validation": proc}


@pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")
class TestChainValidates:
    def test_skill_05_exits_successfully(self, workspace):
        proc = workspace["validation"]
        assert proc.returncode == 0, proc.stdout[-1500:]

    def test_all_three_critical_gaps_are_resolved(self, workspace):
        # Tarea 16.18 (P-7, R16.3, R19.3): `gap-coverage.json` usa la numeración de la matriz y lista `gaps[]` con estado y
        # evidencia (antes `critical_resolved` y `critical_pending`, con la numeración anterior del Validador, en la que
        # RDS Proxy era GAP-01). Se conserva el propósito: las tres brechas cuya evidencia está en la salida de los Skills
        # (RDS Proxy, ahora GAP-07; S3 prefirmado, GAP-02; tabla DynamoDB con TTL, GAP-03) se reconocen como resueltas,
        # es decir, con evidencia y sin condiciones de cierre pendientes (`missing` vacía; su tope es `parcial`).
        document = json.loads(
            (workspace["out"] / "validation" / "gap-coverage.json").read_text(encoding="utf-8")
        )
        entries = {g["id"]: g for g in document["gaps"]}
        for gap_id in ("GAP-07", "GAP-02", "GAP-03"):
            assert entries[gap_id]["status"] != "sin_automatizar", gap_id
            assert entries[gap_id]["evidence"], gap_id
            assert entries[gap_id]["missing"] == [], gap_id

    def test_validation_report_has_no_errors(self, workspace):
        report = json.loads(
            (workspace["out"] / "validation" / "validation-report.json").read_text(encoding="utf-8")
        )
        assert report["deployment_ready"] is True

    def test_validator_expectations_match_what_skill_03_generates(self, workspace):
        strangler = workspace["out"] / "strangler"
        assert (strangler / "template-authorizer.yaml").exists()
        assert (strangler / "authorizer" / "lambda_function.py").exists()
        assert "AWS::DynamoDB::Table" in (strangler / "template-authorizer.yaml").read_text(
            encoding="utf-8"
        )


# ===========================================================================
# Tarea 16.14: cadena 01 a 05 con `--generate all` (R26.5) y coherencia del checklist con las guías
# ===========================================================================

OUT = "serverless-output"
VALIDATION_FILES = ("validation-report.json", "validation-report.md", "deployment-checklist.md", "gap-coverage.json")
OBSERVABILITY_TEMPLATE = "observability/template-observability.yaml"
OPERATIONS_FILES = ("seed_dev_data.py", "env.json", "LOCAL_DEV.md")
PRESIGNED_TEMPLATE = "uploads/template-presigned-lambda.yaml"
GUIDES = ("persistence/DEPLOYMENT_GUIDE.md", "strangler/DEPLOYMENT_GUIDE.md", "uploads/DEPLOYMENT_GUIDE.md")
IAM, NAMED_IAM = "CAPABILITY_IAM", "CAPABILITY_NAMED_IAM"
#: Propiedad que da nombre propio a un recurso de IAM; con ella CloudFormation exige `CAPABILITY_NAMED_IAM`.
NAMED_IAM_PROPERTY = {
    "AWS::IAM::Role": "RoleName",
    "AWS::IAM::User": "UserName",
    "AWS::IAM::Group": "GroupName",
    "AWS::IAM::ManagedPolicy": "ManagedPolicyName",
    "AWS::IAM::InstanceProfile": "InstanceProfileName",
}


# ---------------------------------------------------------------------------
# Lectura de los comandos de despliegue de una guía o del checklist
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DeployCommand:
    """Un `aws cloudformation deploy` o `sam deploy`: plantilla que despliega (si se sabe), capacidades y línea."""
    tool: str
    template: Optional[str]
    capabilities: FrozenSet[str]
    line: int


_FENCE = re.compile(r"^\s*```")
_DEPLOY = re.compile(r"^(?:\$\s*)?(aws\s+cloudformation\s+deploy|sam\s+deploy)\b")
_BUILD = re.compile(r"^(?:\$\s*)?sam\s+build\b")
_TEMPLATE_OPTION = re.compile(r"(?:--template-file|--template|\s-t)[\s=]+[\"']?([^\s\"']+)")
_CAPABILITIES_OPTION = re.compile(r"--capabilities[\s=]+((?:CAPABILITY_[A-Z_]+\s*)+)")


def _template_name(command: str) -> Optional[str]:
    found = _TEMPLATE_OPTION.search(command)
    return PurePosixPath(found.group(1).replace("\\", "/")).name if found else None


def deploy_commands(markdown: str) -> List[DeployCommand]:
    """
    Comandos de despliegue de los bloques de código de un Markdown, con las continuaciones `\\` unidas y sin las líneas de
    comentario. La plantilla es la de `--template-file` / `--template` / `-t`; si el comando no la nombra, la del
    `sam build` anterior del mismo bloque (la guía del Skill 04 construye con `sam build --template-file` y despliega después).
    """
    commands: List[DeployCommand] = []
    in_block, pending, build_template = False, None, None
    for number, raw in enumerate(markdown.replace("\r\n", "\n").split("\n"), start=1):
        if _FENCE.match(raw):
            in_block, pending, build_template = not in_block, None, None
            continue
        if not in_block:
            continue
        text = raw.strip()
        if pending is None:
            if not text or text.startswith("#"):
                continue
            pending = (number, "")
        start, buffer = pending
        continued = text.endswith("\\")
        buffer = f"{buffer} {text[:-1].rstrip() if continued else text}".strip()
        if continued:
            pending = (start, buffer)
            continue
        pending = None
        if _BUILD.match(buffer):
            build_template = _template_name(buffer)
            continue
        deploy = _DEPLOY.match(buffer)
        if deploy:
            found = _CAPABILITIES_OPTION.search(buffer)
            capabilities = frozenset(re.findall(r"CAPABILITY_[A-Z_]+", found.group(1))) if found else frozenset()
            commands.append(DeployCommand(deploy.group(1), _template_name(buffer) or build_template, capabilities, start))
            build_template = None
    return commands


def documented_capabilities(guides: Sequence[str]) -> Dict[str, Set[str]]:
    """Capacidades que las guías documentan por plantilla (unión de los comandos que la despliegan)."""
    documented: Dict[str, Set[str]] = {}
    for guide in guides:
        for command in deploy_commands(guide):
            if command.template:
                documented.setdefault(command.template, set()).update(command.capabilities)
    return documented


def acceptable_capabilities(template: dict) -> FrozenSet[str]:
    """
    Capacidades con las que CloudFormation acepta desplegar la plantilla (al menos una): vacío si no crea recursos de IAM;
    `CAPABILITY_IAM` o `CAPABILITY_NAMED_IAM` si los crea (incluidos los roles que SAM crea para una
    `AWS::Serverless::Function` sin `Role`); solo `CAPABILITY_NAMED_IAM` si alguno tiene nombre propio.
    """
    resources = [r for r in (template.get("Resources") or {}).values() if isinstance(r, dict)]
    properties = [(r, r.get("Properties") or {}) for r in resources]
    if any(NAMED_IAM_PROPERTY.get(r.get("Type")) in props for r, props in properties if r.get("Type") in NAMED_IAM_PROPERTY):
        return frozenset({NAMED_IAM})
    creates_iam = any(str(r.get("Type", "")).startswith("AWS::IAM::") for r in resources) or any(
        r.get("Type") == "AWS::Serverless::Function" and "Role" not in props for r, props in properties)
    return frozenset({IAM, NAMED_IAM}) if creates_iam else frozenset()


def capability_problems(commands: Sequence[DeployCommand], templates: Dict[str, dict],
                        documented: Dict[str, Set[str]]) -> List[str]:
    """Comandos que no llevan lo que exige su plantilla o lo que documenta la guía de su Skill."""
    problems: List[str] = []
    for command in commands:
        where = f"línea {command.line} (`{command.tool}`)"
        if command.template is None:
            if not command.capabilities & {IAM, NAMED_IAM}:
                problems.append(f"{where} no indica la plantilla que despliega ni lleva --capabilities {IAM}")
            continue
        template = templates.get(command.template)
        if template is None:
            problems.append(f"{where} despliega '{command.template}', que no está en la salida de los Skills")
            continue
        acceptable = acceptable_capabilities(template)
        if acceptable and not command.capabilities & acceptable:
            problems.append(f"{where} despliega '{command.template}', que crea recursos de IAM, sin --capabilities "
                            f"{' o '.join(sorted(acceptable))} (lleva: {sorted(command.capabilities) or 'ninguna'})")
        missing = documented.get(command.template, set()) - command.capabilities
        if missing:
            problems.append(f"{where} despliega '{command.template}' sin {sorted(missing)}, que documenta la guía de su Skill")
    return problems


# ---------------------------------------------------------------------------
# Método y ruta de /upload-url
# ---------------------------------------------------------------------------

def upload_url_endpoints(template: dict) -> List[Tuple[str, str]]:
    """(método, ruta) de cada evento de API de una función SAM de la plantilla cuya ruta termina en `/upload-url`."""
    found = []
    for resource in (template.get("Resources") or {}).values():
        if not isinstance(resource, dict) or resource.get("Type") != "AWS::Serverless::Function":
            continue
        for event in ((resource.get("Properties") or {}).get("Events") or {}).values():
            event = event or {}
            props = event.get("Properties") or {}
            if event.get("Type") in ("Api", "HttpApi") and str(props.get("Path", "")).endswith("/upload-url"):
                found.append((str(props.get("Method", "")).upper(), str(props["Path"])))
    return sorted(found)


def checklist_upload_methods(text: str) -> List[str]:
    """Métodos HTTP con que el texto prueba `/upload-url` (`POST /upload-url`, ``GET `/upload-url` ``)."""
    return re.findall(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+`?/upload-url\b", text)


# ---------------------------------------------------------------------------
# La cadena completa con `--generate all`
# ---------------------------------------------------------------------------

def _fake_sam(directory: Path) -> Path:
    """`sam` falso que termina bien al instante: cada `sam validate --lint` real tarda unos 8 s y esta prueba no lo mide."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sam.cmd").write_bytes(b"@echo off\r\necho valid SAM Template\r\nexit /b 0\r\n")
    posix = directory / "sam"
    posix.write_bytes(b"#!/bin/sh\necho 'valid SAM Template'\nexit 0\n")
    posix.chmod(posix.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return directory


def _yaml_files(out: Path) -> List[str]:
    return sorted(path.relative_to(out).as_posix() for path in out.rglob("*.yaml"))


@pytest.fixture(scope="module")
def chain_all(workspace, tmp_path_factory):
    """
    Copia de la cadena 01 a 04 de `workspace` (sin el informe de su ejecución) sobre la que corre el Validador con
    `--generate all`. El `PATH` lleva un `sam` falso primero y la carpeta del intérprete después (donde pip instala cfn-lint).
    """
    ws = tmp_path_factory.mktemp("chain-all")
    shutil.copytree(workspace["ws"], ws, dirs_exist_ok=True, ignore=shutil.ignore_patterns("validation", "__pycache__"))
    out = ws / OUT
    before = _yaml_files(out)
    fake_sam = _fake_sam(tmp_path_factory.mktemp("chain-all-sam"))
    path = os.pathsep.join([str(fake_sam), str(Path(sys.executable).parent), child_env().get("PATH", "")])
    proc = subprocess.run(
        [sys.executable, str(S05), "--manifest", str(ws / "monolith" / "migration-manifest.json"),
         "--output", str(out / "validation"), "--generate", "all"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO),
        env=child_env({"PATH": path}), timeout=900)
    return {"ws": ws, "out": out, "proc": proc, "chain_templates": before}


def _generated(chain_all) -> Path:
    """Carpeta `serverless-output/` tras `--generate all`; si el Validador no terminó bien, la prueba falla por eso."""
    proc = chain_all["proc"]
    assert proc.returncode == 0, (
        f"`--generate all` sobre la cadena con la disposición por defecto no terminó con código 0 (R17.1, R18.1):\n"
        f"stdout: ...{proc.stdout[-600:]}\nstderr: ...{proc.stderr[-600:]}")
    return chain_all["out"]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


@pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")
class TestChainWithGenerateAll:
    def test_generate_all_exits_with_0_and_the_report_says_the_chain_is_ready(self, chain_all):
        out = _generated(chain_all)
        report = json.loads(_text(out / "validation" / "validation-report.json"))
        assert report["deployment_ready"] is True

    def test_generate_all_writes_the_validation_reports_observability_and_operations(self, chain_all):
        out = _generated(chain_all)
        expected = [f"validation/{name}" for name in VALIDATION_FILES] + [OBSERVABILITY_TEMPLATE]
        expected += [f"operations/{name}" for name in OPERATIONS_FILES]
        assert [rel for rel in expected if not (out / rel).is_file()] == []
        assert list((out / "operations" / "events").glob("*.json")), "operations/events/ no tiene ningún evento"
        assert list((out / "operations" / "tests").glob("test_*.py")), "operations/tests/ no tiene ninguna prueba"

    def test_cfn_lint_finds_no_error_in_any_template_of_the_complete_chain(self, chain_all):
        """R26.5: las plantillas de los Skills 02 a 04 y la de observabilidad, todas, con cfn-lint."""
        out = _generated(chain_all)
        found = _yaml_files(out)
        expected = sorted({*chain_all["chain_templates"], OBSERVABILITY_TEMPLATE})
        assert len(chain_all["chain_templates"]) > 1, "la cadena 02 a 04 no produjo plantillas que comprobar"
        assert [rel for rel in expected if rel not in found] == []
        errors = {rel: lint for rel in found if (lint := cfn.lint_errors(out / rel))}
        assert errors == {}, f"cfn-lint informa errores en {len(errors)} de {len(found)} plantillas: {errors}"

    def test_the_checklist_tests_upload_url_with_the_method_and_path_the_presigned_template_defines(self, chain_all):
        out = _generated(chain_all)
        endpoints = upload_url_endpoints(cfn.load_template(out / PRESIGNED_TEMPLATE))
        assert endpoints == [("GET", "/upload-url")], f"{PRESIGNED_TEMPLATE} define /upload-url como {endpoints}"
        mentioned = checklist_upload_methods(_text(out / "validation" / "deployment-checklist.md"))
        assert mentioned, "el checklist no prueba /upload-url con un método HTTP"
        wrong = sorted(set(mentioned) - {method for method, _path in endpoints})
        assert wrong == [], f"el checklist prueba /upload-url con {wrong} y la plantilla define {endpoints}"

    def test_every_deploy_command_in_the_checklist_carries_the_capabilities_its_template_and_guide_require(self, chain_all):
        out = _generated(chain_all)
        commands = deploy_commands(_text(out / "validation" / "deployment-checklist.md"))
        assert commands, "el checklist no tiene ningún comando `aws cloudformation deploy` ni `sam deploy`"
        templates = {path.name: cfn.load_template(path) for path in sorted(out.rglob("*.yaml"))}
        documented = documented_capabilities([_text(out / rel) for rel in GUIDES])
        assert documented.get("template-authorizer.yaml"), "la guía del Skill 03 no documenta --capabilities para el authorizer"
        problems = capability_problems(commands, templates, documented)
        assert problems == [], "\n".join(problems)


# ---------------------------------------------------------------------------
# Controles: los ayudantes de lectura, con textos y plantillas mínimas
# ---------------------------------------------------------------------------

SAMPLE = """\
Texto.
```bash
# comentario
aws cloudformation deploy \\
  --template-file ./template-vpc.yaml \\
  --stack-name vpc
sam build --template-file template-presigned-lambda.yaml
sam deploy \\
  --stack-name upload \\
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND \\
  --resolve-s3
sam deploy --guided
```
```bash
sam deploy -t template-authorizer.yaml --capabilities CAPABILITY_NAMED_IAM
sam deploy --stack-name sin-plantilla
```
"""


def test_control_deploy_commands_join_continuations_and_take_the_template_from_the_option_or_the_build():
    commands = deploy_commands(SAMPLE)
    assert [(c.tool, c.template, sorted(c.capabilities)) for c in commands] == [
        ("aws cloudformation deploy", "template-vpc.yaml", []),
        ("sam deploy", "template-presigned-lambda.yaml", ["CAPABILITY_AUTO_EXPAND", "CAPABILITY_IAM"]),
        ("sam deploy", None, []),                          # el `sam build` ya lo consumió el despliegue anterior
        ("sam deploy", "template-authorizer.yaml", ["CAPABILITY_NAMED_IAM"]),
        ("sam deploy", None, []),                          # otro bloque: no hereda el `sam build` del primero
    ]
    assert [c.line for c in commands] == [4, 8, 12, 15, 16]
    assert deploy_commands("sam deploy --template-file t.yaml --capabilities CAPABILITY_IAM") == []  # fuera de un bloque


def test_control_documented_capabilities_are_the_union_per_template():
    guide = "```bash\nsam deploy --template-file a.yaml --capabilities CAPABILITY_IAM\n```\n" \
            "```bash\nsam deploy --template-file a.yaml --capabilities CAPABILITY_AUTO_EXPAND\nsam deploy --template-file b.yaml\n```\n"
    assert documented_capabilities([guide]) == {"a.yaml": {"CAPABILITY_IAM", "CAPABILITY_AUTO_EXPAND"}, "b.yaml": set()}


def _template(*resources: Tuple[str, dict]) -> dict:
    return {"Resources": {f"R{index}": {"Type": kind, "Properties": props} for index, (kind, props) in enumerate(resources)}}


@pytest.mark.parametrize("template, expected", [
    (_template(("AWS::S3::Bucket", {})), set()),
    (_template(("AWS::IAM::Role", {"AssumeRolePolicyDocument": {}, "Policies": [{"PolicyName": "inline"}]})), {IAM, NAMED_IAM}),
    (_template(("AWS::IAM::Role", {"RoleName": "mi-rol"})), {NAMED_IAM}),
    (_template(("AWS::IAM::ManagedPolicy", {"ManagedPolicyName": "mi-politica"}), ("AWS::S3::Bucket", {})), {NAMED_IAM}),
    (_template(("AWS::Serverless::Function", {"Handler": "h.handler"})), {IAM, NAMED_IAM}),
    (_template(("AWS::Serverless::Function", {"Handler": "h.handler", "Role": "arn:aws:iam::123456789012:role/existente"})), set()),
], ids=["sin-iam", "rol-sin-nombre", "rol-con-nombre", "politica-con-nombre", "funcion-sam", "funcion-sam-con-rol-propio"])
def test_control_acceptable_capabilities_follow_the_cloudformation_documentation(template, expected):
    assert acceptable_capabilities(template) == frozenset(expected)


def test_control_capability_problems_flag_what_a_deploy_command_lacks():
    templates = {"function.yaml": _template(("AWS::Serverless::Function", {})), "named.yaml": _template(("AWS::IAM::Role", {"RoleName": "r"})),
                 "bucket.yaml": _template(("AWS::S3::Bucket", {}))}
    documented = {"function.yaml": {IAM}, "bucket.yaml": {IAM}}

    def problems(template, capabilities):
        return capability_problems([DeployCommand("sam deploy", template, frozenset(capabilities), 1)], templates, documented)

    assert problems("function.yaml", {IAM}) == []
    assert problems("function.yaml", {NAMED_IAM, IAM}) == []
    assert len(problems("function.yaml", set())) == 2                   # exige IAM y la guía lo documenta
    assert len(problems("named.yaml", {IAM})) == 1 and "CAPABILITY_NAMED_IAM" in problems("named.yaml", {IAM})[0]
    assert problems("named.yaml", {NAMED_IAM}) == []
    assert len(problems("bucket.yaml", set())) == 1                     # no exige IAM, pero la guía lo documenta
    assert problems("bucket.yaml", {IAM}) == []
    assert len(problems("other.yaml", {IAM})) == 1                      # plantilla que no existe en la salida
    assert len(problems(None, set())) == 1 and problems(None, {IAM}) == []


def test_control_upload_url_endpoint_and_checklist_methods_are_read_from_the_texts():
    template = {"Resources": {"Fn": {"Type": "AWS::Serverless::Function", "Properties": {"Events": {
        "Upload": {"Type": "Api", "Properties": {"Path": "/upload-url", "Method": "get"}},
        "Other": {"Type": "Api", "Properties": {"Path": "/health", "Method": "get"}},
        "Schedule": {"Type": "Schedule", "Properties": {"Schedule": "rate(1 day)"}}}}},
        "Bucket": {"Type": "AWS::S3::Bucket"}}}
    assert upload_url_endpoints(template) == [("GET", "/upload-url")]
    assert upload_url_endpoints({"Resources": {}}) == []
    assert checklist_upload_methods("- [ ] Upload test: POST /upload-url returns presigned URL") == ["POST"]
    assert checklist_upload_methods("- [ ] GET `/upload-url` con el token\n- [ ] get /upload-url") == ["GET"]
    assert checklist_upload_methods("- [ ] Se prueba /upload-url sin método\n- [ ] GET /health") == []
