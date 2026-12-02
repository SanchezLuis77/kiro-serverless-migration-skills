"""
test_chain_default_layout.py — La cadena Skill 01 → 05 debe validar con la
disposición de carpetas por defecto.

Defecto corregido: el Skill 05 esperaba `strangler/template-dynamodb.yaml` y
`strangler/authorizer-function/`, pero el Skill 03 genera la tabla DynamoDB dentro de
`template-authorizer.yaml` y el código en `authorizer/`. Con las salidas por defecto, la
validación fallaba (2 errores, 2/3 gaps críticos) aunque la infraestructura estuviera bien.

Uso:
    pytest skills/skill-05-validator/scripts/tests -v
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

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
        gaps = json.loads(
            (workspace["out"] / "validation" / "gap-coverage.json").read_text(encoding="utf-8")
        )
        assert [g["id"] for g in gaps["critical_resolved"]] == ["GAP-01", "GAP-02", "GAP-03"]
        assert gaps["critical_pending"] == []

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
