"""Fixture de prueba (R2.3): modelo SQLAlchemy mínimo. NO se ejecuta nunca."""
from app.extensions import db


class Producto(db.Model):
    __tablename__ = "productos"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    activo = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self):
        return {"id": self.id, "nombre": self.nombre, "activo": self.activo}
