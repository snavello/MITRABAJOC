"""módulo Eventos: la Fiesta generalizada

PLAN_EVENTOS.md, bloque 1. Las tablas `fiesta*` ganan lo que hace falta para que
cada sindicato tenga varios eventos: `fiestaevento` (sindicato, seccional,
estado, acceso, filigrana, descriptor del cobro, descripción, quién lo creó),
`fiestareserva` (cuil y trabajador_id, la reserva por la app) y `sindicato` (las
credenciales de MercadoPago, cifradas). Los eventos que ya existen (el de la
herramienta de /entornos) quedan sin sindicato, `publicado` y con acceso por
`padron`: nada cambia para ellos. Idempotente: cada columna se crea solo si falta.

Revision ID: d2e4f6a8b0c3
Revises: a8c1e5d3b7f9
Create Date: 2026-12-03 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

revision: str = 'd2e4f6a8b0c3'
down_revision: Union[str, None] = 'a8c1e5d3b7f9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXTO = sqlmodel.sql.sqltypes.AutoString


def _columnas(tabla: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(tabla)}


def _indices(tabla: str) -> set:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(tabla)}


def _texto(tabla: str, nombre: str, defecto: str = "") -> None:
    """Texto obligatorio: se crea con valor por defecto (rellena las filas
    existentes) y después se suelta el default, como lo hace el modelo."""
    if nombre not in _columnas(tabla):
        op.add_column(tabla, sa.Column(nombre, TEXTO(), nullable=False, server_default=defecto))
        op.alter_column(tabla, nombre, server_default=None)


def upgrade() -> None:
    # ---- fiestaevento ----
    if "sindicato_id" not in _columnas("fiestaevento"):
        op.add_column("fiestaevento", sa.Column("sindicato_id", sa.Integer(), nullable=True))
        op.create_foreign_key("fk_fiestaevento_sindicato", "fiestaevento", "sindicato",
                              ["sindicato_id"], ["id"])
    if "seccional_id" not in _columnas("fiestaevento"):
        op.add_column("fiestaevento", sa.Column("seccional_id", sa.Integer(), nullable=True))
    _texto("fiestaevento", "estado", "publicado")
    _texto("fiestaevento", "acceso", "padron")
    for nombre in ("filigrana_texto", "descriptor_cobro", "descripcion", "creado_por"):
        _texto("fiestaevento", nombre)
    _texto("fiestaevento", "modelo_ticket")
    if "ticket_con_foto" not in _columnas("fiestaevento"):
        op.add_column("fiestaevento", sa.Column("ticket_con_foto", sa.Boolean(), nullable=False,
                                                server_default=sa.true()))
        op.alter_column("fiestaevento", "ticket_con_foto", server_default=None)
    if "ix_fiestaevento_sindicato_id" not in _indices("fiestaevento"):
        op.create_index(op.f("ix_fiestaevento_sindicato_id"), "fiestaevento", ["sindicato_id"], unique=False)
    if "ix_fiestaevento_seccional_id" not in _indices("fiestaevento"):
        op.create_index(op.f("ix_fiestaevento_seccional_id"), "fiestaevento", ["seccional_id"], unique=False)

    # ---- fiestareserva ----
    _texto("fiestareserva", "cuil")
    if "trabajador_id" not in _columnas("fiestareserva"):
        op.add_column("fiestareserva", sa.Column("trabajador_id", sa.Integer(), nullable=True))
    if "ix_fiestareserva_cuil" not in _indices("fiestareserva"):
        op.create_index(op.f("ix_fiestareserva_cuil"), "fiestareserva", ["cuil"], unique=False)

    # ---- sindicato: credenciales de MercadoPago (cifradas) ----
    for nombre in ("mp_token_cifrado", "mp_secreto_cifrado", "mp_cargado_por", "mp_cargado_en"):
        _texto("sindicato", nombre)


def downgrade() -> None:
    for nombre in ("mp_cargado_en", "mp_cargado_por", "mp_secreto_cifrado", "mp_token_cifrado"):
        if nombre in _columnas("sindicato"):
            op.drop_column("sindicato", nombre)
    if "ix_fiestareserva_cuil" in _indices("fiestareserva"):
        op.drop_index(op.f("ix_fiestareserva_cuil"), table_name="fiestareserva")
    for nombre in ("trabajador_id", "cuil"):
        if nombre in _columnas("fiestareserva"):
            op.drop_column("fiestareserva", nombre)
    for ix in ("ix_fiestaevento_seccional_id", "ix_fiestaevento_sindicato_id"):
        if ix in _indices("fiestaevento"):
            op.drop_index(op.f(ix), table_name="fiestaevento")
    for nombre in ("ticket_con_foto", "modelo_ticket", "creado_por", "descripcion", "descriptor_cobro", "filigrana_texto", "acceso",
                   "estado", "seccional_id"):
        if nombre in _columnas("fiestaevento"):
            op.drop_column("fiestaevento", nombre)
    if "sindicato_id" in _columnas("fiestaevento"):
        op.drop_constraint("fk_fiestaevento_sindicato", "fiestaevento", type_="foreignkey")
        op.drop_column("fiestaevento", "sindicato_id")
