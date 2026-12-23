"""
Intento sobre el Baseline: empaquetado sin modificar sus archivos, tiempo acotado y `no aplicable` con evidencia
(tarea 25.9; R22.17, R22.19, R22.20, R22.21; Property 33, parte del intento sobre el Baseline; D-21).

`serverless`, `aws`, `sam` y PowerShell son los ejecutables falsos de `skills/_test_support/fake_cli.py`, al inicio del PATH:
registran cada llamada y ninguna prueba llama a AWS ni instala el CLI de Serverless. El Baseline es una copia sintetica con la
forma de `monolith/serverless_taller/` dentro de un repositorio sintetico, y el reloj es simulado.

  (a) R22.17     el hash del arbol del Baseline es el mismo antes y despues, y la salida queda solo en la carpeta de trabajo;
  (b) R22.17     con plantilla: ruta de la plantilla, comando, salida, codigo de salida, fecha y tiempo empleado;
  (c) R22.19-20  CLI ausente, cuenta o licencia, fallo ajeno a las plantillas o tiempo agotado: `no aplicable` con el motivo
                 exacto y la evidencia, sin `percent` ni mejora relativa, nunca 0 % (Property 33);
  (d) R22.19     el tiempo maximo es un parametro (4 horas por defecto) y se agota con un reloj simulado;
  (e) R22.17     el empaquetado no crea, modifica ni elimina recursos de AWS; las lecturas `${ssm:...}` se permiten y se registran.

Rojo esperado (tarea 25.10): falla porque `experiment/scripts/package_baseline.py` no existe.

Contrato de `experiment/scripts/package_baseline.py` (solo biblioteca estandar) que fija esta prueba:

  DEFAULT_TIME_BOX_HOURS = 4
  REPO                      raiz del repositorio; `main()` la lee en el momento de ejecutarse
  package(repo=REPO, *, source=None, work_dir=None, output_file=None, time_box_hours=DEFAULT_TIME_BOX_HOURS,
          clock=time.monotonic, today=None) -> dict
      source       por defecto `repo/monolith/serverless_taller`
      work_dir     por defecto `repo/experiment/results/baseline-work`; es una copia nueva (se borra lo que hubiera) y se rechaza
                   con ValueError, sin tocar nada, si es el Baseline, esta dentro de el o lo contiene (incluida la raiz del repo)
      output_file  por defecto `repo/experiment/results/baseline-packaging.json`
      clock        funcion sin argumentos que devuelve segundos (como `time.monotonic`); mide el tiempo empleado y el limite
      today        `datetime.date` de la fecha de la evidencia (por defecto, hoy)
      Resuelve `serverless` con el PATH (`shutil.which`), lo ejecuta con la carpeta de trabajo como directorio actual, escribe el
      archivo y devuelve el mismo diccionario. No despliega ni escribe en AWS: `serverless package` y, como mucho, lecturas.
  main(argv=None) -> int    opcion `--time-box-hours` (4 por defecto); devuelve 0 si escribio el archivo (empaquetado o `no aplicable`)

  Archivo `baseline-packaging.json` (UTF-8 sin BOM, LF, sangria de 2 espacios, claves en este orden):
    status      "empaquetado" (valor nuevo: el empaquetado no mide nada) o "no aplicable"
    template    solo con "empaquetado": ruta de la plantilla relativa al repo y con `/`
    reason      solo con "no aplicable": el motivo exacto; frases clave (sin acentos ni mayusculas, tomadas de R22.20):
                  CLI ausente           "... serverless ... no esta instalado"
                  cuenta o licencia     "cuenta o licencia" (o "cuenta o una licencia") y la linea de error del CLI
                  fallo ajeno           "causas ajenas a las plantillas" y la linea de error del CLI
                  tiempo agotado        "se agoto el tiempo" y "4 horas" (el limite aplicado)
                Cada motivo coincide con su frase y con ninguna de las otras tres.
    attempt     procedure (menciona `serverless package`), time_box_hours, elapsed_seconds (reloj inyectado),
                source_tree_sha256_before y source_tree_sha256_after (siempre iguales; algoritmo en `tree_hash`) y
                evidence: lista de {command, exit_code, output_excerpt (nunca vacio), date AAAA-MM-DD} en orden de ejecucion;
                la ultima entrada es el comando que decide el resultado (`serverless package`, o la comprobacion que no
                encontro el CLI)
  Con "no aplicable" el archivo no lleva `percent`, `rate` ni `improvement` (`run_info.validate_status_block` lo acepta).
"""
import datetime
import hashlib
import inspect
import json
import os
import re
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest

import package_baseline as pb
import run_info
from _test_support.fake_cli import FakeCli, is_mutating

TODAY = datetime.date(2026, 12, 24)
HOUR = 3600
RESULTS = "experiment/results"
WORK = f"{RESULTS}/baseline-work"
OUTPUT = f"{RESULTS}/baseline-packaging.json"

SOURCE_FILES: Dict[str, bytes] = {
    "serverless.yml": (b"service: taller-pyme-serverless\r\nframeworkVersion: '3'\r\nprovider:\r\n  name: aws\r\n"
                       b"  stage: ${opt:stage, 'dev'}\r\n  environment:\r\n"
                       b"    DATABASE_URL: ${ssm:/taller/${self:provider.stage}/database_url}\r\n"),
    "requirements.txt": b"psycopg2-binary==2.9.9\nPyJWT==2.8.0\n",
    ".env.example": b"DATABASE_URL=postgresql://usuario:clave@localhost/taller\n",
    "functions/auth/handler.py": b"def handler(event, context):\n    return {'statusCode': 200}\n",
    "shared/__init__.py": b"",
    "shared/db.py": b"def connect():\n    return None\n",
    "shared/blob.bin": bytes(range(256)),
}
OTHER_FILES: Dict[str, bytes] = {
    "README.md": b"# Repositorio sintetico\n",
    "monolith/migration-manifest.json": b"{}\n",
    f"{RESULTS}/deployability.json": b"{}\n",
}
TEMPLATE = {
    "AWSTemplateFormatVersion": "2010-09-09",
    "Resources": {
        "AuthLambdaFunction": {"Type": "AWS::Lambda::Function",
                               "Properties": {"FunctionName": "taller-pyme-serverless-dev-auth", "Runtime": "python3.11"}},
        "ApiGatewayRestApi": {"Type": "AWS::ApiGateway::RestApi", "Properties": {"Name": "dev-taller-pyme-serverless"}}}}
SSM_READS = ["/taller/dev/database_url", "/taller/dev/jwt_secret", "/taller/dev/redis_url", "/taller/dev/ses_sender"]
PACKAGE_LINE = "Service packaged (2s)"
PACKAGED = {"stdout": f"Packaging taller-pyme-serverless for stage dev\n{PACKAGE_LINE}\n", "template": TEMPLATE, "ssm_reads": SSM_READS}
LICENSE_LINE = 'Error: a Serverless Framework license key or account is required. Run "serverless login".'
FAILURE_LINE = "Error: spawn docker ENOENT (dockerizePip needs the Docker CLI)"
#: Error real de `serverless package` (3.40.0) sobre el Baseline: el plugin esta declarado en serverless.yml y no instalado.
PLUGIN_LINE = ('Serverless plugin "serverless-python-requirements" not found. Make sure it\'s installed and listed in the "plugins" '
               'section of your serverless config file. Run "serverless plugin install -n serverless-python-requirements" to install it.')
#: Las cuatro lineas de pie que el CLI imprime tras CUALQUIER error.
CLI_FOOTER = ("Environment: win32, node 24.13.0, framework 3.40.0, plugin 7.2.3, SDK 4.5.1\n"
              "Docs:        docs.serverless.com\nSupport:     forum.serverless.com\nBugs:        github.com/serverless/serverless/issues\n")
FOOTER_LINES = ["Docs:        docs.serverless.com", "Support:     forum.serverless.com", "Bugs:        github.com/serverless/serverless/issues",
                "docs.serverless.com", "forum.serverless.com", "github.com/serverless/serverless/issues"]

#: Un intento por escenario: `serverless` = configuracion del `serverless` falso; `jump` = segundos que el reloj simulado avanza
#: cuando el `serverless package` falso queda registrado; `absent` = el CLI de Serverless no esta en el PATH.
SCENARIOS: Dict[str, Dict[str, Any]] = {
    "packaged": dict(serverless=PACKAGED, jump=90),
    "cli-ausente": dict(absent=True),
    "cuenta-o-licencia": dict(serverless={"package_exit": 1, "stdout": "Serverless Framework V4\n", "stderr": LICENSE_LINE + "\n"}),
    "empaquetado-fallido": dict(serverless={"package_exit": 1, "stdout": "Packaging taller-pyme-serverless\n",
                                            "stderr": FAILURE_LINE + "\n"}),
    "tiempo-agotado": dict(serverless=PACKAGED, jump=5 * HOUR),
    "sin-salida": dict(serverless={"package_exit": 1}),
}
NOT_APPLICABLE = ["cli-ausente", "cuenta-o-licencia", "empaquetado-fallido", "tiempo-agotado"]
REASONS = {"cli-ausente": r"serverless.*no esta instalado", "cuenta-o-licencia": r"cuenta o (una )?licencia",
           "empaquetado-fallido": r"causas ajenas a las plantillas", "tiempo-agotado": r"agot\w*.*tiempo|tiempo.*agot\w*"}
EXACT_LINE = {"cuenta-o-licencia": LICENSE_LINE, "empaquetado-fallido": FAILURE_LINE}
NEVER_IN_NOT_APPLICABLE = {"percent", "rate", "improvement", "relative_percent", "absolute_percentage_points", "deployed", "total"}


# --- Utilidades --------------------------------------------------------------------------------------------------------
def put(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def plain(text: str) -> str:
    """Minusculas y sin acentos: la prueba fija frases clave, no la ortografia del motivo."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def tree_hash(root: Path) -> str:
    """SHA-256 del arbol (algoritmo del contrato): por cada archivo, en orden de ruta relativa con `/`, la ruta en UTF-8 y sus bytes."""
    files = {p.relative_to(root).as_posix(): p for p in Path(root).rglob("*") if p.is_file()}
    digest = hashlib.sha256()
    for relative in sorted(files):
        digest.update(relative.encode("utf-8"))
        digest.update(files[relative].read_bytes())
    return digest.hexdigest()


def snapshot(root: Path) -> Dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(root).rglob("*") if p.is_file()}


def all_keys(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from all_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from all_keys(item)


def option_value(args: List[str], flag: str) -> str:
    return args[args.index(flag) + 1]


class Lab:
    """Repositorio sintetico: el Baseline en `monolith/serverless_taller/` mas otros archivos que nadie debe tocar."""

    def __init__(self, base: Path):
        self.repo = Path(base) / "repo"
        self.source = self.repo / "monolith" / "serverless_taller"
        self.work = self.repo / WORK
        self.output = self.repo / OUTPUT
        for relative, data in SOURCE_FILES.items():
            put(self.source / relative, data)
        for relative, data in OTHER_FILES.items():
            put(self.repo / relative, data)


def prepare(base: Path, mp: pytest.MonkeyPatch, serverless: Optional[Dict[str, Any]] = None, absent: bool = False,
            setup: Optional[Callable[[Lab], None]] = None) -> Tuple[Lab, FakeCli]:
    """Repositorio sintetico y ejecutables falsos al inicio del PATH (con `absent`, sin ningun `serverless` en el PATH)."""
    lab = Lab(base)
    if setup:
        setup(lab)
    cli = FakeCli(Path(base) / "fake", serverless=serverless or {}).install(mp)
    if absent:
        for wrapper in cli.bin.glob("serverless*"):
            wrapper.unlink()
        mp.setenv("PATH", str(cli.bin))  # ni el `serverless` real del equipo puede encontrarse
        assert shutil.which("serverless") is None
    else:
        for tool in ("serverless", "aws", "sam"):  # nada de esto puede resolverse fuera de la carpeta falsa
            assert Path(shutil.which(tool)).parent == cli.bin, tool
    return lab, cli


class PackagingClock:
    """Reloj simulado en segundos: marca 1000 hasta que el `serverless package` falso queda registrado y 1000 + `jump` despues."""

    def __init__(self, cli: FakeCli, jump: float):
        self.cli, self.jump, self.reads = cli, float(jump), 0

    def __call__(self) -> float:
        self.reads += 1
        packaged = any(call["args"][:1] == ["package"] for call in self.cli.calls("serverless"))
        return 1000.0 + (self.jump if packaged else 0.0)


@dataclass
class Attempt:
    lab: Lab
    cli: FakeCli
    result: Dict[str, Any]
    raw: bytes
    written: Dict[str, Any]
    tree_before: str
    tree_after: str
    changed: List[str]

    @property
    def last_evidence(self) -> Dict[str, Any]:
        return self.written["attempt"]["evidence"][-1]


def run_attempt(base: Path, *, serverless: Optional[Dict[str, Any]] = None, absent: bool = False, jump: float = 0.0,
                setup: Optional[Callable[[Lab], None]] = None, **options: Any) -> Attempt:
    """Ejecuta `package()` una vez dentro de su propio PATH falso (el PATH se restaura al salir)."""
    with pytest.MonkeyPatch.context() as mp:
        lab, cli = prepare(base, mp, serverless, absent, setup)
        before, tree_before = snapshot(lab.repo), tree_hash(lab.source)
        result = pb.package(repo=lab.repo, clock=PackagingClock(cli, jump), today=TODAY, **options)
    assert lab.output.is_file(), "package() no escribio baseline-packaging.json"
    after = snapshot(lab.repo)
    raw = lab.output.read_bytes()
    changed = sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))
    return Attempt(lab, cli, result, raw, json.loads(raw.decode("utf-8")), tree_before, tree_hash(lab.source), changed)


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    cache: Dict[str, Attempt] = {}

    def get(name: str) -> Attempt:
        if name not in cache:
            cache[name] = run_attempt(tmp_path_factory.mktemp(name), **SCENARIOS[name])
        return cache[name]
    return get


# =====================================================================================================================
# (a) El Baseline no se modifica y la salida queda en la carpeta de trabajo (R22.17)
# =====================================================================================================================
@pytest.mark.parametrize("name", list(SCENARIOS))
def test_the_tree_hash_of_the_baseline_is_the_same_before_and_after_and_is_recorded(scenarios, name):
    run = scenarios(name)
    attempt = run.written["attempt"]
    assert re.fullmatch(r"[0-9a-f]{64}", run.tree_before)
    assert run.tree_before == run.tree_after
    assert attempt["source_tree_sha256_before"] == attempt["source_tree_sha256_after"] == run.tree_before


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_the_output_of_the_packaging_stays_only_in_the_work_folder(scenarios, name):
    run = scenarios(name)
    outside = [path for path in run.changed if not (path.startswith(WORK + "/") or path == OUTPUT)]
    assert outside == []  # ni el Baseline ni ningun otro archivo del repositorio cambian
    assert OUTPUT in run.changed


def test_serverless_runs_inside_a_byte_for_byte_copy_of_the_baseline_and_never_inside_the_original(scenarios):
    run = scenarios("packaged")
    packages = [call for call in run.cli.calls("serverless") if call["args"][:1] == ["package"]]
    assert len(packages) == 1
    assert os.path.samefile(packages[0]["cwd"], run.lab.work) and not os.path.samefile(packages[0]["cwd"], run.lab.source)
    for relative, data in SOURCE_FILES.items():
        assert (run.lab.work / relative).read_bytes() == data, relative


@pytest.mark.parametrize("name", ["cuenta-o-licencia", "packaged"])
def test_a_previous_packaging_in_the_work_folder_is_never_reused(tmp_path, name):
    def leave_a_previous_attempt(lab: Lab) -> None:
        put(lab.work / ".serverless" / "cloudformation-template-update-stack.json", b'{"Resources": {"Previa": {}}}')
        put(lab.work / "previa.txt", b"de un intento anterior")

    run = run_attempt(tmp_path, setup=leave_a_previous_attempt, **SCENARIOS[name])
    assert not (run.lab.work / "previa.txt").exists()
    if name == "packaged":
        assert json.loads((run.lab.repo / run.written["template"]).read_text(encoding="utf-8")) == TEMPLATE
    else:
        assert run.written["status"] == "no aplicable" and "template" not in run.written
        assert not (run.lab.work / ".serverless" / "cloudformation-template-update-stack.json").exists()


@pytest.mark.parametrize("where", ["source", "inside-source", "parent-of-source", "repo"])
def test_a_work_folder_that_is_or_contains_the_baseline_is_refused_before_touching_anything(tmp_path, where):
    with pytest.MonkeyPatch.context() as mp:
        lab, cli = prepare(tmp_path, mp, PACKAGED)
        target = {"source": lab.source, "inside-source": lab.source / "copia", "parent-of-source": lab.source.parent,
                  "repo": lab.repo}[where]
        before = snapshot(lab.repo)
        with pytest.raises(ValueError):
            pb.package(repo=lab.repo, work_dir=target, clock=PackagingClock(cli, 0), today=TODAY)
        assert snapshot(lab.repo) == before and cli.calls() == []


# =====================================================================================================================
# (b) Con plantilla: ruta, comando, salida, codigo de salida, fecha y tiempo empleado (R22.17)
# =====================================================================================================================
def test_a_packaging_that_produces_a_template_records_path_command_output_exit_code_date_and_time(scenarios):
    run = scenarios("packaged")
    data, evidence = run.written, run.last_evidence
    assert data["status"] == "empaquetado" and not {"reason", "percent", "rate", "improvement"} & set(data)
    assert data["template"].startswith(WORK + "/") and "\\" not in data["template"]  # relativa al repo y con `/`
    assert json.loads((run.lab.repo / data["template"]).read_text(encoding="utf-8")) == TEMPLATE
    logged = [call for call in run.cli.calls("serverless") if call["args"][:1] == ["package"]][0]
    assert evidence["command"].startswith("serverless package")
    assert all(flag in evidence["command"] for flag in logged["args"] if flag.startswith("--"))  # es el comando que se ejecuto
    assert evidence["exit_code"] == 0 and PACKAGE_LINE in evidence["output_excerpt"] and evidence["date"] == "2026-12-24"
    attempt = data["attempt"]
    assert attempt["elapsed_seconds"] == pytest.approx(90)  # medido con el reloj inyectado
    assert attempt["time_box_hours"] == 4 and "serverless package" in plain(attempt["procedure"])


def test_the_result_file_is_utf8_without_bom_lf_and_two_space_indent_and_is_what_package_returns(scenarios):
    run = scenarios("packaged")
    assert not run.raw.startswith(b"\xef\xbb\xbf") and b"\r" not in run.raw and run.raw.endswith(b"\n")
    assert run.raw.decode("utf-8") == json.dumps(run.written, ensure_ascii=False, indent=2) + "\n"
    assert run.result == run.written


# =====================================================================================================================
# (c) Intento no factible: `no aplicable` con motivo exacto y evidencia, nunca 0 % (R22.19, R22.20; Property 33)
# =====================================================================================================================
@pytest.mark.parametrize("name", NOT_APPLICABLE)
def test_an_infeasible_attempt_is_not_applicable_with_the_exact_reason_and_the_evidence(scenarios, name):
    run = scenarios(name)
    data, evidence = run.written, run.last_evidence
    assert data["status"] == "no aplicable" and "template" not in data
    reason = plain(data["reason"])
    assert re.search(REASONS[name], reason), data["reason"]
    assert not [other for other in NOT_APPLICABLE if other != name and re.search(REASONS[other], reason)], data["reason"]
    if name in EXACT_LINE:
        assert EXACT_LINE[name] in data["reason"] and EXACT_LINE[name] in evidence["output_excerpt"]
    assert evidence["command"].startswith("serverless") and isinstance(evidence["exit_code"], int)
    assert evidence["output_excerpt"].strip() and evidence["date"] == "2026-12-24"
    assert data["attempt"]["time_box_hours"] == 4 and "serverless package" in plain(data["attempt"]["procedure"])


@pytest.mark.parametrize("name", ["cuenta-o-licencia", "empaquetado-fallido"])
def test_the_command_of_a_failed_packaging_is_serverless_package_with_the_exit_code_of_the_cli(scenarios, name):
    evidence = scenarios(name).last_evidence
    assert evidence["command"].startswith("serverless package") and evidence["exit_code"] == 1


def test_a_missing_plugin_error_with_the_cli_footer_is_a_failure_unrelated_to_the_templates_and_not_an_account_requirement(tmp_path):
    """Regresion (B1): `docs.serverless.com` y `forum.serverless.com` del pie del error hacian pasar el fallo por falta de cuenta."""
    run = run_attempt(tmp_path, serverless={"package_exit": 1, "stderr": "Error:\n" + PLUGIN_LINE + "\n" + CLI_FOOTER})
    data, evidence = run.written, run.last_evidence
    reason = plain(data["reason"])
    assert data["status"] == "no aplicable" and "template" not in data
    assert "causas ajenas a las plantillas" in reason and 'Serverless plugin "serverless-python-requirements" not found' in data["reason"]
    assert PLUGIN_LINE in data["reason"]  # la linea exacta del error, no una linea del pie
    assert "cuenta o licencia" not in reason and "cuenta o una licencia" not in reason
    assert not any(label in data["reason"] for label in ("Docs:", "Support:", "Bugs:", "Environment:"))
    assert evidence["command"].startswith("serverless package") and evidence["exit_code"] == 1
    assert PLUGIN_LINE in evidence["output_excerpt"] and "Docs:        docs.serverless.com" in evidence["output_excerpt"]


def test_an_account_requirement_followed_by_the_cli_footer_is_still_detected_with_its_own_line_as_the_reason(tmp_path):
    run = run_attempt(tmp_path, serverless={"package_exit": 1, "stderr": "Error:\n" + LICENSE_LINE + "\n" + CLI_FOOTER})
    reason = run.written["reason"]
    assert run.written["status"] == "no aplicable" and re.search(REASONS["cuenta-o-licencia"], plain(reason))
    assert LICENSE_LINE in reason and "Bugs:" not in reason and "causas ajenas" not in plain(reason)


@pytest.mark.parametrize("text, is_account_message", [
    ("Serverless Framework V4 requires login", True), ('Run "serverless login" to continue', True),
    ("A Serverless Framework license key is required", True), ("You must sign in to continue", True),
    ("Please set a Serverless access key", True), ("SERVERLESS_ACCESS_KEY is not set", True),
    ("Log in to Serverless to use this command", True), ("Serverless account required", True),
    (PLUGIN_LINE, False), (FAILURE_LINE, False), ("The AWS Access Key Id you provided does not exist in our records", False),
    ("Missing credentials: AWS_ACCESS_KEY_ID", False), (CLI_FOOTER, False), *[(line, False) for line in FOOTER_LINES]])
def test_the_account_pattern_detects_login_and_license_messages_and_never_the_footer_of_an_error(text, is_account_message):
    assert bool(pb.ACCOUNT_PATTERN.search(text)) is is_account_message


def test_a_missing_cli_is_detected_without_running_any_packaging_command(scenarios):
    run = scenarios("cli-ausente")
    assert run.cli.calls("serverless") == [] and run.last_evidence["exit_code"] != 0


@pytest.mark.parametrize("name", NOT_APPLICABLE + ["sin-salida"])
def test_property_33_a_not_applicable_attempt_is_never_0_percent_and_carries_no_relative_improvement(scenarios, name):
    """**Property 33 (parte del intento sobre el Baseline)**: ningun resultado `no aplicable` se expresa como 0 % ni lleva mejora
    relativa; el resto de la propiedad esta en la tarea 24.1. **Validates: Requirements 22.20, 22.21**"""
    data = scenarios(name).written
    assert data["status"] == "no aplicable"
    assert not NEVER_IN_NOT_APPLICABLE & set(all_keys(data))
    assert not re.search(r"\b0(\.0+)?\s*%", json.dumps(data, ensure_ascii=False))
    assert run_info.validate_status_block(data, "baseline") == []  # incluye una salida no vacia aunque el CLI no imprima nada


# =====================================================================================================================
# (d) El tiempo maximo es un parametro (4 horas por defecto) y se agota con un reloj simulado (R22.19)
# =====================================================================================================================
def test_the_time_box_is_a_parameter_with_a_default_of_4_hours(scenarios):
    assert pb.DEFAULT_TIME_BOX_HOURS == 4
    assert inspect.signature(pb.package).parameters["time_box_hours"].default == 4
    assert scenarios("packaged").written["attempt"]["time_box_hours"] == 4


def test_an_attempt_that_runs_past_the_time_box_on_the_simulated_clock_is_not_applicable(scenarios):
    run = scenarios("tiempo-agotado")  # el reloj avanza 5 horas durante `serverless package`
    data = run.written
    assert data["status"] == "no aplicable" and "template" not in data  # aunque el CLI terminara bien, el intento esta fuera de tiempo
    assert "4 horas" in plain(data["reason"])
    assert data["attempt"]["elapsed_seconds"] == pytest.approx(5 * HOUR)
    assert run.last_evidence["command"].startswith("serverless package") and run.last_evidence["date"] == "2026-12-24"


def test_the_time_box_parameter_decides_when_the_time_runs_out(tmp_path):
    two_hours = 2 * HOUR
    within = run_attempt(tmp_path / "default", serverless=PACKAGED, jump=two_hours)
    shorter = run_attempt(tmp_path / "one-hour", serverless=PACKAGED, jump=two_hours, time_box_hours=1)
    assert within.written["status"] == "empaquetado" and within.written["attempt"]["time_box_hours"] == 4
    assert shorter.written["status"] == "no aplicable" and shorter.written["attempt"]["time_box_hours"] == 1
    assert re.search(REASONS["tiempo-agotado"], plain(shorter.written["reason"]))


# =====================================================================================================================
# (e) El empaquetado no crea, modifica ni elimina recursos de AWS (R22.17)
# =====================================================================================================================
@pytest.mark.parametrize("name", list(SCENARIOS))
def test_the_packaging_never_creates_modifies_or_deletes_aws_resources(scenarios, name):
    run = scenarios(name)
    assert run.cli.mutating_calls() == []
    assert not run.cli.calls("sam") and not run.cli.calls("powershell") and not run.cli.calls("pwsh")  # no despliega ni limpia


def test_the_reads_that_resolve_the_ssm_variables_are_allowed_and_recorded(scenarios):
    run = scenarios("packaged")
    reads = [call for call in run.cli.calls("aws") if call["args"][:2] == ["ssm", "get-parameter"]]
    assert [option_value(call["args"], "--name") for call in reads] == SSM_READS
    assert not any(call["mutating"] for call in reads)
    assert run.written["status"] == "empaquetado"  # leer SSM no impide el empaquetado


def test_the_fake_cli_flags_the_writes_the_packaging_must_never_make():
    for tool, args in [("serverless", ["deploy"]), ("serverless", ["remove"]), ("aws", ["ssm", "put-parameter", "--name", "/x"]),
                       ("aws", ["cloudformation", "create-stack"]), ("sam", ["deploy"])]:
        assert is_mutating(tool, args), (tool, args)
    for tool, args in [("serverless", ["package"]), ("serverless", ["--version"]), ("aws", ["ssm", "get-parameter", "--name", "/x"]),
                       ("aws", ["sts", "get-caller-identity"])]:
        assert not is_mutating(tool, args), (tool, args)


# =====================================================================================================================
# La CLI (tarea 25.10): `main(argv)` lee `REPO` del modulo en el momento de ejecutarse
# =====================================================================================================================
@pytest.mark.parametrize("argv, absent, status, hours", [(["--time-box-hours", "2"], False, "empaquetado", 2), ([], True, "no aplicable", 4)])
def test_main_writes_the_result_file_and_exits_0_for_both_outcomes(tmp_path, monkeypatch, argv, absent, status, hours):
    lab, cli = prepare(tmp_path, monkeypatch, PACKAGED, absent)
    monkeypatch.setattr(pb, "REPO", lab.repo)
    before = tree_hash(lab.source)
    assert pb.main(argv) == 0
    data = json.loads(lab.output.read_text(encoding="utf-8"))
    assert data["status"] == status and data["attempt"]["time_box_hours"] == hours
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["attempt"]["evidence"][-1]["date"])
    assert tree_hash(lab.source) == before == data["attempt"]["source_tree_sha256_after"]
    assert cli.mutating_calls() == []
