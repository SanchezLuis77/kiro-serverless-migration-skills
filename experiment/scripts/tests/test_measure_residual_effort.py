"""
Pruebas del Medidor de esfuerzo residual de MET-2 (tarea 23.1; R21.2 a R21.8, R21.10, R21.11; Property 35).
  - Cifra_Principal: `cerrada` 0 %, `parcial` 50 %, `sin_automatizar` 100 %; las dos Cotas (`parcial` al 100 % y al 0 %)
    se informan siempre; la reduccion se calcula para las tres y el umbral de 60 % (14,7 dias-persona o menos) solo sobre
    la principal; si solo la Cota optimista lo alcanza, el resultado lo declara y no lo marca cumplido;
  - el Baseline recibe `sin_automatizar` en las 14 brechas (36,75) con la misma rubrica; se informa la diferencia con el
    rango de 37 a 40 del anteproyecto;
  - `cerrada` se confirma solo si todas las pruebas verificadoras pasaron (informe JUnit) y el artefacto no depende de
    codigo reutilizado del Baseline; si no, baja a `parcial` y el motivo cita la prueba (GAP-03:
    `experiment/treatment-3/tests/test_blacklist_contract.py`);
  - Property 35: el esfuerzo es una funcion monotona y acotada del estado de las brechas.
"""
import json
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

import functional_cases as fc
import measure_residual_effort as mre
import run_info
from _test_support.generators import GAP_IDS, GAP_STATUSES, gap_status_vectors

RUBRIC = mre.load_rubric()
RUN_BLOCK = {"commit": "a" * 40, "date": "2026-12-26", "python": "3.11.9", "postgres_image": "postgres:15.4",
             "tools": {"cfn-lint": None, "sam": None, "aws": None, "docker": {"client": None, "engine": None}}}
RUBRIC_BLOCK = {"version": "1.0.0", "commit": "b" * 40, "sha256": "c" * 64}
TEST_FILE = "skills/skill-05-validator/scripts/tests/test_s05_operations.py"
CLASSNAME = "skills.skill-05-validator.scripts.tests.test_s05_operations"
#: Estados esperados de la tabla del Skill 05 (design.md, "Estimacion de diseno, no resultado").
DESIGN_STATES = {gap: "cerrada" if gap in ("GAP-05", "GAP-09", "GAP-10", "GAP-11", "GAP-13") else "parcial"
                 for gap in GAP_IDS}
DESIGN_STATES["GAP-14"] = "sin_automatizar"
RANK = {"cerrada": 0, "parcial": 1, "sin_automatizar": 2}


def coverage(statuses, tests=(TEST_FILE,)):
    return {"total_gaps": 14, "gaps": [{"id": gap, "status": statuses[gap], "max_status": "cerrada", "evidence": [],
                                         "verifying_tests": list(tests), "missing": []} for gap in GAP_IDS]}


def junit(*cases):
    """Informe JUnit de pytest con (classname, nombre, resultado); resultado: pass, fail, error o skip."""
    body = []
    for classname, name, outcome in cases:
        inner = {"pass": "", "fail": '<failure message="x"/>', "error": '<error message="x"/>',
                 "skip": '<skipped message="x"/>'}[outcome]
        body.append(f'<testcase classname="{classname}" name="{name}">{inner}</testcase>')
    return f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{"".join(body)}</testsuite></testsuites>'


def passing():
    return mre.parse_junit_text(junit((CLASSNAME, "test_a", "pass"), (CLASSNAME + ".TestX", "test_b", "pass")))


def effective(statuses, cases=None, provenance=None, tests=(TEST_FILE,)):
    gaps = mre.confirm_gaps(coverage(statuses, tests), passing() if cases is None else cases, provenance, RUBRIC)
    return {gap["id"]: gap for gap in gaps}


# --- Rubrica y cifras ----------------------------------------------------------------------------
def test_the_rubric_has_the_14_gaps_the_weights_and_the_baseline_total():
    assert list(RUBRIC["efforts"]) == list(GAP_IDS) and RUBRIC["status_factor"] == {
        "cerrada": 0.0, "parcial": 0.5, "sin_automatizar": 1.0}
    assert sum(RUBRIC["efforts"].values()) == RUBRIC["baseline_total"] == 36.75
    assert RUBRIC["threshold_reduction_percent"] == 60


def test_the_principal_figure_weights_closed_0_partial_50_and_not_automated_100():
    states = {gap: "sin_automatizar" for gap in GAP_IDS}
    states["GAP-05"], states["GAP-01"], states["GAP-02"] = "cerrada", "parcial", "parcial"
    assert mre.figures(RUBRIC, states)["principal"] == 36.75 - 5 - 2 - 5 + 0.5 * 7


def test_the_two_bounds_are_partial_at_100_and_partial_at_0_and_are_always_reported():
    figures = mre.figures(RUBRIC, DESIGN_STATES)
    assert figures == {"principal": 12.125, "conservative": 21.25, "optimistic": 3.0}
    reduction = mre.reductions(RUBRIC, figures)
    assert reduction == {"principal": 67.0, "conservative": 42.2, "optimistic": 91.8}


def test_the_threshold_is_evaluated_only_on_the_principal_figure_at_14_7_person_days():
    assert mre.threshold_met(RUBRIC, 14.7) is True
    assert mre.threshold_met(RUBRIC, 14.7001) is False
    assert mre.max_effort_for_threshold(RUBRIC) == 14.7


def test_when_only_the_optimistic_bound_reaches_the_threshold_the_result_says_so_and_does_not_meet_it():
    states = {gap: "parcial" for gap in GAP_IDS}
    result = mre.measure(coverage(states), passing(), None, RUBRIC, RUN_BLOCK, RUBRIC_BLOCK)
    t3 = result["t3"]
    assert t3["principal"] == 18.375 and t3["threshold_met_on_principal"] is False
    assert t3["reduction_percent"]["optimistic"] == 100.0 and t3["only_optimistic_reaches_threshold"] is True
    assert "solo la Cota optimista" in t3["declaration"]


def test_the_baseline_has_all_14_gaps_not_automated_with_the_same_rubric_and_the_difference_is_reported():
    baseline = {gap: "sin_automatizar" for gap in GAP_IDS}
    assert mre.figures(RUBRIC, baseline) == {"principal": 36.75, "conservative": 36.75, "optimistic": 36.75}
    result = mre.measure(coverage(DESIGN_STATES), passing(), None, RUBRIC, RUN_BLOCK, RUBRIC_BLOCK)
    assert result["baseline"]["effort_person_days"] == 36.75
    assert result["baseline"]["difference_with_proposal_range"] == "36,75 frente a 37 a 40"
    assert {gap["status"] for gap in result["baseline"]["gaps"]} == {"sin_automatizar"}
    assert len(result["baseline"]["gaps"]) == 14


# --- Confirmacion de `cerrada` (R21.10, D-8) -----------------------------------------------------
def closed_only(*gaps):
    return {gap: "cerrada" if gap in gaps else "parcial" for gap in GAP_IDS}


def test_a_closed_gap_is_confirmed_when_all_its_verifying_tests_passed():
    gaps = effective(closed_only("GAP-05"))
    assert gaps["GAP-05"]["effective_status"] == "cerrada" and gaps["GAP-05"]["downgrade_reason"] is None
    assert gaps["GAP-01"]["effective_status"] == "parcial"


@pytest.mark.parametrize("outcome, fragment", [("fail", "fallo"), ("error", "fallo"), ("skip", "omitid")])
def test_a_closed_gap_drops_to_partial_when_a_verifying_test_did_not_pass(outcome, fragment):
    cases = mre.parse_junit_text(junit((CLASSNAME, "test_a", "pass"), (CLASSNAME, "test_b", outcome)))
    gap = effective(closed_only("GAP-05"), cases)["GAP-05"]
    assert gap["status"] == "cerrada" and gap["effective_status"] == "parcial"
    assert TEST_FILE in gap["downgrade_reason"] and fragment in gap["downgrade_reason"]


def test_a_closed_gap_drops_to_partial_without_a_result_or_without_a_verifying_test():
    other = mre.parse_junit_text(junit(("skills.otra.prueba", "test_a", "pass")))
    gap = effective(closed_only("GAP-05"), other)["GAP-05"]
    assert gap["effective_status"] == "parcial" and "no hay resultado" in gap["downgrade_reason"]
    gap = effective(closed_only("GAP-05"), tests=())["GAP-05"]
    assert gap["effective_status"] == "parcial" and "sin prueba verificadora" in gap["downgrade_reason"]


def test_a_test_id_with_a_function_name_matches_only_that_function():
    cases = mre.parse_junit_text(junit((CLASSNAME, "test_a", "pass"), (CLASSNAME, "test_b", "fail")))
    assert effective(closed_only("GAP-05"), cases, tests=(TEST_FILE + "::test_a",))["GAP-05"]["effective_status"] == "cerrada"
    assert effective(closed_only("GAP-05"), cases, tests=(TEST_FILE + "::test_b",))["GAP-05"]["effective_status"] == "parcial"


BLACKLIST_TEST = "experiment/treatment-3/tests/test_blacklist_contract.py"


def provenance(origin, path="shared/auth_utils.py"):
    return {"commit": "a" * 40, "artifacts": [{"path": path, "origin": origin}]}


def test_a_gap_that_depends_on_reused_baseline_code_is_not_closed_and_cites_the_contract_test():
    gap = effective(closed_only("GAP-03"), provenance=provenance("baseline_reused"))["GAP-03"]
    assert gap["effective_status"] == "parcial"
    assert "revocar_token" in gap["downgrade_reason"] and BLACKLIST_TEST in gap["downgrade_reason"]
    nested = provenance("baseline_reused", "salida/functions/auth/handler.py")
    assert effective(closed_only("GAP-03"), provenance=nested)["GAP-03"]["effective_status"] == "parcial"


def test_a_gap_with_baseline_dependencies_stays_closed_only_when_those_files_are_not_reused():
    assert effective(closed_only("GAP-03"), provenance=provenance("edited"))["GAP-03"]["effective_status"] == "cerrada"
    unknown = effective(closed_only("GAP-03"), provenance=None)["GAP-03"]
    assert unknown["effective_status"] == "parcial" and "provenance.json" in unknown["downgrade_reason"]


def test_confirmation_never_upgrades_a_status():
    gaps = effective({gap: "sin_automatizar" if n % 2 else "parcial" for n, gap in enumerate(GAP_IDS)})
    assert all(gap["effective_status"] == gap["status"] and gap["downgrade_reason"] is None for gap in gaps.values())


def test_a_coverage_file_without_the_14_gaps_or_with_an_unknown_status_is_refused():
    incomplete = coverage(DESIGN_STATES)
    incomplete["gaps"].pop()
    with pytest.raises(ValueError, match="GAP-14"):
        mre.confirm_gaps(incomplete, passing(), None, RUBRIC)
    odd = coverage(DESIGN_STATES)
    odd["gaps"][0]["status"] = "casi"
    with pytest.raises(ValueError, match="casi"):
        mre.confirm_gaps(odd, passing(), None, RUBRIC)


# --- Resultado -----------------------------------------------------------------------------------
def test_the_result_is_a_valid_med_2_record_with_the_rubric_and_every_gap(tmp_path):
    result = mre.measure(coverage(DESIGN_STATES), passing(), provenance("edited"), RUBRIC, RUN_BLOCK, RUBRIC_BLOCK)
    assert result["metric"] == "MET-2" and result["status"] == "medido" and result["rubric"] == RUBRIC_BLOCK
    t3 = result["t3"]
    assert [gap["id"] for gap in t3["gaps"]] == list(GAP_IDS)
    assert t3["principal"] == 12.125 and t3["threshold_met_on_principal"] is True
    assert t3["reduction_percent"] == {"principal": 67.0, "conservative": 42.2, "optimistic": 91.8}
    assert t3["only_optimistic_reaches_threshold"] is False and t3["threshold_max_person_days"] == 14.7
    assert run_info.validate_result(result) == []
    run_info.write_result(tmp_path / "residual-effort.json", result)
    assert json.loads((tmp_path / "residual-effort.json").read_text(encoding="utf-8"))["t3"]["principal"] == 12.125


def test_without_the_coverage_file_or_the_junit_report_the_result_is_not_measured():
    for result in (mre.unmeasured_result("falta gap-coverage.json", RUN_BLOCK, RUBRIC_BLOCK),):
        assert result["status"] == "no medido" and result["reason"] == "falta gap-coverage.json"
        assert "t3" not in result and run_info.validate_result(result) == []


def test_the_program_writes_the_result_from_the_files(tmp_path, monkeypatch):
    (tmp_path / "gap-coverage.json").write_text(json.dumps(coverage(DESIGN_STATES)), encoding="utf-8")
    (tmp_path / "t3.xml").write_text(junit((CLASSNAME, "test_a", "pass")), encoding="utf-8")
    output = tmp_path / "residual-effort.json"
    assert mre.main(["--gap-coverage", str(tmp_path / "gap-coverage.json"), "--junit", str(tmp_path / "t3.xml"),
                     "--provenance", str(tmp_path / "no-existe.json"), "--output", str(output)]) == 0
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["status"] == "medido" and data["rubric"]["version"] == "1.0.0"
    assert data["t3"]["gaps"][2]["id"] == "GAP-03"
    missing = tmp_path / "sin-datos.json"
    assert mre.main(["--gap-coverage", str(tmp_path / "no-existe.json"), "--junit", str(tmp_path / "t3.xml"),
                     "--output", str(missing)]) == 0
    assert json.loads(missing.read_text(encoding="utf-8"))["status"] == "no medido"


# --- Property 35 ---------------------------------------------------------------------------------
PROPERTY = settings(max_examples=60, deadline=None, suppress_health_check=list(HealthCheck))


@PROPERTY
@given(statuses=gap_status_vectors())
def test_property_35_the_effort_is_bounded_and_the_bounds_are_ordered(statuses):
    figures = mre.figures(RUBRIC, statuses)
    assert 0 <= figures["optimistic"] <= figures["principal"] <= figures["conservative"] <= RUBRIC["baseline_total"]


def test_property_35_the_extremes_are_zero_and_the_baseline_total():
    assert mre.figures(RUBRIC, {gap: "cerrada" for gap in GAP_IDS})["principal"] == 0
    assert mre.figures(RUBRIC, {gap: "sin_automatizar" for gap in GAP_IDS})["principal"] == RUBRIC["baseline_total"]


@PROPERTY
@given(statuses=gap_status_vectors(), gap=st.sampled_from(GAP_IDS), better=st.sampled_from(GAP_STATUSES))
def test_property_35_improving_one_gap_never_increases_the_effort(statuses, gap, better):
    improved = dict(statuses)
    if RANK[better] < RANK[statuses[gap]]:
        improved[gap] = better
    before, after = mre.figures(RUBRIC, statuses), mre.figures(RUBRIC, improved)
    assert all(after[key] <= before[key] for key in before)


@PROPERTY
@given(statuses=gap_status_vectors())
def test_property_35_a_gap_that_depends_on_reused_baseline_code_is_never_closed(statuses):
    gaps = effective(dict(statuses, **{"GAP-03": "cerrada"}), provenance=provenance("baseline_reused"))
    assert gaps["GAP-03"]["effective_status"] != "cerrada"
    assert all(RANK[gap["effective_status"]] >= RANK[gap["status"]] for gap in gaps.values())
    assert mre.figures(RUBRIC, {g: gaps[g]["effective_status"] for g in GAP_IDS})["principal"] >= \
        mre.figures(RUBRIC, dict(statuses, **{"GAP-03": "cerrada"}))["principal"]