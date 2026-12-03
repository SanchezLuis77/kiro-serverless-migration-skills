"""Constantes y ayudantes de las pruebas del Skill 04 (nombre único para evitar choques de módulo)."""
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = SCRIPTS_DIR.parent.parent
REPO = SKILLS_DIR.parent
GENERATOR = SCRIPTS_DIR / "generate_uploads.py"
MANIFEST = REPO / "monolith" / "migration-manifest.json"

BUCKET = "uploads-test-bucket"
DEFAULT_ORIGINS = ["https://localhost:3000", "https://tu-app.com"]


def run_generator(manifest: Path, output: Path, *extra: str) -> subprocess.CompletedProcess:
    args = list(extra)
    if "--bucket-name" not in args:
        args += ["--bucket-name", BUCKET]
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--manifest", str(manifest), "--output", str(output), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO),
    )
