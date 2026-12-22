"""Medidor de MET-1: cobertura funcional (tareas 22.5 a 22.8; R20.1 a R20.17).

    python experiment/scripts/measure_functional_coverage.py --treatment baseline
    python experiment/scripts/measure_functional_coverage.py --treatment t3 --handlers-root <handlers de T3> \
        --t3-output <salida de T3>

Para un tratamiento recorre los dos Entornos y las dos Variantes (cuatro ejecuciones) con el mismo procedimiento y los
mismos casos, y escribe `experiment/results/functional-coverage-<tratamiento>.json`:

1. Precondicion estatica: tres comprobaciones independientes por endpoint, con la linea de evidencia (validacion de
   entrada, acceso a base de datos y respuesta HTTP). Solo los endpoints que pasan las tres llegan a la dinamica.
2. Entorno: una base nueva de PostgreSQL_Prueba por ejecucion (`environments.py`); una base por caso.
3. Dinamica: `handler(event, None)` con el evento del caso (`handler_harness.py`); se compara estado y cuerpo con el
   resultado esperado derivado del monolito (`expected.json`).
4. Clasificacion: funcional = estatica y dinamica (R20.4). El resultado no ajusta ni el esquema ni el handler mas alla de
   `experiment/results/handler-corrections.json` (R20.15), y no usa recursos de AWS (R20.8).

Sin PostgreSQL_Prueba (por ejemplo, el motor de Docker sin iniciar) las cuatro ejecuciones quedan `no medido` (R20.9).
"""
import argparse
import ast
import contextlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import environments as env  # noqa: E402
import functional_cases as fc  # noqa: E402
import functional_figures as figures  # noqa: E402
import handler_harness as harness  # noqa: E402
import rule_frozen  # noqa: E402
import run_info  # noqa: E402

REPO = fc.REPO
CORRECTIONS_FILE = REPO / "experiment" / "results" / "handler-corrections.json"
RESULTS_DIR = REPO / "experiment" / "results"
RULE_FILE = "experiment/EXPERIMENT_DESIGN.md"
RUNS = tuple((environment, variant) for environment in env.ENVIRONMENTS for variant in env.VARIANTS)
VALIDATION_CALLS = {"requerir_jwt", "requerir_admin", "get_body", "get_query_param", "get_path_param"}
RESPONSE_CALLS = {"ok", "error"}
MAX_DIFFS_IN_FAILURE = 5


# --- Precondicion estatica -----------------------------------------------------------------------
def _find_function(tree: ast.AST, name: str) -> Optional[ast.FunctionDef]:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _returns_error_response(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Return) and child.value is not None and _is_response(child.value, {"error"}):
            return True
    return False


def _is_response(value: ast.AST, names: set) -> bool:
    if isinstance(value, ast.Call) and _call_name(value) in names:
        return True
    return isinstance(value, ast.Dict) and any(isinstance(key, ast.Constant) and key.value == "statusCode"
                                               for key in value.keys)


def _snippet(source: str, node: ast.AST) -> str:
    text = (ast.get_source_segment(source, node) or "").strip().splitlines()
    return (text[0] if text else "")[:90]


def _evidence(source: str, node: Optional[ast.AST], missing: str) -> Dict[str, Any]:
    if node is None:
        return {"ok": False, "line": None, "evidence": missing}
    return {"ok": True, "line": node.lineno, "evidence": _snippet(source, node)}


def _first(nodes: List[ast.AST]) -> Optional[ast.AST]:
    return min(nodes, key=lambda node: (node.lineno, node.col_offset)) if nodes else None


def _input_validation(function: ast.FunctionDef, source: str) -> Dict[str, Any]:
    """Esquema (`.load`), validacion de la peticion (JWT, cuerpo, parametros) o comprobacion explicita con error."""
    calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)]
    found = _first([c for c in calls if isinstance(c.func, ast.Attribute) and c.func.attr == "load"]
                   or [c for c in calls if _call_name(c) in VALIDATION_CALLS]
                   or [n for n in ast.walk(function) if isinstance(n, ast.If) and _returns_error_response(n)])
    if found is not None:
        return _evidence(source, found, "")
    reads_event = any(isinstance(n, ast.Name) and n.id == "event" for n in ast.walk(function)
                      if not isinstance(n, ast.arg))
    if not reads_event and len(function.args.args) <= 1:
        return {"ok": True, "line": function.lineno, "evidence": "sin entradas que validar: no lee el evento"}
    return _evidence(source, None, "no valida su entrada (ni esquema, ni JWT, ni comprobacion explicita)")


def _db_access(function: ast.FunctionDef, source: str) -> Dict[str, Any]:
    nodes: List[ast.AST] = []
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "DBSession":
            nodes.append(node)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "session":
            nodes.append(node)
    return _evidence(source, _first(nodes), "no accede a la base de datos (ni DBSession ni session)")


def _http_response(function: ast.FunctionDef, source: str) -> Dict[str, Any]:
    returns = [n for n in ast.walk(function) if isinstance(n, ast.Return) and n.value is not None
               and _is_response(n.value, RESPONSE_CALLS)]
    return _evidence(source, _first(returns), "no devuelve ok(), error() ni un diccionario con statusCode")


def static_checks(handler_file: Path, function: str) -> Dict[str, Dict[str, Any]]:
    """Las tres comprobaciones estaticas de un endpoint, cada una con `ok`, la linea y la evidencia."""
    missing = {check: {"ok": False, "line": None, "evidence": ""} for check in figures.STATIC_CHECKS}
    path = Path(handler_file)
    if not path.is_file():
        reason = f"no existe {path.name}"
    else:
        source = path.read_text(encoding="utf-8", errors="replace")
        try:
            node = _find_function(ast.parse(source), function)
        except SyntaxError as error:
            node, reason = None, f"{path.name} no compila: {error.msg} (linea {error.lineno})"
        else:
            reason = f"la funcion {function} no esta en {path.name}"
        if node is not None:
            return {"input_validation": _input_validation(node, source), "db_access": _db_access(node, source),
                    "http_response": _http_response(node, source)}
    for check in missing.values():
        check["evidence"] = reason
    return missing


# --- Procedencia (R20.10) ------------------------------------------------------------------------
#: Origen de `provenance.json` (E6) -> etiqueta de MET-1. Un archivo `edited` (existe en el Baseline pero Kiro lo cambio)
#: se atribuye a la sesion de Kiro: no es ni la salida de un Skill ni el archivo del Baseline tal cual.
ORIGIN_LABELS = {"skill_script": "skill", "baseline_reused": "baseline_reused", "edited": "kiro_session",
                 "kiro_session": "kiro_session"}


def provenance_labels(cases: List[Dict[str, Any]], document: Mapping[str, Any]) -> Dict[str, str]:
    """Etiqueta de cada endpoint segun el origen del archivo de su handler en `provenance.json`.

    Un endpoint cuyo archivo no aparece (o aparece mas de una vez, o con un origen desconocido) queda sin etiqueta:
    el informe lo declara en lugar de adivinarlo.
    """
    artifacts = [(item["path"].replace("\\", "/"), item["origin"]) for item in document.get("artifacts", [])]
    labels: Dict[str, str] = {}
    for case in cases:
        module = case["handler_module"]
        origins = [origin for path, origin in artifacts if path == module or path.endswith("/" + module)]
        if len(origins) == 1 and origins[0] in ORIGIN_LABELS:
            labels[case["endpoint_id"]] = ORIGIN_LABELS[origins[0]]
    return labels

# --- Una ejecucion -------------------------------------------------------------------------------
def classify_failure(outcome: Mapping[str, Any], comparison: Mapping[str, Any], with_diagnosis: bool) -> Dict[str, Any]:
    """Motivo del fallo de un endpoint (R20.15): importacion, error de PostgreSQL o respuesta distinta."""
    failure = outcome.get("failure") or {}
    kind = failure.get("kind")
    if kind == "import_error":
        return {"kind": "import_error", "message": f"{failure.get('class')}: {failure.get('message')}",
                "traceback": failure.get("traceback")}
    if kind == "postgres_error":
        result: Dict[str, Any] = {"kind": "postgres_error", "message": f"{failure.get('class')}: {failure.get('message')}"}
        if with_diagnosis:
            result["schema_diff"] = list(outcome.get("schema_diff") or [])
        return result
    message = (f"estado esperado {comparison['expected_status']}, obtenido {comparison['actual_status']}; "
               f"{len(comparison['diff'])} hojas distintas")
    if kind:
        message = f"{failure.get('class') or kind}: {failure.get('message')}"
    return {"kind": "response_mismatch", "message": message, "diff": comparison["diff"][:MAX_DIFFS_IN_FAILURE]}


def measure_run(*, treatment: str, environment: str, variant: str, handlers_root: Path, cases: List[Dict[str, Any]],
                expected: Mapping[str, Any], seed: Mapping[str, Any], builder: Any, corrections: Mapping[str, Any],
                workdir: Path, provenance: Optional[Mapping[str, str]] = None,
                runner: Callable[..., Dict[str, Any]] = harness.run_case) -> Dict[str, Any]:
    """Una de las cuatro ejecuciones de un tratamiento: Entorno x Variante."""
    entry: Dict[str, Any] = {"environment": environment, "variant": variant}
    with_corrections = variant == "with_declared_corrections"
    tree = Path(handlers_root)
    if with_corrections:
        tree = Path(workdir) / f"{treatment}-{environment}-{variant}"
        entry["corrections"] = harness.apply_corrections(handlers_root, corrections, tree)
    try:
        prepared = builder.prepare(treatment, environment, variant)
    except env.EnvironmentAborted as error:
        return {**entry, "status": figures.NOT_MEASURED, "reason": f"Entorno no preparado: {error}"}
    endpoints = []
    for number, case in enumerate(cases):
        endpoint_id = case["endpoint_id"]
        static = static_checks(tree / case["handler_module"], case["handler_function"])

        def dynamic(case=case, endpoint_id=endpoint_id, number=number) -> Dict[str, Any]:
            token = harness.make_token(fc.resolve_user(seed, case["auth"]["email"])) if case["auth"] else None
            with builder.case_database(prepared, number) as url:
                outcome = runner(tree, case, url, token, diagnose_schema=with_corrections)
            comparison = fc.compare_response(expected[endpoint_id], outcome.get("status"), outcome.get("body"),
                                             case["expected"]["ignore"])
            failure = None if comparison["ok"] else classify_failure(outcome, comparison, with_corrections)
            return {**comparison, "failure": failure}

        evaluated = figures.evaluate_endpoint(static, dynamic)
        if evaluated["failure"] and evaluated["failure"]["kind"] == "static_check_failed":
            failed = [f"{check}: {static[check]['evidence']}" for check in figures.STATIC_CHECKS if not static[check]["ok"]]
            evaluated["failure"]["message"] = "no pasa la precondicion estatica: " + "; ".join(failed)
        endpoints.append({"id": endpoint_id, **evaluated, "provenance": (provenance or {}).get(endpoint_id)})
    count = figures.count_functional(endpoints)
    return {**entry, "status": figures.MEASURED, "database": prepared.database, "functional": count,
            "percent": figures.percent(count), "endpoints": endpoints}


# --- Un tratamiento ------------------------------------------------------------------------------
def result_header(treatment: str, run: Mapping[str, Any], rule: Mapping[str, Any]) -> Dict[str, Any]:
    return {"run": run, "metric": "MET-1", "treatment": treatment,
            "monolith_manifest_sha256": fc.manifest_sha256(), "postgres_image": run_info.postgres_image(),
            "rule": dict(rule),
            "corrections": {"file": "experiment/results/handler-corrections.json",
                            "diff_sha256": fc.load_json(CORRECTIONS_FILE)["diff_sha256"]},
            "total_endpoints": figures.TOTAL_ENDPOINTS, "threshold_percent": figures.THRESHOLD_PERCENT,
            "threshold_min_endpoints": figures.THRESHOLD_MIN_ENDPOINTS}


def unmeasured_result(treatment: str, reason: str, run: Mapping[str, Any], rule: Mapping[str, Any]) -> Dict[str, Any]:
    """`no medido` para las cuatro ejecuciones, sin `functional` ni `percent` (R20.9)."""
    payload = result_header(treatment, run, rule)
    payload.update({"status": figures.NOT_MEASURED, "reason": reason,
                    "runs": [{"environment": e, "variant": v, "status": figures.NOT_MEASURED, "reason": reason}
                             for e, v in RUNS]})
    return payload


def measure_treatment(*, treatment: str, handlers_root: Path, server: Any, alembic_dir: Optional[Path],
                      run: Mapping[str, Any], rule: Mapping[str, Any], provenance: Optional[Mapping[str, str]] = None,
                      runner: Callable[..., Dict[str, Any]] = harness.run_case,
                      cases_path: Path = fc.CASES_FILE, seed_path: Path = fc.SEED_FILE,
                      expected_path: Path = fc.EXPECTED_FILE, corrections_path: Path = CORRECTIONS_FILE,
                      builder_factory: Callable[..., Any] = env.EnvironmentBuilder) -> Dict[str, Any]:
    """Mide un tratamiento en los dos Entornos y las dos Variantes."""
    cases = fc.load_json(cases_path)["cases"]
    expected = fc.load_json(expected_path)["expected"]
    seed = fc.load_json(seed_path)
    corrections = fc.load_json(corrections_path)
    builder = builder_factory(server, seed, alembic_dir)
    payload = result_header(treatment, run, rule)
    payload["handlers_tree_sha256"] = fc.tree_sha256(Path(handlers_root))
    try:
        with tempfile.TemporaryDirectory(prefix="met1-arboles-") as workdir:
            runs = [measure_run(treatment=treatment, environment=environment, variant=variant,
                                handlers_root=Path(handlers_root), cases=cases, expected=expected, seed=seed,
                                builder=builder, corrections=corrections, workdir=Path(workdir),
                                provenance=provenance, runner=runner)
                    for environment, variant in RUNS]
    finally:
        builder.close()
    skipped = [f"{r['environment']}/{r['variant']}" for r in runs if r["status"] != figures.MEASURED]
    payload["status"] = figures.NOT_MEASURED if skipped else figures.MEASURED
    if skipped:
        payload["reason"] = "ejecuciones sin medir: " + ", ".join(skipped)
    payload["runs"] = runs
    return payload


# --- Programa ------------------------------------------------------------------------------------
@contextlib.contextmanager
def postgres_server() -> Iterator[Any]:
    """PostgreSQL_Prueba como en las pruebas: `POSTGRES_TEST_URL` o un contenedor desechable (D-10)."""
    import os

    sys.path.insert(0, str(REPO / "skills"))
    from _test_support import postgres

    url = os.environ.get(postgres.URL_ENV)
    if url:
        yield postgres.PostgresServer(url, postgres.URL_ENV)
    else:
        with postgres.postgres_container() as admin_url:
            yield postgres.PostgresServer(admin_url, f"contenedor {postgres.POSTGRES_IMAGE}")


def postgres_unavailable_reason() -> Optional[str]:
    sys.path.insert(0, str(REPO / "skills"))
    from _test_support import postgres

    return postgres.postgres_unavailable_reason()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--treatment", choices=env.TREATMENTS, required=True)
    parser.add_argument("--handlers-root", type=Path, default=REPO / "monolith" / "serverless_taller",
                        help="carpeta con functions/ y shared/ del tratamiento (por defecto, la del Baseline)")
    parser.add_argument("--t3-output", type=Path, help="salida de T3 (de ahi sale la carpeta alembic/ del Skill 02)")
    parser.add_argument("--provenance", type=Path, help="provenance.json de T3 (E6): etiqueta cada endpoint como skill, kiro_session o baseline_reused")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    output = args.output or RESULTS_DIR / f"functional-coverage-{args.treatment}.json"
    run = run_info.run_block()
    rule = rule_frozen.current_rule(REPO, RULE_FILE, rule_frozen.MET1_HEADING)
    reason = postgres_unavailable_reason()
    if reason:
        payload = unmeasured_result(args.treatment, reason, run, rule)
    else:
        alembic_dir = env.find_alembic_dir(args.t3_output) if args.t3_output else None
        provenance = (provenance_labels(fc.load_cases()["cases"], fc.load_json(args.provenance))
                      if args.provenance else None)
        with postgres_server() as server:
            payload = measure_treatment(treatment=args.treatment, handlers_root=args.handlers_root, server=server,
                                        alembic_dir=alembic_dir, run=run, rule=rule, provenance=provenance)
    run_info.write_result(output, payload)
    print(f"MET-1 {args.treatment}: {payload['status']} -> {output}")
    for entry in payload["runs"]:
        count = f"{entry['functional']} de {figures.TOTAL_ENDPOINTS}" if "functional" in entry else entry["reason"]
        print(f"  {entry['environment']}/{entry['variant']}: {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())