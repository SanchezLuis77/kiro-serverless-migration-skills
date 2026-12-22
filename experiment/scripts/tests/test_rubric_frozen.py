"""
La Rubrica de MET-2 no cambio despues de fijarse (tarea 23.1; R21.9).
  - con un repositorio git temporal: `rule_frozen.check_file` acepta una rubrica intacta y detecta una rubrica cambiada
    despues del commit registrado, un cambio sin confirmar, un commit que no es ancestro y una rubrica fijada despues
    del calculo;
  - con el historial real: `experiment/rubric.json` no cambio desde el commit B de la tarea 3 (el que fijo las reglas de
    medicion) y, cuando exista `residual-effort.json`, el commit y el hash que guarda coinciden con ese historial (se
    omite con motivo si aun no hay resultado).
"""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = Path(__file__).resolve().parents[1] / "rule_frozen.py"
_spec = importlib.util.spec_from_file_location("rule_frozen_rubric", SCRIPT)
rf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rf)

PATH = "experiment/rubric.json"
COMMIT_B = "9112ca4daa21c68846e78ffdf7d1dfa69c6a84b9"
RUBRIC = '{\n  "version": "1.0.0",\n  "efforts": {"GAP-01": 2, "GAP-02": 5}\n}\n'


def _git(repo, *args, date=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.org")
    if date:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = date
    done = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, env=env)
    assert done.returncode == 0, done.stderr.decode()
    return done.stdout.decode().strip()


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "experiment").mkdir()
    (tmp_path / PATH).write_text(RUBRIC, encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "fijar rubrica", date="2026-12-13T10:00:00+00:00")
    return tmp_path


def _edit(repo, text, message, date="2026-12-20T10:00:00+00:00"):
    (repo / PATH).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message, date=date)


def test_the_file_hash_ignores_line_endings():
    assert rf.file_sha256_text(RUBRIC) == rf.file_sha256_text(RUBRIC.replace("\n", "\r\n"))
    assert rf.file_sha256_text(RUBRIC) != rf.file_sha256_text(RUBRIC.replace("5", "6"))


def test_an_untouched_rubric_has_no_problems_and_its_commit_is_the_one_that_fixed_it(repo):
    state = rf.current_file(repo, PATH)
    assert state["commit"] == _git(repo, "rev-parse", "HEAD") and state["file"] == PATH
    assert rf.check_file(repo, PATH, state["commit"], state["sha256"], "2026-12-14") == []


def test_a_commit_that_does_not_touch_the_rubric_does_not_move_its_commit(repo):
    state = rf.current_file(repo, PATH)
    (repo / "otro.txt").write_text("x", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "otro archivo", date="2026-12-15T10:00:00+00:00")
    assert rf.current_file(repo, PATH)["commit"] == state["commit"]
    assert rf.check_file(repo, PATH, state["commit"], state["sha256"], "2026-12-16") == []


def test_a_change_after_the_recorded_commit_is_detected_and_moves_the_current_commit(repo):
    state = rf.current_file(repo, PATH)
    _edit(repo, RUBRIC.replace('"GAP-01": 2', '"GAP-01": 3'), "cambiar la rubrica")
    problems = rf.check_file(repo, PATH, state["commit"], state["sha256"], "2026-12-21")
    assert any("cambio en el commit" in problem for problem in problems)
    assert rf.current_file(repo, PATH)["commit"] != state["commit"]


def test_an_uncommitted_change_is_detected(repo):
    state = rf.current_file(repo, PATH)
    (repo / PATH).write_text(RUBRIC.replace("5", "9"), encoding="utf-8")
    assert any("copia de trabajo" in problem for problem in rf.check_file(repo, PATH, state["commit"], state["sha256"]))
    with pytest.raises(RuntimeError, match="no esta confirmado"):
        rf.current_file(repo, PATH)


def test_a_rubric_fixed_after_the_calculation_and_a_foreign_commit_are_detected(repo):
    state = rf.current_file(repo, PATH)
    late = rf.check_file(repo, PATH, state["commit"], state["sha256"], "2026-12-10")
    assert any("despues de la medicion" in problem for problem in late)
    assert any("no existe o no es ancestro" in problem for problem in rf.check_file(repo, PATH, "f" * 40, state["sha256"]))


def _inside_git():
    return subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=str(REPO), capture_output=True).returncode == 0


def test_the_real_rubric_has_not_changed_since_commit_b():
    if not _inside_git():
        pytest.skip("hace falta un clon del repositorio con su historial")
    state = rf.current_file(REPO, PATH)
    assert state["commit"] == COMMIT_B, "la rubrica cambio despues del commit B de la tarea 3"
    assert rf.check_file(REPO, PATH, state["commit"], state["sha256"]) == []


def test_the_recorded_rubric_of_the_real_result_matches_the_git_history():
    result = REPO / "experiment" / "results" / "residual-effort.json"
    if not result.is_file():
        pytest.skip("aun no hay resultado de MET-2 (tarea 23.3): no hay commit de la rubrica que comprobar")
    data = json.loads(result.read_text(encoding="utf-8"))
    rubric = data["rubric"]
    assert rubric["commit"] == COMMIT_B
    assert rf.check_file(REPO, PATH, rubric["commit"], rubric["sha256"], data["run"]["date"]) == []