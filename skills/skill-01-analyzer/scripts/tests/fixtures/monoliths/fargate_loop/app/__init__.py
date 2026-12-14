"""Fixture de prueba (R2.2): monolito Flask mínimo con un endpoint que recorre una consulta completa.

NO se ejecuta nunca: es texto que el análisis estático del Analizador lee sin importarlo.
Regla esperada: el endpoint `informes.exportar_ordenes` recorre `Orden.query.all()` sin paginar,
de modo que el Analizador lo asigna a Fargate (`unbounded-loop`).
"""
from flask import Flask


def create_app():
    app = Flask(__name__)

    from app.blueprints.informes.routes import informes_bp

    app.register_blueprint(informes_bp, url_prefix="/api/informes")
    return app
