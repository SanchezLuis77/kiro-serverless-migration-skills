"""
test_s05_coverage.py: completitud por endpoint, cuatro verificaciones separadas (tarea 16.6, en rojo).
Cubre R16.1 y R16.2 (cláusulas RES del Skill 5: verifica la completitud de lo que se genera, y MET-1:
cobertura por endpoint). La propiedad opcional de la tarea 16.7 (Property 28) no está aquí.

Hecho que corrige: `CoverageAnalyzer.analyze` cuenta `compute_target == "lambda"` en el manifiesto y no mira ninguna
plantilla. Sin una sola plantilla sigue informando 29/29 (100 %), y el endpoint con
`requires_architectural_transformation` se cuenta como directo. El informe no dice, por endpoint, si la ruta está en la
fase final, si hay una función de cómputo, si la autorización corresponde a `auth_required` ni si se resolvieron los
anti-patrones bloqueantes.

El Validador se ejecuta como subproceso con la disposición por defecto (`<ws>/monolith/` y `<ws>/serverless-output/`,
sin `--workspace`) sobre la salida real de los Skills 01 a 04 del Monolito_Referencia, construida una vez por sesión y
copiada para cada escenario. Los escenarios con mutación cambian UN aspecto de una copia (nunca de la salida original).

Contrato que fijan estas pruebas (design.md, "gap-coverage.json" y Property 28; decisiones aprobadas del investigador):
  - La cobertura va en `gap-coverage.json["endpoint_completeness"]` y no entra en `deployment_ready` (decisión 4).
  - `endpoint_completeness` conserva las cifras del diseño: `total`, `direct`, `requires_transformation` y `checks`
    (cuántos endpoints cumplen cada una de las cuatro verificaciones). Para el Monolito_Referencia: 29, 28 y 1.
  - EXTENSIÓN DEL DISEÑO (el diseño solo da las cifras agregadas): `endpoints` es una lista con una fila por endpoint del
    manifiesto, con `id`, `requires_architectural_transformation` (bool) y `checks`, un objeto con las cuatro claves
    `route_in_final_phase`, `compute_defined`, `authorization_matches` y `blocking_anti_patterns_resolved`, cada una un
    booleano propio (no un solo booleano). Es lo que R16.1 exige ("cuatro verificaciones separadas, por endpoint").
  - Ruta presente: un `AWS::ApiGateway::Method` con el mismo método y la misma ruta (sin la barra final) en la plantilla
    de la ÚLTIMA fase (`strangler/phases/template-api-phase-<N>.yaml`, N mayor). Las fases anteriores y la fase 0 también
    contienen todas las rutas: leerlas no cuenta.
  - Cómputo definido: para `compute_target = lambda`, la función del módulo (`AWS::Serverless::Function`) está definida
    en esa misma plantilla de la fase final.
  - Autorización: `CUSTOM` con el authorizer si `auth_required` es verdadero; `NONE` si es falso.
  - Anti-patrones bloqueantes: son los de `severity = "critical"` (los que el Skill 01 cuenta en `critical_blockers`; en
    el Monolito_Referencia, solo `AP-local-filesystem`). Un endpoint sin ninguno cumple la verificación; uno con un
    anti-patrón bloqueante sin evidencia de resolución en la salida no la cumple. El diseño no dice qué recurso prueba la
    resolución de cada anti-patrón: por eso no hay aquí una prueba de caso positivo para un anti-patrón bloqueante.
  - Con el Monolito_Referencia y las opciones por defecto, el endpoint `transacciones.subir_adjunto` (el único con
    transformación) no cumple la cuarta verificación: es el 28 de `blocking_anti_patterns_resolved` del ejemplo del diseño.

Estas pruebas no se escriben contra una implementación: antes de la tarea 16.17 fallan por la aserción de
comportamiento (`gap-coverage.json` no tiene `endpoint_completeness` y, sin plantillas, el informe sigue en 29/29).

Uso:
    python -m pytest skills/skill-05-validator/scripts/tests/test_s05_coverage.py -v
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

import pytest

from _test_support.skill_registry import child_env

SCRIPTS = Path(__file__).resolve().parent.parent
REPO = SCRIPTS.parent.parent.parent
VALIDATOR = SCRIPTS / "validate_infrastructure.py"
S01 = REPO / "skills/skill-01-analyzer/scripts/analyze_monolith.py"
S02 = REPO / "skills/skill-02-persistence/scripts/generate_persistence.py"
S03 = REPO / "skills/skill-03-strangler/scripts/generate_strangler.py"
S04 = REPO / "skills/skill-04-uploads/scripts/generate_uploads.py"
MONOLITH = REPO / "monolith"

CHECKS = ("route_in_final_phase", "compute_defined", "authorization_matches", "blocking_anti_patterns_resolved")
FINAL_PHASE = Path("strangler") / "phases" / "template-api-phase-5.yaml"
TRANSFORMATION_ENDPOINT = "transacciones.subir_adjunto"

# Recursos de la plantilla de la fase final que las mutaciones tocan (nombres que genera el Skill 03).
ROUTE_METHOD_ID = "ApiClientesClienteIdHistorialGetMethod"     # GET /api/clientes/{cliente_id}/historial
COMPUTE_FUNCTION_ID = "ReportesFunction"                        # la función del módulo reportes
PROTECTED_METHOD_ID = "ApiClientesGetMethod"                    # GET /api/clientes/ (auth_required = true)
PUBLIC_METHOD_ID = "ApiAuthLoginPostMethod"                     # POST /api/auth/login (auth_required = false)

pytestmark = pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")


# ---------------------------------------------------------------------------
# Ejecución del Validador y lectura del informe
# ---------------------------------------------------------------------------

def _run(*args, env=None):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=str(REPO), env=env, timeout=900)


def _fake_sam(directory: Path) -> Path:
    """
    `sam` falso que termina bien al instante. Las comprobaciones de este archivo no dependen de SAM CLI, y cada
    `sam validate --lint` real tarda unos 8 s por plantilla: con el Validador ya implementado, 27 plantillas por
    ejecución y varios escenarios harían que estas pruebas tardaran minutos sin comprobar nada más.
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "sam.cmd").write_text("@echo off\r\necho valid SAM Template\r\nexit /b 0\r\n", encoding="ascii")
    posix = directory / "sam"
    posix.write_text("#!/bin/sh\necho 'valid SAM Template'\nexit 0\n", encoding="ascii")
    posix.chmod(posix.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return directory


def _validator_env(fake_sam_dir: Path) -> Dict[str, str]:
    """Entorno del Validador: `sam` falso primero y la carpeta del intérprete (donde pip instala cfn-lint) después."""
    env = child_env()
    env["PATH"] = os.pathsep.join([str(fake_sam_dir), str(Path(sys.executable).parent), env.get("PATH", "")])
    return env


@dataclass
class Run:
    """Una ejecución del Validador sobre un espacio de trabajo de prueba."""
    ws: Path
    proc: subprocess.CompletedProcess

    @property
    def validation_dir(self) -> Path:
        return self.ws / "serverless-output" / "validation"

    def tail(self) -> str:
        return f"stdout: ...{self.proc.stdout[-700:]}\nstderr: ...{self.proc.stderr[-400:]}"

    def json_file(self, name: str) -> dict:
        path = self.validation_dir / name
        assert path.exists(), f"el Validador no escribió {name} (código {self.proc.returncode})\n{self.tail()}"
        return json.loads(path.read_text(encoding="utf-8-sig"))

    def completeness(self) -> dict:
        data = self.json_file("gap-coverage.json")
        assert "endpoint_completeness" in data, (
            "gap-coverage.json no tiene `endpoint_completeness` (R16.1: la completitud por endpoint); "
            f"claves presentes: {sorted(data)}")
        return data["endpoint_completeness"]

    def table(self) -> Dict[str, dict]:
        """Fila por endpoint: `{id: fila}`, con las cuatro verificaciones como booleanos propios."""
        entries = self.completeness().get("endpoints")
        assert isinstance(entries, list) and entries, (
            "`endpoint_completeness` no tiene la lista `endpoints` con una fila por endpoint (R16.1)")
        rows: Dict[str, dict] = {}
        for entry in entries:
            assert isinstance(entry, dict) and "id" in entry and isinstance(entry.get("checks"), dict), (
                f"fila de endpoint sin `id` y `checks`: {entry!r}")
            rows[entry["id"]] = entry
        return rows

    def checks(self) -> Dict[str, Dict[str, object]]:
        return {eid: row["checks"] for eid, row in self.table().items()}


def _changed_cells(before: Dict[str, dict], after: Dict[str, dict]) -> Set[Tuple[str, str]]:
    """Celdas (endpoint, verificación) cuyo valor cambió entre dos informes del mismo manifiesto."""
    assert set(before) == set(after), (
        f"los dos informes no listan los mismos endpoints: {sorted(set(before) ^ set(after))}")
    return {(eid, check) for eid in before for check in CHECKS if before[eid].get(check) != after[eid].get(check)}


# ---------------------------------------------------------------------------
# Mutaciones sobre copias (texto de la plantilla tal como la escribe el Skill 03)
# ---------------------------------------------------------------------------

def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _resource_span(lines: List[str], logical_id: str) -> Tuple[int, int]:
    """Índices [inicio, fin) del bloque de un recurso (clave con 2 espacios de sangría) en `Resources`."""
    header = f"  {logical_id}:"
    start = next((i for i, line in enumerate(lines) if line.rstrip() == header), None)
    assert start is not None, f"la plantilla de la fase final no tiene el recurso {logical_id}"
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) > 2):
        end += 1
    return start, end


def _remove_resource(path: Path, logical_id: str) -> None:
    """Quita el recurso y su línea de `DependsOn` (si la hay): lo que haría quien elimina ese recurso."""
    lines = _read(path).split("\n")
    start, end = _resource_span(lines, logical_id)
    kept = lines[:start] + lines[end:]
    kept = [line for line in kept if line.strip() != f"- {logical_id}"]
    assert len(kept) < len(lines)
    _write(path, "\n".join(kept))


def _set_authorization(path: Path, method_id: str, protected: bool) -> None:
    """Deja el Method con `CUSTOM` y el authorizer (protected) o con `NONE` y sin authorizer."""
    lines = _read(path).split("\n")
    start, end = _resource_span(lines, method_id)
    block = lines[start:end]
    auth_type = next(i for i, line in enumerate(block) if line.strip().startswith("AuthorizationType:"))
    indent = block[auth_type][: len(block[auth_type]) - len(block[auth_type].lstrip())]
    block = [line for line in block if not line.strip().startswith("AuthorizerId:")]
    auth_type = next(i for i, line in enumerate(block) if line.strip().startswith("AuthorizationType:"))
    if protected:
        block[auth_type] = f"{indent}AuthorizationType: CUSTOM"
        block.insert(auth_type + 1, f"{indent}AuthorizerId: !Ref Authorizer")
    else:
        block[auth_type] = f"{indent}AuthorizationType: NONE"
    new_lines = lines[:start] + block + lines[end:]
    assert new_lines != lines, f"la mutación de autorización de {method_id} no cambió nada"
    _write(path, "\n".join(new_lines))


def _add_blocking_anti_pattern(manifest_path: Path, endpoint_id: str) -> None:
    """Añade `AP-local-filesystem` (critical, GAP-02) a un endpoint directo y mantiene coherente el resumen."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    endpoint = next(e for m in manifest["modules"] for e in m["endpoints"] if e["id"] == endpoint_id)
    assert not endpoint["requires_architectural_transformation"] and not endpoint["anti_patterns"]
    endpoint["anti_patterns"].append({
        "code": "AP-local-filesystem",
        "description": "Almacenamiento de archivos en el sistema de archivos local del servidor.",
        "gap_ids": ["GAP-02"],
        "severity": "critical",
        "location": "función 'guardar_archivo()'",
    })
    manifest["summary"]["critical_blockers"] += 1
    summary = manifest["summary"]["anti_pattern_summary"]
    summary["AP-local-filesystem"] = summary.get("AP-local-filesystem", 0) + 1
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Fixtures: la cadena 01 a 04 una vez por sesión, y un escenario por ejecución
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def chain(tmp_path_factory) -> Path:
    """Espacio de trabajo con la salida de los Skills 01 a 04 del Monolito_Referencia (disposición por defecto)."""
    ws = tmp_path_factory.mktemp("s05cov_chain")
    (ws / "monolith").mkdir()
    manifest = ws / "monolith" / "migration-manifest.json"
    out = ws / "serverless-output"
    steps = [
        ("skill-01", [S01, "--path", MONOLITH, "--output", manifest, "--analyzed-at", "2026-01-01T00:00:00+00:00"]),
        ("skill-02", [S02, "--manifest", manifest, "--monolith", MONOLITH, "--output", out / "persistence"]),
        ("skill-03", [S03, "--manifest", manifest, "--output", out / "strangler"]),
        ("skill-04", [S04, "--manifest", manifest, "--output", out / "uploads", "--bucket-name", "coverage-test"]),
    ]
    for name, cmd in steps:
        proc = _run(*cmd)
        assert proc.returncode == 0, f"{name} falló:\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}"
    return ws


@pytest.fixture(scope="session")
def fake_sam_dir(tmp_path_factory) -> Path:
    return _fake_sam(tmp_path_factory.mktemp("s05cov_bin"))


@pytest.fixture(scope="session")
def manifest(chain) -> dict:
    return json.loads((chain / "monolith" / "migration-manifest.json").read_text(encoding="utf-8-sig"))


def _endpoint_id(manifest: dict, method: str, path: str) -> str:
    for module in manifest["modules"]:
        for endpoint in module["endpoints"]:
            if endpoint["method"] == method and endpoint["path"] == path:
                return endpoint["id"]
    raise AssertionError(f"el manifiesto no tiene {method} {path}")


def _scenario(chain: Path, tmp_path_factory, fake_sam_dir: Path, name: str, *,
              templates: bool = True,
              mutate_output: Optional[Callable[[Path], None]] = None,
              mutate_manifest: Optional[Callable[[Path], None]] = None) -> Run:
    """Copia la cadena en un espacio nuevo, aplica la mutación y ejecuta el Validador sobre la copia."""
    ws = tmp_path_factory.mktemp(f"s05cov_{name}")
    shutil.copytree(chain / "monolith", ws / "monolith")
    if templates:
        shutil.copytree(chain / "serverless-output", ws / "serverless-output")
    if mutate_output is not None:
        mutate_output(ws / "serverless-output")
    if mutate_manifest is not None:
        mutate_manifest(ws / "monolith" / "migration-manifest.json")
    proc = _run(VALIDATOR, "--manifest", ws / "monolith" / "migration-manifest.json",
                "--output", ws / "serverless-output" / "validation", env=_validator_env(fake_sam_dir))
    return Run(ws, proc)


@pytest.fixture(scope="module")
def baseline(chain, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(chain, tmp_path_factory, fake_sam_dir, "baseline")


@pytest.fixture(scope="module")
def no_templates(chain, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(chain, tmp_path_factory, fake_sam_dir, "no_templates", templates=False)


@pytest.fixture(scope="module")
def route_removed(chain, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(chain, tmp_path_factory, fake_sam_dir, "route_removed",
                     mutate_output=lambda out: _remove_resource(out / FINAL_PHASE, ROUTE_METHOD_ID))


@pytest.fixture(scope="module")
def compute_removed(chain, tmp_path_factory, fake_sam_dir) -> Run:
    return _scenario(chain, tmp_path_factory, fake_sam_dir, "compute_removed",
                     mutate_output=lambda out: _remove_resource(out / FINAL_PHASE, COMPUTE_FUNCTION_ID))


@pytest.fixture(scope="module")
def authorization_mutated(chain, tmp_path_factory, fake_sam_dir) -> Run:
    def mutate(out: Path) -> None:
        _set_authorization(out / FINAL_PHASE, PROTECTED_METHOD_ID, protected=False)
        _set_authorization(out / FINAL_PHASE, PUBLIC_METHOD_ID, protected=True)
    return _scenario(chain, tmp_path_factory, fake_sam_dir, "authorization_mutated", mutate_output=mutate)


@pytest.fixture(scope="module")
def blocking_ap_unresolved(chain, tmp_path_factory, fake_sam_dir, manifest) -> Run:
    target = _endpoint_id(manifest, "GET", "/api/servicios/")
    return _scenario(chain, tmp_path_factory, fake_sam_dir, "blocking_ap_unresolved",
                     mutate_manifest=lambda path: _add_blocking_anti_pattern(path, target))


# ---------------------------------------------------------------------------
# Control: el manifiesto de partida
# ---------------------------------------------------------------------------

def test_control_reference_manifest_has_28_direct_endpoints_and_1_with_transformation(manifest):
    """Control: las cifras que el Validador debe informar salen de este manifiesto (29 = 28 + 1)."""
    endpoints = [e for m in manifest["modules"] for e in m["endpoints"]]
    transformed = [e["id"] for e in endpoints if e["requires_architectural_transformation"]]
    assert len(endpoints) == 29
    assert transformed == [TRANSFORMATION_ENDPOINT]
    assert all(e["compute_target"] == "lambda" for e in endpoints)
    assert len(endpoints) - len(transformed) == 28


def test_control_the_mutations_change_exactly_what_they_claim(
        chain, route_removed, compute_removed, authorization_mutated, blocking_ap_unresolved):
    """
    Control: cada escenario cambia una sola cosa de SU copia y solo en la plantilla de la fase final (las fases
    anteriores conservan lo que se quita), de modo que ninguna prueba de mutación pasa o falla por una copia mal hecha.
    """
    from _test_support import cfn

    def resources(root: Path, relative: Path) -> dict:
        return cfn.load_template(root / "serverless-output" / relative)["Resources"]

    def without_deployment(template: dict) -> dict:
        return {k: v for k, v in template.items() if not k.startswith("ApiDeployment")}

    original = resources(chain, FINAL_PHASE)
    phase0, phase4 = Path("strangler/template-api-gateway.yaml"), Path("strangler/phases/template-api-phase-4.yaml")

    after = resources(route_removed.ws, FINAL_PHASE)
    assert set(original) - set(after) == {ROUTE_METHOD_ID} and set(after) <= set(original)
    assert without_deployment(after) == without_deployment({k: v for k, v in original.items() if k != ROUTE_METHOD_ID})
    assert ROUTE_METHOD_ID in resources(route_removed.ws, phase4) and ROUTE_METHOD_ID in resources(route_removed.ws, phase0)

    after = resources(compute_removed.ws, FINAL_PHASE)
    assert set(original) - set(after) == {COMPUTE_FUNCTION_ID} and set(after) <= set(original)
    assert COMPUTE_FUNCTION_ID in resources(compute_removed.ws, phase4)

    after = resources(authorization_mutated.ws, FINAL_PHASE)
    protected, public = after[PROTECTED_METHOD_ID]["Properties"], after[PUBLIC_METHOD_ID]["Properties"]
    assert protected["AuthorizationType"] == "NONE" and "AuthorizerId" not in protected
    assert public["AuthorizationType"] == "CUSTOM" and public["AuthorizerId"] == {"Ref": "Authorizer"}
    assert {k: v for k, v in after.items() if k not in (PROTECTED_METHOD_ID, PUBLIC_METHOD_ID)} == {
        k: v for k, v in original.items() if k not in (PROTECTED_METHOD_ID, PUBLIC_METHOD_ID)}

    copied = blocking_ap_unresolved.ws / "serverless-output"
    assert all((copied / rel).read_bytes() == (chain / "serverless-output" / rel).read_bytes()
               for rel in ("strangler/phases/template-api-phase-5.yaml", "uploads/template-s3.yaml"))
    mutated_manifest = json.loads((blocking_ap_unresolved.ws / "monolith" / "migration-manifest.json")
                                  .read_text(encoding="utf-8-sig"))
    assert mutated_manifest["summary"]["critical_blockers"] == 2


# ---------------------------------------------------------------------------
# R16.1: cuatro verificaciones separadas por endpoint
# ---------------------------------------------------------------------------

def test_each_endpoint_reports_four_separate_boolean_checks(baseline, manifest):
    """R16.1: una fila por endpoint del manifiesto, con las cuatro verificaciones como booleanos propios."""
    table = baseline.table()
    expected_ids = {e["id"] for m in manifest["modules"] for e in m["endpoints"]}
    assert set(table) == expected_ids, f"endpoints distintos de los del manifiesto: {sorted(set(table) ^ expected_ids)}"
    for eid, row in table.items():
        checks = row["checks"]
        assert set(CHECKS) <= set(checks), f"{eid}: faltan verificaciones {sorted(set(CHECKS) - set(checks))}"
        for name in CHECKS:
            assert isinstance(checks[name], bool), f"{eid}.{name} debe ser un booleano propio, no {checks[name]!r}"


def test_complete_reference_output_passes_every_check_but_the_unresolved_blocking_anti_pattern(baseline):
    """
    R16.1 con la salida completa de los Skills 01 a 04: ruta, cómputo y autorización se cumplen en los 29 endpoints;
    la resolución del anti-patrón bloqueante falla solo en `transacciones.subir_adjunto`.
    """
    checks = baseline.checks()
    for name in CHECKS[:3]:
        failing = sorted(eid for eid, row in checks.items() if row.get(name) is not True)
        assert failing == [], f"{name} debe cumplirse en los 29 endpoints; falla en {failing}"
    unresolved = sorted(eid for eid, row in checks.items() if row.get("blocking_anti_patterns_resolved") is not True)
    assert unresolved == [TRANSFORMATION_ENDPOINT], (
        f"blocking_anti_patterns_resolved solo debe fallar en {TRANSFORMATION_ENDPOINT}; falla en {unresolved}")


def test_aggregate_check_counts_match_the_rows_and_the_design_example(baseline):
    """El ejemplo de design.md: 29, 29, 29 y 28; y cada cifra es la suma de las filas por endpoint."""
    completeness = baseline.completeness()
    rows = baseline.checks()
    aggregate = completeness.get("checks")
    assert isinstance(aggregate, dict), "endpoint_completeness no tiene el objeto `checks` con las cuatro cifras"
    for name in CHECKS:
        assert aggregate.get(name) == sum(1 for row in rows.values() if row.get(name) is True), (
            f"checks.{name}={aggregate.get(name)!r} no es el número de filas que la cumplen")
    assert [aggregate.get(name) for name in CHECKS] == [29, 29, 29, 28]


# ---------------------------------------------------------------------------
# R16.2: el endpoint con transformación se cuenta aparte
# ---------------------------------------------------------------------------

def test_endpoint_with_transformation_is_counted_apart_from_the_28_direct_ones(baseline):
    """R16.2: 28 directos y 1 con transformación (total 29); el segundo no se cuenta como directo."""
    completeness = baseline.completeness()
    assert (completeness.get("total"), completeness.get("direct"), completeness.get("requires_transformation")) == (
        29, 28, 1), f"cifras informadas: {({k: completeness.get(k) for k in ('total', 'direct', 'requires_transformation')})}"
    assert completeness["direct"] + completeness["requires_transformation"] == completeness["total"]
    flagged = sorted(eid for eid, row in baseline.table().items()
                     if row.get("requires_architectural_transformation") is True)
    assert flagged == [TRANSFORMATION_ENDPOINT]


def test_without_any_template_the_report_does_not_claim_29_of_29(no_templates):
    """
    Fila 6 del registro: sin ninguna plantilla el Validador sigue diciendo 29/29 (100 %). Ahora, ninguna ruta, ningún
    cómputo y ninguna autorización se cumplen, y ningún endpoint tiene las cuatro verificaciones en verdadero; las
    cifras de directos y con transformación salen del manifiesto y no cambian.
    """
    coverage = no_templates.json_file("validation-report.json").get("coverage") or {}
    assert coverage.get("covered_endpoints") != 29 and coverage.get("percentage") != 100.0, (
        f"sin plantillas el informe de cobertura dice {coverage}")
    assert "29/29" not in no_templates.proc.stdout, "sin plantillas la consola sigue diciendo 29/29"

    checks = no_templates.checks()
    assert len(checks) == 29
    for name in CHECKS[:3]:
        satisfied = sorted(eid for eid, row in checks.items() if row.get(name) is not False)
        assert satisfied == [], f"{name} debe ser falso sin plantillas; no lo es en {satisfied}"
    assert not any(all(row.get(name) is True for name in CHECKS) for row in checks.values())
    completeness = no_templates.completeness()
    assert (completeness.get("direct"), completeness.get("requires_transformation")) == (28, 1)


# ---------------------------------------------------------------------------
# Mutaciones sobre copias: cada una baja SU verificación y no las otras tres
# ---------------------------------------------------------------------------

def test_removing_a_route_from_the_final_phase_lowers_only_the_route_check(baseline, route_removed, manifest):
    """
    Se quita de la plantilla de la fase final (solo de esa) el `Method` de GET /api/clientes/{cliente_id}/historial:
    las fases anteriores y la fase 0 conservan la ruta, de modo que leer cualquiera de ellas no basta.
    Sin `Method` no hay `AuthorizationType` que comparar: el valor de `authorization_matches` de ESE endpoint no se
    fija (el diseño no lo define); el de los demás endpoints y las otras dos verificaciones del endpoint sí.
    """
    target = _endpoint_id(manifest, "GET", "/api/clientes/{cliente_id}/historial")
    after = route_removed.checks()
    assert after[target]["route_in_final_phase"] is False
    changed = _changed_cells(baseline.checks(), after) - {(target, "authorization_matches")}
    assert changed == {(target, "route_in_final_phase")}, f"cambiaron otras verificaciones: {sorted(changed)}"
    assert route_removed.completeness()["checks"]["route_in_final_phase"] == 28


def test_removing_the_compute_definition_lowers_only_the_compute_check(baseline, compute_removed, manifest):
    """Se quita la función del módulo reportes de la plantilla de la fase final: solo sus endpoints pierden el cómputo."""
    targets = {e["id"] for m in manifest["modules"] if m["name"] == "reportes" for e in m["endpoints"]}
    assert len(targets) == 5
    after = compute_removed.checks()
    assert {eid for eid in targets if after[eid]["compute_defined"] is False} == targets
    changed = _changed_cells(baseline.checks(), after)
    assert changed == {(eid, "compute_defined") for eid in targets}, f"cambiaron otras verificaciones: {sorted(changed)}"
    assert compute_removed.completeness()["checks"]["compute_defined"] == 29 - len(targets)


def test_changing_authorization_lowers_only_the_authorization_check(baseline, authorization_mutated, manifest):
    """
    Un endpoint con `auth_required = true` queda sin authorizer (`NONE`) y uno con `auth_required = false` queda con el
    authorizer (`CUSTOM`): "conforme a auth_required" vale en los dos sentidos. Ruta, cómputo y anti-patrones no cambian.
    """
    protected = _endpoint_id(manifest, "GET", "/api/clientes/")
    public = _endpoint_id(manifest, "POST", "/api/auth/login")
    after = authorization_mutated.checks()
    assert after[protected]["authorization_matches"] is False
    assert after[public]["authorization_matches"] is False
    changed = _changed_cells(baseline.checks(), after)
    assert changed == {(protected, "authorization_matches"), (public, "authorization_matches")}, (
        f"cambiaron otras verificaciones: {sorted(changed)}")
    assert authorization_mutated.completeness()["checks"]["authorization_matches"] == 27


def test_an_unresolved_blocking_anti_pattern_lowers_only_the_anti_pattern_check(baseline, blocking_ap_unresolved, manifest):
    """
    Un endpoint directo (GET /api/servicios/) recibe en el manifiesto `AP-local-filesystem` (critical) y la salida no
    trae nada que lo resuelva: solo baja `blocking_anti_patterns_resolved` de ese endpoint; la salida no cambió, así que
    ruta, cómputo y autorización siguen igual. El número de directos no cambia (el endpoint no pide transformación).
    """
    target = _endpoint_id(manifest, "GET", "/api/servicios/")
    after = blocking_ap_unresolved.checks()
    assert after[target]["blocking_anti_patterns_resolved"] is False
    changed = _changed_cells(baseline.checks(), after)
    assert changed == {(target, "blocking_anti_patterns_resolved")}, f"cambiaron otras verificaciones: {sorted(changed)}"
    completeness = blocking_ap_unresolved.completeness()
    assert completeness["checks"]["blocking_anti_patterns_resolved"] == 27
    assert (completeness["direct"], completeness["requires_transformation"]) == (28, 1)


def test_control_coverage_does_not_change_deployment_ready(baseline, blocking_ap_unresolved):
    """
    Control de la decisión 4: `deployment_ready` depende solo de los pasos de validación. El manifiesto con un
    anti-patrón bloqueante sin resolver (solo baja la cobertura; las plantillas son las mismas) da el mismo valor que el
    manifiesto original. Pasa hoy y no debe dejar de pasar cuando la tarea 16.17 añada las verificaciones.
    """
    original = baseline.json_file("validation-report.json")["deployment_ready"]
    mutated = blocking_ap_unresolved.json_file("validation-report.json")["deployment_ready"]
    assert mutated == original
