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
import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings

# `manifests` ya es el nombre de un fixture de este módulo: la estrategia entra con otro nombre.
from _test_support.generators import manifest_bytes, manifests as generated_manifests
from _test_support.manifest_schema import assert_valid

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


# ---------------------------------------------------------------------------
# Property 1: Ida y vuelta del manifiesto (R1.2, R1.3, R1.4)
#
# Para todo manifiesto de `generators.manifests()`, con y sin marca BOM UTF-8: valida contra el
# esquema JSON, los cargadores de los Skills 02 a 05 lo cargan sin error (cada script se ejecuta
# como subproceso, sin importarlo) y serializarlo y volver a cargarlo produce un objeto equivalente.
# ---------------------------------------------------------------------------

@given(manifest=generated_manifests())
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_property_1_manifest_validates_and_round_trips_with_and_without_bom(manifest):
    """
    **Property 1: Ida y vuelta del manifiesto** (esquema y serialización)

    **Validates: Requirements 1.2, 1.4**
    """
    assert_valid(manifest, "el manifiesto generado")
    for bom in (False, True):
        raw = manifest_bytes(manifest, bom=bom)
        assert raw.startswith(BOM) == bom
        reloaded = json.loads(raw.decode("utf-8-sig"))
        assert reloaded == manifest
        assert_valid(reloaded, "el manifiesto recargado")
        assert manifest_bytes(reloaded, bom=bom) == raw


def _run_skills_02_to_05(manifest: dict, ws: Path, *, bom: bool) -> dict:
    """
    Escribe el manifiesto en `<ws>/monolith/` (con o sin BOM) y ejecuta como subproceso los scripts de
    los Skills 02 a 05 sobre él. Devuelve, por Skill, su código de salida y los archivos que creó.
    """
    (ws / "monolith").mkdir(parents=True)
    path = ws / "monolith" / "migration-manifest.json"
    path.write_bytes(manifest_bytes(manifest, bom=bom))
    assert path.read_bytes().startswith(BOM) == bom
    out = ws / "serverless-output"

    # (script, argumentos, códigos de salida que prueban que el manifiesto se cargó, carpeta de salida)
    skills = {
        "skill-02": (SKILLS / "skill-02-persistence/scripts/generate_persistence.py",
                     ("--manifest", path, "--monolith", ws / "monolith", "--output", out / "persistence"),
                     (0,), out / "persistence"),
        "skill-03": (SKILLS / "skill-03-strangler/scripts/generate_strangler.py",
                     ("--manifest", path, "--output", out / "strangler"),
                     (0,), out / "strangler"),
        # Con el manifiesto cargado, el Skill 04 termina con 2 si no hay endpoints de carga de archivos.
        "skill-04": (SKILLS / "skill-04-uploads/scripts/generate_uploads.py",
                     ("--manifest", path, "--output", out / "uploads", "--bucket-name", "p1-test"),
                     (0, 2), out / "uploads"),
        # Sin plantillas generadas, el Skill 05 termina con 2, pero escribe su informe.
        "skill-05": (SKILLS / "skill-05-validator/scripts/validate_infrastructure.py",
                     ("--manifest", path, "--output", out / "validation"),
                     (0, 2), out / "validation"),
    }
    results = {}
    for skill, (script, args, accepted, output) in skills.items():
        proc = _run(script, *args)
        _assert_clean(proc)
        assert proc.returncode in accepted, (
            f"{skill} no cargó el manifiesto ({'con' if bom else 'sin'} BOM), código {proc.returncode}: "
            f"{proc.stdout[-400:]}{proc.stderr[-600:]}")
        results[skill] = (proc.returncode, _tree(output) if output.exists() else [])
    assert (out / "validation" / "validation-report.json").exists()
    return results


@given(manifest=generated_manifests(max_modules=3, max_endpoints=3))
@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
def test_property_1_skills_02_to_05_load_generated_manifests_with_and_without_bom(manifest):
    """
    **Property 1: Ida y vuelta del manifiesto** (cargadores de los Skills 02 a 05)

    Cada Skill carga el manifiesto sin error, y con BOM termina igual y crea los mismos archivos que sin él.

    **Validates: Requirements 1.2, 1.3**
    """
    assert_valid(manifest, "el manifiesto generado")
    with tempfile.TemporaryDirectory(prefix="kiro-p1-") as tmp:
        plain = _run_skills_02_to_05(manifest, Path(tmp) / "plain", bom=False)
        with_bom = _run_skills_02_to_05(manifest, Path(tmp) / "bom", bom=True)
    assert with_bom == plain
