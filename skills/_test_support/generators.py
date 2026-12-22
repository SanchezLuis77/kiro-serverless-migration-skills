"""
generators.py: estrategias de Hypothesis compartidas por las pruebas de los Skills (T3, D-17).

Cada bloque de Skill añade aquí sus generadores. Hoy hay tres:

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

  reference_row_sets()  Filas válidas para los cinco modelos del Monolito_Referencia (Propiedad 12,
                    R6.6; tarea 7.8), al final de este archivo: una especificación de columnas por
                    tabla (`REFERENCE_SCHEMA`), un generador de conjuntos de filas que respeta
                    longitudes, nulabilidad, valores por defecto, unicidad y claves foráneas
                    (padres primero), y dos conjuntos fijos (`typical_reference_rows()` y
                    `minimal_reference_rows()`).
"""
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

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


# ---------------------------------------------------------------------------
# Filas válidas por modelo del Monolito_Referencia (Propiedad 12, R6.6; tarea 7.8)
# ---------------------------------------------------------------------------
#
# `REFERENCE_SCHEMA` describe, tabla por tabla y en el orden de inserción (padres antes que hijos),
# las columnas de `monolith/app/models/` con lo que hace falta para generar valores válidos: tipo,
# longitud o precisión, nulabilidad, unicidad, clave foránea y valor por defecto del lado Python. Un
# control de `test_s02_postgres.py` lee los modelos reales con `ast` y exige que esta descripción sea
# igual a ellos, de modo que no se desvíe en silencio. Los tipos que usan los modelos son: Integer,
# String(n), Text, Boolean, DateTime, Numeric(10, 2) y Float (no hay Date ni Enum).
#
# Qué valores se generan, y por qué viajan igual entre un PostgreSQL real y el modelo:
#   - Numeric(10, 2): `Decimal` con exactamente 2 decimales (el mismo valor vuelve como `Decimal`).
#   - DateTime: sin zona horaria y con microsegundos (PostgreSQL `timestamp` los conserva).
#   - Float: finito, entre 0 y 1e6 y sin subnormales (el doble de PostgreSQL vuelve idéntico).
#   - String(n): de 1 a n caracteres; la mitad de las veces exactamente n, para ejercitar el límite.
#   - Boolean: `bool`. Integer: de 1 a 2**31 - 1. Contraseñas: cadenas de ejemplo, nunca reales.
# Una columna con valor por defecto constante puede omitirse: se espera el valor por defecto. Una
# columna con `default=datetime.utcnow` se da siempre (el reloj no es predecible). Un `None`
# explícito solo se genera donde la columna admite NULL y no tiene valor por defecto, porque el ORM
# trata un `None` como "sin valor" y aplicaría el valor por defecto.


class _Marker:
    """Centinela con nombre legible (aparece en los informes de Hypothesis)."""

    def __init__(self, name: str):
        self._name = name

    def __repr__(self) -> str:
        return self._name


NO_DEFAULT = _Marker("NO_DEFAULT")
#: `default=datetime.utcnow`: el valor depende del reloj, de modo que la fila debe darlo siempre.
UTCNOW = _Marker("UTCNOW")

INTEGER, STRING, TEXT, BOOLEAN, DATETIME, NUMERIC, FLOAT = (
    "integer", "string", "text", "boolean", "datetime", "numeric", "float")
COLUMN_KINDS = (INTEGER, STRING, TEXT, BOOLEAN, DATETIME, NUMERIC, FLOAT)


@dataclass(frozen=True)
class ColumnSpec:
    """Una columna: lo necesario para generar valores válidos y comparar la ida y vuelta."""
    name: str
    kind: str                          # uno de COLUMN_KINDS
    nullable: bool = False
    length: int = 0                    # String(n)
    precision: int = 0                 # Numeric(p, s)
    scale: int = 0
    primary_key: bool = False
    unique: bool = False
    references: str = ""               # "tabla.columna" de la clave foránea
    default: Any = NO_DEFAULT          # constante del lado Python, UTCNOW o NO_DEFAULT
    sample: str = ""                   # "email" o "hash": forma de ejemplo del valor

    @property
    def has_default(self) -> bool:
        return self.default is not NO_DEFAULT

    @property
    def has_constant_default(self) -> bool:
        return self.has_default and self.default is not UTCNOW

    @property
    def default_label(self) -> str:
        """"" sin valor por defecto, "utcnow" o `repr` de la constante: igual para el AST y SQLAlchemy."""
        if self.default is NO_DEFAULT:
            return ""
        return "utcnow" if self.default is UTCNOW else repr(self.default)

    def shape(self) -> tuple:
        """Forma comparable con la que extraen del monolito `ast` y los metadatos de SQLAlchemy."""
        return (self.kind, self.length, self.precision, self.scale, self.nullable,
                self.primary_key, self.unique, self.references, self.default_label)

    def expected_default(self) -> Any:
        """Valor que se lee de una fila que omitió esta columna (tipo igual al que devuelve el ORM)."""
        if self.kind == NUMERIC:
            return Decimal(repr(self.default))
        if self.kind == FLOAT:
            return float(self.default)
        return self.default


@dataclass(frozen=True)
class TableSpec:
    name: str
    columns: Tuple[ColumnSpec, ...]

    def column(self, name: str) -> ColumnSpec:
        return next(column for column in self.columns if column.name == name)

    def shapes(self) -> Dict[str, tuple]:
        return {column.name: column.shape() for column in self.columns}


_ID = ColumnSpec("id", INTEGER, primary_key=True)
_ACTIVE = ColumnSpec("activo", BOOLEAN, default=True)
_CREATED_AT = ColumnSpec("created_at", DATETIME, nullable=True, default=UTCNOW)
_UPDATED_AT = ColumnSpec("updated_at", DATETIME, nullable=True, default=UTCNOW)

#: Los cinco modelos del Monolito_Referencia en orden de inserción: una tabla va después de las que
#: referencia por clave foránea.
REFERENCE_SCHEMA: Tuple[TableSpec, ...] = (
    TableSpec("usuarios", (
        _ID,
        ColumnSpec("nombre", STRING, length=100),
        ColumnSpec("apellido", STRING, length=100),
        ColumnSpec("email", STRING, length=150, unique=True, sample="email"),
        ColumnSpec("password_hash", STRING, length=255, sample="hash"),
        ColumnSpec("rol", STRING, length=20, default="tecnico"),
        _ACTIVE, _CREATED_AT, _UPDATED_AT)),
    TableSpec("clientes", (
        _ID,
        ColumnSpec("nombre", STRING, length=100),
        ColumnSpec("apellido", STRING, length=100),
        ColumnSpec("email", STRING, nullable=True, length=150, unique=True, sample="email"),
        ColumnSpec("telefono", STRING, length=20),
        ColumnSpec("direccion", STRING, nullable=True, length=250),
        ColumnSpec("documento_identidad", STRING, nullable=True, length=30),
        _ACTIVE, _CREATED_AT, _UPDATED_AT)),
    TableSpec("servicios", (
        _ID,
        ColumnSpec("nombre", STRING, length=150),
        ColumnSpec("descripcion", TEXT, nullable=True),
        ColumnSpec("precio_base", NUMERIC, precision=10, scale=2, default=0.0),
        ColumnSpec("tiempo_estimado_horas", FLOAT, nullable=True, default=1.0),
        ColumnSpec("categoria", STRING, length=50, default="otro"),
        _ACTIVE, _CREATED_AT)),
    TableSpec("ordenes_trabajo", (
        _ID,
        ColumnSpec("numero_orden", STRING, length=20, unique=True),
        ColumnSpec("cliente_id", INTEGER, references="clientes.id"),
        ColumnSpec("tecnico_id", INTEGER, nullable=True, references="usuarios.id"),
        ColumnSpec("estado", STRING, length=20, default="pendiente"),
        ColumnSpec("descripcion_problema", TEXT),
        ColumnSpec("notas_tecnico", TEXT, nullable=True),
        ColumnSpec("tipo_equipo", STRING, nullable=True, length=100),
        ColumnSpec("marca_equipo", STRING, nullable=True, length=100),
        ColumnSpec("modelo_equipo", STRING, nullable=True, length=100),
        ColumnSpec("fecha_ingreso", DATETIME, nullable=True, default=UTCNOW),
        ColumnSpec("fecha_estimada", DATETIME, nullable=True),
        ColumnSpec("fecha_completado", DATETIME, nullable=True),
        ColumnSpec("archivo_adjunto", STRING, nullable=True, length=300),
        ColumnSpec("total", NUMERIC, nullable=True, precision=10, scale=2, default=0.0),
        _CREATED_AT, _UPDATED_AT)),
    TableSpec("detalles_orden", (
        _ID,
        ColumnSpec("orden_id", INTEGER, references="ordenes_trabajo.id"),
        ColumnSpec("servicio_id", INTEGER, references="servicios.id"),
        ColumnSpec("precio_unitario", NUMERIC, precision=10, scale=2),
        ColumnSpec("cantidad", INTEGER, default=1),
        ColumnSpec("notas", STRING, nullable=True, length=300),
        _CREATED_AT)),
)

REFERENCE_SCHEMA_BY_TABLE: Dict[str, TableSpec] = {table.name: table for table in REFERENCE_SCHEMA}


# --- Filas y conjuntos de filas -----------------------------------------------------------------

@dataclass
class GeneratedRow:
    """
    Una fila para un modelo. `values` son los argumentos del constructor del modelo (sin las
    columnas omitidas); `expected` es el valor que debe leerse de CADA columna: el insertado o, si
    se omitió, el valor por defecto o NULL.
    """
    table: str
    values: Dict[str, Any]
    expected: Dict[str, Any]

    @property
    def primary_key(self) -> int:
        return self.expected["id"]


@dataclass
class RowSet:
    """Filas de todas las tablas en orden de inserción (los padres antes que los hijos)."""
    rows: Tuple[GeneratedRow, ...]

    @property
    def tables(self) -> frozenset:
        return frozenset(row.table for row in self.rows)

    def for_table(self, table: str) -> List[GeneratedRow]:
        return [row for row in self.rows if row.table == table]


def build_row(table: str, values: Mapping[str, Any]) -> GeneratedRow:
    """
    Fila para `table` con los `values` dados y el valor esperado de cada columna. Lanza ValueError si
    la fila no sería válida: columna desconocida, cadena más larga que su límite, `None` donde no se
    admite o donde un valor por defecto lo sustituiría, columna obligatoria ausente o columna con
    `default=datetime.utcnow` ausente (su valor no es predecible).
    """
    spec = REFERENCE_SCHEMA_BY_TABLE[table]
    unknown = sorted(set(values) - {column.name for column in spec.columns})
    if unknown:
        raise ValueError(f"{table}: columnas que no existen: {', '.join(unknown)}")
    expected: Dict[str, Any] = {}
    for column in spec.columns:
        where = f"{table}.{column.name}"
        if column.name in values:
            value = values[column.name]
            if value is None and (not column.nullable or column.has_default):
                raise ValueError(f"{where}: None no es válido (no admite NULL o tiene valor por defecto)")
            if column.kind == STRING and value is not None and len(value) > column.length:
                raise ValueError(f"{where}: {len(value)} caracteres exceden el límite de {column.length}")
            expected[column.name] = value
        elif column.has_constant_default:
            expected[column.name] = column.expected_default()
        elif column.default is UTCNOW:
            raise ValueError(f"{where}: `default=datetime.utcnow` no es predecible, hay que darlo")
        elif column.nullable:
            expected[column.name] = None
        else:
            raise ValueError(f"{where}: columna obligatoria sin valor")
    return GeneratedRow(table, dict(values), expected)


# --- Estrategias de valores por tipo de columna --------------------------------------------------

#: Letras, dígitos, signos, acentos, `ñ`, flecha y marca de verificación (no ASCII), más comillas,
#: barra invertida, `%` y salto de línea, que rompen los textos mal escapados. Sin NUL (PostgreSQL
#: no lo admite en `text`) ni sustitutos.
_ROW_TEXT_ALPHABET = _TEXT_ALPHABET + "\"\\%\n"

_MIN_ID, _MAX_ID = 1, 10 ** 6
_INT_MAX = 2 ** 31 - 1
_DATETIME_MIN = datetime(1990, 1, 1)
_DATETIME_MAX = datetime(2100, 12, 31, 23, 59, 59, 999999)


def _string_values(length: int) -> st.SearchStrategy:
    """Cadenas de 1 a `length` caracteres; una de cada dos tiene exactamente `length`."""
    seed = st.text(alphabet=_ROW_TEXT_ALPHABET, min_size=1, max_size=8)
    at_limit = seed.map(lambda text: (text * length)[:length])
    return st.one_of(
        st.text(alphabet=_ROW_TEXT_ALPHABET, min_size=1, max_size=min(length, 40)), at_limit)


def _value_strategy(column: ColumnSpec) -> st.SearchStrategy:
    if column.sample == "email":
        return st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1,
                       max_size=20).map(lambda local: f"{local}@ejemplo.test")
    if column.sample == "hash":
        return st.text(alphabet="0123456789abcdef", min_size=8, max_size=64).map(
            lambda digits: f"hash-ejemplo${digits}")
    if column.kind == STRING:
        return _string_values(column.length)
    if column.kind == TEXT:
        return st.text(alphabet=_ROW_TEXT_ALPHABET, min_size=1, max_size=200)
    if column.kind == INTEGER:
        return st.integers(1, _INT_MAX)
    if column.kind == BOOLEAN:
        return st.booleans()
    if column.kind == DATETIME:
        return st.datetimes(min_value=_DATETIME_MIN, max_value=_DATETIME_MAX)
    if column.kind == NUMERIC:
        top = Decimal(10) ** (column.precision - column.scale) - Decimal(10) ** -column.scale
        return st.decimals(min_value=Decimal(0), max_value=top, places=column.scale,
                           allow_nan=False, allow_infinity=False)
    if column.kind == FLOAT:
        return st.floats(min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False,
                         allow_subnormal=False)
    raise ValueError(f"tipo de columna sin generador: {column.kind!r} ({column.name})")


def _draw_column(draw, column: ColumnSpec, count: int,
                 ids_by_table: Mapping[str, List[int]]) -> List[Tuple[bool, Any]]:
    """Para `count` filas, `(se_da, valor)` de la columna; `se_da` es falso si se omite."""
    if column.references:
        base = st.sampled_from(ids_by_table[column.references.split(".")[0]])
    else:
        base = _value_strategy(column)
    if column.unique:
        values = draw(st.lists(base, min_size=count, max_size=count, unique=True))
    else:
        values = [draw(base) for _ in range(count)]
    modes = ["value"]
    if column.nullable and not column.has_default:
        modes.append("null")
    if column.has_constant_default:
        modes.append("default")
    drawn = []
    for value in values:
        mode = draw(st.sampled_from(modes))
        if mode == "value":
            drawn.append((True, value))
        elif mode == "null":
            drawn.append((True, None))
        else:
            drawn.append((False, None))
    return drawn


@st.composite
def _row_set(draw, max_rows_per_table: int) -> RowSet:
    ids_by_table: Dict[str, List[int]] = {}
    rows = []
    for table in REFERENCE_SCHEMA:
        count = draw(st.integers(1, max_rows_per_table))
        ids = draw(st.lists(st.integers(_MIN_ID, _MAX_ID), min_size=count, max_size=count, unique=True))
        ids_by_table[table.name] = ids
        drawn = {column.name: _draw_column(draw, column, count, ids_by_table)
                 for column in table.columns if not column.primary_key}
        for index in range(count):
            values: Dict[str, Any] = {"id": ids[index]}
            for name, column_values in drawn.items():
                given, value = column_values[index]
                if given:
                    values[name] = value
            rows.append(build_row(table.name, values))
    return RowSet(tuple(rows))


def reference_row_sets(max_rows_per_table: int = 3) -> st.SearchStrategy:
    """
    Conjuntos de filas válidas para los cinco modelos del Monolito_Referencia: de 1 a
    `max_rows_per_table` filas por tabla, los padres primero y las claves foráneas apuntando a ids
    que existen en el mismo conjunto. Todas las tablas aparecen en cada conjunto (R6.6).
    """
    return _row_set(max_rows_per_table)


# --- Conjuntos fijos ----------------------------------------------------------------------------

def typical_reference_rows() -> RowSet:
    """Una fila "típica" por modelo con TODAS las columnas dadas (sin usar valores por defecto)."""
    ingreso = datetime(2024, 3, 15, 10, 30, 45, 123456)
    estimada = datetime(2024, 3, 20, 17, 0, 0, 500000)
    completado = datetime(2024, 3, 19, 9, 15, 30, 987654)
    creado = datetime(2024, 3, 1, 8, 0, 0, 1)
    actualizado = datetime(2024, 3, 2, 23, 59, 59, 999999)
    return RowSet((
        build_row("usuarios", {
            "id": 3, "nombre": "Marta", "apellido": "Quiñones", "email": "marta@ejemplo.test",
            "password_hash": "hash-ejemplo$0123456789abcdef", "rol": "admin", "activo": True,
            "created_at": creado, "updated_at": actualizado}),
        build_row("clientes", {
            "id": 5, "nombre": "Luis", "apellido": "Peña", "email": "luis@ejemplo.test",
            "telefono": "+57 300 000 0000", "direccion": "Calle 1 # 2-3, Apto 4",
            "documento_identidad": "12345678-9", "activo": False,
            "created_at": creado, "updated_at": actualizado}),
        build_row("servicios", {
            "id": 7, "nombre": "Cambio de pantalla",
            "descripcion": "Reemplazo del panel; incluye revisión del conector → ✓",
            "precio_base": Decimal("1234.50"), "tiempo_estimado_horas": 2.5,
            "categoria": "celular", "activo": True, "created_at": creado}),
        build_row("ordenes_trabajo", {
            "id": 11, "numero_orden": "OT-2024-0001", "cliente_id": 5, "tecnico_id": 3,
            "estado": "en_reparacion",
            "descripcion_problema": "La pantalla no enciende.\nSe oye el altavoz.",
            "notas_tecnico": "Conector flojo; se reemplazó.", "tipo_equipo": "Celular",
            "marca_equipo": "Marca Ejemplo", "modelo_equipo": "Modelo 1",
            "fecha_ingreso": ingreso, "fecha_estimada": estimada, "fecha_completado": completado,
            "archivo_adjunto": "uploads/OT-2024-0001/foto.jpg", "total": Decimal("2469.00"),
            "created_at": creado, "updated_at": actualizado}),
        build_row("detalles_orden", {
            "id": 13, "orden_id": 11, "servicio_id": 7, "precio_unitario": Decimal("1234.50"),
            "cantidad": 2, "notas": "Repuesto genérico", "created_at": creado}),
    ))


def minimal_reference_rows() -> RowSet:
    """Una fila por modelo con solo lo obligatorio: las demás columnas toman su valor por defecto o NULL."""
    creado = datetime(2025, 1, 1, 0, 0, 0)
    return RowSet((
        build_row("usuarios", {
            "id": 1, "nombre": "Ana", "apellido": "Mora", "email": "ana@ejemplo.test",
            "password_hash": "hash-ejemplo$00", "created_at": creado, "updated_at": creado}),
        build_row("clientes", {
            "id": 1, "nombre": "Beto", "apellido": "Rey", "telefono": "555",
            "created_at": creado, "updated_at": creado}),
        build_row("servicios", {"id": 1, "nombre": "Limpieza", "created_at": creado}),
        build_row("ordenes_trabajo", {
            "id": 1, "numero_orden": "OT-0", "cliente_id": 1, "descripcion_problema": "x",
            "fecha_ingreso": creado, "created_at": creado, "updated_at": creado}),
        build_row("detalles_orden", {
            "id": 1, "orden_id": 1, "servicio_id": 1, "precio_unitario": Decimal("0.01"),
            "created_at": creado}),
    ))


# ---------------------------------------------------------------------------
# jwt_tokens(): tokens emitidos por Flask-JWT-Extended (Propiedad 16, R8; tarea 10.2)
# ---------------------------------------------------------------------------
#
# `jwt_tokens()` entrega `IssuedToken` (definido en `_test_support/monolith_jwt.py`): la cadena que
# se presenta al authorizer en `.token` y los datos del token real del que parte. Los tokens los
# emite la biblioteca real Flask-JWT-Extended, en una aplicación Flask mínima configurada como el
# monolito (`monolith_jwt.py` cita los archivos de los que copia la configuración), de modo que
# `sub`, `jti` (UUID aleatorio por token), `iat`, `nbf`, `exp`, `type`, `fresh`, `rol` y `email` son
# los del monolito. Los tipos son los de `monolith_jwt.JWT_TOKEN_KINDS`:
#
#   valid, expired, tampered_signature, tampered_payload, alg_none, wrong_key, hs512
#
# La generación hace una emisión real por ejemplo; el `jti` cambia en cada emisión, por lo que una
# prueba no debe depender de un `jti` concreto. Vencimiento y vigencia son de al menos 5 minutos,
# de modo que el reloj no afecta al resultado. Ningún token sale sin `exp`: el monolito siempre lo
# escribe (`JWT_ACCESS_TOKEN_EXPIRES`), de modo que el caso queda fuera del generador.

from typing import Optional  # noqa: E402  (el bloque se añade al final sin tocar el encabezado del archivo)

_JWT_ROLES = ("admin", "tecnico")
_JWT_EMAIL_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
_JWT_MIN_SECONDS = 300
_JWT_MAX_SECONDS = 7 * 24 * 3600


@st.composite
def _jwt_token(draw, kinds: Sequence[str], secret: str):
    from _test_support import monolith_jwt

    kind = draw(st.sampled_from(tuple(kinds)))
    local = draw(st.text(alphabet=_JWT_EMAIL_ALPHABET, min_size=1, max_size=20))
    return monolith_jwt.issue_jwt(
        kind,
        user_id=draw(st.integers(1, 10 ** 6)),
        role=draw(st.sampled_from(_JWT_ROLES)),
        email=f"{local}@ejemplo.test",
        secret=secret,
        lifetime_seconds=draw(st.integers(_JWT_MIN_SECONDS, _JWT_MAX_SECONDS)),
        position=draw(st.integers(0, 10 ** 6)),
    )


def jwt_tokens(secret: Optional[str] = None, kinds: Optional[Sequence[str]] = None) -> st.SearchStrategy:
    """
    Estrategia de `monolith_jwt.IssuedToken`, uno por ejemplo, emitidos con Flask-JWT-Extended.

    `secret` es la clave configurada en el authorizer (por defecto `monolith_jwt.DEFAULT_JWT_SECRET`);
    `kinds` limita los tipos (por defecto todos: `monolith_jwt.JWT_TOKEN_KINDS`).
    """
    from _test_support import monolith_jwt

    return _jwt_token(
        tuple(kinds) if kinds is not None else monolith_jwt.JWT_TOKEN_KINDS,
        secret if secret is not None else monolith_jwt.DEFAULT_JWT_SECRET)


# --- MET-1: las ocho cifras y el orden de los casos (tarea 22.2; R20.16, R20.17, Property 43) -------------------------

MET1_RUNS = tuple((environment, variant) for environment in ("entregado", "comun")
                  for variant in ("with_declared_corrections", "as_delivered"))


@st.composite
def _met1_run(draw, allow_unmeasured: bool) -> dict:
    if allow_unmeasured and draw(st.booleans()):
        return {"status": "no medido", "reason": draw(st.sampled_from(("motor de Docker sin iniciar", "sin PostgreSQL")))}
    return {"status": "medido", "functional": draw(st.integers(min_value=0, max_value=29))}


def met1_figures(allow_unmeasured: bool = True) -> st.SearchStrategy:
    """Ocho ejecuciones por tratamiento (dos Entornos por dos Variantes): conteo de 0 a 29 y estado `medido` o `no medido`.

    Devuelve `{"t3": {(entorno, variante): ejecucion}, "baseline": {...}}`.
    """
    runs = st.fixed_dictionaries({key: _met1_run(allow_unmeasured) for key in MET1_RUNS})
    return st.fixed_dictionaries({"t3": runs, "baseline": runs})


def case_orders(case_ids: Sequence[str]) -> st.SearchStrategy:
    """Permutaciones del orden en que se ejecutan los casos funcionales."""
    return st.permutations(list(case_ids))


# --- MET-2: estado de las 14 brechas (tarea 23.1; R21.11, Property 35) ---------------------------------------------
GAP_IDS = tuple(f"GAP-{number:02d}" for number in range(1, 15))
GAP_STATUSES = ("cerrada", "parcial", "sin_automatizar")


def gap_status_vectors() -> st.SearchStrategy:
    """Un estado por cada una de las 14 brechas: `{"GAP-01": "cerrada", ..., "GAP-14": "sin_automatizar"}`."""
    return st.fixed_dictionaries({gap: st.sampled_from(GAP_STATUSES) for gap in GAP_IDS})