"""Fixture de prueba (R4.2): monolito cuyos módulos escriben un archivo centinela al importarse.

NO se ejecuta nunca. Es solo texto que el análisis estático debe leer sin importarlo.
Si algún módulo se importara o ejecutara, escribiría una línea en la ruta que fija la prueba
con la variable de entorno S01_SENTINEL_PATH (sin la variable, no hace nada).
"""
import os

_SENTINEL = os.environ.get("S01_SENTINEL_PATH")
if _SENTINEL:
    with open(_SENTINEL, "a", encoding="utf-8") as _handle:
        _handle.write("app\n")

from flask import Flask


def create_app():
    app = Flask(__name__)
    _register_blueprints(app)
    return app


def _register_blueprints(app):
    from .blueprints.items.routes import items_bp
    from .blueprints.reports.routes import reports_bp

    app.register_blueprint(items_bp, url_prefix="/api/items")
    app.register_blueprint(reports_bp, url_prefix="/api/reports")
