"""
Lógica de verify_deployment.py, probada SIN AWS.

Se simulan dos APIs: uno con el authorizer conectado (el despliegue corregido) y otro como el de
noviembre (AuthorizationType NONE en todo). La verificación debe aprobar el primero y suspender el
segundo: si no distinguiera, no serviría para demostrar nada.

Los códigos HTTP de un API Gateway real (401 sin token, 403 con Deny) siguen la documentación de AWS y
solo se pueden confirmar desplegando; aquí se prueba que la herramienta decide bien dado ese comportamiento.
"""
import hashlib
import hmac
import json
import base64
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import verify_deployment as vd  # noqa: E402

SECRET = "s" * 40


def _decode_payload(token):
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def _signature_ok(token, secret):
    head, payload, sig = token.split(".")
    expected = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(sig, expected)


def api_with_authorizer(revoked=()):
    """Simula API Gateway + authorizer del Skill 03 para una ruta protegida y una pública."""
    def call(method, path, token):
        if path.startswith(vd.PUBLIC[1]):
            return 200                       # ruta pública: sin authorizer
        if not token:
            return 401                       # API Gateway: falta la identidad
        try:
            valid = _signature_ok(token, SECRET)
            claims = _decode_payload(token)
        except Exception:
            return 403
        if not valid or claims["exp"] < __import__("time").time() or claims["jti"] in revoked:
            return 403                       # authorizer: Deny
        return 500                           # Allow -> el handler falla sin base de datos
    return call


def api_like_november(method, path, token):
    """AuthorizationType NONE en todo: cualquier petición llega al handler."""
    return 500


def test_token_is_a_real_hs256_jwt_with_the_monolith_claims():
    token = vd.make_token(SECRET, sub="9", jti="abc", role="tecnico")
    claims = _decode_payload(token)
    assert _signature_ok(token, SECRET)
    assert {"sub", "jti", "rol", "email", "exp"} <= set(claims) and claims["sub"] == "9"


def test_tampering_breaks_the_signature_and_a_wrong_secret_does_too():
    assert not _signature_ok(vd.make_token(SECRET, tamper=True), SECRET)
    assert not _signature_ok(vd.make_token("x" * 40), SECRET)


def test_an_expired_token_has_exp_in_the_past():
    assert _decode_payload(vd.make_token(SECRET, expires_in=-60))["exp"] < __import__("time").time()


def test_the_corrected_deployment_passes_every_check():
    checks = vd.evaluate(SECRET, api_with_authorizer())
    assert all(c.passed for c in checks), [(c.name, c.detail) for c in checks if not c.passed]
    assert len(checks) == 6


def test_the_november_deployment_would_fail_the_verification():
    """Control negativo: sin authorizer conectado la verificación debe suspender."""
    checks = vd.evaluate(SECRET, api_like_november)
    failed = {c.name for c in checks if not c.passed}
    assert {"sin token a una ruta protegida", "token con firma manipulada",
            "token firmado con otro secreto", "token vencido"} <= failed


def test_revoked_token_check_is_included_only_when_a_token_is_given():
    assert len(vd.evaluate(SECRET, api_with_authorizer())) == 6
    revoked = vd.make_token(SECRET, jti="revocado")
    checks = vd.evaluate(SECRET, api_with_authorizer(revoked=("revocado",)), revoked_token=revoked)
    assert len(checks) == 7 and checks[-1].passed


def test_a_revoked_token_that_is_still_accepted_fails_the_check():
    revoked = vd.make_token(SECRET, jti="revocado")
    checks = vd.evaluate(SECRET, api_with_authorizer(revoked=()), revoked_token=revoked)
    assert not checks[-1].passed


def test_cli_refuses_to_run_without_a_secret(monkeypatch, capsys):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["verify_deployment.py", "--api-url", "https://x.example/prod"])
    assert vd.main() == 2


# ---------------------------------------------------------------------------
# Interoperabilidad: los tokens de verify_deployment frente al authorizer REAL empaquetado
# ---------------------------------------------------------------------------

def test_verify_tokens_are_judged_correctly_by_the_packaged_authorizer(tmp_path):
    """
    Cierra el círculo: verify_deployment.py firma JWT a mano; el authorizer del zip usa PyJWT.
    Si no coincidieran, la verificación contra AWS daría falsos fallos o falsos aciertos.
    """
    import subprocess
    import zipfile
    import package_lambdas as pk

    zips = pk.build_all(tmp_path / "zips")
    target = tmp_path / "unzipped"
    with zipfile.ZipFile(zips["authorizer"]) as archive:
        archive.extractall(target)

    secret = SECRET
    tokens = {
        "valid": vd.make_token(secret),
        "tampered": vd.make_token(secret, tamper=True),
        "other_secret": vd.make_token("otro-secreto-completamente-distinto-0123456789"),
        "expired": vd.make_token(secret, expires_in=-60),
    }
    code = f"""
import json, sys, types
class _T:
    def get_item(self, Key): return {{}}
class _R:
    def Table(self, n): return _T()
sys.modules['boto3'] = types.SimpleNamespace(resource=lambda *a, **k: _R(), client=lambda *a, **k: None)
sys.path.insert(0, r'{target}')
import lambda_function as lf
arn = 'arn:aws:execute-api:us-east-1:123456789012:api/prod/GET/api/clientes/'
tokens = json.loads({json.dumps(json.dumps(tokens))})
print(json.dumps({{k: lf.lambda_handler({{'authorizationToken': 'Bearer ' + v, 'methodArn': arn}}, None)
                  ['policyDocument']['Statement'][0]['Effect'] for k, v in tokens.items()}}))
"""
    import os
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH",)}
    env.update({"JWT_SECRET_KEY": secret, "BLACKLIST_TABLE_NAME": "t", "AWS_DEFAULT_REGION": "us-east-1"})
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=str(target))
    assert proc.returncode == 0, proc.stderr[-800:]
    assert json.loads(proc.stdout.strip().splitlines()[-1]) == {
        "valid": "Allow", "tampered": "Deny", "other_secret": "Deny", "expired": "Deny"}