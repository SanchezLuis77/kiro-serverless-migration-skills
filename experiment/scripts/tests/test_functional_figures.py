"""
Las ocho cifras de MET-1, el umbral y la mejora relativa (tarea 22.2; R20.1, R20.9, R20.16, R20.17, R23.13).

Pruebas de propiedades (Hypothesis) sobre `experiment/scripts/functional_figures.py`, que es logica pura:

  Property 34 (parte pura)  la cifra es un conteo puro, consistente y determinista;
  Property 40               solo la cifra principal decide el umbral de MET-1;
  Property 42               la mejora relativa nunca divide por cero.
"""
import importlib.util
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from _test_support.generators import MET1_RUNS, case_orders, met1_figures

SCRIPT = Path(__file__).resolve().parents[1] / "functional_figures.py"
_spec = importlib.util.spec_from_file_location("functional_figures", SCRIPT)
ff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ff)

RUN = {"commit": "a" * 40, "date": "2026-12-22", "python": "3.11.9",
       "tools": {"cfn-lint": "1.64.0", "sam": None, "aws": None, "docker": {"client": "27.3.1", "engine": None}},
       "postgres_image": "postgres:15.4"}

NO_DEADLINE = settings(deadline=None, max_examples=100)


def result_file(runs):
    return {"runs": [{"environment": e, "variant": v, **runs[(e, v)]} for (e, v) in MET1_RUNS]}


def files(figures):
    return result_file(figures["t3"]), result_file(figures["baseline"])


def measured(functional):
    return {"status": "medido", "functional": functional}


def uniform(t3=0, baseline=0):
    return {"t3": {key: measured(t3) for key in MET1_RUNS}, "baseline": {key: measured(baseline) for key in MET1_RUNS}}


def static(ok1=True, ok2=True, ok3=True):
    return {"input_validation": {"ok": ok1, "line": 71}, "db_access": {"ok": ok2, "line": 78},
            "http_response": {"ok": ok3, "line": 80}}


# --- Las ocho filas, su orden y sus roles (R20.16, R20.17) ----------------------------------------------------------

@NO_DEADLINE
@given(met1_figures(allow_unmeasured=True))
def test_there_are_always_eight_rows_in_fixed_order_with_one_principal_one_comparable_and_six_controls(figures):
    rows = ff.build_figures(*files(figures))
    assert [r["n"] for r in rows] == list(range(1, 9))
    assert [(r["treatment"], r["environment"], r["variant"], r["role"]) for r in rows] == \
        [(t, e, v, role) for (_, t, e, v, role) in ff.FIGURE_ORDER]
    roles = [r["role"] for r in rows]
    assert roles.count("principal") == 1 and roles.count("comparable") == 1 and roles.count("control") == 6
    assert (rows[0]["treatment"], rows[0]["environment"], rows[0]["variant"]) == ("t3", "entregado", "with_declared_corrections")
    assert (rows[1]["treatment"], rows[1]["environment"], rows[1]["variant"]) == ("baseline", "entregado", "with_declared_corrections")


def test_coverage_is_reported_as_n_of_29_with_its_percentage():
    assert ff.format_coverage(27) == "27 de 29 (93,1 %)"
    assert ff.format_coverage(0) == "0 de 29 (0,0 %)"
    assert ff.format_coverage(29) == "29 de 29 (100,0 %)"
    assert ff.format_coverage(25) == "25 de 29 (86,2 %)"


def test_each_treatment_file_must_have_exactly_four_runs_one_per_environment_and_variant():
    good = result_file(uniform(5)["t3"])
    with pytest.raises(ValueError, match="cuatro"):
        ff.build_figures({"runs": good["runs"][:3]}, good)
    repeated = {"runs": good["runs"][:3] + [dict(good["runs"][0])]}
    with pytest.raises(ValueError, match="repetida|falta"):
        ff.build_figures(repeated, good)


# --- Property 34 (parte pura): un conteo puro, consistente y determinista -------------------------------------------

@NO_DEADLINE
@given(st.booleans(), st.booleans(), st.booleans(), st.booleans())
def test_only_endpoints_with_the_three_static_checks_reach_the_dynamic_one(s1, s2, s3, dynamic_ok):
    calls = []

    def dynamic():
        calls.append(1)
        return {"ok": dynamic_ok}

    result = ff.evaluate_endpoint(static(s1, s2, s3), dynamic)
    all_static = s1 and s2 and s3
    assert bool(calls) == all_static
    assert result["functional"] == (all_static and dynamic_ok)
    assert (result["failure"] is None) == result["functional"]
    if not all_static:
        assert result["dynamic"] is None and result["failure"]["kind"] == "static_check_failed"


def test_an_endpoint_that_fails_for_a_model_schema_difference_is_not_functional():
    failure = {"kind": "postgres_error", "message": 'column "x" does not exist', "schema_diff": ["clientes.x"]}
    result = ff.evaluate_endpoint(static(), lambda: {"ok": False, "failure": failure})
    assert result["functional"] is False and result["failure"] == failure


@NO_DEADLINE
@given(st.lists(st.tuples(st.booleans(), st.booleans(), st.booleans(), st.booleans()), min_size=0, max_size=29),
       st.data())
def test_the_count_is_pure_and_does_not_depend_on_the_order_of_the_endpoints(flags, data):
    endpoints = [ff.evaluate_endpoint(static(a, b, c), lambda d=d: {"ok": d}) for (a, b, c, d) in flags]
    expected = sum(1 for (a, b, c, d) in flags if a and b and c and d)
    assert ff.count_functional(endpoints) == expected
    ids = [str(i) for i in range(len(endpoints))]
    order = data.draw(case_orders(ids))
    shuffled = [endpoints[int(i)] for i in order]
    assert ff.count_functional(shuffled) == expected
    assert ff.count_functional(endpoints) == ff.count_functional(endpoints)


def test_the_count_recomputes_and_does_not_trust_a_stored_functional_flag():
    forged = {"static": static(True, False, True), "dynamic": {"ok": True}, "functional": True}
    assert ff.count_functional([forged]) == 0


# --- Property 40: solo la cifra principal decide el umbral ----------------------------------------------------------

@NO_DEADLINE
@given(met1_figures(allow_unmeasured=False), met1_figures(allow_unmeasured=False))
def test_the_threshold_depends_only_on_the_principal_figure(first, second):
    other = {"t3": dict(second["t3"]), "baseline": dict(second["baseline"])}
    other["t3"][("entregado", "with_declared_corrections")] = first["t3"][("entregado", "with_declared_corrections")]
    one = ff.summarize(*files(first), RUN)
    two = ff.summarize(*files(other), RUN)
    principal = first["t3"][("entregado", "with_declared_corrections")]["functional"]
    assert one["threshold_met_on_principal"] == (principal >= 25)
    assert two["threshold_met_on_principal"] == one["threshold_met_on_principal"]


@pytest.mark.parametrize("count,expected", [(24, False), (25, True), (29, True), (0, False)])
def test_the_principal_threshold_is_at_least_25_of_29(count, expected):
    figures = uniform(t3=30 - 30, baseline=29)
    figures["t3"][("entregado", "with_declared_corrections")] = measured(count)
    assert ff.summarize(*files(figures), RUN)["threshold_met_on_principal"] is expected
    assert ff.THRESHOLD_MIN_ENDPOINTS == 25 and 100 * 25 / 29 >= 85 > 100 * 24 / 29


# --- Property 42: la mejora relativa nunca divide por cero ---------------------------------------------------------

@NO_DEADLINE
@given(st.integers(min_value=0, max_value=29), st.integers(min_value=0, max_value=29))
def test_the_relative_improvement_never_divides_by_zero(principal, comparable):
    result = ff.improvement(principal, comparable)
    assert result["absolute_endpoints"] == principal - comparable
    assert result["absolute_percentage_points"] == round(100 * (principal - comparable) / 29, 1)
    if comparable > 0:
        assert result["relative_percent"] == round((principal - comparable) / comparable * 100, 1)
        assert result["relative_undefined_reason"] is None
    else:
        assert result["relative_percent"] is None and result["relative_undefined_reason"] == "cifra comparable 0"


def test_the_example_of_the_design_document():
    assert ff.improvement(27, 4) == {"absolute_endpoints": 23, "absolute_percentage_points": 79.3,
                                     "relative_percent": 575.0, "relative_undefined_reason": None}


# --- Resumen: baseline_common_ge_t3 y ejecuciones sin medir (R20.9) ------------------------------------------------

@NO_DEADLINE
@given(met1_figures(allow_unmeasured=False))
def test_the_common_environment_comparison_uses_figures_4_and_3(figures):
    summary = ff.summarize(*files(figures), RUN)
    by_n = {row["n"]: row["functional"] for row in summary["figures"]}
    assert summary["baseline_common_ge_t3"] == (by_n[4] >= by_n[3])
    assert summary["status"] == "medido" and len(summary["figures"]) == 8


@NO_DEADLINE
@given(met1_figures(allow_unmeasured=True))
def test_with_any_unmeasured_run_the_summary_is_unmeasured_and_computes_nothing_else(figures):
    summary = ff.summarize(*files(figures), RUN)
    unmeasured = [row["n"] for row in summary["figures"] if row.get("status") == "no medido"]
    if unmeasured:
        assert summary["status"] == "no medido" and summary["reason"]
        for key in ("threshold_met_on_principal", "improvement", "baseline_common_ge_t3"):
            assert key not in summary
        assert all("functional" in row for row in summary["figures"] if row["n"] not in unmeasured)
        assert all("functional" not in row and "percent" not in row for row in summary["figures"] if row["n"] in unmeasured)
    else:
        assert summary["status"] == "medido" and "improvement" in summary


@NO_DEADLINE
@given(met1_figures(allow_unmeasured=True))
def test_two_runs_over_the_same_input_give_the_same_summary(figures):
    assert ff.summarize(*files(figures), RUN) == ff.summarize(*files(figures), RUN)