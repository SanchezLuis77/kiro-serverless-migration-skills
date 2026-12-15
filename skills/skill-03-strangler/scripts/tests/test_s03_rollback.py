"""
Avance de fase y rollback granular por módulo (tarea 10.8, rojo): R10.4 y R11.1 a R11.3 del Skill 03.

Fija, sobre la salida real del generador (un subproceso sobre el manifiesto versionado del Monolito_Referencia y, para
la Property 20, sobre manifiestos de `manifests()`), lo que `design.md` ("Skill 03, contrato"; C03.3, C03.5; D-4 y D-5)
exige de la salida:

    template-api-gateway.yaml                                 fase 0 (todo al monolito)
    phases/template-api-phase-<k>.yaml                        fase k, k = 1..N
    rollback/template-api-phase-<k>-without-<modulo>.yaml     una por cada par (k, módulo migrado en k)

Para el Monolito_Referencia: 5 fases y 15 plantillas de rollback (5 + 4 + 3 + 2 + 1).

Decisiones de la prueba (todas sobre las plantillas ya cargadas, sin texto crudo y sin AWS):

* "Difiere solo en" (R10.4) es una comparación ESTRUCTURAL. `revert_module(plantilla, módulo)` es la función pura que
  devuelve la plantilla con ese módulo sin migrar: quita su función, su permiso de invocación y los recursos que solo
  ellos usan (rol, grupo de logs), quita las salidas que los nombran y devuelve las rutas del módulo a la integración
  que tienen en la fase 0. La plantilla de la fase k debe ser `revert_module(fase k+1, módulo que se migra)`. El
  identificador lógico `ApiDeployment<hash8>` se normaliza (D-4: cambia con el contenido). Los parámetros y las
  condiciones pueden diferir solo si los usan exclusivamente la función, el permiso o las rutas del módulo (por
  ejemplo `<Modulo>CodeKey` o `AttachToVpc`); las salidas, solo las que nombran la función del módulo. Cualquier otra
  diferencia (un recurso extra, una ruta de otro módulo, `Description`, `Transform`) es un incumplimiento.
* El diseño define el rollback como una plantilla COMPLETA, `render(S_k \\ {m})` (C03.5, D-5), no como una
  transformación. R11.3 (idempotencia) se formula con ese diseño: (1) `revert_module(rollback, m) == rollback`, es
  decir, aplicar el rollback de m a una plantilla donde m ya está revertida da la misma plantilla, y
  `revert_module` aplicada dos veces da lo mismo que una; (2) generar dos veces da archivos idénticos; (3) como el
  resultado depende solo del conjunto de módulos, el rollback del último módulo migrado en la fase k es la plantilla de
  la fase k-1. Consecuencia para 10.17: la información de "fase" o "rollback" va en comentarios YAML, no en
  `Description`, `Metadata` ni `Outputs`.
* No se compara texto crudo ni se exige que k+1 difiera de k: un módulo sin endpoints `lambda` no cambia la plantilla.

Cada comprobación es una función que devuelve la lista de incumplimientos. La sección final alimenta esas mismas
funciones con salidas SINTÉTICAS en memoria (tres estilos de plantilla que cumplen el diseño) y con variantes rotas, para
que un fallo de las pruebas rojas se deba al generador y no a un error de la propia prueba, y para que las
comprobaciones no pasen en vacío.

Alcance excluido a propósito: cfn-lint y `sam validate` de las plantillas de rollback (la cadena completa, R26.5), la
guía (R11.4, tarea 10.13) y el contenido del API ya fijado por `test_s03_phases.py` (tarea 10.7), cuyas comprobaciones se
reutilizan aquí.
"""
import copy
import hashlib
import itertools
import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

import pytest
from hypothesis import HealthCheck, Phase, assume, given, settings

from _test_support import cfn
from _test_support.generators import manifest_bytes, manifests
from s03_support import run_generator
from test_s03_phases import (
    SAMPLE_MANIFEST, SAMPLE_PHASE_TEMPLATE, SEQUENCE, ApiModel, deployment_id, deployment_problems,
    destination_problems, find_methods, function_set_problems, invoke_permission_problems, module_functions,
    module_key, phase_template_name, referenced_ids, self_contained_problems, stage_tracing_problems,
    tracing_problems,
)

Item = Tuple[str, str]

ROLLBACK_DIR = "rollback"
DEPLOYMENT_PLACEHOLDER = "ApiDeployment#"
#: Recursos que solo existen por la función de un módulo: se consideran suyos si nada más los usa.
OWNED_AUXILIARY_TYPES = ("AWS::IAM::Role", "AWS::IAM::ManagedPolicy", "AWS::IAM::Policy", "AWS::Logs::LogGroup")
#: Secciones que se comparan con reglas propias; el resto de secciones de primer nivel debe ser idéntico.
COMPARED_SECTIONS = ("Resources", "Parameters", "Conditions", "Outputs", "Globals")


def rollback_template_name(k: int, module: str) -> str:
    """Archivo del rollback de `module` en la fase k dentro de la salida del generador (design.md, C03.5)."""
    return f"{ROLLBACK_DIR}/template-api-phase-{k}-without-{module}.yaml"


def rollback_pairs(manifest: Dict[str, Any]) -> List[Tuple[int, str]]:
    """Cada par (fase k, módulo migrado en k): 5 + 4 + 3 + 2 + 1 = 15 para el Monolito_Referencia."""
    sequence = [step["module"] for step in manifest["migration_sequence"]]
    return [(k, module) for k in range(1, len(sequence) + 1) for module in sequence[:k]]


REFERENCE_PAIRS = [(k, module) for k in range(1, len(SEQUENCE) + 1) for module in SEQUENCE[:k]]
PAIR_IDS = [f"fase{k}-sin-{module}" for k, module in REFERENCE_PAIRS]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def _as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _report(problems: List[str], limit: int = 8) -> str:
    more = f"\n  ... y {len(problems) - limit} más" if len(problems) > limit else ""
    return f"{len(problems)} incumplimiento(s):\n  - " + "\n  - ".join(problems[:limit]) + more


def diff_paths(left: Any, right: Any, path: str = "", limit: int = 3) -> List[str]:
    """Rutas (como `.Properties.Integration.Type`) donde dos fragmentos YAML ya cargados difieren."""
    found: List[str] = []
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(set(left) | set(right), key=str):
            if key not in left or key not in right:
                found.append(f"{path}.{key}")
            else:
                found.extend(diff_paths(left[key], right[key], f"{path}.{key}", limit))
            if len(found) >= limit:
                break
    elif isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            found.append(path or "<raíz>")
        else:
            for index, (a, b) in enumerate(zip(left, right)):
                found.extend(diff_paths(a, b, f"{path}[{index}]", limit))
                if len(found) >= limit:
                    break
    elif type(left) is not type(right) or left != right:
        found.append(path or "<raíz>")
    return found[:limit]


def _rename(node: Any, old: str, new: str) -> Any:
    if isinstance(node, dict):
        return {(new if key == old else key): _rename(value, old, new) for key, value in node.items()}
    if isinstance(node, list):
        return [_rename(value, old, new) for value in node]
    return new if isinstance(node, str) and node == old else node


def normalized(template: Dict[str, Any]) -> Dict[str, Any]:
    """Copia con el id lógico del `Deployment` sustituido (D-4: `ApiDeployment<hash8>` cambia con el contenido) y `DependsOn` ordenado."""
    result = copy.deepcopy(template)
    for index, old in enumerate(cfn.resources_of_type(template, "AWS::ApiGateway::Deployment")):
        result = _rename(result, old, f"{DEPLOYMENT_PLACEHOLDER}{index}")
    for resource in (result.get("Resources") or {}).values():
        if isinstance(resource, dict) and isinstance(resource.get("DependsOn"), list):
            resource["DependsOn"] = sorted(str(item) for item in resource["DependsOn"])
    return result


def _section(template: Dict[str, Any], name: str) -> Dict[str, Any]:
    return template.get(name) or {}


# ---------------------------------------------------------------------------
# Grafo de referencias y propiedad de los recursos de un módulo
# ---------------------------------------------------------------------------

def _conditions_used(node: Any) -> Set[str]:
    """Nombres de condiciones que usa un fragmento: `Fn::If`, `{Condition: nombre}` y el atributo `Condition`."""
    found: Set[str] = set()
    if isinstance(node, dict):
        if isinstance(node.get("Condition"), str):
            found.add(node["Condition"])
        branch = node.get("Fn::If")
        if isinstance(branch, list) and branch and isinstance(branch[0], str):
            found.add(branch[0])
        for value in node.values():
            found |= _conditions_used(value)
    elif isinstance(node, list):
        for value in node:
            found |= _conditions_used(value)
    return found


def reference_graph(template: Dict[str, Any]) -> Dict[Item, Set[Item]]:
    """Para cada recurso, condición, salida y `Globals`: los recursos, parámetros y condiciones que nombra."""
    resources, parameters, conditions = (
        _section(template, "Resources"), _section(template, "Parameters"), _section(template, "Conditions"))

    def targets(body: Any, depends_on: Iterable[Any] = ()) -> Set[Item]:
        found: Set[Item] = set()
        for name in referenced_ids(body) | {d for d in depends_on if isinstance(d, str)}:
            if name in resources:
                found.add(("Resources", name))
            elif name in parameters:
                found.add(("Parameters", name))
        found |= {("Conditions", c) for c in _conditions_used(body) if c in conditions}
        return found

    graph: Dict[Item, Set[Item]] = {}
    for resource_id, body in resources.items():
        depends = _as_list(body.get("DependsOn")) if isinstance(body, dict) else []
        graph[("Resources", resource_id)] = targets(body, depends) - {("Resources", resource_id)}
    for condition_id, body in conditions.items():
        graph[("Conditions", condition_id)] = targets(body)
    for output_id, body in _section(template, "Outputs").items():
        graph[("Outputs", output_id)] = targets(body)
    if "Globals" in template:
        graph[("Globals", "*")] = targets(template["Globals"])
    return graph


def _referencers(graph: Dict[Item, Set[Item]]) -> Dict[Item, Set[Item]]:
    users: Dict[Item, Set[Item]] = {}
    for source, targets in graph.items():
        for target in targets:
            users.setdefault(target, set()).add(source)
    return users


def module_function_ids(template: Dict[str, Any], manifest: Dict[str, Any], module: str) -> Set[str]:
    mapping, _problems = module_functions(template, manifest)
    return {function_id for function_id, name in mapping.items() if name == module}


def owned_resource_ids(template: Dict[str, Any], manifest: Dict[str, Any], module: str) -> Set[str]:
    """La función del módulo, sus permisos de invocación y los recursos auxiliares que solo ellos usan."""
    functions = module_function_ids(template, manifest, module)
    owned = set(functions)
    owned |= {
        resource_id for resource_id, resource in cfn.resources_of_type(template, "AWS::Lambda::Permission").items()
        if functions & referenced_ids((resource.get("Properties") or {}).get("FunctionName"))
    }
    graph = reference_graph(template)
    users = _referencers(graph)
    changed = True
    while changed:
        changed = False
        for resource_id, resource in _section(template, "Resources").items():
            if resource_id in owned or resource.get("Type") not in OWNED_AUXILIARY_TYPES:
                continue
            item = ("Resources", resource_id)
            links = users.get(item, set()) | graph.get(item, set())
            touches_owned = any(sec == "Resources" and name in owned for sec, name in links)
            only_owned_users = all(sec == "Resources" and name in owned for sec, name in users.get(item, set()))
            if touches_owned and only_owned_users:
                owned.add(resource_id)
                changed = True
    return owned


def module_method_ids(template: Dict[str, Any], manifest: Dict[str, Any], module: str) -> Set[str]:
    """Ids de los `AWS::ApiGateway::Method` de los endpoints del módulo."""
    methods = ApiModel(template).methods()
    return {
        method["id"]
        for owner in manifest["modules"] if owner["name"] == module
        for endpoint in owner["endpoints"] for method in find_methods(methods, endpoint)
    }


def exclusive_items(graph: Dict[Item, Set[Item]], scope: Set[Item]) -> Set[Item]:
    """Parámetros y condiciones usados solo desde `scope` (o desde otras condiciones exclusivas de `scope`)."""
    users = _referencers(graph)
    candidates = {item for item in users if item[0] in ("Parameters", "Conditions")}
    changed = True
    while changed:
        changed = False
        for item in sorted(candidates):
            if not users[item] <= (scope | candidates):
                candidates.discard(item)
                changed = True
    return candidates


# ---------------------------------------------------------------------------
# La función pura del rollback y la diferencia estructural entre plantillas
# ---------------------------------------------------------------------------

def revert_module(template: Dict[str, Any], manifest: Dict[str, Any], module: str,
                  base: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Función pura (R11.1): la plantilla con `module` sin migrar. Quita lo que es del módulo y devuelve sus rutas a la
    integración que tienen en la plantilla de la fase 0 (`base`). No modifica el argumento.
    """
    result = copy.deepcopy(template)
    owned = owned_resource_ids(template, manifest, module)
    resources = _section(result, "Resources")
    for resource_id in owned:
        resources.pop(resource_id, None)
    owned_items = {("Resources", resource_id) for resource_id in owned}
    for item, targets in reference_graph(template).items():
        if item[0] == "Outputs" and targets & owned_items:
            result["Outputs"].pop(item[1], None)
    if base is not None:
        original = ApiModel(base).methods()
        current = ApiModel(result).methods()
        for owner in manifest["modules"]:
            if owner["name"] != module:
                continue
            for endpoint in owner["endpoints"]:
                mine, theirs = find_methods(current, endpoint), find_methods(original, endpoint)
                if len(mine) == 1 and len(theirs) == 1:
                    if "Integration" in theirs[0]["props"]:
                        mine[0]["props"]["Integration"] = copy.deepcopy(theirs[0]["props"]["Integration"])
                    else:
                        mine[0]["props"].pop("Integration", None)
    return result


def difference_problems(small: Dict[str, Any], big: Dict[str, Any], manifest: Dict[str, Any], module: str,
                        base: Optional[Dict[str, Any]], small_label: str, big_label: str) -> List[str]:
    """
    `small` debe ser `big` con `module` sin migrar y nada más. Sirve para el avance (small = fase k, big = fase k+1,
    R10.4) y para el rollback (small = rollback de m, big = fase k, R11.1).
    """
    nsmall, nbig = normalized(small), normalized(big)
    expected = revert_module(nbig, manifest, module, normalized(base) if base is not None else None)
    problems: List[str] = []

    have, want = _section(nsmall, "Resources"), _section(expected, "Resources")
    for resource_id in sorted(set(want) - set(have)):
        problems.append(
            f"{resource_id} ({want[resource_id].get('Type')}): está en {big_label} y no es del módulo `{module}`, "
            f"pero falta en {small_label}")
    for resource_id in sorted(set(have) - set(want)):
        problems.append(
            f"{resource_id} ({have[resource_id].get('Type')}): está en {small_label} y no en {big_label} sin el "
            f"módulo `{module}` (un recurso extra o uno del módulo que sigue ahí)")
    for resource_id in sorted(set(have) & set(want)):
        if have[resource_id] != want[resource_id]:
            problems.append(
                f"{resource_id} ({want[resource_id].get('Type')}): difiere entre {small_label} y {big_label} fuera de "
                f"lo que cambia al migrar `{module}` (en {', '.join(diff_paths(have[resource_id], want[resource_id]))})")

    graph = reference_graph(nbig)
    owned = owned_resource_ids(nbig, manifest, module)
    scope = {("Resources", resource_id) for resource_id in owned | module_method_ids(nbig, manifest, module)}
    owned_items = {("Resources", resource_id) for resource_id in owned}
    scope |= {item for item, targets in graph.items() if item[0] == "Outputs" and targets & owned_items}
    if "Globals" in nbig and "Globals" not in nsmall:
        scope.add(("Globals", "*"))
    removable = exclusive_items(graph, scope)

    for section in ("Parameters", "Conditions"):
        have_items, want_items = _section(nsmall, section), _section(nbig, section)
        for name in sorted(set(have_items) - set(want_items)):
            problems.append(f"{section}.{name}: está en {small_label} y no en {big_label}")
        for name in sorted(set(want_items) - set(have_items)):
            if (section, name) not in removable:
                problems.append(
                    f"{section}.{name}: está en {big_label} y falta en {small_label}, y no lo usan solo la función, el "
                    f"permiso o las rutas de `{module}` (diferencia que el diseño no declara)")
        for name in sorted(set(have_items) & set(want_items)):
            if have_items[name] != want_items[name]:
                problems.append(
                    f"{section}.{name}: difiere entre {small_label} y {big_label} "
                    f"(en {', '.join(diff_paths(have_items[name], want_items[name]))})")

    have_out, want_out = _section(nsmall, "Outputs"), _section(expected, "Outputs")
    for name in sorted(set(have_out) | set(want_out)):
        if have_out.get(name) != want_out.get(name):
            where = (f"está en {big_label} y falta en {small_label}" if name not in have_out
                     else f"está en {small_label} y no en {big_label}" if name not in want_out
                     else f"difiere entre {small_label} y {big_label}")
            problems.append(f"Outputs.{name}: {where} (solo pueden diferir las salidas que nombran la función de `{module}`)")

    in_small, in_big = "Globals" in nsmall, "Globals" in nbig
    if in_small and in_big:
        if nsmall["Globals"] != nbig["Globals"]:
            problems.append(f"Globals: difiere entre {small_label} y {big_label} (en {', '.join(diff_paths(nsmall['Globals'], nbig['Globals']))})")
    elif in_small:
        problems.append(f"Globals: está en {small_label} y no en {big_label}")
    elif in_big and cfn.resources_of_type(nsmall, "AWS::Serverless::Function"):
        problems.append(f"Globals: aparece en {big_label} aunque {small_label} ya tenía funciones; solo puede aparecer con la primera")

    for key in sorted((set(nsmall) | set(nbig)) - set(COMPARED_SECTIONS), key=str):
        if nsmall.get(key) != nbig.get(key):
            problems.append(
                f"{key}: difiere entre {small_label} y {big_label} (en {', '.join(diff_paths(nsmall.get(key), nbig.get(key)))}); "
                f"el diseño no declara ninguna diferencia en esa sección")
    return problems


def advance_problems(previous: Dict[str, Any], following: Dict[str, Any], manifest: Dict[str, Any], module: str,
                     base: Optional[Dict[str, Any]], from_phase: int = 0) -> List[str]:
    """R10.4: la fase k+1 difiere de la fase k solo en la función del módulo que se migra, su permiso y sus rutas."""
    return difference_problems(
        previous, following, manifest, module, base, f"la fase {from_phase}", f"la fase {from_phase + 1}")


def with_migrated(manifest: Dict[str, Any], migrated: Iterable[str]) -> Dict[str, Any]:
    """Vista del manifiesto cuya secuencia pone primero los módulos `migrated` (para reutilizar las comprobaciones de la 10.7)."""
    order = [step["module"] for step in manifest["migration_sequence"]]
    chosen = set(migrated)
    view = dict(manifest)
    view["migration_sequence"] = [{"module": m} for m in order if m in chosen] + [{"module": m} for m in order if m not in chosen]
    return view


def _catch_all(methods: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    found = [m for m in methods if m["http_method"] == "ANY" and m["path"] == "/{proxy+}"]
    return found[0] if len(found) == 1 else None


def unchanged_routes_problems(phase: Dict[str, Any], rollback: Dict[str, Any], manifest: Dict[str, Any], module: str) -> List[str]:
    """R11.2: las rutas de los demás módulos (y el catch-all) quedan idénticas en el rollback."""
    before, after = ApiModel(phase).methods(), ApiModel(rollback).methods()
    problems = []
    for owner in manifest["modules"]:
        if owner["name"] == module:
            continue
        for endpoint in owner["endpoints"]:
            old, new = find_methods(before, endpoint), find_methods(after, endpoint)
            if len(old) == 1 and len(new) == 1 and old[0]["props"] != new[0]["props"]:
                paths = ", ".join(diff_paths(old[0]["props"], new[0]["props"]))
                problems.append(
                    f"{endpoint['id']} ({endpoint['method']} {endpoint['path']}), del módulo `{owner['name']}`: su ruta "
                    f"cambió al revertir `{module}` (en {paths})")
    old, new = _catch_all(before), _catch_all(after)
    if old is not None and new is not None and old["props"] != new["props"]:
        problems.append("catch-all ANY /{proxy+}: cambió al revertir un módulo")
    return problems


def returned_routes_problems(base: Optional[Dict[str, Any]], rollback: Dict[str, Any], manifest: Dict[str, Any], module: str) -> List[str]:
    """R11.1: las rutas del módulo vuelven al monolito, con la integración exacta de la fase 0."""
    if base is None:
        return []
    original, current = ApiModel(base).methods(), ApiModel(rollback).methods()
    problems = []
    for owner in manifest["modules"]:
        if owner["name"] != module:
            continue
        for endpoint in owner["endpoints"]:
            old, new = find_methods(original, endpoint), find_methods(current, endpoint)
            if len(old) == 1 and len(new) == 1 and old[0]["props"] != new[0]["props"]:
                paths = ", ".join(diff_paths(old[0]["props"], new[0]["props"]))
                problems.append(
                    f"{endpoint['id']} ({endpoint['method']} {endpoint['path']}): en el rollback la ruta no es la del "
                    f"monolito de la fase 0 (difiere en {paths})")
    return problems


def fixed_point_problems(rollback: Dict[str, Any], manifest: Dict[str, Any], module: str, base: Optional[Dict[str, Any]]) -> List[str]:
    """R11.3: aplicar el rollback de `module` a la plantilla donde ya está revertido no cambia nada."""
    again = revert_module(rollback, manifest, module, base)
    left, right = normalized(rollback), normalized(again)
    if left == right:
        return []
    return [f"aplicar otra vez el rollback de `{module}` vuelve a cambiar la plantilla (no es idempotente): "
            f"{', '.join(diff_paths(left, right))}"]


def deployment_refresh_problems(phase: Dict[str, Any], rollback: Dict[str, Any], manifest: Dict[str, Any], module: str) -> List[str]:
    """D-4: si el rollback cambia alguna ruta, el id del despliegue cambia y CloudFormation vuelve a desplegar la etapa."""
    ids = module_method_ids(phase, manifest, module)
    before = {i: (_section(phase, "Resources").get(i) or {}).get("Properties") for i in ids}
    after = {i: (_section(rollback, "Resources").get(i) or {}).get("Properties") for i in ids}
    if before != after and deployment_id(phase) and deployment_id(phase) == deployment_id(rollback):
        return [f"el rollback cambia rutas de `{module}` pero conserva el id del despliegue {deployment_id(rollback)}: "
                f"la etapa seguiría sirviendo la fase anterior (D-4)"]
    return []


def previous_phase_problems(previous: Dict[str, Any], rollback: Dict[str, Any], phase_number: int) -> List[str]:
    """D-5: el resultado depende solo del conjunto de módulos; el rollback del último módulo migrado es la fase k-1."""
    if previous == rollback:
        return []
    return [f"el rollback del último módulo migrado debe ser igual a la plantilla de la fase {phase_number} "
            f"(`render` depende solo del conjunto de módulos, D-5); difiere en {', '.join(diff_paths(previous, rollback))}"]


def rollback_problems(phase: Dict[str, Any], rollback: Dict[str, Any], manifest: Dict[str, Any], migrated: Iterable[str],
                      module: str, base: Optional[Dict[str, Any]], previous: Optional[Dict[str, Any]] = None,
                      phase_number: int = 0) -> List[str]:
    """
    R11.1 a R11.3 para el rollback de `module` en la fase `phase_number`, donde están migrados `migrated`: es la fase
    con el módulo sin migrar, no altera las rutas de los demás y es idempotente. `previous` (la plantilla de la fase
    anterior) se pasa solo si `module` es el último módulo migrado.
    """
    remaining = set(migrated) - {module}
    view = with_migrated(manifest, remaining)
    problems = difference_problems(rollback, phase, manifest, module, base, "el rollback", f"la fase {phase_number}")
    problems += [f"destinos: {p}" for p in destination_problems(rollback, view, len(remaining))]
    problems += [f"funciones: {p}" for p in function_set_problems(rollback, view, len(remaining))]
    problems += [f"permisos: {p}" for p in invoke_permission_problems(rollback, manifest)]
    problems += [f"R11.2: {p}" for p in unchanged_routes_problems(phase, rollback, manifest, module)]
    problems += [f"R11.1: {p}" for p in returned_routes_problems(base, rollback, manifest, module)]
    problems += [f"R11.3: {p}" for p in fixed_point_problems(rollback, manifest, module, base)]
    problems += deployment_refresh_problems(phase, rollback, manifest, module)
    if previous is not None:
        problems += previous_phase_problems(previous, rollback, phase_number - 1)
    return problems


def rollback_template_problems(template: Dict[str, Any]) -> List[str]:
    """El rollback es una plantilla de API completa (D-5): autocontenida, con despliegue por hash y trazado X-Ray (R10.5)."""
    return (self_contained_problems(template) + deployment_problems(template)
            + stage_tracing_problems(template) + tracing_problems(template))


# ---------------------------------------------------------------------------
# Lectura de la salida del generador
# ---------------------------------------------------------------------------

_ROLLBACK_FILE = re.compile(r"template-api-phase-(\d+)-without-(.+)\.yaml")


def find_rollback(out: Path, k: int, module: str) -> Optional[Path]:
    """El archivo del rollback; si el generador sanea el nombre del módulo (D-2), se acepta por su clave normalizada."""
    exact = out / rollback_template_name(k, module)
    if exact.is_file():
        return exact
    directory = out / ROLLBACK_DIR
    for path in sorted(directory.glob("*.yaml")) if directory.is_dir() else []:
        match = _ROLLBACK_FILE.fullmatch(path.name)
        if match and int(match.group(1)) == k and module_key(match.group(2)) == module_key(module):
            return path
    return None


@dataclass
class PhaseOutput:
    """Plantillas ya cargadas de una salida: fases 0 a N y rollbacks por par (k, módulo); `None` si el archivo no existe."""
    phases: Dict[int, Optional[Dict[str, Any]]]
    rollbacks: Dict[Tuple[int, str], Optional[Dict[str, Any]]]

    def missing_problems(self) -> List[str]:
        problems = [f"falta {phase_template_name(k)} (fase {k})" for k, t in sorted(self.phases.items()) if t is None]
        problems += [f"falta {rollback_template_name(k, m)}" for (k, m), t in sorted(self.rollbacks.items()) if t is None]
        return problems


def load_output(out: Path, manifest: Dict[str, Any]) -> PhaseOutput:
    sequence = [step["module"] for step in manifest["migration_sequence"]]
    phases: Dict[int, Optional[Dict[str, Any]]] = {}
    for k in range(len(sequence) + 1):
        path = out / phase_template_name(k)
        phases[k] = cfn.load_template(path) if path.is_file() else None
    rollbacks: Dict[Tuple[int, str], Optional[Dict[str, Any]]] = {}
    for k, module in rollback_pairs(manifest):
        path = find_rollback(out, k, module)
        rollbacks[(k, module)] = cfn.load_template(path) if path is not None else None
    return PhaseOutput(phases, rollbacks)


def output_problems(output: PhaseOutput, manifest: Dict[str, Any]) -> List[str]:
    """Todas las comprobaciones de R10.4 y R11.1 a R11.3 sobre una salida (las usa la Property 20)."""
    sequence = [step["module"] for step in manifest["migration_sequence"]]
    problems = output.missing_problems()
    base = output.phases.get(0)
    for k in range(len(sequence)):
        previous, following = output.phases.get(k), output.phases.get(k + 1)
        if previous is None or following is None or base is None:
            continue
        problems += [f"avance de la fase {k} a la {k + 1} (migra `{sequence[k]}`): {p}"
                     for p in advance_problems(previous, following, manifest, sequence[k], base, k)]
    for k, module in rollback_pairs(manifest):
        rollback, phase = output.rollbacks.get((k, module)), output.phases.get(k)
        if rollback is None or phase is None or base is None:
            continue
        previous = output.phases.get(k - 1) if module == sequence[k - 1] else None
        problems += [f"rollback de `{module}` en la fase {k}: {p}"
                     for p in rollback_problems(phase, rollback, manifest, sequence[:k], module, base, previous, k)]
    return problems


def _need(template: Optional[Dict[str, Any]], name: str) -> Dict[str, Any]:
    assert template is not None, (
        f"El generador no creó {name}: " + (
            "el rollback granular por módulo no existe (R11.1; la guía solo dice «cambiar routing de vuelta a Fase 0»)"
            if name.startswith(ROLLBACK_DIR) else
            "las fases 1 a N solo existen como datos en routing-rules.json (H-2)"))
    return template


@pytest.fixture(scope="module")
def output(generated, manifest) -> PhaseOutput:
    return load_output(generated, manifest)


# ---------------------------------------------------------------------------
# Salida del generador: cinco fases y quince plantillas de rollback
# ---------------------------------------------------------------------------

def test_the_reference_manifest_has_five_phases_and_fifteen_rollback_pairs():
    """Control: el conteo que esperan las pruebas sale del manifiesto versionado (5 fases; 5 + 4 + 3 + 2 + 1 pares)."""
    assert len(SEQUENCE) == 5
    assert [len(SEQUENCE[:k]) for k in range(1, len(SEQUENCE) + 1)] == [1, 2, 3, 4, 5]
    assert len(REFERENCE_PAIRS) == 15 == 5 + 4 + 3 + 2 + 1
    assert rollback_template_name(2, "clientes") == "rollback/template-api-phase-2-without-clientes.yaml"


def test_generator_writes_five_phase_templates_and_fifteen_rollback_templates(generated):
    """
    `phases/template-api-phase-<k>.yaml` para k = 1..5 y una plantilla `rollback/template-api-phase-<k>-without-<modulo>.yaml`
    por cada par (fase k, módulo migrado en k): 5 + 4 + 3 + 2 + 1 = 15, y ninguna otra.

    **Validates: Requirements 10.2, 11.1**
    """
    wanted_phases = [phase_template_name(k) for k in range(1, len(SEQUENCE) + 1)]
    wanted_rollbacks = [rollback_template_name(k, module) for k, module in REFERENCE_PAIRS]
    problems = []
    missing = [name for name in wanted_phases if not (generated / name).is_file()]
    if missing:
        problems.append(f"faltan {len(missing)} de {len(wanted_phases)} plantillas de fase: {missing}")
    missing = [name for name in wanted_rollbacks if not (generated / name).is_file()]
    if missing:
        problems.append(
            f"faltan {len(missing)} de {len(wanted_rollbacks)} plantillas de rollback (una por cada par fase k, módulo "
            f"migrado en k): {missing[:3]}{' ...' if len(missing) > 3 else ''}")
    directory = generated / ROLLBACK_DIR
    present = sorted(f"{ROLLBACK_DIR}/{p.name}" for p in directory.iterdir()) if directory.is_dir() else []
    extra = [name for name in present if name not in wanted_rollbacks]
    if extra:
        problems.append(f"sobran {len(extra)} archivos en {ROLLBACK_DIR}/: {extra[:3]}")
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# R10.4: avanzar de la fase k a la k+1
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("k", range(len(SEQUENCE)), ids=[f"fase{k}-a-fase{k + 1}" for k in range(len(SEQUENCE))])
def test_advancing_a_phase_changes_only_the_function_permission_and_routes_of_the_migrated_module(output, manifest, k):
    """
    La plantilla de la fase k+1 difiere de la de la fase k solo en el recurso de función del módulo que se migra, su
    permiso de invocación y las rutas de ese módulo (más el id del despliegue y lo que solo esos recursos usan).

    **Validates: Requirements 10.4**
    """
    previous = _need(output.phases[k], phase_template_name(k))
    following = _need(output.phases[k + 1], phase_template_name(k + 1))
    base = _need(output.phases[0], phase_template_name(0))
    problems = advance_problems(previous, following, manifest, SEQUENCE[k], base, k)
    assert not problems, f"Migrar `{SEQUENCE[k]}` (fase {k} a {k + 1}): " + _report(problems)


# ---------------------------------------------------------------------------
# R11.1 y R11.2: el rollback de m en la fase k
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("k, module", REFERENCE_PAIRS, ids=PAIR_IDS)
def test_rollback_returns_the_module_to_the_monolith_and_keeps_the_other_migrated_modules(output, manifest, k, module):
    """
    El rollback de `module` en la fase k es la fase k con `module` sin migrar: sus rutas vuelven al monolito (la
    integración de la fase 0), sin su función ni su permiso, y las rutas y funciones de los demás módulos migrados
    quedan sin cambio (R11.2).

    **Validates: Requirements 11.1, 11.2**
    """
    rollback = _need(output.rollbacks[(k, module)], rollback_template_name(k, module))
    phase = _need(output.phases[k], phase_template_name(k))
    base = _need(output.phases[0], phase_template_name(0))
    previous = output.phases.get(k - 1) if module == SEQUENCE[k - 1] else None
    problems = rollback_problems(phase, rollback, manifest, SEQUENCE[:k], module, base, previous, k)
    assert not problems, f"Rollback de `{module}` en la fase {k}: " + _report(problems)


@pytest.mark.parametrize("k", range(1, len(SEQUENCE) + 1), ids=[f"fase{k}" for k in range(1, len(SEQUENCE) + 1)])
def test_rollback_of_the_last_migrated_module_is_the_template_of_the_previous_phase(output, k):
    """
    `RollbackBuilder.render(k, m)` es `PhaseApiBuilder.render(S_k \\ {m})` y depende solo del conjunto de módulos: si m es
    el último migrado, `S_k \\ {m}` es el conjunto de la fase k-1 y el rollback es esa misma plantilla.

    **Validates: Requirements 11.1, 11.3**
    """
    module = SEQUENCE[k - 1]
    rollback = _need(output.rollbacks[(k, module)], rollback_template_name(k, module))
    previous = _need(output.phases[k - 1], phase_template_name(k - 1))
    problems = previous_phase_problems(previous, rollback, k - 1)
    assert not problems, f"Rollback de `{module}` en la fase {k}: " + _report(problems)


# ---------------------------------------------------------------------------
# R11.3: idempotencia
# ---------------------------------------------------------------------------

def test_applying_a_rollback_twice_gives_the_same_result(output, manifest):
    """
    `revert_module` es la función pura del rollback: aplicarla dos veces a la fase k da lo mismo que una vez, y aplicarla
    a cada plantilla de rollback generada (donde el módulo ya está revertido) devuelve esa misma plantilla.

    **Validates: Requirements 11.3**
    """
    missing = output.missing_problems()
    assert not missing, _report(missing)
    base = output.phases[0]
    problems = []
    for k, module in REFERENCE_PAIRS:
        phase, rollback = output.phases[k], output.rollbacks[(k, module)]
        once = revert_module(phase, manifest, module, base)
        twice = revert_module(once, manifest, module, base)
        if normalized(once) != normalized(twice):
            problems.append(f"fase {k}, `{module}`: aplicar dos veces la función da otro resultado que aplicarla una vez")
        problems += [f"fase {k}, `{module}`: {p}" for p in fixed_point_problems(rollback, manifest, module, base)]
    assert not problems, _report(problems)


_DATE_LINE = re.compile(r"^[ \t]*(?:#[ \t]*)?(?:Fecha de generaci[oó]n:|\*\*Generado:\*\*).*$", re.MULTILINE)


def _rollback_files(out: Path) -> Dict[str, str]:
    directory = out / ROLLBACK_DIR
    if not directory.is_dir():
        return {}
    return {p.name: _DATE_LINE.sub("<fecha>", p.read_text(encoding="utf-8")) for p in sorted(directory.iterdir()) if p.is_file()}


def test_generating_twice_gives_identical_rollback_files(tmp_path, manifest_path, generated):
    """
    El artefacto es determinista (D-16 solo permite cambiar las líneas `Fecha de generación:`). La prueba exige antes
    las 15 plantillas, para no comparar dos carpetas vacías.

    **Validates: Requirements 11.3**
    """
    first = _rollback_files(generated)
    assert len(first) == len(REFERENCE_PAIRS), (
        f"El generador escribió {len(first)} archivos en {ROLLBACK_DIR}/; se esperaban {len(REFERENCE_PAIRS)} "
        f"(una por cada par fase, módulo migrado)")
    again = tmp_path / "again"
    proc = run_generator(manifest_path, again)
    assert proc.returncode == 0, proc.stdout[-600:] + proc.stderr[-600:]
    second = _rollback_files(again)
    differing = sorted(name for name in set(first) | set(second) if first.get(name) != second.get(name))
    assert not differing, f"{len(differing)} plantilla(s) de rollback cambian entre dos ejecuciones: {differing[:4]}"


def test_rollback_templates_are_complete_api_templates(output):
    """
    D-5: el rollback es la plantilla completa de una fase (API, VPC Link, NLB, authorizer importado, despliegue
    `ApiDeployment<hash8>` y trazado X-Ray, R10.5), no un parche.

    **Validates: Requirements 10.5, 11.1**
    """
    missing = output.missing_problems()
    assert not missing, _report(missing)
    problems = [f"fase {k} sin `{module}`: {p}"
                for (k, module), template in sorted(output.rollbacks.items()) for p in rollback_template_problems(template)]
    assert not problems, _report(problems)


# ---------------------------------------------------------------------------
# Property 20
# ---------------------------------------------------------------------------

# max_examples=12: cada ejemplo ejecuta el generador y lee hasta diez plantillas (módulos <= 3). Sin la fase de
# reducción: reducir un contraejemplo repetiría ese costo cientos de veces y el mensaje de fallo ya nombra la fase, el
# módulo y el recurso.
_PROPERTY_20_SETTINGS = settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large, HealthCheck.filter_too_much],
    phases=(Phase.explicit, Phase.reuse, Phase.generate),
)


@_PROPERTY_20_SETTINGS
@given(manifest=manifests(max_modules=3, max_endpoints=3))
def _check_property_20(manifest):
    names = [m["name"] for m in manifest["modules"]]
    # Dos módulos cuyos nombres solo difieren en signos darían el mismo identificador lógico de CloudFormation.
    assume(len({module_key(n) for n in names}) == len(names))
    with tempfile.TemporaryDirectory(prefix="s03-property20-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        manifest_path = work / "manifest.json"
        manifest_path.write_bytes(manifest_bytes(manifest))
        proc = run_generator(manifest_path, work / "out")
        assert proc.returncode == 0, f"el generador terminó con código {proc.returncode}: {(proc.stdout + proc.stderr)[-500:]}"
        problems = output_problems(load_output(work / "out", manifest), manifest)
        assert not problems, (
            f"Con un manifiesto de {len(names)} módulo(s) {names} y {len(manifest['migration_sequence'])} fase(s) "
            f"({len(rollback_pairs(manifest))} rollbacks esperados): " + _report(problems))


def test_property_20_advancing_or_reverting_a_phase_only_changes_that_module():
    """
    **Property 20: Avanzar o revertir una fase solo cambia ese módulo**

    Para todo manifiesto de `manifests()` con sus módulos y fases generados: la plantilla de la fase k+1 difiere de la
    de la fase k solo en los recursos, el permiso y las rutas del módulo migrado; y para todo módulo m migrado en la
    fase k, el rollback de m es la fase k con las rutas de m devueltas al monolito y las de los demás módulos migrados
    sin cambio, y aplicarlo dos veces da el mismo resultado que aplicarlo una vez.

    **Validates: Requirements 10.4, 11.1, 11.2, 11.3**
    """
    _check_property_20()


# ---------------------------------------------------------------------------
# Comprobación de las comprobaciones: salidas sintéticas conformes y variantes rotas
# ---------------------------------------------------------------------------
# La plantilla de muestra de la tarea 10.7 (fase 2 del manifiesto de muestra, válida para cfn-lint y `sam validate`)
# sirve de esqueleto. `render_sample(S)` es una instancia en memoria de `PhaseApiBuilder.render(S)`: la misma plantilla
# para el mismo conjunto de módulos. Tres estilos cubren las libertades que el diseño deja a la implementación:
#   minimal  declara solo los parámetros, condiciones y salidas que las funciones migradas necesitan;
#   full     declara siempre todos los parámetros y condiciones, y no declara salidas por función;
#   globals  como minimal, pero `Tracing` y `Runtime` van en `Globals.Function`, que solo existe con funciones.

STYLES = ("minimal", "full", "globals")
SAMPLE_ORDER = [step["module"] for step in SAMPLE_MANIFEST["migration_sequence"]]
_SKELETON = cfn.load_template_text(SAMPLE_PHASE_TEMPLATE)
_MODULE_RESOURCE_TYPES = ("AWS::Serverless::Function", "AWS::Lambda::Permission", "AWS::ApiGateway::Deployment")
_FUNCTION_ID = {"auth": "AuthFunction", "ordenes": "OrdenesFunction", "clientes": "ClientesFunction"}
_CODE_KEY = {"auth": "AuthCodeKey", "ordenes": "OrdenesCodeKey", "clientes": "ClientesCodeKey"}
_METHOD_ID = {
    "auth.login": "AuthLoginMethod", "auth.perfil": "AuthMeMethod",
    "ordenes.adjunto": "OrdenesAdjuntoMethod", "clientes.listar": "ClientesListMethod",
}
_FUNCTION_PARAMETERS = {
    "FunctionRuntime", "FunctionMemorySize", "FunctionTimeout", "FunctionHandler", "LambdaCodeBucket",
    "JWTSecretKey", "DBProxyEndpoint", "DBName", "DBSecretArn", "AttachToVpc",
}


def _monolith_integration(endpoint: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "Type": "HTTP_PROXY", "IntegrationHttpMethod": endpoint["method"],
        "Uri": {"Fn::Sub": "${MonolithURL}" + endpoint["path"].rstrip("/")},
        "ConnectionType": "VPC_LINK", "ConnectionId": {"Ref": "VpcLink"},
    }


def _lambda_integration(function_id: str) -> Dict[str, Any]:
    return {
        "Type": "AWS_PROXY", "IntegrationHttpMethod": "POST",
        "Uri": {"Fn::Sub": "arn:${AWS::Partition}:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${"
                           + function_id + ".Arn}/invocations"},
    }


def _sample_function(module: str, style: str) -> Dict[str, Any]:
    function = copy.deepcopy(_SKELETON["Resources"]["OrdenesFunction" if module == "ordenes" else "AuthFunction"])
    function["Properties"]["CodeUri"]["Key"] = {"Ref": _CODE_KEY[module]}
    if style == "globals":
        function["Properties"].pop("Tracing")
        function["Properties"].pop("Runtime")
    return function


def _sample_permission(function_id: str) -> Dict[str, Any]:
    permission = copy.deepcopy(_SKELETON["Resources"]["AuthFunctionInvokePermission"])
    permission["Properties"]["FunctionName"] = {"Ref": function_id}
    return permission


def render_sample(migrated: Iterable[str], style: str = "minimal") -> Dict[str, Any]:
    """La plantilla de API del manifiesto de muestra con los módulos `migrated` en Lambda y los demás en el monolito."""
    migrated = set(migrated)
    template = copy.deepcopy(_SKELETON)
    resources = template["Resources"]
    for resource_id in [r for r, v in resources.items() if v["Type"] in _MODULE_RESOURCE_TYPES]:
        del resources[resource_id]
    for module in SAMPLE_MANIFEST["modules"]:
        name, function_id = module["name"], _FUNCTION_ID[module["name"]]
        for endpoint in module["endpoints"]:
            resources[_METHOD_ID[endpoint["id"]]]["Properties"]["Integration"] = (
                _lambda_integration(function_id) if name in migrated else _monolith_integration(endpoint))
        if name in migrated:
            resources[function_id] = _sample_function(name, style)
            resources[f"{function_id}InvokePermission"] = _sample_permission(function_id)

    parameters = template["Parameters"]
    parameters["ClientesCodeKey"] = {"Type": "String"}
    if style != "full":
        keep = {"EnvironmentName", "ApiStageName", "MonolithURL"}
        if migrated:
            keep |= _FUNCTION_PARAMETERS | {_CODE_KEY[m] for m in migrated}
            if any(ep["requires_architectural_transformation"] for module in SAMPLE_MANIFEST["modules"]
                   if module["name"] in migrated for ep in module["endpoints"]):
                keep.add("AttachmentsBucketName")
        for name in [n for n in parameters if n not in keep]:
            del parameters[name]
        if not migrated:
            template.pop("Conditions", None)
    if style == "globals" and migrated:
        template["Globals"] = {"Function": {"Tracing": "Active", "Runtime": {"Ref": "FunctionRuntime"}}}
    template["Outputs"] = {"ApiId": {"Value": {"Ref": "RestAPI"}}}
    if style != "full":
        for name in SAMPLE_ORDER:
            if name in migrated:
                template["Outputs"][f"{_FUNCTION_ID[name]}Arn"] = {"Value": {"Fn::GetAtt": [_FUNCTION_ID[name], "Arn"]}}

    method_ids = sorted(r for r, v in resources.items() if v["Type"] == "AWS::ApiGateway::Method")
    routes = json.dumps([[r, resources[r]["Properties"].get("Integration")] for r in method_ids], sort_keys=True)
    deployment = "ApiDeployment" + hashlib.sha256(routes.encode("utf-8")).hexdigest()[:8]
    resources[deployment] = {
        "Type": "AWS::ApiGateway::Deployment", "DependsOn": method_ids, "Properties": {"RestApiId": {"Ref": "RestAPI"}}}
    resources["ApiStage"]["Properties"]["DeploymentId"] = {"Ref": deployment}
    return template


def sample_output(style: str = "minimal") -> PhaseOutput:
    """Fases 0 a 3 y los seis rollbacks del manifiesto de muestra: `render(S_k)` y `render(S_k \\ {m})`."""
    return PhaseOutput(
        {k: render_sample(SAMPLE_ORDER[:k], style) for k in range(len(SAMPLE_ORDER) + 1)},
        {(k, m): render_sample(set(SAMPLE_ORDER[:k]) - {m}, style) for k, m in rollback_pairs(SAMPLE_MANIFEST)},
    )


@pytest.mark.parametrize("style", STYLES)
def test_the_synthetic_templates_follow_the_phase_rules_of_the_design(style):
    """Control: las plantillas de muestra cumplen las comprobaciones de `test_s03_phases.py` y las de plantilla completa."""
    out = sample_output(style)
    problems = []
    for k, template in out.phases.items():
        problems += [f"fase {k}: {p}" for p in (
            destination_problems(template, SAMPLE_MANIFEST, k) + function_set_problems(template, SAMPLE_MANIFEST, k)
            + invoke_permission_problems(template, SAMPLE_MANIFEST) + rollback_template_problems(template))]
    for (k, module), template in out.rollbacks.items():
        remaining = set(SAMPLE_ORDER[:k]) - {module}
        view = with_migrated(SAMPLE_MANIFEST, remaining)
        problems += [f"fase {k} sin {module}: {p}" for p in (
            destination_problems(template, view, len(remaining)) + function_set_problems(template, view, len(remaining))
            + invoke_permission_problems(template, SAMPLE_MANIFEST) + rollback_template_problems(template))]
    assert not problems, _report(problems)


@pytest.mark.parametrize("style", STYLES)
def test_the_checks_accept_a_conforming_synthetic_output(style):
    """Control: avance y rollback conformes al diseño no producen ningún incumplimiento."""
    out = sample_output(style)
    assert len(out.phases) == 4 and len(out.rollbacks) == 6 == 3 + 2 + 1
    assert output_problems(out, SAMPLE_MANIFEST) == []


@pytest.mark.parametrize("style", STYLES)
def test_reverting_a_module_is_pure_idempotent_and_equals_the_reduced_phase(style):
    """
    Control de la función pura: para todo conjunto S de módulos migrados y todo m en S, `revert_module(render(S), m)` es
    `render(S \\ {m})`, no modifica su argumento y aplicada dos veces da lo mismo que una.
    """
    base = render_sample(set(), style)
    problems = []
    for size in range(1, len(SAMPLE_ORDER) + 1):
        for subset in itertools.combinations(SAMPLE_ORDER, size):
            phase = render_sample(subset, style)
            for module in subset:
                before = copy.deepcopy(phase)
                once = revert_module(phase, SAMPLE_MANIFEST, module, base)
                twice = revert_module(once, SAMPLE_MANIFEST, module, base)
                label = f"{{{', '.join(subset)}}} sin {module}"
                if phase != before:
                    problems.append(f"{label}: revert_module modificó su argumento")
                if normalized(once) != normalized(twice):
                    problems.append(f"{label}: aplicar dos veces no da lo mismo que una")
                reduced = render_sample(set(subset) - {module}, style)
                problems += [f"{label}: {p}" for p in rollback_problems(
                    phase, reduced, SAMPLE_MANIFEST, subset, module, base, None, len(subset))]
    assert not problems, _report(problems)


def test_the_advance_check_is_not_vacuous():
    """Control de no vacuidad (decisión B): un recurso extra en la fase k+1 se detecta y la plantilla conforme no."""
    out = sample_output()
    base = out.phases[0]
    assert advance_problems(out.phases[1], out.phases[2], SAMPLE_MANIFEST, "ordenes", base, 1) == []
    out.phases[2]["Resources"]["AuditTopic"] = {"Type": "AWS::SNS::Topic"}
    problems = advance_problems(out.phases[1], out.phases[2], SAMPLE_MANIFEST, "ordenes", base, 1)
    assert any("AuditTopic" in p for p in problems), problems


def test_a_module_without_lambda_endpoints_changes_nothing_when_it_is_migrated():
    """Control: R10.4 limita la diferencia, no exige que exista; un módulo que no pasa a Lambda no cambia la plantilla."""
    manifest = copy.deepcopy(SAMPLE_MANIFEST)
    for endpoint in manifest["modules"][2]["endpoints"]:
        endpoint["compute_target"] = "fargate"
    base = render_sample(set())
    assert advance_problems(render_sample({"auth", "ordenes"}), render_sample({"auth", "ordenes"}), manifest, "clientes", base, 2) == []


# Variantes rotas: (nombre, mutación, fragmento que el mensaje de incumplimiento debe nombrar). Las del avance mutan la
# fase 2 (migra `ordenes`); las del rollback, el de `auth` en la fase 2, salvo `last_module_*`, que muta el de `ordenes`.

def _drop(path: List[str]) -> Callable[[Dict[str, Any]], None]:
    def mutate(template: Dict[str, Any]) -> None:
        node = template
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
    return mutate


def _advance_extra_resource(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Resources"]["AuditTopic"] = {"Type": "AWS::SNS::Topic"}


def _advance_extra_function(o: PhaseOutput, style: str) -> None:
    everything = render_sample(SAMPLE_ORDER, style)
    for resource_id in ("ClientesFunction", "ClientesFunctionInvokePermission"):
        o.phases[2]["Resources"][resource_id] = everything["Resources"][resource_id]
    o.phases[2]["Parameters"].setdefault("ClientesCodeKey", {"Type": "String"})


def _advance_other_route_loses_auth(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Resources"]["AuthMeMethod"]["Properties"]["AuthorizationType"] = "NONE"


def _advance_other_route_moves_to_lambda(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Resources"]["ClientesListMethod"]["Properties"]["Integration"] = _lambda_integration("AuthFunction")


def _advance_module_route_changes_more_than_the_integration(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Resources"]["OrdenesAdjuntoMethod"]["Properties"]["AuthorizationType"] = "NONE"


def _advance_resource_dropped(o: PhaseOutput, style: str) -> None:
    _drop(["Resources", "VpcLink"])(o.phases[2])


def _advance_description_changes(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Description"] += " (fase 2)"


def _advance_unused_parameter(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Parameters"]["UnusedKnob"] = {"Type": "String"}


def _advance_parameter_default_changes(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Parameters"]["EnvironmentName"]["Default"] = "otro"


def _advance_stage_changes(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Resources"]["ApiStage"]["Properties"]["TracingEnabled"] = False


def _advance_extra_output(o: PhaseOutput, style: str) -> None:
    o.phases[2]["Outputs"]["MigratedModules"] = {"Value": "auth,ordenes"}


def _rollback_also_reverts_another_module(o: PhaseOutput, style: str) -> None:
    monolith = o.phases[0]["Resources"]["OrdenesAdjuntoMethod"]["Properties"]["Integration"]
    o.rollbacks[(2, "auth")]["Resources"]["OrdenesAdjuntoMethod"]["Properties"]["Integration"] = copy.deepcopy(monolith)


def _rollback_keeps_the_function(o: PhaseOutput, style: str) -> None:
    for resource_id in ("AuthFunction", "AuthFunctionInvokePermission"):
        o.rollbacks[(2, "auth")]["Resources"][resource_id] = copy.deepcopy(o.phases[2]["Resources"][resource_id])


def _rollback_leaves_a_route_on_lambda(o: PhaseOutput, style: str) -> None:
    lambda_route = o.phases[2]["Resources"]["AuthLoginMethod"]["Properties"]["Integration"]
    o.rollbacks[(2, "auth")]["Resources"]["AuthLoginMethod"]["Properties"]["Integration"] = copy.deepcopy(lambda_route)


def _rollback_changes_again_when_reapplied(o: PhaseOutput, style: str) -> None:
    shape = copy.deepcopy(o.phases[0]["Resources"]["AuthLoginMethod"]["Properties"]["Integration"])
    shape["TimeoutInMillis"] = 5000
    o.rollbacks[(2, "auth")]["Resources"]["AuthLoginMethod"]["Properties"]["Integration"] = shape


def _rollback_keeps_the_previous_deployment_id(o: PhaseOutput, style: str) -> None:
    rollback = o.rollbacks[(2, "auth")]
    o.rollbacks[(2, "auth")] = _rename(rollback, deployment_id(rollback), deployment_id(o.phases[2]))


def _rollback_extra_resource(o: PhaseOutput, style: str) -> None:
    o.rollbacks[(2, "auth")]["Resources"]["AuditTopic"] = {"Type": "AWS::SNS::Topic"}


def _rollback_drops_the_function_of_another_module(o: PhaseOutput, style: str) -> None:
    _drop(["Resources", "OrdenesFunction"])(o.rollbacks[(2, "auth")])


def _last_module_rollback_differs_from_the_previous_phase(o: PhaseOutput, style: str) -> None:
    o.rollbacks[(2, "ordenes")]["Description"] += " (rollback)"


BROKEN_VARIANTS = [
    ("advance_extra_resource", _advance_extra_resource, "AuditTopic"),
    ("advance_extra_function_of_another_module", _advance_extra_function, "ClientesFunction"),
    ("advance_another_route_loses_its_authorizer", _advance_other_route_loses_auth, "AuthMeMethod"),
    ("advance_another_route_moves_to_lambda", _advance_other_route_moves_to_lambda, "ClientesListMethod"),
    ("advance_module_route_changes_more_than_the_integration", _advance_module_route_changes_more_than_the_integration,
     "OrdenesAdjuntoMethod"),
    ("advance_resource_dropped", _advance_resource_dropped, "VpcLink"),
    ("advance_description_changes", _advance_description_changes, "Description"),
    ("advance_unused_parameter", _advance_unused_parameter, "UnusedKnob"),
    ("advance_parameter_default_changes", _advance_parameter_default_changes, "EnvironmentName"),
    ("advance_stage_changes", _advance_stage_changes, "ApiStage"),
    ("advance_extra_output", _advance_extra_output, "MigratedModules"),
    ("rollback_also_reverts_another_module", _rollback_also_reverts_another_module, "OrdenesAdjuntoMethod"),
    ("rollback_keeps_the_function", _rollback_keeps_the_function, "AuthFunction"),
    ("rollback_leaves_a_route_on_lambda", _rollback_leaves_a_route_on_lambda, "AuthLoginMethod"),
    ("rollback_changes_again_when_reapplied", _rollback_changes_again_when_reapplied, "no es idempotente"),
    ("rollback_keeps_the_previous_deployment_id", _rollback_keeps_the_previous_deployment_id, "id del despliegue"),
    ("rollback_extra_resource", _rollback_extra_resource, "AuditTopic"),
    ("rollback_drops_the_function_of_another_module", _rollback_drops_the_function_of_another_module, "OrdenesFunction"),
    ("last_module_rollback_differs_from_the_previous_phase", _last_module_rollback_differs_from_the_previous_phase,
     "igual a la plantilla de la fase 1"),
]


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("name, mutate, fragment", BROKEN_VARIANTS, ids=[v[0] for v in BROKEN_VARIANTS])
def test_the_checks_reject_a_broken_output(name, mutate, fragment, style):
    """Cada defecto (función extra, ruta de otro módulo cambiada, rollback que altera otras rutas, rollback no idempotente...) se detecta y se nombra."""
    out = sample_output(style)
    mutate(out, style)
    problems = output_problems(out, SAMPLE_MANIFEST)
    assert problems, f"{name}: ninguna comprobación detectó el defecto"
    assert any(fragment in p for p in problems), f"{name}: ningún incumplimiento nombra {fragment!r}:\n" + _report(problems)
