#!/usr/bin/env python3
# BEGIN common:professional-review
# ADVERTENCIA DE REVISIÓN PROFESIONAL: este archivo lo generó un Skill de forma automática. Antes
# de aplicarlo en un entorno productivo, un profesional debe revisar los permisos de IAM, la
# configuración de CORS, los costos estimados y los mecanismos de autenticación.
# END common:professional-review
"""
Datos de DESARROLLO desde los modelos adaptados (generado por el Skill 05, C05.5; R18.3).

Inserta 3 filas de ejemplo en cada tabla de los modelos adaptados por el Skill 02 (carpeta "../persistence/db-layer", relativa a
este archivo). Tablas detectadas al generar: clientes, detalles_orden, ordenes_trabajo, servicios, usuarios. Los tipos, las longitudes, las claves foráneas y los valores por
defecto salen de `Base.metadata`, de modo que un modelo que se añada después a esa carpeta también recibe filas.

SOLO PARA DATOS DE DESARROLLO (ALC-X): este script no migra datos de producción y el Validador nunca lo ejecuta. El destino
debe ser una base de desarrollo. Se niega a escribir si alguna tabla ya tiene filas.

La URL no está en este archivo ni hay credenciales incrustadas: llega por `--database-url` o por la variable de entorno
DATABASE_URL, y solo se escribe si `--confirm-target` es idéntico al destino. Sin confirmación, o con una distinta, termina con
código 2 sin abrir la base y nombra el destino con la contraseña oculta.
Uso:
    python seed_dev_data.py --database-url <url> --confirm-target <url>
    DATABASE_URL=<url> python seed_dev_data.py --confirm-target <url>
Requiere SQLAlchemy y el controlador de la base de destino. Códigos de salida: 0 (datos escritos), 1 (error o tablas con datos),
2 (falta la URL o la confirmación del destino).
"""
import argparse
import os
import re
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

try:
    import sqlalchemy as sa
except ImportError:
    sa = None

MODELS_DIR = "../persistence/db-layer"
ROWS_PER_TABLE = 3
URL_VARIABLE = "DATABASE_URL"
URL_WITH_USER = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*://)(.*)@([^@]*)$", re.DOTALL)
SKIP = object()


class SeedError(Exception):
    """No se pueden generar los datos de una tabla."""


def mask_url(url):
    """La URL con la contraseña oculta: todo lo que sigue al primer `:` de la parte del usuario."""
    match = URL_WITH_USER.match(url)
    if match:
        user = match.group(2).split(":", 1)[0]
        hidden = ":***" if ":" in match.group(2) else ""
        url = match.group(1) + user + hidden + "@" + match.group(3)
    return re.sub(r"(?i)([?&;](?:password|pwd|passwd)=)[^&;]*", r"\1***", url)


def scrub(text, url):
    """Quita de un mensaje la URL y la contraseña del destino."""
    match = URL_WITH_USER.match(url)
    secret = match.group(2).split(":", 1)[1] if match and ":" in match.group(2) else ""
    text = text.replace(url, mask_url(url))
    return text.replace(secret, "***") if secret else text


def first_line(error):
    lines = str(getattr(error, "orig", None) or error).strip().splitlines()
    return lines[0] if lines else ""


def refuse(message):
    print(message, file=sys.stderr)
    return 2


def build_parser():
    parser = argparse.ArgumentParser(
        description="Inserta datos de DESARROLLO en la base de destino a partir de los modelos adaptados.",
        epilog="La URL no está en este archivo: llega por --database-url o por la variable de entorno DATABASE_URL. "
               "Solo escribe si --confirm-target es idéntico al destino. Nunca lo ejecuta el Validador.")
    parser.add_argument("--database-url", help="URL de SQLAlchemy de la base de DESARROLLO (también la variable DATABASE_URL)")
    parser.add_argument("--confirm-target", help="repita aquí la misma URL para confirmar el destino; si no coincide, no se escribe")
    return parser


def load_metadata():
    """Importa el paquete `models` de los modelos adaptados y devuelve `Base.metadata`."""
    models_dir = (Path(__file__).resolve().parent / MODELS_DIR).resolve()
    sys.path.insert(0, str(models_dir))
    import models
    base = getattr(models, "Base", None)
    if base is None:
        from models.base import Base as base
    return base.metadata


def is_unique(table, column):
    if column.unique:
        return True
    names = [column.name]
    for constraint in table.constraints:
        if isinstance(constraint, sa.UniqueConstraint) and [c.name for c in constraint.columns] == names:
            return True
    return any(index.unique and [c.name for c in index.columns] == names for index in table.indexes)


def is_autoincrement(table, column):
    return (len(list(table.primary_key.columns)) == 1 and isinstance(column.type, sa.Integer)
            and column.autoincrement in (True, "auto"))


def decimal_value(kind, number):
    scale = getattr(kind, "scale", None)
    precision = getattr(kind, "precision", None)
    value = Decimal(number)
    if precision is not None and precision - (scale or 0) < 1:
        value = value / Decimal(10)
    if scale is not None:
        value = value.quantize(Decimal(1).scaleb(-scale))
    return value


def text_value(table, column, number):
    """Texto distinto en cada fila que cabe en la longitud de la columna (el sufijo `-n` se conserva)."""
    suffix = "-" + str(number)
    length = getattr(column.type, "length", None)
    base = column.name + "-" + table.name
    if not isinstance(length, int):
        return base + suffix
    if length <= len(suffix):
        return str(number)[:length]
    return base[:length - len(suffix)] + suffix


def sample_value(table, column, index):
    """Valor de ejemplo de una columna sin clave foránea, según el tipo de Python que SQLAlchemy asocia a su tipo."""
    kind = column.type
    number = index + 1
    if isinstance(kind, sa.Enum) and kind.enums:
        return kind.enums[index % len(kind.enums)]
    try:
        python_type = kind.python_type
    except NotImplementedError:
        python_type = str
    if python_type is bool:
        return number % 2 == 1
    if python_type is int:
        return number
    if python_type is float:
        return number * 1.5
    if python_type is Decimal:
        return decimal_value(kind, number)
    if python_type is datetime:
        return datetime(2024, 1, number, 12, 0, 0)
    if python_type is date:
        return date(2024, 1, number)
    if python_type is time:
        return time(8 + index, 0, 0)
    if python_type is timedelta:
        return timedelta(days=number)
    if python_type is bytes:
        return b"dato-" + str(number).encode("ascii")
    if python_type is dict:
        return {"ejemplo": number}
    if python_type is list:
        return [number]
    if python_type is UUID:
        return UUID(int=number)
    return text_value(table, column, number)


def reference_value(table, column, foreign_key, index, inserted):
    """Valor de una clave foránea: la columna referenciada de una fila ya insertada de la tabla padre."""
    where = table.name + "." + column.name
    try:
        target = foreign_key.column
    except Exception:
        if column.nullable:
            return SKIP
        raise SeedError(where + ": no se pudo resolver la tabla que referencia la clave foránea")
    parents = inserted.get(target.table.key) if target.table is not table else None
    if not parents:
        if column.nullable:
            return SKIP
        raise SeedError(where + ": la clave foránea no tiene filas de " + target.table.name + " a las que apuntar")
    return parents[index % len(parents)][target.key]


def column_value(table, column, index, inserted):
    """Valor de una columna, o SKIP si la deja la base (autoincremento, valor por defecto, referencia que queda en NULL)."""
    foreign_keys = list(column.foreign_keys)
    if foreign_keys:
        return reference_value(table, column, foreign_keys[0], index, inserted)
    if column.primary_key and is_autoincrement(table, column) and column.default is None and column.server_default is None:
        return SKIP
    if (column.default is not None or column.server_default is not None) and not is_unique(table, column):
        return SKIP
    return sample_value(table, column, index)


def insert_rows(connection, tables):
    """Inserta las filas tabla por tabla, en el orden de las claves foráneas. Devuelve las filas por tabla."""
    inserted = {}
    for table in tables:
        rows = []
        for index in range(ROWS_PER_TABLE):
            values = {}
            for column in table.columns:
                value = column_value(table, column, index, inserted)
                if value is not SKIP:
                    values[column.key] = value
            statement = table.insert().values(**values) if values else table.insert()
            result = connection.execute(statement)
            row = dict(values)
            for column, key_value in zip(table.primary_key.columns, result.inserted_primary_key or ()):
                row[column.key] = key_value
            rows.append(row)
        inserted[table.key] = rows
    return inserted


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    url = args.database_url or os.environ.get(URL_VARIABLE)
    if not url:
        return refuse("Falta la URL de la base de datos: use --database-url o la variable de entorno DATABASE_URL. "
                      "No se escribió nada.")
    target = mask_url(url)
    if args.confirm_target is None:
        return refuse("Destino: " + target + "\nFalta --confirm-target: repita la URL del destino para confirmar que es una "
                      "base de DESARROLLO. No se abrió la base ni se escribió nada.")
    if args.confirm_target != url:
        return refuse("Destino: " + target + "\nLa opción --confirm-target no coincide con el destino. "
                      "No se abrió la base ni se escribió nada.")
    if sa is None:
        print("Falta SQLAlchemy: instálelo (pip install sqlalchemy) junto con el controlador de su base.", file=sys.stderr)
        return 1
    try:
        tables = list(load_metadata().sorted_tables)
    except Exception as error:
        print("No se pudieron cargar los modelos adaptados de " + MODELS_DIR + ": " + type(error).__name__ + ": "
              + first_line(error), file=sys.stderr)
        return 1
    if not tables:
        print("Los modelos adaptados no definen ninguna tabla.", file=sys.stderr)
        return 1
    print("Destino confirmado: " + target)
    engine = None
    try:
        engine = sa.create_engine(url)
        with engine.begin() as connection:
            filled = [table.name for table in tables if connection.execute(table.select().limit(1)).first() is not None]
            if filled:
                print("No se escribió nada: estas tablas ya tienen filas (" + ", ".join(filled) + "). Use una base de "
                      "desarrollo vacía.", file=sys.stderr)
                return 1
            inserted = insert_rows(connection, tables)
    except SeedError as error:
        print("No se escribió nada: " + str(error), file=sys.stderr)
        return 1
    except Exception as error:
        print("No se escribió nada: " + type(error).__name__ + ": " + scrub(first_line(error), url) + ". Compruebe que la "
              "base es accesible y que las tablas ya existen (migraciones de Alembic).", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    total = sum(len(rows) for rows in inserted.values())
    print("Se insertaron " + str(total) + " filas en " + str(len(inserted)) + " tablas de " + target + ": "
          + ", ".join(name + " (" + str(len(rows)) + ")" for name, rows in sorted(inserted.items())) + ".")
    return 0


if __name__ == "__main__":
    sys.exit(main())
