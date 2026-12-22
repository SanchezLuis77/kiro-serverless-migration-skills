"""Base declarativa de los modelos adaptados: SQLAlchemy puro, sin Flask ni Flask-SQLAlchemy."""
from sqlalchemy.orm import declarative_base

Base = declarative_base()
