"""domicilio laboral del afiliado

`trabajador` gana seis columnas de texto (`lab_calle`, `lab_numero`,
`lab_piso_depto`, `lab_localidad`, `lab_provincia`, `lab_codigo_postal`): el
domicilio del LUGAR DE TRABAJO, opcional. Vive en el empadronamiento y no en
`cuentatrabajador` porque es un dato del empleo (como `cuit_empleador` y
`seccional_id`): la misma persona puede trabajar en un lugar para un gremio y
en otro para otro. Sin coordenadas: la v1 no tiene mapa. Las filas existentes
quedan con '' (= sin domicilio laboral). Idempotente: cada columna se crea
solo si falta.

Revision ID: e3f5a7b9c1d4
Revises: d2e4f6a8b0c3
Create Date: 2026-12-03 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

revision: str = 'e3f5a7b9c1d4'
down_revision: Union[str, None] = 'd2e4f6a8b0c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXTO = sqlmodel.sql.sqltypes.AutoString

CAMPOS = ("lab_calle", "lab_numero", "lab_piso_depto", "lab_localidad",
          "lab_provincia", "lab_codigo_postal")


def _columnas(tabla: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(tabla)}


def upgrade() -> None:
    existentes = _columnas("trabajador")
    for nombre in CAMPOS:
        if nombre not in existentes:
            # El default se QUEDA en la base (como `es_delegado`): la versión
            # anterior del código no conoce estas columnas, y sin default sus
            # altas de trabajadores fallarían por NOT NULL mientras dura el
            # deploy o después de un Rollback en Render.
            op.add_column("trabajador", sa.Column(nombre, TEXTO(), nullable=False,
                                                  server_default=""))


def downgrade() -> None:
    existentes = _columnas("trabajador")
    for nombre in CAMPOS:
        if nombre in existentes:
            op.drop_column("trabajador", nombre)
