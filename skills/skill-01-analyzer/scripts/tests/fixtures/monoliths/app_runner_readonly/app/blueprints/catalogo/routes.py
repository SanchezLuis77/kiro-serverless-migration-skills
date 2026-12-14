"""Fixture de prueba (R2.3): NO se ejecuta nunca.

Los tres endpoints son GET públicos que solo leen: no hay JWT, escrituras en la base de datos ni
bucles sobre consultas completas.
"""
from flask import Blueprint, jsonify, request

from app.models import Producto

catalogo_bp = Blueprint("catalogo", __name__)


@catalogo_bp.route("/", methods=["GET"])
def listar_productos():
    productos = Producto.query.filter_by(activo=True).order_by(Producto.nombre).limit(100).all()
    return jsonify([producto.to_dict() for producto in productos]), 200


@catalogo_bp.route("/<int:producto_id>", methods=["GET"])
def obtener_producto(producto_id):
    return jsonify(Producto.query.get_or_404(producto_id).to_dict()), 200


@catalogo_bp.route("/buscar", methods=["GET"])
def buscar_productos():
    texto = request.args.get("q", "")
    productos = Producto.query.filter(Producto.nombre.ilike(f"%{texto}%")).limit(20).all()
    return jsonify([producto.to_dict() for producto in productos]), 200
