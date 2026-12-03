"""
Los Skills imprimen emojis. En Windows, cuando la salida va por una tubería (CI, subprocesos,
redirecciones) Python usa cp1252 y un `print` con emoji lanzaba UnicodeEncodeError, lo que
abortaba el Skill antes de generar nada.

Esta prueba ejecuta cada Skill con una codificación de consola que NO soporta emojis y
exige que termine bien. Se ejecuta aunque el entorno del desarrollador tenga
PYTHONIOENCODING=utf-8, porque lo anula explícitamente.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / "skills"
MANIFEST = REPO / "monolith" / "migration-manifest.json"
MONOLITH = REPO / "monolith"


def _env():
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONIOENCODING"] = "cp1252"   # no puede representar emojis
    return env


def _run(*args):
    return subprocess.run(
        [sys.executable, *map(str, args)], capture_output=True, text=True,
        encoding="cp1252", errors="replace", env=_env(), cwd=str(REPO),
    )


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    """<ws>/monolith/migration-manifest.json: la disposición que espera el Skill 05."""
    ws = tmp_path_factory.mktemp("encoding")
    (ws / "monolith").mkdir()
    (ws / "monolith" / "migration-manifest.json").write_bytes(MANIFEST.read_bytes())
    return ws


def test_skill_01_runs_with_a_console_that_cannot_print_emojis(tmp_path):
    proc = _run(SKILLS / "skill-01-analyzer/scripts/analyze_monolith.py",
                "--path", MONOLITH, "--output", tmp_path / "m.json")
    assert proc.returncode == 0, proc.stderr[-600:]
    assert "UnicodeEncodeError" not in proc.stdout + proc.stderr


def test_skill_02_runs_with_a_console_that_cannot_print_emojis(tmp_path):
    proc = _run(SKILLS / "skill-02-persistence/scripts/generate_persistence.py",
                "--manifest", MANIFEST, "--monolith", MONOLITH, "--output", tmp_path / "p")
    assert proc.returncode == 0, proc.stdout[-400:] + proc.stderr[-600:]
    assert "UnicodeEncodeError" not in proc.stdout + proc.stderr
    assert (tmp_path / "p" / "template-vpc.yaml").exists()


def test_skill_03_runs_with_a_console_that_cannot_print_emojis(tmp_path):
    proc = _run(SKILLS / "skill-03-strangler/scripts/generate_strangler.py",
                "--manifest", MANIFEST, "--output", tmp_path / "s")
    assert proc.returncode == 0, proc.stdout[-400:] + proc.stderr[-600:]
    assert "UnicodeEncodeError" not in proc.stdout + proc.stderr
    assert (tmp_path / "s" / "template-authorizer.yaml").exists()


def test_skill_04_runs_with_a_console_that_cannot_print_emojis(tmp_path):
    proc = _run(SKILLS / "skill-04-uploads/scripts/generate_uploads.py",
                "--manifest", MANIFEST, "--output", tmp_path / "u", "--bucket-name", "enc-test")
    assert proc.returncode == 0, proc.stdout[-400:] + proc.stderr[-600:]
    assert "UnicodeEncodeError" not in proc.stdout + proc.stderr
    assert (tmp_path / "u" / "template-s3.yaml").exists()


def test_skill_05_runs_with_a_console_that_cannot_print_emojis(workspace):
    proc = _run(SKILLS / "skill-05-validator/scripts/validate_infrastructure.py",
                "--manifest", workspace / "monolith" / "migration-manifest.json",
                "--output", workspace / "serverless-output" / "validation")
    # Sin plantillas generadas la validación falla (exit 2), pero NO debe caerse por codificación.
    assert "UnicodeEncodeError" not in proc.stdout + proc.stderr
    assert proc.returncode in (0, 2), proc.stdout[-400:] + proc.stderr[-600:]
    assert (workspace / "serverless-output" / "validation" / "validation-report.json").exists()
