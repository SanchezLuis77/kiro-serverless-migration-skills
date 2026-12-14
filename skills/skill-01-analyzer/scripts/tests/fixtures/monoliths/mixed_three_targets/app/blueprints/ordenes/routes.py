"""Fixture de prueba (R2.5): NO se ejecuta nunca.

`listar_ordenes` es un GET autenticado y acotado (Lambda). `subir_adjunto` guarda el archivo en el
disco local (AP-local-filesystem): sigue siendo Lambda, pero exige transformación arquitectónica.
"""
import os

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required
from werkzeug.utils import secure_filename

from app.models import Orden

ordenes_bp = Blueprint("ordenes", __name__)


@ordenes_bp.route("/", methods=["GET"])
@jwt_required()
def listar_ordenes():
    pagina = Orden.query.paginate(page=1, per_page=50)
    return jsonify({"items": [orden.to_dict() for orden in pagina.items]}), 200


@ordenes_bp.route("/<int:orden_id>/adjunto", methods=["POST"])
@jwt_required()
def subir_adjunto(orden_id):
    Orden.query.get_or_404(orden_id)
    archivo = request.files["archivo"]
    nombre = secure_filename(archivo.filename)
    archivo.save(os.path.join(current_app.config["UPLOAD_FOLDER"], nombre))
    return jsonify({"archivo": nombre}), 201
