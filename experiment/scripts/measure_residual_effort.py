"""Medidor de esfuerzo residual de MET-2 (tareas 23.1 y 23.2; R21.2 a R21.11).

    python experiment/scripts/measure_residual_effort.py

Lee `gap-coverage.json` de T3 (la salida del Skill 05) y el informe JUnit de las pruebas verificadoras que ese archivo
lista, y escribe `experiment/results/residual-effort.json`:

* `cerrada` se confirma solo si todas las pruebas verificadoras de la brecha pasaron (ninguna con fallo, error u
  omision) y el artefacto no depende de codigo reutilizado del Baseline (R21.10, D-8); si no, baja a `parcial` y el
  motivo cita la prueba. Nunca sube un estado.
* Cifra_Principal: `cerrada` 0 %, `parcial` 50 % y `sin_automatizar` 100 % de la Rubrica (`experiment/rubric.json`);
  Cotas: `parcial` al 100 % (conservadora) y al 0 % (optimista); se informan siempre las tres.
* Reduccion `(Esfuerzo_Baseline - Esfuerzo_T3) / Esfuerzo_Baseline * 100` para las tres cifras; el umbral de 60 %
  (14,7 dias-persona o menos) se evalua solo sobre la Cifra_Principal. Si solo la Cota optimista lo alcanza, el
  resultado lo declara y no lo marca cumplido.
* El Baseline recibe `sin_automatizar` en las 14 brechas (36,75 dias-persona) con la misma Rubrica.
Sin `gap-coverage.json` o sin informe JUnit el resultado es `no medido`: no se estima nada.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ElementTree
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import rule_frozen  # noqa: E402
import run_info  # noqa: E402

REPO = HERE.parents[1]
RUBRIC_PATH = "experiment/rubric.json"
RUBRIC_FILE = REPO / RUBRIC_PATH
RESULTS_DIR = REPO / "experiment" / "results"
DEFAULT_COVERAGE = REPO / "experiment" / "treatment-3" / "output" / "serverless-output" / "gap-coverage.json"
DEFAULT_JUNIT = RESULTS_DIR / "t3-verifying-tests.xml"
DEFAULT_PROVENANCE = REPO / "experiment" / "treatment-3" / "provenance.json"
STATUSES = ("cerrada", "parcial", "sin_automatizar")
RANK = {status: rank for rank, status in enumerate(STATUSES)}
#: Brechas cuyo artefacto depende de codigo reutilizado del Baseline con un contrato incompatible (R21.10): si alguno
#: de esos archivos se reutilizo tal cual, la brecha no puede quedar `cerrada`; el motivo cita la prueba que lo documenta.
BASELINE_CONTRACT_DEPENDENCIES = {
    "GAP-03": {
        "files": ("shared/auth_utils.py", "functions/auth/handler.py"),
        "test": "experiment/treatment-3/tests/test_blacklist_contract.py",
        "why": "revocar_token() del Baseline escribe jti y expira_en mientras la tabla generada exige token_jti y "
               "expires_at",
    },
}


# --- Rubrica y cifras ----------------------------------------------------------------------------
def load_rubric(path: Path = RUBRIC_FILE) -> Dict[str, Any]:
    rubric = json.loads(Path(path).read_text(encoding="utf-8"))
    if sorted(rubric["status_factor"]) != sorted(STATUSES):
        raise ValueError("la rubrica debe tener un factor para cerrada, parcial y sin_automatizar")
    if len(rubric["efforts"]) != 14 or sum(Fraction(str(v)) for v in rubric["efforts"].values()) != Fraction(
            str(rubric["baseline_total"])):
        raise ValueError("la rubrica debe tener 14 brechas y la suma debe ser baseline_total")
    return rubric


def _q(value: Any) -> Fraction:
    return Fraction(str(value))


def effort(rubric: Mapping[str, Any], statuses: Mapping[str, str], partial: Optional[float] = None) -> float:
    """Esfuerzo en dias-persona: suma de esfuerzo por factor del estado; `partial` fija el factor de `parcial`."""
    total = Fraction(0)
    for gap, days in rubric["efforts"].items():
        status = statuses[gap]
        if status not in rubric["status_factor"]:
            raise ValueError(f"estado desconocido {status!r} en {gap}")
        factor = partial if (status == "parcial" and partial is not None) else rubric["status_factor"][status]
        total += _q(days) * _q(factor)
    return float(total)


def figures(rubric: Mapping[str, Any], statuses: Mapping[str, str]) -> Dict[str, float]:
    """Cifra_Principal y las dos Cotas: `parcial` al 100 % (conservadora) y al 0 % (optimista)."""
    return {"principal": effort(rubric, statuses), "conservative": effort(rubric, statuses, partial=1.0),
            "optimistic": effort(rubric, statuses, partial=0.0)}


def reductions(rubric: Mapping[str, Any], values: Mapping[str, float]) -> Dict[str, float]:
    baseline = _q(rubric["baseline_total"])
    return {name: round(float((baseline - _q(value)) / baseline * 100), 1) for name, value in values.items()}


def threshold_met(rubric: Mapping[str, Any], principal: float) -> bool:
    """Reduccion de al menos `threshold_reduction_percent` %: con 36,75 de linea base, 14,7 dias-persona o menos."""
    baseline = _q(rubric["baseline_total"])
    return (baseline - _q(principal)) * 100 >= _q(rubric["threshold_reduction_percent"]) * baseline


def max_effort_for_threshold(rubric: Mapping[str, Any]) -> float:
    baseline = _q(rubric["baseline_total"])
    return float(baseline * (100 - _q(rubric["threshold_reduction_percent"])) / 100)


# --- Informe JUnit y confirmacion de `cerrada` ---------------------------------------------------
def parse_junit_text(text: str) -> List[Dict[str, str]]:
    cases = []
    for case in ElementTree.fromstring(text).iter("testcase"):
        tags = {child.tag for child in case}
        outcome = "error" if "error" in tags else "fail" if "failure" in tags else "skip" if "skipped" in tags else "pass"
        cases.append({"classname": case.get("classname", ""), "name": case.get("name", ""), "outcome": outcome})
    return cases


def parse_junit(path: Path) -> List[Dict[str, str]]:
    return parse_junit_text(Path(path).read_text(encoding="utf-8"))


def outcome_of(cases: List[Dict[str, str]], test_id: str) -> Dict[str, int]:
    """Resultados de las pruebas de `test_id` (`ruta/archivo.py` o `ruta/archivo.py::funcion`) en el informe."""
    path, _, function = test_id.partition("::")
    module = path.replace("\\", "/").removesuffix(".py").replace("/", ".")
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    for case in cases:
        if case["classname"] != module and not case["classname"].startswith(module + "."):
            continue
        if function and case["name"] != function and not case["name"].startswith(function + "["):
            continue
        counts["passed" if case["outcome"] == "pass" else "skipped" if case["outcome"] == "skip" else "failed"] += 1
    return counts


def _test_problem(cases: List[Dict[str, str]], test_id: str) -> Optional[str]:
    counts = outcome_of(cases, test_id)
    if sum(counts.values()) == 0:
        return f"no hay resultado de la prueba {test_id} en el informe JUnit"
    if counts["failed"]:
        return f"la prueba {test_id} fallo ({counts['failed']} con fallo o error)"
    if counts["skipped"]:
        return f"la prueba {test_id} quedo omitida ({counts['skipped']} omitidas)"
    return None


def _baseline_dependency_problem(gap_id: str, provenance: Optional[Mapping[str, Any]]) -> Optional[str]:
    dependency = BASELINE_CONTRACT_DEPENDENCIES.get(gap_id)
    if dependency is None:
        return None
    citation = f"{dependency['why']}; la prueba que lo documenta es {dependency['test']}"
    if provenance is None:
        return f"sin provenance.json no se puede descartar que dependa de codigo reutilizado del Baseline ({citation})"
    reused = [name for name in dependency["files"] for artifact in provenance.get("artifacts", [])
              if artifact.get("origin") == "baseline_reused"
              and artifact["path"].replace("\\", "/").endswith(("/" + name, name))]
    if reused:
        return f"depende de codigo reutilizado del Baseline ({', '.join(sorted(set(reused)))}): {citation}"
    return None


def confirm_gaps(coverage: Mapping[str, Any], cases: List[Dict[str, str]], provenance: Optional[Mapping[str, Any]],
                 rubric: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Estado efectivo de cada brecha: `cerrada` solo si se confirma; nunca sube un estado (R21.10, D-8)."""
    reported = {gap["id"]: gap for gap in coverage.get("gaps", [])}
    gaps = []
    for gap_id in rubric["efforts"]:
        if gap_id not in reported:
            raise ValueError(f"gap-coverage.json no trae {gap_id}")
        entry = reported[gap_id]
        status = entry["status"]
        if status not in RANK:
            raise ValueError(f"{gap_id}: estado desconocido {status!r}")
        tests = list(entry.get("verifying_tests") or [])
        reasons: List[str] = []
        if status == "cerrada":
            reasons += [problem for problem in (_test_problem(cases, test) for test in tests) if problem]
            if not tests:
                reasons.append("sin prueba verificadora: no se puede confirmar")
            dependency = _baseline_dependency_problem(gap_id, provenance)
            if dependency:
                reasons.append(dependency)
        gaps.append({"id": gap_id, "status": status, "effective_status": "parcial" if reasons else status,
                     "downgrade_reason": "; ".join(reasons) or None, "verifying_tests": tests})
    return gaps


# --- Resultado -----------------------------------------------------------------------------------
def declaration(principal_ok: bool, optimistic_ok: bool) -> str:
    if principal_ok:
        return "El umbral de MET-2 se cumple sobre la Cifra_Principal."
    if optimistic_ok:
        return ("El umbral no se declara cumplido: solo la Cota optimista alcanza la reduccion de 60 %, y el umbral se "
                "evalua sobre la Cifra_Principal.")
    return "El umbral de MET-2 no se cumple ni sobre la Cifra_Principal ni sobre la Cota optimista."


def measure(coverage: Mapping[str, Any], cases: List[Dict[str, str]], provenance: Optional[Mapping[str, Any]],
            rubric: Mapping[str, Any], run: Mapping[str, Any], rubric_block: Mapping[str, Any]) -> Dict[str, Any]:
    gaps = confirm_gaps(coverage, cases, provenance, rubric)
    t3_figures = figures(rubric, {gap["id"]: gap["effective_status"] for gap in gaps})
    baseline_states = {gap_id: "sin_automatizar" for gap_id in rubric["efforts"]}
    baseline = effort(rubric, baseline_states)
    principal_ok = threshold_met(rubric, t3_figures["principal"])
    optimistic_ok = threshold_met(rubric, t3_figures["optimistic"])
    range_ = rubric["anteproyecto_range_person_days"]
    return {
        "run": dict(run), "metric": "MET-2", "status": "medido", "rubric": dict(rubric_block),
        "threshold_reduction_percent": rubric["threshold_reduction_percent"],
        "baseline": {"effort_person_days": baseline,
                     "difference_with_proposal_range": f"{baseline:g} frente a {range_['min']} a {range_['max']}".replace(".", ","),
                     "gaps": [{"id": gap_id, "status": "sin_automatizar"} for gap_id in baseline_states]},
        "t3": {"gaps": gaps, **t3_figures, "reduction_percent": reductions(rubric, t3_figures),
               "threshold_max_person_days": max_effort_for_threshold(rubric),
               "threshold_met_on_principal": principal_ok,
               "only_optimistic_reaches_threshold": optimistic_ok and not principal_ok,
               "declaration": declaration(principal_ok, optimistic_ok)},
    }


def unmeasured_result(reason: str, run: Mapping[str, Any], rubric_block: Mapping[str, Any]) -> Dict[str, Any]:
    return {"run": dict(run), "metric": "MET-2", "status": "no medido", "reason": reason, "rubric": dict(rubric_block)}


# --- Programa ------------------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--gap-coverage", type=Path, default=DEFAULT_COVERAGE)
    parser.add_argument("--junit", type=Path, default=DEFAULT_JUNIT)
    parser.add_argument("--provenance", type=Path, default=DEFAULT_PROVENANCE)
    parser.add_argument("--output", type=Path, default=RESULTS_DIR / "residual-effort.json")
    args = parser.parse_args(argv)
    rubric = load_rubric()
    state = rule_frozen.current_file(REPO, RUBRIC_PATH)
    rubric_block = {"version": rubric["version"], "commit": state["commit"], "sha256": state["sha256"]}
    run = run_info.run_block()
    missing = [str(path) for path in (args.gap_coverage, args.junit) if not path.is_file()]
    if missing:
        result = unmeasured_result("faltan " + ", ".join(missing), run, rubric_block)
    else:
        provenance = json.loads(args.provenance.read_text(encoding="utf-8")) if args.provenance.is_file() else None
        result = measure(json.loads(args.gap_coverage.read_text(encoding="utf-8")), parse_junit(args.junit),
                         provenance, rubric, run, rubric_block)
    run_info.write_result(args.output, result)
    print(f"MET-2: {result['status']} -> {args.output}")
    if result["status"] == "medido":
        t3, baseline = result["t3"], result["baseline"]
        print(f"  Esfuerzo_Baseline: {baseline['effort_person_days']:g} dias-persona ({baseline['difference_with_proposal_range']})")
        for name, label in (("principal", "Cifra_Principal"), ("conservative", "Cota conservadora"),
                            ("optimistic", "Cota optimista")):
            print(f"  {label}: {t3[name]:g} dias-persona, reduccion {t3['reduction_percent'][name]} %")
        print(f"  {t3['declaration']}")
        for gap in t3["gaps"]:
            if gap["downgrade_reason"]:
                print(f"  {gap['id']}: cerrada -> parcial: {gap['downgrade_reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())