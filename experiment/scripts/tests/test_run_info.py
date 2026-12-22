"""
Pruebas de las utilidades comunes de los medidores (tarea 22.1; R22.20, R23.7, R27.3).

  - el bloque `run` tiene los campos de R23.7 y el hash del commit;
  - un resultado sin `run` falla la validacion; `estimado` no se usa; `no medido` exige `reason`; `no aplicable` exige
    `reason` y la evidencia del intento (comando, salida y fecha) y no admite `percent`;
  - `write_result` escribe UTF-8 sin BOM, con LF, sangria de 2 espacios y el orden de claves de "Data Models", y se
    niega a escribir un resultado invalido.
"""
import copy
import datetime
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "run_info.py"
_spec = importlib.util.spec_from_file_location("run_info", SCRIPT)
ri = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ri)

SHA = "a" * 40


def fake_runner(responses):
    """Runner que contesta segun la herramienta; `None` simula que falta o falla."""
    def runner(command):
        key = " ".join(command[:2]) if command[0] == "docker" else command[0]
        if command[0] == "git":
            key = "git"
        return responses.get(key)
    return runner


FULL = {"git": SHA + "\n", "cfn-lint": "cfn-lint 1.64.0\n", "sam": "SAM CLI, version 1.175.0\n",
        "aws": "aws-cli/2.43.7 Python/3.13 Windows/11\n", "docker --version": "Docker version 27.3.1, build ce12230\n",
        "docker ps": "CONTAINER ID\n", "docker version": "27.3.1\n"}


def valid_result(**extra):
    payload = {"run": ri.run_block(fake_runner(FULL), today=datetime.date(2026, 12, 22)), "metric": "MET-1",
               "treatment": "t3", "status": "medido", "total_endpoints": 29}
    payload.update(extra)
    return payload


def test_run_block_has_the_fields_of_r23_7_and_the_commit_hash():
    run = ri.run_block(fake_runner(FULL), today=datetime.date(2026, 12, 22))
    assert list(run) == ["commit", "date", "python", "tools", "postgres_image"]
    assert run["commit"] == SHA and run["date"] == "2026-12-22" and run["python"]
    assert run["tools"] == {"cfn-lint": "1.64.0", "sam": "1.175.0", "aws": "2.43.7",
                            "docker": {"client": "27.3.1", "engine": "27.3.1"}}
    assert run["postgres_image"].startswith("postgres:")
    assert ri.validate_run(run) == []


def test_missing_tools_are_null_and_a_docker_engine_that_does_not_answer_is_null():
    responses = dict(FULL, sam=None, aws=None)
    responses["docker ps"] = None
    run = ri.run_block(fake_runner(responses), today=datetime.date(2026, 12, 22))
    assert run["tools"]["sam"] is None and run["tools"]["aws"] is None
    assert run["tools"]["docker"]["engine"] is None and run["tools"]["docker"]["client"] == "27.3.1"
    assert ri.validate_run(run) == []


def test_run_block_fails_clearly_without_a_commit_hash():
    with pytest.raises(RuntimeError, match="hash del commit"):
        ri.run_block(fake_runner(dict(FULL, git=None)))


def test_the_real_run_block_of_this_machine_is_valid():
    run = ri.run_block()
    assert ri.validate_run(run) == []
    assert run["postgres_image"] == ri.postgres_image()


def test_a_result_without_run_fails_validation():
    payload = valid_result()
    del payload["run"]
    assert any("falta el bloque `run`" in p for p in ri.validate_result(payload))
    broken = valid_result()
    broken["run"]["commit"] = "abc"
    assert any("hash completo" in p for p in ri.validate_result(broken))


def test_the_estimated_status_exists_but_is_never_accepted():
    assert ri.ESTIMADO in ri.STATUSES and ri.ESTIMADO not in ri.USED_STATUSES
    problems = ri.validate_result(valid_result(status="estimado"))
    assert any("no se usa" in p for p in problems)


def test_not_measured_requires_a_reason_and_carries_no_figures():
    assert ri.validate_result(valid_result(status="no medido", reason="motor de Docker sin iniciar")) == []
    assert any("exige `reason`" in p for p in ri.validate_result(valid_result(status="no medido")))
    assert any("`functional` ni `percent`" in p
               for p in ri.validate_result(valid_result(status="no medido", reason="x", percent=0.0)))


def test_not_applicable_requires_reason_and_evidence_and_admits_no_percent():
    evidence = [{"command": "serverless package", "exit_code": 1, "output_excerpt": "licencia", "date": "2026-12-26"}]
    baseline = {"status": "no aplicable", "reason": "el CLI exige una licencia", "attempt": {"evidence": evidence}}
    assert ri.validate_result(valid_result(baseline=baseline)) == []
    for field in ("command", "output_excerpt", "date"):
        incomplete = copy.deepcopy(baseline)
        incomplete["attempt"]["evidence"][0][field] = ""
        assert any(field in p for p in ri.validate_result(valid_result(baseline=incomplete))), field
    assert any("exige `reason`" in p for p in ri.validate_result(valid_result(baseline=dict(baseline, reason=""))))
    no_evidence = {"status": "no aplicable", "reason": "x"}
    assert any("evidencia del intento" in p for p in ri.validate_result(valid_result(baseline=no_evidence)))
    for key in ("percent", "rate", "improvement"):
        assert any(f"no admite `{key}`" in p for p in ri.validate_result(valid_result(baseline=dict(baseline, **{key: 0}))))


def test_write_result_writes_utf8_without_bom_lf_two_space_indent_and_design_key_order(tmp_path):
    payload = {"total_endpoints": 29, "status": "medido", "treatment": "t3", "metric": "MET-1",
               "run": ri.run_block(fake_runner(FULL), today=datetime.date(2026, 12, 22)), "nota": "cobertura funcional"}
    target = tmp_path / "salida" / "resultado.json"
    ri.write_result(target, payload)
    raw = target.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and raw.endswith(b"}\n")
    text = raw.decode("utf-8")
    assert text.startswith('{\n  "run": {\n    "commit"')
    data = json.loads(text)
    assert list(data) == ["run", "metric", "treatment", "status", "total_endpoints", "nota"]
    assert ri.write_result is not None and json.dumps(data, ensure_ascii=False, indent=2) + "\n" == text


def test_write_result_refuses_an_invalid_result_and_writes_nothing(tmp_path):
    target = tmp_path / "x.json"
    with pytest.raises(ValueError, match="no se escribe"):
        ri.write_result(target, {"metric": "MET-1", "status": "medido"})
    assert not target.exists()


def test_these_tests_carry_the_evaluation_marker(request):
    assert request.node.get_closest_marker("evaluation") is not None