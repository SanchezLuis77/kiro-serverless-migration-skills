"""
Prueba del preparador del espacio de trabajo de la sesion T3 (tarea 21.1; R20.5, R23.4).

Comprueba, sobre el espacio de trabajo que crea `experiment/scripts/prepare_t3_workspace.py`:
  - `monolith/app` es identico al de `monolith/app` del repositorio;
  - no hay salida del Baseline (`serverless_taller`), ni manifiesto, ni bases `*.db`;
  - los cinco Skills de `.kiro/skills/` son iguales a los de la etiqueta de congelacion (o a `HEAD` si el clon no
    trae las etiquetas, como el de CI), sin `.hypothesis` ni `__pycache__`;
  - `T3_PROMPT.md` es el prompt del Baseline, no esta vacio, no contiene `PENDIENTE` y su SHA-256 es el registrado en
    `experiment/EXPERIMENT_DESIGN.md`;
  - un espacio de trabajo existente no se sobrescribe sin `force`.
"""
import hashlib
import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "experiment" / "scripts" / "prepare_t3_workspace.py"
DESIGN = REPO / "experiment" / "EXPERIMENT_DESIGN.md"

_spec = importlib.util.spec_from_file_location("prepare_t3_workspace", SCRIPT)
prep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prep)


def _git_ok(*args):
    try:
        return subprocess.run(["git", *args], cwd=str(REPO), capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


pytestmark = pytest.mark.skipif(not _git_ok("rev-parse", "--is-inside-work-tree"),
                                reason="hace falta git y un clon del repositorio")

#: La etiqueta de congelacion si existe; en un clon superficial (CI) no hay etiquetas y se usa HEAD.
REF = prep.DEFAULT_REF if _git_ok("rev-parse", "--verify", "--quiet", prep.DEFAULT_REF + "^{commit}") else "HEAD"


def _lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    out = tmp_path_factory.mktemp("t3") / "session-workspace"
    summary = prep.prepare(out, ref=REF, repo=REPO)
    return out, summary


def test_the_app_folder_is_identical_to_the_monolith(workspace):
    out, summary = workspace
    assert prep.tree_digest(out / "monolith" / "app") == prep.tree_digest(REPO / "monolith" / "app")
    assert summary["app_digest"] == prep.tree_digest(REPO / "monolith" / "app")


def test_baseline_output_manifest_and_databases_are_not_copied(workspace):
    out, _ = workspace
    in_monolith = [p.relative_to(out).as_posix() for p in (out / "monolith").rglob("*")
                   if p.name == "serverless_taller" or p.name.startswith("migration-manifest") or p.suffix == ".db"]
    anywhere = [p.relative_to(out).as_posix() for p in out.rglob("serverless_taller")]
    assert in_monolith == [] and anywhere == []
    assert (out / "monolith" / "run.py").is_file(), "la copia debe conservar el resto del monolito"


def test_exactly_the_five_skills_are_installed(workspace):
    out, summary = workspace
    installed = sorted(p.name for p in (out / ".kiro" / "skills").iterdir())
    expected = prep.skill_folders(REPO, REF)
    assert installed == expected and len(installed) == 5
    assert summary["skills"] == expected


def test_the_installed_skills_are_the_ones_in_the_tag(workspace):
    out, _ = workspace
    problems = []
    for name in prep.skill_folders(REPO, REF):
        listing = subprocess.run(["git", "ls-tree", "-r", "--name-only", REF, "--", f"skills/{name}"],
                                 cwd=str(REPO), capture_output=True, check=True).stdout.decode("utf-8").splitlines()
        wanted = {line: Path(line).parts[1:] for line in listing if not prep.is_excluded(Path(line).parts)}
        for line, parts in wanted.items():
            target = out / ".kiro" / "skills" / Path(*parts)
            blob = subprocess.run(["git", "show", f"{REF}:{line}"], cwd=str(REPO), capture_output=True, check=True).stdout
            if not target.is_file():
                problems.append(f"falta {line}")
            elif _lf(target.read_bytes()) != _lf(blob):
                problems.append(f"distinto {line}")
        installed = {p.relative_to(out / ".kiro" / "skills").as_posix() for p in (out / ".kiro" / "skills" / name).rglob("*") if p.is_file()}
        expected = {Path(*parts).as_posix() for parts in wanted.values()}
        extra = sorted(installed - expected)
        problems += [f"sobra {name}/{e}" for e in extra]
    assert problems == []


def test_no_hypothesis_or_pycache_folder_is_installed(workspace):
    out, _ = workspace
    assert [p for p in (out / ".kiro").rglob("*") if p.name in (".hypothesis", "__pycache__")] == []


def test_the_exclusion_rule_covers_hypothesis_and_pycache_at_any_depth():
    assert prep.is_excluded(("skill-01-analyzer", "scripts", "__pycache__", "x.pyc"))
    assert prep.is_excluded((".hypothesis", "examples"))
    assert not prep.is_excluded(("skill-01-analyzer", "scripts", "analyze_monolith.py"))


def test_the_t3_prompt_is_the_baseline_prompt(workspace):
    out, summary = workspace
    prompt = (out / "T3_PROMPT.md").read_text(encoding="utf-8")
    assert prompt.strip() != "" and "PENDIENTE" not in prompt
    recorded = re.search(r"SHA-256 del prompt[^`]*`([0-9a-f]{64})`", DESIGN.read_text(encoding="utf-8"))
    assert recorded and hashlib.sha256(prompt.encode("utf-8")).hexdigest() == recorded.group(1)
    assert summary["prompt_sha256"] == recorded.group(1)


def test_a_modified_prompt_in_the_design_document_is_rejected():
    text = DESIGN.read_text(encoding="utf-8")
    with pytest.raises(prep.T3Error, match="SHA-256"):
        prep.baseline_prompt(text.replace("informe detallado", "informe breve", 1))


def test_an_existing_workspace_is_not_overwritten_without_force(workspace, tmp_path):
    out = tmp_path / "ws"
    prep.prepare(out, ref=REF, repo=REPO)
    (out / "marca.txt").write_text("sesion", encoding="utf-8")
    with pytest.raises(prep.T3Error, match="--force"):
        prep.prepare(out, ref=REF, repo=REPO)
    assert (out / "marca.txt").is_file(), "el espacio de trabajo existente no debe tocarse"
    prep.prepare(out, ref=REF, repo=REPO, force=True)
    assert not (out / "marca.txt").exists()


def test_a_missing_tag_gives_a_clear_error_and_exit_code_2(tmp_path):
    with pytest.raises(prep.T3Error, match="git fetch --tags") as info:
        prep.prepare(tmp_path / "x", ref="etiqueta-que-no-existe", repo=REPO)
    assert info.value.code == 2
    assert prep.main(["--output", str(tmp_path / "y"), "--ref", "etiqueta-que-no-existe"]) == 2