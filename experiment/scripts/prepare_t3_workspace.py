#!/usr/bin/env python3
"""
Prepara la copia limpia del Monolito_Referencia para la sesion T3 (tarea 21.1; R20.5, R23.4; OE4, FAS-4).

T3 es una sesion REAL de Kiro IDE con los cinco Skills instalados en `.kiro/skills/` (decision P-11): este script
solo deja listo el espacio de trabajo; no ejecuta ningun Skill ni sustituye la sesion.

Crea `experiment/treatment-3/session-workspace/` (o la ruta de `--output`) con:

  monolith/        copia de `monolith/` sin la salida del Baseline (`serverless_taller/`), sin el manifiesto
                   (`migration-manifest*.json`, que es la salida del Skill 01), sin bases `*.db` ni `__pycache__`;
  .kiro/skills/    los cinco Skills tal como estan en la etiqueta `skills-freeze-v1.0` (`git archive`), sin
                   `.hypothesis` ni `__pycache__`;
  T3_PROMPT.md     el prompt que recibio el Baseline, copiado de `experiment/EXPERIMENT_DESIGN.md` y verificado con
                   el SHA-256 que ese documento registra: ambos tratamientos reciben la misma instruccion.

El espacio de trabajo no se sobrescribe si ya existe (puede contener la sesion): hace falta `--force`.

Uso:
    python experiment/scripts/prepare_t3_workspace.py
    python experiment/scripts/prepare_t3_workspace.py --output <carpeta> --ref skills-freeze-v1.0

Codigos de salida: 0 listo; 1 el espacio de trabajo ya existe o falta algo; 2 la etiqueta no existe.
"""
import argparse
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tarfile
import unicodedata
from pathlib import Path
from typing import Dict, List

REPO = Path(__file__).resolve().parents[2]
DESIGN = REPO / "experiment" / "EXPERIMENT_DESIGN.md"
DEFAULT_REF = "skills-freeze-v1.0"
DEFAULT_OUTPUT = REPO / "experiment" / "treatment-3" / "session-workspace"

#: Lo que no se copia del monolito: salida del Baseline, salida del Skill 01 y archivos locales.
MONOLITH_IGNORE = ("serverless_taller", "migration-manifest*.json", "*.db", "__pycache__", ".pytest_cache")
#: Carpetas que no se instalan con los Skills.
SKILL_EXCLUDED_PARTS = frozenset({".hypothesis", "__pycache__"})

PROMPT_START = "me gustaria transformar la aplicacion a una arquitectura serverless"
PROMPT_HASH_RE = re.compile(r"SHA-256 del prompt[^`]*`([0-9a-f]{64})`")


class T3Error(Exception):
    """Un problema que impide preparar el espacio de trabajo; el mensaje dice que hacer."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# --- Prompt del Baseline ----------------------------------------------------------------------

def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text.replace("`", "").replace("*", "")).strip().lower()


def _fenced_blocks(text: str) -> List[str]:
    blocks, current, in_fence = [], [], False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.lstrip().startswith("```"):
            if in_fence:
                blocks.append("\n".join(current))
                current = []
            in_fence = not in_fence
        elif in_fence:
            current.append(line)
    return blocks


def baseline_prompt(design_text: str) -> str:
    """Prompt exacto del experimento preliminar con Kiro, verificado con el SHA-256 que registra el documento."""
    blocks = [b for b in _fenced_blocks(design_text) if _norm(b).startswith(PROMPT_START)]
    if len(blocks) != 1:
        raise T3Error(f"EXPERIMENT_DESIGN.md debe tener exactamente un bloque con el prompt del Baseline y tiene {len(blocks)}")
    recorded = PROMPT_HASH_RE.search(design_text)
    if not recorded:
        raise T3Error("EXPERIMENT_DESIGN.md no registra el SHA-256 del prompt del Baseline")
    if hashlib.sha256(blocks[0].encode("utf-8")).hexdigest() != recorded.group(1):
        raise T3Error("el prompt de EXPERIMENT_DESIGN.md no coincide con el SHA-256 que el mismo documento registra")
    return blocks[0]


# --- git ---------------------------------------------------------------------------------------

def _git(repo: Path, *args: str) -> bytes:
    try:
        proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True)
    except FileNotFoundError:
        raise T3Error("no se encontro `git` en el PATH")
    if proc.returncode != 0:
        raise T3Error(f"git {' '.join(args)} fallo: {proc.stderr.decode('utf-8', 'replace').strip()}", 2)
    return proc.stdout


def resolve_commit(repo: Path, ref: str) -> str:
    try:
        return _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").decode().strip()
    except T3Error:
        raise T3Error(f"la etiqueta o referencia `{ref}` no existe en este repositorio; si es la etiqueta de "
                      f"congelacion, ejecuta `git fetch --tags` o clona con las etiquetas", 2)


def skill_folders(repo: Path, ref: str) -> List[str]:
    out = _git(repo, "ls-tree", "--name-only", ref, "skills/").decode("utf-8")
    names = sorted(Path(line).name for line in out.splitlines() if Path(line).name.startswith("skill-0"))
    if len(names) != 5:
        raise T3Error(f"`{ref}` debe tener exactamente cinco carpetas `skills/skill-0N-*` y tiene {len(names)}")
    return names


def is_excluded(parts) -> bool:
    return any(part in SKILL_EXCLUDED_PARTS for part in parts)


def install_skills(repo: Path, ref: str, destination: Path) -> List[str]:
    """Extrae los cinco Skills de `ref` en `destination` (`.kiro/skills/`), sin `.hypothesis` ni `__pycache__`."""
    names = skill_folders(repo, ref)
    archive = _git(repo, "archive", "--format=tar", ref, "--", *[f"skills/{name}" for name in names])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts[1:]            # sin el prefijo `skills/`
            if not parts or is_excluded(parts):
                continue
            target = destination.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())
    return names


# --- Copia del monolito y resumen ---------------------------------------------------------------

def tree_digest(root: Path) -> str:
    """SHA-256 de la lista ordenada de (ruta relativa, SHA-256 del contenido) de todos los archivos bajo `root`."""
    digest = hashlib.sha256()
    for path in sorted(p for p in Path(root).rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def prepare(output: Path, ref: str = DEFAULT_REF, repo: Path = REPO, force: bool = False) -> Dict[str, object]:
    output = Path(output)
    prompt = baseline_prompt(DESIGN.read_text(encoding="utf-8"))
    commit = resolve_commit(repo, ref)
    if output.exists() and any(output.iterdir()):
        if not force:
            raise T3Error(f"{output} ya existe y no esta vacio: puede contener la sesion T3; usa --force solo si quieres rehacerlo")
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copytree(repo / "monolith", output / "monolith", ignore=shutil.ignore_patterns(*MONOLITH_IGNORE))
    skills = install_skills(repo, ref, output / ".kiro" / "skills")
    (output / "T3_PROMPT.md").write_bytes(prompt.encode("utf-8"))
    return {
        "ref": ref,
        "commit": commit,
        "skills": skills,
        "app_digest": tree_digest(output / "monolith" / "app"),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "output": str(output),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prepara la copia limpia del Monolito_Referencia para la sesion T3.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="carpeta de la sesion (por defecto experiment/treatment-3/session-workspace)")
    parser.add_argument("--ref", default=DEFAULT_REF, help=f"etiqueta o referencia de la que se instalan los Skills (por defecto {DEFAULT_REF})")
    parser.add_argument("--force", action="store_true", help="reemplaza el espacio de trabajo si ya existe")
    args = parser.parse_args(argv)
    try:
        summary = prepare(args.output, args.ref, REPO, args.force)
    except T3Error as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.code
    print(f"Espacio de trabajo listo: {summary['output']}")
    print(f"  Skills instalados desde {summary['ref']} ({str(summary['commit'])[:7]}): {', '.join(summary['skills'])}")
    print(f"  SHA-256 de monolith/app: {summary['app_digest']}")
    print(f"  SHA-256 del prompt:      {summary['prompt_sha256']}")
    print("Siguiente paso (acciones tuyas): abre esa carpeta en Kiro IDE, anota la version de Kiro, pega el contenido de")
    print("T3_PROMPT.md y deja que Kiro use los Skills. No ejecutes los scripts a mano: la sesion debe ser de Kiro.")
    return 0


if __name__ == "__main__":
    sys.exit(main())