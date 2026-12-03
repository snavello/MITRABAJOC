"""afiliacion en linea por delegado

Revision ID: c1d3e5f7a9b2
Revises: a8c1e5d3b7f9
Create Date: 2026-12-03 10:00:00.000000

PLAN_AFILIACION_ONLINE.md (A1 a A22): la marca de delegado en el padron, los
cuatro ajustes del modulo por sindicato y las tres tablas (la solicitud, sus
imagenes mientras esta pendiente y los intentos de verificacion por delegado).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel
from sqlalchemy.dialects import postgresql


revision: str = 'c1d3e5f7a9b2'
down_revision: Union[str, None] = 'a8c1e5d3b7f9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSON_TIPO = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
STR = sqlmodel.sql.sqltypes.AutoString


def upgrade() -> None:
    with op.batch_alter_table('trabajador', schema=None) as b:
        b.add_column(sa.Column('es_delegado', sa.Boolean(), nullable=False, server_default=sa.text('false')))
    with op.batch_alter_table('sindicato', schema=None) as b:
        b.add_column(sa.Column('afiliacion_cuota_pct', sa.Float(), nullable=False, server_default='0'))
        b.add_column(sa.Column('afiliacion_disclaimer', STR(), nullable=False, server_default=''))
        b.add_column(sa.Column('afiliacion_meses_recibo', sa.Integer(), nullable=False, server_default='6'))
        b.add_column(sa.Column('afiliacion_tope_diario', sa.Integer(), nullable=False, server_default='20'))

    op.create_table(
        'solicitudafiliacion',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('sindicato_id', sa.Integer(), sa.ForeignKey('sindicato.id'), nullable=False),
        sa.Column('seccional_id', sa.Integer(), sa.ForeignKey('seccional.id'), nullable=True),
        sa.Column('delegado_id', sa.Integer(), nullable=False),
        sa.Column('delegado_cuil', STR(), nullable=False),
        sa.Column('cuil', STR(), nullable=False),
        sa.Column('dni', STR(), nullable=False),
        sa.Column('nombre', STR(), nullable=False),
        sa.Column('apellido', STR(), nullable=False),
        sa.Column('nacimiento', STR(), nullable=False),
        sa.Column('genero', STR(), nullable=False),
        sa.Column('mail', STR(), nullable=False),
        sa.Column('mail_confirmado', sa.Boolean(), nullable=False),
        sa.Column('telefono', STR(), nullable=False),
        sa.Column('provincia', STR(), nullable=False),
        sa.Column('localidad', STR(), nullable=False),
        sa.Column('estado', STR(), nullable=False),
        sa.Column('resultado', STR(), nullable=False),
        sa.Column('fases', JSON_TIPO, nullable=False),
        sa.Column('recibo', JSON_TIPO, nullable=False),
        sa.Column('firma_png', sa.LargeBinary(), nullable=True),
        sa.Column('disclaimer_texto', STR(), nullable=False),
        sa.Column('cuota_pct', sa.Float(), nullable=False),
        sa.Column('aceptado_en', STR(), nullable=False),
        sa.Column('creada', STR(), nullable=False),
        sa.Column('resuelta_en', STR(), nullable=False),
        sa.Column('resuelta_por', STR(), nullable=False),
        sa.Column('motivo', STR(), nullable=False),
        sa.Column('trabajador_id', sa.Integer(), nullable=True),
        sa.Column('vistas', JSON_TIPO, nullable=False),
    )
    for col in ('sindicato_id', 'seccional_id', 'delegado_id', 'cuil', 'estado'):
        op.create_index(op.f('ix_solicitudafiliacion_' + col), 'solicitudafiliacion', [col])

    op.create_table(
        'solicitudafiliacionimagen',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('solicitud_id', sa.Integer(), sa.ForeignKey('solicitudafiliacion.id'), nullable=False),
        sa.Column('tipo', STR(), nullable=False),
        sa.Column('datos', sa.LargeBinary(), nullable=False),
        sa.Column('mime', STR(), nullable=False),
        sa.Column('creada', STR(), nullable=False),
    )
    op.create_index(op.f('ix_solicitudafiliacionimagen_solicitud_id'), 'solicitudafiliacionimagen', ['solicitud_id'])

    op.create_table(
        'afiliacionintento',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('sindicato_id', sa.Integer(), sa.ForeignKey('sindicato.id'), nullable=False),
        sa.Column('delegado_id', sa.Integer(), nullable=False),
        sa.Column('creado', STR(), nullable=False),
        sa.Column('resultado', STR(), nullable=False),
        sa.Column('llamadas_pagas', sa.Integer(), nullable=False),
    )
    for col in ('sindicato_id', 'delegado_id', 'creado'):
        op.create_index(op.f('ix_afiliacionintento_' + col), 'afiliacionintento', [col])


def downgrade() -> None:
    op.drop_table('afiliacionintento')
    op.drop_table('solicitudafiliacionimagen')
    op.drop_table('solicitudafiliacion')
    with op.batch_alter_table('sindicato', schema=None) as b:
        for c in ('afiliacion_tope_diario', 'afiliacion_meses_recibo', 'afiliacion_disclaimer', 'afiliacion_cuota_pct'):
            b.drop_column(c)
    with op.batch_alter_table('trabajador', schema=None) as b:
        b.drop_column('es_delegado')
