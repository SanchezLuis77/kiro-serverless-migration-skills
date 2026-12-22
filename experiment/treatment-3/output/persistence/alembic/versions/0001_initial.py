"""Esquema inicial: tablas de los modelos del monolito

Revision ID: 0001_initial
Revises:

Generado por el Skill 02 (migrador de persistencia) de forma estática a partir de los modelos del
monolito: no usa `autogenerate` ni importa los modelos. `upgrade` crea las tablas en un orden que
respeta las claves foráneas y `downgrade` las elimina en el orden inverso (los índices se eliminan
con su tabla). Los valores `default=` de Python viven en el modelo y no en el esquema; los
`server_default` se tradujeron a PostgreSQL. Revisa la revisión antes de aplicarla a una base real.
"""
from alembic import op
import sqlalchemy as sa

# Identificadores de revisión que usa Alembic.
revision = '0001_initial'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Orden de creación (tabla referenciada antes que quien la referencia): clientes, servicios, usuarios,
    # ordenes_trabajo, detalles_orden.
    op.create_table(
        'clientes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('nombre', sa.String(100), nullable=False),
        sa.Column('apellido', sa.String(100), nullable=False),
        sa.Column('email', sa.String(150), nullable=True),
        sa.Column('telefono', sa.String(20), nullable=False),
        sa.Column('direccion', sa.String(250), nullable=True),
        sa.Column('documento_identidad', sa.String(30), nullable=True),
        sa.Column('activo', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name='clientes_pkey'),
        sa.UniqueConstraint('email', name='clientes_email_key'),
    )
    op.create_table(
        'servicios',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('nombre', sa.String(150), nullable=False),
        sa.Column('descripcion', sa.Text(), nullable=True),
        sa.Column('precio_base', sa.Numeric(10, 2), nullable=False),
        sa.Column('tiempo_estimado_horas', sa.Float(), nullable=True),
        sa.Column('categoria', sa.String(50), nullable=False),
        sa.Column('activo', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name='servicios_pkey'),
    )
    op.create_table(
        'usuarios',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('nombre', sa.String(100), nullable=False),
        sa.Column('apellido', sa.String(100), nullable=False),
        sa.Column('email', sa.String(150), nullable=False),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('rol', sa.String(20), nullable=False),
        sa.Column('activo', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name='usuarios_pkey'),
    )
    op.create_index('ix_usuarios_email', 'usuarios', ['email'], unique=True)
    op.create_table(
        'ordenes_trabajo',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('numero_orden', sa.String(20), nullable=False),
        sa.Column('cliente_id', sa.Integer(), nullable=False),
        sa.Column('tecnico_id', sa.Integer(), nullable=True),
        sa.Column('estado', sa.String(20), nullable=False),
        sa.Column('descripcion_problema', sa.Text(), nullable=False),
        sa.Column('notas_tecnico', sa.Text(), nullable=True),
        sa.Column('tipo_equipo', sa.String(100), nullable=True),
        sa.Column('marca_equipo', sa.String(100), nullable=True),
        sa.Column('modelo_equipo', sa.String(100), nullable=True),
        sa.Column('fecha_ingreso', sa.DateTime(), nullable=True),
        sa.Column('fecha_estimada', sa.DateTime(), nullable=True),
        sa.Column('fecha_completado', sa.DateTime(), nullable=True),
        sa.Column('archivo_adjunto', sa.String(300), nullable=True),
        sa.Column('total', sa.Numeric(10, 2), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name='ordenes_trabajo_pkey'),
        sa.ForeignKeyConstraint(['cliente_id'], ['clientes.id'], name='ordenes_trabajo_cliente_id_fkey'),
        sa.ForeignKeyConstraint(['tecnico_id'], ['usuarios.id'], name='ordenes_trabajo_tecnico_id_fkey'),
    )
    op.create_index('ix_ordenes_trabajo_numero_orden', 'ordenes_trabajo', ['numero_orden'], unique=True)
    op.create_table(
        'detalles_orden',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('orden_id', sa.Integer(), nullable=False),
        sa.Column('servicio_id', sa.Integer(), nullable=False),
        sa.Column('precio_unitario', sa.Numeric(10, 2), nullable=False),
        sa.Column('cantidad', sa.Integer(), nullable=False),
        sa.Column('notas', sa.String(300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name='detalles_orden_pkey'),
        sa.ForeignKeyConstraint(['orden_id'], ['ordenes_trabajo.id'], name='detalles_orden_orden_id_fkey'),
        sa.ForeignKeyConstraint(['servicio_id'], ['servicios.id'], name='detalles_orden_servicio_id_fkey'),
    )


def downgrade():
    # Orden inverso al de `upgrade`; los índices se eliminan con su tabla.
    op.drop_table('detalles_orden')
    op.drop_table('ordenes_trabajo')
    op.drop_table('usuarios')
    op.drop_table('servicios')
    op.drop_table('clientes')
