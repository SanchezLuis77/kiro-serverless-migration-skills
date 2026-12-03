"""
CLI y guía de despliegue del Skill 03: códigos de salida, manejo del JWT secret y coherencia
entre lo que la guía manda ejecutar y lo que el generador produce.
"""
import json
import re

import pytest

from s03_support import SENTINEL_SECRET, run_generator


def _all_text(directory):
    return {
        str(p.relative_to(directory)): p.read_text(encoding="utf-8", errors="replace")
        for p in directory.rglob("*") if p.is_file()
    }


# ---------------------------------------------------------------------------
# Códigos de salida
# ---------------------------------------------------------------------------

def test_missing_manifest_exits_with_1(tmp_path):
    proc = run_generator(tmp_path / "no-existe.json", tmp_path / "out")
    assert proc.returncode == 1


def test_manifest_without_required_keys_exits_with_2(tmp_path):
    broken = tmp_path / "manifest.json"
    broken.write_text(json.dumps({"metadata": {}}), encoding="utf-8")
    proc = run_generator(broken, tmp_path / "out")
    assert proc.returncode == 2


def test_invalid_json_exits_with_2(tmp_path):
    broken = tmp_path / "manifest.json"
    broken.write_text("{ no es json", encoding="utf-8")
    assert run_generator(broken, tmp_path / "out").returncode == 2


def test_success_writes_the_documented_files(generated):
    produced = {str(p.relative_to(generated)).replace("\\", "/") for p in generated.rglob("*") if p.is_file()}
    assert produced == {
        "DEPLOYMENT_GUIDE.md", "routing-rules.json", "template-api-gateway.yaml",
        "template-authorizer.yaml", "authorizer/lambda_function.py", "authorizer/requirements.txt",
    }


# ---------------------------------------------------------------------------
# JWT secret
# ---------------------------------------------------------------------------

def test_supplied_secret_is_never_written_to_any_output_or_printed(tmp_path, manifest_path):
    out = tmp_path / "with-secret"
    proc = run_generator(manifest_path, out, "--jwt-secret", SENTINEL_SECRET)
    assert proc.returncode == 0
    assert SENTINEL_SECRET not in proc.stdout + proc.stderr
    leaks = [name for name, text in _all_text(out).items() if SENTINEL_SECRET in text]
    assert leaks == []


def test_no_random_secret_is_generated_or_announced(tmp_path, manifest_path):
    """Un secreto aleatorio nunca coincidiría con el del monolito, y el authorizer rechazaría todos sus tokens."""
    out = tmp_path / "no-secret"
    proc = run_generator(manifest_path, out)
    assert proc.returncode == 0
    combined = proc.stdout + proc.stderr
    assert "secret generado" not in combined.lower()
    assert not re.search(r"JWT_SECRET_KEY:\s*\S{8,}", combined)


def test_guide_takes_the_secret_from_the_environment_and_ssm(generated):
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    assert '--value "$JWT_SECRET_KEY"' in guide
    assert "aws ssm get-parameter" in guide and "--with-decryption" in guide
    assert "JWTSecretKey=$(" in guide


# ---------------------------------------------------------------------------
# Contenido de la guía
# ---------------------------------------------------------------------------

def test_guide_documents_the_blacklist_contract_the_application_must_follow(generated):
    """La aplicación migrada debe escribir en la tabla con exactamente estos nombres de atributo."""
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    assert "token_jti" in guide and "expires_at" in guide


def test_every_template_the_guide_deploys_exists(generated):
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    referenced = re.findall(r"--template-file\s+(\S+)", guide)
    assert referenced, "la guía no despliega nada"
    assert [t for t in referenced if not (generated / t).exists()] == []


def test_authorizer_stack_is_deployed_before_the_api_stack(generated):
    """El API importa el ARN del authorizer: el orden de despliegue importa."""
    guide = (generated / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")
    assert guide.index("template-authorizer.yaml") < guide.index("template-api-gateway.yaml")


def test_guide_reflects_the_chosen_stage(tmp_path, manifest_path):
    out = tmp_path / "staged"
    assert run_generator(manifest_path, out, "--api-stage", "qa").returncode == 0
    assert "ApiStageName=qa" in (out / "DEPLOYMENT_GUIDE.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Determinismo
# ---------------------------------------------------------------------------

def test_same_inputs_produce_the_same_files(tmp_path, manifest_path):
    first, second = tmp_path / "a", tmp_path / "b"
    assert run_generator(manifest_path, first).returncode == 0
    assert run_generator(manifest_path, second).returncode == 0

    def normalized(directory):
        return {
            name: re.sub(r"\*\*Generado:\*\*.*", "**Generado:** <ts>", text)
            for name, text in _all_text(directory).items()
        }

    assert normalized(first) == normalized(second)
