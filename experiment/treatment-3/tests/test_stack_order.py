"""
Orden de despliegue y de borrado de los stacks de T3.

CloudFormation no deja borrar un stack cuyos exports usa otro stack. La limpieza de noviembre no
incluía el stack api-complete y habría fallado al borrar el authorizer (o dejado el API vivo y
facturando). Aquí el orden se deriva del grafo real de exports/imports de las plantillas.
"""
import re
from pathlib import Path

import pytest

from _test_support import cfn

HERE = Path(__file__).resolve().parent.parent
PREFIX = "kiro-migration"

# stack -> plantilla que lo crea (las mismas que usa redeploy_all.ps1)
STACKS = {
    f"{PREFIX}-vpc": HERE / "output" / "persistence" / "template-vpc.yaml",
    f"{PREFIX}-s3": HERE / "output" / "uploads" / "template-s3.yaml",
    f"{PREFIX}-authorizer": HERE / "deploy" / "template-authorizer-cf.yaml",
    f"{PREFIX}-api-complete": HERE / "deploy" / "template-api-complete.yaml",
}


def _graph():
    """{stack: {stack_del_que_depende}} calculado con exports/imports."""
    templates = {name: cfn.load_template(path) for name, path in STACKS.items()}
    exported_by = {}
    for name, tpl in templates.items():
        for export in cfn.exports(tpl, {"AWS::StackName": name}):
            exported_by[export] = name
    deps = {}
    for name, tpl in templates.items():
        needed = {exported_by[i] for i in cfn.imports(tpl) if i in exported_by}
        deps[name] = needed - {name}
    return deps


def _ps1_list(name):
    """Lista ordenada de stacks que declara el script PowerShell."""
    text = (HERE / name).read_text(encoding="utf-8")
    return text


def test_api_stack_depends_on_the_authorizer_stack():
    assert f"{PREFIX}-authorizer" in _graph()[f"{PREFIX}-api-complete"]


def test_cleanup_deletes_the_api_stack_before_the_stack_it_imports_from():
    text = (HERE / "cleanup_infrastructure.ps1").read_text(encoding="utf-8")
    block = text.split("$StacksToDelete = @(")[1].split(")")[0]
    order = re.findall(r'"\$ProjectPrefix-([a-z0-9-]+)"', block)
    for stack, needs in _graph().items():
        short = stack.removeprefix(f"{PREFIX}-")
        for dependency in needs:
            dep_short = dependency.removeprefix(f"{PREFIX}-")
            assert short in order, f"la limpieza no borra {short}"
            assert order.index(short) < order.index(dep_short), (
                f"{short} depende de {dep_short}: debe borrarse antes ({order})")


def test_cleanup_covers_every_stack_the_deployment_creates():
    cleanup = (HERE / "cleanup_infrastructure.ps1").read_text(encoding="utf-8")
    for name in STACKS:
        assert f'"$ProjectPrefix-{name.removeprefix(PREFIX + "-")}"' in cleanup, name


def test_cleanup_also_removes_the_lambda_code_bucket():
    cleanup = (HERE / "cleanup_infrastructure.ps1").read_text(encoding="utf-8")
    assert "kiro-lambda-code-" in cleanup and "s3 rb" in cleanup


def test_deployment_script_creates_stacks_in_dependency_order():
    text = (HERE / "redeploy_all.ps1").read_text(encoding="utf-8")
    created = re.findall(r'Deploy-Stack "\$ProjectPrefix-([a-z0-9-]+)"', text)
    assert created == ["vpc", "s3", "authorizer", "api-complete"]
    for stack, needs in _graph().items():
        for dependency in needs:
            assert created.index(stack.removeprefix(PREFIX + "-")) > created.index(dependency.removeprefix(PREFIX + "-"))


def test_deployment_script_never_writes_the_secret_to_disk():
    text = (HERE / "redeploy_all.ps1").read_text(encoding="utf-8")
    # el único valor que se guarda en last_deployment.json es no sensible
    saved = text.split("@{")[-1].split("} | ConvertTo-Json")[0]
    assert "secret" not in saved.lower() and "jwt" not in saved.lower()
    assert "Set-Content" in text
    for line in text.splitlines():
        if "Set-Content" in line and "$secret" in line:
            pytest.fail(f"el secreto se escribe en disco: {line.strip()}")


def test_deployment_script_rejects_known_placeholder_secrets():
    text = (HERE / "redeploy_all.ps1").read_text(encoding="utf-8")
    assert "change-in-production" in text and "Length -lt 32" in text


def test_deployment_script_supports_a_dry_run_that_stops_before_aws():
    text = (HERE / "redeploy_all.ps1").read_text(encoding="utf-8")
    dry = text.index("if ($DryRun)")
    first_aws_call = text.index("Invoke-Aws sts get-caller-identity")
    assert dry < first_aws_call
