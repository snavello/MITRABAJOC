"""anular la clave inicial sembrada que siga vigente

Los usuarios iniciales de plataforma nacen sin clave utilizable. En las bases
ya desplegadas, a quien todavía conserve la clave sembrada se le deja el hash
vacío: no entra por ninguna puerta hasta que otro superadmin le restablezca la
clave o se use `clave_inicial_plataforma.py`.

La clave sembrada vigente es exactamente: creado_por 'semilla', obligada a
cambiarla (debe_cambiar_clave) y sin vencimiento (clave_vence NULL). Quien ya
eligió la suya tiene debe_cambiar_clave en falso; una transitoria puesta por
un superadmin siempre lleva fecha de vencimiento. No cambia el esquema.

Revision ID: a8c1e5d3b7f9
Revises: e5a7c9b1d3f6
Create Date: 2026-12-02 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a8c1e5d3b7f9'
down_revision: Union[str, None] = 'e5a7c9b1d3f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.get_bind().execute(sa.text(
        "UPDATE usuarioplataforma SET clave_hash = '' "
        "WHERE creado_por = :origen AND debe_cambiar_clave = true "
        "AND clave_vence IS NULL AND clave_hash <> ''"),
        {"origen": "semilla"})


def downgrade() -> None:
    # Migración de datos: no se puede devolver una clave anulada.
    pass
