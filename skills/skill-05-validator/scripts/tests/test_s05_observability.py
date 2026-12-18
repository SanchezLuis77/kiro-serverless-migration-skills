"""
test_s05_observability.py: observabilidad en CloudWatch y X-Ray generada desde la salida de los Skills 02 a 04
(tarea 16.11, rojo).

Fija el contrato de `--generate observability` (R17.1 a R17.6; cláusulas OG, PLA, OE3, ALC-T y ALC-X; fila 10 de
`docs/ITERACION_SKILL_05.md`). Cada prueba ejecuta el Validador como subproceso sobre la salida real de los Skills
01 a 04 del Monolito_Referencia, generada una sola vez por sesión de pytest en una carpeta temporal, con un `sam`
falso al principio del `PATH` (cada `sam validate --lint` real tarda unos 8 s) y la carpeta del intérprete
después, donde pip instala `cfn-lint`. Solo `test_sam_validate_lint_accepts_the_generated_template` usa el `sam`
real.

Contrato que fijan estas pruebas, derivado de los nombres reales de la salida (no del diseño solo)
  * Entrada y salida. `--generate observability` genera y a continuación valida en la misma ejecución (el flujo de
    `SKILL.md` del diseño: un solo comando y luego se presenta el estado de las brechas). Escribe
    `serverless-output/observability/template-observability.yaml` y una guía Markdown en esa misma carpeta; no toca
    ningún otro archivo de la salida (el hash de los handlers no cambia, R17.2) y la plantilla no define funciones,
    roles ni recursos de `AWS::ApiGateway::*` (la cuenta no tiene `cloudwatchRoleArn`: sin registro de ejecución
    ni de acceso, sin `AWS::ApiGateway::Account`).
  * Funciones cubiertas: las 7 que definen las plantillas generadas: los 5 módulos de la fase final del Skill 03
    (`AuthFunction`, `ClientesFunction`, `ServiciosFunction`, `TransaccionesFunction`, `ReportesFunction`; cada
    uno exporta `${EnvironmentName}-<Modulo>FunctionName`), el authorizer (`${EnvironmentName}-jwt-authorizer`,
    que solo exporta `AuthorizerFunctionArn`) y la función prefirmada (`upload-presigned-url-${Environment}`, cuyo
    export lleva el nombre del stack). Una alarma, un filtro o un grupo de logs «es de» una función cuando la
    expresión que nombra a la función (la dimensión `FunctionName`, el `LogGroupName`) contiene alguno de sus
    alias (clase `Func`), seguida a través de `Ref` a parámetros (valor por defecto) y a grupos de logs.
  * Alarmas por función en `AWS/Lambda`: `Errors` (errores), `Throttles` (limitación de concurrencia) y `Duration`
    (duración), con la dimensión `FunctionName`. Del API (REST): `5XXError` y `Latency` en `AWS/ApiGateway` con la
    dimensión `ApiName` igual al nombre real del API (`${EnvironmentName}-api`) y, si hay `Stage`, igual a
    `prod`. Las métricas de un REST API no usan `ApiId` (esa es la dimensión de los HTTP API): `ApiId` se importa
    (diseño, C05.4) pero no puede ser la dimensión. De la capa de datos, en `AWS/RDS`: `DatabaseConnections` o
    `ClientConnections` con `ProxyName` (el nombre del proxy es el primer segmento del export
    `DBProxyEndpoint`) y `ServerlessDatabaseCapacity` o `ACUUtilization` con `DBClusterIdentifier` (el clúster no
    fija `DBClusterIdentifier`: su identificador es el primer segmento del export `DBClusterEndpoint`).
  * Un tablero (`AWS::CloudWatch::Dashboard`) por módulo del manifiesto: su `DashboardName` nombra el módulo y su
    cuerpo (`Fn::Sub` de un JSON con `widgets`) muestra la función de ese módulo. Un tema SNS recibe las acciones
    de todas las alarmas.
  * Filtros de métricas (`AWS::Logs::MetricFilter`) sobre el grupo de logs de cada función, con un espacio de
    nombres propio (no `AWS/...`). Grupo de logs con `RetentionInDays` por función: en la plantilla de
    observabilidad o, si la plantilla de la propia función ya lo define (el authorizer tiene `AuthorizerLogGroup`),
    allí. Ver «Ambigüedad» abajo.
  * R17.3: cada `Threshold` es `Ref` a un parámetro `Number` con `Default` (métricas distintas no comparten
    parámetro: sus unidades difieren) y cada `RetentionInDays` es `Ref` a un parámetro con un `Default` válido de
    CloudWatch Logs. La guía (cualquier `*.md` de `observability/`; el diseño no la nombra, se propone
    `OBSERVABILITY_GUIDE.md`) documenta el nombre y el valor por defecto de cada uno de esos parámetros.
  * R17.5 y R16: GAP-09 está en `gap-coverage.json` con `status` `cerrada` solo si hay alarma, tablero, filtro de
    métricas y `Tracing: Active` para cada función y cfn-lint no da Errores; si falta uno de los cuatro es
    `parcial` y `missing` nombra lo que falta; sin la carpeta `observability/` es `sin_automatizar`. Por la
    decisión 1 las advertencias no cambian el código de salida y por la 4 `deployment_ready` depende solo de los
    pasos de validación: faltar observabilidad no lo baja.
  * R17.4 (Property 31): si se añade una función a una plantilla de prueba y no se regenera, el Validador deja
    GAP-09 en `parcial` y `missing` nombra la alarma y el grupo de logs con retención de cada función añadida;
    con `--generate observability` vuelve a `cerrada`.

Ambigüedades y diferencias con el diseño (se reportan; las pruebas fijan lo que sigue)
  1. Guía: el diseño no define una guía de observabilidad (la disposición de `observability/` solo lista la
     plantilla); R17.3 dice «documentados en la guía». Se exige un Markdown generado en `observability/`.
  2. `ApiId`: el diseño pide leerlo con `Fn::ImportValue`, pero no sirve de dimensión de un REST API; se exige
     importarlo y usar `ApiName`.
  3. Authorizer: R17.4 pide un grupo de logs con retención por función dentro de la plantilla de observabilidad,
     pero `template-authorizer.yaml` ya define `AuthorizerLogGroup` con el mismo nombre; crear otro choca al
     desplegar. Las pruebas aceptan el grupo de la plantilla propia (control más abajo).
  4. Presigned y authorizer no exportan su nombre con el patrón `<Modulo>FunctionName` del diseño: se derivan de
     `AuthorizerFunctionArn` o del nombre fijo de la función.

Las pruebas `test_control_*` verifican las suposiciones de arriba contra la salida real y los ayudantes de este
archivo; pasan hoy. El resto falla hoy porque `--generate` no existe (el Validador sale con código 2, «unrecognized
arguments»).

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_observability.py -q
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest
from hypothesis import HealthCheck, Phase, example, given, settings
from hypothesis import strategies as st

from _test_support import cfn, policy
from _test_support.skill_registry import child_env

SCRIPTS = Path(__file__).resolve().parent.parent
SKILL_DIR = SCRIPTS.parent
SKILLS = SKILL_DIR.parent
REPO = SKILLS.parent
VALIDATOR = SCRIPTS / "validate_infrastructure.py"
MONOLITH = REPO / "monolith"
MATRIX = SKILL_DIR / "templates" / "gap-matrix.json"
S01 = SKILLS / "skill-01-analyzer" / "scripts" / "analyze_monolith.py"
S02 = SKILLS / "skill-02-persistence" / "scripts" / "generate_persistence.py"
S03 = SKILLS / "skill-03-strangler" / "scripts" / "generate_strangler.py"
S04 = SKILLS / "skill-04-uploads" / "scripts" / "generate_uploads.py"

pytestmark = pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")

OUT = "serverless-output"
OBS_DIR = "observability"
OBS_TEMPLATE = "observability/template-observability.yaml"
FINAL_PHASE = "strangler/phases/template-api-phase-5.yaml"
AUTHORIZER_TEMPLATE = "strangler/template-authorizer.yaml"
PRESIGNED_TEMPLATE = "uploads/template-presigned-lambda.yaml"
RDS_TEMPLATE = "persistence/template-rds.yaml"

#: Valores que acepta `RetentionInDays` de `AWS::Logs::LogGroup`.
CLOUDWATCH_RETENTION_DAYS = (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192,
                             2557, 2922, 3288, 3653)
#: Señal de Lambda (R17.1) y métrica de `AWS/Lambda` que la mide.
LAMBDA_SIGNALS = {"errores": "Errors", "limitación de concurrencia": "Throttles", "duración": "Duration"}
PROXY_CONNECTION_METRICS = {"DatabaseConnections", "ClientConnections"}
AURORA_CAPACITY_METRICS = {"ServerlessDatabaseCapacity", "ACUUtilization"}

#: Patrones (sobre texto sin acentos ni mayúsculas) con los que `missing` nombra cada elemento que falta.
ALARM_WORDS = r"alarma|alarm"
LOG_GROUP_WORDS = r"grupo de logs|grupo de registros|log ?group"
DASHBOARD_WORDS = r"tablero|dashboard"
FILTER_WORDS = r"filtro|metric ?filter"
TRACING_WORDS = r"tracing|trazado|x-ray|xray"

# Cadenas privadas armadas por partes: este archivo es público y no debe contenerlas completas.
FORBIDDEN_IN_OUTPUT = ("lsan" + "cheor", "C:" + "\\Users", "Desk" + "top", "/ho" + "me/")


# ---------------------------------------------------------------------------
# Funciones Lambda de la salida (inventario del contrato)
# ---------------------------------------------------------------------------

def fold(text: str) -> str:
    """Minúsculas y sin acentos."""
    decomposed = unicodedata.normalize("NFD", str(text))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


@dataclass(frozen=True)
class Func:
    """Una función Lambda de la salida y los alias con los que una expresión de la plantilla la nombra."""
    key: str
    aliases: Tuple[str, ...]
    module: Optional[str] = None
    own_template: Optional[str] = None  # plantilla propia que ya define su grupo de logs con retención

    def matches(self, text: str) -> bool:
        folded = fold(text)
        return any(fold(alias) in folded for alias in self.aliases)


MODULES = ("auth", "clientes", "servicios", "transacciones", "reportes")
MODULE_FUNCTIONS = [Func(m, (f"{m.capitalize()}FunctionName",), module=m) for m in MODULES]
AUTHORIZER = Func("authorizer", ("AuthorizerFunctionArn", "jwt-authorizer", "AuthorizerFunction"),
                  own_template=AUTHORIZER_TEMPLATE)
PRESIGNED = Func("presigned", ("presigned",))
FUNCTIONS = MODULE_FUNCTIONS + [AUTHORIZER, PRESIGNED]
FUNCTION_IDS = [f.key for f in FUNCTIONS]
all_functions = pytest.mark.parametrize("fn", FUNCTIONS, ids=FUNCTION_IDS)


# ---------------------------------------------------------------------------
# Lectura de plantillas
# ---------------------------------------------------------------------------

def walk(node: Any) -> Iterator[Any]:
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def typed(tpl: dict, resource_type: str) -> Dict[str, dict]:
    """Propiedades de los recursos de un tipo, por id lógico."""
    return {lid: (res.get("Properties") or {}) for lid, res in (tpl.get("Resources") or {}).items()
            if isinstance(res, dict) and res.get("Type") == resource_type}


def expand(node: Any, tpl: dict, depth: int = 0) -> str:
    """
    Todo lo que nombra una expresión: su JSON, el valor por defecto de cada parámetro al que apunta (con `Ref` o
    con `${Nombre}` de un `Fn::Sub`) y, para un `Ref` a un grupo de logs, el nombre de ese grupo.
    """
    text = json.dumps(node, ensure_ascii=False, sort_keys=True)
    if depth > 2:
        return text
    parameters, resources = tpl.get("Parameters") or {}, tpl.get("Resources") or {}
    names = [sub["Ref"] for sub in walk(node) if isinstance(sub, dict) and isinstance(sub.get("Ref"), str)]
    names += re.findall(r"\$\{([A-Za-z0-9]+)\}", text)
    extra = []
    for name in names:
        if isinstance(parameters.get(name), dict) and "Default" in parameters[name]:
            extra.append(str(parameters[name]["Default"]))
        resource = resources.get(name)
        if isinstance(resource, dict) and resource.get("Type") == "AWS::Logs::LogGroup":
            extra.append(expand((resource.get("Properties") or {}).get("LogGroupName"), tpl, depth + 1))
    return " ".join([text] + extra)


def resolved(node: Any, tpl: dict) -> Optional[str]:
    """El valor de una expresión con los parámetros por defecto, o None si depende de algo que no se conoce."""
    params = {**cfn.parameter_defaults(tpl), "AWS::Region": "us-east-1", "AWS::AccountId": "123456789012"}
    try:
        return cfn.resolve(node, params)
    except (KeyError, ValueError, TypeError):
        return None


def dimensions_of(dimensions: Any) -> Dict[str, Any]:
    return {d["Name"]: d.get("Value") for d in (dimensions or []) if isinstance(d, dict) and "Name" in d}


def alarm_metrics(props: dict) -> List[Tuple[Any, Any, Dict[str, Any]]]:
    """(espacio de nombres, métrica, dimensiones) de cada métrica de una alarma, directa o con `Metrics`."""
    found = []
    if "MetricName" in props:
        found.append((props.get("Namespace"), props["MetricName"], dimensions_of(props.get("Dimensions"))))
    for item in props.get("Metrics") or []:
        stat_ = item.get("MetricStat") if isinstance(item, dict) else None
        if isinstance(stat_, dict):
            metric = stat_.get("Metric") or {}
            found.append((metric.get("Namespace"), metric.get("MetricName"), dimensions_of(metric.get("Dimensions"))))
    return found


def alarms_on(tpl: dict, namespace: str, metrics, dimension: str, accept: Callable[[Any, dict], bool]) -> List[str]:
    """Ids de las alarmas sobre alguna de `metrics` de `namespace` cuya dimensión `dimension` cumple `accept`."""
    found = []
    for lid, props in typed(tpl, "AWS::CloudWatch::Alarm").items():
        for ns, metric, dims in alarm_metrics(props):
            if ns == namespace and metric in metrics and dimension in dims and accept(dims[dimension], tpl):
                found.append(lid)
                break
    return found


def function_alarms(tpl: dict, fn: Func, metric: str) -> List[str]:
    return alarms_on(tpl, "AWS/Lambda", {metric}, "FunctionName", lambda node, t: fn.matches(expand(node, t)))


def metric_filters(tpl: dict, fn: Func) -> List[str]:
    """Filtros válidos (patrón y transformación completos) sobre el grupo de logs de la función."""
    found = []
    for lid, props in typed(tpl, "AWS::Logs::MetricFilter").items():
        transformations = props.get("MetricTransformations")
        valid = (props.get("FilterPattern") is not None and isinstance(transformations, list) and transformations
                 and all(isinstance(t, dict) and t.get("MetricName") and t.get("MetricNamespace")
                         and t.get("MetricValue") is not None for t in transformations))
        if valid and fn.matches(expand(props.get("LogGroupName"), tpl)):
            found.append(lid)
    return found


def lambda_log_groups(tpl: dict, fn: Func) -> Dict[str, dict]:
    """Grupos `/aws/lambda/<función>` de la función en una plantilla."""
    groups = {}
    for lid, props in typed(tpl, "AWS::Logs::LogGroup").items():
        name = expand(props.get("LogGroupName"), tpl)
        if "/aws/lambda/" in name and fn.matches(name):
            groups[lid] = props
    return groups


def log_group_problem(obs: dict, fn: Func, own: Optional[dict]) -> Optional[str]:
    groups = lambda_log_groups(obs, fn)
    if own is not None:
        groups.update({f"(propia) {lid}": props for lid, props in lambda_log_groups(own, fn).items()})
    if not any(props.get("RetentionInDays") is not None for props in groups.values()):
        return f"{fn.key}: sin grupo de logs /aws/lambda/<función> con RetentionInDays"
    return None


def function_problems(obs: dict, fn: Func, own: Optional[dict] = None) -> List[str]:
    """Lo que le falta a una función en la plantilla de observabilidad: alarmas, filtro de métricas y grupo de logs."""
    problems = [f"{fn.key}: sin alarma de {label} (AWS/Lambda {metric})"
                for label, metric in LAMBDA_SIGNALS.items() if not function_alarms(obs, fn, metric)]
    if not metric_filters(obs, fn):
        problems.append(f"{fn.key}: sin filtro de métricas sobre su grupo de logs")
    problem = log_group_problem(obs, fn, own)
    return problems + ([problem] if problem else [])


def dashboard_body(props: dict) -> Optional[dict]:
    """El cuerpo del tablero como objeto JSON (con los `${...}` reemplazados), o None si no es un `Fn::Sub` o texto."""
    body = props.get("DashboardBody")
    if isinstance(body, dict) and "Fn::Sub" in body:
        spec = body["Fn::Sub"]
        body = spec if isinstance(spec, str) else spec[0]
    if not isinstance(body, str):
        return None
    try:
        return json.loads(re.sub(r"\$\{[^}]+\}", "x", body))
    except ValueError:
        return None


def module_dashboards(tpl: dict, fn: Func) -> List[str]:
    """Tableros cuyo nombre nombra el módulo de `fn` y cuyo cuerpo muestra su función."""
    return [lid for lid, props in typed(tpl, "AWS::CloudWatch::Dashboard").items()
            if fn.module and fold(fn.module) in fold(expand(props.get("DashboardName"), tpl))
            and fn.matches(expand(props.get("DashboardBody"), tpl))]


def used_parameters(tpl: dict) -> Dict[str, str]:
    """Parámetros a los que apuntan los umbrales (`Threshold`) y la retención (`RetentionInDays`), con su uso."""
    found = {}
    for lid, props in typed(tpl, "AWS::CloudWatch::Alarm").items():
        if isinstance(props.get("Threshold"), dict) and "Ref" in props["Threshold"]:
            found[props["Threshold"]["Ref"]] = "umbral"
    for lid, props in typed(tpl, "AWS::Logs::LogGroup").items():
        if isinstance(props.get("RetentionInDays"), dict) and "Ref" in props["RetentionInDays"]:
            found[props["RetentionInDays"]["Ref"]] = "retención"
    return found


def import_names(tpl: dict) -> Dict[str, Optional[str]]:
    """Cada `Fn::ImportValue` de la plantilla: nombre resuelto con los valores por defecto (None si no se puede)."""
    found = {}
    for node in walk(tpl):
        if isinstance(node, dict) and "Fn::ImportValue" in node:
            value = node["Fn::ImportValue"]
            found[json.dumps(value, sort_keys=True)] = resolved(value, tpl)
    return found


# ---------------------------------------------------------------------------
# Edición de plantillas como texto (las mutaciones conservan el resto del archivo tal cual)
# ---------------------------------------------------------------------------

def read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))  # sin conversión de fin de línea: la salida de los Skills usa LF


def top_level_sections(lines: List[str]) -> Dict[str, Tuple[int, int]]:
    """{sección: (línea de su clave, línea de la siguiente clave de nivel superior o fin)}."""
    starts = [(m.group(1), i) for i, line in enumerate(lines) if (m := re.match(r"^([A-Za-z]\w*):", line))]
    return {name: (i, starts[k + 1][1] if k + 1 < len(starts) else len(lines)) for k, (name, i) in enumerate(starts)}


def resource_blocks(text: str) -> Dict[str, Tuple[int, int]]:
    """{id lógico: (primera línea, línea siguiente al último)} de cada recurso de `Resources`."""
    lines = text.split("\n")
    start, end = top_level_sections(lines)["Resources"]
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
    for k, (lid, first) in enumerate(entries):
        last = entries[k + 1][1] if k + 1 < len(entries) else end
        while last - 1 > first and (not lines[last - 1].strip() or lines[last - 1].lstrip().startswith("#")):
            last -= 1  # los comentarios y espacios que preceden al siguiente recurso no son de este
        blocks[lid] = (first, last)
    return blocks


def remove_resources(text: str, ids: List[str]) -> str:
    lines, blocks = text.split("\n"), resource_blocks(text)
    drop = {i for lid in ids for i in range(*blocks[lid])}
    return "\n".join(line for i, line in enumerate(lines) if i not in drop)


def append_to_section(text: str, section: str, block: str) -> str:
    """Añade `block` al final de una sección de nivel superior (antes de las líneas en blanco que la cierran)."""
    lines = text.split("\n")
    start, end = top_level_sections(lines)[section]
    while end - 1 > start and not lines[end - 1].strip():
        end -= 1
    lines[end:end] = block.rstrip("\n").split("\n")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Ejecución del Validador
# ---------------------------------------------------------------------------

def fake_sam(directory: Path) -> Path:
    """`sam` falso que termina bien al instante (el paso de SAM no es lo que estas pruebas comprueban)."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sam.cmd").write_text("@echo off\r\necho valid SAM Template\r\nexit /b 0\r\n", encoding="ascii")
    posix = directory / "sam"
    posix.write_text("#!/bin/sh\necho 'valid SAM Template'\nexit 0\n", encoding="ascii")
    posix.chmod(posix.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return directory


def validator_env(fake_sam_dir: Path) -> Dict[str, str]:
    """`sam` falso primero y la carpeta del intérprete (donde pip instala cfn-lint) después, antes del `PATH` actual."""
    base = child_env()
    folders = [str(fake_sam_dir), str(Path(sys.executable).parent), base.get("PATH", "")]
    return child_env({"PATH": os.pathsep.join(folders)})


def run_skill(fake_sam_dir: Path, cwd: Path, script: Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(cwd), env=validator_env(fake_sam_dir),
                          timeout=900)


@dataclass
class Run:
    """Una ejecución del Validador sobre un espacio de trabajo de prueba."""
    ws: Path
    proc: subprocess.CompletedProcess = field(repr=False)

    @property
    def out(self) -> Path:
        return self.ws / OUT / "validation"

    def tail(self) -> str:
        return (f"código {self.proc.returncode}\nstdout: ...{self.proc.stdout[-600:]}"
                f"\nstderr: ...{self.proc.stderr[-400:]}")

    def json(self, name: str) -> dict:
        path = self.out / name
        assert path.is_file(), f"el Validador no escribió {name}\n{self.tail()}"
        return json.loads(path.read_text(encoding="utf-8-sig"))

    def entries(self) -> Dict[str, dict]:
        """`gaps[]` de `gap-coverage.json` por identificador."""
        document = self.json("gap-coverage.json")
        gaps = document.get("gaps")
        assert isinstance(gaps, list), (
            f"gap-coverage.json no informa `gaps` (estado y evidencia por brecha); sus claves son {sorted(document)}")
        return {g["id"]: g for g in gaps if isinstance(g, dict) and "id" in g}


def run_validator(ws: Path, fake_sam_dir: Path, *extra) -> Run:
    """El Validador sobre `ws` (`monolith/` y `serverless-output/`); el directorio de trabajo es `ws`."""
    proc = run_skill(fake_sam_dir, ws, VALIDATOR, "--manifest", ws / "monolith" / "migration-manifest.json",
                     "--output", ws / OUT / "validation", *extra)
    return Run(ws, proc)


def copy_workspace(source: Path, destination: Path) -> Path:
    shutil.copytree(source, destination, dirs_exist_ok=True, ignore=shutil.ignore_patterns("validation", "__pycache__"))
    return destination


def slim_copy(source: Path, destination: Path) -> Path:
    """
    Copia reducida de un espacio de trabajo: sin las fases 1 a 4 ni el rollback del Skill 03 (la fase final define
    las mismas funciones) y sin informes previos. Cada ejecución del Validador pasa cfn-lint por menos plantillas.
    """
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


def digests(root: Path, skip=(OBS_DIR, "validation")) -> Dict[str, str]:
    """SHA-256 de todos los archivos bajo `root` que no están en las carpetas `skip` (ruta relativa con `/`)."""
    found = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_file() and relative.parts[0] not in skip and "__pycache__" not in relative.parts:
            found[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


# ---------------------------------------------------------------------------
# Fixtures de sesión: la salida de los Skills 01 a 04 y la generación se hacen una sola vez
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def fake_sam_dir(tmp_path_factory) -> Path:
    return fake_sam(tmp_path_factory.mktemp("s05_obs_fake_sam"))


@pytest.fixture(scope="module")
def chain_ws(tmp_path_factory, fake_sam_dir) -> Path:
    """Espacio de trabajo con la disposición por defecto: `<ws>/monolith/` y `<ws>/serverless-output/` (Skills 01 a 04)."""
    ws = tmp_path_factory.mktemp("s05_obs_chain")
    (ws / "monolith").mkdir()
    manifest, out = ws / "monolith" / "migration-manifest.json", ws / OUT
    steps = [
        ("skill-01", S01, "--path", MONOLITH, "--output", manifest),
        ("skill-02", S02, "--manifest", manifest, "--monolith", MONOLITH, "--output", out / "persistence"),
        ("skill-03", S03, "--manifest", manifest, "--output", out / "strangler"),
        ("skill-04", S04, "--manifest", manifest, "--output", out / "uploads", "--bucket-name", "observability-test"),
    ]
    for name, script, *args in steps:
        proc = run_skill(fake_sam_dir, ws, script, *args)
        assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"
    return ws


@dataclass
class Generated:
    """Resultado de `--generate observability` sobre una copia de la cadena."""
    run: Run = field(repr=False)
    before: Dict[str, str] = field(repr=False)  # hashes de la salida (sin observability/ ni validation/) antes de generar

    @property
    def template_path(self) -> Path:
        return self.run.ws / OUT / OBS_TEMPLATE

    @property
    def guides(self) -> List[Path]:
        return sorted((self.run.ws / OUT / OBS_DIR).glob("*.md"))


@pytest.fixture(scope="module")
def generated(chain_ws, tmp_path_factory, fake_sam_dir) -> Generated:
    ws = copy_workspace(chain_ws, tmp_path_factory.mktemp("s05_obs_generated"))
    before = digests(ws / OUT)
    return Generated(run_validator(ws, fake_sam_dir, "--generate", "observability"), before)


def require_template(gen: Generated) -> Path:
    """La generación terminó bien y escribió la plantilla; si no, la prueba falla por eso y no por un detalle posterior."""
    assert gen.run.proc.returncode == 0, (
        f"`--generate observability` no terminó con código 0 (R17.1):\n{gen.run.tail()}")
    assert gen.template_path.is_file(), (
        f"`--generate observability` no escribió {OUT}/{OBS_TEMPLATE} (R17.1):\n{gen.run.tail()}")
    return gen.template_path


def load(gen: Generated) -> dict:
    return cfn.load_template(require_template(gen))


def chain_template(ws: Path, relative: str) -> dict:
    path = ws / OUT / relative
    assert path.is_file(), f"la salida de los Skills 02 a 04 no trae {relative}"
    return cfn.load_template(path)


def gap09(run: Run) -> dict:
    entries = run.entries()
    assert "GAP-09" in entries, f"gap-coverage.json no informa GAP-09; ids: {sorted(entries)}"
    return entries["GAP-09"]


def missing_items(entry: dict) -> List[str]:
    """Cada elemento de `missing` (cadena u objeto) como texto sin acentos ni mayúsculas."""
    missing = entry.get("missing")
    assert isinstance(missing, list), f"GAP-09 no informa `missing` (lo que falta para cerrar): {sorted(entry)}"
    return [fold(item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)) for item in missing]


def missing_text(entry: dict) -> str:
    return " | ".join(missing_items(entry))


def assert_missing_mentions(entry: dict, *patterns: str) -> None:
    text = missing_text(entry)
    for pattern in patterns:
        assert re.search(pattern, text), f"`missing` de GAP-09 no menciona /{pattern}/: {text[:600]}"


# ---------------------------------------------------------------------------
# Escenarios sobre una copia reducida (una ejecución del Validador por escenario, sin `--generate`)
# ---------------------------------------------------------------------------

def _scenario(source: Path, tmp_path_factory, fake_sam_dir: Path, name: str,
              mutate: Optional[Callable[[Path], None]] = None) -> Run:
    ws = slim_copy(source, tmp_path_factory.mktemp(f"s05_obs_{name}") / "ws")
    if mutate is not None and (ws / OUT / OBS_TEMPLATE).is_file():
        mutate(ws)
    return run_validator(ws, fake_sam_dir)


def _edit(ws: Path, relative: str, edit: Callable[[str, dict], str]) -> None:
    path = ws / OUT / relative
    text = read_text(path)
    write_text(path, edit(text, cfn.load_template_text(text)))


def _remove_matching(resource_type: str, prop: str, predicate: Callable[[str], bool]):
    """Mutación: quita de la plantilla de observabilidad los recursos de un tipo cuya propiedad `prop` cumple `predicate`."""
    def edit(text: str, tpl: dict) -> str:
        ids = [lid for lid, props in typed(tpl, resource_type).items() if predicate(expand(props.get(prop), tpl))]
        return remove_resources(text, ids)
    return lambda ws: _edit(ws, OBS_TEMPLATE, edit)


def _alarms_of(fn: Func):
    """Quita todas las alarmas de una función (dimensión `FunctionName` de `AWS/Lambda`)."""
    def edit(text: str, tpl: dict) -> str:
        ids = [lid for metric in LAMBDA_SIGNALS.values() for lid in function_alarms(tpl, fn, metric)]
        return remove_resources(text, sorted(set(ids)))
    return lambda ws: _edit(ws, OBS_TEMPLATE, edit)


def _tracing_off(relative: str):
    def edit(text: str, tpl: dict) -> str:
        assert text.count("      Tracing: Active") == 1, f"{relative}: la salida generada ya no trae un solo `Tracing: Active`"
        return text.replace("      Tracing: Active", "      Tracing: PassThrough", 1)
    return lambda ws: _edit(ws, relative, edit)


def _break_template(ws: Path) -> None:
    """Un recurso de un tipo que no existe: cfn-lint da un Error y los cuatro elementos de GAP-09 siguen ahí."""
    _edit(ws, OBS_TEMPLATE, lambda text, tpl: append_to_section(
        text, "Resources", "  BrokenForTest:\n    Type: AWS::NoSuch::Thing\n"))


@pytest.fixture(scope="module")
def unchanged(generated, tmp_path_factory, fake_sam_dir) -> Run:
    """Lo generado, validado otra vez sin `--generate` y sin tocar nada."""
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "unchanged")


@pytest.fixture(scope="module")
def never_generated(chain_ws, tmp_path_factory, fake_sam_dir) -> Run:
    """La cadena de los Skills 01 a 04, validada sin `--generate`: no hay carpeta `observability/`."""
    return _scenario(chain_ws, tmp_path_factory, fake_sam_dir, "never_generated")


@pytest.fixture(scope="module")
def alarms_removed(generated, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "alarms_removed", _alarms_of(MODULE_FUNCTIONS[1]))


@pytest.fixture(scope="module")
def dashboard_removed(generated, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "dashboard_removed",
                     _remove_matching("AWS::CloudWatch::Dashboard", "DashboardName", lambda e: "reportes" in fold(e)))


@pytest.fixture(scope="module")
def filter_removed(generated, tmp_path_factory, fake_sam_dir) -> Run:
    servicios = MODULE_FUNCTIONS[2]
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "filter_removed",
                     _remove_matching("AWS::Logs::MetricFilter", "LogGroupName", servicios.matches))


@pytest.fixture(scope="module")
def presigned_untraced(generated, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "presigned_untraced",
                     _tracing_off(PRESIGNED_TEMPLATE))


@pytest.fixture(scope="module")
def authorizer_untraced(generated, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "authorizer_untraced",
                     _tracing_off(AUTHORIZER_TEMPLATE))


@pytest.fixture(scope="module")
def template_broken(generated, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(generated.run.ws, tmp_path_factory, fake_sam_dir, "template_broken", _break_template)


# ---------------------------------------------------------------------------
# Controles: las suposiciones del contrato son ciertas en la salida real y los ayudantes funcionan
# ---------------------------------------------------------------------------

def test_control_the_chain_exports_what_the_observability_template_must_import(chain_ws):
    """El diseño pide `<Modulo>FunctionName` y `ApiId`; los Skills 02 y 03 los exportan con estos nombres reales."""
    phase = cfn.exports(chain_template(chain_ws, FINAL_PHASE))
    rds = cfn.exports(chain_template(chain_ws, RDS_TEMPLATE))
    manifest = json.loads((chain_ws / "monolith" / "migration-manifest.json").read_text(encoding="utf-8-sig"))
    assert [m["name"] for m in manifest["modules"]] == list(MODULES)
    for module in MODULES:
        assert f"taller-{module.capitalize()}FunctionName" in phase
    assert "taller-ApiId" in phase
    assert {"taller-DBProxyEndpoint", "taller-DBClusterEndpoint"} <= set(rds)
    auth_exports = cfn.exports(chain_template(chain_ws, AUTHORIZER_TEMPLATE))
    assert "taller-AuthorizerFunctionArn" in auth_exports
    assert not any(name.endswith("-AuthorizerFunctionName") for name in auth_exports)


def test_control_the_chain_defines_exactly_the_seven_functions_of_the_contract_and_traces_them(chain_ws):
    """Las 7 funciones (5 módulos, authorizer y prefirmada) definen `Tracing: Active`; las fija el Skill 03 y el 04."""
    defined = {}
    for relative in (FINAL_PHASE, AUTHORIZER_TEMPLATE, PRESIGNED_TEMPLATE):
        for lid, props in typed(chain_template(chain_ws, relative), "AWS::Serverless::Function").items():
            defined[lid] = props.get("Tracing")
    assert sorted(defined) == sorted([f"{m.capitalize()}Function" for m in MODULES]
                                     + ["AuthorizerFunction", "PresignedUrlFunction"])
    assert set(defined.values()) == {"Active"}, defined


def test_control_the_names_the_alarms_need_can_only_come_from_these_sources(chain_ws):
    """
    Nombres que usan las métricas (documentación de AWS) y de dónde se obtienen en la salida real: el API se llama
    `${EnvironmentName}-api` y la etapa por defecto es `prod`; el proxy, `${EnvironmentName}-rds-proxy`; el clúster
    no fija `DBClusterIdentifier`, de modo que solo el export `DBClusterEndpoint` lo da; las funciones de los módulos
    no definen grupo de logs, la prefirmada tampoco y el authorizer sí (el choque de la ambigüedad 3).
    """
    phase = chain_template(chain_ws, FINAL_PHASE)
    api = next(iter(typed(phase, "AWS::ApiGateway::RestApi").values()))
    assert resolved(api["Name"], phase) == "taller-api"
    assert cfn.parameter_defaults(phase)["ApiStageName"] == "prod"
    rds = chain_template(chain_ws, RDS_TEMPLATE)
    assert resolved(next(iter(typed(rds, "AWS::RDS::DBProxy").values()))["DBProxyName"], rds) == "taller-rds-proxy"
    assert "DBClusterIdentifier" not in next(iter(typed(rds, "AWS::RDS::DBCluster").values()))
    assert not typed(phase, "AWS::Logs::LogGroup")
    assert not typed(chain_template(chain_ws, PRESIGNED_TEMPLATE), "AWS::Logs::LogGroup")
    authorizer = chain_template(chain_ws, AUTHORIZER_TEMPLATE)
    groups = lambda_log_groups(authorizer, AUTHORIZER)
    assert list(groups) == ["AuthorizerLogGroup"] and groups["AuthorizerLogGroup"]["RetentionInDays"] == {
        "Ref": "LogRetentionDays"}


def test_control_alarm_and_template_readers_recognize_a_reference_template():
    """Los lectores de este archivo reconocen alarmas, filtros, grupos de logs y tableros de una plantilla de ejemplo."""
    tpl = cfn.load_template_text("""
Parameters:
  EnvironmentName: {Type: String, Default: taller}
  ErrorsThreshold: {Type: Number, Default: 1}
Resources:
  Group:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: !Sub ['/aws/lambda/${Name}', {Name: !ImportValue {'Fn::Sub': '${EnvironmentName}-ClientesFunctionName'}}]
      RetentionInDays: 7
  Filter:
    Type: AWS::Logs::MetricFilter
    Properties:
      LogGroupName: !Ref Group
      FilterPattern: ERROR
      MetricTransformations:
        - {MetricName: Errores, MetricNamespace: Taller/Lambda, MetricValue: '1'}
  Alarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      Namespace: AWS/Lambda
      MetricName: Errors
      Dimensions:
        - Name: FunctionName
          Value: !ImportValue {'Fn::Sub': '${EnvironmentName}-ClientesFunctionName'}
      Threshold: !Ref ErrorsThreshold
""")
    clientes = MODULE_FUNCTIONS[1]
    assert function_alarms(tpl, clientes, "Errors") == ["Alarm"]
    assert function_alarms(tpl, MODULE_FUNCTIONS[2], "Errors") == []
    assert metric_filters(tpl, clientes) == ["Filter"] and metric_filters(tpl, MODULE_FUNCTIONS[0]) == []
    assert log_group_problem(tpl, clientes, None) is None and log_group_problem(tpl, AUTHORIZER, None)
    assert used_parameters(tpl) == {"ErrorsThreshold": "umbral"}
    assert function_problems(tpl, clientes) == [
        "clientes: sin alarma de limitación de concurrencia (AWS/Lambda Throttles)",
        "clientes: sin alarma de duración (AWS/Lambda Duration)"]


def test_control_text_editing_helpers_remove_and_append_whole_resources():
    """`remove_resources` y `append_to_section` cambian solo lo que dicen: el resto del archivo queda igual."""
    text = ("Parameters:\n  P:\n    Type: String\n\nResources:\n  # primero\n  A:\n    Type: AWS::SNS::Topic\n"
            "  # segundo\n  B:\n    Type: AWS::SNS::Topic\n    Properties:\n      TopicName: b\n\nOutputs:\n  O:\n"
            "    Value: x\n")
    assert list(resource_blocks(text)) == ["A", "B"]
    assert remove_resources(text, ["A"]) == text.replace("  A:\n    Type: AWS::SNS::Topic\n", "")
    appended = append_to_section(text, "Resources", "  C:\n    Type: AWS::SNS::Topic\n")
    assert list(resource_blocks(appended)) == ["A", "B", "C"] and appended.endswith("    Value: x\n")
    assert cfn.load_template_text(appended)["Resources"]["C"] == {"Type": "AWS::SNS::Topic"}


# ---------------------------------------------------------------------------
# R17.1: la plantilla de observabilidad y su contenido
# ---------------------------------------------------------------------------

def test_generate_observability_writes_the_template_and_validates_in_the_same_run(generated):
    """R17.1: `--generate observability` sale con 0 y escribe la plantilla y los reportes de validación."""
    require_template(generated)
    for name in ("validation-report.json", "gap-coverage.json"):
        assert (generated.run.out / name).is_file(), f"la misma ejecución no escribió {name}\n{generated.run.tail()}"


def test_template_is_sam_with_the_review_warning_and_no_fixed_account_region_or_wildcard_iam(generated):
    """R28.1, R28.2, R28.3, R28.4 (decisión 7): `Transform` SAM, advertencia de revisión, sin cuenta ni región fijas."""
    path = require_template(generated)
    tpl = cfn.load_template(path)
    assert policy.has_sam_transform(tpl), "la plantilla de observabilidad no declara Transform: AWS::Serverless-2016-10-31"
    assert policy.file_has_professional_review_warning(path), "la plantilla no lleva la advertencia de revisión profesional"
    assert policy.fixed_account_ids(tpl) == [] and policy.fixed_regions(tpl) == []
    assert policy.wildcard_iam_resources(tpl) == []


def test_template_only_creates_monitoring_resources_and_never_api_logging_or_functions(generated):
    """
    ALC-X y restricción del plan: solo alarmas, tableros, filtros, grupos de logs y SNS; ninguna función ni capa (no se
    instrumenta el código), ningún `AWS::ApiGateway::*` (ni `Account` ni etapa: la cuenta no tiene `cloudwatchRoleArn`).
    """
    tpl = load(generated)
    types = {res.get("Type") for res in tpl["Resources"].values()}
    forbidden = sorted(t for t in types if t.startswith(("AWS::ApiGateway::", "AWS::Serverless::", "AWS::Lambda::")))
    assert forbidden == [], f"la plantilla crea recursos que no le corresponden: {forbidden}"
    assert {"AWS::CloudWatch::Alarm", "AWS::CloudWatch::Dashboard", "AWS::Logs::MetricFilter", "AWS::Logs::LogGroup",
            "AWS::SNS::Topic"} <= types, f"faltan tipos de recurso: {sorted(types)}"
    assert not any(isinstance(n, dict) and "Layers" in n for n in walk(tpl))
    assert "AccessLogSetting" not in json.dumps(tpl) and "LoggingLevel" not in json.dumps(tpl)


def test_a_sns_topic_receives_the_actions_of_every_alarm(generated):
    """R17.1: un tema SNS como destino de las alarmas (todas notifican a un tema de la plantilla)."""
    tpl = load(generated)
    topics = set(typed(tpl, "AWS::SNS::Topic"))
    alarms = typed(tpl, "AWS::CloudWatch::Alarm")
    assert topics and alarms
    silent = [lid for lid, props in alarms.items()
              if not any(isinstance(a, dict) and a.get("Ref") in topics for a in props.get("AlarmActions") or [])]
    assert silent == [], f"alarmas sin acción hacia un tema SNS de la plantilla: {silent}"


@all_functions
def test_each_function_has_alarms_for_errors_throttles_and_duration(generated, fn):
    """R17.1: por función Lambda, alarmas de errores, limitación de concurrencia y duración."""
    tpl = load(generated)
    missing = [p for p in function_problems(tpl, fn) if "alarma" in p]
    assert missing == [], missing


def test_api_alarms_watch_5xx_and_latency_of_the_real_api(generated, chain_ws):
    """R17.1: alarmas del API: `5XXError` y `Latency` con la dimensión `ApiName` igual al nombre real del REST API."""
    tpl = load(generated)
    phase = chain_template(chain_ws, FINAL_PHASE)
    real_name = resolved(next(iter(typed(phase, "AWS::ApiGateway::RestApi").values()))["Name"], phase)
    for metric in ("5XXError", "Latency"):
        found = alarms_on(tpl, "AWS/ApiGateway", {metric}, "ApiName", lambda node, t: resolved(node, t) == real_name)
        assert found, f"sin alarma de {metric} en AWS/ApiGateway con ApiName = {real_name!r}"
    for lid in alarms_on(tpl, "AWS/ApiGateway", {"5XXError", "Latency"}, "ApiName", lambda node, t: True):
        for _, _, dims in alarm_metrics(typed(tpl, "AWS::CloudWatch::Alarm")[lid]):
            assert "ApiId" not in dims, f"{lid}: un REST API no se mide por ApiId"
            if "Stage" in dims:
                assert resolved(dims["Stage"], tpl) == "prod", f"{lid}: etapa {dims['Stage']!r}"


def test_data_layer_alarms_watch_rds_proxy_connections_and_aurora_capacity(generated):
    """R17.1: conexiones del RDS Proxy (`ProxyName`) y capacidad de Aurora (`DBClusterIdentifier`), derivadas de los exports."""
    tpl = load(generated)
    proxy = alarms_on(tpl, "AWS/RDS", PROXY_CONNECTION_METRICS, "ProxyName", lambda n, t: "dbproxyendpoint" in fold(expand(n, t)))
    aurora = alarms_on(tpl, "AWS/RDS", AURORA_CAPACITY_METRICS, "DBClusterIdentifier",
                       lambda n, t: "dbclusterendpoint" in fold(expand(n, t)))
    assert proxy, "sin alarma de conexiones del RDS Proxy (AWS/RDS DatabaseConnections con ProxyName del export DBProxyEndpoint)"
    assert aurora, "sin alarma de capacidad de Aurora (AWS/RDS ServerlessDatabaseCapacity con el clúster del export DBClusterEndpoint)"


@pytest.mark.parametrize("fn", MODULE_FUNCTIONS, ids=[f.key for f in MODULE_FUNCTIONS])
def test_there_is_one_dashboard_per_manifest_module_showing_its_function(generated, fn):
    """R17.1: un tablero por módulo del manifiesto: su nombre nombra el módulo y su cuerpo (JSON con widgets) muestra su función."""
    tpl = load(generated)
    found = module_dashboards(tpl, fn)
    assert found, f"sin tablero del módulo {fn.module} (DashboardName con el módulo y cuerpo con {fn.aliases[0]})"
    for lid in found:
        body = dashboard_body(typed(tpl, "AWS::CloudWatch::Dashboard")[lid])
        assert body and isinstance(body.get("widgets"), list) and body["widgets"], f"{lid}: DashboardBody sin widgets"
    assert len(typed(tpl, "AWS::CloudWatch::Dashboard")) >= len(MODULES)


def test_imports_are_the_exports_the_design_names_and_all_of_them_exist_in_the_chain(generated, chain_ws):
    """
    Diseño (C05.4 y «Contrato de exports»): `<Modulo>FunctionName` y `ApiId` (y los de la base de datos) se leen con
    `Fn::ImportValue`, con `EnvironmentName` igual al de los demás Skills, y cada nombre importado existe.
    """
    tpl = load(generated)
    assert cfn.parameter_defaults(tpl).get("EnvironmentName") == "taller", "EnvironmentName debe valer 'taller' por defecto"
    exported = set()
    for relative in (FINAL_PHASE, RDS_TEMPLATE, AUTHORIZER_TEMPLATE, "persistence/template-vpc.yaml"):
        exported |= set(cfn.exports(chain_template(chain_ws, relative)))
    required = {f"taller-{m.capitalize()}FunctionName" for m in MODULES} | {
        "taller-ApiId", "taller-DBProxyEndpoint", "taller-DBClusterEndpoint"}
    imported = {name for name in import_names(tpl).values() if name}
    assert required <= imported, f"la plantilla no importa: {sorted(required - imported)}"
    unknown = sorted(name for name in imported if name not in exported)
    assert unknown == [], f"importa nombres que ninguna plantilla de los Skills 02 y 03 exporta: {unknown}"


@all_functions
def test_each_function_has_a_metric_filter_on_its_log_group(generated, fn):
    """R17.2: filtros de métricas sobre el grupo de logs de cada función, con un espacio de nombres propio."""
    tpl = load(generated)
    assert metric_filters(tpl, fn), f"{fn.key}: sin AWS::Logs::MetricFilter sobre su grupo de logs"
    for lid in metric_filters(tpl, fn):
        for t in typed(tpl, "AWS::Logs::MetricFilter")[lid]["MetricTransformations"]:
            namespace = resolved(t["MetricNamespace"], tpl) or str(t["MetricNamespace"])
            assert not namespace.startswith("AWS/"), f"{lid}: el espacio de nombres {namespace!r} está reservado"


@all_functions
def test_each_function_has_a_log_group_with_retention(generated, fn):
    """R17.4: un grupo de logs con retención por función (en la plantilla de observabilidad o en la propia de la función)."""
    tpl = load(generated)
    own = None
    if fn.own_template:
        own = cfn.load_template(generated.run.ws / OUT / fn.own_template)
    assert log_group_problem(tpl, fn, own) is None, log_group_problem(tpl, fn, own)


# ---------------------------------------------------------------------------
# R17.2: el código de los handlers no cambia
# ---------------------------------------------------------------------------

def test_generating_changes_no_file_outside_observability_and_validation(generated):
    """R17.2, ALC-X: el hash de cada handler (y de cada archivo de la salida de los Skills 02 a 04) es el mismo."""
    require_template(generated)
    after = digests(generated.run.ws / OUT)
    handlers = [p for p in generated.before if p.endswith(".py") and ("authorizer/" in p or "presigned-function/" in p)]
    assert len(handlers) >= 2, f"control: la salida debe traer los handlers del authorizer y de la prefirmada: {handlers}"
    changed = sorted(p for p in generated.before if after.get(p) != generated.before[p])
    created = sorted(set(after) - set(generated.before))
    assert changed == [] and created == [], f"archivos modificados: {changed}; archivos nuevos fuera de la carpeta: {created}"
    assert all(after[p] == generated.before[p] for p in handlers)


# ---------------------------------------------------------------------------
# R17.3: umbrales y retención son parámetros con valores por defecto documentados en la guía
# ---------------------------------------------------------------------------

def test_every_alarm_threshold_is_a_number_parameter_with_a_default(generated):
    """R17.3: cada `Threshold` es `Ref` a un parámetro `Number` con `Default` y descripción; métricas distintas no comparten uno."""
    tpl = load(generated)
    parameters, owners = tpl.get("Parameters") or {}, {}
    for lid, props in typed(tpl, "AWS::CloudWatch::Alarm").items():
        threshold = props.get("Threshold")
        assert isinstance(threshold, dict) and set(threshold) == {"Ref"}, f"{lid}: Threshold {threshold!r} no es un parámetro"
        spec = parameters.get(threshold["Ref"]) or {}
        assert spec.get("Type") == "Number" and "Default" in spec and spec.get("Description"), (
            f"{lid}: el parámetro {threshold['Ref']} no es Number con Default y Description: {spec}")
        for ns, metric, _ in alarm_metrics(props):
            owners.setdefault(threshold["Ref"], set()).add((ns, metric))
    shared = {name: sorted(m) for name, m in owners.items() if len({metric for _, metric in m}) > 1}
    assert shared == {}, f"parámetros compartidos por métricas con unidades distintas: {shared}"
    assert len(owners) >= 3, f"umbrales: {sorted(owners)}"


def test_log_retention_is_a_parameter_with_a_valid_default(generated):
    """R17.3: cada `RetentionInDays` de la plantilla es `Ref` a un parámetro con un valor por defecto que acepta CloudWatch Logs."""
    tpl = load(generated)
    groups = typed(tpl, "AWS::Logs::LogGroup")
    assert groups, "la plantilla no define grupos de logs"
    parameters = tpl.get("Parameters") or {}
    for lid, props in groups.items():
        retention = props.get("RetentionInDays")
        assert isinstance(retention, dict) and set(retention) == {"Ref"}, f"{lid}: RetentionInDays {retention!r}"
        spec = parameters.get(retention["Ref"]) or {}
        assert spec.get("Default") in CLOUDWATCH_RETENTION_DAYS, f"{lid}: parámetro {retention['Ref']}: {spec}"
        assert set(spec.get("AllowedValues") or CLOUDWATCH_RETENTION_DAYS) <= set(CLOUDWATCH_RETENTION_DAYS)


def test_the_guide_documents_the_name_and_default_of_every_threshold_and_retention_parameter(generated):
    """R17.3: una guía Markdown en `observability/` nombra cada parámetro de umbral y de retención con su valor por defecto."""
    tpl = load(generated)
    assert generated.guides, f"{OUT}/{OBS_DIR}/ no contiene ninguna guía (*.md) (ambigüedad 1: el diseño no la nombra)"
    guide = "\n".join(p.read_text(encoding="utf-8-sig") for p in generated.guides)
    parameters, undocumented = tpl.get("Parameters") or {}, []
    for name in sorted(used_parameters(tpl)):
        default = re.escape(str(parameters[name]["Default"]))
        pattern = rf"(?=.*(?<![\w-]){re.escape(name)}(?![\w-]))(?=.*(?<![\w.]){default}(?![\w.]))"
        if not any(re.match(pattern, line) for line in guide.splitlines()):
            undocumented.append(f"{name} (por defecto {parameters[name]['Default']})")
    assert undocumented == [], f"la guía no documenta en una misma línea el nombre y el valor por defecto de: {undocumented}"


def test_the_guide_carries_the_review_warning_and_the_proprietary_dependency_note(generated):
    """R28.4 y R28.5 (D-2, D-18): toda guía generada lleva la advertencia de revisión profesional y la nota de dependencia."""
    require_template(generated)
    assert generated.guides, f"{OUT}/{OBS_DIR}/ no contiene ninguna guía (*.md)"
    for guide in generated.guides:
        assert policy.file_has_professional_review_warning(guide), f"{guide.name}: sin la advertencia de revisión profesional"
        assert policy.file_has_proprietary_dependency_note(guide), f"{guide.name}: sin la nota de dependencia de servicios propietarios"


# ---------------------------------------------------------------------------
# R17.6: cfn-lint y SAM
# ---------------------------------------------------------------------------

def test_cfn_lint_reports_no_errors_for_the_generated_template(generated):
    """R17.6: cfn-lint sin hallazgos de nivel Error sobre la plantilla de observabilidad del Monolito_Referencia."""
    path = require_template(generated)
    assert cfn.lint_errors(path) == []


@pytest.mark.skipif(shutil.which("sam") is None, reason="SAM CLI no está instalado: no se puede ejecutar `sam validate --lint`")
def test_sam_validate_lint_accepts_the_generated_template(generated):
    """R28.1: la plantilla de observabilidad es una plantilla SAM que acepta `sam validate --lint` (usa el `sam` real, ~8 s)."""
    path = require_template(generated)
    proc = subprocess.run([shutil.which("sam"), "validate", "--lint", "--region", "us-east-1", "--template-file", str(path)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert proc.returncode == 0, f"sam validate --lint: código {proc.returncode}\n{proc.stdout[-500:]}\n{proc.stderr[-500:]}"


def test_generated_files_contain_no_local_paths_or_account_ids(generated):
    """Privacidad (R29): ni rutas del equipo, ni nombre de usuario, ni identificadores de cuenta distintos del de ejemplo."""
    require_template(generated)
    folder = generated.run.ws / OUT / OBS_DIR
    files = [p for p in folder.rglob("*") if p.is_file()]
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8-sig")
        for forbidden in FORBIDDEN_IN_OUTPUT:
            assert forbidden.lower() not in text.lower(), f"{path.name} contiene {forbidden!r}"
        assert [a for a in policy.find_account_ids(text) if a != "123456789012"] == [], f"{path.name}: cuenta fija"


# ---------------------------------------------------------------------------
# R17.5: GAP-09 solo `cerrada` con alarma, tablero, filtro de métricas y `Tracing: Active` por función
# ---------------------------------------------------------------------------

def test_gap_09_is_closed_with_evidence_of_the_four_elements_when_everything_is_generated(generated):
    """R17.5, R16.3: `cerrada` con evidencia de alarma, tablero, filtro y trazado, y esta prueba como verificadora."""
    require_template(generated)
    entry = gap09(generated.run)
    assert entry.get("status") == "cerrada", f"GAP-09: {entry.get('status')!r}; missing: {entry.get('missing')}"
    assert entry.get("max_status") == "cerrada" and entry.get("missing") == []
    found = fold(" ".join(item.get("found", "") for item in entry.get("evidence", [])))
    for token in ("aws::cloudwatch::alarm", "aws::cloudwatch::dashboard", "aws::logs::metricfilter", "tracing"):
        assert token in found, f"la evidencia de GAP-09 no menciona {token}: {found[:400]}"
    files = [item.get("file", "") for item in entry["evidence"]]
    assert any(f.endswith(OBS_TEMPLATE) and (generated.run.ws / f).is_file() for f in files), files
    assert any(t.endswith("test_s05_observability.py") and (REPO / t).is_file() for t in entry.get("verifying_tests", []))
    expected = json.loads(MATRIX.read_text(encoding="utf-8-sig"))["gaps"]
    assert entry["verifying_tests"] == next(g for g in expected if g["id"] == "GAP-09")["verifying_tests"]


def test_a_complete_observability_output_does_not_lower_deployment_ready_or_change_the_exit_code(generated):
    """Decisiones 1 y 4: con cfn-lint sin Errores el código de salida es 0 y `deployment_ready` verdadero."""
    require_template(generated)
    assert generated.run.proc.returncode == 0, generated.run.tail()
    assert generated.run.json("validation-report.json")["deployment_ready"] is True


def test_validating_without_generate_recognizes_the_observability_already_generated(unchanged, generated):
    """R17.5: la misma salida validada otra vez sin `--generate` sigue en `cerrada` (el estado sale de los archivos)."""
    require_template(generated)
    assert gap09(unchanged)["status"] == "cerrada", gap09(unchanged).get("missing")


def test_gap_09_is_not_automated_when_the_observability_folder_does_not_exist(never_generated):
    """R17.5: sin `observability/` (la cadena de los Skills 01 a 04, validada sin `--generate`) GAP-09 es `sin_automatizar`."""
    entry = gap09(never_generated)
    assert entry["status"] == "sin_automatizar", entry
    assert_missing_mentions(entry, ALARM_WORDS)
    assert never_generated.proc.returncode == 0 and never_generated.json("validation-report.json")["deployment_ready"] is True


def test_removing_the_alarms_of_one_function_lowers_gap_09(generated, alarms_removed):
    """R17.5: sin las alarmas de una función (clientes) GAP-09 baja a `parcial` y `missing` nombra la función y la alarma."""
    template = require_template(generated)
    after = alarms_removed.ws / OUT / OBS_TEMPLATE
    clientes = MODULE_FUNCTIONS[1]
    assert function_alarms(cfn.load_template(template), clientes, "Errors"), "control: la plantilla generada trae alarmas de clientes"
    assert not any(function_alarms(cfn.load_template(after), clientes, m) for m in LAMBDA_SIGNALS.values())
    assert cfn.lint_errors(after) == [], "control: la mutación no debe romper la plantilla"
    entry = gap09(alarms_removed)
    assert entry["status"] == "parcial", entry
    assert_missing_mentions(entry, "clientes", ALARM_WORDS)


def test_removing_the_dashboard_of_one_module_lowers_gap_09(generated, dashboard_removed):
    """R17.5: sin el tablero de un módulo (reportes) GAP-09 baja a `parcial` y `missing` nombra el módulo y el tablero."""
    require_template(generated)
    after = cfn.load_template(dashboard_removed.ws / OUT / OBS_TEMPLATE)
    assert not module_dashboards(after, MODULE_FUNCTIONS[4]) and module_dashboards(load(generated), MODULE_FUNCTIONS[4])
    assert cfn.lint_errors(dashboard_removed.ws / OUT / OBS_TEMPLATE) == [], "control: la mutación no debe romper la plantilla"
    entry = gap09(dashboard_removed)
    assert entry["status"] == "parcial", entry
    assert_missing_mentions(entry, "reportes", DASHBOARD_WORDS)


def test_removing_the_metric_filter_of_one_function_lowers_gap_09(generated, filter_removed):
    """R17.5: sin el filtro de métricas de una función (servicios) GAP-09 baja a `parcial` y `missing` los nombra."""
    require_template(generated)
    servicios = MODULE_FUNCTIONS[2]
    after = cfn.load_template(filter_removed.ws / OUT / OBS_TEMPLATE)
    assert metric_filters(load(generated), servicios) and not metric_filters(after, servicios)
    assert cfn.lint_errors(filter_removed.ws / OUT / OBS_TEMPLATE) == [], "control: la mutación no debe romper la plantilla"
    entry = gap09(filter_removed)
    assert entry["status"] == "parcial", entry
    assert_missing_mentions(entry, "servicios", FILTER_WORDS)


@pytest.mark.parametrize("scenario, words", [("presigned_untraced", "presigned"), ("authorizer_untraced", "authorizer")])
def test_a_function_without_active_tracing_lowers_gap_09(generated, request, scenario, words):
    """R17.5: con `Tracing` distinto de `Active` en una función (prefirmada o authorizer) GAP-09 baja a `parcial`."""
    require_template(generated)
    run = request.getfixturevalue(scenario)
    entry = gap09(run)
    assert entry["status"] == "parcial", entry
    assert_missing_mentions(entry, words, TRACING_WORDS)


def test_a_template_that_cfn_lint_rejects_keeps_gap_09_from_closing(generated, template_broken):
    """R17.5: aunque estén los cuatro elementos, con un Error de cfn-lint en la plantilla de observabilidad GAP-09 no es `cerrada`."""
    require_template(generated)
    broken = template_broken.ws / OUT / OBS_TEMPLATE
    assert any(r.startswith("E") for r in cfn.lint_errors(broken)), "control: la plantilla mutada debe dar un Error en cfn-lint"
    entry = gap09(template_broken)
    assert entry["status"] != "cerrada", entry
    assert entry["missing"], "GAP-09 no cerrada debe decir qué falta"
    assert template_broken.proc.returncode == 2 and template_broken.json("validation-report.json")["deployment_ready"] is False


# ---------------------------------------------------------------------------
# Property 31: la observabilidad escala con las funciones generadas
# ---------------------------------------------------------------------------

#: Módulos nuevos que la prueba añade a la fase final del Skill 03 (ninguno está en el Monolito_Referencia).
ADDED_NAMES = ("pagos", "facturas", "inventario", "proveedores")
PROPERTY_31_MAX_EXAMPLES = 3


@dataclass
class Cycle:
    """Las dos ejecuciones de una función añadida: sin regenerar (se copia su GAP-09 al instante) y regenerando."""
    stale_gap: dict
    stale_code: int
    stale_tail: str = field(repr=False)
    regenerated: Run = field(repr=False)


_CYCLES_31: Dict[Tuple[str, ...], Cycle] = {}


def added_function_blocks(name: str) -> Tuple[str, str]:
    """Recurso y salida (con export) de una función nueva, con la misma forma que las del Skill 03."""
    cap = name.capitalize()
    resource = (f"  {cap}Function:\n    Type: AWS::Serverless::Function\n    Properties:\n"
                f"      Description: 'Función añadida por la prueba de la Property 31'\n"
                "      Runtime: !Ref FunctionRuntime\n      Handler: !Ref FunctionHandler\n"
                "      MemorySize: !Ref FunctionMemorySize\n      Timeout: !Ref FunctionTimeout\n"
                "      CodeUri:\n        Bucket: !Ref LambdaCodeBucket\n        Key: !Ref ReportesCodeKey\n"
                "      Role: !GetAtt ReportesFunctionRole.Arn\n      Tracing: Active\n")
    output = (f"  {cap}FunctionName:\n    Description: 'Nombre de la función Lambda del módulo {name}'\n"
              f"    Value: !Ref {cap}Function\n    Export:\n      Name: !Sub '${{EnvironmentName}}-{cap}FunctionName'\n")
    return resource, output


def add_functions(ws: Path, names: Tuple[str, ...]) -> Path:
    path = ws / OUT / FINAL_PHASE
    text = read_text(path)
    for name in names:
        resource, output = added_function_blocks(name)
        text = append_to_section(append_to_section(text, "Resources", resource), "Outputs", output)
    write_text(path, text)
    return path


@settings(max_examples=PROPERTY_31_MAX_EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow],
          phases=(Phase.explicit, Phase.reuse, Phase.generate), derandomize=True)
@given(names=st.lists(st.sampled_from(ADDED_NAMES), min_size=1, max_size=3, unique=True).map(lambda n: tuple(sorted(n))))
@example(names=("pagos",))
@example(names=("facturas", "inventario", "proveedores"))
def test_property_31_observability_scales_with_the_functions_in_the_generated_templates(
        names, generated, tmp_path_factory, fake_sam_dir):
    """
    **Validates: Requirements 17.4**

    Property 31. Con una salida de observabilidad ya generada, se añaden N funciones nuevas a la plantilla de la
    fase final del Skill 03 (cada una con su export `<Modulo>FunctionName`, como las del Skill 03). Sin regenerar,
    el Validador deja GAP-09 en `parcial` y `missing` nombra, para cada función añadida, la alarma y el grupo de
    logs con retención que faltan (y no nombra las funciones que ya estaban cubiertas); al regenerar con
    `--generate observability` GAP-09 vuelve a `cerrada` y la plantilla tiene, por cada función añadida, alarmas
    de errores, limitación de concurrencia y duración, un grupo de logs con retención y un filtro de métricas.
    """
    require_template(generated)
    if names not in _CYCLES_31:
        ws = slim_copy(generated.run.ws, tmp_path_factory.mktemp("s05_obs_p31") / "ws")
        phase = add_functions(ws, names)
        assert cfn.lint_errors(phase) == [], "control: la plantilla de prueba con las funciones nuevas es válida"
        stale = run_validator(ws, fake_sam_dir)
        # Los reportes de las dos ejecuciones van a la misma carpeta: el de «sin regenerar» se lee antes de regenerar.
        _CYCLES_31[names] = Cycle(gap09(stale), stale.proc.returncode, stale.tail(),
                                  run_validator(ws, fake_sam_dir, "--generate", "observability"))
    cycle = _CYCLES_31[names]

    assert cycle.stale_gap["status"] == "parcial", f"sin regenerar GAP-09 debe ser parcial: {cycle.stale_gap}"
    assert cycle.stale_code == 0, f"faltar observabilidad no es un Error de validación:\n{cycle.stale_tail}"
    items = missing_items(cycle.stale_gap)
    for name in names:
        about = " ".join(item for item in items if name in item)
        assert about, f"`missing` no nombra la función añadida {name}: {items}"
        assert re.search(ALARM_WORDS, about), f"`missing` no dice que a {name} le falta la alarma: {about[:300]}"
        assert re.search(LOG_GROUP_WORDS, about), f"`missing` no dice que a {name} le falta el grupo de logs: {about[:300]}"
    for covered in ("clientes", "servicios", "transacciones", "reportes"):
        assert not any(covered in item for item in items), f"`missing` nombra {covered}, que ya estaba cubierta: {items}"

    regenerated = cycle.regenerated
    done = gap09(regenerated)
    assert done["status"] == "cerrada" and done["missing"] == [], f"tras regenerar: {done}"
    tpl = cfn.load_template(regenerated.ws / OUT / OBS_TEMPLATE)
    for name in names:
        fn = Func(name, (f"{name.capitalize()}FunctionName",))
        assert function_problems(tpl, fn) == [], function_problems(tpl, fn)
    for fn in FUNCTIONS:
        own = cfn.load_template(regenerated.ws / OUT / fn.own_template) if fn.own_template else None
        assert function_problems(tpl, fn, own) == [], "la regeneración perdió la cobertura de una función existente"
    assert cfn.lint_errors(regenerated.ws / OUT / OBS_TEMPLATE) == []
