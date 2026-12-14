"""Fixture de prueba (R2.3): monolito Flask mínimo cuyo único módulo expone solo GET públicos.

NO se ejecuta nunca: es texto que el análisis estático del Analizador lee sin importarlo.
Regla esperada: todos los endpoints del módulo `catalogo` son GET sin autenticación y sin efectos
secundarios, de modo que el Analizador los asigna a App Runner (`readonly-public-module`).
"""
from flask import Flask


def create_app():
    app = Flask(__name__)

    from app.blueprints.catalogo.routes import catalogo_bp

    app.register_blueprint(catalogo_bp, url_prefix="/api/catalogo")
    return app
