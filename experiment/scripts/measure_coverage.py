"""
measure_coverage.py: mide la cobertura de un tratamiento ENDPOINT POR ENDPOINT.

Definición (EXPERIMENT_DESIGN.md): cobertura = % de endpoints del manifiesto con infraestructura
generada. A diferencia de analyze_results.py, que estima la cobertura contando archivos .yaml
("si hay 7 plantillas, se asume 100 %"), este script comprueba cada endpoint:

  1. Tiene una ruta Lambda en la última fase de routing-rules.json (infraestructura de enrutamiento).
  2. Las plantillas generadas son válidas según cfn-lint (infraestructura desplegable).
  3. Sus anti-patrones bloqueantes tienen infraestructura que los resuelve.

Informa DOS cifras, porque el objetivo del anteproyecto habla de "endpoints desplegables
directamente" y el manifiesto distingue los que requieren una transformación arquitectónica:

  - covered_endpoints:   endpoints con ruta Lambda y sin anti-patrón sin resolver (definición del diseño)
  - direct_endpoints:    además, sin requires_architectural_transformation (definición estricta)

Uso:
    python experiment/scripts/measure_coverage.py --treatment experiment/treatment-3 \\
        --output experiment/treatment-3/coverage.json
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

# Anti-patrón del manifiesto -> (gap, archivo generado que lo resuelve, texto que debe contener)
RESOLUTIONS = {
    "AP-token-blacklist": ("GAP-03", "strangler/template-authorizer.yaml", "AWS::DynamoDB::Table"),
    "AP-local-filesystem": ("GAP-02", "uploads/template-s3.yaml", "AWS::S3::Bucket"),
}
# Anti-patrones que el Skill reporta pero que NO resuelve con infraestructura: requieren que el
# desarrollador cambie el código de la aplicación (se informan, no cuentan como resueltos).
REPORTED_ONLY = {
    "AP-strftime-sqlite": "reescribir la consulta (func.strftime -> to_char); lo reporta el Skill 02",
    "AP-session-flask": "externalizar la sesión de Flask",
    "AP-order-num-ts": "reemplazar el número de orden basado en timestamp",
    "AP-in-memory-singleton": "externalizar el estado en memoria (ElastiCache/DynamoDB)",
    "AP-cross-blueprint": "Lambda Layer compartida",
}

LINT = ("import sys; from cfnlint.runner import main; "
        "sys.argv = ['cfn-lint', sys.argv[1], '--format', 'json']; main()")


def lint_errors(path: Path) -> List[str]:
    proc = subprocess.run([sys.executable, "-c", LINT, str(path)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    try:
        findings = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError:
        return [f"cfn-lint no devolvió JSON ({proc.stderr[:120]!r})"]
    return [f"{f['Rule']['Id']} línea {f['Location']['Start']['LineNumber']}: {f['Message']}"
            for f in findings if f.get("Level") == "Error"]


def measure(treatment: Path) -> Dict[str, Any]:
    manifest = json.loads((treatment / "migration-manifest.json").read_text(encoding="utf-8-sig"))
    output = treatment / "output"
    rules = json.loads((output / "strangler" / "routing-rules.json").read_text(encoding="utf-8-sig"))

    final_prefixes = [r["path"].replace("/{proxy+}", "") for r in rules["phases"][-1]["routes"]
                      if r["target"].startswith("lambda:")]

    # Plantillas generadas por los Skills (no las escritas a mano en deploy/)
    templates = sorted(output.glob("*/template-*.yaml"))
    lint = {str(t.relative_to(output)).replace("\\", "/"): lint_errors(t) for t in templates}
    templates_valid = all(not errs for errs in lint.values())

    endpoints: List[Dict[str, Any]] = []
    for module in manifest["modules"]:
        for ep in module["endpoints"]:
            routed = any(ep["path"] == p or ep["path"].startswith(p + "/") for p in final_prefixes)
            codes = [a["code"] for a in ep["anti_patterns"]]
            unresolved = []
            resolved = []
            for code in dict.fromkeys(codes):
                if code in RESOLUTIONS:
                    gap, rel, needle = RESOLUTIONS[code]
                    file = output / rel
                    ok = file.exists() and needle in file.read_text(encoding="utf-8") and not lint.get(rel)
                    (resolved if ok else unresolved).append(code)
            transform = bool(ep.get("requires_architectural_transformation"))
            endpoints.append({
                "id": ep["id"], "method": ep["method"], "path": ep["path"],
                "routed_to_lambda": routed,
                "anti_patterns": codes,
                "resolved_by_infrastructure": resolved,
                "unresolved_blocking": unresolved,
                "requires_transformation": transform,
                "covered": routed and not unresolved,
                "direct": routed and not unresolved and not transform,
            })

    total = len(endpoints)
    covered = sum(e["covered"] for e in endpoints)
    direct = sum(e["direct"] for e in endpoints)
    pct = lambda n: round(100.0 * n / total, 2) if total else 0.0

    return {
        "treatment_dir": str(treatment).replace("\\", "/"),
        "definition": "cobertura = % de endpoints del manifiesto con infraestructura generada (EXPERIMENT_DESIGN.md)",
        "coverage": {
            "total_endpoints": total,
            "covered_endpoints": covered, "coverage_percentage": pct(covered),
            "direct_endpoints": direct, "direct_percentage": pct(direct),
            "requires_transformation": [e["id"] for e in endpoints if e["requires_transformation"]],
        },
        "generated_templates": {
            "total": len(templates),
            "valid_by_cfn_lint": sum(1 for errs in lint.values() if not errs),
            "all_valid": templates_valid,
            "errors": {k: v for k, v in lint.items() if v},
        },
        "anti_patterns_reported_not_resolved_by_infrastructure": REPORTED_ONLY,
        "endpoints": endpoints,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--treatment", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    result = measure(args.treatment)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    c, t = result["coverage"], result["generated_templates"]
    print(f"Cobertura (diseño):   {c['covered_endpoints']}/{c['total_endpoints']} = {c['coverage_percentage']} %")
    print(f"Cobertura (directa):  {c['direct_endpoints']}/{c['total_endpoints']} = {c['direct_percentage']} %")
    print(f"Requieren transformación: {c['requires_transformation']}")
    print(f"Plantillas generadas válidas (cfn-lint): {t['valid_by_cfn_lint']}/{t['total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
