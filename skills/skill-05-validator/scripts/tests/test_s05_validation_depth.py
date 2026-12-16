"""
Límite conocido del Skill 05: valida plantillas por contenido textual, no con un validador real.

Hecho comprobado con la ejecución original de T3 (commit 8e21ac6): con el template-s3.yaml tal
como lo generó el Skill 04 (YAML inválido) el Skill 05 declaraba "Validación EXITOSA", 100 % de
cobertura y 3/3 gaps, mientras que cfn-lint reporta un error en esa misma plantilla.

Este test fija el comportamiento: si el Skill 05 pasa a detectar plantillas rotas, el xfail estricto
fallará y habrá que convertirlo en un test normal.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _test_support import cfn

SCRIPTS = Path(__file__).resolve().parent.parent
REPO = SCRIPTS.parent.parent.parent
VALIDATOR = SCRIPTS / "validate_infrastructure.py"
S03 = REPO / "skills/skill-03-strangler/scripts/generate_strangler.py"
S04 = REPO / "skills/skill-04-uploads/scripts/generate_uploads.py"
S02 = REPO / "skills/skill-02-persistence/scripts/generate_persistence.py"
MANIFEST = REPO / "monolith" / "migration-manifest.json"

pytest.importorskip("cfnlint")


def _run(*args):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(REPO))


@pytest.fixture(scope="module")
def workspace_with_broken_template(tmp_path_factory):
    """Cadena 01->05 con la disposición por defecto, tras romper la plantilla S3 (YAML inválido)."""
    ws = tmp_path_factory.mktemp("depth")
    (ws / "monolith").mkdir()
    shutil.copyfile(MANIFEST, ws / "monolith" / "migration-manifest.json")
    out = ws / "serverless-output"
    for cmd in (
        [S02, "--manifest", MANIFEST, "--monolith", REPO / "monolith", "--output", out / "persistence"],
        [S03, "--manifest", MANIFEST, "--output", out / "strangler"],
        [S04, "--manifest", MANIFEST, "--output", out / "uploads", "--bucket-name", "depth-test"],
    ):
        assert _run(*cmd).returncode == 0

    # El defecto original de T3: el primer origen CORS sin sangría.
    s3 = out / "uploads" / "template-s3.yaml"
    s3.write_text(s3.read_text(encoding="utf-8").replace("          - AllowedOrigins: !Ref AllowedOrigins",
                                                          "- AllowedOrigins: !Ref AllowedOrigins"), encoding="utf-8")
    return ws


def test_the_broken_template_really_is_invalid(workspace_with_broken_template):
    """Control: cfn-lint sí detecta la plantilla rota."""
    errors = cfn.lint_errors(workspace_with_broken_template / "serverless-output" / "uploads" / "template-s3.yaml")
    assert errors and errors[0].startswith("E0000")


@pytest.mark.xfail(strict=True, reason=(
    "Skill 05 solo comprueba que el texto contenga 'AWSTemplateFormatVersion' y que el YAML tenga "
    "estructura básica: no detecta esta plantilla inválida y declara 'Validación EXITOSA'. "
    "Debería delegar en cfn-lint (o equivalente)."))
def test_skill_05_rejects_a_template_that_cfn_lint_rejects(workspace_with_broken_template):
    ws = workspace_with_broken_template
    proc = _run(VALIDATOR, "--manifest", ws / "monolith" / "migration-manifest.json",
                "--output", ws / "serverless-output" / "validation")
    report = json.loads((ws / "serverless-output" / "validation" / "validation-report.json")
                        .read_text(encoding="utf-8"))
    assert proc.returncode != 0 and report["deployment_ready"] is False
