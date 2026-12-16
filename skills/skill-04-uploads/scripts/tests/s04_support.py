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
# Valor por defecto de `--allowed-origins`: localhost y un dominio reservado (RFC 2606), nunca un
# dominio que alguien pueda registrar (decisión 7 de «Hallazgos sin fila» de ITERACION_SKILL_04.md).
DEFAULT_ORIGINS = ["https://localhost:3000", "https://example.com"]


def _run(manifest: Path, output: Path, args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--manifest", str(manifest), "--output", str(output), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(REPO),
    )


def run_generator(manifest: Path, output: Path, *extra: str) -> subprocess.CompletedProcess:
    """Ejecuta el generador con `--bucket-name` fijo (BUCKET) salvo que `extra` lo traiga."""
    args = list(extra)
    if "--bucket-name" not in args:
        args += ["--bucket-name", BUCKET]
    return _run(manifest, output, args)


def run_generator_default_bucket(manifest: Path, output: Path, *extra: str) -> subprocess.CompletedProcess:
    """Ejecuta el generador sin `--bucket-name`, para observar el nombre de bucket por defecto."""
    assert "--bucket-name" not in extra, "esta variante existe para NO pasar --bucket-name"
    return _run(manifest, output, list(extra))
