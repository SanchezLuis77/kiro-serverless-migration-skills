"""
Detección de endpoints de upload, CLI y guías del Skill 04.
"""
import json
import re

import pytest

import generate_uploads as gu
from s04_support import run_generator


def manifest_with(*endpoints, module="mod"):
    return {"modules": [{"name": module, "endpoints": list(endpoints)}]}


def endpoint(id_, method, path, antipatterns=()):
    return {"id": id_, "method": method, "path": path,
            "anti_patterns": [{"code": c} for c in antipatterns]}


def detect(manifest, tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    loader = gu.ManifestLoader(path)
    return loader.extract_upload_endpoints(loader.load())


# ---------------------------------------------------------------------------
# Detección
# ---------------------------------------------------------------------------

def test_endpoint_with_the_filesystem_antipattern_is_detected(tmp_path):
    found = detect(manifest_with(endpoint("m.f", "POST", "/api/x/guardar", ["AP-local-filesystem"])), tmp_path)
    assert [(e["endpoint_id"], e["has_antipattern"]) for e in found] == [("m.f", True)]


@pytest.mark.parametrize("path", ["/api/x/adjunto", "/api/x/UPLOAD", "/api/x/archivo", "/api/x/file", "/api/x/attach"])
def test_post_with_an_upload_hint_in_the_path_is_detected(tmp_path, path):
    found = detect(manifest_with(endpoint("m.f", "POST", path)), tmp_path)
    assert [(e["endpoint_id"], e["has_antipattern"]) for e in found] == [("m.f", False)]


@pytest.mark.parametrize("method", ["GET", "DELETE", "PUT"])
def test_non_post_methods_are_only_detected_through_the_antipattern(tmp_path, method):
    assert detect(manifest_with(endpoint("m.f", method, "/api/x/adjunto")), tmp_path) == []


def test_unrelated_endpoints_are_not_detected(tmp_path):
    manifest = manifest_with(
        endpoint("m.a", "GET", "/api/x"), endpoint("m.b", "POST", "/api/x/clientes"),
        endpoint("m.c", "POST", "/api/x", ["AP-token-blacklist"]),
    )
    assert detect(manifest, tmp_path) == []


def test_reference_monolith_has_exactly_one_upload_endpoint_found_by_the_antipattern(manifest_path, tmp_path):
    """
    Enlaza con la corrección del Skill 01: el manifiesto ahora conserva AP-local-filesystem, así que
    el endpoint se detecta por el anti-patrón y no solo por la heurística del nombre de la ruta.
    """
    loader = gu.ManifestLoader(manifest_path)
    found = loader.extract_upload_endpoints(loader.load())
    assert [(e["endpoint_id"], e["has_antipattern"]) for e in found] == [("transacciones.subir_adjunto", True)]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def test_missing_manifest_exits_with_1(tmp_path):
    assert run_generator(tmp_path / "no.json", tmp_path / "out").returncode == 1


def test_manifest_without_modules_exits_with_1(tmp_path):
    broken = tmp_path / "m.json"
    broken.write_text(json.dumps({"metadata": {}}), encoding="utf-8")
    assert run_generator(broken, tmp_path / "out").returncode == 1


def test_no_upload_endpoints_exits_with_2_and_writes_nothing(tmp_path):
    clean = tmp_path / "m.json"
    clean.write_text(json.dumps(manifest_with(endpoint("m.a", "GET", "/api/x"))), encoding="utf-8")
    out = tmp_path / "out"
    assert run_generator(clean, out).returncode == 2
    assert not out.exists()


def test_success_writes_the_documented_files(generated):
    produced = {str(p.relative_to(generated)).replace("\\", "/") for p in generated.rglob("*") if p.is_file()}
    assert produced == {
        "template-s3.yaml", "template-presigned-lambda.yaml", "MIGRATION_GUIDE.md", "DEPLOYMENT_GUIDE.md",
        "presigned-function/lambda_function.py", "presigned-function/requirements.txt",
    }


def test_same_inputs_produce_the_same_files(tmp_path, manifest_path):
    a, b = tmp_path / "a", tmp_path / "b"
    assert run_generator(manifest_path, a).returncode == 0
    assert run_generator(manifest_path, b).returncode == 0

    def snapshot(directory):
        return {str(p.relative_to(directory)): p.read_text(encoding="utf-8")
                for p in directory.rglob("*") if p.is_file()}

    assert snapshot(a) == snapshot(b)


def test_lambda_requirements_only_list_what_the_runtime_does_not_provide(generated):
    """boto3 ya viene en el runtime de Lambda; el handler no usa nada más fuera de la biblioteca estándar."""
    text = (generated / "presigned-function" / "requirements.txt").read_text(encoding="utf-8")
    assert [line.split(">")[0].split("=")[0] for line in text.split() if line] == ["boto3"]


# ---------------------------------------------------------------------------
# Guías: deben describir lo que el handler realmente hace
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def migration_guide(generated):
    return (generated / "MIGRATION_GUIDE.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def deployment_guide(generated):
    return (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")


def test_migration_guide_describes_a_post_upload_to_s3(migration_guide):
    after = migration_guide.split("## Flujo DESPUÉS")[1].split("## Implementación")[0]
    assert "new FormData()" in after
    assert "Object.entries(fields)" in after or "fields" in after
    assert "method: 'POST'" in after
    assert "method: 'PUT'" not in after


def test_migration_guide_sends_the_file_as_the_last_form_field(migration_guide):
    """S3 ignora los campos que van después de 'file': el archivo debe agregarse al final."""
    after = migration_guide.split("## Flujo DESPUÉS")[1].split("## Implementación")[0]
    assert after.index("formData.append('file', file)") > after.index("formData.append(name, value)")


def test_no_guide_mentions_put_uploads_or_the_unsupported_parameter(migration_guide, deployment_guide):
    for text in (migration_guide, deployment_guide):
        assert "ContentLengthRange" not in text
        assert not re.search(r"curl -X PUT|xhr\.open\('PUT'|method: 'PUT'", text)


def test_deployment_guide_tests_the_upload_with_form_fields(deployment_guide):
    assert "curl -X POST" in deployment_guide or "curl -s -X POST" in deployment_guide
    assert "-F" in deployment_guide


def test_guides_use_the_real_presign_route_not_an_invented_one(migration_guide, deployment_guide):
    for text in (migration_guide, deployment_guide):
        assert "/adjunto/upload-url" not in text


def test_migration_guide_matches_the_configured_limits(tmp_path, manifest_path):
    out = tmp_path / "limits"
    proc = run_generator(manifest_path, out, "--max-file-size", "5", "--allowed-extensions", "pdf,png")
    assert proc.returncode == 0
    guide = (out / "MIGRATION_GUIDE.md").read_text(encoding="utf-8")
    assert "MAX_FILE_SIZE_MB = 5" in guide
    assert "['pdf', 'png']" in guide
    assert "'docx'" not in guide


def test_migration_guide_lists_the_detected_endpoints(migration_guide):
    assert "[POST] /api/transacciones/{orden_id}/adjunto" in migration_guide
