"""Carga de los datos de partida de MET-1 con SQLAlchemy Core.

Los mismos datos (`experiment/functional-cases/functional-seed.json`) se cargan en el SQLite del
Monolito_Referencia (para derivar el resultado esperado) y en cada base de PostgreSQL_Prueba que tiene
esquema (Entorno_Entregado de T3 y Entorno_Comun de ambos tratamientos, R20.6). Este modulo no depende
de Flask. No edita el esquema: si una columna del dato de partida no existe en la tabla, falla.
"""
import datetime
import decimal
from typing import Any, Dict, List, Mapping

from sqlalchemy import Date, DateTime, Float, Numeric
from sqlalchemy.schema import Column, Table


class SeedError(Exception):
    """El dato de partida no coincide con las tablas del Entorno."""


def convert_value(column: Column, value: Any) -> Any:
    """Convierte un valor JSON al tipo de Python que espera la columna."""
    if value is None:
        return None
    column_type = column.type
    if isinstance(column_type, DateTime):
        return datetime.datetime.fromisoformat(value)
    if isinstance(column_type, Date):
        return datetime.date.fromisoformat(value)
    if isinstance(column_type, Numeric) and not isinstance(column_type, Float):
        return decimal.Decimal(str(value))
    return value


def convert_rows(table: Table, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    converted = []
    for row in rows:
        unknown = sorted(set(row) - set(table.columns.keys()))
        if unknown:
            raise SeedError(f"la tabla {table.name} no tiene las columnas {unknown}")
        converted.append({name: convert_value(table.columns[name], value) for name, value in row.items()})
    return converted


def load_seed(connection: Any, tables: Mapping[str, Table], seed: Mapping[str, Any]) -> Dict[str, int]:
    """Inserta los datos de partida en el orden `load_order`; devuelve las filas por tabla."""
    counts = {}
    for name in seed["load_order"]:
        if name not in tables:
            raise SeedError(f"el Entorno no tiene la tabla {name}")
        rows = convert_rows(tables[name], seed["tables"][name])
        if rows:
            connection.execute(tables[name].insert(), rows)
        counts[name] = len(rows)
    return counts