# Copia adaptada de app/models/cliente.py por el Skill 02 (migrador de persistencia).
# SQLAlchemy puro, sin Flask. Revisa `adaptation_warnings` en sql-portability-report.json.
"""
Modelo de Cliente: personas que traen equipos al taller.
Tabla: clientes
"""
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.orm import relationship

from .base import Base


class Cliente(Base):
    """
    Representa a un cliente del taller.
    Relación 1:N con OrdenTrabajo (un cliente puede tener múltiples órdenes).
    """
    __tablename__ = 'clientes'

    id = Column(Integer, primary_key=True)
    nombre = Column(String(100), nullable=False)
    apellido = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=True)
    telefono = Column(String(20), nullable=False)
    direccion = Column(String(250), nullable=True)

    # Identificación fiscal (RUT/DNI) — útil para facturación
    documento_identidad = Column(String(30), nullable=True)

    activo = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relación 1:N con órdenes de trabajo
    ordenes = relationship(
        'OrdenTrabajo',
        backref='cliente',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f'<Cliente {self.nombre} {self.apellido}>'

    def nombre_completo(self):
        return f'{self.nombre} {self.apellido}'

    def to_dict(self):
        return {
            'id': self.id,
            'nombre': self.nombre,
            'apellido': self.apellido,
            'nombre_completo': self.nombre_completo(),
            'email': self.email,
            'telefono': self.telefono,
            'direccion': self.direccion,
            'documento_identidad': self.documento_identidad,
            'activo': self.activo,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
