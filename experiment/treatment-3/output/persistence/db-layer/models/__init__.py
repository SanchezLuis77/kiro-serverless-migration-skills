"""Modelos adaptados del monolito (SQLAlchemy puro).

Importar este paquete registra todos los modelos en `Base.metadata`.
"""
from .base import Base
from .cliente import Cliente
from .orden_trabajo import DetalleOrden, OrdenTrabajo
from .servicio import Servicio
from .usuario import Usuario

__all__ = [
    "Base",
    "Cliente",
    "DetalleOrden",
    "OrdenTrabajo",
    "Servicio",
    "Usuario",
]
