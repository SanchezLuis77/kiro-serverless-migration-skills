"""
test_s01_limitations.py: limitaciones declaradas del Analizador y las pruebas que las ejercitan.

Requisito R2.7: la sección "Heurísticas y limitaciones conocidas" de `SKILL.md` numera las
limitaciones (`L1`, `L2`, ...), y cada una tiene al menos una prueba `test_limitation_L<n>_...`
en este Skill. Cláusula del anteproyecto: OE3 (heurísticas y limitaciones documentadas) y ETI
(restricciones de compatibilidad).

Este archivo tiene dos partes:

1. `test_every_declared_limitation_has_a_test` lee `SKILL.md` en tiempo de ejecución, extrae las
   limitaciones declaradas y recorre (por AST) las pruebas de esta carpeta. Falla con un mensaje
   que nombra la sección si `SKILL.md` aún no la contiene.
2. Las pruebas `test_limitation_L<n>_...` ejecutan el Analizador real sobre monolitos sintéticos
   mínimos (texto que nunca se ejecuta) y fijan los DOS lados de cada limitación: lo que sí se
   reconoce y lo que, por la heurística, no.

Limitaciones previstas:

- L1: el bucle sin paginar solo se reconoce en `for x in <consulta>.all()`.
- L2: App Runner exige que TODO el módulo sea GET público y sin efectos secundarios.

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_limitations.py -v
"""
import ast
import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Dict, List, Optional

import pytest

from _test_support.markdown_text import markdown_sections

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS_DIR.parent
SKILL_DIR = SCRIPTS_DIR.parent
ANALYZER = SCRIPTS_DIR / "analyze_monolith.py"
SKILL_MD = SKILL_DIR / "SKILL.md"

SECTION_TITLE = "Heurísticas y limitaciones conocidas"
# Título comparado sin acentos ni mayúsculas (ver `markdown_text.title_matches`).
SECTION_PATTERN = r"heuristicas y limitaciones conocidas"

# Una limitación se declara al comienzo de un elemento: viñeta, número, encabezado o fila de tabla,
# con o sin negrita: `- **L1**: ...`, `L1.`, `### L1 ...`, `| L1 | ...`.
_DECLARATION = re.compile(
    r"^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+|#{1,6}[ \t]+|\|[ \t]*)?[*_`]*[ \t]*L(\d+)\b",
    re.MULTILINE,
)
_LIMITATION_TEST = re.compile(r"^test_limitation_L(\d+)_")


# ---------------------------------------------------------------------------
# Parte 1: cada limitación declarada en SKILL.md tiene una prueba
# ---------------------------------------------------------------------------

def declared_limitations(skill_md: str) -> Optional[List[int]]:
    """
    Números de las limitaciones declaradas en la sección "Heurísticas y limitaciones conocidas".
    Devuelve None si la sección no existe y [] si existe pero no numera ninguna.
    """
    bodies = markdown_sections(skill_md, SECTION_PATTERN)
    if not bodies:
        return None
    return sorted({int(number) for body in bodies for number in _DECLARATION.findall(body)})


def limitation_tests(tests_dir: Path) -> Dict[int, List[str]]:
    """Pruebas `test_limitation_L<n>_...` de la carpeta, por número `n` (lectura por AST)."""
    found: Dict[int, List[str]] = {}
    for path in sorted(tests_dir.rglob("test_*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                match = _LIMITATION_TEST.match(node.name)
                if match:
                    found.setdefault(int(match.group(1)), []).append(f"{path.name}::{node.name}")
    return found


def test_every_declared_limitation_has_a_test():
    """R2.7: cada limitación `L<n>` de SKILL.md tiene al menos una prueba `test_limitation_L<n>_...`."""
    declared = declared_limitations(SKILL_MD.read_text(encoding="utf-8-sig"))
    if declared is None:
        pytest.fail(
            f"skills/skill-01-analyzer/SKILL.md no contiene la sección "
            f"«{SECTION_TITLE}»: debe listar las reglas de Fargate, App Runner y cohesión y numerar "
            f"las limitaciones L1, L2, ... (R2.7; la escribe la tarea 4.16).",
            pytrace=False,
        )
    assert declared, (
        f"La sección «{SECTION_TITLE}» de SKILL.md no numera ninguna limitación (L1, L2, ...)."
    )
    tested = limitation_tests(TESTS_DIR)
    untested = [f"L{number}" for number in declared if number not in tested]
    assert not untested, (
        f"Limitaciones declaradas en SKILL.md sin ninguna prueba `test_limitation_L<n>_...` en "
        f"{TESTS_DIR.name}/: {untested}"
    )


@pytest.mark.parametrize("markdown, expected", [
    ("# Skill\n\n## Heurísticas y limitaciones conocidas\n\n- **L1**: a\n- **L2**: b\n", [1, 2]),
    ("## Heurísticas y limitaciones conocidas\n\n| Id | Texto |\n|---|---|\n| L1 | a |\n| L10 | b |\n", [1, 10]),
    ("## HEURISTICAS Y LIMITACIONES CONOCIDAS\n\n### L2. a\n\n**L1.** b\n\nVéase L3 en otra parte.\n", [1, 2]),
    ("## Heurísticas y limitaciones conocidas\n\nSin numerar.\n\n## Otra sección\n\n- L1: no cuenta\n", []),
])
def test_declared_limitations_are_read_from_the_section_only(markdown, expected):
    assert declared_limitations(markdown) == expected


def test_a_skill_md_without_the_section_declares_none():
    assert declared_limitations("# Skill\n\n## Prerrequisitos\n\n- L1: no es una sección de limitaciones\n") is None


def test_scanner_finds_the_limitation_tests_of_this_file():
    tested = limitation_tests(TESTS_DIR)
    for number in (1, 2):
        own = f"test_s01_limitations.py::test_limitation_L{number}_"
        assert any(name.startswith(own) for name in tested.get(number, [])), (
            f"el recorrido por AST no encontró las pruebas de L{number} de este archivo: {sorted(tested)}"
        )


# ---------------------------------------------------------------------------
# Monolitos sintéticos mínimos (texto que nunca se ejecuta)
# ---------------------------------------------------------------------------

# El Analizador toma como archivo de rutas el que declara `<módulo>_bp = Blueprint(...)`, igual que
# el monolito de referencia (`app/blueprints/<módulo>/routes.py`).
_ROUTES_HEADER = """\
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

{name}_bp = Blueprint('{name}', __name__)

"""


def write_monolith(root: Path, modules: Dict[str, str]) -> Path:
    """
    Escribe un monolito Flask mínimo con un blueprint por módulo. `modules` asocia el nombre del
    módulo con el código de sus rutas (sin importaciones). El blueprint se llama `<módulo>_bp` y
    el marcador `{name}` del código se reemplaza por el nombre del módulo.
    """
    app_dir = root / "app"
    blueprints_dir = app_dir / "blueprints"
    blueprints_dir.mkdir(parents=True)
    registrations = "".join(
        f"    from app.blueprints.{name}.routes import {name}_bp\n"
        f"    app.register_blueprint({name}_bp, url_prefix='/api/{name}')\n"
        for name in modules
    )
    (app_dir / "__init__.py").write_text(
        "from flask import Flask\n\ndef create_app():\n    app = Flask(__name__)\n"
        f"{registrations}    return app\n",
        encoding="utf-8",
    )
    for name, routes in modules.items():
        module_dir = blueprints_dir / name
        module_dir.mkdir()
        (module_dir / "__init__.py").write_text("", encoding="utf-8")
        (module_dir / "routes.py").write_text(
            _ROUTES_HEADER.format(name=name) + textwrap.dedent(routes).replace("{name}", name),
            encoding="utf-8",
        )
    return root


def analyze(monolith: Path, output: Path) -> Dict[str, dict]:
    """Ejecuta el Analizador por línea de comandos y devuelve los endpoints del manifiesto por id."""
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(monolith), "--output", str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, f"El Analizador terminó con {proc.returncode}\nSTDERR: {proc.stderr[-2000:]}"
    manifest = json.loads(output.read_text(encoding="utf-8"))
    endpoints = {ep["id"]: ep for module in manifest["modules"] for ep in module["endpoints"]}
    assert endpoints, "El monolito sintético no produjo ningún endpoint: revisa su estructura de blueprints"
    return endpoints


# ---------------------------------------------------------------------------
# L1: el bucle sin paginar solo se reconoce en `for x in <consulta>.all()`
# ---------------------------------------------------------------------------

def _loop_module(loop_code: str) -> str:
    """Un endpoint POST autenticado (nunca candidato a App Runner) cuyo cuerpo contiene `loop_code`."""
    body = textwrap.indent(textwrap.dedent(loop_code).strip("\n"), "    ")
    return (
        "@{name}_bp.route('/procesar', methods=['POST'])\n"
        "@jwt_required()\n"
        "def procesar():\n"
        "    total = 0\n"
        f"{body}\n"
        "    return jsonify({'total': total})\n"
    )


# Formas que SÍ se reconocen: un `for` cuyo iterable es una llamada `.all()` sin `limit` en la cadena.
L1_RECOGNIZED = {
    "model_query_all": """
        for orden in Orden.query.all():
            total += orden.total
    """,
    "session_query_filter_all": """
        for orden in db.session.query(Orden).filter(Orden.total > 0).all():
            total += orden.total
    """,
    "filter_by_order_by_all": """
        for orden in Orden.query.filter_by(estado='abierta').order_by(Orden.id).all():
            total += orden.total
    """,
}

# Formas que NO se reconocen. Unas son recorridos sin límite que la heurística no ve (falsos
# negativos: lista ya materializada, `while`, comprensiones, iteración directa de la consulta) y
# otras están acotadas a propósito (`.paginate()`, `.limit(n).all()`).
L1_NOT_RECOGNIZED = {
    "lista_ya_materializada": """
        ordenes = Orden.query.all()
        for orden in ordenes:
            total += orden.total
    """,
    "while_sobre_lista_materializada": """
        ordenes = Orden.query.all()
        i = 0
        while i < len(ordenes):
            total += ordenes[i].total
            i += 1
    """,
    "comprension_de_lista": """
        total = sum([orden.total for orden in Orden.query.all()])
    """,
    "expresion_generadora": """
        total = sum(orden.total for orden in Orden.query.all())
    """,
    "iteracion_directa_de_la_consulta": """
        for orden in Orden.query.filter_by(estado='abierta'):
            total += orden.total
    """,
    "paginate": """
        for orden in Orden.query.paginate(page=1, per_page=50).items:
            total += orden.total
    """,
    "limit_antes_de_all": """
        for orden in Orden.query.limit(100).all():
            total += orden.total
    """,
}


@pytest.fixture(scope="module")
def l1_endpoints(tmp_path_factory):
    root = tmp_path_factory.mktemp("l1")
    modules = {f"reconocido_{key}": _loop_module(code) for key, code in L1_RECOGNIZED.items()}
    modules.update({f"ignorado_{key}": _loop_module(code) for key, code in L1_NOT_RECOGNIZED.items()})
    return analyze(write_monolith(root / "monolith", modules), root / "manifest.json")


@pytest.mark.parametrize("form", sorted(L1_RECOGNIZED))
def test_limitation_L1_for_over_query_all_is_recognized_as_unbounded_loop(l1_endpoints, form):
    endpoint = l1_endpoints[f"reconocido_{form}.procesar"]
    assert endpoint["compute_target"] == "fargate"
    assert endpoint["requires_architectural_transformation"] is False


@pytest.mark.parametrize("form", sorted(L1_NOT_RECOGNIZED))
def test_limitation_L1_other_loop_forms_are_not_recognized(l1_endpoints, form):
    """La limitación: fuera de `for x in <consulta>.all()` el endpoint queda en Lambda, no en Fargate."""
    endpoint = l1_endpoints[f"ignorado_{form}.procesar"]
    assert endpoint["compute_target"] == "lambda"
    assert endpoint["requires_architectural_transformation"] is False


# ---------------------------------------------------------------------------
# L2: App Runner exige que TODO el módulo sea GET público sin efectos secundarios
# ---------------------------------------------------------------------------

_LISTAR = """\
@{name}_bp.route('/', methods=['GET'])
def listar():
    return jsonify({'items': []})
"""

L2_PUBLIC_READONLY = _LISTAR + """
@{name}_bp.route('/<int:item_id>', methods=['GET'])
def obtener(item_id):
    return jsonify(Item.query.get_or_404(item_id).to_dict())
"""

# Cada módulo mezcla un GET público de solo lectura con UN endpoint que rompe la condición.
L2_ONE_POST = _LISTAR + """
@{name}_bp.route('/', methods=['POST'])
def crear():
    return jsonify({'ok': True}), 201
"""

L2_ONE_AUTHENTICATED = _LISTAR + """
@{name}_bp.route('/privado', methods=['GET'])
@jwt_required()
def privado():
    return jsonify({'items': []})
"""

# Un GET público y sin autenticación que escribe: la sentencia de efecto secundario es lo único que cambia.
L2_SIDE_EFFECTS = {
    "session_add": "db.session.add(Visita())",
    "session_commit": "db.session.commit()",
    "session_delete": "db.session.delete(Visita.query.first())",
    "session_flush": "db.session.flush()",
    "session_merge": "db.session.merge(Visita())",
    "cache_set": "cache_service.set('visitas', 1)",
}


def _side_effect_module(statement: str) -> str:
    return _LISTAR + (
        "\n@{name}_bp.route('/visita', methods=['GET'])\n"
        "def registrar_visita():\n"
        f"    {statement}\n"
        "    return jsonify({'ok': True})\n"
    )


@pytest.fixture(scope="module")
def l2_endpoints(tmp_path_factory):
    root = tmp_path_factory.mktemp("l2")
    modules = {
        "publico_solo_lectura": L2_PUBLIC_READONLY,
        "con_un_post": L2_ONE_POST,
        "con_un_autenticado": L2_ONE_AUTHENTICATED,
    }
    modules.update({f"con_efecto_{key}": _side_effect_module(code) for key, code in L2_SIDE_EFFECTS.items()})
    return analyze(write_monolith(root / "monolith", modules), root / "manifest.json")


def _targets(endpoints: Dict[str, dict], module: str) -> Dict[str, str]:
    return {eid: ep["compute_target"] for eid, ep in endpoints.items() if eid.startswith(f"{module}.")}


def test_limitation_L2_module_of_public_readonly_gets_is_app_runner(l2_endpoints):
    assert _targets(l2_endpoints, "publico_solo_lectura") == {
        "publico_solo_lectura.listar": "app_runner",
        "publico_solo_lectura.obtener": "app_runner",
    }


def test_limitation_L2_one_post_endpoint_disqualifies_the_whole_module(l2_endpoints):
    """El GET público de solo lectura del módulo tampoco es App Runner: la regla es por módulo."""
    assert _targets(l2_endpoints, "con_un_post") == {
        "con_un_post.listar": "lambda",
        "con_un_post.crear": "lambda",
    }


def test_limitation_L2_one_authenticated_endpoint_disqualifies_the_whole_module(l2_endpoints):
    assert _targets(l2_endpoints, "con_un_autenticado") == {
        "con_un_autenticado.listar": "lambda",
        "con_un_autenticado.privado": "lambda",
    }


@pytest.mark.parametrize("effect", sorted(L2_SIDE_EFFECTS))
def test_limitation_L2_one_endpoint_with_side_effects_disqualifies_the_whole_module(l2_endpoints, effect):
    """Un GET público que escribe (base de datos o caché) saca a todo el módulo de App Runner."""
    module = f"con_efecto_{effect}"
    assert _targets(l2_endpoints, module) == {
        f"{module}.listar": "lambda",
        f"{module}.registrar_visita": "lambda",
    }
