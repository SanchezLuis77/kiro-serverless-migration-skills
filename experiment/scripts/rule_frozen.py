"""
La regla de medicion se fija antes de medir y no cambia despues (tarea 22.3; R20.18; Property 33). Solo biblioteca estandar.

`EXPERIMENT_DESIGN.md` fija la regla de cada metrica en una seccion `##` ANTES de medir. Para que un cambio posterior no
pase inadvertido, cada resultado registra `rule.commit` (el commit en que quedo fijada la regla) y `rule.section_sha256`
(el SHA-256 de la seccion). Este modulo calcula ambos y comprueba, contra el historial de git, que:

  - el commit existe y es ancestro de `HEAD`;
  - la seccion en ese commit tiene el hash registrado;
  - ningun commit posterior que toque el archivo cambio la seccion, y la copia de trabajo tampoco;
  - el commit de la regla es anterior (o del mismo dia) que la medicion.
"""
import hashlib
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

MET1_HEADING = "Regla de medici\u00f3n de MET-1 fijada antes de medir"


def section_body(text: str, heading: str) -> Optional[str]:
    """Cuerpo de la seccion `## heading` hasta el siguiente `##`; los `##` dentro de bloques de codigo no cuentan."""
    lines, body, found, in_fence = text.replace("\r\n", "\n").split("\n"), [], False, False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        title = None if in_fence else re.match(r"^## (.+?)\s*$", line)
        if title:
            if found:
                break
            found = title.group(1) == heading
            continue
        if found:
            body.append(line)
    return "\n".join(body).strip() if found else None


def section_sha256(text: str, heading: str) -> str:
    body = section_body(text, heading)
    if body is None:
        raise ValueError(f"no existe la seccion `## {heading}`")
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _git(repo: Path, *args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} fallo: {proc.stderr.decode('utf-8', 'replace').strip()}")
    return proc.stdout.decode("utf-8", "replace") if proc.returncode == 0 else ""


def _hash_at(repo: Path, commit: str, path: str, heading: str) -> Optional[str]:
    text = _git(repo, "show", f"{commit}:{path}", check=False)
    return section_sha256(text, heading) if text and section_body(text, heading) is not None else None


def history(repo: Path, path: str) -> List[str]:
    """Commits que tocan `path`, del mas antiguo al mas reciente."""
    return _git(repo, "log", "--reverse", "--format=%H", "--", path).split()


def current_rule(repo: Path, path: str, heading: str) -> Dict[str, str]:
    """`rule.commit` y `rule.section_sha256` de la regla vigente: el primer commit desde el que la seccion no cambia."""
    current = section_sha256((repo / path).read_text(encoding="utf-8"), heading)
    first = None
    for commit in history(repo, path):
        if _hash_at(repo, commit, path, heading) == current:
            first = first or commit
        else:
            first = None
    if first is None:
        raise RuntimeError("la regla vigente no esta confirmada en ningun commit: confirmala antes de medir")
    return {"file": path, "commit": first, "section_sha256": current}


def check_rule(repo: Path, path: str, heading: str, commit: str, expected_sha256: str,
               measurement_date: Optional[str] = None) -> List[str]:
    """Problemas de la regla registrada frente al historial real (lista vacia = la regla no cambio despues de fijarse)."""
    problems = []
    if subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=str(repo), capture_output=True).returncode != 0:
        return [f"el commit {commit[:7]} de la regla no existe o no es ancestro de HEAD"]
    if _hash_at(repo, commit, path, heading) != expected_sha256:
        problems.append(f"la seccion en {commit[:7]} no tiene el hash registrado")
    for later in _git(repo, "log", "--reverse", "--format=%H", f"{commit}..HEAD", "--", path).split():
        if _hash_at(repo, later, path, heading) != expected_sha256:
            problems.append(f"la regla cambio en el commit {later[:7]}, posterior a {commit[:7]}")
    working = repo / path
    if working.is_file() and section_sha256(working.read_text(encoding="utf-8"), heading) != expected_sha256:
        problems.append("la copia de trabajo cambio la regla despues de fijarse")
    if measurement_date:
        fixed_on = _git(repo, "show", "-s", "--format=%cs", commit).strip()
        if fixed_on > measurement_date:
            problems.append(f"la regla se fijo el {fixed_on}, despues de la medicion ({measurement_date})")
    return problems


# --- Archivo completo (la Rubrica de MET-2, R21.9) -----------------------------------------------
def file_sha256_text(text: str) -> str:
    """SHA-256 del contenido con los saltos de linea normalizados a LF (en Windows el archivo queda en CRLF)."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _file_hash_at(repo: Path, commit: str, path: str) -> Optional[str]:
    text = _git(repo, "show", f"{commit}:{path}", check=False)
    return file_sha256_text(text) if text else None


def current_file(repo: Path, path: str) -> Dict[str, str]:
    """Commit y SHA-256 del archivo vigente: el primer commit desde el que su contenido no cambia."""
    current = file_sha256_text((repo / path).read_text(encoding="utf-8"))
    first = None
    for commit in history(repo, path):
        if _file_hash_at(repo, commit, path) == current:
            first = first or commit
        else:
            first = None
    if first is None:
        raise RuntimeError(f"{path} no esta confirmado en ningun commit: confirmalo antes de medir")
    return {"file": path, "commit": first, "sha256": current}


def check_file(repo: Path, path: str, commit: str, expected_sha256: str,
               measurement_date: Optional[str] = None) -> List[str]:
    """Problemas del archivo registrado frente al historial (lista vacia = no cambio despues de ese commit)."""
    if subprocess.run(["git", "merge-base", "--is-ancestor", commit, "HEAD"], cwd=str(repo),
                      capture_output=True).returncode != 0:
        return [f"el commit {commit[:7]} no existe o no es ancestro de HEAD"]
    problems = []
    if _file_hash_at(repo, commit, path) != expected_sha256:
        problems.append(f"{path} en {commit[:7]} no tiene el hash registrado")
    for later in _git(repo, "log", "--reverse", "--format=%H", f"{commit}..HEAD", "--", path).split():
        if _file_hash_at(repo, later, path) != expected_sha256:
            problems.append(f"{path} cambio en el commit {later[:7]}, posterior a {commit[:7]}")
    working = repo / path
    if working.is_file() and file_sha256_text(working.read_text(encoding="utf-8")) != expected_sha256:
        problems.append(f"la copia de trabajo cambio {path} despues de fijarse")
    if measurement_date:
        fixed_on = _git(repo, "show", "-s", "--format=%cs", commit).strip()
        if fixed_on > measurement_date:
            problems.append(f"{path} se fijo el {fixed_on}, despues de la medicion ({measurement_date})")
    return problems