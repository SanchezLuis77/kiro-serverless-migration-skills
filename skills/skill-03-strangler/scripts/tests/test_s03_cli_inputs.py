"""
test_s03_cli_inputs.py: validación de `--api-stage` y `--monolith-url` del Skill 03 y documentación de sus códigos de
salida (tarea 10.13, rojo; R10.2, R28.2 y ETI: salida segura).

Hoy `--api-stage "a'b"` y `--monolith-url "http://x'y"` terminan con código 0 y dejan una plantilla que no es YAML
válido (registro de iteración, fila «Las opciones `--api-stage` y `--monolith-url` se escriben sin validar»). El Skill 02
ya valida sus opciones con el código de salida 4; el diseño no fija la validación para el Skill 03 y su contrato de salida
(design.md, «Skill 03, contrato») lista solo los códigos 0, 1 y 2. Estas pruebas añaden el código 4 con el mismo
significado que en el Skill 02 («opción inválida»).

Qué fija cada bloque:

  Reglas       `--api-stage` cumple `[A-Za-z0-9_-]{1,128}` (la regla de nombres de etapa de API Gateway: letras, números,
               guion y guion bajo, hasta 128 caracteres; el guion se admite en cualquier posición, ver «Set up a stage for
               a REST API» y `CreateStage` en la documentación de AWS). `--monolith-url` es una URL `http://` o `https://`
               con host, sin comillas, espacios ni caracteres de control (se comprueba con `urllib.parse`). El script no
               tiene `--region` ni `--environment` (la región y el entorno de la guía son marcadores, ver
               `test_s03_cli_and_guide.py`): no hay nada que validar.
  Entradas     Un valor inválido termina con código 4, con un mensaje en stderr que nombra la opción y SIN escribir ningún
  inválidas    archivo: la carpeta de salida ni siquiera se crea.
  Controles    Los valores válidos (incluidos el límite 128 de la etapa, etapas con guion como `dev-test`, `-`, `a-` y `-a`, y
  válidos      una URL con puerto y ruta) se aceptan, llegan al `Default` de la plantilla y la plantilla tiene cero errores
               de cfn-lint. El límite 129 está entre las entradas inválidas.
  Códigos      El docstring del script documenta 0, 1, 2 y 4, y NINGÚN código que el script no emita (hoy documenta el 3, que
               ninguna ruta emite, y no documenta el 4).
  Propiedades  (1) Ninguna combinación de entradas produce, con código 0, una plantilla que no sea YAML válido o que
               cfn-lint rechace; cualquier otro código es el 4 y no escribe nada. (2) Una combinación válida se acepta y
               una inválida termina con código 4 y nombra la opción inválida. La (2) no ejecuta cfn-lint.

Los ayudantes de la propiedad y del docstring tienen controles (`test_control_*`): comprueban que el oráculo de validez
sigue las reglas, que las estrategias producen valores válidos e inválidos y que la comprobación de la salida marca un YAML
roto, un valor que no llegó a la plantilla y un error de cfn-lint. No dependen del Skill y pasan desde el principio.

Uso:
    python -m pytest skills/skill-03-strangler/scripts/tests/test_s03_cli_inputs.py -v
"""
import ast
import re
import string
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Set
from urllib.parse import urlsplit

import pytest
import yaml
from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import strategies as st

from _test_support import cfn
from s03_support import GENERATOR, MANIFEST, run_generator

API_TEMPLATE = "template-api-gateway.yaml"
DEFAULT_MONOLITH_URL = "http://internal-monolith-alb.local"


# ---------------------------------------------------------------------------
# Reglas de validez (el oráculo de las pruebas)
# ---------------------------------------------------------------------------

API_STAGE_RULE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_FORBIDDEN_IN_URL = re.compile(r"[\s'\"\x00-\x1f\x7f]")


def is_valid_api_stage(value: str) -> bool:
    """Regla de AWS para nombres de etapa: letras, números, guion y guion bajo (el guion en cualquier posición), 1 a 128."""
    return API_STAGE_RULE.fullmatch(value) is not None


def is_valid_monolith_url(value: str) -> bool:
    """URL http o https con host, sin comillas, espacios ni caracteres de control, con un puerto válido si lo hay."""
    if not value or _FORBIDDEN_IN_URL.search(value):
        return False
    try:
        parts = urlsplit(value)
        parts.port  # noqa: B018 (urlsplit valida el puerto al leerlo)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


# ---------------------------------------------------------------------------
# Entradas inválidas: código 4, la opción nombrada en stderr y ningún archivo
# ---------------------------------------------------------------------------

INVALID_OPTIONS = [
    ("--api-stage", "a'b"),
    ("--api-stage", 'a"b'),
    ("--api-stage", ""),
    ("--api-stage", "con espacio"),
    ("--api-stage", "prod/v1"),
    ("--api-stage", "a\nb"),
    ("--api-stage", "a\tb"),
    ("--api-stage", "$(whoami)"),
    ("--api-stage", "etapa;otra"),
    ("--api-stage", "é"),
    ("--api-stage", "x" * 129),
    ("--monolith-url", "http://x'y"),
    ("--monolith-url", 'http://x"y'),
    ("--monolith-url", ""),
    ("--monolith-url", "http://"),
    ("--monolith-url", "http:///ruta"),
    ("--monolith-url", "ftp://host"),
    ("--monolith-url", "host:5000"),
    ("--monolith-url", "10.0.5.12:5000"),
    ("--monolith-url", "http://host name"),
    ("--monolith-url", "http://host/ruta con espacio"),
    ("--monolith-url", "http://host\n"),
    ("--monolith-url", "http://host\x1b[0m"),
    ("--monolith-url", "http://host:99999"),
    ("--monolith-url", "http://host:abc"),
]


@pytest.mark.parametrize("option, value", INVALID_OPTIONS, ids=lambda item: repr(item)[:28])
def test_invalid_option_exits_4_names_the_option_and_writes_nothing(tmp_path, option, value):
    """**Validates: Requirements 10.2, 28.2**"""
    out = tmp_path / "out"
    run = run_generator(MANIFEST, out, option, value)
    files = sorted(p.name for p in out.rglob("*")) if out.exists() else []
    assert run.returncode == 4, (
        f"{option} {value!r}: código {run.returncode} (se esperaba 4)\n"
        f"stdout: ...{run.stdout[-300:]}\nstderr: ...{run.stderr[-300:]}")
    assert option in run.stderr, f"stderr no nombra {option}: {run.stderr!r}"
    assert not out.exists(), f"El generador escribió archivos con una opción inválida: {files}"


def test_the_invalid_cases_are_invalid_by_the_stated_rules():
    """Control: la lista de entradas inválidas es inválida según el oráculo (si no, la prueba esperaría un rechazo erróneo)."""
    for option, value in INVALID_OPTIONS:
        rule = is_valid_api_stage if option == "--api-stage" else is_valid_monolith_url
        assert not rule(value), f"{option} {value!r} es válido según la regla"


# ---------------------------------------------------------------------------
# Entradas válidas: aceptadas, llegan a la plantilla y cfn-lint no encuentra errores
# ---------------------------------------------------------------------------

VALID_COMBINATIONS = [
    ("a", "http://10.0.5.12:5000"),
    ("A_9", "https://monolito.interno.example.com"),
    ("0", DEFAULT_MONOLITH_URL),
    ("x" * 128, "https://monolito.example.com:8443/api/v1"),
    ("dev-test", "http://10.0.5.12:5000"),
    ("-", DEFAULT_MONOLITH_URL),
    ("a-", DEFAULT_MONOLITH_URL),
    ("-a", DEFAULT_MONOLITH_URL),
    ("a-" * 64, "https://monolito.example.com:8443/api/v1"),
]


def accepted_output_problems(out: Path, stage: str, url: str) -> List[str]:
    """
    Problemas de una salida que el generador aceptó (código 0): una plantilla que no es YAML, un valor que no llegó
    intacto al `Default` de su parámetro o un error de cfn-lint en la plantilla del API (y en su última fase, si hay).
    """
    problems: List[str] = []
    for path in sorted(out.rglob("*.yaml")):
        try:
            cfn.load_template(path)
        except yaml.YAMLError as exc:
            problems.append(f"{path.relative_to(out).as_posix()} no es YAML válido: {str(exc)[:120]!r}")
    if problems:
        return problems
    defaults = cfn.parameter_defaults(cfn.load_template(out / API_TEMPLATE))
    for name, expected in (("ApiStageName", stage), ("MonolithURL", url)):
        if defaults.get(name) != expected:
            problems.append(f"{name}: la plantilla tiene {defaults.get(name)!r} y se pasó {expected!r}")
    phases = sorted((out / "phases").glob("template-api-phase-*.yaml"),
                    key=lambda p: int(re.search(r"-(\d+)\.yaml$", p.name).group(1))) if (out / "phases").is_dir() else []
    for path in [out / API_TEMPLATE] + phases[-1:]:
        errors = cfn.lint_errors(path)
        if errors:
            problems.append(f"cfn-lint rechaza {path.relative_to(out).as_posix()}: {errors[:2]}")
    return problems


@pytest.mark.parametrize("stage, url", VALID_COMBINATIONS, ids=lambda item: str(item)[:24])
def test_valid_options_are_accepted_and_the_template_has_no_cfn_lint_errors(tmp_path, stage, url):
    """
    Incluye el límite de la etapa (128 caracteres; los 129 están entre las entradas inválidas), etapas con guion (`dev-test`,
    y `-`, `a-`, `-a`, que la regla de AWS admite) y una URL con puerto y ruta. Se pasa `--opción=valor` para que argparse no
    lea `-a` como otra opción.

    **Validates: Requirements 10.2, 28.2**
    """
    assert is_valid_api_stage(stage) and is_valid_monolith_url(url)
    out = tmp_path / "out"
    run = run_generator(MANIFEST, out, f"--api-stage={stage}", f"--monolith-url={url}")
    assert run.returncode == 0, f"código {run.returncode}\nstderr: ...{run.stderr[-300:]}"
    assert accepted_output_problems(out, stage, url) == []
    assert f"ApiStageName={stage}" in (out / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Códigos de salida del docstring
# ---------------------------------------------------------------------------

def documented_exit_codes(docstring: str) -> Dict[int, str]:
    """Código y descripción de cada línea `<n> — <texto>` de la sección «Códigos de salida:» del docstring."""
    lines = docstring.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip().lower().startswith("códigos de salida")), None)
    if start is None:
        return {}
    codes: Dict[int, str] = {}
    for line in lines[start + 1:]:
        if not line.strip():
            if codes:
                break
            continue
        found = re.match(r"\s*(\d+)\s*[—–-]+\s*(.+)$", line)
        if not found:
            break
        codes[int(found.group(1))] = found.group(2).strip()
    return codes


def _int_value(node: ast.AST, constants: Dict[str, int]) -> Optional[int]:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def emitted_exit_codes(tree: ast.AST) -> Set[int]:
    """
    Códigos que el script puede emitir según su AST: los argumentos constantes de `sys.exit`, `exit`, `quit` y
    `raise SystemExit(...)` (también por una constante de módulo), y el 2 de `parser.error`. `sys.exit()` sin
    argumento es 0.
    """
    constants = {target.id: node.value.value
                 for node in ast.walk(tree) if isinstance(node, ast.Assign)
                 and isinstance(node.value, ast.Constant) and isinstance(node.value.value, int)
                 for target in node.targets if isinstance(target, ast.Name)}
    codes: Set[int] = set()
    for node in ast.walk(tree):
        call = node.exc if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) else node
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
        if (owner, name) == ("sys", "exit") or (not owner and name in ("exit", "quit", "SystemExit")):
            value = _int_value(call.args[0], constants) if call.args else 0
            if value is not None:
                codes.add(value)
        elif name == "error" and owner == "parser":
            codes.add(2)
    return codes


def _script_tree() -> ast.Module:
    return ast.parse(GENERATOR.read_text(encoding="utf-8-sig"))


def test_docstring_documents_exit_codes_0_1_2_and_4():
    """El 4 es el de «opción inválida» y nombra las dos opciones que se validan."""
    documented = documented_exit_codes(ast.get_docstring(_script_tree()) or "")
    missing = {0, 1, 2, 4} - set(documented)
    assert not missing, f"El docstring no documenta los códigos {sorted(missing)}; documenta {sorted(documented)}"
    line = documented[4].lower()
    assert "--api-stage" in line and "--monolith-url" in line and "inv" in line, f"Código 4: {documented[4]!r}"


def test_docstring_documents_no_exit_code_the_script_never_emits():
    """Hoy documenta el 3 («Error de escritura del output»), que ninguna ruta emite."""
    tree = _script_tree()
    documented = set(documented_exit_codes(ast.get_docstring(tree) or ""))
    emitted = emitted_exit_codes(tree)
    phantom = documented - emitted
    assert not phantom, (f"El docstring documenta los códigos {sorted(phantom)}, que el script nunca emite "
                         f"(emite {sorted(emitted)})")


def test_control_the_docstring_and_exit_code_readers_follow_the_stated_format():
    docstring = ("Resumen.\n\nCódigos de salida:\n    0 — Éxito\n    1 — Falta algo\n    4 — Opción inválida\n\nAutor: X\n")
    assert documented_exit_codes(docstring) == {0: "Éxito", 1: "Falta algo", 4: "Opción inválida"}
    assert documented_exit_codes("Sin sección de códigos.") == {}
    source = ("import sys\nBAD = 4\nparser.error('x')\n"
              "def f():\n    sys.exit(1)\n    sys.exit(BAD)\n    raise SystemExit(7)\n    sys.exit()\n    sys.exit(code)\n")
    assert emitted_exit_codes(ast.parse(source)) == {0, 1, 2, 4, 7}


# ---------------------------------------------------------------------------
# Propiedad: ninguna combinación produce, con código 0, una plantilla que cfn-lint rechace
# ---------------------------------------------------------------------------

_HOST = st.from_regex(r"[a-z0-9]([a-z0-9-]{0,15}[a-z0-9])?(\.[a-z0-9]{1,8}){0,3}", fullmatch=True)
_PATH = st.one_of(st.just(""), st.from_regex(r"(/[A-Za-z0-9._~-]{1,8}){1,3}/?", fullmatch=True))
VALID_URLS = st.builds(
    lambda scheme, host, port, path: f"{scheme}://{host}{'' if port is None else f':{port}'}{path}",
    st.sampled_from(["http", "https"]), _HOST, st.none() | st.integers(1, 65535), _PATH)
VALID_STAGES = st.one_of(st.from_regex(r"[A-Za-z0-9_-]{1,40}", fullmatch=True), st.just("x" * 128), st.just("a-" * 64))

_HOSTILE_CHARS = st.sampled_from(list(string.printable) + ["\x1b", "\x7f", "é", "ñ", "ü", "\u00a0"])
HOSTILE_TEXT = st.text(alphabet=_HOSTILE_CHARS, max_size=24)
_BAD_INSERTS = st.sampled_from(["'", '"', " ", "\n", "\t", "\x1b", "\x7f"])


def _with_insertion(valid: st.SearchStrategy) -> st.SearchStrategy:
    """Un valor válido con un carácter prohibido en una posición cualquiera: siempre inválido."""
    return st.builds(lambda value, bad, index: value[:index % (len(value) + 1)] + bad + value[index % (len(value) + 1):],
                     valid, _BAD_INSERTS, st.integers(0, 200))


API_STAGES = st.one_of(VALID_STAGES, VALID_STAGES, _with_insertion(VALID_STAGES), HOSTILE_TEXT, st.just("x" * 129))
MONOLITH_URLS = st.one_of(
    VALID_URLS, VALID_URLS, _with_insertion(VALID_URLS), HOSTILE_TEXT,
    st.builds(lambda url, scheme: scheme + url[url.index("://"):], VALID_URLS, st.sampled_from(["ftp", "ws", "file", ""])),
    st.sampled_from(["http://", "https://", "http:///x", "http://:80", "host:5000"]))


_PROPERTY_SETTINGS = settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow],
                              phases=(Phase.explicit, Phase.reuse, Phase.generate))


def _run_with_options(work: str, stage: str, url: str):
    """Ejecuta el generador con `--opción=valor` (así un valor que empieza por `-` no lo lee argparse como otra opción)."""
    out = Path(work) / "out"
    run = run_generator(MANIFEST, out, f"--api-stage={stage}", f"--monolith-url={url}")
    context = f"--api-stage={stage!r} --monolith-url={url!r}: código {run.returncode}\nstderr: ...{run.stderr[-300:]}"
    return out, run, context


@_PROPERTY_SETTINGS
@given(stage=API_STAGES, url=MONOLITH_URLS)
def test_property_no_input_combination_gives_exit_0_with_a_yaml_that_cfn_lint_rejects(stage, url):
    """
    Para cualquier combinación de `--api-stage` y `--monolith-url`: con código 0, todas las plantillas son YAML válido, los
    valores llegan intactos al `Default` y la plantilla del API (y su última fase) tiene cero errores de cfn-lint; con
    cualquier otro código, ese código es el 4 y el generador no escribió nada.

    **Validates: Requirements 10.2, 28.2**
    """
    with tempfile.TemporaryDirectory() as work:
        out, run, context = _run_with_options(work, stage, url)
        if run.returncode == 0:
            assert accepted_output_problems(out, stage, url) == [], context
        else:
            assert run.returncode == 4, context
            assert not out.exists(), f"Escribió archivos con una opción inválida. {context}"


@_PROPERTY_SETTINGS
@given(stage=API_STAGES, url=MONOLITH_URLS)
def test_property_exactly_the_valid_combinations_are_accepted_and_the_others_name_the_invalid_option(stage, url):
    """
    Una combinación válida (según `is_valid_api_stage` y `is_valid_monolith_url`) se acepta con código 0; una inválida
    termina con código 4 y su stderr nombra al menos una de las opciones inválidas.

    **Validates: Requirements 10.2, 28.2**
    """
    invalid = [name for name, ok in (("--api-stage", is_valid_api_stage(stage)),
                                     ("--monolith-url", is_valid_monolith_url(url))) if not ok]
    with tempfile.TemporaryDirectory() as work:
        _, run, context = _run_with_options(work, stage, url)
        if not invalid:
            assert run.returncode == 0, f"Rechazó una combinación válida. {context}"
        else:
            assert run.returncode == 4, f"No rechazó una combinación inválida ({invalid}). {context}"
            assert any(name in run.stderr for name in invalid), f"stderr no nombra {invalid}. {context}"


def test_control_the_validity_rules_follow_the_stated_definitions():
    assert is_valid_api_stage("x" * 128) and not is_valid_api_stage("x" * 129)
    assert is_valid_api_stage("A_9") and is_valid_api_stage("0")
    assert all(is_valid_api_stage(value) for value in ("a-b", "dev-test", "-", "a-", "-a", "a-" * 64, "-" * 128))
    assert not is_valid_api_stage("-" * 129)
    assert not any(is_valid_api_stage(value) for value in ("", "a b", "a'b", "é", "a\n", "a/b", "a.b"))
    for url in ("http://10.0.5.12:5000", "https://m.example.com", "http://m.example.com:8080/api/v1", "http://[::1]:5000"):
        assert is_valid_monolith_url(url), url
    for url in ("", "http://", "ftp://h", "h:80", "http://h:99999", "http://h:x", "http://h x", "http://h\n", "http://h'",
                'http://h"', "http://h\x1b", "http://h\u00a0x", "//h"):
        assert not is_valid_monolith_url(url), url


def test_control_the_strategies_draw_valid_and_invalid_values_for_both_options():
    seen = {"stage valid": 0, "stage invalid": 0, "url valid": 0, "url invalid": 0, "dash": 0, "limit": 0,
            "stage valid with dash": 0}

    @settings(max_examples=150, deadline=None, database=None, phases=(Phase.generate,),
              suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])
    @given(stage=API_STAGES, url=MONOLITH_URLS)
    def sample(stage, url):
        seen["stage valid" if is_valid_api_stage(stage) else "stage invalid"] += 1
        seen["url valid" if is_valid_monolith_url(url) else "url invalid"] += 1
        seen["dash"] += stage.startswith("-") or url.startswith("-")
        seen["limit"] += len(stage) in (128, 129)
        seen["stage valid with dash"] += is_valid_api_stage(stage) and "-" in stage

    sample()
    assert all(count > 0 for name, count in seen.items() if name != "dash"), seen


def test_control_the_output_check_flags_broken_yaml_a_lost_value_and_a_cfn_lint_error(tmp_path):
    good = ("AWSTemplateFormatVersion: '2010-09-09'\nParameters:\n  ApiStageName:\n    Type: String\n    Default: 'prod'\n"
            "  MonolithURL:\n    Type: String\n    Default: 'http://m.local'\nResources:\n  Topic:\n"
            "    Type: AWS::SNS::Topic\n")

    def problems(name: str, text: str) -> List[str]:
        out = tmp_path / name
        out.mkdir()
        (out / API_TEMPLATE).write_text(text, encoding="utf-8")
        return accepted_output_problems(out, "prod", "http://m.local")

    assert problems("good", good) == []
    assert any("YAML" in p for p in problems("broken", good.replace("'prod'", "'a'b'")))
    assert any("ApiStageName" in p for p in problems("lost", good.replace("'prod'", "'qa'")))
    assert any("cfn-lint" in p for p in problems("lint", good.replace("AWS::SNS::Topic", "AWS::Bogus::Thing")))
