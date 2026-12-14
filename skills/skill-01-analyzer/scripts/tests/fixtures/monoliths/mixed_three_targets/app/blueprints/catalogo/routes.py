"""Fixture de prueba (R2.5): NO se ejecuta nunca.

Módulo de GET públicos que solo leen: destino App Runner.
"""
from flask import Blueprint, jsonify

from app.models import Producto

catalogo_bp = Blueprint("catalogo", __name__)


@catalogo_bp.route("/", methods=["GET"])
def listar_productos():
    productos = Producto.query.filter_by(activo=True).order_by(Producto.nombre).limit(100).all()
    return jsonify([producto.to_dict() for producto in productos]), 200


@catalogo_bp.route("/<int:producto_id>", methods=["GET"])
def obtener_producto(producto_id):
    return jsonify(Producto.query.get_or_404(producto_id).to_dict()), 200
