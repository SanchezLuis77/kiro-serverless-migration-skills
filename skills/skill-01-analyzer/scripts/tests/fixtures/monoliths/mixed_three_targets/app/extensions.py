"""Fixture de prueba (R2.5): extensiones de Flask. NO se ejecuta nunca."""
from flask_jwt_extended import JWTManager
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
jwt = JWTManager()
