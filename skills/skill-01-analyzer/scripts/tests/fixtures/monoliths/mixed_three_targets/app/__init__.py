"""Fixture de prueba (R2.5): monolito Flask mínimo con endpoints de los tres destinos de cómputo.

NO se ejecuta nunca: es texto que el análisis estático del Analizador lee sin importarlo.

  catalogo   solo GET públicos de lectura            -> app_runner (readonly-public-module)
  informes   un bucle sobre `Orden.query.all()`      -> fargate (unbounded-loop) y un POST normal -> lambda
  ordenes    un GET autenticado y una carga de       -> lambda, el segundo con
             archivos al disco local                    requires_architectural_transformation
"""
from flask import Flask


def create_app():
    app = Flask(__name__)

    from app.blueprints.catalogo.routes import catalogo_bp
    from app.blueprints.informes.routes import informes_bp
    from app.blueprints.ordenes.routes import ordenes_bp

    app.register_blueprint(catalogo_bp, url_prefix="/api/catalogo")
    app.register_blueprint(informes_bp, url_prefix="/api/informes")
    app.register_blueprint(ordenes_bp, url_prefix="/api/ordenes")
    return app
