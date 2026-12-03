"""
Un manifiesto guardado con BOM UTF-8 (lo que produce `Set-Content -Encoding utf8` y
`Out-File` en PowerShell 5, y varios editores de Windows) hacía fallar a los Skills 02-05:
`json.load` sobre un archivo abierto como 'utf-8' lanza JSONDecodeError por el U+FEFF inicial.

Cada Skill debe producir el mismo resultado con un manifiesto con BOM que con uno sin BOM.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILLS = REPO / "skills"
MONOLITH = REPO / "monolith"
MANIFEST = MONOLITH / "migration-manifest.json"

BOM = b"\xef\xbb\xbf"


def _env():
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    env["PYTHONUTF8"] = "1"
    return env


def _run(*args):
    return subprocess.run(
        [sys.executable, *map(str, args)], capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=_env(), cwd=str(REPO),
    )


def _tree(root: Path):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


@pytest.fixture(scope="module")
def manifests(tmp_path_factory):
    base = tmp_path_factory.mktemp("bom")
    raw = MANIFEST.read_bytes()
    assert not raw.startswith(BOM), "el manifiesto del repositorio no debe traer BOM"
    plain = base / "plain.json"
    with_bom = base / "bom.json"
    plain.write_bytes(raw)
    with_bom.write_bytes(BOM + raw)
    assert with_bom.read_bytes().startswith(BOM)
    json.loads(raw.decode("utf-8"))  # el contenido en sí es JSON válido
    return plain, with_bom


def _assert_clean(proc):
    out = proc.stdout + proc.stderr
    assert "JSONDecodeError" not in out, out[-600:]
    assert "Traceback" not in out, out[-600:]


def test_skill_02_accepts_a_manifest_with_bom(manifests, tmp_path):
    plain, with_bom = manifests
    script = SKILLS / "skill-02-persistence/scripts/generate_persistence.py"
    ok = _run(script, "--manifest", plain, "--monolith", MONOLITH, "--output", tmp_path / "plain")
    bad = _run(script, "--manifest", with_bom, "--monolith", MONOLITH, "--output", tmp_path / "bom")
    assert ok.returncode == 0, ok.stdout[-400:] + ok.stderr[-600:]
    _assert_clean(bad)
    assert bad.returncode == 0, bad.stdout[-400:] + bad.stderr[-600:]
    assert _tree(tmp_path / "bom") == _tree(tmp_path / "plain")


def test_skill_03_accepts_a_manifest_with_bom(manifests, tmp_path):
    plain, with_bom = manifests
    script = SKILLS / "skill-03-strangler/scripts/generate_strangler.py"
    ok = _run(script, "--manifest", plain, "--output", tmp_path / "plain")
    bad = _run(script, "--manifest", with_bom, "--output", tmp_path / "bom")
    assert ok.returncode == 0, ok.stdout[-400:] + ok.stderr[-600:]
    _assert_clean(bad)
    assert bad.returncode == 0, bad.stdout[-400:] + bad.stderr[-600:]
    assert _tree(tmp_path / "bom") == _tree(tmp_path / "plain")


def test_skill_04_accepts_a_manifest_with_bom(manifests, tmp_path):
    plain, with_bom = manifests
    script = SKILLS / "skill-04-uploads/scripts/generate_uploads.py"
    ok = _run(script, "--manifest", plain, "--output", tmp_path / "plain", "--bucket-name", "bom-test")
    bad = _run(script, "--manifest", with_bom, "--output", tmp_path / "bom", "--bucket-name", "bom-test")
    assert ok.returncode == 0, ok.stdout[-400:] + ok.stderr[-600:]
    _assert_clean(bad)
    assert bad.returncode == 0, bad.stdout[-400:] + bad.stderr[-600:]
    assert _tree(tmp_path / "bom") == _tree(tmp_path / "plain")


def test_skill_05_accepts_a_manifest_with_bom(manifests, tmp_path):
    """Skill 05 lee el manifiesto en <ws>/monolith/ y las plantillas en <ws>/serverless-output/."""
    plain, with_bom = manifests

    def workspace(name, manifest):
        ws = tmp_path / name
        (ws / "monolith").mkdir(parents=True)
        (ws / "monolith" / "migration-manifest.json").write_bytes(manifest.read_bytes())
        out = ws / "serverless-output"
        assert _run(SKILLS / "skill-02-persistence/scripts/generate_persistence.py",
                    "--manifest", manifest, "--monolith", MONOLITH,
                    "--output", out / "persistence").returncode == 0
        assert _run(SKILLS / "skill-03-strangler/scripts/generate_strangler.py",
                    "--manifest", manifest, "--output", out / "strangler").returncode == 0
        assert _run(SKILLS / "skill-04-uploads/scripts/generate_uploads.py",
                    "--manifest", manifest, "--output", out / "uploads",
                    "--bucket-name", "bom-test").returncode == 0
        return ws

    script = SKILLS / "skill-05-validator/scripts/validate_infrastructure.py"
    results = {}
    for name, manifest in (("plain", plain), ("bom", with_bom)):
        ws = workspace(name, manifest)
        proc = _run(script, "--manifest", ws / "monolith" / "migration-manifest.json",
                    "--output", ws / "serverless-output" / "validation")
        _assert_clean(proc)
        report = ws / "serverless-output" / "validation" / "validation-report.json"
        assert report.exists(), proc.stdout[-400:] + proc.stderr[-600:]
        results[name] = proc.returncode

    assert results["bom"] == results["plain"]
    assert results["bom"] in (0, 2)
