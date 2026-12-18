"""
test_s05_gap_tracking.py — Seguimiento de las 14 brechas con estado y evidencia (tarea 16.8, rojo).

Fija el contrato de `gap-coverage.json` que escribe el Validador (R16.3, R16.4, R16.6, R16.7, R19.3; OE1,
MET-2, OE4) con la salida real de los Skills 01 a 04 sobre el Monolito_Referencia, generada una sola vez por
sesión de pytest en una carpeta temporal. El Validador se ejecuta como subproceso, igual que en las demás
pruebas del Skill, y sus reglas son datos de `templates/gap-matrix.json` (D-8, D-9).

Qué comprueba cada grupo
  * Estado y evidencia por brecha: una entrada por brecha de la matriz, con `status` (`cerrada`, `parcial`,
    `sin_automatizar`) que nunca supera a `max_status`, la evidencia (archivo y texto o recurso hallado, en
    un archivo que existe) y, para `cerrada`, los `verifying_tests` de la matriz con archivos que existen.
  * El total sale de la matriz: una copia del Skill con una matriz sintética de 17 brechas y otra de 3 informa
    17 y 3, y el script no fija 14 como constante (R16.4). Sin Hypothesis: son dos casos concretos.
  * Consumo sin transformación: el archivo valida contra un esquema pequeño (más abajo) y el cálculo de MET-2
    se hace leyendo `id` y `status` tal cual contra `experiment/rubric.json` (R16.6).
  * GAP-03 y GAP-14 llegan como máximo a `parcial` aunque la evidencia sea completa (R16.7): GAP-03 con la
    salida real del Skill 03, GAP-14 con evidencia inyectada en una copia de la matriz y de la salida.
  * Un comentario `# DBProxy` o un tipo que no es `AWS::RDS::DBProxy` no cuenta como evidencia.
  * Los GAP-xx que usa el Validador (script y salida) existen en la matriz y su descripción no los contradice;
    «connection pooling» corresponde a GAP-07 y no a GAP-01 (decisión P-7, R19.3).
  * Estados esperados para el Monolito_Referencia según la tabla «Reglas de brecha (GapTracker)» de design.md.

Decisiones aprobadas del Skill 05 que estas pruebas aplican
  * (4) `deployment_ready` depende solo de los pasos de validación y no de las brechas: GAP-14 queda
    `sin_automatizar` para el Monolito_Referencia y el informe sigue diciendo `deployment_ready: true`.
  * (7) `gap-coverage.json` lleva `_warning` como primera clave (el mismo texto que `routing-rules.json`) y no
    lleva marca de tiempo; el esquema pequeño acepta `_warning`.
  * Brechas con `max_status: parcial` (GAP-01, 02, 03, 08 y las demás): el informe dice «cobertura prevista» y
    nunca «cerrada».

Qué no está aquí (otras tareas): las pruebas de mutación (16.9), la propiedad opcional del total (16.10), las
cuatro verificaciones por endpoint y `endpoint_completeness` (16.6) y la generación de `observability/` y
`operations/` (16.11 y 16.12). Por eso GAP-09, GAP-10, GAP-11 y GAP-13, cuyos artefactos crea el propio Skill 05
con `--generate`, no se afirman `cerrada` aquí: sin esas carpetas la matriz las deja en `sin_automatizar`.

Controles que ya pasan hoy: las pruebas `test_control_...` validan el esquema y los detectores de este archivo, y
dos pruebas del Validador (`deployment_ready` y los ids de los scripts) lo dicen «control» en su docstring.

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_gap_tracking.py -q
"""
import ast
import copy
import fnmatch
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import pytest
from jsonschema import Draft202012Validator

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL_DIR = SCRIPTS.parent
SKILLS = SKILL_DIR.parent
REPO = SKILLS.parent
MONOLITH = REPO / "monolith"
SKILL_MATRIX_PATH = SKILL_DIR / "templates" / "gap-matrix.json"
RUBRIC_PATH = REPO / "experiment" / "rubric.json"
S01 = SKILLS / "skill-01-analyzer" / "scripts" / "analyze_monolith.py"
S02 = SKILLS / "skill-02-persistence" / "scripts" / "generate_persistence.py"
S03 = SKILLS / "skill-03-strangler" / "scripts" / "generate_strangler.py"
S04 = SKILLS / "skill-04-uploads" / "scripts" / "generate_uploads.py"

pytestmark = pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")

STATUSES = ("cerrada", "parcial", "sin_automatizar")
RANK = {"sin_automatizar": 0, "parcial": 1, "cerrada": 2}
GAP_ID = re.compile(r"GAP-\d{2,}")
WARNING_PREFIX = "ADVERTENCIA DE REVISIÓN PROFESIONAL: "

# Columna «Estado esperado» de la tabla «Reglas de brecha (GapTracker)» de design.md, para el
# Monolito_Referencia con la salida de los Skills 01 a 04 y la de los artefactos del Skill 05 ya generados.
DESIGN_TABLE_STATUS = {
    "GAP-01": "parcial", "GAP-02": "parcial", "GAP-03": "parcial", "GAP-04": "parcial",
    "GAP-05": "cerrada", "GAP-06": "parcial", "GAP-07": "parcial", "GAP-08": "parcial",
    "GAP-09": "cerrada", "GAP-10": "cerrada", "GAP-11": "cerrada", "GAP-12": "parcial",
    "GAP-13": "cerrada", "GAP-14": "sin_automatizar",
}
# Artefactos que crea el propio Skill 05 con `--generate` (`observability/` y `operations/`).
SKILL_05_OWN_GAPS = ("GAP-09", "GAP-10", "GAP-11", "GAP-13")
SKILL_01_TO_04_GAPS = [gap_id for gap_id in DESIGN_TABLE_STATUS if gap_id not in SKILL_05_OWN_GAPS]

OUTPUT_FILES = ("gap-coverage.json", "validation-report.json", "validation-report.md", "deployment-checklist.md")


# ---------------------------------------------------------------------------
# Contrato de `gap-coverage.json` (design.md, «Data Models»)
# ---------------------------------------------------------------------------

#: Esquema pequeño de `gap-coverage.json`: lo que el Medidor lee sin transformación (R16.6). Sale del ejemplo de
#: «Data Models» más la decisión 7 (`_warning` obligatorio y sin `timestamp`). `endpoint_completeness` (tarea
#: 16.6/16.17) es opcional aquí y solo se exige que sea un objeto; `missing` admite cadenas u objetos porque el
#: diseño no fija la forma de cada condición. `evidence` puede quedar vacía en `sin_automatizar` (no hay nada
#: hallado) y no en `parcial` ni `cerrada`; `cerrada` exige al menos una prueba verificadora.
GAP_COVERAGE_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "gap-coverage.json del Skill 05",
    "type": "object",
    "required": ["_warning", "schema_version", "generated_from", "total_gaps", "gaps"],
    "properties": {
        "_warning": {"type": "string", "pattern": "^ADVERTENCIA DE REVISIÓN PROFESIONAL: ."},
        "schema_version": {"type": "string", "pattern": r"^\d+\.\d+\.\d+$"},
        "generated_from": {
            "type": "object",
            "required": ["manifest", "matrix_version"],
            "properties": {
                "manifest": {"type": "string", "minLength": 1},
                "matrix_version": {"type": "string", "pattern": r"^\d+\.\d+\.\d+$"},
            },
        },
        "total_gaps": {"type": "integer", "minimum": 0},
        "gaps": {"type": "array", "items": {"$ref": "#/$defs/gap"}},
        "endpoint_completeness": {"type": "object"},
    },
    "not": {"required": ["timestamp"]},
    "$defs": {
        "evidence": {
            "type": "object",
            "required": ["file", "found"],
            "properties": {
                "file": {"type": "string", "minLength": 1, "not": {"pattern": r"\\"}},
                "found": {"type": "string", "minLength": 1},
            },
        },
        "gap": {
            "type": "object",
            "required": ["id", "status", "max_status", "evidence", "verifying_tests", "missing"],
            "properties": {
                "id": {"type": "string", "pattern": r"^GAP-\d{2,}$"},
                "status": {"enum": list(STATUSES)},
                "max_status": {"enum": list(STATUSES)},
                "evidence": {"type": "array", "items": {"$ref": "#/$defs/evidence"}},
                "verifying_tests": {"type": "array", "items": {"type": "string", "minLength": 1}},
                "missing": {"type": "array", "items": {"type": ["string", "object"]}},
            },
            "allOf": [
                {"if": {"required": ["status"], "properties": {"status": {"enum": ["parcial", "cerrada"]}}},
                 "then": {"properties": {"evidence": {"minItems": 1}}}},
                {"if": {"required": ["status"], "properties": {"status": {"const": "cerrada"}}},
                 "then": {"properties": {"verifying_tests": {"minItems": 1}}}},
            ],
        },
    },
}

#: Ejemplo de «Data Models» con `_warning` como primera clave y sin marca de tiempo (decisión 7).
DESIGN_EXAMPLE = {
    "_warning": WARNING_PREFIX + "este archivo lo generó un Skill de forma automática.",
    "schema_version": "1.0.0",
    "generated_from": {"manifest": "monolith/migration-manifest.json", "matrix_version": "1.0.0"},
    "total_gaps": 14,
    "gaps": [
        {
            "id": "GAP-09",
            "status": "cerrada",
            "max_status": "cerrada",
            "evidence": [{"file": "serverless-output/observability/template-observability.yaml",
                          "found": "AWS::CloudWatch::Alarm x15"}],
            "verifying_tests": ["skills/skill-05-validator/scripts/tests/test_s05_observability.py"],
            "missing": [],
        }
    ],
    "endpoint_completeness": {
        "total": 29, "direct": 28, "requires_transformation": 1,
        "checks": {"route_in_final_phase": 29, "compute_defined": 29, "authorization_matches": 29,
                   "blocking_anti_patterns_resolved": 28},
    },
}


def schema_errors(document) -> List[str]:
    validator = Draft202012Validator(GAP_COVERAGE_SCHEMA)
    errors = sorted(validator.iter_errors(document), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<raíz>'}: {e.message[:160]}" for e in errors]


# ---------------------------------------------------------------------------
# Identificadores de brecha y descripciones (R19.3, decisión P-7)
# ---------------------------------------------------------------------------

#: Términos propios del tema de cada brecha: salen del título de la matriz, de la tabla «Reglas de brecha» del
#: diseño y de la `numbering_note` de P-7 (RDS Proxy y «connection pooling» son GAP-07). Son pocos y específicos
#: a propósito: `rds` a secas aparece también en `template-rds.yaml`, que usa GAP-12 para los secretos.
TOPIC_TERMS = {
    "GAP-01": ("routing manual", "if/elif"),
    "GAP-02": ("upload", "filesystem", "sistema de archivos", "multipart", "presigned", "prefirmad"),
    "GAP-03": ("revocacion", "blacklist", "fail-open", "fail-closed"),
    "GAP-04": ("strftime",),
    "GAP-05": ("migracion", "alembic"),
    "GAP-06": ("cold start", "elasticache"),
    "GAP-07": ("connection pooling", "pooling de conexiones", "rds proxy", "dbproxy", "stateful"),
    "GAP-08": ("cors",),
    "GAP-09": ("observabilidad", "cloudwatch", "monitoreo"),
    "GAP-10": ("suite de tests", "pruebas serverless", "tests serverless"),
    "GAP-11": ("seed",),
    "GAP-12": ("secretos", "secrets manager"),
    "GAP-13": ("serverless-offline", "desarrollo local"),
    "GAP-14": ("idempoten", "reintent"),
}
DESCRIPTION_KEYS = ("title", "description", "resolution", "reason", "name", "summary")


def _fold(text: str) -> str:
    """Minúsculas y sin acentos."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def has_term(term: str, folded_text: str) -> bool:
    """El término aparece al inicio de una palabra (`migracion` abre `migraciones`; `seed` no está en `proceeded`)."""
    return re.search(r"(?<!\w)" + re.escape(term), folded_text) is not None


def foreign_terms(gap_id: str, text: str) -> List[str]:
    """Términos de OTRAS brechas que aparecen en `text` sin ningún término propio de `gap_id`."""
    if gap_id not in TOPIC_TERMS:
        return []  # una brecha que no existe la reporta la comprobación de identificadores
    folded = _fold(text)
    if any(has_term(term, folded) for term in TOPIC_TERMS[gap_id]):
        return []
    return sorted({f"{term} ({other})" for other, terms in TOPIC_TERMS.items() if other != gap_id
                   for term in terms if has_term(term, folded)})


def text_conflicts(label: str, text: str) -> List[str]:
    """
    Contradicciones en texto libre (reportes, consola, comentarios y cadenas de código): para cada identificador
    de una línea se mira lo que lo acompaña, hasta 40 caracteres antes y lo que sigue hasta el identificador
    siguiente de la misma línea.
    """
    problems = []
    for number, line in enumerate(text.splitlines(), start=1):
        ids = list(GAP_ID.finditer(line))
        for i, match in enumerate(ids):
            start = max(ids[i - 1].end() if i else 0, match.start() - 40)
            end = ids[i + 1].start() if i + 1 < len(ids) else len(line)
            near = line[start:match.start()] + " " + line[match.end():end]
            for term in foreign_terms(match.group(0), near):
                problems.append(f"{label}:{number}: {match.group(0)} aparece con «{term}»")
    return problems


def python_conflicts(label: str, source: str) -> List[str]:
    """Contradicciones en un script: el texto de cada línea y las cadenas del valor de un dict cuya clave es un GAP-xx."""
    problems = text_conflicts(label, source)
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and GAP_ID.fullmatch(key.value):
                strings = " ".join(n.value for n in ast.walk(value)
                                   if isinstance(n, ast.Constant) and isinstance(n.value, str))
                for term in foreign_terms(key.value, strings):
                    problems.append(f"{label}:{key.lineno}: {key.value} se describe con «{term}»")
    return problems


def json_conflicts(label: str, document) -> List[str]:
    """Contradicciones en un JSON: la descripción de cada objeto con `id` GAP-xx o con clave GAP-xx."""
    problems = []

    def describe(node) -> str:
        if isinstance(node, str):
            return node
        if isinstance(node, dict):
            return " ".join(node[k] for k in DESCRIPTION_KEYS if isinstance(node.get(k), str))
        return ""

    def check(gap_id, node):
        for term in foreign_terms(gap_id, describe(node)):
            problems.append(f"{label}: {gap_id} se describe con «{term}»")

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get("id"), str) and GAP_ID.fullmatch(node["id"]):
                check(node["id"], node)
            for key, value in node.items():
                if isinstance(key, str) and GAP_ID.fullmatch(key):
                    check(key, value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(document)
    return problems


def hardcoded_gap_totals(path: Path) -> List[str]:
    """Líneas donde un 14 entero se asigna a un nombre, argumento o clave de dict que trata de brechas o totales."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and type(node.value) is int and node.value == 14):
            continue
        names, current = [], node
        while current in parents:
            parent = parents[current]
            if isinstance(parent, ast.Assign):
                names = [ast.unparse(t) for t in parent.targets]
                break
            if isinstance(parent, (ast.AnnAssign, ast.AugAssign)):
                names = [ast.unparse(parent.target)]
                break
            if isinstance(parent, ast.Dict) and any(current is v for v in parent.values):
                key = parent.keys[[v is current for v in parent.values].index(True)]
                names = [ast.unparse(key)] if key is not None else []
                break
            if isinstance(parent, ast.keyword):
                names = [parent.arg or ""]
                break
            if isinstance(parent, ast.stmt):
                break
            current = parent
        if any(re.search(r"gap|total|brecha", name, re.IGNORECASE) for name in names):
            found.append(f"{path.name}:{node.lineno}: 14 asignado a {', '.join(names)}")
    return found


# ---------------------------------------------------------------------------
# Ejecución del Validador
# ---------------------------------------------------------------------------

def _child_env(fake_sam_dir: Path) -> Dict[str, str]:
    """Entorno del Validador: `sam` falso primero y la carpeta del intérprete (donde pip instala cfn-lint) después."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONPATH")}
    env["PATH"] = os.pathsep.join([str(fake_sam_dir), str(Path(sys.executable).parent), env.get("PATH", "")])
    return env


def _fake_sam(directory: Path) -> Path:
    """
    `sam` falso que termina bien al instante. Estas pruebas leen el estado de las brechas y no dependen de SAM
    CLI; con el Validador ya implementado, cada `sam validate --lint` real tarda unos 8 s por plantilla y cada
    escenario de este archivo es una ejecución completa.
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sam.cmd").write_text("@echo off\r\necho valid SAM Template\r\nexit /b 0\r\n", encoding="ascii")
    posix = directory / "sam"
    posix.write_text("#!/bin/sh\necho 'valid SAM Template'\nexit 0\n", encoding="ascii")
    posix.chmod(posix.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return directory


@dataclass
class Run:
    """Una ejecución del Validador sobre un espacio de trabajo de prueba."""
    ws: Path
    proc: subprocess.CompletedProcess

    @property
    def out(self) -> Path:
        return self.ws / "serverless-output" / "validation"

    def tail(self) -> str:
        return f"código {self.proc.returncode}\nstdout: ...{self.proc.stdout[-700:]}\nstderr: ...{self.proc.stderr[-400:]}"

    def text(self, name: str) -> str:
        path = self.out / name
        assert path.is_file(), f"el Validador no escribió {name}\n{self.tail()}"
        return path.read_text(encoding="utf-8-sig")

    def coverage(self) -> dict:
        document = json.loads(self.text("gap-coverage.json"))
        assert isinstance(document, dict), "gap-coverage.json no es un objeto JSON"
        return document

    def entries(self) -> Dict[str, dict]:
        """`gaps[]` por identificador; falla con un mensaje de comportamiento si el archivo no tiene esa lista."""
        document = self.coverage()
        gaps = document.get("gaps")
        assert isinstance(gaps, list), (
            f"gap-coverage.json no informa `gaps` (estado y evidencia por brecha); sus claves son {sorted(document)}")
        return {g["id"]: g for g in gaps if isinstance(g, dict) and "id" in g}


def _run_skill(fake_sam: Path, cwd: Path, script: Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(cwd), env=_child_env(fake_sam), timeout=900)


def run_validator(ws: Path, fake_sam: Path, skill_dir: Path = SKILL_DIR) -> Run:
    """El Validador de `skill_dir` sobre `ws` (`monolith/` y `serverless-output/`); el directorio de trabajo es `ws`."""
    proc = _run_skill(fake_sam, ws, skill_dir / "scripts" / "validate_infrastructure.py",
                      "--manifest", ws / "monolith" / "migration-manifest.json",
                      "--output", ws / "serverless-output" / "validation")
    return Run(ws, proc)


def copy_workspace(source: Path, destination: Path) -> Path:
    shutil.copytree(source, destination, dirs_exist_ok=True, ignore=shutil.ignore_patterns("validation", "__pycache__"))
    return destination


def copy_skill_with_matrix(root: Path, matrix: dict) -> Path:
    """Copia del Skill 05 (sin pruebas) con otra matriz en `templates/gap-matrix.json`; el script la lee de ahí (D-9)."""
    skill = root / "skill-05-validator"
    shutil.copytree(SCRIPTS, skill / "scripts", ignore=shutil.ignore_patterns("tests", "__pycache__", "*.pyc"))
    shutil.copytree(SKILL_DIR / "templates", skill / "templates")
    text = json.dumps(matrix, ensure_ascii=False, indent=2) + "\n"
    (skill / "templates" / "gap-matrix.json").write_bytes(text.encode("utf-8"))
    return skill


def load_matrix() -> dict:
    return json.loads(SKILL_MATRIX_PATH.read_text(encoding="utf-8-sig"))


def matrix_gaps() -> Dict[str, dict]:
    return {g["id"]: g for g in load_matrix()["gaps"]}


# ---------------------------------------------------------------------------
# Matrices sintéticas y escenarios (copias de la salida real)
# ---------------------------------------------------------------------------

#: Brechas que se agregan a las 14 reales: cierran con un archivo que existe, no cierran con uno que no existe, y
#: tienen el tope más bajo (`sin_automatizar`) con evidencia completa.
GROWN_EXTRA_STATUS = {"GAP-15": "cerrada", "GAP-16": "sin_automatizar", "GAP-17": "sin_automatizar"}
#: Brechas de la matriz reducida de 3 y su estado esperado en el escenario de la copia con señuelos de DBProxy.
REDUCED_IDS = ["GAP-05", "GAP-07", "GAP-14"]
REDUCED_STATUS = {"GAP-05": "cerrada", "GAP-07": "sin_automatizar", "GAP-14": "parcial"}
IDEMPOTENCY_FILE = "operations/idempotency-decision.md"


def grown_matrix() -> dict:
    """Las 14 brechas reales más tres sintéticas basadas en la forma de GAP-05 (17 en total)."""
    matrix = load_matrix()
    template = matrix_gaps()["GAP-05"]
    env_py = [{"file": "persistence/alembic/env.py"}]
    for gap_id, closed_when, partial_when, max_status in (
        ("GAP-15", env_py, env_py, "cerrada"),
        ("GAP-16", [{"file": "persistence/no-existe.txt"}], [], "cerrada"),
        ("GAP-17", env_py, env_py, "sin_automatizar"),
    ):
        gap = copy.deepcopy(template)
        gap.update(id=gap_id, title=f"Brecha sintética {gap_id}", max_status=max_status,
                   closed_when=copy.deepcopy(closed_when), partial_when=copy.deepcopy(partial_when))
        matrix["gaps"].append(gap)
    return matrix


def reduced_matrix() -> dict:
    """Solo GAP-05, GAP-07 y GAP-14; GAP-14 (tope `parcial`) con evidencia completa: un archivo que cumple su regla."""
    matrix = load_matrix()
    matrix["gaps"] = [copy.deepcopy(g) for g in matrix["gaps"] if g["id"] in REDUCED_IDS]
    gap14 = next(g for g in matrix["gaps"] if g["id"] == "GAP-14")
    gap14["closed_when"] = [{"file": IDEMPOTENCY_FILE}]
    gap14["partial_when"] = [{"file": IDEMPOTENCY_FILE}]
    return matrix


#: `template-rds.yaml` de los señuelos: un `AWS::RDS::DBCluster` real y cuatro menciones de DBProxy que no son un
#: recurso `AWS::RDS::DBProxy` (comentario, recurso comentado, id lógico de otro tipo y texto de la descripción).
DECOY_RDS_TEMPLATE = """\
AWSTemplateFormatVersion: '2010-09-09'
Description: >-
  Plantilla de prueba. El texto AWS::RDS::DBProxy de esta descripcion no es un recurso.
# DBProxy
Resources:
  # DBProxy:
  #   Type: AWS::RDS::DBProxy
  DBProxy:
    Type: AWS::SNS::Topic
    Properties:
      TopicName: no-es-un-proxy
  Cluster:
    Type: AWS::RDS::DBCluster
    Properties:
      Engine: aurora-postgresql
      MasterUsername: postgres
      ManageMasterUserPassword: true
"""


# ---------------------------------------------------------------------------
# Fixtures de sesión: la salida de los Skills 01 a 04 se genera una sola vez
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def fake_sam_dir(tmp_path_factory) -> Path:
    return _fake_sam(tmp_path_factory.mktemp("s05_gap_fake_sam"))


@pytest.fixture(scope="session")
def chain_ws(tmp_path_factory, fake_sam_dir) -> Path:
    """Espacio de trabajo con la disposición por defecto: `<ws>/monolith/` y `<ws>/serverless-output/` (Skills 01 a 04)."""
    ws = tmp_path_factory.mktemp("s05_gap_chain")
    (ws / "monolith").mkdir()
    manifest = ws / "monolith" / "migration-manifest.json"
    out = ws / "serverless-output"
    steps = [
        ("skill-01", S01, "--path", MONOLITH, "--output", manifest),
        ("skill-02", S02, "--manifest", manifest, "--monolith", MONOLITH, "--output", out / "persistence"),
        ("skill-03", S03, "--manifest", manifest, "--output", out / "strangler"),
        ("skill-04", S04, "--manifest", manifest, "--output", out / "uploads", "--bucket-name", "gap-tracking-test"),
    ]
    for name, script, *args in steps:
        proc = _run_skill(fake_sam_dir, ws, script, *args)
        assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"
    return ws


@pytest.fixture(scope="session")
def matrix() -> dict:
    return load_matrix()


@pytest.fixture(scope="session")
def base_run(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """El Validador con la matriz real sobre la salida sin tocar."""
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_gap_base"))
    return run_validator(ws, fake_sam_dir)


@pytest.fixture(scope="session")
def grown_run(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """Copia del Skill con una matriz de 17 brechas sobre la salida sin tocar."""
    root = tmp_path_factory.mktemp("s05_gap_grown")
    skill = copy_skill_with_matrix(root, grown_matrix())
    return run_validator(copy_workspace(chain_ws, root / "ws"), fake_sam_dir, skill)


@pytest.fixture(scope="session")
def reduced_run(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """
    Copia del Skill con una matriz de 3 brechas, sobre una copia de la salida con evidencia inyectada: el archivo que
    cumple la regla de GAP-14 y una plantilla de RDS con señuelos de DBProxy.
    """
    root = tmp_path_factory.mktemp("s05_gap_reduced")
    skill = copy_skill_with_matrix(root, reduced_matrix())
    ws = copy_workspace(chain_ws, root / "ws")
    (ws / "serverless-output" / "persistence" / "template-rds.yaml").write_bytes(DECOY_RDS_TEMPLATE.encode("utf-8"))
    idempotency = ws / "serverless-output" / IDEMPOTENCY_FILE
    idempotency.parent.mkdir(parents=True, exist_ok=True)
    idempotency.write_bytes("Decisión de idempotencia y reintentos: pendiente del equipo.\n".encode("utf-8"))
    return run_validator(ws, fake_sam_dir, skill)


# ---------------------------------------------------------------------------
# R16.3: estado y evidencia de cada brecha de la matriz
# ---------------------------------------------------------------------------

def test_gap_coverage_has_one_entry_per_matrix_gap_in_matrix_order(base_run, matrix):
    """R16.3: 14 entradas, una por brecha de la matriz, en el orden de la matriz y sin repetir."""
    gaps = base_run.coverage().get("gaps")
    assert isinstance(gaps, list), f"gap-coverage.json no informa `gaps`; sus claves son {sorted(base_run.coverage())}"
    ids = [g.get("id") for g in gaps]
    assert ids == [g["id"] for g in matrix["gaps"]], f"ids informados: {ids}"


def test_each_entry_has_a_valid_status_that_never_exceeds_max_status(base_run):
    """R16.3, R16.7: `status` en el dominio, `max_status` igual al de la matriz y `status` nunca por encima."""
    expected = matrix_gaps()
    for gap_id, entry in base_run.entries().items():
        assert entry.get("status") in STATUSES, f"{gap_id}: status {entry.get('status')!r}"
        assert entry.get("max_status") == expected[gap_id]["max_status"], f"{gap_id}: max_status {entry.get('max_status')!r}"
        assert RANK[entry["status"]] <= RANK[entry["max_status"]], (
            f"{gap_id}: status {entry['status']} por encima de max_status {entry['max_status']}")


def _rule_patterns(gap: dict) -> List[str]:
    return [rule[key] for field in ("closed_when", "partial_when") for rule in gap[field]
            for key in ("template", "file") if key in rule]


def test_open_and_closed_gaps_cite_evidence_found_in_the_output(base_run):
    """
    R16.3: `parcial` y `cerrada` informan evidencia (archivo y texto o recurso hallado). El archivo es una ruta
    relativa al espacio de trabajo que existe, nombrada por una regla de la brecha, y un tipo `AWS::...` hallado es
    un recurso real (`Type:`) de ese archivo.
    """
    gaps = matrix_gaps()
    checked = 0
    for gap_id, entry in base_run.entries().items():
        if entry.get("status") not in ("parcial", "cerrada"):
            continue
        evidence = entry.get("evidence")
        assert isinstance(evidence, list) and evidence, f"{gap_id}: {entry['status']} sin evidencia"
        for item in evidence:
            file, found = item.get("file"), item.get("found")
            assert isinstance(file, str) and file and isinstance(found, str) and found, f"{gap_id}: evidencia incompleta {item}"
            assert "\\" not in file and not file.startswith("/") and not re.match(r"^[A-Za-z]:", file), (
                f"{gap_id}: la ruta debe ser relativa y con «/»: {file!r}")
            path = base_run.ws / file
            assert path.is_file(), f"{gap_id}: la evidencia cita un archivo que no existe: {file}"
            if path.suffix in (".yaml", ".yml"):
                text = path.read_text(encoding="utf-8-sig")
                for resource_type in re.findall(r"AWS::\w+::\w+", found):
                    assert re.search(rf"^\s*Type:\s*{re.escape(resource_type)}(?:\s+#.*)?\s*$", text, re.MULTILINE), (
                        f"{gap_id}: {file} no define ningún recurso {resource_type} (evidencia: {found!r})")
        patterns = _rule_patterns(gaps[gap_id])
        if patterns:
            relative = [i["file"].split("serverless-output/", 1)[-1] for i in evidence]
            assert any(fnmatch.fnmatchcase(r, p) for r in relative for p in patterns), (
                f"{gap_id}: ningún archivo de la evidencia {relative} es de una regla de la brecha {patterns}")
        checked += 1
    assert checked, "ninguna brecha salió en `parcial` ni `cerrada`: no hay evidencia que comprobar"


def test_closed_gaps_list_the_verifying_tests_and_those_files_exist(base_run):
    """R16.3: `cerrada` lleva los identificadores de las pruebas de la matriz y esos archivos existen en el repositorio."""
    gaps = matrix_gaps()
    closed = {i: e for i, e in base_run.entries().items() if e.get("status") == "cerrada"}
    assert closed, "ninguna brecha salió `cerrada` (la tabla del diseño espera GAP-05 con el entorno Alembic)"
    for gap_id, entry in closed.items():
        tests = entry.get("verifying_tests")
        assert isinstance(tests, list) and tests, f"{gap_id}: cerrada sin verifying_tests"
        files = [t.split("::", 1)[0] for t in tests]
        for file in files:
            assert (REPO / file).is_file(), f"{gap_id}: la prueba verificadora no existe en el repositorio: {file}"
        assert sorted(set(files)) == sorted(gaps[gap_id]["verifying_tests"]), (
            f"{gap_id}: verifying_tests {files} no son los de la matriz {gaps[gap_id]['verifying_tests']}")


def test_missing_lists_the_unmet_closing_conditions(base_run):
    """D-8: una brecha `cerrada` no tiene condiciones faltantes y una por debajo de su tope y con regla de cierre sí."""
    gaps = matrix_gaps()
    for gap_id, entry in base_run.entries().items():
        missing = entry.get("missing")
        assert isinstance(missing, list), f"{gap_id}: `missing` debe ser una lista, no {missing!r}"
        if entry.get("status") == "cerrada":
            assert missing == [], f"{gap_id}: cerrada con condiciones faltantes {missing}"
        elif RANK[entry["status"]] < RANK[entry["max_status"]] and gaps[gap_id]["closed_when"]:
            assert missing, f"{gap_id}: {entry['status']} por debajo de su tope y `missing` está vacío"


# ---------------------------------------------------------------------------
# R16.4: el total sale de la matriz
# ---------------------------------------------------------------------------

def test_total_gaps_is_the_number_of_matrix_entries(base_run, matrix):
    """R16.4: `total_gaps` es el número de entradas de la matriz (se lee del archivo, no se repite aquí) y de `gaps`."""
    document = base_run.coverage()
    assert document.get("total_gaps") == len(matrix["gaps"]), f"total_gaps = {document.get('total_gaps')!r}"
    assert document.get("generated_from", {}).get("matrix_version") == matrix["version"]
    assert len(base_run.entries()) == len(matrix["gaps"])


def test_the_validator_sources_do_not_fix_the_number_of_gaps_as_a_constant():
    """R16.4: ningún `total_gaps_in_manifest = 14` ni otro 14 asignado a un total o a brechas en el código del Skill."""
    sources = sorted(SCRIPTS.glob("*.py"))
    assert sources, "no se encontraron los scripts del Skill"
    found = [problem for source in sources for problem in hardcoded_gap_totals(source)]
    assert not found, "constante con el número de brechas:\n  " + "\n  ".join(found)


def test_a_synthetic_matrix_of_17_gaps_gives_total_17(grown_run):
    """R16.4: copia del Skill con 17 brechas en la matriz; no hay constante 14."""
    expected_ids = [g["id"] for g in grown_matrix()["gaps"]]
    document = grown_run.coverage()
    assert document.get("total_gaps") == 17, f"total_gaps = {document.get('total_gaps')!r}\n{grown_run.tail()}"
    assert list(grown_run.entries()) == expected_ids
    assert schema_errors(document) == []


def test_synthetic_gaps_follow_their_rules_and_their_max_status(grown_run):
    """R16.3, R16.4: las tres brechas añadidas cierran, no cierran o quedan en su tope según sus reglas."""
    entries = grown_run.entries()
    for gap_id, status in GROWN_EXTRA_STATUS.items():
        assert gap_id in entries, f"{gap_id} no aparece en gap-coverage.json"
        assert entries[gap_id]["status"] == status, f"{gap_id}: {entries[gap_id]['status']} en lugar de {status}"
        assert RANK[entries[gap_id]["status"]] <= RANK[entries[gap_id]["max_status"]]
    assert entries["GAP-17"]["max_status"] == "sin_automatizar" and entries["GAP-17"]["missing"] == []


def test_a_synthetic_matrix_of_3_gaps_gives_total_3(reduced_run):
    """R16.4: copia del Skill con 3 brechas en la matriz; el total y las entradas son las de esa matriz."""
    document = reduced_run.coverage()
    assert document.get("total_gaps") == 3, f"total_gaps = {document.get('total_gaps')!r}\n{reduced_run.tail()}"
    assert list(reduced_run.entries()) == REDUCED_IDS
    assert schema_errors(document) == []


def test_validator_outputs_mention_only_gaps_of_the_matrix_it_loaded(reduced_run):
    """R16.4, R19.3: ningún GAP-xx de la salida sale de una lista fija: con una matriz de 3 brechas solo esas 3."""
    seen = {gid for name in OUTPUT_FILES if (reduced_run.out / name).is_file()
            for gid in GAP_ID.findall((reduced_run.out / name).read_text(encoding="utf-8-sig"))}
    seen |= set(GAP_ID.findall(reduced_run.proc.stdout))
    assert seen <= set(REDUCED_IDS), (
        f"la salida menciona brechas que la matriz cargada no tiene: {sorted(seen - set(REDUCED_IDS))}")


# ---------------------------------------------------------------------------
# R16.6: consumible por el Medidor sin transformación
# ---------------------------------------------------------------------------

def test_gap_coverage_validates_against_the_small_schema(base_run):
    """R16.6: el archivo cumple el esquema pequeño (`_warning`, `schema_version`, `generated_from`, `total_gaps`, `gaps[]`)."""
    document = base_run.coverage()
    errors = schema_errors(document)
    assert not errors, "gap-coverage.json no valida contra el esquema:\n  " + "\n  ".join(errors[:10])


def test_gap_coverage_can_be_consumed_by_the_measurer_without_transformation(base_run):
    """R16.6, R21.3: `id` y `status` se usan tal cual contra `experiment/rubric.json`; el cálculo da un número entre las cotas."""
    rubric = json.loads(RUBRIC_PATH.read_text(encoding="utf-8-sig"))
    gaps = base_run.coverage().get("gaps")
    assert isinstance(gaps, list), f"gap-coverage.json no informa `gaps`; sus claves son {sorted(base_run.coverage())}"
    assert sorted(g["id"] for g in gaps) == sorted(rubric["efforts"]), "los ids no coinciden con los de la Rúbrica"
    residual = sum(rubric["efforts"][g["id"]] * rubric["status_factor"][g["status"]] for g in gaps)
    assert 0 <= residual <= rubric["baseline_total"], residual


def test_gap_coverage_has_the_review_warning_first_and_no_timestamp(base_run):
    """Decisión 7: `_warning` es la primera clave y es el mismo texto que `routing-rules.json`; no hay marca de tiempo."""
    document = base_run.coverage()
    assert next(iter(document), None) == "_warning", f"primera clave: {next(iter(document), None)!r}"
    routing = json.loads((base_run.ws / "serverless-output" / "strangler" / "routing-rules.json").read_text(encoding="utf-8"))
    assert document["_warning"] == routing["_warning"]
    assert document["_warning"].startswith(WARNING_PREFIX)
    raw = base_run.text("gap-coverage.json")
    assert "timestamp" not in document, "gap-coverage.json no debe llevar `timestamp` (la fecha solo va en los .md)"
    assert not re.search(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", raw), "gap-coverage.json lleva una marca de tiempo"


def test_gap_coverage_has_no_absolute_paths_and_uses_slashes(base_run):
    """Privacidad y reproducibilidad (R27): ninguna cadena lleva la ruta del espacio de trabajo ni «\\» como separador."""
    raw = base_run.text("gap-coverage.json")
    assert str(base_run.ws) not in raw and base_run.ws.as_posix() not in raw, "el archivo contiene la ruta de trabajo"
    assert "\\\\" not in raw, "el archivo contiene «\\» (rutas con el separador de Windows)"
    manifest = base_run.coverage().get("generated_from", {}).get("manifest")
    assert manifest == "monolith/migration-manifest.json", f"generated_from.manifest = {manifest!r}"


# ---------------------------------------------------------------------------
# R16.7: GAP-03 y GAP-14 llegan como máximo a `parcial` con cualquier evidencia
# ---------------------------------------------------------------------------

def test_gap_03_with_complete_evidence_is_still_parcial(base_run):
    """
    R16.7: la salida real del Skill 03 cumple todas las condiciones de cierre de GAP-03 (tabla DynamoDB con TTL,
    función del authorizer y parámetro `RevocationFailMode`), así que no falta ninguna, y aun así sale `parcial`.
    """
    entry = base_run.entries().get("GAP-03")
    assert entry is not None, "GAP-03 no aparece en gap-coverage.json"
    assert entry["max_status"] == "parcial"
    assert entry["missing"] == [], f"la evidencia de GAP-03 debería estar completa: {entry['missing']}"
    assert entry["status"] == "parcial", f"GAP-03 salió {entry['status']}"
    assert any(i["file"].endswith("strangler/template-authorizer.yaml") for i in entry["evidence"])


def test_gap_14_with_complete_evidence_injected_is_still_parcial(reduced_run):
    """R16.7: en una copia donde un archivo cumple por completo la regla de GAP-14, GAP-14 no pasa de `parcial`."""
    entry = reduced_run.entries().get("GAP-14")
    assert entry is not None, f"GAP-14 no aparece en gap-coverage.json\n{reduced_run.tail()}"
    assert entry["max_status"] == "parcial"
    assert entry["missing"] == [], f"la evidencia inyectada es completa: {entry['missing']}"
    assert entry["status"] == REDUCED_STATUS["GAP-14"], f"GAP-14 salió {entry['status']}"
    assert any(i["file"].endswith(IDEMPOTENCY_FILE) for i in entry["evidence"])


def test_deployment_ready_does_not_depend_on_the_gaps(base_run):
    """
    Decisión 4. Control (pasa hoy): con las plantillas válidas el informe dice `deployment_ready: true` aunque
    haya brechas `sin_automatizar` (GAP-14). Protege contra una implementación que ate el informe a las brechas.
    """
    report = json.loads(base_run.text("validation-report.json"))
    assert report["deployment_ready"] is True, base_run.tail()


# ---------------------------------------------------------------------------
# Estados esperados para el Monolito_Referencia (tabla del diseño)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("gap_id", SKILL_01_TO_04_GAPS)
def test_status_matches_the_design_table_for_the_reference_monolith(gap_id, base_run):
    """
    Tabla «Reglas de brecha (GapTracker)» de design.md, columna «Estado esperado», con la salida de los Skills 01 a 04.
    GAP-14 es `sin_automatizar` (ningún Skill la toca) aunque su tope sea `parcial`.
    """
    entry = base_run.entries().get(gap_id)
    assert entry is not None, f"{gap_id} no aparece en gap-coverage.json"
    assert entry["status"] == DESIGN_TABLE_STATUS[gap_id], (
        f"{gap_id}: {entry['status']} en lugar de {DESIGN_TABLE_STATUS[gap_id]}")


@pytest.mark.parametrize("gap_id", SKILL_05_OWN_GAPS)
def test_gaps_of_skill_05_artifacts_have_no_evidence_before_generating_them(gap_id, base_run):
    """
    La tabla espera `cerrada` en GAP-09, 10, 11 y 13 con `observability/` y `operations/` ya generadas (lo comprueban
    `test_s05_observability.py` y `test_s05_operations.py`). Sin ejecutar `--generate` esas carpetas no existen y las
    reglas de la matriz (todas piden un archivo o un recurso en ellas) dejan la brecha en `sin_automatizar`.
    """
    entry = base_run.entries().get(gap_id)
    assert entry is not None, f"{gap_id} no aparece en gap-coverage.json"
    assert entry["status"] == "sin_automatizar", f"{gap_id}: {entry['status']} sin observability/ ni operations/"


def test_reports_say_cobertura_prevista_and_never_cerrada_for_gaps_capped_at_parcial(base_run):
    """
    Decisión 4 del Skill 05: para las brechas con `max_status: parcial` el informe dice «cobertura prevista» y
    nunca «cerrada». Se lee de los reportes que el Validador escribe y de su consola.
    """
    capped = [i for i, g in matrix_gaps().items() if g["max_status"] == "parcial"]
    texts = {name: base_run.text(name) for name in ("validation-report.md", "validation-report.json", "deployment-checklist.md")}
    texts["consola"] = base_run.proc.stdout
    assert any("cobertura prevista" in _fold(t) for t in texts.values()), (
        "ningún informe usa «cobertura prevista» para las brechas con tope parcial")
    offenders = [f"{name}:{n}: {line.strip()[:100]}" for name, text in texts.items()
                 for n, line in enumerate(text.splitlines(), 1)
                 if any(i in line for i in capped) and re.search(r"\bcerrada\b", _fold(line))]
    assert not offenders, "una brecha con tope parcial aparece como cerrada:\n  " + "\n  ".join(offenders[:6])


# ---------------------------------------------------------------------------
# La evidencia es un recurso real, no una cadena de texto (hoy basta con un comentario)
# ---------------------------------------------------------------------------

def test_the_real_template_gives_gap_07_evidence_of_a_dbproxy_resource(base_run):
    """Control positivo de la salida real: GAP-07 cita `template-rds.yaml` y el recurso `AWS::RDS::DBProxy`."""
    entry = base_run.entries().get("GAP-07")
    assert entry is not None, "GAP-07 no aparece en gap-coverage.json"
    assert entry["missing"] == []
    cited = [i for i in entry["evidence"] if i["file"].endswith("persistence/template-rds.yaml")]
    assert any("AWS::RDS::DBProxy" in i["found"] for i in cited), f"evidencia de GAP-07: {entry['evidence']}"


def test_dbproxy_comments_and_lookalikes_are_not_evidence(reduced_run):
    """
    Con un `AWS::RDS::DBCluster` real y cuatro menciones de DBProxy que no son un recurso `AWS::RDS::DBProxy`
    (`# DBProxy`, un recurso comentado, el id lógico `DBProxy` de un tema SNS y la descripción), GAP-07 queda
    `sin_automatizar` (necesita las dos clases de recurso), no cita DBProxy como hallado y lo lista como faltante.
    """
    entry = reduced_run.entries().get("GAP-07")
    assert entry is not None, f"GAP-07 no aparece en gap-coverage.json\n{reduced_run.tail()}"
    assert entry["status"] == REDUCED_STATUS["GAP-07"], f"GAP-07 salió {entry['status']}"
    assert not any("DBProxy" in i["found"] for i in entry["evidence"]), f"evidencia: {entry['evidence']}"
    assert "DBProxy" in json.dumps(entry["missing"]), f"missing: {entry['missing']}"
    assert reduced_run.entries()["GAP-05"]["status"] == REDUCED_STATUS["GAP-05"]


# ---------------------------------------------------------------------------
# R19.3: los GAP-xx del Validador existen en la matriz y su descripción no los contradice
# ---------------------------------------------------------------------------

def test_the_validator_sources_use_only_gap_ids_that_exist_in_the_matrix():
    """R19.3. Control (pasa hoy): todo `GAP-NN` de los scripts del Skill es un id de la matriz."""
    ids = set(matrix_gaps())
    used = {f"{s.name}": set(GAP_ID.findall(s.read_text(encoding="utf-8-sig"))) for s in sorted(SCRIPTS.glob("*.py"))}
    unknown = {name: sorted(found - ids) for name, found in used.items() if found - ids}
    assert not unknown, f"identificadores que no están en la matriz: {unknown}"


def test_the_validator_sources_do_not_describe_a_gap_with_another_gap_topic():
    """R19.3, P-7: «connection pooling» (RDS Proxy) es GAP-07; hoy `CRITICAL_GAPS` lo llama GAP-01 (routing manual)."""
    problems = [p for s in sorted(SCRIPTS.glob("*.py"))
                for p in python_conflicts(s.name, s.read_text(encoding="utf-8-sig"))]
    assert not problems, "descripción que contradice la matriz:\n  " + "\n  ".join(problems[:8])


def test_the_validator_outputs_use_matrix_ids_and_do_not_contradict_their_descriptions(base_run):
    """R19.3: los reportes y la consola del Validador solo usan ids de la matriz y no los describen con el tema de otra."""
    ids = set(matrix_gaps())
    problems, unknown = [], set()
    for name in OUTPUT_FILES:
        text = base_run.text(name)
        unknown |= set(GAP_ID.findall(text)) - ids
        problems += json_conflicts(name, json.loads(text)) if name.endswith(".json") else text_conflicts(name, text)
    unknown |= set(GAP_ID.findall(base_run.proc.stdout)) - ids
    problems += text_conflicts("consola", base_run.proc.stdout)
    assert not unknown, f"identificadores que no están en la matriz: {sorted(unknown)}"
    assert not problems, "descripción que contradice la matriz:\n  " + "\n  ".join(problems[:8])


def test_connection_pooling_is_gap_07_and_gap_01_has_nothing_to_do_with_rds(base_run):
    """P-7 en la salida: la evidencia de GAP-07 está en `template-rds.yaml`; la de GAP-01, en las plantillas del API."""
    entries = base_run.entries()
    assert "GAP-01" in entries and "GAP-07" in entries, f"entradas: {sorted(entries)}"
    assert entries["GAP-07"]["evidence"], "GAP-07 sin evidencia de RDS Proxy"
    assert all(i["file"].endswith("persistence/template-rds.yaml") for i in entries["GAP-07"]["evidence"])
    for item in entries["GAP-01"]["evidence"]:
        assert "template-rds" not in item["file"] and "DBProxy" not in item["found"], f"GAP-01 cita {item}"


# ---------------------------------------------------------------------------
# Controles de las ayudas de este archivo (no ejercitan al Validador; pasan hoy)
# ---------------------------------------------------------------------------

def test_control_the_small_schema_is_valid_and_accepts_the_design_example():
    Draft202012Validator.check_schema(GAP_COVERAGE_SCHEMA)
    assert schema_errors(DESIGN_EXAMPLE) == []
    assert next(iter(DESIGN_EXAMPLE)) == "_warning" and "timestamp" not in DESIGN_EXAMPLE


def _example_with(mutate):
    document = copy.deepcopy(DESIGN_EXAMPLE)
    mutate(document)
    return document


@pytest.mark.parametrize("mutate", [
    lambda d: d.pop("gaps"),
    lambda d: d.pop("_warning"),
    lambda d: d.update(timestamp="2026-01-01T00:00:00Z"),
    lambda d: d.update(total_gaps="14"),
    lambda d: d["gaps"][0].update(status="resuelta"),
    lambda d: d["gaps"][0].pop("max_status"),
    lambda d: d["gaps"][0].update(id="GAP-9"),
    lambda d: d["gaps"][0]["evidence"][0].pop("found"),
    lambda d: d["gaps"][0].update(verifying_tests=[]),
    lambda d: d["gaps"][0].update(status="parcial", evidence=[]),
], ids=["sin-gaps", "sin-warning", "con-timestamp", "total-como-texto", "estado-fuera-del-dominio",
        "sin-max-status", "id-mal-formado", "evidencia-sin-found", "cerrada-sin-pruebas", "parcial-sin-evidencia"])
def test_control_the_small_schema_rejects_malformed_documents(mutate):
    assert schema_errors(_example_with(mutate)), "el esquema aceptó un documento mal formado"


def test_control_the_small_schema_accepts_a_sin_automatizar_gap_without_evidence():
    document = _example_with(lambda d: d["gaps"][0].update(status="sin_automatizar", evidence=[], verifying_tests=[]))
    assert schema_errors(document) == []


def test_control_topic_terms_come_from_the_matrix_titles_and_the_p7_note():
    """Cada brecha tiene al menos un término propio en su título de la matriz, y la nota de P-7 liga pooling con GAP-07."""
    matrix = load_matrix()
    assert set(TOPIC_TERMS) == set(matrix_gaps())
    for gap_id, gap in matrix_gaps().items():
        assert any(has_term(term, _fold(gap["title"])) for term in TOPIC_TERMS[gap_id]), f"{gap_id}: {gap['title']!r}"
    note = _fold(matrix["numbering_note"])
    assert "connection pooling" in note and "gap-07" in note and "rds proxy" in note


@pytest.mark.parametrize("text, expect_conflict", [
    ("- **GAP-01:** Connection pooling → RDS Proxy (`template-rds.yaml`)", True),
    ("- **GAP-07:** Connection pooling → RDS Proxy (`template-rds.yaml`)", False),
    ("Connection pooling (GAP-01)", True),
    ("GAP-01 (routing manual) y GAP-07 (RDS Proxy)", False),
    ("GAP-08 CORS: AllowedOrigins en uploads/template-s3.yaml", False),
    ("GAP-02 y GAP-03 solo llegan a parcial", False),
])
def test_control_the_description_detector_flags_only_a_description_of_another_gap(text, expect_conflict):
    assert bool(text_conflicts("texto", text)) is expect_conflict


def test_control_the_python_detector_reads_dict_values_keyed_by_gap_id():
    contradicting = 'GAPS = {\n    "GAP-01": {"description": "Connection pooling", "resolution": "RDS Proxy"},\n}\n'
    consistent = 'GAPS = {\n    "GAP-07": {"description": "Connection pooling", "resolution": "RDS Proxy"},\n}\n'
    assert python_conflicts("fuente", contradicting)
    assert python_conflicts("fuente", consistent) == []


def test_control_the_constant_detector_flags_a_fixed_number_of_gaps(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def f():\n    total_gaps_in_manifest = 14\n    return {'total': 14}\n", encoding="utf-8")
    good = tmp_path / "good.py"
    good.write_text("def f(matrix):\n    width = 14\n    return {'total': len(matrix['gaps'])}\n", encoding="utf-8")
    assert len(hardcoded_gap_totals(bad)) == 2
    assert hardcoded_gap_totals(good) == []


# ===========================================================================
# Tarea 16.9 (rojo): pruebas de mutación. Quitar evidencia solo puede bajar el estado de una brecha
# ===========================================================================
#
# R16.5, R16.7 y R21.2; Property 30 (design.md, «Correctness Properties»); cláusulas MET-2 (esfuerzo residual por
# estado de brecha) y RES (Skill 5). La propiedad opcional 16.10 (Property 29) no está aquí.
#
# Cómo funciona. La salida de los Skills 01 a 04 (fixture `chain_ws`, una vez por sesión) se completa una sola vez
# con `--generate all` (fixture `generated_all`: añade `observability/` y `operations/`). De esa salida se hacen
# copias reducidas (sin las fases 1 a 4 ni el rollback del Skill 03: la fase final define las mismas funciones y cada
# ejecución del Validador pasa cfn-lint por menos plantillas), se les aplica una mutación que QUITA evidencia y el
# Validador, con un `sam` falso al principio del `PATH`, las evalúa otra vez SIN `--generate`: el estado de cada brecha
# sale de los archivos que hay en disco. El resultado de cada combinación (base, mutaciones) se guarda con
# `functools.lru_cache`: una ejecución del Validador por combinación en toda la sesión, también para la propiedad.
#
# Mutaciones dirigidas (cada una edita una copia como texto, de modo que el resto del archivo queda igual):
#   dbproxy        quita de `persistence/template-rds.yaml` todo recurso `AWS::RDS::DBProxy`, lo que lo referencia
#                  (el destino del proxy) y la salida que lo exporta: GAP-07 pasa de `parcial` a `sin_automatizar`
#                  (sus dos condiciones, clúster y proxy, son una conjunción).
#   alarms         quita las tres alarmas de `AWS/Lambda` (Errors, Throttles, Duration) de la función `clientes` de la
#                  plantilla de observabilidad: GAP-09 pasa de `cerrada` a `parcial`. Hace falta quitar las tres: la
#                  regla de la matriz pide al menos una alarma POR FUNCIÓN, de modo que quitar solo una alarma de tres
#                  no cambia el estado (eso es `one_alarm`, que no puede subirlo y no se espera que lo baje).
#   dashboard      quita el tablero del módulo `reportes`: GAP-09 pasa a `parcial` (la regla pide un tablero por módulo).
#   tracing_off    cambia `Tracing: Active` por `Tracing: PassThrough` en la función prefirmada: GAP-09 pasa a `parcial`.
#                  `PassThrough` es el único valor válido que desactiva el trazado: la plantilla sigue sin Errores.
#   tracing_false  cambia `Tracing: Active` por `Tracing: false` en el authorizer, la lectura literal del encargo.
#                  `false` no es un valor válido de la propiedad y cfn-lint lo rechaza, de modo que esta mutación junta
#                  dos causas y solo se exige de ella que GAP-09 baje y que ninguna brecha suba ni cambie.
#   rule_emptied   vacía la regla de cierre de GAP-05 (`closed_when: []`) en `templates/gap-matrix.json` de una copia
#                  del Skill: «una lista vacía nunca se cumple» (`rules_note` de la matriz), así que GAP-05 pasa de
#                  `cerrada` a `parcial` aunque la evidencia siga en la salida.
#   file_emptied   vacía (0 bytes) `operations/LOCAL_DEV.md`, el archivo que sostiene la regla `contains` de GAP-13
#                  (`sam local start-api`): GAP-13 pasa de `cerrada` a `parcial` (queda `env.json`).
#   one_alarm      quita solo la alarma `Errors` de `servicios`. No tiene estado exigido: solo entra en la propiedad.
#
# «Vaciar una regla» es ambiguo en el diseño («vaciar `gap-coverage.json` de una regla»). Se cubren las dos lecturas
# que tienen efecto verificable: `rule_emptied` (la regla sin condiciones, la lectura más literal y la que fija la
# nota de la matriz) y `file_emptied` (el archivo que cumple una regla `contains`, sin contenido). Vaciar el propio
# `gap-coverage.json` no se prueba: el Validador lo reescribe entero en cada ejecución.
#
# Dos bases: `real` (la salida tal cual) y `forced` (una copia con evidencia completa inyectada para toda brecha cuyo
# `max_status` no es `cerrada`: una regla de cierre más, cumplida por un archivo de la copia). En `forced` ninguna
# brecha con tope `parcial` puede salir `cerrada` aunque no le falte nada (R16.7, R21.2).
#
# Contrato que fija este bloque (lo que el diseño no detalla): los nombres y la forma de las plantillas de
# `observability/` y de los archivos de `operations/` son los de `test_s05_observability.py` (tarea 16.11) y
# `test_s05_operations.py` (tarea 16.12); `gap-coverage.json` informa cada brecha como en las pruebas de arriba; y
# quitar evidencia no es un Error de validación: el código de salida sigue en 0 y `deployment_ready` en verdadero
# (decisiones 1 y 4), salvo en `tracing_false`, cuya plantilla rechaza cfn-lint.
#
# Hoy fallan por la razón esperada: `--generate` no existe (el Validador sale con código 2, «unrecognized arguments»).
# Las pruebas `test_control_...` validan las mutaciones y los detectores contra la salida real y pasan hoy.
#
# Uso:
#     python -m pytest skills/skill-05-validator/scripts/tests/test_s05_gap_tracking.py -q
import functools
from typing import Any, Callable, Optional, Tuple

from hypothesis import HealthCheck, Phase, example, given, settings
from hypothesis import strategies as st

from _test_support import cfn

OUT = "serverless-output"
OBS_TEMPLATE = "observability/template-observability.yaml"
LOCAL_DEV_GUIDE = "operations/LOCAL_DEV.md"
RDS_TEMPLATE = "persistence/template-rds.yaml"
AUTHORIZER_TEMPLATE = "strangler/template-authorizer.yaml"
PRESIGNED_TEMPLATE = "uploads/template-presigned-lambda.yaml"
FINAL_PHASE = "strangler/phases/template-api-phase-5.yaml"
FORCED_DIR = "forced-evidence"
SAM_LOCAL_COMMAND = "sam local start-api"
BASES = ("real", "forced")
#: Estados de la base `forced`: evidencia completa inyectada; GAP-14 sube de `sin_automatizar` a su tope.
FORCED_STATUS = {**DESIGN_TABLE_STATUS, "GAP-14": "parcial"}


# ---------------------------------------------------------------------------
# Edición de plantillas como texto (las mutaciones conservan el resto del archivo tal cual)
# ---------------------------------------------------------------------------

def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))  # sin conversión de fin de línea: la salida de los Skills usa LF


def _nodes(node: Any):
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from _nodes(value)
    elif isinstance(node, list):
        for value in node:
            yield from _nodes(value)


def _section_bounds(lines: List[str], section: str) -> Tuple[int, int]:
    starts = [(m.group(1), i) for i, line in enumerate(lines) if (m := re.match(r"^([A-Za-z]\w*):", line))]
    for k, (name, i) in enumerate(starts):
        if name == section:
            return i, (starts[k + 1][1] if k + 1 < len(starts) else len(lines))
    raise AssertionError(f"la plantilla no tiene la sección {section}")


def section_entries(text: str, section: str) -> Dict[str, Tuple[int, int]]:
    """{nombre: (primera línea, línea siguiente a la última)} de cada entrada de `Resources` o de `Outputs`."""
    lines = text.split("\n")
    start, end = _section_bounds(lines, section)
    entries, indent = [], None
    for i in range(start + 1, end):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        size = len(line) - len(line.lstrip())
        indent = size if indent is None else indent
        match = re.match(r"^\s*([A-Za-z0-9]+):\s*$", line)
        if size == indent and match:
            entries.append((match.group(1), i))
    blocks = {}
    for k, (name, first) in enumerate(entries):
        last = entries[k + 1][1] if k + 1 < len(entries) else end
        while last - 1 > first and (not lines[last - 1].strip() or lines[last - 1].lstrip().startswith("#")):
            last -= 1  # los comentarios y espacios que preceden a la entrada siguiente no son de esta
        blocks[name] = (first, last)
    return blocks


def drop_entries(text: str, section: str, names: List[str]) -> str:
    lines, blocks = text.split("\n"), section_entries(text, section)
    drop = {i for name in names for i in range(*blocks[name])}
    return "\n".join(line for i, line in enumerate(lines) if i not in drop)


def points_to(node: Any, logical_id: str) -> bool:
    """La expresión o el recurso usa `logical_id`: `Ref`, `Fn::GetAtt`, `${id}` de un `Fn::Sub` o `DependsOn`."""
    for sub in _nodes(node):
        if isinstance(sub, dict):
            attribute = sub.get("Fn::GetAtt")
            first = attribute[0] if isinstance(attribute, list) and attribute else str(attribute or "").split(".")[0]
            depends = sub.get("DependsOn")
            if sub.get("Ref") == logical_id or first == logical_id or depends == logical_id or (
                    isinstance(depends, list) and logical_id in depends):
                return True
        elif isinstance(sub, str) and re.search(r"\$\{" + re.escape(logical_id) + r"[.}]", sub):
            return True
    return False


# ---------------------------------------------------------------------------
# Lectura de la plantilla de observabilidad (mismos criterios que `test_s05_observability.py`)
# ---------------------------------------------------------------------------

def expression_text(node: Any, tpl: dict, depth: int = 0) -> str:
    """El JSON de una expresión más el valor por defecto de cada parámetro y el nombre de cada grupo de logs a los que apunta."""
    text = json.dumps(node, ensure_ascii=False, sort_keys=True)
    if depth > 2:
        return text
    parameters, resources = tpl.get("Parameters") or {}, tpl.get("Resources") or {}
    names = [s["Ref"] for s in _nodes(node) if isinstance(s, dict) and isinstance(s.get("Ref"), str)]
    names += re.findall(r"\$\{([A-Za-z0-9]+)\}", text)
    extra = []
    for name in names:
        spec = parameters.get(name)
        if isinstance(spec, dict) and "Default" in spec:
            extra.append(str(spec["Default"]))
        resource = resources.get(name)
        if isinstance(resource, dict) and resource.get("Type") == "AWS::Logs::LogGroup":
            extra.append(expression_text((resource.get("Properties") or {}).get("LogGroupName"), tpl, depth + 1))
    return " ".join([text] + extra)


def _dimensions(items: Any) -> Dict[str, Any]:
    return {d["Name"]: d.get("Value") for d in (items or []) if isinstance(d, dict) and "Name" in d}


def alarm_signals(props: dict) -> List[Tuple[Any, Any, Dict[str, Any]]]:
    """(espacio de nombres, métrica, dimensiones) de cada métrica de una alarma, directa o con `Metrics`."""
    found = []
    if "MetricName" in props:
        found.append((props.get("Namespace"), props["MetricName"], _dimensions(props.get("Dimensions"))))
    for item in props.get("Metrics") or []:
        stat_ = item.get("MetricStat") if isinstance(item, dict) else None
        if isinstance(stat_, dict):
            metric = stat_.get("Metric") or {}
            found.append((metric.get("Namespace"), metric.get("MetricName"), _dimensions(metric.get("Dimensions"))))
    return found


def function_alarm_ids(tpl: dict, module: str, metric: Optional[str] = None) -> List[str]:
    """Alarmas de `AWS/Lambda` (dimensión `FunctionName`) que nombran la función del módulo por su export `<Modulo>FunctionName`."""
    alias = _fold(f"{module.capitalize()}FunctionName")
    found = []
    for lid, resource in (tpl.get("Resources") or {}).items():
        if not (isinstance(resource, dict) and resource.get("Type") == "AWS::CloudWatch::Alarm"):
            continue
        for namespace, name, dims in alarm_signals(resource.get("Properties") or {}):
            if (namespace == "AWS/Lambda" and (metric is None or name == metric) and "FunctionName" in dims
                    and alias in _fold(expression_text(dims["FunctionName"], tpl))):
                found.append(lid)
                break
    return found


def module_dashboard_ids(tpl: dict, module: str) -> List[str]:
    """Tableros cuyo `DashboardName` nombra el módulo."""
    return [lid for lid, resource in (tpl.get("Resources") or {}).items()
            if isinstance(resource, dict) and resource.get("Type") == "AWS::CloudWatch::Dashboard"
            and module in _fold(expression_text((resource.get("Properties") or {}).get("DashboardName"), tpl))]


# ---------------------------------------------------------------------------
# Las mutaciones: cada una edita una COPIA de la salida (o de la matriz de una copia del Skill)
# ---------------------------------------------------------------------------

def drop_dbproxy(ws: Path) -> None:
    path = ws / OUT / RDS_TEMPLATE
    text = _read(path)
    tpl = cfn.load_template_text(text)
    resources = tpl["Resources"]
    proxies = [lid for lid, res in resources.items() if res.get("Type") == "AWS::RDS::DBProxy"]
    assert proxies, f"control: {RDS_TEMPLATE} no define ningún AWS::RDS::DBProxy que quitar"
    dependents = [lid for lid, res in resources.items()
                  if lid not in proxies and any(points_to(res, proxy) for proxy in proxies)]
    outputs = [name for name, out in (tpl.get("Outputs") or {}).items() if any(points_to(out, p) for p in proxies)]
    text = drop_entries(text, "Resources", proxies + dependents)
    _write(path, drop_entries(text, "Outputs", outputs) if outputs else text)


def drop_function_alarms(ws: Path, module: str, metric: Optional[str] = None) -> None:
    path = ws / OUT / OBS_TEMPLATE
    text = _read(path)
    ids = function_alarm_ids(cfn.load_template_text(text), module, metric)
    assert ids, f"control: {OBS_TEMPLATE} no trae alarmas de la función {module} (contrato de la tarea 16.11)"
    _write(path, drop_entries(text, "Resources", ids))


def drop_module_dashboard(ws: Path, module: str) -> None:
    path = ws / OUT / OBS_TEMPLATE
    text = _read(path)
    ids = module_dashboard_ids(cfn.load_template_text(text), module)
    assert ids, f"control: {OBS_TEMPLATE} no trae el tablero del módulo {module} (contrato de la tarea 16.11)"
    _write(path, drop_entries(text, "Resources", ids))


def set_tracing(ws: Path, relative: str, value: str) -> None:
    path = ws / OUT / relative
    text = _read(path)
    assert text.count("      Tracing: Active") == 1, f"control: {relative} ya no trae un solo `Tracing: Active`"
    _write(path, text.replace("      Tracing: Active", f"      Tracing: {value}", 1))


def empty_local_dev_guide(ws: Path) -> None:
    path = ws / OUT / LOCAL_DEV_GUIDE
    assert SAM_LOCAL_COMMAND in _read(path), f"control: {LOCAL_DEV_GUIDE} no trae `{SAM_LOCAL_COMMAND}` (tarea 16.12)"
    _write(path, "")


def empty_closing_rule(matrix_copy: dict, gap_id: str) -> None:
    gap = next(g for g in matrix_copy["gaps"] if g["id"] == gap_id)
    assert gap["closed_when"], f"control: {gap_id} no tiene regla de cierre que vaciar"
    gap["closed_when"] = []


@dataclass(frozen=True)
class Mutation:
    name: str
    how: str
    #: brecha -> estado exacto tras la mutación cuando la regla de la matriz lo fuerza (vacío: solo «no sube»)
    floors: Dict[str, str]
    on_workspace: Optional[Callable[[Path], None]] = None
    on_matrix: Optional[Callable[[dict], None]] = None
    #: plantillas de la salida que la mutación edita y que deben seguir sin Errores de cfn-lint
    templates: Tuple[str, ...] = ()
    #: False: la mutación deja una plantilla que cfn-lint rechaza (`Tracing: false`)
    valid: bool = True


MUTATIONS: Dict[str, Mutation] = {m.name: m for m in (
    Mutation("dbproxy", "quitar el recurso AWS::RDS::DBProxy (y su destino y su salida) de template-rds.yaml",
             {"GAP-07": "sin_automatizar"}, on_workspace=drop_dbproxy, templates=(RDS_TEMPLATE,)),
    Mutation("alarms", "quitar las tres alarmas de AWS/Lambda de la función clientes",
             {"GAP-09": "parcial"}, on_workspace=lambda ws: drop_function_alarms(ws, "clientes"),
             templates=(OBS_TEMPLATE,)),
    Mutation("dashboard", "quitar el tablero del módulo reportes",
             {"GAP-09": "parcial"}, on_workspace=lambda ws: drop_module_dashboard(ws, "reportes"),
             templates=(OBS_TEMPLATE,)),
    Mutation("tracing_off", "Tracing: PassThrough en la función prefirmada",
             {"GAP-09": "parcial"}, on_workspace=lambda ws: set_tracing(ws, PRESIGNED_TEMPLATE, "PassThrough"),
             templates=(PRESIGNED_TEMPLATE,)),
    Mutation("tracing_false", "Tracing: false en el authorizer (lectura literal; cfn-lint lo rechaza)",
             {"GAP-09": "parcial"}, on_workspace=lambda ws: set_tracing(ws, AUTHORIZER_TEMPLATE, "false"),
             valid=False),
    Mutation("rule_emptied", "closed_when vacío para GAP-05 en la matriz de una copia del Skill",
             {"GAP-05": "parcial"}, on_matrix=lambda m: empty_closing_rule(m, "GAP-05")),
    Mutation("file_emptied", "vaciar operations/LOCAL_DEV.md (la regla contains de GAP-13)",
             {"GAP-13": "parcial"}, on_workspace=empty_local_dev_guide),
    Mutation("one_alarm", "quitar solo la alarma Errors de la función servicios",
             {}, on_workspace=lambda ws: drop_function_alarms(ws, "servicios", "Errors"), templates=(OBS_TEMPLATE,)),
)}
DIRECTED = [name for name, mutation in MUTATIONS.items() if mutation.floors]


# ---------------------------------------------------------------------------
# Evidencia completa inyectada (base `forced`)
# ---------------------------------------------------------------------------

def forced_matrix() -> dict:
    """La matriz real con una regla de cierre más, cumplida por un archivo, para toda brecha cuyo tope no es `cerrada`."""
    forced = load_matrix()
    for gap in forced["gaps"]:
        if gap["max_status"] != "cerrada":
            rule = {"file": f"{FORCED_DIR}/{gap['id']}.txt"}
            gap["closed_when"] = list(gap["closed_when"]) + [rule]
            if not gap["partial_when"]:
                gap["partial_when"] = [dict(rule)]
    return forced


def inject_complete_evidence(ws: Path, forced: dict) -> List[str]:
    """Escribe en la copia los archivos que cumplen las reglas añadidas por `forced_matrix`; devuelve las brechas."""
    injected = []
    for gap in forced["gaps"]:
        for rule in gap["closed_when"] + gap["partial_when"]:
            if str(rule.get("file", "")).startswith(FORCED_DIR + "/"):
                path = ws / OUT / rule["file"]
                path.parent.mkdir(parents=True, exist_ok=True)
                _write(path, f"Evidencia completa inyectada por la prueba para {gap['id']}.\n")
                if gap["id"] not in injected:
                    injected.append(gap["id"])
    return injected


# ---------------------------------------------------------------------------
# Detectores del orden `cerrada` > `parcial` > `sin_automatizar`
# ---------------------------------------------------------------------------

def rises(before: Dict[str, str], after: Dict[str, str]) -> List[str]:
    """Brechas que desaparecen o cuyo estado SUBE de `before` a `after` (nunca debe pasar al quitar evidencia)."""
    problems = [f"{gap_id}: ausente tras la mutación" for gap_id in before if gap_id not in after]
    problems += [f"{gap_id}: {before[gap_id]} -> {after[gap_id]}" for gap_id in before
                 if gap_id in after and RANK[after[gap_id]] > RANK[before[gap_id]]]
    return problems


def cap_violations(entries: Dict[str, dict]) -> List[str]:
    """Brechas por encima de su tope: el `max_status` de la matriz (y el de la entrada) manda; una con tope `parcial` nunca es `cerrada`."""
    caps = {gap_id: gap["max_status"] for gap_id, gap in matrix_gaps().items()}
    problems = []
    for gap_id, entry in entries.items():
        for label, cap in (("matriz", caps.get(gap_id)), ("entrada", entry.get("max_status"))):
            if cap in RANK and RANK[entry.get("status", "cerrada")] > RANK[cap]:
                problems.append(f"{gap_id}: {entry.get('status')} por encima del tope {cap} ({label})")
    return problems


# ---------------------------------------------------------------------------
# Fixtures de sesión: `--generate all` y la tabla de resultados por combinación
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def generated_all(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """La cadena 01 a 04 completada una sola vez con `--generate all` (hoy el Validador rechaza la opción)."""
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_gap_generated_all"))
    proc = _run_skill(fake_sam_dir, ws, SKILL_DIR / "scripts" / "validate_infrastructure.py",
                      "--manifest", ws / "monolith" / "migration-manifest.json",
                      "--output", ws / OUT / "validation", "--generate", "all")
    return Run(ws, proc)


def require_generated(run: Run) -> None:
    """La generación terminó bien y escribió lo que las mutaciones editan; si no, la prueba falla por eso y no por un detalle posterior."""
    assert run.proc.returncode == 0, f"`--generate all` no terminó con código 0 (R17.1, R18.1):\n{run.tail()}"
    for relative in (OBS_TEMPLATE, LOCAL_DEV_GUIDE):
        assert (run.ws / OUT / relative).is_file(), f"`--generate all` no escribió {OUT}/{relative} (R17.1, R18.1):\n{run.tail()}"


def slim_workspace(source: Path, destination: Path) -> Path:
    """Copia reducida: sin las fases 1 a 4 ni el rollback del Skill 03 y sin informes previos (cada ejecución pasa cfn-lint por menos plantillas)."""
    def ignore(directory, names):
        relative = Path(directory).relative_to(source).as_posix()
        skipped = {n for n in names if n == "__pycache__"}
        if relative == OUT:
            skipped.add("validation")
        if relative == f"{OUT}/strangler":
            skipped.add("rollback")
        if relative == f"{OUT}/strangler/phases":
            skipped |= {n for n in names if n != Path(FINAL_PHASE).name}
        return skipped
    shutil.copytree(source, destination, ignore=ignore)
    return destination


@dataclass
class Outcome:
    """`gap-coverage.json` de una ejecución del Validador sobre una copia mutada."""
    run: Run
    entries: Dict[str, dict]

    @property
    def status(self) -> Dict[str, str]:
        return {gap_id: entry.get("status") for gap_id, entry in self.entries.items()}

    @property
    def ws(self) -> Path:
        return self.run.ws


@pytest.fixture(scope="session")
def lab(generated_all, tmp_path_factory, fake_sam_dir):
    """
    `lab(base, mutaciones)` -> `Outcome`: una copia reducida de lo generado, con evidencia inyectada si `base` es
    `forced`, las mutaciones aplicadas en ese orden y el Validador (sin `--generate`) sobre el resultado. Una sola
    ejecución por combinación: `functools.lru_cache`.
    """
    @functools.lru_cache(maxsize=None)
    def evaluate(base: str, names: Tuple[str, ...]) -> Outcome:
        require_generated(generated_all)
        root = tmp_path_factory.mktemp("s05_gap_mut")
        ws = slim_workspace(generated_all.ws, root / "ws")
        matrix_copy = forced_matrix() if base == "forced" else load_matrix()
        if base == "forced":
            inject_complete_evidence(ws, matrix_copy)
        for name in names:
            mutation = MUTATIONS[name]
            if mutation.on_workspace:
                mutation.on_workspace(ws)
            if mutation.on_matrix:
                mutation.on_matrix(matrix_copy)
        skill = copy_skill_with_matrix(root, matrix_copy) if (
            base == "forced" or any(MUTATIONS[n].on_matrix for n in names)) else SKILL_DIR
        run = run_validator(ws, fake_sam_dir, skill)
        outcome = Outcome(run, run.entries())
        bad = {gap_id: s for gap_id, s in outcome.status.items() if s not in STATUSES}
        assert not bad, f"estados fuera del dominio {STATUSES}: {bad}"
        return outcome
    return evaluate


# ---------------------------------------------------------------------------
# Punto de partida
# ---------------------------------------------------------------------------

def test_generate_all_writes_observability_and_operations_for_the_mutation_runs(generated_all):
    """R17.1, R18.1: `--generate all` termina con 0 y escribe la plantilla de observabilidad y la guía de desarrollo local."""
    require_generated(generated_all)
    for name in ("validation-report.json", "gap-coverage.json"):
        assert (generated_all.out / name).is_file(), f"la misma ejecución no escribió {name}\n{generated_all.tail()}"


def test_the_unmutated_copy_starts_from_the_design_table_so_that_lowering_is_visible(lab):
    """
    Punto de partida de Property 30. Con todo generado, el estado de las 14 brechas es el de la columna «Estado
    esperado» del diseño: cinco `cerrada` (GAP-05, 09, 10, 11 y 13), ocho `parcial` y GAP-14 `sin_automatizar`. Si
    todas estuvieran en `sin_automatizar` ninguna mutación podría bajar nada y la propiedad no diría nada.
    """
    before = lab("real", ())
    assert before.status == DESIGN_TABLE_STATUS, {g: s for g, s in before.status.items() if s != DESIGN_TABLE_STATUS[g]}
    assert list(before.status) == [g["id"] for g in load_matrix()["gaps"]]
    assert cap_violations(before.entries) == []


# ---------------------------------------------------------------------------
# R16.5: quitar la evidencia de una brecha baja SU estado y no cambia el de las demás
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", DIRECTED)
def test_removing_evidence_lowers_the_gap_that_depends_on_it_and_no_other(name, lab):
    """
    R16.5, R21.2: tras la mutación, la brecha que depende de esa evidencia queda en el estado que fija su regla (menor
    que el de partida), el de las demás brechas no cambia, ninguna sube y, si la plantilla sigue siendo válida, el
    código de salida sigue en 0 con `deployment_ready` verdadero (quitar evidencia no es un Error de validación, decisiones
    1 y 4) y cfn-lint no da Errores sobre lo que se editó (el estado baja por la evidencia, no por una plantilla rota).
    """
    mutation = MUTATIONS[name]
    before, after = lab("real", ()), lab("real", (name,))
    for gap_id, floor in mutation.floors.items():
        assert RANK[before.status[gap_id]] > RANK[floor], f"control: {gap_id} ya estaba en {before.status[gap_id]}"
        assert after.status[gap_id] == floor, (
            f"{name} ({mutation.how}): {gap_id} debía bajar de {before.status[gap_id]} a {floor} y salió {after.status[gap_id]}")
    changed = {g: (before.status[g], after.status.get(g)) for g in before.status
               if g not in mutation.floors and after.status.get(g) != before.status[g]}
    assert changed == {}, f"{name}: cambió el estado de brechas que no dependen de esa evidencia: {changed}"
    assert rises(before.status, after.status) == []
    assert cap_violations(after.entries) == []
    if mutation.valid:
        assert after.run.proc.returncode == 0, f"{name}: quitar evidencia no es un Error de validación\n{after.run.tail()}"
        assert json.loads(after.run.text("validation-report.json"))["deployment_ready"] is True
        for relative in mutation.templates:
            assert cfn.lint_errors(after.ws / OUT / relative) == [], f"{name}: la mutación dejó {relative} con Errores de cfn-lint"


def test_a_removed_dbproxy_is_reported_as_missing_and_is_no_longer_cited_as_evidence(lab):
    """R16.3, R16.5: sin el recurso `AWS::RDS::DBProxy`, GAP-07 ya no lo cita como hallado y lo lista como faltante."""
    entry = lab("real", ("dbproxy",)).entries["GAP-07"]
    assert not any("DBProxy" in item["found"] for item in entry["evidence"]), f"evidencia: {entry['evidence']}"
    assert "DBProxy" in json.dumps(entry["missing"]), f"missing: {entry['missing']}"


# ---------------------------------------------------------------------------
# R16.7: con evidencia completa, las brechas con tope `parcial` no pasan de `parcial`
# ---------------------------------------------------------------------------

def test_complete_evidence_injected_in_a_copy_never_closes_a_gap_capped_at_parcial(lab):
    """
    R16.7, R21.2: en una copia donde toda brecha con tope distinto de `cerrada` tiene su evidencia completa (GAP-03 con
    la salida real del Skill 03 y GAP-14 con un archivo inyectado, `missing` vacío), ninguna sale `cerrada`; GAP-14
    sube de `sin_automatizar` a `parcial` y se queda ahí.
    """
    forced = lab("forced", ())
    capped = [gap_id for gap_id, gap in matrix_gaps().items() if gap["max_status"] != "cerrada"]
    assert {"GAP-03", "GAP-14"} <= set(capped)
    assert [g for g in capped if forced.status[g] == "cerrada"] == [], "una brecha con tope parcial salió `cerrada`"
    for gap_id in ("GAP-03", "GAP-14"):
        assert forced.entries[gap_id]["missing"] == [], f"{gap_id}: la evidencia inyectada debía estar completa"
        assert forced.status[gap_id] == "parcial", f"{gap_id} salió {forced.status[gap_id]}"
    assert forced.status == FORCED_STATUS, {g: s for g, s in forced.status.items() if s != FORCED_STATUS[g]}
    assert cap_violations(forced.entries) == []


# ---------------------------------------------------------------------------
# Property 30
# ---------------------------------------------------------------------------

def chain_of(base: str, names: Tuple[str, ...]) -> List[Tuple[str, ...]]:
    """Sin mutar, tras la primera mutación (ya evaluada por una prueba dirigida; solo en `real`) y tras todas."""
    chain: List[Tuple[str, ...]] = [()]
    if base == "real" and len(names) > 1:
        chain.append(names[:1])
    if names:
        chain.append(names)
    return chain


@settings(max_examples=3, deadline=None, derandomize=True, database=None,
          suppress_health_check=[HealthCheck.too_slow], phases=(Phase.explicit, Phase.reuse, Phase.generate))
@given(base=st.sampled_from(BASES),
       names=st.lists(st.sampled_from(tuple(MUTATIONS)), min_size=2, max_size=3, unique=True).map(tuple))
@example(base="real", names=tuple(MUTATIONS))
@example(base="real", names=("alarms", "dbproxy"))
@example(base="forced", names=tuple(reversed(tuple(MUTATIONS))))
def test_property_30_removing_evidence_only_lowers_the_status_of_a_gap(base, names, lab):
    """
    **Validates: Requirements 16.5, 16.7, 21.2**

    Property 30. Sobre un conjunto de mutaciones generadas (subconjuntos de las dirigidas, en cualquier orden, sobre
    la salida real o sobre una copia con evidencia completa inyectada): (a) cada paso añade mutaciones y el estado
    de cada brecha es igual o menor en el orden `cerrada` > `parcial` > `sin_automatizar`, nunca mayor; (b) las
    brechas con `max_status: parcial` nunca producen `cerrada`, con ninguna evidencia; (c) las mutaciones se
    acumulan: cada brecha queda en el estado fijado por cualquiera de las mutaciones aplicadas.
    """
    chain = chain_of(base, names)
    outcomes = [lab(base, step) for step in chain]
    ids = [g["id"] for g in load_matrix()["gaps"]]
    steps = list(zip(chain, outcomes))
    for step, outcome in steps:
        assert list(outcome.status) == ids, f"{base} {step}: las brechas informadas no son las de la matriz: {list(outcome.status)}"
        assert cap_violations(outcome.entries) == [], f"{base} {step}"
    for (_, earlier), (step, later) in zip(steps, steps[1:]):
        assert rises(earlier.status, later.status) == [], f"{base}: al añadir mutaciones hasta {step} sube el estado de una brecha"
    final = outcomes[-1]
    for name in names:
        for gap_id, floor in MUTATIONS[name].floors.items():
            assert RANK[final.status[gap_id]] <= RANK[floor], (
                f"{base} {names}: tras {name} {gap_id} debía quedar en {floor} o menos y salió {final.status[gap_id]}")


# ---------------------------------------------------------------------------
# Controles de las mutaciones y de los detectores (no ejercitan al Validador; pasan hoy)
# ---------------------------------------------------------------------------

def _stage(source: Path, destination: Path, *relatives: str) -> Path:
    """Un espacio de trabajo mínimo con solo los archivos pedidos de la salida real."""
    for relative in relatives:
        target = destination / OUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / OUT / relative, target)
    return destination


def test_control_the_mutation_registry_has_the_five_mutations_of_the_task_and_real_gap_ids():
    """El registro cubre DBProxy, alarma, tablero, `Tracing` y regla vaciada, y cada brecha y estado nombrados existen."""
    assert {"dbproxy", "alarms", "dashboard", "tracing_off", "tracing_false", "rule_emptied", "file_emptied"} <= set(MUTATIONS)
    gaps = matrix_gaps()
    for mutation in MUTATIONS.values():
        assert mutation.on_workspace or mutation.on_matrix, mutation.name
        for gap_id, floor in mutation.floors.items():
            assert gap_id in gaps and floor in STATUSES and RANK[floor] < RANK[DESIGN_TABLE_STATUS[gap_id]], (mutation.name, gap_id)
    assert DIRECTED == [n for n, m in MUTATIONS.items() if m.floors] and "one_alarm" not in DIRECTED


def test_control_the_section_helpers_remove_whole_entries_and_keep_the_rest():
    text = ("Parameters:\n  P:\n    Type: String\n\nResources:\n  # primero\n  A:\n    Type: AWS::SNS::Topic\n"
            "  # segundo\n  B:\n    Type: AWS::SNS::Topic\n    Properties:\n      TopicName: b\n\nOutputs:\n  O:\n"
            "    Value: x\n  Q:\n    Value: y\n")
    assert list(section_entries(text, "Resources")) == ["A", "B"] and list(section_entries(text, "Outputs")) == ["O", "Q"]
    assert drop_entries(text, "Resources", ["A"]) == text.replace("  A:\n    Type: AWS::SNS::Topic\n", "")
    assert drop_entries(text, "Outputs", ["O"]) == text.replace("  O:\n    Value: x\n", "")
    assert cfn.load_template_text(drop_entries(text, "Resources", ["B"]))["Resources"] == {"A": {"Type": "AWS::SNS::Topic"}}
    assert points_to({"Ref": "B"}, "B") and points_to({"Fn::GetAtt": ["B", "Arn"]}, "B")
    assert points_to({"Fn::Sub": "x-${B.Arn}"}, "B") and points_to({"DependsOn": ["A", "B"]}, "B")
    assert not points_to({"Ref": "BB"}, "B") and not points_to({"Fn::Sub": "${BB}"}, "B")


def test_control_the_dbproxy_mutation_leaves_a_valid_template_without_the_proxy_or_what_uses_it(chain_ws, tmp_path):
    """Sobre `template-rds.yaml` real: sin `AWS::RDS::DBProxy`, sin su destino y sin su salida; el clúster y el secreto siguen y cfn-lint no da Errores."""
    ws = _stage(chain_ws, tmp_path / "ws", RDS_TEMPLATE)
    path = ws / OUT / RDS_TEMPLATE
    assert "AWS::RDS::DBProxy" in {r["Type"] for r in cfn.load_template(path)["Resources"].values()}
    MUTATIONS["dbproxy"].on_workspace(ws)
    after = cfn.load_template(path)
    types = {r["Type"] for r in after["Resources"].values()}
    assert not types & {"AWS::RDS::DBProxy", "AWS::RDS::DBProxyTargetGroup"}, types
    assert {"AWS::RDS::DBCluster", "AWS::SecretsManager::Secret"} <= types
    assert "DBProxyEndpoint" not in after["Outputs"] and "DBClusterEndpoint" in after["Outputs"]
    assert cfn.lint_errors(path) == []


def test_control_the_tracing_mutations_change_exactly_one_property_and_only_false_is_rejected_by_cfn_lint(chain_ws, tmp_path):
    """`PassThrough` deja la plantilla válida; `false` (la lectura literal) no: cfn-lint da un Error."""
    ws = _stage(chain_ws, tmp_path / "ws", PRESIGNED_TEMPLATE, AUTHORIZER_TEMPLATE)
    originals = {r: _read(ws / OUT / r) for r in (PRESIGNED_TEMPLATE, AUTHORIZER_TEMPLATE)}
    MUTATIONS["tracing_off"].on_workspace(ws)
    MUTATIONS["tracing_false"].on_workspace(ws)
    assert _read(ws / OUT / PRESIGNED_TEMPLATE) == originals[PRESIGNED_TEMPLATE].replace(
        "      Tracing: Active", "      Tracing: PassThrough", 1)
    assert _read(ws / OUT / AUTHORIZER_TEMPLATE) == originals[AUTHORIZER_TEMPLATE].replace(
        "      Tracing: Active", "      Tracing: false", 1)
    assert cfn.lint_errors(ws / OUT / PRESIGNED_TEMPLATE) == []
    assert cfn.lint_errors(ws / OUT / AUTHORIZER_TEMPLATE), "cfn-lint debía rechazar `Tracing: false`"


OBSERVABILITY_LIKE = """\
AWSTemplateFormatVersion: '2010-09-09'
Parameters:
  EnvironmentName:
    Type: String
    Default: taller
Resources:
  AlertsTopic:
    Type: AWS::SNS::Topic
  ClientesErrorsAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      Namespace: AWS/Lambda
      MetricName: Errors
      Dimensions:
        - Name: FunctionName
          Value: !ImportValue {'Fn::Sub': '${EnvironmentName}-ClientesFunctionName'}
  ClientesDurationAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      Namespace: AWS/Lambda
      MetricName: Duration
      Dimensions:
        - Name: FunctionName
          Value: !ImportValue {'Fn::Sub': '${EnvironmentName}-ClientesFunctionName'}
  ServiciosErrorsAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      Namespace: AWS/Lambda
      MetricName: Errors
      Dimensions:
        - Name: FunctionName
          Value: !ImportValue {'Fn::Sub': '${EnvironmentName}-ServiciosFunctionName'}
  ServiciosThrottlesAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      Namespace: AWS/Lambda
      MetricName: Throttles
      Dimensions:
        - Name: FunctionName
          Value: !ImportValue {'Fn::Sub': '${EnvironmentName}-ServiciosFunctionName'}
  ReportesDashboard:
    Type: AWS::CloudWatch::Dashboard
    Properties:
      DashboardName: !Sub '${EnvironmentName}-reportes'
      DashboardBody: '{"widgets": []}'
  ServiciosDashboard:
    Type: AWS::CloudWatch::Dashboard
    Properties:
      DashboardName: !Sub '${EnvironmentName}-servicios'
      DashboardBody: '{"widgets": []}'
"""


def test_control_the_alarm_and_dashboard_mutations_remove_only_what_they_name(tmp_path):
    """Sobre una plantilla de observabilidad de ejemplo: las alarmas de una función, una sola alarma o el tablero de un módulo."""
    ws = tmp_path / "ws"
    path = ws / OUT / OBS_TEMPLATE
    path.parent.mkdir(parents=True)

    def ids_after(mutate) -> List[str]:
        _write(path, OBSERVABILITY_LIKE)
        mutate()
        return list(cfn.load_template(path)["Resources"])

    everything = list(cfn.load_template_text(OBSERVABILITY_LIKE)["Resources"])
    assert ids_after(lambda: drop_function_alarms(ws, "clientes")) == [
        i for i in everything if i not in ("ClientesErrorsAlarm", "ClientesDurationAlarm")]
    assert ids_after(lambda: drop_function_alarms(ws, "servicios", "Errors")) == [
        i for i in everything if i != "ServiciosErrorsAlarm"]
    assert ids_after(lambda: drop_module_dashboard(ws, "reportes")) == [i for i in everything if i != "ReportesDashboard"]
    with pytest.raises(AssertionError, match="no trae alarmas"):
        drop_function_alarms(ws, "transacciones")


def test_control_the_rule_and_file_mutations_empty_only_what_they_name(tmp_path):
    """`rule_emptied` solo vacía `closed_when` de GAP-05 en la copia; `file_emptied` deja el archivo en 0 bytes."""
    original, mutated = load_matrix(), load_matrix()
    MUTATIONS["rule_emptied"].on_matrix(mutated)
    assert original["gaps"][4]["id"] == "GAP-05" and original["gaps"][4]["closed_when"]
    assert mutated["gaps"][4]["closed_when"] == [] and mutated["gaps"][4]["partial_when"] == original["gaps"][4]["partial_when"]
    assert [g for g in original["gaps"] if g["id"] != "GAP-05"] == [g for g in mutated["gaps"] if g["id"] != "GAP-05"]
    guide = tmp_path / "ws" / OUT / LOCAL_DEV_GUIDE
    guide.parent.mkdir(parents=True)
    _write(guide, f"Ejecuta `{SAM_LOCAL_COMMAND} --env-vars env.json`.\n")
    MUTATIONS["file_emptied"].on_workspace(tmp_path / "ws")
    assert guide.is_file() and guide.stat().st_size == 0


def test_control_the_rise_and_cap_detectors_flag_a_violation():
    """Los detectores de la propiedad no son vacuos: señalan una subida, una brecha ausente y un tope superado."""
    before = {"GAP-05": "cerrada", "GAP-07": "parcial", "GAP-14": "sin_automatizar"}
    assert rises(before, dict(before)) == []
    assert rises(before, {**before, "GAP-05": "parcial", "GAP-07": "sin_automatizar"}) == []
    assert rises(before, {**before, "GAP-14": "parcial"}) == ["GAP-14: sin_automatizar -> parcial"]
    assert rises(before, {**before, "GAP-07": "cerrada"}) == ["GAP-07: parcial -> cerrada"]
    assert rises(before, {"GAP-05": "cerrada", "GAP-14": "sin_automatizar"}) == ["GAP-07: ausente tras la mutación"]
    entry = {"status": "cerrada", "max_status": "cerrada"}
    assert cap_violations({"GAP-05": entry, "GAP-09": entry}) == []
    assert cap_violations({"GAP-03": entry}) == ["GAP-03: cerrada por encima del tope parcial (matriz)"]
    flagged = cap_violations({"GAP-03": {"status": "cerrada", "max_status": "parcial"}})
    assert len(flagged) == 2 and all(f.startswith("GAP-03: cerrada por encima del tope parcial") for f in flagged)
    within = {"GAP-03": {"status": "parcial", "max_status": "parcial"}, "GAP-14": {"status": "sin_automatizar", "max_status": "parcial"}}
    assert cap_violations(within) == []


def test_control_the_forced_matrix_gives_every_capped_gap_a_satisfiable_rule(tmp_path):
    """`forced`: toda brecha con tope distinto de `cerrada` gana una regla de cierre que cumple un archivo inyectado; las demás no cambian."""
    forced, real = forced_matrix(), load_matrix()
    capped = [g["id"] for g in real["gaps"] if g["max_status"] != "cerrada"]
    assert "GAP-03" in capped and "GAP-14" in capped and "GAP-05" not in capped
    ws = tmp_path / "ws"
    (ws / OUT).mkdir(parents=True)
    assert inject_complete_evidence(ws, forced) == capped
    for gap, original in zip(forced["gaps"], real["gaps"]):
        if gap["id"] in capped:
            extra = gap["closed_when"][len(original["closed_when"]):]
            assert extra == [{"file": f"{FORCED_DIR}/{gap['id']}.txt"}] and (ws / OUT / extra[0]["file"]).is_file()
            assert gap["closed_when"][:len(original["closed_when"])] == original["closed_when"]
        else:
            assert gap == original
    assert [g["max_status"] for g in forced["gaps"]] == [g["max_status"] for g in real["gaps"]]
