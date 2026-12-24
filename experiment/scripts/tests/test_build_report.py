"""
Pruebas del generador del informe comparativo (tarea 24.1; R19.6, R20.7, R20.9, R21.6, R22.17, R22.20, R22.21, R23.1 a R23.15).
Todo con resultados sinteticos: el informe nunca declara mas de lo que midio.
  - Property 33: "cumple el umbral" solo con la metrica `medido` y el valor sobre el umbral; `no medido` lista que falta;
  - Property 41: una sola tabla con las ocho cifras de MET-1 en orden fijo, que mide cada Entorno y la declaracion sobre el
    Baseline en el Entorno_Comun;
  - Property 42 (informe): la mejora relativa nunca divide por cero, en MET-1 y en MET-3;
  - tabla Baseline frente a T3 con etiquetas, procedencia, limitaciones, cifras de Claude, metricas complementarias,
    versiones y commit.
"""
import json
import re
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

import build_report as br
import functional_figures as figures
import measure_residual_effort as mre
from _test_support.generators import GAP_IDS, gap_status_vectors

REPO = Path(__file__).resolve().parents[3]
RUN = {"commit": "a" * 40, "date": "2026-12-28", "python": "3.11.9", "postgres_image": "postgres:15.4",
       "tools": {"cfn-lint": "1.64.0", "sam": "1.175.0", "aws": "2.43.7",
                 "docker": {"client": "29.1.3", "engine": "29.1.3"}}}
RUNS = [(e, v) for e in ("entregado", "comun") for v in ("with_declared_corrections", "as_delivered")]
SESSION = "# Registro\n\n## Versión de Kiro\n\n1.7.61\n\n## Fecha\n\n2026-12-23\n"
RUBRIC = mre.load_rubric()
BLOCK = {"version": "1.0.0", "commit": "b" * 40, "sha256": "c" * 64}


def met1_file(treatment, counts, status="medido", reason=None, labels=None):
    """Archivo `functional-coverage-<tratamiento>.json` con `counts[(entorno, variante)]` endpoints funcionales."""
    runs = []
    for environment, variant in RUNS:
        count = counts.get((environment, variant)) if counts else None
        if count is None:
            runs.append({"environment": environment, "variant": variant, "status": "no medido",
                         "reason": reason or "motor de Docker sin iniciar"})
            continue
        endpoints = [{"id": f"m.e{n}", "static": {c: {"ok": True} for c in figures.STATIC_CHECKS},
                      "dynamic": {"ok": n < count}, "functional": n < count,
                      "provenance": (labels or ["baseline_reused"] * 29)[n]} for n in range(29)]
        runs.append({"environment": environment, "variant": variant, "status": "medido", "functional": count,
                     "percent": figures.percent(count), "endpoints": endpoints})
    return {"run": RUN, "metric": "MET-1", "treatment": treatment, "status": status, "runs": runs}


def all_counts(value):
    return {key: value for key in RUNS}


def met1(t3=27, baseline=4, t3_common=None, baseline_common=None):
    t3_counts = {("entregado", "with_declared_corrections"): t3, ("entregado", "as_delivered"): t3,
                 ("comun", "with_declared_corrections"): t3 if t3_common is None else t3_common,
                 ("comun", "as_delivered"): t3 if t3_common is None else t3_common}
    base_counts = {("entregado", "with_declared_corrections"): baseline, ("entregado", "as_delivered"): 0,
                   ("comun", "with_declared_corrections"): baseline if baseline_common is None else baseline_common,
                   ("comun", "as_delivered"): 0}
    return met1_file("t3", t3_counts), met1_file("baseline", base_counts)


def met2(states=None):
    default = states is None
    states = states or {gap: "cerrada" if gap in ("GAP-05", "GAP-09", "GAP-10", "GAP-11", "GAP-13") else "parcial"
                        for gap in GAP_IDS}
    if default:
        states["GAP-14"] = "sin_automatizar"
    coverage = {"gaps": [{"id": gap, "status": states[gap], "verifying_tests": ["t.py"]} for gap in GAP_IDS]}
    cases = [{"classname": "t", "name": "test_a", "outcome": "pass"}]
    return mre.measure(coverage, cases, {"artifacts": []}, RUBRIC, RUN, BLOCK)


def rate(deployed, total=10):
    return {"deployed": deployed, "total": total, "percent": round(100 * deployed / total, 1)}


def met3(t3=9, baseline=None, status="medido"):
    block = baseline or {"status": "medido", "rate": rate(0), "stack_name_prefix": "kiro-migration-baseline",
                         "attempt": {"procedure": "serverless package y sam deploy", "time_box_hours": 4}}
    return {"run": RUN, "metric": "MET-3", "status": status, "rate": rate(t3),
            "rate_excluding_container_image_templates": rate(t3, 9),
            "rate_excluding_external_causes": rate(t3, 9), "external_failures": [],
            "threshold_percent": 80, "threshold_applies_to": "t3", "baseline": block}


def results(**overrides):
    t3, base = met1()
    values = {"met1_t3": t3, "met1_baseline": base, "met2": met2(), "met3": met3(), "session_record": SESSION,
              "provenance": {"commit": "a" * 40, "artifacts": [
                  {"path": "output/persistence/template-rds.yaml", "origin": "skill_script", "skill": "skill-02"},
                  {"path": "functions/auth/handler.py", "origin": "baseline_reused"},
                  {"path": "shared/db.py", "origin": "edited", "diff_sha256": "d" * 64, "diff_lines": 3},
                  {"path": "notas.md", "origin": "kiro_session"}]}, "complementary": None}
    values.update(overrides)
    return values


def report(**overrides):
    return br.build_report(results(**overrides))


def not_measured(metric):
    return {"run": RUN, "metric": metric, "status": "no medido", "reason": "sin datos"}


# --- Etiquetas y tabla Baseline frente a T3 (R23.1) ---------------------------------------------
def test_the_comparison_table_has_the_three_metrics_each_value_labelled():
    text = report()
    section = text.split("## Baseline frente a T3")[1].split("\n## ")[0]
    for metric in ("MET-1", "MET-2", "MET-3"):
        assert metric in section
    assert section.count("medido") >= 3 and "estimado" not in section
    assert "mejora relativa" in section.lower() and "umbral" in section.lower()


def test_a_metric_without_results_is_not_measured_with_its_reason():
    text = br.build_report(results(met1_t3=None, met1_baseline=None, met2=None, met3=None))
    assert text.count("no medido") >= 3
    assert "pendiente" in text and "tarea" not in text.split("## MET-3")[1].split("\n## ")[0].lower()


# --- Property 33 -------------------------------------------------------------------------------
def test_a_met_1_that_meets_the_threshold_is_declared_with_the_principal_figure():
    text = report(met1_t3=met1(t3=25)[0], met1_baseline=met1(t3=25)[1])
    assert "MET-1 cumple el umbral" in text and "25 de 29" in text
    t3, base = met1(t3=24)
    below = report(met1_t3=t3, met1_baseline=base)
    assert "MET-1 no cumple el umbral" in below and "MET-1 cumple el umbral" not in below


def test_a_not_measured_met_1_lists_what_is_missing_and_does_not_declare_the_threshold():
    text = report(met1_t3=met1_file("t3", None), met1_baseline=met1_file("baseline", None))
    section = text.split("## MET-1")[1].split("\n## ")[0]
    assert "MET-1 no medido" in section and "cumple el umbral" not in section
    assert "iniciar Docker Desktop" in section and "docker ps" in section and "postgres:15.4" in section
    assert "threshold" not in section.lower()


def test_met_2_is_presented_with_the_principal_figure_and_both_bounds():
    section = report().split("## MET-2")[1].split("\n## ")[0]
    for text in ("Cifra_Principal", "Cota conservadora", "Cota optimista", "12,125", "21,25", "3 días-persona", "67,0 %",
                 "42,2 %", "91,8 %", "36,75 frente a 37 a 40", "MET-2 cumple el umbral"):
        assert text in section, text


def test_when_only_the_optimistic_bound_reaches_met_2_it_is_declared_and_not_met():
    states = {gap: "parcial" for gap in GAP_IDS}
    section = report(met2=met2(states)).split("## MET-2")[1].split("\n## ")[0]
    assert "solo la Cota optimista" in section and "MET-2 cumple el umbral" not in section
    assert "MET-2 no cumple el umbral" in section


def test_a_not_measured_met_3_lists_authorization_and_sam_cli():
    section = report(met3=not_measured("MET-3")).split("## MET-3")[1].split("\n## ")[0]
    assert "MET-3 no medido" in section and "cumple el umbral" not in section
    assert "autorización" in section and "SAM CLI" in section


def test_met_3_is_shown_with_and_without_the_container_image_exclusion_and_the_external_sensitivity():
    section = report().split("## MET-3")[1].split("\n## ")[0]
    assert "MET-3 cumple el umbral de más de 80 %" in section
    for text in ("plantillas que exigen imagen", "fallas externas", "9 de 10", "9 de 9"):
        assert text in section, text
    low = report(met3=met3(t3=8)).split("## MET-3")[1].split("\n## ")[0]
    assert "MET-3 no cumple el umbral" in low and "MET-3 cumple el umbral" not in low


# --- Notas de la medición de MET-3 (tarea 27.4) ---------------------------------------------------
NOTES = ("### Notas de la medición\n\nEstas notas describen la corrida. No cambian la cifra publicada.\n\n"
         "**Corrida.** Una sola pasada del Medidor el 2026-12-24.\n\n| Stack | Estado final |\n|---|---|\n"
         "| `kiro-migration-api` | `ROLLBACK_FAILED` |\n\n**Causas.**\n- `kiro-migration-api`: `ProxyMethod` falló.\n"
         "- No hubo fallas externas.\n\nRango: de 26,0 % a 27,2 %.")


def met3_lines(notes=None):
    return br.met3_section(met3(), notes)


def test_the_met_3_notes_are_appended_verbatim_inside_the_met_3_section_after_the_baseline_block():
    text = report(met3_notes=NOTES + "\n")
    section = text.split("## MET-3")[1].split("\n## ")[0]
    assert NOTES in section
    assert section.index("### Baseline de MET-3") < section.index("El umbral de 80 % se evalúa solo sobre la tasa de T3.") \
        < section.index(NOTES)
    assert section.endswith(NOTES + "\n")
    assert NOTES + "\n\n## Procedencia de los artefactos de T3" in text and "\r" not in text


def test_without_notes_the_met_3_section_is_the_same_as_before():
    plain = met3_lines()
    assert plain == met3_lines(None) == met3_lines("") == met3_lines("\n \n")
    assert plain[-2:] == ["El umbral de 80 % se evalúa solo sobre la tasa de T3.", ""]
    assert report() == report(met3_notes=None) and "Notas de la medición" not in report()
    assert met3_lines(NOTES)[:len(plain)] == plain
    assert met3_lines(NOTES)[len(plain):] == NOTES.split("\n") + [""]


@pytest.mark.parametrize("block", [not_measured("MET-3"), None])
def test_the_met_3_notes_are_not_included_when_met_3_is_not_measured(block):
    text = report(met3=block, met3_notes=NOTES)
    assert NOTES not in text and "Notas de la medición" not in text
    assert report(met3=block, met3_notes=NOTES) == report(met3=block)


def test_load_results_reads_the_met_3_notes_from_the_given_results_dir_or_returns_none(tmp_path):
    (tmp_path / "deployability-notas.md").write_bytes(NOTES.encode("utf-8"))
    assert br.load_results(tmp_path, tmp_path / "t3")["met3_notes"] == NOTES
    empty = tmp_path / "vacio"
    empty.mkdir()
    assert br.load_results(empty, tmp_path / "t3")["met3_notes"] is None


PROPERTY = settings(max_examples=40, deadline=None, suppress_health_check=list(HealthCheck))


@PROPERTY
@given(t3=st.one_of(st.none(), st.integers(0, 29)), vector=st.one_of(st.none(), gap_status_vectors()),
       deployed=st.one_of(st.none(), st.integers(0, 10)))
def test_property_33_the_report_never_declares_more_than_it_measured(t3, vector, deployed):
    one, base = (met1(t3=t3) if t3 is not None else (met1_file("t3", None), met1_file("baseline", None)))
    two = met2(vector) if vector is not None else not_measured("MET-2")
    three = met3(t3=deployed) if deployed is not None else not_measured("MET-3")
    text = br.build_report(results(met1_t3=one, met1_baseline=base, met2=two, met3=three))
    assert ("MET-1 cumple el umbral" in text) == (t3 is not None and t3 >= 25)
    if vector is not None:
        expected = mre.threshold_met(RUBRIC, mre.figures(RUBRIC, {g["id"]: g["effective_status"]
                                                                  for g in two["t3"]["gaps"]})["principal"])
    else:
        expected = False
    assert ("MET-2 cumple el umbral" in text) == expected
    assert ("MET-3 cumple el umbral" in text) == (deployed is not None and deployed * 10 > 80)


# --- Property 41 -------------------------------------------------------------------------------
def test_property_41_one_table_with_the_eight_figures_in_fixed_order_and_the_least_favorable_one():
    t3, base = met1(t3=27, baseline=0)
    text = report(met1_t3=t3, met1_baseline=base)
    section = text.split("## MET-1")[1].split("\n## ")[0]
    rows = [line for line in section.splitlines() if line.startswith("| ") and line.split("|")[1].strip().isdigit()]
    assert [row.split("|")[1].strip() for row in rows] == [str(n) for n in range(1, 9)]
    assert [row.split("|")[-2].strip() for row in rows] == ["principal", "comparable"] + ["control"] * 6
    assert "0 de 29 (0,0 %)" in section and "27 de 29 (93,1 %)" in section
    assert sum(1 for line in section.splitlines() if line.startswith("| # ")) == 1


def test_property_41_the_environments_are_explained_and_the_baseline_common_figure_is_declared():
    section = report().split("## MET-1")[1].split("\n## ")[0]
    assert "Entorno_Entregado mide" in section and "Entorno_Común mide" in section
    assert "puede igualar" in section
    assert "infraestructura de base de datos" not in section.split("puede igualar")[1].split("\n")[0]
    t3, base = met1(t3=27, baseline=10, t3_common=27, baseline_common=27)
    attributed = report(met1_t3=t3, met1_baseline=base).split("## MET-1")[1].split("\n## ")[0]
    assert "la infraestructura de base de datos" in attributed and "no al código de los handlers" in attributed
    t3, base = met1(t3=27, baseline=10, t3_common=27, baseline_common=20)
    assert "no al código de los handlers" not in report(met1_t3=t3, met1_baseline=base)


def test_the_62_percent_is_reported_as_a_layer_weighted_average():
    text = report()
    assert "62 %" in text and "promedio ponderado por capas" in text and "GAP_ANALYSIS.md" in text


def test_the_functional_endpoints_of_t3_are_labelled_by_origin():
    labels = ["skill"] * 10 + ["kiro_session"] * 5 + ["baseline_reused"] * 14
    t3 = met1_file("t3", {key: 27 for key in RUNS}, labels=labels)
    section = report(met1_t3=t3).split("## MET-1")[1].split("\n## ")[0]
    assert "skill: 10" in section and "kiro_session: 5" in section and "baseline_reused: 12" in section


# --- Property 42 (informe) -----------------------------------------------------------------------
def test_property_42_met_1_improvement_with_a_zero_comparable_figure_is_not_defined():
    t3, base = met1(t3=27, baseline=0)
    text = report(met1_t3=t3, met1_baseline=base).split("## MET-1")[1].split("\n## ")[0]
    assert "mejora relativa no definida (cifra comparable 0)" in text
    assert "+27 endpoints" in text and "93,1 puntos porcentuales" in text
    assert not any(bad in text.lower() for bad in ("infinito", "inf ", "nan", "∞"))
    t3, base = met1(t3=27, baseline=4)
    assert "mejora relativa de 575,0 %" in report(met1_t3=t3, met1_baseline=base)


def test_property_42_met_3_improvement_with_a_zero_baseline_rate_is_not_defined():
    text = report(met3=met3(t3=9, baseline={"status": "medido", "rate": rate(0), "attempt": {"procedure": "p"}}))
    section = text.split("## MET-3")[1].split("\n## ")[0]
    assert "mejora relativa no definida (tasa comparable 0)" in section and "90,0 puntos porcentuales" in section
    assert "serverless.yml" in section and "Plantilla_SAM" in section
    better = report(met3=met3(t3=9, baseline={"status": "medido", "rate": rate(3), "attempt": {"procedure": "p"}}))
    assert "mejora relativa de 200,0 %" in better


def test_met_3_baseline_not_applicable_shows_the_reason_and_the_evidence_and_never_zero_percent():
    block = {"status": "no aplicable", "reason": "serverless package termina con error 1",
             "attempt": {"procedure": "serverless package", "time_box_hours": 4, "evidence": [
                 {"command": "serverless package", "exit_code": 1, "output_excerpt": "Cannot resolve ssm",
                  "date": "2026-12-30"}]}}
    section = report(met3=met3(t3=9, baseline=block)).split("## MET-3")[1].split("\n## ")[0]
    for text in ("no aplicable", "serverless package termina con error 1", "Cannot resolve ssm", "2026-12-30",
                 "serverless package"):
        assert text in section, text
    baseline_part = section.split("### Baseline de MET-3")[1]
    assert "mejora relativa no se calcula" in baseline_part and not re.search(r"(?<![\d,])0,0 %", baseline_part)
    assert "MET-3 cumple el umbral" in section


# --- Contenido fijo ------------------------------------------------------------------------------
def test_the_provenance_table_lists_each_origin_and_the_edited_files_with_their_diff():
    section = report().split("## Procedencia")[1].split("\n## ")[0]
    for text in ("skill_script", "baseline_reused", "edited", "kiro_session", "shared/db.py", "d" * 64):
        assert text in section, text


def test_the_limitations_are_listed():
    section = report().split("## Limitaciones")[1].split("\n## ")[0]
    for text in ("una ejecución por tratamiento", "un investigador", "Baseline no re-ejecutado",
                 "handlers de T3 reutilizados del Baseline", "servicios de AWS simulados"):
        assert text in section, text


def test_claude_figures_are_quoted_as_the_anteproyecto_declares_them_with_their_provenance():
    section = report().split("## Cifras de Claude")[1].split("\n## ")[0]
    for text in ("18 %", "4 de 29", "78 gaps", "13,8 %", "aproximadamente 15-20 %", "fuera del repositorio",
                 "Claude Sonnet 4.6", "declarado por el investigador"):
        assert text in section, text
    design = (REPO / "experiment" / "EXPERIMENT_DESIGN.md").read_text(encoding="utf-8")
    for fact in br.CLAUDE_FACTS:
        assert fact in design, fact


def test_complementary_metrics_are_never_a_criterion():
    text = report(complementary={"duration_minutes": 42, "manual_interventions": 3, "anti_patterns_detected": 7,
                                 "documentation_pages": 40})
    section = text.split("## Métricas complementarias")[1].split("\n## ")[0]
    assert "no son criterio de cumplimiento" in section
    for value in ("42", "3", "7", "40"):
        assert value in section
    assert "no medido" in report().split("## Métricas complementarias")[1].split("\n## ")[0]


def test_versions_commit_and_kiro_version_are_reported():
    section = report().split("## Versiones")[1].split("\n## ")[0]
    for text in ("3.11.9", "1.64.0", "1.175.0", "2.43.7", "29.1.3", "postgres:15.4", "a" * 40, "Kiro IDE: 1.7.61"):
        assert text in section, text
    assert "Kiro IDE: no registrada" in report(session_record=None).split("## Versiones")[1]


def test_the_report_has_no_estimated_values_and_ends_with_a_newline():
    text = report()
    assert "(estimado)" not in text and text.endswith("\n") and "\r" not in text


def test_the_program_writes_the_report_from_the_results_folder_and_labels_missing_files(tmp_path):
    t3, base = met1()
    (tmp_path / "functional-coverage-t3.json").write_text(json.dumps(t3), encoding="utf-8")
    (tmp_path / "functional-coverage-baseline.json").write_text(json.dumps(base), encoding="utf-8")
    output = tmp_path / "EVALUATION_REPORT.md"
    assert br.main(["--results-dir", str(tmp_path), "--treatment-dir", str(tmp_path / "t3"), "--output", str(output)]) == 0
    text = output.read_text(encoding="utf-8")
    assert "MET-1 cumple el umbral" in text
    assert "MET-2 no medido" in text and "MET-3 no medido" in text and "residual-effort.json" in text


# --- Etiqueta `Estado`, versiones por medicion y evidencia del Baseline (tarea 28.1) -----------------------------------------
def test_every_detail_table_labels_each_value_with_its_state_in_an_estado_column():
    text = report()
    met1_rows = [line for line in text.split("## MET-1")[1].split("\n## ")[0].splitlines() if line.startswith("| ") and "`" in line]
    assert "| Estado |" in text and met1_rows and all("`medido`" in row for row in met1_rows)
    assert all("`medido`" in line for line in text.split("## MET-2")[1].split("\n## ")[0].splitlines()
               if line.startswith("| Cifra_Principal") or line.startswith("| Cota"))
    assert all("`medido`" in line for line in text.split("## MET-3")[1].split("\n## ")[0].splitlines()
               if line.startswith("| Tasa de T3") or line.startswith("| Sin las") or line.startswith("| Sensibilidad"))
    t3, base = met1_file("t3", None), met1_file("baseline", None)
    unmeasured = report(met1_t3=t3, met1_baseline=base).split("## MET-1")[1].split("\n## ")[0]
    assert "`no medido`" in unmeasured and "`medido`" not in "".join(l for l in unmeasured.splitlines() if l.startswith("| 1 "))


def test_the_versions_are_listed_per_measurement_and_only_identical_records_share_a_group():
    same = report().split("## Versiones")[1]
    assert same.count("### Medición de") == 1 and "MET-1 (T3), MET-1 (Baseline), MET-2 y MET-3" in same
    later = dict(RUN, commit="b" * 40, date="2026-12-24")
    text = report(met3=dict(met3(), run=later)).split("## Versiones")[1]
    first, second = text.split("### Medición de MET-3")
    assert "### Medición de MET-1 (T3), MET-1 (Baseline) y MET-2" in first and "a" * 40 in first and "b" * 40 not in first
    assert "b" * 40 in second.split("### Sesión de T3")[0] and "a" * 40 not in second.split("### Sesión de T3")[0]
    assert "### Sesión de T3" in text and "Kiro IDE: 1.7.61" in text


def test_a_tool_the_result_did_not_record_is_declared_not_recorded_and_points_to_the_notes_only_when_they_are_included():
    run = dict(RUN, tools={**RUN["tools"], "sam": None})
    block = dict(met3(), run=run)
    without = report(met3=block).split("## Versiones")[1]
    assert "SAM CLI: no registrada en el resultado" in without and "no disponible" not in without
    assert "Notas de la medición" not in without
    with_notes = report(met3=block, met3_notes=NOTES).split("## Versiones")[1]
    assert "SAM CLI: no registrada en el resultado" in with_notes and "constan en «Notas de la medición» de MET-3" in with_notes
    complete = report(met3_notes=NOTES).split("## Versiones")[1]
    assert "constan en" not in complete


def test_the_not_applicable_baseline_shows_its_reason_and_each_evidence_output_in_a_code_block_never_as_zero():
    evidence = [{"command": "serverless --version", "exit_code": 0, "output_excerpt": "Framework Core: 3.40.0", "date": "2026-12-23"},
                {"command": "serverless package", "exit_code": 1, "output_excerpt": "Error:\nplugin not found\n```", "date": "2026-12-23"}]
    block = {"status": "no aplicable", "reason": "El empaquetado fallo.", "attempt": {"procedure": "p", "evidence": evidence}}
    section = report(met3=met3(baseline=block)).split("### Baseline de MET-3")[1].split("\n## ")[0]
    assert "Motivo exacto: El empaquetado fallo." in section and "fallo.." not in section
    assert "`no aplicable` (no es un 0 %)" in section and "Tasa del Baseline (`medido`)" not in section
    assert len(re.findall(r"^ *`{3,}text$", section, re.MULTILINE)) == 2
    assert "  Framework Core: 3.40.0" in section and "  plugin not found" in section and "  ````" in section


def test_a_baseline_evidence_without_output_says_so_instead_of_leaving_an_empty_block():
    evidence = [{"command": "serverless package", "exit_code": 1, "output_excerpt": "", "date": "2026-12-23"}]
    block = {"status": "no aplicable", "reason": "Sin salida", "attempt": {"procedure": "p", "evidence": evidence}}
    section = report(met3=met3(baseline=block)).split("### Baseline de MET-3")[1].split("\n## ")[0]
    assert "Motivo exacto: Sin salida." in section and "Salida vacía." in section and "```" not in section


def test_helpers_close_sentences_once_and_fence_code_longer_than_any_run_of_backticks():
    assert [br.sentence(t) for t in ("a", "a.", "a?  ", "a!")] == ["a.", "a.", "a?", "a!"]
    assert br.fenced("x\r\ny") == ["```text", "x", "y", "```"]
    assert br.fenced("a ``` b", "  ") == ["  ````text", "  a ``` b", "  ````"]
    assert br.kiro_version("## Versión de Kiro\n\n- Kiro IDE: 1.7.61\n") == "1.7.61"
    assert br.kiro_version("## Versión de Kiro\n\nPENDIENTE\n") == "no registrada" and br.kiro_version(None) == "no registrada"


# --- Segunda medicion de MET-3 (tarea posterior a 28.1) -------------------------------------------------------------------
SECOND_NOTES = "#### Notas de la segunda medici\u00f3n\n\nEsta corrida sigui\u00f3 la gu\u00eda.\n\n| Stack | Estado |\n|---|---|\n| `kiro-migration-api` | `CREATE_COMPLETE` |"


def second_met3(deployed=10, total=10, **overrides):
    block = dict(met3(), run=dict(RUN, commit="c" * 40, date="2026-12-24"), rate=rate(deployed, total))
    block.update(overrides)
    return block


def test_with_a_second_measurement_both_are_reported_and_none_is_dropped():
    text = report(met3=met3(t3=2), met3_second=second_met3(10), met3_notes=NOTES, met3_second_notes=SECOND_NOTES)
    section = text.split("## MET-3")[1].split("\n## ")[0]
    assert "Hay dos mediciones de MET-3" in section and "el informe no elige entre ellas" in section
    assert section.index("### Primera medición") < section.index("### Baseline de MET-3") < section.index(NOTES) \
        < section.index("### Segunda medición") < section.index(SECOND_NOTES)
    assert "MET-3 no cumple el umbral de más de 80 % (tasa de T3: 2 de 10" in section
    assert "MET-3 cumple el umbral de más de 80 % en la segunda medición (tasa de T3: 10 de 10" in section
    assert section.rstrip().endswith(SECOND_NOTES) and "\r" not in text


def test_the_comparison_table_shows_both_t3_figures_labelled_by_measurement():
    text = report(met3=met3(t3=2), met3_second=second_met3(10))
    row = next(line for line in text.splitlines() if line.startswith("| MET-3 desplegabilidad"))
    assert "2 de 10" in row and "(medición 1)" in row and "10 de 10" in row and "(medición 2)" in row
    assert "(medición" not in next(line for line in report().splitlines() if line.startswith("| MET-3 desplegabilidad"))


def test_without_a_second_measurement_the_report_is_the_same_as_before():
    assert report(met3_second=None) == report() == report(met3_second=None, met3_second_notes=SECOND_NOTES)
    assert "Segunda medición" not in report() and "Primera medición" not in report()


def test_a_second_measurement_that_was_not_measured_declares_it_and_no_threshold():
    text = report(met3_second=not_measured("MET-3"))
    section = text.split("### Segunda medición")[1].split("\n## ")[0]
    assert "Segunda medición no medido: sin datos" in section and "en la segunda medición" not in section
    assert "cumple el umbral" not in section


def test_the_versions_list_the_second_measurement_with_its_own_commit():
    text = report(met3_second=second_met3(10)).split("## Versiones")[1]
    assert "### Medición de MET-3 (segunda medición)" in text and "c" * 40 in text.split("### Medición de MET-3 (segunda medición)")[1]


def test_load_results_reads_the_second_measurement_and_its_notes_or_returns_none(tmp_path):
    (tmp_path / "deployability-pasada-2.json").write_text(json.dumps(second_met3(10)), encoding="utf-8")
    (tmp_path / "deployability-pasada-2-notas.md").write_bytes(SECOND_NOTES.encode("utf-8"))
    loaded = br.load_results(tmp_path, tmp_path / "t3")
    assert loaded["met3_second"]["rate"]["deployed"] == 10 and loaded["met3_second_notes"] == SECOND_NOTES
    empty = tmp_path / "vacio"
    empty.mkdir()
    again = br.load_results(empty, tmp_path / "t3")
    assert again["met3_second"] is None and again["met3_second_notes"] is None