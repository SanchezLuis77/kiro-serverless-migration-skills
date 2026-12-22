"""
Pruebas del comparador de respuestas de MET-1 (tarea 22.4; R20.3).
El resultado esperado son las hojas del cuerpo del monolito sin los campos volatiles; un handler es equivalente si
devuelve el mismo estado y el mismo valor en cada hoja esperada (puede devolver hojas adicionales).
"""
import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "functional_cases.py"
_spec = importlib.util.spec_from_file_location("functional_cases_compare", SCRIPT)
fc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fc)

BODY = {"ok": True, "mensaje": "OK", "datos": {"total": 2, "items": [
    {"id": 1, "nombre": "Ana", "created_at": "2025-06-01T08:00:00"},
    {"id": 2, "nombre": "Luis", "created_at": "2025-06-01T08:00:00"}], "vacio": [], "nada": None}}


def test_flatten_gives_one_leaf_per_value_and_keeps_empty_containers_and_none():
    leaves = fc.flatten(BODY)
    assert leaves["datos.items[1].nombre"] == "Luis"
    assert leaves["datos.vacio"] == [] and leaves["datos.nada"] is None
    assert "datos.items" not in leaves and "datos" not in leaves


def test_ignore_patterns_accept_a_wildcard_index_and_whole_subtrees():
    assert fc.is_ignored("datos.items[0].created_at", ["datos.items[*].created_at"])
    assert fc.is_ignored("datos.items[12].created_at", ["datos.items[*].created_at"])
    assert not fc.is_ignored("datos.items[0].nombre", ["datos.items[*].created_at"])
    assert fc.is_ignored("datos.items[0].nombre", ["datos.items"])
    assert not fc.is_ignored("datos.items_total", ["datos.items"])


def test_body_subset_drops_only_the_ignored_leaves():
    subset = fc.body_subset(BODY, ["datos.items[*].created_at"])
    assert "datos.items[0].created_at" not in subset and subset["datos.items[0].nombre"] == "Ana"
    assert len(subset) == len(fc.flatten(BODY)) - 2


def _expected():
    return {"status": 200, "body_subset": fc.body_subset(BODY, ["datos.items[*].created_at"])}


def test_equal_response_is_ok_even_with_extra_leaves_and_different_volatile_values():
    actual = json.loads(json.dumps(BODY))
    actual["datos"]["items"][0]["created_at"] = "otra fecha"
    actual["datos"]["extra"] = "hoja adicional"
    result = fc.compare_response(_expected(), 200, json.dumps(actual), ["datos.items[*].created_at"])
    assert result == {"ok": True, "expected_status": 200, "actual_status": 200, "diff": []}


def test_a_different_value_is_reported_with_path_expected_and_actual():
    actual = json.loads(json.dumps(BODY))
    actual["datos"]["items"][1]["nombre"] = "Otro"
    result = fc.compare_response(_expected(), 200, actual)
    assert result["ok"] is False
    assert result["diff"] == [{"path": "datos.items[1].nombre", "expected": "Luis", "actual": "Otro"}]


def test_a_missing_leaf_and_a_different_status_make_the_endpoint_not_functional():
    actual = {"ok": True, "mensaje": "OK"}
    result = fc.compare_response(_expected(), 500, actual)
    assert result["ok"] is False and result["actual_status"] == 500
    assert {d["path"] for d in result["diff"]} >= {"datos.total", "datos.items[0].nombre"}
    assert all(d["actual"] == fc.ABSENT_TEXT for d in result["diff"])


def test_a_boolean_never_equals_a_number_and_a_non_json_body_is_a_difference():
    assert fc.compare_response({"status": 200, "body_subset": {"ok": True}}, 200, {"ok": 1})["ok"] is False
    assert fc.compare_response({"status": 200, "body_subset": {"n": 1}}, 200, {"n": True})["ok"] is False
    assert fc.compare_response({"status": 200, "body_subset": {"n": 1}}, 200, {"n": 1.0})["ok"] is True
    assert fc.compare_response({"status": 200, "body_subset": {"ok": True}}, 200, "<html>")["ok"] is False


def test_hashes_do_not_depend_on_line_endings(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "a.py").write_bytes(b"x = 1\ny = 2\n")
    lf = fc.monolith_sha256(tmp_path)
    (tmp_path / "app" / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    assert fc.monolith_sha256(tmp_path) == lf
    (tmp_path / "app" / "a.py").write_bytes(b"x = 1\ny = 3\n")
    assert fc.monolith_sha256(tmp_path) != lf