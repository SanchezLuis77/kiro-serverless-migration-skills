"""
Formato de los SKILL.md según el estándar agentskills.io y la documentación de Kiro, e instalación
desde cero.

Antecedente: los 5 Skills incumplían el estándar que el objetivo específico 2 del anteproyecto exige
("siguiendo el estándar agentskills.io"): el `name` no coincidía con la carpeta, usaban campos no
permitidos (version, author, tags, triggers) y `tags: ["a","b"]` ni siquiera se parseaba como YAML en
el validador oficial. Además los comandos apuntaban a `skills/skill-0X-.../`, una ruta que solo existe en
este repositorio.

Hay dos capas:
  - pruebas propias de la especificación, que corren siempre (no dependen de ningún paquete);
  - el validador de referencia `skills-ref`, que se omite si no está instalado.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SKILLS_DIR = REPO / "skills"
SKILL_DIRS = sorted(p for p in SKILLS_DIR.glob("skill-*") if (p / "SKILL.md").exists())

ALLOWED_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

SCRIPTS = {
    "skill-01-analyzer": "analyze_monolith.py",
    "skill-02-persistence": "generate_persistence.py",
    "skill-03-strangler": "generate_strangler.py",
    "skill-04-uploads": "generate_uploads.py",
    "skill-05-validator": "validate_infrastructure.py",
}


def load(skill: Path):
    text = (skill / "SKILL.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert match, f"{skill.name}: SKILL.md sin frontmatter"
    return yaml.safe_load(match.group(1)), match.group(2), text


def test_the_five_skills_are_present():
    assert [p.name for p in SKILL_DIRS] == list(SCRIPTS)


# ---------------------------------------------------------------------------
# Especificación agentskills.io (reglas propias, siempre activas)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("skill", SKILL_DIRS, ids=lambda p: p.name)
class TestSpecification:
    def test_frontmatter_is_valid_yaml_with_the_required_fields(self, skill):
        meta, _, _ = load(skill)
        assert isinstance(meta, dict) and {"name", "description"} <= set(meta)

    def test_name_matches_the_folder_name(self, skill):
        meta, _, _ = load(skill)
        assert meta["name"] == skill.name

    def test_name_follows_the_naming_rules(self, skill):
        meta, _, _ = load(skill)
        assert len(meta["name"]) <= 64 and NAME_RE.match(meta["name"]), meta["name"]
        assert "--" not in meta["name"]

    def test_only_fields_defined_by_the_standard_are_used(self, skill):
        meta, _, _ = load(skill)
        assert set(meta) <= ALLOWED_FIELDS, f"campos no permitidos: {set(meta) - ALLOWED_FIELDS}"

    def test_description_is_non_empty_and_within_the_limit(self, skill):
        meta, _, _ = load(skill)
        assert 1 <= len(meta["description"]) <= 1024

    def test_metadata_is_a_map_of_strings(self, skill):
        meta, _, _ = load(skill)
        for key, value in (meta.get("metadata") or {}).items():
            assert isinstance(key, str) and isinstance(value, str), (key, value)

    def test_skill_md_stays_under_the_recommended_500_lines(self, skill):
        _, _, text = load(skill)
        assert len(text.splitlines()) < 500

    def test_description_tells_when_to_use_the_skill(self, skill):
        """Kiro activa los Skills comparando la petición con la descripción: debe incluir los disparadores."""
        meta, _, _ = load(skill)
        assert "Úsalo cuando" in meta["description"]
        assert meta["description"].count('"') >= 4, "faltan frases de activación entre comillas"


# ---------------------------------------------------------------------------
# Rutas de los comandos: relativas al Skill, no al repositorio
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("skill", SKILL_DIRS, ids=lambda p: p.name)
class TestInstalledPaths:
    def test_commands_do_not_depend_on_this_repository_layout(self, skill):
        """`python skills/skill-01-analyzer/...` solo existe aquí; instalado en .kiro/skills/ no funcionaría."""
        _, body, _ = load(skill)
        offenders = [line.strip() for line in body.splitlines()
                     if re.search(r"python\s+(?:\./)?skills/skill-", line)]
        assert offenders == []

    def test_commands_use_the_skill_dir_placeholder_and_it_is_explained(self, skill):
        _, body, _ = load(skill)
        assert "python <SKILL_DIR>/scripts/" in body
        assert "`<SKILL_DIR>` es la carpeta donde está instalado este Skill" in body

    def test_the_script_the_skill_md_names_exists_in_the_skill(self, skill):
        _, body, _ = load(skill)
        named = set(re.findall(r"python <SKILL_DIR>/scripts/(\w+\.py)", body))
        assert named == {SCRIPTS[skill.name]}
        assert (skill / "scripts" / SCRIPTS[skill.name]).exists()


def test_validator_skill_refers_to_sibling_skills_through_their_own_placeholder():
    _, body, _ = load(SKILLS_DIR / "skill-05-validator")
    assert "<SKILLS_DIR>/skill-02-persistence/scripts/generate_persistence.py" in body
    assert "`<SKILLS_DIR>` es la carpeta que contiene todos los Skills" in body


# ---------------------------------------------------------------------------
# Validador oficial de referencia (skills-ref)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("skill", SKILL_DIRS, ids=lambda p: p.name)
def test_reference_validator_accepts_the_skill(skill):
    skills_ref = pytest.importorskip("skills_ref")
    assert skills_ref.validate(skill) == []


# ---------------------------------------------------------------------------
# Instalación desde cero: otro proyecto, otro Kiro
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def other_project(tmp_path_factory):
    """Proyecto vacío con el monolito y los Skills copiados en .kiro/skills/, sin nada de este repositorio."""
    project = tmp_path_factory.mktemp("otro-proyecto")
    shutil.copytree(REPO / "monolith", project / "monolith",
                    ignore=shutil.ignore_patterns("__pycache__", "serverless_taller", "migration-manifest*.json", "*.db"))
    for skill in SKILL_DIRS:
        dest = project / ".kiro" / "skills" / skill.name
        shutil.copytree(skill, dest, ignore=shutil.ignore_patterns("__pycache__", "tests", ".hypothesis"))
    return project


def _run(project, skill_name, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")}
    script = project / ".kiro" / "skills" / skill_name / "scripts" / SCRIPTS[skill_name]
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(project), env=env)


def test_installed_copies_still_pass_the_reference_validator(other_project):
    skills_ref = pytest.importorskip("skills_ref")
    for skill in SKILL_DIRS:
        assert skills_ref.validate(other_project / ".kiro" / "skills" / skill.name) == []


def test_the_whole_chain_runs_from_the_installed_location(other_project):
    """Los 5 scripts, ejecutados desde .kiro/skills/<skill>/scripts/ con la raíz del proyecto como cwd."""
    manifest = other_project / "monolith" / "migration-manifest.json"
    steps = [
        ("skill-01-analyzer", "--path", "monolith"),
        ("skill-02-persistence", "--manifest", manifest, "--monolith", "monolith"),
        ("skill-03-strangler", "--manifest", manifest),
        ("skill-04-uploads", "--manifest", manifest, "--bucket-name", "mi-bucket"),
        ("skill-05-validator", "--manifest", manifest),
    ]
    for skill_name, *args in steps:
        proc = _run(other_project, skill_name, *args)
        assert proc.returncode == 0, f"{skill_name}: {proc.stdout[-500:]}{proc.stderr[-500:]}"

    assert manifest.exists()
    produced = {p.name for p in (other_project / "serverless-output").iterdir()}
    assert produced == {"persistence", "strangler", "uploads", "validation"}


def test_the_chain_ends_with_a_passing_validation(other_project):
    import json
    report = json.loads((other_project / "serverless-output" / "validation" / "validation-report.json")
                        .read_text(encoding="utf-8"))
    assert report["deployment_ready"] is True
