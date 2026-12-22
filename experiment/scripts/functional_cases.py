"""Casos funcionales de MET-1: carga, hashes y comparacion de respuestas.

No depende de Flask ni de PostgreSQL: lo usan `derive_expected_cases.py` (que si ejecuta el monolito)
y el Medidor. El resultado esperado de cada endpoint es el cuerpo que devolvio el Monolito_Referencia
con los mismos datos, aplanado a hojas con ruta (`datos.items[0].nombre`) y sin los campos volatiles que
declara el caso en `expected.ignore`. Un handler es equivalente si devuelve el mismo estado y, en cada
hoja esperada, el mismo valor (puede devolver hojas adicionales).
"""
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

REPO = Path(__file__).resolve().parents[2]
CASES_DIR = REPO / "experiment" / "functional-cases"
CASES_FILE = CASES_DIR / "cases.json"
SEED_FILE = CASES_DIR / "functional-seed.json"
EXPECTED_FILE = CASES_DIR / "expected.json"
MONOLITH = REPO / "monolith"
MANIFEST_FILE = MONOLITH / "migration-manifest.json"
EXCLUDED_PARTS = {"__pycache__"}
ABSENT_TEXT = "<ausente>"
_ABSENT = object()


def normalized_bytes(data: bytes) -> bytes:
    """Saltos de linea LF: el hash es el mismo en Windows (CRLF) y en Linux."""
    return data.replace(b"\r\n", b"\n")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(normalized_bytes(Path(path).read_bytes())).hexdigest()


def tree_sha256(root: Path) -> str:
    """Hash del arbol: ruta relativa y hash del contenido de cada archivo, en orden."""
    digest = hashlib.sha256()
    for path in sorted(Path(root).rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or EXCLUDED_PARTS & set(relative.parts) or path.suffix == ".pyc":
            continue
        digest.update(relative.as_posix().encode("utf-8"))
        digest.update(hashlib.sha256(normalized_bytes(path.read_bytes())).digest())
    return digest.hexdigest()


def monolith_sha256(monolith: Path = MONOLITH) -> str:
    """Hash del codigo del Monolito_Referencia (`monolith/app`)."""
    return tree_sha256(Path(monolith) / "app")


def manifest_sha256(manifest: Path = MANIFEST_FILE) -> str:
    return file_sha256(manifest)


def load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def manifest_endpoint_ids(manifest: Path = MANIFEST_FILE) -> List[str]:
    data = load_json(manifest)
    return [endpoint["id"] for module in data["modules"] for endpoint in module["endpoints"]]


def resolve_user(seed: Mapping[str, Any], email: str) -> Dict[str, Any]:
    """Usuario del dato de partida: el token del caso se firma con su id, rol y correo."""
    for row in seed["tables"]["usuarios"]:
        if row["email"] == email:
            return {"id": row["id"], "rol": row["rol"], "email": row["email"]}
    raise KeyError(f"el usuario {email} no esta en el dato de partida")


def flatten(value: Any, prefix: str = "") -> Dict[str, Any]:
    """Hojas del JSON con su ruta. Un diccionario o lista vacios son una hoja."""
    leaves: Dict[str, Any] = {}
    if isinstance(value, dict) and value:
        for key in value:
            leaves.update(flatten(value[key], f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(value, list) and value:
        for index, item in enumerate(value):
            leaves.update(flatten(item, f"{prefix}[{index}]"))
    else:
        leaves[prefix] = value
    return leaves


def _ignore_regex(pattern: str) -> "re.Pattern[str]":
    escaped = re.escape(pattern).replace(r"\[\*\]", r"\[\d+\]")
    return re.compile(rf"^{escaped}(?:[.\[].*)?$")


def is_ignored(path: str, patterns: Iterable[str]) -> bool:
    return any(_ignore_regex(pattern).match(path) for pattern in patterns)


def body_subset(body: Any, ignore: Iterable[str]) -> Dict[str, Any]:
    """Hojas del cuerpo sin los campos volatiles declarados."""
    patterns = list(ignore)
    return {path: value for path, value in flatten(body).items() if not is_ignored(path, patterns)}


def parse_body(raw: Any) -> Any:
    """Cuerpo de la respuesta como JSON; si no lo es, se conserva como texto."""
    if isinstance(raw, (dict, list)) or raw is None:
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return {"_cuerpo_no_json": str(raw)[:200]}


def _same(expected: Any, actual: Any) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return isinstance(expected, bool) and isinstance(actual, bool) and expected == actual
    return expected == actual


def compare_response(expected: Mapping[str, Any], actual_status: Optional[int], actual_body: Any,
                     ignore: Iterable[str] = ()) -> Dict[str, Any]:
    """Compara estado y cuerpo con lo esperado; devuelve el bloque `dynamic` de MET-1."""
    actual_leaves = flatten(parse_body(actual_body))
    differences = []
    for path, wanted in expected["body_subset"].items():
        got = actual_leaves.get(path, _ABSENT)
        if got is _ABSENT or not _same(wanted, got):
            differences.append({"path": path, "expected": wanted, "actual": ABSENT_TEXT if got is _ABSENT else got})
    ok = actual_status == expected["status"] and not differences
    return {"ok": ok, "expected_status": expected["status"], "actual_status": actual_status, "diff": differences}


def load_cases(path: Path = CASES_FILE) -> Dict[str, Any]:
    return load_json(path)


def load_expected(path: Path = EXPECTED_FILE) -> Dict[str, Any]:
    return load_json(path)