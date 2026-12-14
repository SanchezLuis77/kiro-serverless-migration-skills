"""Fixture de prueba (R2.2): NO se ejecuta nunca.

`exportar_ordenes` recorre TODAS las órdenes en una sola invocación (`for ... in <consulta>.all()`),
y `resumen_paginado` consulta con paginación: solo el primero es un bucle sin paginar.
"""
from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required

from app.models import Orden

informes_bp = Blueprint("informes", __name__)


@informes_bp.route("/exportar", methods=["POST"])
@jwt_required()
def exportar_ordenes():
    total = 0
    for orden in Orden.query.all():
        total += orden.total
    return jsonify({"total": float(total)}), 200


@informes_bp.route("/resumen", methods=["GET"])
@jwt_required()
def resumen_paginado():
    pagina = Orden.query.paginate(page=1, per_page=50)
    return jsonify({"items": [orden.to_dict() for orden in pagina.items]}), 200
