"""
Las ocho cifras de MET-1, el umbral y la mejora relativa (tarea 22.2; R20.1, R20.9, R20.16, R20.17, R23.13).

Logica pura sobre los dos archivos de resultados por tratamiento (`functional-coverage-baseline.json` y
`functional-coverage-t3.json`, cada uno con cuatro `runs`); no hace ninguna medicion nueva ni usa AWS, Docker ni red.

  evaluate_endpoint  un endpoint es funcional solo si pasan las TRES comprobaciones estaticas y la dinamica; la dinamica
                     solo se ejecuta si pasaron las tres estaticas (R20.2, R20.4);
  count_functional   la cifra es un conteo puro y determinista (Property 34, parte pura);
  build_figures      siempre ocho filas en orden fijo: 1 principal, 2 comparable y seis de control (R20.16, R20.17);
  summarize          umbral solo sobre la cifra principal (Property 40), mejora relativa sin dividir por cero
                     (Property 42) y `baseline_common_ge_t3` (cifra 4 mayor o igual que la 3).
"""
from typing import Any, Callable, Dict, List, Optional

TOTAL_ENDPOINTS = 29
THRESHOLD_PERCENT = 85
#: Menor numero de endpoints cuyo porcentaje alcanza el umbral (85 % de 29 = 24,65 -> 25).
THRESHOLD_MIN_ENDPOINTS = 25
STATIC_CHECKS = ("input_validation", "db_access", "http_response")

#: (n, tratamiento, entorno, variante, rol): el orden de la tabla de las ocho cifras.
FIGURE_ORDER = (
    (1, "t3", "entregado", "with_declared_corrections", "principal"),
    (2, "baseline", "entregado", "with_declared_corrections", "comparable"),
    (3, "t3", "comun", "with_declared_corrections", "control"),
    (4, "baseline", "comun", "with_declared_corrections", "control"),
    (5, "t3", "entregado", "as_delivered", "control"),
    (6, "baseline", "entregado", "as_delivered", "control"),
    (7, "t3", "comun", "as_delivered", "control"),
    (8, "baseline", "comun", "as_delivered", "control"),
)
NOT_MEASURED = "no medido"
MEASURED = "medido"


def percent(count: int, total: int = TOTAL_ENDPOINTS) -> float:
    return round(100 * count / total, 1)


def format_coverage(count: int, total: int = TOTAL_ENDPOINTS) -> str:
    """La cobertura como se informa (R20.1): `27 de 29 (93,1 %)`."""
    return f"{count} de {total} ({percent(count, total):.1f} %)".replace(".", ",")


# --- Un endpoint -------------------------------------------------------------------------------

def static_passes(static: Dict[str, Dict[str, Any]]) -> bool:
    return all(bool((static.get(check) or {}).get("ok")) for check in STATIC_CHECKS)


def evaluate_endpoint(static: Dict[str, Dict[str, Any]], dynamic: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    """Resultado de un endpoint. `dynamic` solo se llama si pasaron las tres comprobaciones estaticas."""
    if not static_passes(static):
        return {"static": static, "dynamic": None, "functional": False,
                "failure": {"kind": "static_check_failed", "message": "no pasan las tres comprobaciones estaticas"}}
    result = dynamic()
    ok = bool(result.get("ok"))
    return {"static": static, "dynamic": result, "functional": ok,
            "failure": None if ok else result.get("failure") or {"kind": "response_mismatch", "message": "la respuesta difiere de la esperada"}}


def is_functional(endpoint: Dict[str, Any]) -> bool:
    """Funcional = estatica completa Y dinamica verdadera (se recalcula; no se confia en una marca guardada)."""
    return static_passes(endpoint.get("static") or {}) and bool((endpoint.get("dynamic") or {}).get("ok"))


def count_functional(endpoints: List[Dict[str, Any]]) -> int:
    return sum(1 for endpoint in endpoints if is_functional(endpoint))


# --- Las ocho cifras ---------------------------------------------------------------------------

def _run_of(result_file: Dict[str, Any], environment: str, variant: str) -> Dict[str, Any]:
    runs = result_file.get("runs") or []
    if len(runs) != 4:
        raise ValueError(f"cada archivo por tratamiento debe tener exactamente cuatro `runs` y tiene {len(runs)} (R20.12)")
    found = [run for run in runs if run.get("environment") == environment and run.get("variant") == variant]
    if len(found) != 1:
        raise ValueError(f"falta la ejecucion {environment}/{variant} o esta repetida")
    return found[0]


def build_figures(t3_file: Dict[str, Any], baseline_file: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Ocho filas en orden fijo, con exactamente una `principal`, una `comparable` y seis de `control`."""
    files = {"t3": t3_file, "baseline": baseline_file}
    figures = []
    for n, treatment, environment, variant, role in FIGURE_ORDER:
        run = _run_of(files[treatment], environment, variant)
        row: Dict[str, Any] = {"n": n, "treatment": treatment, "environment": environment, "variant": variant}
        if run.get("status") == MEASURED:
            row["functional"] = int(run["functional"])
            row["percent"] = percent(row["functional"])
        else:
            row["status"] = NOT_MEASURED
            row["reason"] = run.get("reason") or "ejecucion sin medir"
        row["role"] = role
        figures.append(row)
    return figures


def improvement(principal: int, comparable: int) -> Dict[str, Any]:
    """Mejora de la cifra principal sobre la comparable; nunca divide por cero (Property 42)."""
    result: Dict[str, Any] = {
        "absolute_endpoints": principal - comparable,
        "absolute_percentage_points": round(100 * (principal - comparable) / TOTAL_ENDPOINTS, 1),
    }
    if comparable > 0:
        result["relative_percent"] = round((principal - comparable) / comparable * 100, 1)
        result["relative_undefined_reason"] = None
    else:
        result["relative_percent"] = None
        result["relative_undefined_reason"] = "cifra comparable 0"
    return result


def summarize(t3_file: Dict[str, Any], baseline_file: Dict[str, Any], run: Dict[str, Any]) -> Dict[str, Any]:
    """Resumen de las ocho cifras. Con alguna ejecucion `no medido`, el resumen es `no medido` y no calcula nada mas."""
    figures = build_figures(t3_file, baseline_file)
    summary: Dict[str, Any] = {
        "run": run, "metric": "MET-1", "status": MEASURED, "total_endpoints": TOTAL_ENDPOINTS,
        "threshold": {"percent": THRESHOLD_PERCENT, "min_endpoints": THRESHOLD_MIN_ENDPOINTS}, "figures": figures,
    }
    unmeasured = [row["n"] for row in figures if row.get("status") == NOT_MEASURED]
    if unmeasured:
        summary["status"] = NOT_MEASURED
        summary["reason"] = "cifras sin medir: " + ", ".join(str(n) for n in unmeasured)
        return summary
    by_n = {row["n"]: row["functional"] for row in figures}
    summary["threshold_met_on_principal"] = by_n[1] >= THRESHOLD_MIN_ENDPOINTS
    summary["improvement"] = improvement(by_n[1], by_n[2])
    summary["baseline_common_ge_t3"] = by_n[4] >= by_n[3]
    return summary


# --- Programa ----------------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    """Escribe `functional-coverage-summary.json` con las ocho cifras a partir de los dos archivos por tratamiento.

    No hace mediciones: lee `functional-coverage-baseline.json` y `functional-coverage-t3.json` (cada uno con sus
    cuatro `runs`) y calcula el umbral, la mejora relativa y `baseline_common_ge_t3` con las funciones de arriba.
    """
    import argparse
    import json
    import sys
    from pathlib import Path

    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    import run_info

    results = here.parent / "results"
    parser = argparse.ArgumentParser(description=main.__doc__.split("\n")[0])
    parser.add_argument("--results-dir", type=Path, default=results)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    output = args.output or args.results_dir / "functional-coverage-summary.json"
    files = {name: json.loads((args.results_dir / f"functional-coverage-{name}.json").read_text(encoding="utf-8"))
             for name in ("baseline", "t3")}
    summary = summarize(files["t3"], files["baseline"], run_info.run_block())
    run_info.write_result(output, summary)
    print(f"MET-1, ocho cifras ({summary['status']}) -> {output}")
    for row in summary["figures"]:
        value = format_coverage(row["functional"]) if "functional" in row else f"{NOT_MEASURED}: {row['reason']}"
        print(f"  {row['n']}. {row['treatment']:<8} {row['environment']:<9} {row['variant']:<26} {value}  [{row['role']}]")
    if summary["status"] == MEASURED:
        print(f"  Umbral de {THRESHOLD_MIN_ENDPOINTS} de {TOTAL_ENDPOINTS} sobre la cifra principal: "
              f"{'cumplido' if summary['threshold_met_on_principal'] else 'no cumplido'}")
    print("  El 62 % del anteproyecto es un promedio ponderado por capas (GAP_ANALYSIS.md, sec. 6), no una "
          "proporcion de endpoints.")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())