"""Fixture de prueba (R4.2): NO se ejecuta nunca; escribiría el centinela al importarse."""
import os

_SENTINEL = os.environ.get("S01_SENTINEL_PATH")
if _SENTINEL:
    with open(_SENTINEL, "a", encoding="utf-8") as _handle:
        _handle.write("app.blueprints.items\n")
