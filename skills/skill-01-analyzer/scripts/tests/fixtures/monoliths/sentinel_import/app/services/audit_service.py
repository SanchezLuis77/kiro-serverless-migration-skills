"""Fixture de prueba (R4.2): NO se ejecuta nunca; escribiría el centinela al importarse.

El análisis recorre los módulos `*_service.py`: también este debe leerse sin importarlo.
"""
import os

_SENTINEL = os.environ.get("S01_SENTINEL_PATH")
if _SENTINEL:
    with open(_SENTINEL, "a", encoding="utf-8") as _handle:
        _handle.write("app.services.audit_service\n")


def registrar(evento):
    return {"evento": evento}
