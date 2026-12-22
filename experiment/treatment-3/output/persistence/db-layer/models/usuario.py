# Copia adaptada de app/models/usuario.py por el Skill 02 (migrador de persistencia).
# SQLAlchemy puro, sin Flask. Revisa `adaptation_warnings` en sql-portability-report.json.
"""
Modelo de Usuario: técnicos y administradores del taller.
Tabla: usuarios
"""
from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.orm import relationship

from .base import Base


class Usuario(Base):
    """
    Representa a un empleado del taller (técnico o administrador).
    Usado para autenticación JWT y asignación de órdenes de trabajo.
    """
    __tablename__ = 'usuarios'

    id = Column(Integer, primary_key=True)
    nombre = Column(String(100), nullable=False)
    apellido = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)

    # Rol: 'admin' puede ver reportes y gestionar todo;
    # 'tecnico' solo gestiona sus órdenes asignadas
    rol = Column(String(20), nullable=False, default='tecnico')

    activo = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relación 1:N con órdenes de trabajo asignadas
    ordenes_asignadas = relationship(
        'OrdenTrabajo',
        backref='tecnico',
        lazy='dynamic',
        foreign_keys='OrdenTrabajo.tecnico_id'
    )

    def __repr__(self):
        return f'<Usuario {self.email} [{self.rol}]>'

    def to_dict(self):
        """Serialización básica — sin exponer password_hash."""
        return {
            'id': self.id,
            'nombre': self.nombre,
            'apellido': self.apellido,
            'email': self.email,
            'rol': self.rol,
            'activo': self.activo,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
