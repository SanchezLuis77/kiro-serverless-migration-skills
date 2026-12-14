"""Fixture de prueba (R2.5): NO se ejecuta nunca.

`exportar_ordenes` recorre todas las órdenes sin paginar (Fargate); `crear_informe` es un POST
autenticado sin nada especial (Lambda).
"""
from flask import Blueprint, jsonify, request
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


@informes_bp.route("/", methods=["POST"])
@jwt_required()
def crear_informe():
    datos = request.get_json() or {}
    return jsonify({"titulo": datos.get("titulo", "")}), 201
