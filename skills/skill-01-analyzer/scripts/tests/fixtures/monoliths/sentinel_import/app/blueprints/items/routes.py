"""Fixture de prueba (R4.2): NO se ejecuta nunca; escribiría el centinela al importarse."""
import os

_SENTINEL = os.environ.get("S01_SENTINEL_PATH")
if _SENTINEL:
    with open(_SENTINEL, "a", encoding="utf-8") as _handle:
        _handle.write("app.blueprints.items.routes\n")

from flask import Blueprint, jsonify, request

items_bp = Blueprint("items", __name__)


@items_bp.route("/", methods=["GET"])
def listar_items():
    return jsonify([]), 200


@items_bp.route("/", methods=["POST"])
def crear_item():
    datos = request.get_json() or {}
    return jsonify(datos), 201
