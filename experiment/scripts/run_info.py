"""
Utilidades comunes de los medidores de la evaluacion (tarea 22.1; R22.20, R23.7, R27.3). Solo biblioteca estandar.

  run_block()      bloque `run` que lleva todo resultado: hash del commit, fecha, versiones de Python, cfn-lint, SAM CLI
                   (o `null`), AWS CLI (o `null`), cliente y motor de Docker (el motor es `null` si `docker ps` falla) e
                   imagen de PostgreSQL_Prueba;
  estados          `medido`, `estimado`, `no medido` y `no aplicable`. Este diseno NO usa `estimado` (ninguna cifra se
                   estima: sin medicion el resultado es `no medido`) y `no aplicable` solo lo usa MET-3 del Baseline
                   cuando el intento no es factible (R22.20);
  validate_result  los problemas de un resultado: sin `run` falla; `no medido` exige `reason`; `no aplicable` exige
                   `reason` y la evidencia del intento (comando, salida y fecha) y no admite `percent`;
  write_result     escribe el resultado en UTF-8 sin BOM, con LF, sangria de 2 espacios y las claves en el orden de los
                   ejemplos de "Data Models" del diseno; se niega a escribir un resultado invalido.
"""
import datetime
import json
import platform
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

REPO = Path(__file__).resolve().parents[2]
POSTGRES_MODULE = REPO / "skills" / "_test_support" / "postgres.py"

MEDIDO, ESTIMADO, NO_MEDIDO, NO_APLICABLE = "medido", "estimado", "no medido", "no aplicable"
STATUSES = (MEDIDO, ESTIMADO, NO_MEDIDO, NO_APLICABLE)
#: Los que este diseno admite en un resultado (`estimado` existe como nombre, pero no se usa).
USED_STATUSES = (MEDIDO, NO_MEDIDO, NO_APLICABLE)

#: Orden de las claves de primer nivel (el de los ejemplos de "Data Models"); las demas siguen, en su orden.
TOP_LEVEL_ORDER = (
    "run", "metric", "treatment", "status", "reason", "monolith_manifest_sha256", "postgres_image", "rule",
    "corrections", "rubric", "authorization", "plan_sha256", "cost_estimate_usd", "total_endpoints", "threshold",
    "threshold_percent", "threshold_min_endpoints", "threshold_applies_to", "runs", "figures",
    "threshold_met_on_principal", "improvement", "baseline_common_ge_t3", "stacks", "rate",
    "rate_excluding_external_causes", "rate_excluding_container_image_templates", "external_failures",
    "phases_not_deployed", "cleanup", "baseline", "t3", "gaps",
)

Runner = Callable[[List[str]], Optional[str]]


def run_tool(command: List[str], timeout: int = 30) -> Optional[str]:
    """Salida de una herramienta externa si termina con codigo 0; `None` si falta, falla o no responde a tiempo."""
    try:
        proc = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return (proc.stdout + proc.stderr) if proc.returncode == 0 else None


def _version(text: Optional[str]) -> Optional[str]:
    match = re.search(r"\d+(?:\.\d+)+", text or "")
    return match.group(0) if match else None


def postgres_image(path: Path = POSTGRES_MODULE) -> str:
    """Imagen de PostgreSQL_Prueba, leida de la constante `POSTGRES_IMAGE` de los fixtures (una sola fuente)."""
    match = re.search(r'^POSTGRES_IMAGE\s*=\s*"([^"]+)"', path.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise RuntimeError(f"no se encontro POSTGRES_IMAGE en {path}")
    return match.group(1)


def run_block(runner: Runner = run_tool, repo: Path = REPO, today: Optional[datetime.date] = None) -> Dict[str, Any]:
    """Bloque `run` de un resultado de evaluacion (R23.7)."""
    commit = (runner(["git", "-C", str(repo), "rev-parse", "HEAD"]) or "").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError("no se pudo obtener el hash del commit (hace falta git y un clon del repositorio)")
    engine = None
    if runner(["docker", "ps"]) is not None:
        engine = (runner(["docker", "version", "--format", "{{.Server.Version}}"]) or "").strip() or "sin version"
    return {
        "commit": commit,
        "date": (today or datetime.date.today()).isoformat(),
        "python": platform.python_version(),
        "tools": {
            "cfn-lint": _version(runner(["cfn-lint", "--version"])),
            "sam": _version(runner(["sam", "--version"])),
            "aws": _version(runner(["aws", "--version"])),
            "docker": {"client": _version(runner(["docker", "--version"])), "engine": engine},
        },
        "postgres_image": postgres_image(),
    }


# --- Validacion --------------------------------------------------------------------------------

def validate_run(run: Any) -> List[str]:
    if not isinstance(run, dict):
        return ["falta el bloque `run`"]
    problems = []
    if not re.fullmatch(r"[0-9a-f]{40}", str(run.get("commit", ""))):
        problems.append("`run.commit` debe ser el hash completo del commit")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(run.get("date", ""))):
        problems.append("`run.date` debe tener la forma AAAA-MM-DD")
    if not run.get("python"):
        problems.append("falta `run.python`")
    tools = run.get("tools")
    if not isinstance(tools, dict) or not {"cfn-lint", "sam", "aws", "docker"} <= set(tools):
        problems.append("`run.tools` debe tener cfn-lint, sam, aws y docker (con `null` si faltan)")
    elif not isinstance(tools["docker"], dict) or not {"client", "engine"} <= set(tools["docker"]):
        problems.append("`run.tools.docker` debe tener `client` y `engine` (`engine` es `null` si `docker ps` falla)")
    if not re.fullmatch(r"postgres:\S+", str(run.get("postgres_image", ""))):
        problems.append("falta `run.postgres_image` (imagen de PostgreSQL_Prueba)")
    return problems


def _evidence_problems(evidence: Any) -> List[str]:
    if not isinstance(evidence, list) or not evidence:
        return ["`no aplicable` exige la evidencia del intento (`attempt.evidence`: comando, salida y fecha)"]
    problems = []
    for index, item in enumerate(evidence):
        for field in ("command", "output_excerpt", "date"):
            if not isinstance(item, dict) or not str(item.get(field, "")).strip():
                problems.append(f"la evidencia {index + 1} no tiene `{field}`")
    return problems


def validate_status_block(block: Dict[str, Any], where: str = "") -> List[str]:
    """Problemas del estado de una metrica (o del bloque `baseline` de MET-3)."""
    prefix = f"{where}: " if where else ""
    status = block.get("status")
    if status == ESTIMADO:
        return [f"{prefix}el estado `estimado` no se usa: sin medicion el resultado es `no medido`"]
    if status not in USED_STATUSES:
        return [f"{prefix}`status` debe ser uno de {list(USED_STATUSES)} y es {status!r}"]
    problems = []
    if status in (NO_MEDIDO, NO_APLICABLE) and not str(block.get("reason", "")).strip():
        problems.append(f"{prefix}`{status}` exige `reason`")
    if status == NO_MEDIDO and any(key in block for key in ("functional", "percent")):
        problems.append(f"{prefix}`no medido` no lleva `functional` ni `percent`")
    if status == NO_APLICABLE:
        problems += [prefix + p for p in _evidence_problems((block.get("attempt") or {}).get("evidence"))]
        problems += [f"{prefix}`no aplicable` no admite `{key}` (nunca se informa como 0 %)"
                     for key in ("percent", "rate", "improvement") if key in block]
    return problems


def validate_result(payload: Dict[str, Any]) -> List[str]:
    """Problemas de un resultado de evaluacion: `run`, estado y, si lo hay, el bloque `baseline` de MET-3."""
    problems = validate_run(payload.get("run"))
    problems += validate_status_block(payload)
    if isinstance(payload.get("baseline"), dict) and payload.get("metric") != "MET-2":
        problems += validate_status_block(payload["baseline"], "baseline")
    for index, entry in enumerate(payload.get("runs") or []):
        if isinstance(entry, dict) and "status" in entry:
            problems += validate_status_block(entry, f"runs[{index}]")
    return problems


# --- Escritura ---------------------------------------------------------------------------------

def ordered(payload: Dict[str, Any]) -> Dict[str, Any]:
    known = [key for key in TOP_LEVEL_ORDER if key in payload]
    rest = [key for key in payload if key not in TOP_LEVEL_ORDER]
    return {key: payload[key] for key in known + rest}


def write_result(path: Path, payload: Dict[str, Any]) -> None:
    """Escribe un resultado valido: UTF-8 sin BOM, LF, sangria de 2 espacios y claves en el orden de "Data Models"."""
    problems = validate_result(payload)
    if problems:
        raise ValueError("resultado invalido, no se escribe: " + "; ".join(problems))
    text = json.dumps(ordered(payload), ensure_ascii=False, indent=2) + "\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))