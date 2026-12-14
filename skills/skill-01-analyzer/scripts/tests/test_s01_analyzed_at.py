"""
test_s01_analyzed_at.py: marca de tiempo reproducible y advertencia del manifiesto (Skill 01, R27.1 y R28.4).

El Analizador escribía `metadata.analyzed_at` con la hora real, de modo que dos ejecuciones con el
mismo monolito y las mismas opciones daban archivos distintos. La tarea 4.12 añade la opción
`--analyzed-at <ISO 8601>` y, si no se da, la variable de entorno estándar `SOURCE_DATE_EPOCH`
(segundos Unix). Sin ninguna de las dos se conserva el comportamiento anterior (hora real). Este
archivo fija:

  - la normalización: toda fecha ISO 8601 válida se escribe como `datetime.isoformat()` en UTC
    (el mismo formato que ya tenía el campo); una fecha sin zona horaria se toma como UTC;
  - la prioridad: `--analyzed-at`, luego `SOURCE_DATE_EPOCH`, luego la hora real;
  - un valor inválido no se ignora: termina con código 4, con un mensaje claro, sin escribir nada;
  - el manifiesto abre con el campo raíz `_warning` (R28.4, D-18), cuyo texto es el canónico de
    `_test_support/policy.py`, copiado en el bloque `# BEGIN common:professional-review`.

La prueba de determinismo transversal (`_test_support/test_determinism.py`) y la de política de
salida (`test_generated_output_policy.py`) ejercen lo mismo sobre el Monolito_Referencia; aquí se
comprueban las reglas finas con el monolito pequeño `fargate_loop`.

Uso:
    python -m pytest skills/skill-01-analyzer/scripts/tests/test_s01_analyzed_at.py -v
"""
import functools
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

from _test_support import policy
from _test_support.skill_registry import child_env

# __file__ está en skills/skill-01-analyzer/scripts/tests/
TESTS_DIR = Path(__file__).resolve().parent
ANALYZER = TESTS_DIR.parent / "analyze_monolith.py"
FIXTURE = TESTS_DIR / "fixtures" / "monoliths" / "fargate_loop"

EPOCH_2026 = "1767225600"           # 2026-01-01T00:00:00Z
ISO_2026 = "2026-01-01T00:00:00+00:00"

_SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@functools.lru_cache(maxsize=1)
def _analyzer_module():
    """`analyze_monolith.py` cargado como archivo independiente, igual que las demás pruebas del Skill."""
    spec = importlib.util.spec_from_file_location("analyze_monolith", ANALYZER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_analyzer(tmp_path: Path, *extra_args: str, env_extra=None):
    """Ejecuta el Analizador sobre `fargate_loop`; devuelve (proceso, ruta del manifiesto)."""
    output = tmp_path / "migration-manifest.json"
    env = child_env()
    env.pop("SOURCE_DATE_EPOCH", None)     # el entorno de quien ejecuta la prueba no debe influir
    env.update(env_extra or {})
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(FIXTURE), "--output", str(output), *extra_args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, cwd=str(tmp_path), timeout=120,
    )
    return proc, output


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


# ---------------------------------------------------------------------------
# Normalización de --analyzed-at (en proceso)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
    ("2026-01-01T00:00:00Z", "2026-01-01T00:00:00+00:00"),
    ("2026-01-01T00:00:00", "2026-01-01T00:00:00+00:00"),            # sin zona: UTC
    ("2026-01-01T00:00", "2026-01-01T00:00:00+00:00"),               # sin segundos
    ("2026-01-01 05:30:00+05:30", "2026-01-01T00:00:00+00:00"),      # otra zona: se convierte a UTC
    ("2025-12-31T19:00:00-05:00", "2026-01-01T00:00:00+00:00"),
    ("2026-03-04T10:20:30.5Z", "2026-03-04T10:20:30.500000+00:00"),  # fracción de 1 a 6 dígitos
    ("  2026-01-01T00:00:00Z  ", "2026-01-01T00:00:00+00:00"),       # espacios alrededor
])
def test_valid_iso_dates_are_normalised_to_utc_isoformat(value, expected):
    """**Validates: Requirements 27.1**"""
    assert _analyzer_module()._parse_analyzed_at(value) == expected


@pytest.mark.parametrize("value", [
    "", "ayer", "2026-01-01", "2026-13-01T00:00:00Z", "2026-01-32T00:00:00Z", "2026-01-01T25:00:00Z",
    "2026-01-01T00:00:00+24:00", "2026-01-01T00:00:00 UTC", "1767225600", "2026/01/01T00:00:00Z",
    "2026-01-01T00:00:00.1234567Z",
])
def test_invalid_iso_dates_raise_value_error_naming_the_option(value):
    """**Validates: Requirements 27.1**"""
    with pytest.raises(ValueError, match="--analyzed-at"):
        _analyzer_module()._parse_analyzed_at(value)


@pytest.mark.parametrize("value", ["", "abc", "-1", "1.5", "1767225600s", "99999999999999999999"])
def test_invalid_source_date_epoch_raises_value_error_naming_the_variable(value):
    """**Validates: Requirements 27.1**"""
    with pytest.raises(ValueError, match="SOURCE_DATE_EPOCH"):
        _analyzer_module()._parse_source_date_epoch(value)


def test_resolution_priority_is_option_then_environment_then_real_clock():
    """**Validates: Requirements 27.1**"""
    resolve = _analyzer_module()._resolve_analyzed_at
    assert resolve("2026-02-02T00:00:00Z", {"SOURCE_DATE_EPOCH": EPOCH_2026}) == "2026-02-02T00:00:00+00:00"
    assert resolve(None, {"SOURCE_DATE_EPOCH": EPOCH_2026}) == ISO_2026
    assert resolve(None, {}) is None
    assert resolve(None, {"SOURCE_DATE_EPOCH": "  "}) is None          # vacía: como si no existiera


def test_an_invalid_value_is_never_ignored_in_favour_of_the_next_source():
    """**Validates: Requirements 27.1**"""
    resolve = _analyzer_module()._resolve_analyzed_at
    with pytest.raises(ValueError, match="--analyzed-at"):
        resolve("no-es-una-fecha", {"SOURCE_DATE_EPOCH": EPOCH_2026})
    with pytest.raises(ValueError, match="SOURCE_DATE_EPOCH"):
        resolve(None, {"SOURCE_DATE_EPOCH": "no-es-un-entero"})


@_SETTINGS
@given(
    moment=st.datetimes(min_value=datetime(1971, 1, 1), max_value=datetime(2100, 1, 1)),
    minutes=st.integers(min_value=-1439, max_value=1439),
)
def test_property_any_aware_datetime_is_normalised_to_its_utc_isoformat(moment, minutes):
    """
    Para toda fecha con zona (desplazamiento de -23:59 a +23:59), el valor normalizado es
    `datetime.isoformat()` de la misma fecha en UTC, y normalizar de nuevo no lo cambia.

    **Validates: Requirements 27.1**
    """
    aware = moment.replace(tzinfo=timezone(timedelta(minutes=minutes)))
    parse = _analyzer_module()._parse_analyzed_at
    normalised = parse(aware.isoformat())
    assert normalised == aware.astimezone(timezone.utc).isoformat()
    assert normalised.endswith("+00:00")
    assert parse(normalised) == normalised


@_SETTINGS
@given(seconds=st.integers(min_value=0, max_value=4_102_444_800))
def test_property_source_date_epoch_is_the_utc_isoformat_of_the_unix_time(seconds):
    """
    **Validates: Requirements 27.1**
    """
    module = _analyzer_module()
    parsed = module._parse_source_date_epoch(str(seconds))
    assert parsed == datetime.fromtimestamp(seconds, timezone.utc).isoformat()
    assert module._parse_analyzed_at(parsed) == parsed


# ---------------------------------------------------------------------------
# El CLI de extremo a extremo
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def fixed_manifest(tmp_path_factory):
    """Manifiesto de `fargate_loop` analizado con `--analyzed-at` fijo."""
    work = tmp_path_factory.mktemp("analyzed-at")
    proc, output = run_analyzer(work, "--analyzed-at", "2026-01-01T00:00:00Z")
    assert proc.returncode == 0, proc.stderr[-800:]
    return load(output)


def test_analyzed_at_option_fixes_the_metadata_timestamp(fixed_manifest):
    """**Validates: Requirements 27.1**"""
    assert fixed_manifest["metadata"]["analyzed_at"] == ISO_2026


def test_source_date_epoch_fixes_the_timestamp_when_there_is_no_option(tmp_path):
    """**Validates: Requirements 27.1**"""
    proc, output = run_analyzer(tmp_path, env_extra={"SOURCE_DATE_EPOCH": EPOCH_2026})
    assert proc.returncode == 0, proc.stderr[-800:]
    assert load(output)["metadata"]["analyzed_at"] == ISO_2026


def test_the_option_wins_over_source_date_epoch(tmp_path):
    """**Validates: Requirements 27.1**"""
    proc, output = run_analyzer(
        tmp_path, "--analyzed-at", "2027-07-07T07:07:07+00:00", env_extra={"SOURCE_DATE_EPOCH": EPOCH_2026})
    assert proc.returncode == 0, proc.stderr[-800:]
    assert load(output)["metadata"]["analyzed_at"] == "2027-07-07T07:07:07+00:00"


def test_without_option_or_environment_the_real_clock_is_used(tmp_path):
    """**Validates: Requirements 27.1**"""
    before = datetime.now(timezone.utc) - timedelta(seconds=2)
    proc, output = run_analyzer(tmp_path)
    after = datetime.now(timezone.utc) + timedelta(seconds=2)
    assert proc.returncode == 0, proc.stderr[-800:]
    stamp = load(output)["metadata"]["analyzed_at"]
    assert before <= datetime.fromisoformat(stamp) <= after
    assert stamp.endswith("+00:00")


def test_two_runs_with_the_same_fixed_timestamp_write_identical_bytes(tmp_path):
    """**Validates: Requirements 27.1**"""
    runs = []
    for name in ("a", "b"):
        work = tmp_path / name
        work.mkdir()
        proc, output = run_analyzer(work, "--analyzed-at", ISO_2026)
        assert proc.returncode == 0, proc.stderr[-400:]
        runs.append(output.read_bytes())
    assert runs[0] == runs[1]


@pytest.mark.parametrize("args, env_extra, culprit", [
    (("--analyzed-at", "ayer"), None, "--analyzed-at"),
    (("--analyzed-at", ""), None, "--analyzed-at"),
    ((), {"SOURCE_DATE_EPOCH": "no-es-un-entero"}, "SOURCE_DATE_EPOCH"),
])
def test_an_invalid_value_exits_with_code_4_without_writing_the_manifest(tmp_path, args, env_extra, culprit):
    """**Validates: Requirements 27.1**"""
    proc, output = run_analyzer(tmp_path, *args, env_extra=env_extra)
    assert proc.returncode == 4, f"código {proc.returncode}; stderr: {proc.stderr[-400:]}"
    assert "INVALID_ANALYZED_AT" in proc.stderr and culprit in proc.stderr
    assert not output.exists(), "un valor inválido no debe producir manifiesto"


def test_the_cli_help_documents_the_option_and_the_environment_variable():
    proc = subprocess.run([sys.executable, str(ANALYZER), "--help"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=child_env(), timeout=60)
    assert proc.returncode == 0
    assert "--analyzed-at" in proc.stdout and "SOURCE_DATE_EPOCH" in proc.stdout


# ---------------------------------------------------------------------------
# R28.4: el campo raíz `_warning`
# ---------------------------------------------------------------------------

def test_warning_is_the_first_root_key_and_is_the_canonical_text(fixed_manifest):
    """**Validates: Requirements 28.4**"""
    assert list(fixed_manifest)[0] == policy.WARNING_FIELD == "_warning"
    assert fixed_manifest["_warning"] == policy.PROFESSIONAL_REVIEW_WARNING
    assert policy.has_professional_review_warning(fixed_manifest["_warning"])


def test_the_warning_is_copied_in_the_common_block_and_matches_the_canonical_text():
    """**Validates: Requirements 28.4**"""
    source = ANALYZER.read_text(encoding="utf-8-sig")
    match = re.search(
        r"^# BEGIN common:professional-review\r?\n(.*?)\r?\n# END common:professional-review\r?$",
        source, re.MULTILINE | re.DOTALL)
    assert match, "falta el bloque `# BEGIN common:professional-review` ... `# END common:professional-review`"
    namespace: dict = {}
    exec(compile(match.group(1), "<common:professional-review>", "exec"), namespace)   # solo la constante
    defined = {name for name in namespace if not name.startswith("__")}
    assert defined == {"PROFESSIONAL_REVIEW_WARNING"}
    assert namespace["PROFESSIONAL_REVIEW_WARNING"] == policy.PROFESSIONAL_REVIEW_WARNING
