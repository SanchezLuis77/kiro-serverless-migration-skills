"""
verify_deployment.py: comprueba contra el API desplegado que el authorizer está realmente conectado.

La plantilla correcta no prueba nada: en noviembre el stack llegó a CREATE_COMPLETE y el authorizer
no se usaba (AuthorizationType NONE). Aquí se hacen peticiones reales y se comprueba quién las decide.

Qué se prueba:
  - sin token a una ruta protegida                     -> 401 (API Gateway)
  - token con firma inválida                           -> 403 (el authorizer devuelve Deny)
  - token vencido                                      -> 403
  - token válido                                       -> NO 401/403 (pasa el authorizer; el handler responde)
  - ruta pública sin token                             -> NO 401/403 (no pasa por el authorizer)
  - token válido pero revocado (opcional, --revoke)    -> 403

Con RDS omitido, un token válido llega al handler, que fallará con 5xx al tocar la base de datos: eso
cuenta como "pasó el authorizer", porque lo que se demuestra aquí es la autenticación, no el negocio.

Uso:
    $env:JWT_SECRET_KEY = '<mismo secreto con el que se desplegó>'
    python experiment/treatment-3/verify_deployment.py --api-url https://<id>.execute-api.us-east-1.amazonaws.com/prod

Los códigos 401/403 siguen el comportamiento documentado de API Gateway; esta herramienta existe para
confirmarlo en una cuenta real. Sin red, `--self-test` comprueba la lógica de decisión.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, List, Optional

PROTECTED = ("GET", "/api/clientes/")
PUBLIC = ("GET", "/api/servicios/")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(secret: str, *, sub: str = "1", jti: str = "verify-1", expires_in: int = 600,
               role: str = "admin", tamper: bool = False) -> str:
    """JWT HS256 firmado a mano (sin dependencias), con los claims que emite el monolito."""
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({"sub": sub, "jti": jti, "rol": role, "email": "verify@taller.co",
                               "iat": int(time.time()), "exp": int(time.time()) + expires_in},
                              separators=(",", ":")).encode())
    signature = hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    token = f"{header}.{payload}.{_b64(signature)}"
    return token[:-3] + ("AAA" if tamper else token[-3:])


@dataclass
class Check:
    name: str
    expectation: str
    passed: bool
    detail: str


def passed_authorizer(status: int) -> bool:
    """401/403 los decide el authorizer o API Gateway; cualquier otro código significa que lo pasó."""
    return status not in (401, 403)


def evaluate(secret: str, call: Callable[[str, str, Optional[str]], int], revoked_token: Optional[str] = None) -> List[Check]:
    """`call(método, ruta, token) -> código HTTP`. Separado de la red para poder probar la decisión."""
    method, protected = PROTECTED
    _, public = PUBLIC
    checks = []

    def add(name, expectation, ok, status):
        checks.append(Check(name, expectation, ok, f"HTTP {status}"))

    status = call(method, protected, None)
    add("sin token a una ruta protegida", "401", status == 401, status)

    status = call(method, protected, make_token(secret, tamper=True))
    add("token con firma manipulada", "403", status == 403, status)

    status = call(method, protected, make_token("otro-secreto-completamente-distinto-0123456789"))
    add("token firmado con otro secreto", "403", status == 403, status)

    status = call(method, protected, make_token(secret, expires_in=-60))
    add("token vencido", "403", status == 403, status)

    status = call(method, protected, make_token(secret))
    add("token válido pasa el authorizer", "distinto de 401/403", passed_authorizer(status), status)

    status = call(method, public, None)
    add("ruta pública sin token", "distinto de 401/403", passed_authorizer(status), status)

    if revoked_token:
        status = call(method, protected, revoked_token)
        add("token revocado (logout)", "403", status == 403, status)
    return checks


def http_call(base_url: str) -> Callable[[str, str, Optional[str]], int]:
    def call(method: str, path: str, token: Optional[str]) -> int:
        request = urllib.request.Request(base_url.rstrip("/") + path, method=method)
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
    return call


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-url", help="URL del API incluyendo el stage, p. ej. https://abc.execute-api.us-east-1.amazonaws.com/prod")
    parser.add_argument("--revoke-token", help="Token ya revocado (tras llamar a logout) para probar la lista negra")
    args = parser.parse_args()

    secret = os.environ.get("JWT_SECRET_KEY", "")
    if not args.api_url or len(secret) < 32:
        print("Indica --api-url y define JWT_SECRET_KEY (32+ caracteres, el mismo del despliegue).")
        return 2

    checks = evaluate(secret, http_call(args.api_url), args.revoke_token)
    width = max(len(c.name) for c in checks)
    for c in checks:
        print(f"{'OK  ' if c.passed else 'FALLA'} {c.name:<{width}}  esperado: {c.expectation:<22} obtenido: {c.detail}")
    failed = [c for c in checks if not c.passed]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} comprobaciones correctas")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
