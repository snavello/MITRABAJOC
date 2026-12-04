"""apellidos y nombres separados en la persona

Revision ID: b4d6f8a0c2e5
Revises: e3f5a7b9c1d4
Create Date: 2026-12-03 15:00:00.000000

`cuentatrabajador` gana dos columnas de texto, `apellidos` y `nombres`. Hasta
hoy la persona tenía un solo `nombre` que mezclaba todo, y los formularios
dejaban que cada uno lo escribiera como quisiera («Juan Molina», «MOLINA
JUAN», «Molina, Juan»): no había forma de saludar por el nombre de pila ni de
ordenar bien por apellido. Ahora se piden por separado y `nombre` se MANTIENE
como texto compuesto «Apellidos, Nombres»: es lo que sigue mostrándose,
buscándose y ordenándose en todo el sistema, así que ninguna consulta que lee
`nombre` cambia.

**Las columnas llevan `server_default=''` y ese default SE QUEDA en la base**
(como en `e3f5a7b9c1d4`): la versión anterior del código no conoce las
columnas, y sin default sus altas fallarían por NOT NULL mientras dura el
deploy o después de un Rollback en Render. Idempotente: cada columna se crea
solo si falta.

**Qué pasa con los datos que ya existen** (conservador: no se adivina nada y
`nombre` no se modifica salvo en el caso 2):

1. Si `nombre` tiene exactamente UNA coma y texto a los dos lados, se parte:
   `apellidos` es lo de antes de la coma y `nombres` lo de después (sin
   espacios de más, a 100 caracteres).
2. Las cuentas nacidas de una solicitud de afiliación ACEPTADA
   (`solicitudafiliacion`, unida por `cuil`) guardaron «nombre apellido»
   juntos. Si el `nombre` guardado coincide EXACTO con `nombre || ' ' ||
   apellido` de la solicitud y la cuenta todavía no está partida, se toman
   `apellidos` y `nombres` de la solicitud y `nombre` pasa a «apellido,
   nombre». Si la tabla o sus columnas no existen (base de una migración
   vieja) este paso se saltea sin fallar.
3. El resto («Juan Molina», «A, B, C», «, Juan», vacíos) queda «sin partir»:
   `apellidos` y `nombres` vacíos y `nombre` como estaba.

`downgrade` borra las dos columnas; el `nombre` se conserva (y los cambios
del caso 2 también: quedan como «apellido, nombre»).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

revision: str = 'b4d6f8a0c2e5'
down_revision: Union[str, None] = 'e3f5a7b9c1d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEXTO = sqlmodel.sql.sqltypes.AutoString

CAMPOS = ("apellidos", "nombres")

# Espacios de más fuera, como `nombre_persona._limpio`.
_L = r"regexp_replace(btrim({}), '\s+', ' ', 'g')"


def _columnas(tabla: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(tabla)}


def _partir_por_la_coma() -> None:
    a = _L.format("split_part(nombre, ',', 1)")
    n = _L.format("split_part(nombre, ',', 2)")
    op.execute(sa.text(f"""
        UPDATE cuentatrabajador
           SET apellidos = left({a}, 100),
               nombres = left({n}, 100)
         WHERE apellidos = '' AND nombres = ''
           AND length(nombre) - length(replace(nombre, ',', '')) = 1
           AND {a} <> '' AND {n} <> ''
    """))


def _desde_solicitudes_aceptadas() -> None:
    insp = sa.inspect(op.get_bind())
    if "solicitudafiliacion" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("solicitudafiliacion")}
    if not {"cuil", "nombre", "apellido", "estado"} <= cols:
        return
    sa_ = _L.format("s.apellido")
    sn_ = _L.format("s.nombre")
    op.execute(sa.text(f"""
        UPDATE cuentatrabajador c
           SET apellidos = left(x.ape, 100),
               nombres = left(x.nom, 100),
               nombre = left(x.ape || ', ' || x.nom, 200)
          FROM (
            SELECT DISTINCT ON (s.cuil) s.cuil,
                   {sa_} AS ape, {sn_} AS nom
              FROM solicitudafiliacion s
              JOIN cuentatrabajador c2 ON c2.cuil = s.cuil
             WHERE s.estado = 'aceptada'
               AND c2.apellidos = '' AND c2.nombres = ''
               AND c2.nombre = s.nombre || ' ' || s.apellido
               AND {sa_} <> '' AND {sn_} <> ''
             ORDER BY s.cuil, s.id DESC
          ) x
         WHERE c.cuil = x.cuil AND c.apellidos = '' AND c.nombres = ''
    """))


def upgrade() -> None:
    existentes = _columnas("cuentatrabajador")
    for nombre in CAMPOS:
        if nombre not in existentes:
            # El default se QUEDA en la base: ver el docstring.
            op.add_column("cuentatrabajador", sa.Column(nombre, TEXTO(), nullable=False,
                                                        server_default=""))
    _partir_por_la_coma()
    _desde_solicitudes_aceptadas()


def downgrade() -> None:
    existentes = _columnas("cuentatrabajador")
    for nombre in CAMPOS:
        if nombre in existentes:
            op.drop_column("cuentatrabajador", nombre)
