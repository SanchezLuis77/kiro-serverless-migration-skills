"""
generators.py: estrategias de Hypothesis compartidas por las pruebas de los Skills (T3, D-17).

Cada bloque de Skill añade aquí sus generadores. Hoy hay dos:

  manifests()       Manifiestos sintéticos del Analizador con módulos, endpoints, anti-patrones,
                    complejidades y destinos de cómputo aleatorios. Siguen el esquema ampliado de
                    design.md ("Data Models", `migration-manifest.json`) y cumplen sus invariantes:
                      I-1  summary.total_endpoints = suma de len(endpoints) de los módulos.
                      I-2  lambda + fargate + app_runner + requires_transformation = total.
                      I-3  summary.pattern_summary suma total_endpoints.
                      I-4  modules[].pattern_summary suma len(endpoints) del módulo.
                    Un manifiesto generado debe validar contra `migration-manifest.schema.json`;
                    si no valida, falla el esquema o falla este generador (R1.2).

  monolith_trees()  Árboles de código Flask sintéticos (`app/__init__.py` y un `routes.py` por
                    blueprint) que el Analizador procesa sin ejecutarlos. Un `MonolithTree` se
                    escribe en disco con `write(root)`; también se puede armar a mano con
                    `ModuleSpec` y `EndpointSpec` (por ejemplo, un monolito con empate de
                    puntuación de acoplamiento).

`manifest_bytes()` serializa un manifiesto como lo hace el Analizador (UTF-8, sangría de 2
espacios, sin escapar caracteres no ASCII), con o sin marca BOM.
"""
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

from hypothesis import strategies as st

BOM = b"\xef\xbb\xbf"

# ---------------------------------------------------------------------------
# Dominios del manifiesto
# ---------------------------------------------------------------------------

HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
LEVELS = ("high", "medium", "low")
COMPLEXITIES = ("low", "medium", "high", "very_high")
PATTERN_BY_COMPLEXITY = {
    "low": "capas_simples",
    "medium": "hexagonal",
    "high": "hexagonal",
    "very_high": "hexagonal",
}

#: (compute_target, requires_architectural_transformation, compute_target_rule) que el Analizador
#: puede producir. `default` si y solo si el destino es `lambda` por omisión; solo `lambda` con
#: AP-local-filesystem exige transformación, de modo que I-2 se cumple por construcción.
TARGET_CASES = (
    ("lambda", False, "default"),
    ("lambda", True, "default"),
    ("fargate", False, "unbounded-loop"),
    ("fargate", False, "temp-filesystem-state"),
    ("app_runner", False, "readonly-public-module"),
)

#: Anti-patrones del Analizador: código -> (gap_ids, severidad). Los enlaces son los de la
#: decisión P-7 (AP-session-flask no tiene brecha).
ANTI_PATTERNS = {
    "AP-local-filesystem": (["GAP-02"], "critical"),
    "AP-strftime-sqlite": (["GAP-04"], "high"),
    "AP-session-flask": ([], "medium"),
    "AP-order-num-ts": (["GAP-14"], "medium"),
    "AP-token-blacklist": (["GAP-03"], "high"),
    "AP-cross-blueprint": ([], "high"),
    "AP-in-memory-singleton": ([], "medium"),
}

_LAYERS = (
    ("db-layer", "Modelos SQLAlchemy, conexión a RDS Proxy, y lógica de persistencia."),
    ("auth-layer", "Validación JWT, DynamoDB blacklist, y lógica de autorización."),
    ("utils-layer", "Funciones auxiliares y utilerías sin dependencias de Flask."),
)

_MONOLITH_PATHS = ("/workspace/monolith", "C:\\Users\\dev\\monolito", "/home/dev/mi monolito")

# Texto libre con caracteres no ASCII (acentos, flecha de dependencia, marca de verificación) para
# que las pruebas de codificación y de BOM tengan algo que romper.
_TEXT_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,;:-_()/'ñáéíóúÁÉÍÓÚ→✓"
_text = st.text(alphabet=_TEXT_ALPHABET, min_size=1, max_size=50)
_identifier = st.from_regex(r"[a-z][a-z0-9_]{1,9}", fullmatch=True)


def manifest_bytes(manifest: dict, *, bom: bool = False) -> bytes:
    """Serialización del Analizador (UTF-8, sangría de 2, sin escapar no ASCII), con o sin BOM."""
    raw = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
    return BOM + raw if bom else raw


# ---------------------------------------------------------------------------
# manifests()
# ---------------------------------------------------------------------------

def _anti_pattern(code: str, description: str, location: str) -> dict:
    gap_ids, severity = ANTI_PATTERNS[code]
    return {
        "code": code,
        "description": description,
        "gap_ids": list(gap_ids),
        "severity": severity,
        "location": location,
    }


@st.composite
def _endpoint(draw, module: str, func_name: str) -> dict:
    target, requires, rule = draw(st.sampled_from(TARGET_CASES))
    complexity = draw(st.sampled_from(COMPLEXITIES))
    auth_required = draw(st.booleans())
    admin_required = auth_required and draw(st.booleans())
    suffix = draw(st.sampled_from(["", "/{item_id}", "/{item_id}/detalle"]))

    codes = draw(st.lists(st.sampled_from(sorted(ANTI_PATTERNS)), unique=True, max_size=3))
    if requires and "AP-local-filesystem" not in codes:
        codes.append("AP-local-filesystem")
    anti_patterns = [_anti_pattern(code, draw(_text), draw(_text)) for code in codes]

    return {
        "id": f"{module}.{func_name}",
        "method": draw(st.sampled_from(HTTP_METHODS)),
        "path": f"/api/{module}/{func_name}{suffix}",
        "auth_required": auth_required,
        "admin_required": admin_required,
        "compute_target": target,
        "compute_target_rule": rule,
        "migration_complexity": complexity,
        "recommended_pattern": PATTERN_BY_COMPLEXITY[complexity],
        "requires_architectural_transformation": requires,
        "anti_patterns": anti_patterns,
    }


def _pattern_summary(endpoints: Iterable[dict]) -> dict:
    endpoints = list(endpoints)
    return {
        "capas_simples": sum(1 for ep in endpoints if ep["recommended_pattern"] == "capas_simples"),
        "hexagonal": sum(1 for ep in endpoints if ep["recommended_pattern"] == "hexagonal"),
    }


@st.composite
def _module(draw, name: str, all_names: Sequence[str], max_endpoints: int) -> dict:
    func_names = draw(st.lists(_identifier, min_size=1, max_size=max_endpoints, unique=True))
    endpoints = [draw(_endpoint(name, func_name)) for func_name in func_names]
    others = [other for other in all_names if other != name]
    targets = draw(st.lists(st.sampled_from(others), unique=True, max_size=2)) if others else []
    return {
        "name": name,
        "url_prefix": f"/api/{name}",
        "cohesion": draw(st.sampled_from(LEVELS)),
        "isolation": draw(st.sampled_from(LEVELS)),
        "cross_blueprint_imports": [f"{name} → {target}" for target in targets],
        "pattern_summary": _pattern_summary(endpoints),
        "endpoints": endpoints,
    }


@st.composite
def _service(draw, name: str) -> dict:
    singleton = draw(st.booleans())
    return {
        "name": f"{name}_service",
        "file": f"app/services/{name}_service.py",
        "anti_patterns": [_anti_pattern("AP-in-memory-singleton", draw(_text), draw(_text))] if singleton else [],
    }


def _summary(modules: List[dict], services: List[dict]) -> dict:
    endpoints = [ep for module in modules for ep in module["endpoints"]]
    counts: Dict[str, int] = {}
    for ep in endpoints:
        for ap in ep["anti_patterns"]:
            counts[ap["code"]] = counts.get(ap["code"], 0) + 1
    for service in services:
        for ap in service["anti_patterns"]:
            counts[ap["code"]] = counts.get(ap["code"], 0) + 1
    requires = sum(1 for ep in endpoints if ep["requires_architectural_transformation"])
    return {
        "total_endpoints": len(endpoints),
        "lambda_candidates": sum(
            1 for ep in endpoints
            if ep["compute_target"] == "lambda" and not ep["requires_architectural_transformation"]),
        "fargate_candidates": sum(1 for ep in endpoints if ep["compute_target"] == "fargate"),
        "app_runner_candidates": sum(1 for ep in endpoints if ep["compute_target"] == "app_runner"),
        "requires_transformation": requires,
        "critical_blockers": sum(
            1 for ep in endpoints for ap in ep["anti_patterns"] if ap["severity"] == "critical"),
        "anti_pattern_summary": counts,
        "pattern_summary": _pattern_summary(endpoints),
    }


@st.composite
def _manifest(draw, max_modules: int, max_endpoints: int) -> dict:
    names = draw(st.lists(_identifier, min_size=1, max_size=max_modules, unique=True))
    modules = [draw(_module(name, names, max_endpoints)) for name in names]
    services = [draw(_service(name)) for name in draw(st.lists(_identifier, unique=True, max_size=3))]

    layer_indexes = draw(st.lists(st.sampled_from(range(len(_LAYERS))), unique=True, min_size=1))
    lambda_layers = [
        {
            "name": _LAYERS[i][0],
            "description": _LAYERS[i][1],
            "consumed_by": draw(st.one_of(st.just(["all_modules"]), st.just(list(names)))),
        }
        for i in sorted(layer_indexes)
    ]

    order = draw(st.permutations(names))
    migration_sequence = [
        {
            "phase": phase,
            "module": module,
            "justification": draw(_text),
            "prerequisites": [f"Completar Fase {phase - 1}"] if phase > 1 else [],
        }
        for phase, module in enumerate(order, start=1)
    ]

    analyzed_at = draw(st.datetimes(
        min_value=datetime(2026, 1, 1), max_value=datetime(2030, 12, 31), timezones=st.just(timezone.utc)))
    summary = _summary(modules, services)
    return {
        "metadata": {
            "analyzed_at": analyzed_at.isoformat(),
            "monolith_path": draw(st.sampled_from(_MONOLITH_PATHS)),
            "total_endpoints": summary["total_endpoints"],
            "analyzer_version": "1.1.0",
            "skill_version": "1.1.0",
            "warnings": draw(st.lists(_text, max_size=2)),
        },
        "summary": summary,
        "modules": modules,
        "lambda_layers": lambda_layers,
        "migration_sequence": migration_sequence,
        "services": services,
    }


def manifests(max_modules: int = 4, max_endpoints: int = 5) -> st.SearchStrategy:
    """Estrategia de manifiestos sintéticos válidos (de 1 a `max_modules` módulos)."""
    return _manifest(max_modules, max_endpoints)


# ---------------------------------------------------------------------------
# monolith_trees()
# ---------------------------------------------------------------------------

_MODULE_NAMES = ("alfa", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa")
_FUNCTION_NAMES = (
    "listar", "crear", "obtener", "actualizar", "eliminar", "buscar", "resumen", "exportar",
    "importar", "validar",
)


@dataclass(frozen=True)
class EndpointSpec:
    """Una función de ruta: `@<modulo>_bp.route(route, methods=[method])` y, opcionalmente, JWT."""
    func_name: str
    method: str = "GET"
    jwt_required: bool = False

    @property
    def route(self) -> str:
        return f"/{self.func_name}"


@dataclass(frozen=True)
class ModuleSpec:
    """Un blueprint. `imports` nombra los blueprints cuyo `routes.py` importa (acoplamiento lateral)."""
    name: str
    endpoints: Tuple[EndpointSpec, ...]
    imports: Tuple[str, ...] = ()

    @property
    def blueprint_var(self) -> str:
        return f"{self.name}_bp"

    def routes_source(self) -> str:
        lines = ["from flask import Blueprint, jsonify", "from flask_jwt_extended import jwt_required"]
        lines += [f"from app.blueprints.{other}.routes import datos_{other}" for other in self.imports]
        lines += ["", f"{self.blueprint_var} = Blueprint('{self.name}', __name__)", ""]
        for ep in self.endpoints:
            lines.append(f"@{self.blueprint_var}.route('{ep.route}', methods=['{ep.method}'])")
            if ep.jwt_required:
                lines.append("@jwt_required()")
            lines += [f"def {ep.func_name}():", "    return jsonify({'ok': True}), 200", ""]
        return "\n".join(lines)


@dataclass(frozen=True)
class MonolithTree:
    """
    Monolito Flask mínimo. `modules` está en el orden en que `create_app` registra los blueprints,
    que es el orden en que el Analizador los descubre.
    """
    modules: Tuple[ModuleSpec, ...]

    def init_source(self) -> str:
        lines = ["from flask import Flask", "", "", "def create_app():", "    app = Flask(__name__)"]
        for module in self.modules:
            lines.append(f"    from app.blueprints.{module.name}.routes import {module.blueprint_var}")
            lines.append(
                f"    app.register_blueprint({module.blueprint_var}, url_prefix='/api/{module.name}')")
        lines += ["    return app", ""]
        return "\n".join(lines)

    def files(self) -> Dict[str, str]:
        """Ruta relativa (con `/`) -> código fuente de cada archivo del árbol."""
        files = {"app/__init__.py": self.init_source(), "app/blueprints/__init__.py": ""}
        for module in self.modules:
            files[f"app/blueprints/{module.name}/__init__.py"] = ""
            files[f"app/blueprints/{module.name}/routes.py"] = module.routes_source()
        return files

    def write(self, root: Path) -> Path:
        """Escribe el árbol bajo `root` (UTF-8, LF) y devuelve `root`."""
        root = Path(root)
        for relative, source in self.files().items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8", newline="\n")
        return root


@st.composite
def _monolith_tree(draw, min_modules: int, max_modules: int) -> MonolithTree:
    names = draw(st.lists(st.sampled_from(_MODULE_NAMES), min_size=min_modules, max_size=max_modules, unique=True))
    modules = []
    for name in names:
        functions = draw(st.lists(st.sampled_from(_FUNCTION_NAMES), min_size=1, max_size=4, unique=True))
        endpoints = tuple(
            EndpointSpec(func, draw(st.sampled_from(HTTP_METHODS[:5])), draw(st.booleans()))
            for func in functions)
        others = [other for other in names if other != name]
        imports = draw(st.lists(st.sampled_from(others), unique=True, max_size=2)) if others else []
        modules.append(ModuleSpec(name, endpoints, tuple(imports)))
    return MonolithTree(tuple(modules))


def monolith_trees(min_modules: int = 1, max_modules: int = 5) -> st.SearchStrategy:
    """Estrategia de `MonolithTree`: de `min_modules` a `max_modules` blueprints en orden aleatorio."""
    return _monolith_tree(min_modules, max_modules)
