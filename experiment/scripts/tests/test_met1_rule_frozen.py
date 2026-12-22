"""
La regla de MET-1 no cambio despues de fijarse (tarea 22.3; R20.18).

  - con un repositorio git temporal: la logica de `rule_frozen.py` acepta una regla intacta y detecta una regla cambiada
    despues del commit registrado, un commit que no es ancestro y una regla fijada despues de la medicion;
  - con el historial real: la seccion "Regla de medicion de MET-1 fijada antes de medir" de
    `experiment/EXPERIMENT_DESIGN.md` no cambio desde el commit que la fijo; y, cuando existan los resultados de MET-1,
    su `rule.commit` y su `rule.section_sha256` se comprueban contra ese historial (se omite con motivo si aun no hay).
"""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = Path(__file__).resolve().parents[1] / "rule_frozen.py"
_spec = importlib.util.spec_from_file_location("rule_frozen", SCRIPT)
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

PATH = "experiment/EXPERIMENT_DESIGN.md"
HEADING = rf.MET1_HEADING
DOC = "# Diseno\n\nIntro.\n\n## {h}\n\nRegla: 25 de 29.\n\n```text\n## no es seccion\n```\n\n## Otra seccion\n\nTexto.\n"


def _git(repo, *args, date=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.org")
    if date:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = date
    out = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, env=env)
    assert out.returncode == 0, out.stderr.decode()
    return out.stdout.decode().strip()


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "experiment").mkdir()
    (tmp_path / PATH).write_text(DOC.format(h=HEADING), encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "fijar regla", date="2026-12-13T10:00:00+00:00")
    return tmp_path


def _edit(repo, old, new, message, date="2026-12-20T10:00:00+00:00"):
    path = repo / PATH
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message, date=date)


def test_the_section_hash_ignores_other_sections_and_fenced_headings(repo):
    text = (repo / PATH).read_text(encoding="utf-8")
    first = rf.section_sha256(text, HEADING)
    assert rf.section_sha256(text.replace("Texto.", "Otro texto."), HEADING) == first
    assert rf.section_sha256(text.replace("25 de 29", "20 de 29"), HEADING) != first
    assert "## no es seccion" in rf.section_body(text, HEADING)
    with pytest.raises(ValueError):
        rf.section_sha256(text, "No existe")


def test_an_untouched_rule_has_no_problems_and_its_commit_is_the_one_that_fixed_it(repo):
    rule = rf.current_rule(repo, PATH, HEADING)
    assert rule["commit"] == _git(repo, "rev-parse", "HEAD")
    assert rf.check_rule(repo, PATH, HEADING, rule["commit"], rule["section_sha256"], "2026-12-14") == []


def test_edits_outside_the_rule_section_do_not_count_as_a_change(repo):
    rule = rf.current_rule(repo, PATH, HEADING)
    _edit(repo, "Texto.", "Texto cambiado.", "editar otra seccion")
    assert rf.check_rule(repo, PATH, HEADING, rule["commit"], rule["section_sha256"], "2026-12-21") == []
    assert rf.current_rule(repo, PATH, HEADING)["commit"] == rule["commit"]


def test_a_change_to_the_rule_after_it_was_fixed_is_detected(repo):
    rule = rf.current_rule(repo, PATH, HEADING)
    _edit(repo, "25 de 29", "20 de 29", "bajar el umbral despues de medir")
    problems = rf.check_rule(repo, PATH, HEADING, rule["commit"], rule["section_sha256"], "2026-12-21")
    assert any("cambio en el commit" in p for p in problems)
    assert rf.current_rule(repo, PATH, HEADING)["commit"] != rule["commit"], "una regla nueva se fija en un commit nuevo"


def test_an_uncommitted_change_to_the_rule_is_detected(repo):
    rule = rf.current_rule(repo, PATH, HEADING)
    path = repo / PATH
    path.write_text(path.read_text(encoding="utf-8").replace("25 de 29", "20 de 29"), encoding="utf-8")
    assert any("copia de trabajo" in p for p in rf.check_rule(repo, PATH, HEADING, rule["commit"], rule["section_sha256"]))


def test_a_rule_fixed_after_the_measurement_is_detected(repo):
    rule = rf.current_rule(repo, PATH, HEADING)
    problems = rf.check_rule(repo, PATH, HEADING, rule["commit"], rule["section_sha256"], "2026-12-10")
    assert any("despues de la medicion" in p for p in problems)


def test_a_commit_that_is_not_an_ancestor_or_does_not_exist_is_rejected(repo):
    rule = rf.current_rule(repo, PATH, HEADING)
    assert any("no existe o no es ancestro" in p for p in rf.check_rule(repo, PATH, HEADING, "f" * 40, rule["section_sha256"]))


def test_the_real_met1_rule_has_not_changed_since_the_commit_that_fixed_it():
    if subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=str(REPO), capture_output=True).returncode != 0:
        pytest.skip("hace falta un clon del repositorio con su historial")
    try:
        rule = rf.current_rule(REPO, PATH, HEADING)
    except RuntimeError as exc:
        pytest.fail(str(exc))
    assert rf.check_rule(REPO, PATH, HEADING, rule["commit"], rule["section_sha256"]) == []


def test_the_recorded_rule_of_the_real_results_matches_the_git_history():
    results = [REPO / "experiment" / "results" / f"functional-coverage-{name}.json" for name in ("t3", "baseline")]
    present = [p for p in results if p.is_file()]
    if not present:
        pytest.skip("aun no hay resultados de MET-1 (tarea 22.9): no hay `rule.commit` que comprobar")
    for path in present:
        data = json.loads(path.read_text(encoding="utf-8"))
        rule = data["rule"]
        assert rf.check_rule(REPO, rule["file"], HEADING, rule["commit"], rule["section_sha256"], data["run"]["date"]) == []