# Copia adaptada de app/models/servicio.py por el Skill 02 (migrador de persistencia).
# SQLAlchemy puro, sin Flask. Revisa `adaptation_warnings` en sql-portability-report.json.
"""
Modelo de Servicio: tipos de reparaciones y servicios que ofrece el taller.
Tabla: servicios
"""
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, Numeric, String, Text
from sqlalchemy.orm import relationship

from .base import Base


class Servicio(Base):
    """
    Representa un tipo de servicio/reparación ofrecido por el taller.
    Ejemplos: 'Cambio de pantalla', 'Revisión de placa', 'Limpieza de laptop'

    Relación N:M con OrdenTrabajo a través de la tabla DetalleOrden.
    """
    __tablename__ = 'servicios'

    id = Column(Integer, primary_key=True)
    nombre = Column(String(150), nullable=False)
    descripcion = Column(Text, nullable=True)

    # Precio base sugerido (el técnico puede ajustarlo en el detalle)
    precio_base = Column(Numeric(10, 2), nullable=False, default=0.0)

    # Tiempo estimado de trabajo en horas
    tiempo_estimado_horas = Column(Float, nullable=True, default=1.0)

    # Categoría: 'electronico', 'electrodomestico', 'computacion', 'celular', 'otro'
    categoria = Column(String(50), nullable=False, default='otro')

    activo = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relación N:M con OrdenTrabajo a través de DetalleOrden
    detalles = relationship(
        'DetalleOrden',
        backref='servicio',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f'<Servicio {self.nombre} [${self.precio_base}]>'

    def to_dict(self):
        return {
            'id': self.id,
            'nombre': self.nombre,
            'descripcion': self.descripcion,
            'precio_base': float(self.precio_base),
            'tiempo_estimado_horas': self.tiempo_estimado_horas,
            'categoria': self.categoria,
            'activo': self.activo,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
