"""
monolith_jwt.py: tokens JWT emitidos con la biblioteca real Flask-JWT-Extended, configurada como
el Monolito_Referencia (R8.1; tarea 10.2). Los consume `generators.jwt_tokens()`.

No se importa el monolito ni se arranca su aplicación: una aplicación Flask mínima de prueba
reproduce la configuración que el monolito aplica a `JWTManager`. La copia sale de estos archivos:

  monolith/app/config.py                    líneas 19-20: `JWT_SECRET_KEY` y
                                            `JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)`
  monolith/app/extensions.py                línea 18: `jwt = JWTManager()`
  monolith/app/__init__.py                  línea 34: `jwt.init_app(app)`
  monolith/app/blueprints/auth/routes.py    líneas 83-87 (`login`):
                                            `create_access_token(identity=str(usuario.id),
                                            additional_claims={'rol': usuario.rol,
                                            'email': usuario.email})`

El monolito no fija `JWT_ALGORITHM` ni `JWT_IDENTITY_CLAIM`: rigen los valores por defecto de la
biblioteca (HS256 y `sub`). La clave del monolito sale del entorno (`JWT_SECRET_KEY`); aquí la
clave la da quien llama y el valor por defecto es una cadena de ejemplo, nunca un secreto real.

Flask y Flask-JWT-Extended (versiones fijadas en `requirements-dev.txt`) se importan al emitir el
primer token, no al importar este módulo; si faltan, la importación falla en voz alta (no se omite).

API
---
JWT_TOKEN_KINDS                       tipos de token que emite `issue_jwt`.
IssuedToken                           token emitido y los datos del token real del que parte.
issue_monolith_token(...)             un token tal como lo emite el login del monolito.
issue_jwt(kind, ...)                  un token de cada tipo (válido, vencido, firma alterada, ...).
decodes_with_monolith_mechanism(...)  si la propia biblioteca (`decode_token`) acepta el token.
split_token / tamper_signature / tamper_payload / make_alg_none / b64url_encode / b64url_decode
                                      manipulaciones a mano de un token real, con la biblioteca
                                      estándar solamente.

Tipos de token (`kind`):
  valid               token íntegro, vigente, HS256, firmado con la clave configurada.
  expired             emitido por la biblioteca con `expires_delta` negativo (ya vencido).
  tampered_signature  token real con un carácter de la firma cambiado (nunca el último: lleva bits
                      sin uso y cambiarlo podría no alterar la firma decodificada).
  tampered_payload    token real con `sub` y `rol` cambiados y la firma original.
  alg_none            token real al que se le cambia el encabezado a `alg: none` y se le quita la firma.
  wrong_key           emitido por la biblioteca con otra clave (firma inválida con la configurada).
  hs512               emitido por la biblioteca con `JWT_ALGORITHM = 'HS512'` y la clave configurada.
El `jti` lo asigna la biblioteca: un UUID aleatorio por token.
"""
import base64
import functools
import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional, Tuple

#: Clave de ejemplo (claramente falsa, de más de 32 caracteres). Cada Skill pasa la suya.
DEFAULT_JWT_SECRET = "monolith-reference-test-key-0123456789-not-a-real-secret"

#: `JWT_ACCESS_TOKEN_EXPIRES` del monolito (monolith/app/config.py, línea 20).
MONOLITH_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)

#: Roles que el monolito escribe en el claim `rol` (monolith/app/models/usuario.py, columna `rol`).
MONOLITH_ROLES = ("admin", "tecnico")

KIND_VALID = "valid"
KIND_EXPIRED = "expired"
KIND_TAMPERED_SIGNATURE = "tampered_signature"
KIND_TAMPERED_PAYLOAD = "tampered_payload"
KIND_ALG_NONE = "alg_none"
KIND_WRONG_KEY = "wrong_key"
KIND_HS512 = "hs512"
JWT_TOKEN_KINDS = (
    KIND_VALID, KIND_EXPIRED, KIND_TAMPERED_SIGNATURE, KIND_TAMPERED_PAYLOAD,
    KIND_ALG_NONE, KIND_WRONG_KEY, KIND_HS512,
)

_B64URL_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


# ---------------------------------------------------------------------------
# Emisión con la biblioteca real
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def _monolith_app(secret: str, algorithm: str):
    """Aplicación Flask mínima con `JWTManager` configurado como el monolito (una por clave y algoritmo)."""
    from flask import Flask
    from flask_jwt_extended import JWTManager

    app = Flask("monolith_jwt_issuer")
    app.config["JWT_SECRET_KEY"] = secret
    app.config["JWT_ACCESS_TOKEN_EXPIRES"] = MONOLITH_ACCESS_TOKEN_EXPIRES
    if algorithm != "HS256":
        # El monolito no define JWT_ALGORITHM (rige HS256). Solo el tipo `hs512` lo cambia.
        app.config["JWT_ALGORITHM"] = algorithm
    JWTManager(app)
    return app


def issue_monolith_token(user_id: int = 42, role: str = "admin", email: str = "ana@taller.co", *,
                         secret: str = DEFAULT_JWT_SECRET, algorithm: str = "HS256",
                         expires_delta: Optional[timedelta] = None) -> str:
    """
    Token tal como lo emite el login del monolito: `identity=str(id)` y los claims `rol` y `email`.
    Sin `expires_delta` vence en 24 horas, como en el monolito. Un `expires_delta` negativo da un
    token ya vencido (la biblioteca ignora un `timedelta` de cero: no escribe `exp`).
    """
    from flask_jwt_extended import create_access_token

    kwargs = {} if expires_delta is None else {"expires_delta": expires_delta}
    with _monolith_app(secret, algorithm).app_context():
        return create_access_token(
            identity=str(user_id), additional_claims={"rol": role, "email": email}, **kwargs)


def decodes_with_monolith_mechanism(token: str, secret: str = DEFAULT_JWT_SECRET) -> bool:
    """
    True si `flask_jwt_extended.decode_token`, con la configuración del monolito y `secret`, acepta
    el token (firma, algoritmo HS256 y vencimiento). No consulta ninguna lista de revocación.
    """
    from flask_jwt_extended import decode_token
    from flask_jwt_extended.exceptions import JWTExtendedException
    from jwt.exceptions import PyJWTError

    with _monolith_app(secret, "HS256").app_context():
        try:
            decode_token(token)
        except (PyJWTError, JWTExtendedException):
            return False
    return True


# ---------------------------------------------------------------------------
# Manipulaciones a mano (solo biblioteca estándar)
# ---------------------------------------------------------------------------

def b64url_encode(data: bytes) -> str:
    """Base64 URL-safe sin relleno, como JWT."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    """Inversa de `b64url_encode`."""
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def split_token(token: str) -> Tuple[str, str, str]:
    """(encabezado, carga útil, firma) de un token compacto, sin decodificar."""
    header, payload, signature = token.split(".")
    return header, payload, signature


def claims_of(token: str) -> dict:
    """Claims de un token compacto, sin verificar nada (para describir el token que se emitió)."""
    return json.loads(b64url_decode(split_token(token)[1]))


def tamper_signature(token: str, position: int = 0) -> str:
    """
    Cambia un carácter de la firma por otro distinto. El índice se calcula a partir de `position` y
    nunca es el del último carácter: ese lleva bits de relleno y cambiarlo podría dejar igual la
    firma decodificada. Se comprueba que los bytes de la firma cambian.
    """
    header, payload, signature = split_token(token)
    if len(signature) < 2:
        raise ValueError("el token no tiene firma que alterar")
    index = position % (len(signature) - 1)
    replacement = _B64URL_ALPHABET[(_B64URL_ALPHABET.index(signature[index]) + 1 + position % 63) % 64]
    forged = signature[:index] + replacement + signature[index + 1:]
    assert b64url_decode(forged) != b64url_decode(signature), "la firma alterada debe diferir en bytes"
    return ".".join((header, payload, forged))


def tamper_payload(token: str) -> str:
    """Cambia `sub` y `rol` (escalada de privilegios) y conserva la firma original."""
    header, payload, signature = split_token(token)
    claims = json.loads(b64url_decode(payload))
    claims["sub"] = f"{claims['sub']}9"
    claims["rol"] = "admin"
    forged = b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    assert forged != payload, "la carga útil alterada debe diferir"
    return ".".join((header, forged, signature))


def make_alg_none(token: str) -> str:
    """Conserva la carga útil, declara `alg: none` en el encabezado y deja la firma vacía."""
    _header, payload, _signature = split_token(token)
    header = b64url_encode(json.dumps({"alg": "none", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    return f"{header}.{payload}."


# ---------------------------------------------------------------------------
# Un token de cada tipo
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class IssuedToken:
    """
    `token` es la cadena compacta que se presenta al authorizer. El resto describe el token REAL
    emitido por la biblioteca del que parte (antes de manipularlo): `jti` y `expires_at` son los
    suyos. `secret` es la clave configurada en el authorizer, no necesariamente la que firmó
    (en `wrong_key` firmó otra).
    """
    token: str
    kind: str
    secret: str
    user_id: str
    role: str
    email: str
    jti: str
    expires_at: int


def issue_jwt(kind: str, *, user_id: int = 42, role: str = "admin", email: str = "ana@taller.co",
              secret: str = DEFAULT_JWT_SECRET, lifetime_seconds: Optional[int] = None,
              position: int = 0) -> IssuedToken:
    """
    Un token del tipo `kind` (ver la lista en el docstring del módulo).

    `lifetime_seconds`: segundos que le quedan al token (tipos no vencidos; sin valor, 24 horas como
    el monolito) o desde cuándo venció (`expired`; sin valor, 3600). `position` elige qué carácter de
    la firma se altera en `tampered_signature`.
    """
    if kind not in JWT_TOKEN_KINDS:
        raise ValueError(f"tipo de token desconocido: {kind!r}; esperado uno de {JWT_TOKEN_KINDS}")
    if lifetime_seconds is not None and lifetime_seconds < 1:
        raise ValueError("lifetime_seconds debe ser de al menos 1 segundo")

    expires_delta = None if lifetime_seconds is None else timedelta(seconds=lifetime_seconds)
    signing_secret, algorithm = secret, "HS256"
    if kind == KIND_EXPIRED:
        expires_delta = -timedelta(seconds=3600 if lifetime_seconds is None else lifetime_seconds)
    elif kind == KIND_WRONG_KEY:
        signing_secret = f"{secret}-another-key"
    elif kind == KIND_HS512:
        algorithm = "HS512"

    real = issue_monolith_token(user_id, role, email, secret=signing_secret, algorithm=algorithm,
                                expires_delta=expires_delta)
    if kind == KIND_TAMPERED_SIGNATURE:
        presented = tamper_signature(real, position)
    elif kind == KIND_TAMPERED_PAYLOAD:
        presented = tamper_payload(real)
    elif kind == KIND_ALG_NONE:
        presented = make_alg_none(real)
    else:
        presented = real

    claims = claims_of(real)
    return IssuedToken(
        token=presented, kind=kind, secret=secret, user_id=claims["sub"], role=claims["rol"],
        email=claims["email"], jti=claims["jti"], expires_at=claims["exp"])
