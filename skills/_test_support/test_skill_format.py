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
  - el validador de referencia `skills-ref`, que se omite si no está instalado, salvo con
    `REQUIRE_SKILLS_REF=1` (CI y verificación final), donde su ausencia es un fallo (R24.1).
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


REQUIRED_SECTIONS = ("Cuándo activar este Skill", "Instrucciones para el agente", "Output generado")
LIMITATIONS_TITLE = "Limitaciones y restricciones de compatibilidad"
COMPATIBILITY_TITLE = "Restricciones de compatibilidad"


def skill_folders(root: Path):
    """Carpetas `skill-*` de `root`: lo que cuenta R24.6. `_test_support` y `.hypothesis` no son Skills."""
    return sorted(p.name for p in root.iterdir() if p.is_dir() and p.name.startswith("skill-"))


def sections(body: str):
    """(nivel, título, contenido) de cada título `##`/`###` fuera de bloques de código.

    Dentro de ``` los `#` son comentarios de shell o de Python, no títulos. El contenido llega hasta el
    siguiente título del mismo nivel o superior.
    """
    lines, fenced, marks = body.splitlines(), False, []
    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        match = None if fenced else re.match(r"(#{2,3})\s+(.*?)\s*$", line)
        if match:
            marks.append((i, len(match.group(1)), match.group(2)))
    result = []
    for n, (start, level, title) in enumerate(marks):
        end = next((j for j, lv, _ in marks[n + 1:] if lv <= level), len(lines))
        result.append((level, title, "\n".join(lines[start + 1:end]).strip()))
    return result


def declares_limitations_and_compatibility(body: str) -> bool:
    """R24.2 / T1: el título combinado, o el par equivalente (restricciones de compatibilidad + limitaciones)."""
    found = sections(body)
    if any(title == LIMITATIONS_TITLE and content for _, title, content in found):
        return True
    restrictions = any(level == 2 and title == COMPATIBILITY_TITLE and content for level, title, content in found)
    limitations = any("limitaciones" in title.lower() and content for _, title, content in found)
    return restrictions and limitations


# Comandos con rutas de este repositorio (`skills/skill-0N-...`): instalado en `.kiro/skills/` no existen.
REPO_PATH_RE = re.compile(r"(?<!\.kiro/)(?<!\.kiro\\)skills[/\\]skill-0\d")
SCRIPT_CALL_RE = re.compile(r"\b(?:python3?|py)\b[^\n`]*?scripts[/\\]")
PLACEHOLDER_PATH_RE = re.compile(r"<SKILL_DIR>/scripts/|<SKILLS_DIR>/skill-0[\dX]-[^/\s]+/scripts/")


def command_path_offenders(text: str):
    """Líneas con ruta del repositorio, o que invocan un script de `scripts/` sin `<SKILL_DIR>`/`<SKILLS_DIR>`."""
    return [line.strip() for line in text.splitlines()
            if REPO_PATH_RE.search(line) or (SCRIPT_CALL_RE.search(line) and not PLACEHOLDER_PATH_RE.search(line))]


def _skills_ref():
    """Importa el validador de referencia. Con `REQUIRE_SKILLS_REF=1` su ausencia falla en vez de omitir (R24.1)."""
    if os.environ.get("REQUIRE_SKILLS_REF") == "1":
        try:
            import skills_ref
        except ImportError:
            pytest.fail("REQUIRE_SKILLS_REF=1 pero `skills-ref` no está instalado "
                        "(python -m pip install -r requirements-dev.txt)")
        return skills_ref
    return pytest.importorskip("skills_ref")


def test_the_five_skills_are_present():
    assert [p.name for p in SKILL_DIRS] == list(SCRIPTS)


# ---------------------------------------------------------------------------
# Exactamente cinco Skills (R24.6): se cuentan las carpetas, no solo las que tienen SKILL.md
# ---------------------------------------------------------------------------

def test_there_are_exactly_five_skill_folders_and_no_sixth():
    folders = skill_folders(SKILLS_DIR)
    assert len(folders) == 5, folders
    assert folders == list(SCRIPTS)
    # Un sexto Skill con otro nombre también se detectaría por su SKILL.md.
    assert sorted(p.parent.name for p in SKILLS_DIR.glob("*/SKILL.md") if p.parent.name not in SCRIPTS) == []


def test_the_folder_count_ignores_support_folders_but_sees_a_sixth_skill(tmp_path):
    for name in (*SCRIPTS, "_test_support", ".hypothesis"):
        (tmp_path / name).mkdir()
    assert skill_folders(tmp_path) == list(SCRIPTS)
    (tmp_path / "skill-06-extra").mkdir()
    assert len(skill_folders(tmp_path)) == 6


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
# Secciones del cuerpo (R24.2, T1)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("skill", SKILL_DIRS, ids=lambda p: p.name)
class TestRequiredSections:
    def test_has_the_when_to_activate_instructions_and_output_sections(self, skill):
        _, body, _ = load(skill)
        found = {title: (level, content) for level, title, content in sections(body)}
        for title in REQUIRED_SECTIONS:
            assert title in found, f"falta la sección «{title}»"
            level, content = found[title]
            assert level == 2 and content, f"«{title}» debe ser un título `##` con contenido"

    def test_declares_its_limitations_and_compatibility_restrictions(self, skill):
        """Se acepta «Limitaciones y restricciones de compatibilidad» o el par «Restricciones de compatibilidad»
        más un título de limitaciones (los cinco SKILL.md usan el par)."""
        _, body, _ = load(skill)
        assert declares_limitations_and_compatibility(body), \
            f"falta «{LIMITATIONS_TITLE}» (o «{COMPATIBILITY_TITLE}» y una sección de limitaciones)"


def test_the_section_check_ignores_code_comments_and_requires_both_halves():
    in_code = "## Output generado\ntexto\n```bash\n## Restricciones de compatibilidad\n```\n"
    assert [title for _, title, _ in sections(in_code)] == ["Output generado"]
    restrictions = f"## {COMPATIBILITY_TITLE}\n- Solo AWS.\n"
    assert not declares_limitations_and_compatibility(restrictions)
    assert declares_limitations_and_compatibility(restrictions + "## Limitaciones\n- Sin datos de producción.\n")
    assert declares_limitations_and_compatibility(f"## {LIMITATIONS_TITLE}\n- Solo AWS.\n")
    assert not declares_limitations_and_compatibility(f"## {LIMITATIONS_TITLE}\n\n## Otra\ntexto\n")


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


@pytest.mark.parametrize("skill", SKILL_DIRS, ids=lambda p: p.name)
def test_no_command_uses_a_repository_path_instead_of_the_placeholder(skill):
    """Cubre también `cd skills/skill-0N-...`, `python3`, `py`, el frontmatter y las barras invertidas."""
    _, _, text = load(skill)
    assert command_path_offenders(text) == []


def test_the_command_path_check_detects_repository_paths_and_accepts_the_placeholders():
    bad = ["python skills/skill-01-analyzer/scripts/analyze_monolith.py",
           "cd skills\\skill-02-persistence && python scripts/generate_persistence.py",
           "python3 scripts/generate_uploads.py --manifest m.json"]
    assert command_path_offenders("\n".join(bad)) == bad
    good = ["python <SKILL_DIR>/scripts/analyze_monolith.py --path monolith",
            "python <SKILLS_DIR>/skill-0X-<nombre>/scripts/generate_<nombre>.py --manifest m.json",
            "`.kiro/skills/skill-01-analyzer/` en el workspace, o `~/.kiro/skills/skill-01-analyzer/`"]
    assert command_path_offenders("\n".join(good)) == []


def test_validator_skill_refers_to_sibling_skills_through_their_own_placeholder():
    _, body, _ = load(SKILLS_DIR / "skill-05-validator")
    assert "<SKILLS_DIR>/skill-02-persistence/scripts/generate_persistence.py" in body
    assert "`<SKILLS_DIR>` es la carpeta que contiene todos los Skills" in body


# ---------------------------------------------------------------------------
# Validador oficial de referencia (skills-ref)
# ---------------------------------------------------------------------------

def test_a_missing_skills_ref_fails_with_the_requirement_flag_and_is_skipped_without_it(monkeypatch):
    """R24.1: con REQUIRE_SKILLS_REF=1 la ausencia de skills-ref es un fallo, no una omisión."""
    monkeypatch.setitem(sys.modules, "skills_ref", None)  # `import skills_ref` lanza ImportError
    monkeypatch.setenv("REQUIRE_SKILLS_REF", "1")
    with pytest.raises(pytest.fail.Exception, match="REQUIRE_SKILLS_REF=1"):
        _skills_ref()
    monkeypatch.delenv("REQUIRE_SKILLS_REF")
    with pytest.raises(pytest.skip.Exception):
        _skills_ref()


@pytest.mark.parametrize("skill", SKILL_DIRS, ids=lambda p: p.name)
def test_reference_validator_accepts_the_skill(skill):
    skills_ref = _skills_ref()
    assert skills_ref.validate(skill) == []


# ---------------------------------------------------------------------------
# Instalación desde cero: otro proyecto, otro Kiro
# ---------------------------------------------------------------------------

def _install_project(project):
    """Proyecto vacío con el monolito y los Skills copiados en .kiro/skills/, sin nada de este repositorio."""
    shutil.copytree(REPO / "monolith", project / "monolith",
                    ignore=shutil.ignore_patterns("__pycache__", "serverless_taller", "migration-manifest*.json", "*.db"))
    for skill in SKILL_DIRS:
        dest = project / ".kiro" / "skills" / skill.name
        shutil.copytree(skill, dest, ignore=shutil.ignore_patterns("__pycache__", "tests", ".hypothesis"))
    return project


@pytest.fixture(scope="module")
def other_project(tmp_path_factory):
    """Proyecto vacio con los Skills instalados en .kiro/skills/ (cadena con los argumentos minimos)."""
    return _install_project(tmp_path_factory.mktemp("otro-proyecto"))


@pytest.fixture(scope="module")
def other_project_all(tmp_path_factory):
    """Segundo proyecto igual, para la variante con `--generate all`."""
    return _install_project(tmp_path_factory.mktemp("otro-proyecto-all"))


def _run(project, skill_name, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")}
    script = project / ".kiro" / "skills" / skill_name / "scripts" / SCRIPTS[skill_name]
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(project), env=env)


def test_installed_copies_still_pass_the_reference_validator(other_project):
    skills_ref = _skills_ref()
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


def test_the_whole_chain_with_generate_all_runs_from_the_installed_location(other_project_all):
    """Variante con `--generate all` (R24.7): el Skill 05 genera ademas la observabilidad y la operacion."""
    import json
    project = other_project_all
    manifest = project / "monolith" / "migration-manifest.json"
    steps = [
        ("skill-01-analyzer", "--path", "monolith"),
        ("skill-02-persistence", "--manifest", manifest, "--monolith", "monolith"),
        ("skill-03-strangler", "--manifest", manifest),
        ("skill-04-uploads", "--manifest", manifest, "--bucket-name", "mi-bucket"),
        ("skill-05-validator", "--manifest", manifest, "--generate", "all"),
    ]
    for skill_name, *args in steps:
        proc = _run(project, skill_name, *args)
        assert proc.returncode == 0, f"{skill_name}: {proc.stdout[-500:]}{proc.stderr[-500:]}"

    output = project / "serverless-output"
    produced = {p.name for p in output.iterdir()}
    assert produced == {"persistence", "strangler", "uploads", "validation", "observability", "operations"}
    for relative in ("observability/template-observability.yaml", "operations/env.json",
                     "operations/seed_dev_data.py", "operations/LOCAL_DEV.md"):
        assert (output / relative).is_file(), f"falta {relative}"
    report = json.loads((output / "validation" / "validation-report.json").read_text(encoding="utf-8"))
    assert report["deployment_ready"] is True


# ---------------------------------------------------------------------------
# README: las dos vias de instalacion y ninguna publicacion en el marketplace de Kiro (R24.7)
# ---------------------------------------------------------------------------

GITHUB_SKILL_URL = re.compile(r"https://github\.com/[\w.-]+/kiro-serverless-migration-skills/tree/main/skills/skill-\d\d-[a-z-]+")
NEGATION = re.compile(r"\b(ning\w*|sin|no)\b", re.IGNORECASE)


def marketplace_mentions_without_negation(text: str):
    """Lineas que hablan del marketplace sin una negacion (`no`, `sin`, `ninguna`): serian una publicacion."""
    return [line.strip() for line in text.splitlines()
            if "marketplace" in line.lower() and not NEGATION.search(line)]


def test_readme_describes_both_installation_ways():
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert re.search(r"cp -r\s+\S+/skills/skill-0\*\s+\.kiro/skills/", text), "falta la via de copiar a .kiro/skills/"
    assert "Import a skill" in text and GITHUB_SKILL_URL.search(text), "falta la via de importar desde GitHub"


def test_no_task_or_readme_text_publishes_in_the_kiro_marketplace():
    texts = {"README.md": REPO / "README.md",
             "tasks.md": REPO / ".kiro" / "specs" / "skills-anteproyecto-compliance" / "tasks.md"}
    offenders = {name: marketplace_mentions_without_negation(path.read_text(encoding="utf-8"))
                 for name, path in texts.items() if path.is_file()}
    assert {name: lines for name, lines in offenders.items() if lines} == {}


def test_the_marketplace_check_flags_a_publication_and_accepts_its_exclusion():
    assert marketplace_mentions_without_negation("Publicar los Skills en el marketplace de Kiro") != []
    assert marketplace_mentions_without_negation("Ninguna tarea publica en el marketplace de Kiro") == []
    assert marketplace_mentions_without_negation("Sin pipeline de CI/CD, sin marketplace") == []
