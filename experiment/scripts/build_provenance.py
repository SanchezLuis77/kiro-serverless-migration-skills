"""Procedencia de cada artefacto de T3 (tarea 21.3; E6; R20.10, R23.3).

    python experiment/scripts/build_provenance.py

Escribe `experiment/treatment-3/provenance.json`: para cada archivo de T3, su origen:

* `skill_script`: su contenido coincide con el que produce el script del Skill sobre el mismo manifiesto. La referencia se
  regenera ejecutando los cinco Skills de la propia sesion (`session-workspace/.kiro/skills`) con los mismos comandos sobre
  el monolito limpio. Se ignoran los saltos de linea y los campos de fecha de generacion (`Fecha de generacion:`,
  `analyzed_at`) y la ruta absoluta del monolito (`monolith_path`), que cambian en cada ejecucion o equipo.
* `baseline_reused`: coincide con el archivo del Baseline (`monolith/serverless_taller/`).
* `edited`: existe en el Baseline pero cambio; incluye `baseline_sha256`, `diff_sha256` y `diff_lines`.
* `kiro_session`: cualquier otro archivo declarado en `SESSION_RECORD.md` (si Kiro cambio un archivo que un Skill habia
  producido, tambien lo es y lleva `differs_from_skill_output`).

Un archivo de T3 que `SESSION_RECORD.md` no declara es un error, no un origen inventado. Los handlers de T3 son los que se
miden en MET-1 (`--handlers-root`); la sesion de T3 no produjo ninguno, asi que son los del Baseline.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
T3_DIR = REPO / "experiment" / "treatment-3"
BASELINE_ROOT = REPO / "monolith" / "serverless_taller"
SKILL_BY_FOLDER = {"persistence": "skill-02-persistence", "strangler": "skill-03-strangler",
                   "uploads": "skill-04-uploads", "validation": "skill-05-validator",
                   "operations": "skill-05-validator", "observability": "skill-05-validator"}
MANIFEST_PATH = "output/migration-manifest.json"
#: Documentos de evidencia que se guardan junto a la salida pero no son archivos que produjo la sesion.
EVIDENCE_FILES = {"session-files/chat-sesion-t3.md"}
TIMESTAMP_LINE = re.compile(r"^Fecha de generaci[oó]n:.*$", re.MULTILINE)
#: Campos que dependen de la ejecucion o del equipo, no del contenido: fecha de analisis o generacion y ruta absoluta del monolito.
VOLATILE_KEYS = {"analyzed_at", "generated_at", "monolith_path"}
COMMANDS = (
    ("skill-01-analyzer", "analyze_monolith.py", lambda ws: ["--path", str(ws / "monolith")]),
    ("skill-02-persistence", "generate_persistence.py",
     lambda ws: ["--manifest", str(ws / "monolith" / "migration-manifest.json"), "--monolith", str(ws / "monolith")]),
    ("skill-03-strangler", "generate_strangler.py", lambda ws: ["--manifest", str(ws / "monolith" / "migration-manifest.json")]),
    ("skill-04-uploads", "generate_uploads.py", lambda ws: ["--manifest", str(ws / "monolith" / "migration-manifest.json")]),
    ("skill-05-validator", "validate_infrastructure.py",
     lambda ws: ["--manifest", str(ws / "monolith" / "migration-manifest.json"), "--generate", "all"]),
)


class ProvenanceError(Exception):
    """La procedencia no se puede establecer sin inventar un origen."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _strip_volatile(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _strip_volatile(item) for key, item in value.items() if key not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [_strip_volatile(item) for item in value]
    return value


def normalized(path: Path) -> bytes:
    """Contenido comparable: LF, sin fechas de generacion."""
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    if Path(path).suffix == ".json":
        try:
            return json.dumps(_strip_volatile(json.loads(data.decode("utf-8"))), sort_keys=True).encode("utf-8")
        except ValueError:
            return data
    return TIMESTAMP_LINE.sub("Fecha de generación:", data.decode("utf-8", errors="replace")).encode("utf-8")


# --- Registro de la sesion -----------------------------------------------------------------------
def declared_files(record_text: str) -> List[str]:
    """Rutas (relativas a `session-workspace/`) de la seccion `## Archivos producidos` de `SESSION_RECORD.md`."""
    match = re.search(r"^##\s+Archivos producidos\s*$(.*?)(?=^##\s|\Z)", record_text.replace("\r\n", "\n"),
                      re.MULTILINE | re.DOTALL)
    if match is None:
        raise ProvenanceError("SESSION_RECORD.md no tiene la seccion `Archivos producidos`")
    return re.findall(r"^\s*-\s+`([^`]+)`\s*$", match.group(1), re.MULTILINE)


def treatment_path(session_relative: str) -> str:
    """Ruta del archivo dentro de `experiment/treatment-3/` a partir de su ruta en `session-workspace/`."""
    path = session_relative.replace("\\", "/")
    if path.startswith("serverless-output/"):
        return "output/" + path[len("serverless-output/"):]
    if path == "monolith/migration-manifest.json":
        return MANIFEST_PATH
    if "/" not in path:
        return "session-files/" + path
    raise ProvenanceError(f"no se sabe donde archivar {session_relative}: solo se archivan `serverless-output/`, el "
                          "manifiesto y los archivos de la raiz de la sesion")


def skill_for(path: str) -> Optional[str]:
    if path == MANIFEST_PATH:
        return "skill-01-analyzer"
    parts = path.split("/")
    return SKILL_BY_FOLDER.get(parts[1]) if len(parts) > 2 and parts[0] == "output" else None


# --- Clasificacion -------------------------------------------------------------------------------
def _diff(baseline: Path, current: Path, relative: str) -> Dict[str, Any]:
    old = baseline.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n")
    new = current.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n").split("\n")
    lines = list(difflib.unified_diff(old, new, f"a/{relative}", f"b/{relative}", lineterm=""))
    return {"baseline_sha256": sha256_text(baseline.read_bytes().decode("utf-8", errors="replace")),
            "diff_sha256": hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest(),
            "diff_lines": sum(1 for line in lines if line[:1] in "+-" and line[:3] not in ("+++", "---"))}


def handler_files(root: Path) -> List[str]:
    root = Path(root)
    found = [p for pattern in ("functions/**/*.py", "shared/*.py") for p in root.glob(pattern) if p.is_file()
             and "__pycache__" not in p.parts]
    return sorted(p.relative_to(root).as_posix() for p in found)


def build_provenance(*, t3_dir: Path, reference_dir: Path, baseline_root: Path, handlers_root: Path, record_text: str,
                     commit: str) -> Dict[str, Any]:
    t3_dir, reference_dir = Path(t3_dir), Path(reference_dir)
    artifacts: Dict[str, Dict[str, Any]] = {}
    for session_path in declared_files(record_text):
        path = treatment_path(session_path)
        current = t3_dir / path
        if not current.is_file():
            raise ProvenanceError(f"{path} esta declarado en SESSION_RECORD.md pero no existe en {t3_dir}")
        reference = reference_dir / path
        item: Dict[str, Any] = {"path": path}
        if reference.is_file() and normalized(reference) == normalized(current):
            item["origin"] = "skill_script"
            item["skill"] = skill_for(path)
        else:
            item["origin"] = "kiro_session"
            if reference.is_file():
                item["differs_from_skill_output"] = True
        artifacts[path] = item
    for folder in ("output", "session-files"):
        for file in sorted((t3_dir / folder).rglob("*")) if (t3_dir / folder).is_dir() else []:
            relative = file.relative_to(t3_dir).as_posix()
            if file.is_file() and "__pycache__" not in file.parts and relative not in artifacts and relative not in EVIDENCE_FILES:
                raise ProvenanceError(f"{relative} esta en T3 pero SESSION_RECORD.md no lo declara")
    for relative in handler_files(handlers_root):
        current, baseline = Path(handlers_root) / relative, Path(baseline_root) / relative
        if not baseline.is_file():
            raise ProvenanceError(f"el handler {relative} no existe en el Baseline y la sesion no lo declara")
        if normalized(current) == normalized(baseline):
            artifacts[relative] = {"path": relative, "origin": "baseline_reused",
                                   "note": "la sesion de T3 no produjo este archivo; se usa el del Baseline"}
        else:
            artifacts[relative] = {"path": relative, "origin": "edited", **_diff(baseline, current, relative)}
    return {"commit": commit, "artifacts": [artifacts[key] for key in sorted(artifacts)]}


# --- Referencia: los Skills de la sesion sobre el monolito limpio ----------------------------------
def run_reference(session_workspace: Path, work: Path) -> Path:
    """Ejecuta los cinco comandos de la sesion en una copia limpia y devuelve la salida con la disposicion de T3."""
    session_workspace, work = Path(session_workspace), Path(work)
    workspace = work / "session-workspace"
    shutil.copytree(session_workspace / ".kiro", workspace / ".kiro", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(session_workspace / "monolith", workspace / "monolith",
                    ignore=shutil.ignore_patterns("__pycache__", "migration-manifest.json"))
    environment = {key: value for key, value in os.environ.items() if key not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    for skill, script, arguments in COMMANDS:
        command = [sys.executable, str(workspace / ".kiro" / "skills" / skill / "scripts" / script), *arguments(workspace)]
        done = subprocess.run(command, cwd=str(workspace), capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=environment, timeout=900)
        if done.returncode != 0:
            raise ProvenanceError(f"{skill} termino con codigo {done.returncode}: {(done.stdout + done.stderr)[-400:]}")
    reference = work / "reference"
    shutil.copytree(workspace / "serverless-output", reference / "output", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(workspace / "monolith" / "migration-manifest.json", reference / MANIFEST_PATH)
    return reference


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--t3-dir", type=Path, default=T3_DIR)
    parser.add_argument("--session-workspace", type=Path, help="por defecto, <t3-dir>/session-workspace")
    parser.add_argument("--reference-dir", type=Path, help="salida de referencia ya generada (si falta, se regenera)")
    parser.add_argument("--baseline-root", type=Path, default=BASELINE_ROOT)
    parser.add_argument("--handlers-root", type=Path, help="handlers que se miden en MET-1 (por defecto, los del Baseline)")
    parser.add_argument("--commit", help="por defecto, HEAD")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    commit = args.commit or subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ProvenanceError("hace falta el hash completo del commit")
    record = (args.t3_dir / "SESSION_RECORD.md").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="provenance-") as work:
        reference = args.reference_dir or run_reference(args.session_workspace or args.t3_dir / "session-workspace", Path(work))
        document = build_provenance(t3_dir=args.t3_dir, reference_dir=reference, baseline_root=args.baseline_root,
                                    handlers_root=args.handlers_root or args.baseline_root, record_text=record, commit=commit)
    output = args.output or args.t3_dir / "provenance.json"
    with open(output, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(document, ensure_ascii=False, indent=2) + "\n")
    counts: Dict[str, int] = {}
    for item in document["artifacts"]:
        counts[item["origin"]] = counts.get(item["origin"], 0) + 1
    print(f"Procedencia escrita en {output}: " + ", ".join(f"{origin} {number}" for origin, number in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())