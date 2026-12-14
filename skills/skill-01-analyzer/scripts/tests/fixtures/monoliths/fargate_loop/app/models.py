"""Fixture de prueba (R2.2): modelo SQLAlchemy mínimo. NO se ejecuta nunca."""
from app.extensions import db


class Orden(db.Model):
    __tablename__ = "ordenes"

    id = db.Column(db.Integer, primary_key=True)
    total = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    estado = db.Column(db.String(20), nullable=False, default="abierta")

    def to_dict(self):
        return {"id": self.id, "total": float(self.total), "estado": self.estado}
