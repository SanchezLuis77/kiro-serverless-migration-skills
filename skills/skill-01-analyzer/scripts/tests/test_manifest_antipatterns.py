"""
test_manifest_antipatterns.py — Regresión: los anti-patrones de nivel función
deben llegar al manifiesto.

Defecto corregido: AntiPatternRegistry.analyze_module indexa los hallazgos por el
nombre de la función Python (func_name), pero ManifestBuilder los buscaba por
endpoint_id ("<modulo>.<func_name>"). Las claves nunca coincidían, así que el
manifiesto descartaba AP-local-filesystem, AP-strftime-sqlite, AP-session-flask y
AP-order-num-ts, y los Skills 02 a 05 no los veían.

Uso:
    pytest test_manifest_antipatterns.py -v
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ANALYZER = Path(__file__).resolve().parent.parent / "analyze_monolith.py"
MONOLITH = Path(__file__).resolve().parents[4] / "monolith"


@pytest.fixture(scope="module")
def manifest(tmp_path_factory):
    out = tmp_path_factory.mktemp("manifest") / "manifest.json"
    proc = subprocess.run(
        [sys.executable, str(ANALYZER), "--path", str(MONOLITH), "--output", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(out.read_text(encoding="utf-8"))


def _codes(manifest, endpoint_id):
    for module in manifest["modules"]:
        for ep in module["endpoints"]:
            if ep["id"] == endpoint_id:
                return [a["code"] for a in ep["anti_patterns"]]
    raise AssertionError(f"endpoint {endpoint_id} no está en el manifiesto")


@pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")
class TestFunctionLevelFindingsReachManifest:
    def test_local_filesystem_on_upload_endpoint(self, manifest):
        assert "AP-local-filesystem" in _codes(manifest, "transacciones.subir_adjunto")

    def test_strftime_on_ingresos_report(self, manifest):
        assert "AP-strftime-sqlite" in _codes(manifest, "reportes.reporte_ingresos")

    def test_session_pattern_on_login(self, manifest):
        assert "AP-session-flask" in _codes(manifest, "auth.login")

    def test_summary_counts_function_level_patterns(self, manifest):
        summary = manifest["summary"]["anti_pattern_summary"]
        for code in ("AP-local-filesystem", "AP-strftime-sqlite", "AP-session-flask"):
            assert summary.get(code, 0) >= 1, f"{code} ausente del resumen"

    def test_upload_endpoint_is_flagged_as_needing_transformation(self, manifest):
        assert manifest["summary"]["requires_transformation"] >= 1


@pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")
class TestServiceSingletons:
    """Los singletons de app/services/ deben quedar estructurados en el manifiesto."""

    def test_both_service_singletons_are_in_services_section(self, manifest):
        by_name = {s["name"]: s for s in manifest["services"]}
        for name in ("cache_service", "notificacion_service"):
            assert name in by_name, f"{name} falta en manifest['services']"
            codes = [a["code"] for a in by_name[name]["anti_patterns"]]
            assert codes == ["AP-in-memory-singleton"]

    def test_services_record_their_source_file(self, manifest):
        files = {s["name"]: s["file"] for s in manifest["services"]}
        assert files["cache_service"].endswith("services/cache_service.py")

    def test_singletons_count_in_summary(self, manifest):
        assert manifest["summary"]["anti_pattern_summary"]["AP-in-memory-singleton"] == 2

    def test_singletons_are_not_reported_as_warnings(self, manifest):
        joined = " ".join(manifest["metadata"].get("warnings", []))
        assert "AP-in-memory-singleton" not in joined

    def test_generated_serverless_code_is_not_scanned_as_a_service(self, manifest):
        assert all("serverless_taller" not in s["file"] for s in manifest["services"])

    def test_endpoint_invariants_are_unaffected(self, manifest):
        summary = manifest["summary"]
        assert summary["total_endpoints"] == 29
        assert (
            summary["lambda_candidates"] + summary["fargate_candidates"]
            + summary["app_runner_candidates"] + summary["requires_transformation"]
        ) == 29


@pytest.mark.skipif(not MONOLITH.exists(), reason="monolito de referencia ausente")
class TestNoDoubleCounting:
    def test_no_endpoint_lists_the_same_pattern_twice(self, manifest):
        for module in manifest["modules"]:
            for ep in module["endpoints"]:
                codes = [a["code"] for a in ep["anti_patterns"]]
                assert len(codes) == len(set(codes)), (ep["id"], codes)

    def test_summary_matches_sum_of_endpoint_findings(self, manifest):
        expected = {}
        for module in manifest["modules"]:
            for ep in module["endpoints"]:
                for a in ep["anti_patterns"]:
                    expected[a["code"]] = expected.get(a["code"], 0) + 1
        got = {
            k: v for k, v in manifest["summary"]["anti_pattern_summary"].items()
            if k in expected
        }
        assert got == expected
