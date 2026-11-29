"""Prepara la base LOCAL para filmar el tutorial: limpia los restos de XSII,
crea el usuario «Sofía Demo» y el proyecto «UOM · Primera versión» con tres
tarjetas de la Mesa. Imprime un JSON con la cookie de sesión.
Uso: .venv/bin/python docs/xsii/tutorial/preparar.py   (base de desarrollo, nunca Pruebas)"""
import json
import os
import sys

os.environ.setdefault("ENTORNO", "local")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from sqlalchemy import text  # noqa: E402
from sqlmodel import select  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import implementacion as im  # noqa: E402

import cuit  # noqa: E402

USUARIO, NOMBRE = "sofia.demo", "Sofía Demo"
# Dos administradores INVENTADOS que el tutorial suma al sindicato para mostrar el detalle del control (`preparar.py admin SID`).
ADMINS_TUTORIAL = (("Marcela Ejemplo", cuit.corregir("27900000010"), True), ("Gustavo Ejemplo", cuit.corregir("20900000020"), False))
PROYECTO = "UOM · Primera versión"
NUEVAS_DEL_TUTORIAL = ["Seccional Bahía Blanca", "Seccional Resistencia", "Seccional San Luis", "Seccional Neuquén", "Seccional Río Gallegos"]
PLANILLA_PADRON = os.path.join(os.path.dirname(__file__), "padron-tutorial.csv")
TARJETAS = [
    ("Lista de seccionales con domicilios", "Necesitamos la lista de seccionales con su domicilio y teléfono."),
    ("Planilla del padrón de afiliados", "Necesitamos la planilla del padrón en Excel o CSV."),
    ("Recibos de muestra", "Necesitamos tres recibos de muestra, de distintos puestos."),
]

if len(sys.argv) > 1 and sys.argv[1] == "admin":
    with db.get_session() as s:
        for nombre, n, propia in ADMINS_TUTORIAL:
            s.add(db.UsuarioSindicato(sindicato_id=int(sys.argv[2]), usuario=n, nombre=nombre, cuil=n,
                                      clave_hash=auth.hashear_clave("tutorial-1234"), debe_cambiar_clave=not propia,
                                      es_super_admin=True))
        s.commit()
    sys.exit(0)

with db.get_session() as s:
    for _n, c, _p in ADMINS_TUTORIAL:  # restos de una filmación anterior
        s.exec(text("DELETE FROM usuariosindicato WHERE cuil = :c"), params={"c": c})
        s.exec(text("DELETE FROM cuentapanel WHERE cuil = :c"), params={"c": c})
    s.commit()
    # Restos de pruebas: XSII y los proyectos de QA (SQL directo: el registro es inmutable por ORM).
    for t in ("xsiimovimiento", "xsiiinsumo", "xsiidecision"):
        s.exec(text(f"DELETE FROM {t}"))
    viejos = [p.id for p in s.exec(select(db.ImplProyecto)).all() if p.nombre.startswith("QA XSII") or p.nombre == PROYECTO]
    if viejos:
        tablas = [r[0] for r in s.exec(text(
            "SELECT table_name FROM information_schema.columns WHERE column_name='proyecto_id' AND table_name LIKE 'impl%'"))]
        ids = ",".join(str(i) for i in viejos)
        for t in tablas:
            s.exec(text(f"DELETE FROM {t} WHERE proyecto_id IN ({ids})"))
        s.exec(text(f"DELETE FROM implproyecto WHERE id IN ({ids})"))
    s.commit()
    # Las seccionales que el tutorial carga desde la planilla se borran para poder filmarlo de nuevo.
    # (Solo si nadie las usa: una seccional con afiliados o usuarios no se toca.)
    uom0 = s.exec(select(db.Sindicato).where(db.Sindicato.nombre.contains("Metal"))).first()
    for nom in NUEVAS_DEL_TUTORIAL:
        sec = s.exec(select(db.Seccional).where(db.Seccional.sindicato_id == uom0.id, db.Seccional.nombre == nom)).first()
        if sec:
            s.exec(text("DELETE FROM seccional WHERE id = :i AND NOT EXISTS (SELECT 1 FROM trabajador WHERE seccional_id = :i)"), params={"i": sec.id})
    s.commit()
    # Lo mismo con el padrón: las personas de la planilla del tutorial (CUIL de rango 2096, inventados) se sacan
    # para poder volver a cargarlas. Solo las que no tienen datos propios de otra cosa (recibos, trámites).
    cuils = []
    with open(PLANILLA_PADRON, encoding="utf-8") as f:
        for linea in list(f)[1:]:
            c = linea.split(";")[1].strip() if ";" in linea else ""
            if c.startswith("2096"):
                cuils.append(c)
    for c in cuils:
        s.exec(text("DELETE FROM trabajador WHERE cuil = :c AND NOT EXISTS (SELECT 1 FROM tramite WHERE cuil = :c)"), params={"c": c})
        s.exec(text("DELETE FROM cuentatrabajador WHERE cuil = :c AND NOT EXISTS (SELECT 1 FROM trabajador WHERE cuil = :c)"), params={"c": c})
    s.commit()
    # Y los conceptos que el paso «Conceptos desde los recibos de muestra» carga (empleadores inventados de servidor_recibos.py).
    s.exec(text("DELETE FROM concepto WHERE cuit_empleador IN ('30700001004','30700001012','30700001020')"))
    s.commit()
    u = s.exec(select(db.UsuarioPlataforma).where(db.UsuarioPlataforma.usuario == USUARIO)).first()
    if not u:
        u = db.UsuarioPlataforma(usuario=USUARIO, nombre=NOMBRE, email="", clave_hash=auth.hashear_clave("xsii-tutorial-1"),
                                 activo=True, debe_cambiar_clave=False, debe_completar_datos=False)
        s.add(u)
        s.commit()
        s.refresh(u)
    uid = u.id
    uom = s.exec(select(db.Sindicato).where(db.Sindicato.nombre.contains("Metal"))).first()
    eq = im.Actor(im.EQUIPO, uid, NOMBRE)
    p = db.impl_crear_proyecto(s, PROYECTO, eq, sindicato_id=uom.id)
    pid = p.id
    cods = [db.impl_crear_tarjeta(s, pid, eq, "pedido", t, x).codigo for t, x in TARJETAS]
    s.commit()
cookie = auth.crear_sesion("plataforma", id_usuario=uid, ident=USUARIO)
print(json.dumps({"uid": uid, "pid": pid, "tarjetas": cods, "cookie": cookie, "cookie_name": "sesion_plataforma"}))
