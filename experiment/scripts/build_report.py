"""Generador del informe comparativo `experiment/EVALUATION_REPORT.md` (tareas 24.1 y 24.2; E5; R23, R19.6, R20.7).

    python experiment/scripts/build_report.py

Lee `experiment/results/*.json`, `experiment/treatment-3/provenance.json` y `SESSION_RECORD.md` y escribe el informe en
espanol. Reglas que fija este modulo (y verifican las pruebas):

* cada valor lleva una etiqueta (`medido`, `no medido` o, solo para el Baseline de MET-3, `no aplicable`); nada se estima;
* "cumple el umbral" solo se escribe si la metrica esta `medido` y el valor supera el umbral; con `no medido` el informe
  lista que falta y no declara el umbral;
* MET-1 publica siempre las ocho cifras en una sola tabla y en orden fijo (`functional_figures.build_figures`);
* la mejora relativa nunca divide por cero: con comparable 0 dice "no definida" y da la diferencia absoluta;
* MET-3 del Baseline `no aplicable` se muestra con su motivo y su evidencia, nunca como 0 %;
* cada cifra de las tablas de detalle lleva su etiqueta (`medido` o `no medido`) en una columna `Estado`;
* cada medición (MET-1 de T3 y del Baseline, MET-2, MET-3) se hizo en su propio commit y fecha: las versiones se listan
  por medición y una herramienta que el resultado no registró (`null`) se declara "no registrada", no "no disponible".
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import functional_figures as figures  # noqa: E402

REPO = HERE.parents[1]
RESULTS_DIR = REPO / "experiment" / "results"
TREATMENT_DIR = REPO / "experiment" / "treatment-3"
REPORT_FILE = REPO / "experiment" / "EVALUATION_REPORT.md"
ENVIRONMENT_NAMES = {"entregado": "Entorno_Entregado", "comun": "Entorno_Común"}
TREATMENT_NAMES = {"t3": "T3", "baseline": "Baseline"}
#: Hechos de las cifras de Claude, tal como los registra `experiment/EXPERIMENT_DESIGN.md` (una prueba lo comprueba).
CLAUDE_FACTS = ("aproximadamente un 18 % de cobertura funcional", "4 de 29 funciones Lambda", "78 gaps",
                "13,8 % (4 de 29 endpoints con código)",
                "aproximadamente 15-20 % de lo necesario para un despliegue funcional", "Claude Sonnet 4.6",
                "conservado fuera del repositorio")
MET1_MISSING = ("iniciar Docker Desktop y comprobar que `docker ps` responde sin error, o disponer de un servicio "
                "PostgreSQL con la imagen fijada `postgres:15.4`")
MET3_MISSING = ("una autorización de despliegue vigente (`experiment/DEPLOY_AUTHORIZATION.md`) y SAM CLI instalado "
                "(`sam --version`)")


# --- Formato -------------------------------------------------------------------------------------
def days(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def pct(value: float) -> str:
    return f"{value:.1f} %".replace(".", ",")


def rate_text(rate: Mapping[str, Any]) -> str:
    return f"{rate['deployed']} de {rate['total']} ({pct(rate['percent'])})"


def points(value: float) -> str:
    return f"{value:+.1f} puntos porcentuales".replace(".", ",")


def sentence(text: str) -> str:
    """Cierra la frase con un punto sin duplicarlo cuando el texto citado ya termina en uno."""
    text = text.rstrip()
    return text if text.endswith((".", "!", "?")) else text + "."


def fenced(text: str, indent: str = "") -> List[str]:
    """Bloque de código con el texto tal cual; la valla es más larga que cualquier racha de comillas invertidas."""
    fence = "```"
    while fence in text:
        fence += "`"
    body = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")
    return [f"{indent}{fence}text"] + [f"{indent}{line}".rstrip() for line in body] + [f"{indent}{fence}"]


def table(header: List[str], rows: List[List[str]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return lines + [""]


def is_measured(block: Optional[Mapping[str, Any]]) -> bool:
    return bool(block) and block.get("status") == figures.MEASURED


# --- MET-1 ---------------------------------------------------------------------------------------
def met1_summary(t3: Optional[Dict], baseline: Optional[Dict]) -> Optional[Dict[str, Any]]:
    if t3 is None or baseline is None:
        return None
    try:
        return figures.summarize(t3, baseline, t3.get("run", {}))
    except (ValueError, KeyError):
        return None


def improvement_text(improvement: Mapping[str, Any], undefined: str, unit: str) -> str:
    difference = f"+{improvement['absolute_endpoints']} endpoints y " if unit == "endpoints" else ""
    difference += points(improvement["absolute_percentage_points"])
    if improvement["relative_percent"] is None:
        return f"mejora relativa no definida ({undefined}); diferencia absoluta: {difference}"
    return f"mejora relativa de {pct(improvement['relative_percent'])} (diferencia absoluta: {difference})"


def provenance_counts(t3: Mapping[str, Any]) -> str:
    run = next((r for r in t3.get("runs", []) if r.get("environment") == "entregado"
                and r.get("variant") == "with_declared_corrections" and r.get("status") == figures.MEASURED), None)
    if run is None:
        return ""
    counts: Dict[str, int] = {}
    for endpoint in run.get("endpoints", []):
        if figures.is_functional(endpoint):
            label = endpoint.get("provenance") or "sin etiqueta"
            counts[label] = counts.get(label, 0) + 1
    return "; ".join(f"{label}: {number}" for label, number in sorted(counts.items()))


def met1_section(t3: Optional[Dict], baseline: Optional[Dict]) -> List[str]:
    lines = ["## MET-1: cobertura funcional (umbral de más de 85 %)", ""]
    summary = met1_summary(t3, baseline)
    if summary is None:
        missing = [name for name, data in (("functional-coverage-t3.json", t3), ("functional-coverage-baseline.json", baseline))
                   if data is None]
        lines += [f"MET-1 no medido: faltan `experiment/results/{'` y `experiment/results/'.join(missing)}`; "
                  "el informe no declara el umbral.", "", f"Falta: {MET1_MISSING}.", ""]
        return lines
    rows = []
    for row in summary["figures"]:
        value = figures.format_coverage(row["functional"]) if "functional" in row else f"no medido ({row['reason']})"
        state = figures.MEASURED if "functional" in row else figures.NOT_MEASURED
        rows.append([str(row["n"]), TREATMENT_NAMES[row["treatment"]], ENVIRONMENT_NAMES[row["environment"]],
                     f"`{row['variant']}`", value, f"`{state}`", row["role"]])
    lines += table(["#", "Tratamiento", "Entorno", "Variante", "Cobertura funcional", "Estado", "Rol"], rows)
    lines += ["El Entorno_Entregado mide el conjunto de handlers más la infraestructura de base de datos que cada "
              "tratamiento entregó (T3, la revisión de Alembic del Skill 02; el Baseline, ninguna tabla). El Entorno_Común "
              "mide solo la calidad del código de los handlers con la misma infraestructura para ambos.", "",
              "La cifra del Baseline en el Entorno_Común puede igualar la de T3.", ""]
    if summary["status"] != figures.MEASURED:
        lines += [f"MET-1 no medido: {summary['reason']}; el informe no declara el umbral.", "",
                  f"Falta: {MET1_MISSING}.", ""]
        return lines
    principal = next(row for row in summary["figures"] if row["n"] == 1)
    verdict = "cumple" if summary["threshold_met_on_principal"] else "no cumple"
    lines += [f"MET-1 {verdict} el umbral de más de 85 % (cifra principal: {figures.format_coverage(principal['functional'])}; "
              f"mínimo {figures.THRESHOLD_MIN_ENDPOINTS} de {figures.TOTAL_ENDPOINTS}). El umbral se evalúa solo sobre la "
              "cifra principal.", "",
              "Mejora relativa de la cifra principal sobre la comparable: "
              + improvement_text(summary["improvement"], "cifra comparable 0", "endpoints") + ".", ""]
    if summary["baseline_common_ge_t3"]:
        lines += ["La cifra 4 (Baseline, Entorno_Común) es mayor o igual que la cifra 3 (T3, Entorno_Común): la diferencia "
                  "entre las cifras 1 y 2 se atribuye a la infraestructura de base de datos que cada tratamiento entregó "
                  "y no al código de los handlers.", ""]
    labels = provenance_counts(t3 or {})
    if labels:
        lines += [f"Procedencia de los endpoints funcionales de T3 (cifra principal) — {labels}.", ""]
    lines += ["El 62 % del anteproyecto es un promedio ponderado por capas (`GAP_ANALYSIS.md`, sec. 6) y no una "
              "proporción de endpoints; no se compara con las cifras de esta tabla.", ""]
    return lines


# --- MET-2 ---------------------------------------------------------------------------------------
def met2_section(met2: Optional[Dict]) -> List[str]:
    lines = ["## MET-2: esfuerzo residual (reducción de al menos 60 %)", ""]
    if not is_measured(met2):
        reason = (met2 or {}).get("reason") or "falta `experiment/results/residual-effort.json`"
        return lines + [f"MET-2 no medido: {reason}; el informe no declara el umbral.", ""]
    t3, baseline = met2["t3"], met2["baseline"]
    reduction = t3["reduction_percent"]
    lines += table(["Cifra", "Esfuerzo de T3", "Reducción frente al Baseline", "Estado"], [
        ["Cifra_Principal", f"{days(t3['principal'])} días-persona", pct(reduction["principal"]), "`medido`"],
        ["Cota conservadora (`parcial` al 100 %)", f"{days(t3['conservative'])} días-persona", pct(reduction["conservative"]),
         "`medido`"],
        ["Cota optimista (`parcial` al 0 %)", f"{days(t3['optimistic'])} días-persona", pct(reduction["optimistic"]),
         "`medido`"]])
    lines += [f"Esfuerzo del Baseline (`medido`): {days(baseline['effort_person_days'])} días-persona con la misma Rúbrica "
              f"({baseline['difference_with_proposal_range']} días-persona del rango del anteproyecto).", ""]
    verdict = "cumple" if t3["threshold_met_on_principal"] else "no cumple"
    lines += [f"MET-2 {verdict} el umbral de reducción de al menos 60 % (Cifra_Principal: {days(t3['principal'])} "
              f"días-persona; máximo {days(t3['threshold_max_person_days'])}). El umbral se evalúa solo sobre la "
              "Cifra_Principal.", ""]
    if t3["only_optimistic_reaches_threshold"]:
        lines += [t3["declaration"], ""]
    lowered = [gap for gap in t3["gaps"] if gap.get("downgrade_reason")]
    lines += [f"- {gap['id']}: `cerrada` pasa a `parcial`: {gap['downgrade_reason']}" for gap in lowered]
    return lines + ([""] if lowered else [])


# --- MET-3 ---------------------------------------------------------------------------------------
def baseline_met3_lines(met3: Mapping[str, Any]) -> List[str]:
    block = met3.get("baseline") or {}
    status = block.get("status")
    lines = ["### Baseline de MET-3", ""]
    procedure = (block.get("attempt") or {}).get("procedure", "no registrado")
    lines += ["El Baseline produce `serverless.yml` del Serverless Framework y no una Plantilla_SAM; el intento usa este "
              f"procedimiento de empaquetado: {procedure}.", ""]
    if status == "medido":
        base, t3 = block["rate"], met3["rate"]
        lines += [f"Tasa del Baseline (`medido`): {rate_text(base)}.", ""]
        difference = points(t3["percent"] - base["percent"])
        if base["percent"] == 0:
            lines += [f"Mejora relativa no definida (tasa comparable 0); diferencia: {difference}.".replace(
                "Mejora relativa no definida", "mejora relativa no definida"), ""]
        else:
            relative = (t3["percent"] - base["percent"]) / base["percent"] * 100
            lines += [f"Mejora relativa de T3 sobre el Baseline: mejora relativa de {pct(relative)} (diferencia: {difference}).", ""]
    elif status == "no aplicable":
        lines += ["Tasa del Baseline: `no aplicable` (no es un 0 %).", "",
                  sentence(f"Motivo exacto: {block.get('reason', 'no registrado')}"), ""]
        for item in (block.get("attempt") or {}).get("evidence", []):
            excerpt = str(item.get("output_excerpt") or "").strip()
            lines += [f"- Evidencia: comando `{item['command']}`, código de salida {item.get('exit_code', 'n/d')}, "
                      f"fecha {item['date']}. Salida" + (":" if excerpt else " vacía.")]
            if excerpt:
                lines += fenced(excerpt, "  ")
        lines += ["", "La mejora relativa no se calcula porque el Baseline no tiene una tasa medida.", ""]
    else:
        lines += [sentence(f"Tasa del Baseline: `no medido`: {block.get('reason', 'sin datos')}"), ""]
    return lines + ["El umbral de 80 % se evalúa solo sobre la tasa de T3.", ""]


def met3_section(met3: Optional[Dict], notes: Optional[str] = None, second: Optional[Dict] = None,
                 second_notes: Optional[str] = None) -> List[str]:
    """Sección de MET-3. Las notas de la medición (`deployability-notas.md`) se añaden tal cual al final, solo si MET-3
    está `medido`."""
    lines = ["## MET-3: desplegabilidad con `sam deploy` (umbral de más de 80 %)", ""]
    if met3 is None:
        return lines + ["MET-3 no medido: pendiente; se mide al final, tras congelar los Skills y con una autorización "
                        "de despliegue vigente; el informe no declara el umbral.", "", f"Falta: {MET3_MISSING}.", ""]
    if not is_measured(met3):
        return lines + [f"MET-3 no medido: {met3.get('reason', 'sin datos')}; el informe no declara el umbral.", "",
                        f"Falta: {MET3_MISSING}.", ""]
    if second is not None:
        lines += ["Hay dos mediciones de MET-3 sobre las mismas plantillas generadas por los Skills. Cada una se informa con sus "
                  "notas y ninguna se descarta; el informe no elige entre ellas.", "", "### Primera medición", ""]
    rows = [["Tasa de T3 (principal)", rate_text(met3["rate"]), "`medido`"]]
    for key, label in (("rate_excluding_container_image_templates", "Sin las plantillas que exigen imagen de contenedor"),
                       ("rate_excluding_external_causes", "Sensibilidad: sin fallas externas")):
        if key in met3:
            rows.append([label, rate_text(met3[key]), "`medido`"])
    lines += table(["Tasa", "Recursos desplegados", "Estado"], rows)
    threshold = met3.get("threshold_percent", 80)
    verdict = "cumple" if met3["rate"]["percent"] > threshold else "no cumple"
    lines += [f"MET-3 {verdict} el umbral de más de {threshold} % (tasa de T3: {rate_text(met3['rate'])}).", ""]
    if met3.get("external_failures"):
        lines += ["Fallas externas registradas: " + "; ".join(str(f) for f in met3["external_failures"]) + ".", ""]
    lines += baseline_met3_lines(met3)
    if notes and notes.strip():
        lines += notes.rstrip("\n").split("\n") + [""]
    if second is not None:
        lines += ["### Segunda medición", ""]
        if not is_measured(second):
            return lines + [f"Segunda medición no medido: {second.get('reason', 'sin datos')}; el informe no declara el umbral.", ""]
        rows2 = [["Tasa de T3 (principal)", rate_text(second["rate"]), "`medido`"]]
        for key, label in (("rate_excluding_container_image_templates", "Sin las plantillas que exigen imagen de contenedor"),
                           ("rate_excluding_external_causes", "Sensibilidad: sin fallas externas")):
            if key in second:
                rows2.append([label, rate_text(second[key]), "`medido`"])
        lines += table(["Tasa", "Recursos desplegados", "Estado"], rows2)
        threshold2 = second.get("threshold_percent", 80)
        verdict2 = "cumple" if second["rate"]["percent"] > threshold2 else "no cumple"
        lines += [f"MET-3 {verdict2} el umbral de más de {threshold2} % en la segunda medición (tasa de T3: {rate_text(second['rate'])}).", ""]
        if second.get("external_failures"):
            lines += ["Fallas externas registradas: " + "; ".join(str(f) for f in second["external_failures"]) + ".", ""]
        if second_notes and second_notes.strip():
            lines += second_notes.rstrip("\n").split("\n") + [""]
    return lines


# --- Tabla Baseline frente a T3 ------------------------------------------------------------------
def comparison_section(t3: Optional[Dict], baseline: Optional[Dict], met2: Optional[Dict], met3: Optional[Dict],
                       met3_second: Optional[Dict] = None) -> List[str]:
    rows = []
    summary = met1_summary(t3, baseline)
    if summary is not None and summary["status"] == figures.MEASURED:
        by_n = {row["n"]: row for row in summary["figures"]}
        rows.append(["MET-1 cobertura funcional (cifra comparable y principal)",
                     figures.format_coverage(by_n[2]["functional"]), figures.format_coverage(by_n[1]["functional"]),
                     "más de 85 % (25 de 29)", improvement_text(summary["improvement"], "cifra comparable 0", "endpoints"),
                     "medido"])
    else:
        rows.append(["MET-1 cobertura funcional", "no medido", "no medido", "más de 85 % (25 de 29)", "no definida", "no medido"])
    if is_measured(met2):
        reduction = met2["t3"]["reduction_percent"]["principal"]
        rows.append(["MET-2 esfuerzo residual (Cifra_Principal)", f"{days(met2['baseline']['effort_person_days'])} días-persona",
                     f"{days(met2['t3']['principal'])} días-persona", "reducción de al menos 60 %",
                     f"reducción de {pct(reduction)}", "medido"])
    else:
        rows.append(["MET-2 esfuerzo residual", "no medido", "no medido", "reducción de al menos 60 %", "no definida", "no medido"])
    if is_measured(met3):
        block = met3.get("baseline") or {}
        base_text = rate_text(block["rate"]) if block.get("status") == "medido" else block.get("status", "no medido")
        if block.get("status") == "medido" and block["rate"]["percent"] > 0:
            improvement = "mejora relativa de " + pct((met3["rate"]["percent"] - block["rate"]["percent"]) / block["rate"]["percent"] * 100)
        elif block.get("status") == "medido":
            improvement = "no definida (tasa comparable 0)"
        else:
            improvement = "no se calcula"
        t3_text = rate_text(met3["rate"])
        if is_measured(met3_second):
            t3_text = f"{t3_text} (medición 1); {rate_text(met3_second['rate'])} (medición 2)"
        rows.append(["MET-3 desplegabilidad", base_text, t3_text, "más de 80 %", improvement, "medido"])
    else:
        rows.append(["MET-3 desplegabilidad", "no medido", "no medido", "más de 80 %", "no definida", "no medido"])
    return ["## Baseline frente a T3", ""] + table(
        ["Métrica", "Baseline", "T3", "Umbral", "Mejora relativa", "Estado"], rows)


# --- Secciones fijas -----------------------------------------------------------------------------
def provenance_section(provenance: Optional[Mapping[str, Any]]) -> List[str]:
    lines = ["## Procedencia de los artefactos de T3", ""]
    if provenance is None:
        return lines + ["No disponible: falta `experiment/treatment-3/provenance.json` (se calcula con `build_provenance.py` "
                        "sobre la salida de la sesión de T3).", ""]
    artifacts = provenance.get("artifacts", [])
    origins = ("skill_script", "baseline_reused", "edited", "kiro_session")
    lines += table(["Origen", "Artefactos"], [[origin, str(sum(1 for a in artifacts if a["origin"] == origin))]
                                               for origin in origins])
    edited = [a for a in artifacts if a["origin"] == "edited"]
    if edited:
        lines += ["Archivos editados respecto del Baseline:", ""] + [
            f"- `{a['path']}`: SHA-256 del diff `{a.get('diff_sha256', 'n/d')}`, {a.get('diff_lines', 'n/d')} líneas" for a in edited] + [""]
    lines += ["<details><summary>Todos los artefactos</summary>", ""]
    lines += table(["Artefacto", "Origen", "Detalle"], [[f"`{a['path']}`", a["origin"], a.get("skill") or a.get("diff_sha256", "")]
                                                         for a in artifacts])
    return lines + ["</details>", ""]


def limitations_section() -> List[str]:
    items = ("Hay una ejecución por tratamiento: no hay repeticiones ni intervalos de confianza.",
             "Todo lo ejecutó un investigador, las sesiones y las mediciones.",
             "Baseline no re-ejecutado: se usa la salida del experimento preliminar de abril.",
             "Hay handlers de T3 reutilizados del Baseline: no prueban lo que generaron los Skills, y la procedencia por "
             "endpoint lo distingue.",
             "La verificación dinámica de MET-1 se hace con servicios de AWS simulados (S3, DynamoDB y SES).")
    return ["## Limitaciones", ""] + [f"- {item}" for item in items] + [""]


def claude_section() -> List[str]:
    return ["## Cifras de Claude", "",
            "El anteproyecto declara: Claude (Anthropic) logró " + CLAUDE_FACTS[0] + ", generó solo " + CLAUDE_FACTS[1]
            + " con código funcional y documentó " + CLAUDE_FACTS[2] + ". Ninguna cifra se modifica.", "",
            "Procedencia: el Informe_Claude (gap analysis de Claude, versión en Word, fechado 2026-04-16) está "
            + CLAUDE_FACTS[6] + ". Registra " + CLAUDE_FACTS[3] + " y una estimación de \"" + CLAUDE_FACTS[4]
            + "\". El modelo, " + CLAUDE_FACTS[5] + ", es un dato declarado por el investigador, sin confirmación en archivo. "
            "El repositorio no concilia el 18 % del anteproyecto con el 13,8 % del informe ni los 78 gaps con las 18 "
            "brechas detalladas; la relación de sus brechas con las de Kiro está en la Tabla_Equivalencias "
            "(`experiment/claude_gap_equivalences.md`).", ""]


def complementary_section(values: Optional[Mapping[str, Any]]) -> List[str]:
    names = (("duration_minutes", "Tiempo de la sesión (minutos)"), ("manual_interventions", "Intervenciones manuales"),
             ("anti_patterns_detected", "Anti-patrones detectados"), ("documentation_pages", "Páginas de documentación"))
    rows = [[label, str(values[key]) if values and key in values else "no medido"] for key, label in names]
    return ["## Métricas complementarias", "",
            "Las métricas de `EXPERIMENT_DESIGN.md` que MET-1 a MET-3 no incluyen son complementarias y no son criterio de "
            "cumplimiento.", ""] + table(["Métrica", "Valor"], rows)


def kiro_version(session_record: Optional[str]) -> str:
    """Versión de Kiro IDE del registro de la sesión: sin el marcador de lista ni la etiqueta `Kiro IDE:` si la línea los trae."""
    if not session_record:
        return "no registrada"
    match = re.search(r"^##\s+Versi[oó]n de Kiro\s*\n+\s*([^\n]+)", session_record, re.MULTILINE)
    value = re.sub(r"^(?:[-*]\s+)?(?:Kiro IDE:\s*)?", "", match.group(1).strip(), flags=re.IGNORECASE).strip() if match else ""
    return value if value and "PENDIENTE" not in value else "no registrada"


def join_labels(labels: List[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " y " + labels[-1]


def run_groups(measurements: List[Any]) -> List[Any]:
    """Agrupa las mediciones que comparten el mismo bloque `run`; devuelve `[(etiquetas, run)]` en orden de aparición."""
    groups: List[Any] = []
    for label, block in measurements:
        run = (block or {}).get("run")
        if not run:
            continue
        for labels, known in groups:
            if known == run:
                labels.append(label)
                break
        else:
            groups.append(([label], run))
    return groups


def run_lines(run: Mapping[str, Any]) -> List[str]:
    tools = run.get("tools") or {}
    docker = tools.get("docker") or {}
    show = lambda value: value or "no registrada en el resultado"
    return [f"- Commit evaluado: {run['commit']}", f"- Fecha: {run['date']}", f"- Python: {show(run.get('python'))}",
            f"- cfn-lint: {show(tools.get('cfn-lint'))}", f"- SAM CLI: {show(tools.get('sam'))}",
            f"- AWS CLI: {show(tools.get('aws'))}", f"- Docker (cliente): {show(docker.get('client'))}",
            f"- Docker (motor): {show(docker.get('engine'))}",
            f"- Imagen de PostgreSQL_Prueba: {show(run.get('postgres_image'))}"]


def has_unrecorded_tool(run: Mapping[str, Any]) -> bool:
    tools = run.get("tools") or {}
    docker = tools.get("docker") or {}
    return not all((tools.get("cfn-lint"), tools.get("sam"), tools.get("aws"), docker.get("client"), docker.get("engine")))


def versions_section(measurements: List[Any], session_record: Optional[str], notes_included: bool = False) -> List[str]:
    """Versiones y commit de cada medición (`[(etiqueta, bloque del resultado)]`). Cada medición se hizo en su propio
    commit: no se muestra el de una como si fuera el de todas. Si MET-3 dejó una herramienta sin registrar y las notas de la
    medición están en el informe, se remite a ellas."""
    lines = ["## Versiones", ""]
    groups = run_groups(measurements)
    if groups:
        lines += ["Cada medición registra su propio commit, fecha y herramientas; las que comparten el mismo registro se "
                  "agrupan.", ""]
        for labels, run in groups:
            lines += [f"### Medición de {join_labels(labels)}", ""] + run_lines(run)
            if notes_included and "MET-3" in labels and has_unrecorded_tool(run):
                lines += ["- Las versiones que este registro no guardó, si se comprobaron, constan en «Notas de la medición» "
                          "de MET-3."]
            lines += [""]
        without = [label for label, block in measurements if not (block or {}).get("run")]
        if without:
            lines += [f"Sin versiones registradas (no hay resultados): {', '.join(without)}.", ""]
    else:
        lines += ["- Commit evaluado y versiones de las herramientas: no disponibles (no hay resultados medidos).", ""]
    return lines + ["### Sesión de T3", "", f"- Kiro IDE: {kiro_version(session_record)}", ""]


# --- Informe -------------------------------------------------------------------------------------
def build_report(results: Mapping[str, Any]) -> str:
    t3, baseline = results.get("met1_t3"), results.get("met1_baseline")
    met2, met3 = results.get("met2"), results.get("met3")
    second = results.get("met3_second")
    measurements = [("MET-1 (T3)", t3), ("MET-1 (Baseline)", baseline), ("MET-2", met2), ("MET-3", met3)]
    if second is not None:
        measurements.append(("MET-3 (segunda medición)", second))
    notes_included = is_measured(met3) and bool(((results.get("met3_notes") or "") + (results.get("met3_second_notes") or "")).strip())
    lines = ["# Informe de evaluación: Baseline frente a T3", "",
             "Cada valor lleva la etiqueta `medido` o `no medido` (y `no aplicable` solo para el Baseline de MET-3); "
             "ningún valor se estima. El informe no declara un umbral que la medición no respalda.", ""]
    for part in (comparison_section(t3, baseline, met2, met3, second), met1_section(t3, baseline), met2_section(met2),
                 met3_section(met3, results.get("met3_notes"), second, results.get("met3_second_notes")),
                 provenance_section(results.get("provenance")),
                 limitations_section(), claude_section(), complementary_section(results.get("complementary")),
                 versions_section(measurements, results.get("session_record"), notes_included)):
        lines += part
    return "\n".join(lines).rstrip("\n") + "\n"


def _load(path: Path) -> Optional[Dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def load_results(results_dir: Path = RESULTS_DIR, treatment_dir: Path = TREATMENT_DIR) -> Dict[str, Any]:
    record = Path(treatment_dir) / "SESSION_RECORD.md"
    notes = Path(results_dir) / "deployability-notas.md"
    second_notes = Path(results_dir) / "deployability-pasada-2-notas.md"
    return {"met1_t3": _load(Path(results_dir) / "functional-coverage-t3.json"),
            "met1_baseline": _load(Path(results_dir) / "functional-coverage-baseline.json"),
            "met2": _load(Path(results_dir) / "residual-effort.json"),
            "met3": _load(Path(results_dir) / "deployability.json"),
            "provenance": _load(Path(treatment_dir) / "provenance.json"),
            "complementary": _load(Path(results_dir) / "complementary-metrics.json"),
            "session_record": record.read_text(encoding="utf-8") if record.is_file() else None,
            "met3_notes": notes.read_text(encoding="utf-8") if notes.is_file() else None,
            "met3_second": _load(Path(results_dir) / "deployability-pasada-2.json"),
            "met3_second_notes": second_notes.read_text(encoding="utf-8") if second_notes.is_file() else None}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--treatment-dir", type=Path, default=TREATMENT_DIR)
    parser.add_argument("--output", type=Path, default=REPORT_FILE)
    args = parser.parse_args(argv)
    text = build_report(load_results(args.results_dir, args.treatment_dir))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print(f"Informe escrito en {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())