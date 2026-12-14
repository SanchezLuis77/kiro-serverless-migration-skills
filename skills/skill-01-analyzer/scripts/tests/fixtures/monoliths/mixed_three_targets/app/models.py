"""Fixture de prueba (R2.5): modelos SQLAlchemy mínimos. NO se ejecuta nunca."""
from app.extensions import db


class Producto(db.Model):
    __tablename__ = "productos"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    activo = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {"id": self.id, "nombre": self.nombre, "activo": self.activo}


class Orden(db.Model):
    __tablename__ = "ordenes"

    id = db.Column(db.Integer, primary_key=True)
    total = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    estado = db.Column(db.String(20), nullable=False, default="abierta")

    def to_dict(self):
        return {"id": self.id, "total": float(self.total), "estado": self.estado}
