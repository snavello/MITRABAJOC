"""Apellidos y nombres separados en la persona (`CuentaTrabajador.apellidos`,
`.nombres`), con `nombre` como compuesto «Apellidos, Nombres».

Qué se prueba:

1. `nombre_persona` (puro): componer, partir, primer_nombre.
2. El setter `db.guardar_datos_personales`: reglas a (apellidos/nombres), b
   (`nombre` distinto / igual) y c (nada), topes y que el mismo compuesto no
   despartá.
3. Las puertas: alta/edición del panel, `/api/perfil`, `/trabajador/registro`,
   alta masiva, planilla asistida XSII, afiliación aceptada.
4. Una persona en DOS sindicatos, el saludo de la portada, el HTML, el
   escape y la búsqueda del padrón.
5. La migración de datos `b4d6f8a0c2e5` sobre una base descartable propia.

Correr con: .venv/Scripts/python.exe -m pytest test_nombres_apellidos.py -q
"""
import os
import re
import subprocess
import sys
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

for _v in ("RESEND_API_KEY", "MAIL_REMITENTE", "TURNSTILE_SITE_KEY", "TURNSTILE_SECRET"):
    os.environ.pop(_v, None)

import auth
import cuit
import db
import geo
import main
import nombre_persona as np_
from db import Sindicato, UsuarioSindicato, Trabajador, CuentaTrabajador
from fastapi.testclient import TestClient
from sqlmodel import select

db.crear_tablas()

CLAVE_ADMIN = "admin-demo"
CLAVE_TRAB = "trab-demo"
DOM = {"provincia": "Santa Fe", "localidad": "Rosario"}
_n = [1000]


def _c():
    """Un CUIL válido (dígito verificador) y nuevo en esta corrida."""
    _n[0] += 1
    return cuit.corregir("20%08d0" % _n[0])


with db.get_session() as s:
    uno = Sindicato(nombre="Gremio Nom Uno", slug="nom-uno", color_base="#101b2c")
    dos = Sindicato(nombre="Gremio Nom Dos", slug="nom-dos", color_base="#0d2027")
    s.add(uno); s.add(dos); s.commit(); s.refresh(uno); s.refresh(dos)
    SID_UNO, SID_DOS = uno.id, dos.id
    for sid, usuario in ((SID_UNO, "20111111110"), (SID_DOS, "20222222220")):
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=usuario, nombre="Admin",
                               clave_hash=auth.hashear_clave(CLAVE_ADMIN),
                               debe_cambiar_clave=False, es_super_admin=True))
    s.commit()

admin_uno = TestClient(main.app)
admin_uno.post("/admin/login", data={"usuario": "20111111110", "clave": CLAVE_ADMIN})
admin_dos = TestClient(main.app)
admin_dos.post("/admin/login", data={"usuario": "20222222220", "clave": CLAVE_ADMIN})


def _persona(cuil):
    with db.get_session() as s:
        return s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()


def _trab(cuil, sid=SID_UNO):
    with db.get_session() as s:
        return s.exec(select(Trabajador).where(
            Trabajador.sindicato_id == sid, Trabajador.cuil == cuil)).first()


def _fila(cuil, sid=SID_UNO):
    with db.get_session() as s:
        return next(f for f in db.padron_del_sindicato(s, sid) if f["cuil"] == cuil)


def _tres(cuil):
    p = _persona(cuil)
    return (p.nombre, p.apellidos, p.nombres)


def _sesion(cuil, sid=SID_UNO):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil))
    c.cookies.set("cuil_trab", cuil)
    c.cookies.set("sind_elegido", str(sid))
    return c


def _guardar(cuil, **kw):
    with db.get_session() as s:
        db.guardar_datos_personales(s, cuil, **kw)
        s.commit()


def _afiliado(cuil, sid=SID_UNO, registrado=True, con_clave=True, **kw):
    """Empadronado en `sid`, con nombre sembrado por el setter y, si se pide,
    con clave propia."""
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=sid, cuil=cuil, registrado=registrado, activo=True))
        db.guardar_datos_personales(s, cuil, domicilio=geo.campos_para_guardar(
            {"localidad": "Rosario", "provincia": "Santa Fe"}, precision="sin_geo"), **kw)
        if con_clave:
            db.asegurar_cuenta(s, cuil).clave_hash = auth.hashear_clave(CLAVE_TRAB)
        s.commit()


# ============================================================ 1. nombre_persona

def test_componer():
    assert np_.componer("Pérez", "Juan Carlos") == "Pérez, Juan Carlos"
    assert np_.componer("  Pérez   Gómez ", "  Juan   Carlos ") == "Pérez Gómez, Juan Carlos"
    assert np_.componer("Pérez", "") == "Pérez"
    assert np_.componer("", "Juan") == "Juan"
    assert np_.componer("Pérez", None) == "Pérez"
    assert np_.componer(None, None) == ""
    assert np_.componer("  ", " ") == ""
    print("OK  test_componer")


def test_partir():
    assert np_.partir("Pérez, Juan Carlos") == ("Pérez", "Juan Carlos")
    assert np_.partir("Pérez,Juan") == ("Pérez", "Juan")
    assert np_.partir("  Pérez   Gómez ,   Juan  ") == ("Pérez Gómez", "Juan")
    assert np_.partir("Juan Molina") == ("", "")            # 0 comas: no adivina
    assert np_.partir("A, B, C") == ("", "")                # 2 comas
    assert np_.partir("A,B,C,D") == ("", "")
    assert np_.partir(", Juan") == ("", "")                 # lado vacío
    assert np_.partir("Pérez,") == ("", "")
    assert np_.partir("Pérez,   ") == ("", "")
    assert np_.partir(",") == ("", "")
    assert np_.partir("") == ("", "") and np_.partir(None) == ("", "")
    print("OK  test_partir")


def test_primer_nombre():
    assert np_.primer_nombre("Pérez, Juan Carlos") == "Juan"
    assert np_.primer_nombre("Juan Molina") == "Juan"
    assert np_.primer_nombre("Castro,Claudia") == "Claudia"
    assert np_.primer_nombre("Castro, Claudia") == "Claudia"
    assert np_.primer_nombre("PEREZ") == "PEREZ"
    assert np_.primer_nombre("") == "" and np_.primer_nombre(None) == ""
    assert np_.primer_nombre("   ") == ""
    assert np_.primer_nombre("Pérez,") == ""
    assert np_.primer_nombre(", Juan") == "Juan"
    assert "," not in np_.primer_nombre("A, B, C")
    assert np_.primer_nombre("A, B, C") == "B"
    assert (np_.MAX_APELLIDOS, np_.MAX_NOMBRES, np_.MAX_COMPUESTO) == (100, 100, 200)
    print("OK  test_primer_nombre")


# ================================================================ 2. el setter

def test_regla_a_apellidos_y_nombres():
    cuil = _c()
    _guardar(cuil, apellidos="  Pérez ", nombres=" Juan   Carlos ")
    assert _tres(cuil) == ("Pérez, Juan Carlos", "Pérez", "Juan Carlos")
    # A pesar de un `nombre` que venga también, mandan los dos campos.
    _guardar(cuil, nombre="Otro Nombre", apellidos="Gómez", nombres="Ana")
    assert _tres(cuil) == ("Gómez, Ana", "Gómez", "Ana")
    print("OK  test_regla_a_apellidos_y_nombres")


def test_regla_a_con_un_solo_lado_no_pisa():
    """Con medio nombre no se pisa el que había: la regla (a) pide los dos
    lados (corrección tras el hallazgo QA-2)."""
    cuil = _c()
    _guardar(cuil, nombre="Pérez, Juan")
    _guardar(cuil, apellidos="Gómez")
    assert _tres(cuil) == ("Pérez, Juan", "Pérez", "Juan")
    _guardar(cuil, nombres="Pedro")
    assert _tres(cuil) == ("Pérez, Juan", "Pérez", "Juan")
    # Y en una cuenta sin nombre, medio nombre tampoco se guarda.
    cuil = _c()
    _guardar(cuil, apellidos="Pérez")
    assert _tres(cuil) == ("", "", "")
    print("OK  test_regla_a_con_un_solo_lado_no_pisa")


def test_regla_b_nombre_distinto_con_coma_se_parte():
    cuil = _c()
    _guardar(cuil, nombre="Viejo Nombre")
    assert _tres(cuil) == ("Viejo Nombre", "", "")
    _guardar(cuil, nombre="  Castro, Claudia ")
    assert _tres(cuil) == ("Castro, Claudia", "Castro", "Claudia")
    print("OK  test_regla_b_nombre_distinto_con_coma_se_parte")


def test_regla_b_nombre_distinto_sin_coma_deja_vacios_los_dos():
    cuil = _c()
    _guardar(cuil, apellidos="Pérez", nombres="Juan")
    _guardar(cuil, nombre="Juan Molina")
    assert _tres(cuil) == ("Juan Molina", "", ""), "sin coma clara no se adivina, y se limpia lo anterior"
    cuil = _c()
    _guardar(cuil, nombre="A, B, C")
    assert _tres(cuil) == ("A, B, C", "", "")
    print("OK  test_regla_b_nombre_distinto_sin_coma_deja_vacios_los_dos")


def test_regla_b_nombre_igual_no_toca_nada():
    """Lo guardado es «X, Y» pero con apellidos/nombres a mano distintos del
    corte por la coma: si llega el MISMO `nombre`, no se re-parte."""
    cuil = _c()
    _guardar(cuil, apellidos="Pérez", nombres="Juan")
    with db.get_session() as s:
        p = db.asegurar_cuenta(s, cuil)
        p.apellidos, p.nombres = "CustomA", "CustomN"
        s.add(p); s.commit()
    _guardar(cuil, nombre="Pérez, Juan")
    assert _tres(cuil) == ("Pérez, Juan", "CustomA", "CustomN")
    print("OK  test_regla_b_nombre_igual_no_toca_nada")


def test_regla_c_sin_nada_no_toca():
    cuil = _c()
    _guardar(cuil, apellidos="Pérez", nombres="Juan")
    _guardar(cuil, telefono="3415550000")
    _guardar(cuil, nombre="", apellidos="", nombres="")
    _guardar(cuil, nombre="   ", apellidos="  ", nombres=None)
    _guardar(cuil, nombre=None)
    assert _tres(cuil) == ("Pérez, Juan", "Pérez", "Juan")
    print("OK  test_regla_c_sin_nada_no_toca")


def test_escribir_por_a_y_llegar_el_mismo_compuesto_por_nombre_no_desparta():
    cuil = _c()
    _guardar(cuil, apellidos="De la Fuente", nombres="Ana María")
    _guardar(cuil, nombre="De la Fuente, Ana María")        # alta masiva, XSII...
    assert _tres(cuil) == ("De la Fuente, Ana María", "De la Fuente", "Ana María")
    print("OK  test_escribir_por_a_y_llegar_el_mismo_compuesto_por_nombre_no_desparta")


def test_un_nombre_nuevo_sin_coma_limpia_apellidos_y_nombres():
    cuil = _c()
    _guardar(cuil, apellidos="Pérez", nombres="Juan")
    _guardar(cuil, nombre="Juan Pablo Molina")
    assert _tres(cuil) == ("Juan Pablo Molina", "", "")
    print("OK  test_un_nombre_nuevo_sin_coma_limpia_apellidos_y_nombres")


def test_topes_100_100_200():
    cuil = _c()
    _guardar(cuil, apellidos="a" * 150, nombres="n" * 150)
    n, a, no = _tres(cuil)
    assert len(a) == 100 and len(no) == 100 and len(n) == 200
    assert n == "a" * 100 + ", " + "n" * 98
    cuil = _c()
    _guardar(cuil, nombre="x" * 250)
    assert len(_persona(cuil).nombre) == 200
    print("OK  test_topes_100_100_200")


def test_topes_de_nombre_con_un_lado_de_mas_de_100():
    """`nombre` con 150 caracteres antes de la coma: el setter no tiene que
    guardar apellidos de más de 100 (la columna no tiene límite pero el
    contrato dice 100)."""
    cuil = _c()
    _guardar(cuil, nombre="x" * 150 + ", Ana")
    _, a, no = _tres(cuil)
    assert len(a) <= 100, ("apellidos pasa del tope de 100 al partir `nombre`: %d" % len(a))
    print("OK  test_topes_de_nombre_con_un_lado_de_mas_de_100")


# ============================================================== 3. alta panel

def test_alta_panel_con_apellidos_y_nombres():
    cuil = _c()
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": cuil, "apellidos": "Pérez", "nombres": "Juan Carlos", **DOM},
        follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    assert _tres(cuil) == ("Pérez, Juan Carlos", "Pérez", "Juan Carlos")
    f = _fila(cuil)
    assert (f["nombre"], f["apellidos"], f["nombres"]) == ("Pérez, Juan Carlos", "Pérez", "Juan Carlos")
    print("OK  test_alta_panel_con_apellidos_y_nombres")


def test_alta_panel_solo_nombre_con_coma_se_parte():
    cuil = _c()
    r = admin_uno.post("/admin/trabajador", data={"cuil": cuil, "nombre": "Castro, Claudia", **DOM},
                       follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    assert _tres(cuil) == ("Castro, Claudia", "Castro", "Claudia")
    print("OK  test_alta_panel_solo_nombre_con_coma_se_parte")


def test_alta_panel_solo_nombre_sin_coma_queda_sin_partir():
    cuil = _c()
    r = admin_uno.post("/admin/trabajador", data={"cuil": cuil, "nombre": "Juan Molina", **DOM},
                       follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    assert _tres(cuil) == ("Juan Molina", "", "")
    f = _fila(cuil)
    assert (f["apellidos"], f["nombres"]) == ("", "")
    print("OK  test_alta_panel_solo_nombre_sin_coma_queda_sin_partir")


def test_alta_panel_sin_nada_o_a_medias_es_err_datos_y_no_crea():
    for datos in ({}, {"apellidos": "Pérez"}, {"nombres": "Juan"},
                  {"apellidos": "  ", "nombres": "  ", "nombre": "   "}):
        cuil = _c()
        r = admin_uno.post("/admin/trabajador", data={"cuil": cuil, **DOM, **datos},
                           follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/admin?err=datos#trabajadores", (datos, r.headers)
        assert _trab(cuil) is None and _persona(cuil) is None, datos
    print("OK  test_alta_panel_sin_nada_o_a_medias_es_err_datos_y_no_crea")


def test_alta_panel_apellidos_mas_nombre_sin_nombres_no_pierde_el_nombre():
    """Combinación rara (un cliente viejo + uno nuevo). La validación del
    panel la deja pasar por `nombre`, y el setter, al no tener los dos lados,
    toma `nombre`: no se pierde el nombre de pila (hallazgo QA-2, corregido)."""
    cuil = _c()
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": cuil, "apellidos": "Pérez", "nombre": "Pérez, Juan", **DOM}, follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    n = _persona(cuil).nombre
    assert n == "Pérez, Juan", "se perdió el nombre de pila que sí vino en `nombre`: quedó %r" % n
    print("OK  test_alta_panel_apellidos_mas_nombre_sin_nombres_no_pierde_el_nombre")


def test_edicion_panel_cambia_apellidos_nombres_y_compuesto():
    cuil = _c()
    admin_uno.post("/admin/trabajador", data={"cuil": cuil, "apellidos": "Pérez", "nombres": "Juan", **DOM})
    t = _trab(cuil)
    r = admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "apellidos": "Pérez Gómez", "nombres": "Juan Pablo", **DOM},
        follow_redirects=False)
    assert "err=" not in r.headers["location"], r.headers
    assert _tres(cuil) == ("Pérez Gómez, Juan Pablo", "Pérez Gómez", "Juan Pablo")
    # Una edición sin tocar el nombre (cliente viejo): el compuesto igual no despartá.
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "nombre": "Pérez Gómez, Juan Pablo", **DOM})
    assert _tres(cuil) == ("Pérez Gómez, Juan Pablo", "Pérez Gómez", "Juan Pablo")
    print("OK  test_edicion_panel_cambia_apellidos_nombres_y_compuesto")


def test_edicion_panel_dato_viejo_sin_partir_se_completa():
    """El caso de la migración: «Juan Molina» sin partir; el admin lo abre,
    el formulario trae apellidos/nombres precargados por JS y los guarda."""
    cuil = _c()
    admin_uno.post("/admin/trabajador", data={"cuil": cuil, "nombre": "Juan Molina", **DOM})
    t = _trab(cuil)
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "apellidos": "Molina", "nombres": "Juan", **DOM})
    assert _tres(cuil) == ("Molina, Juan", "Molina", "Juan")
    print("OK  test_edicion_panel_dato_viejo_sin_partir_se_completa")


def test_edicion_panel_cuenta_ajena_no_toca_el_nombre():
    """Persona con clave propia anterior a este padrón: el padrón no responde
    por ella y su nombre no se toca (ni el compuesto ni las dos partes)."""
    cuil = _c()
    with db.get_session() as s:
        db.guardar_datos_personales(s, cuil, apellidos="Propio", nombres="Nombre")
        db.asegurar_cuenta(s, cuil).clave_hash = auth.hashear_clave("clave-larga-123")
        s.commit()
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": cuil, "apellidos": "Del Admin", "nombres": "Otro", **DOM}, follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    with db.get_session() as s:
        assert db.padron_responde_por(s, SID_UNO, cuil) is False, "el caso no quedó armado"
    assert _tres(cuil) == ("Propio, Nombre", "Propio", "Nombre")
    t = _trab(cuil)
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "apellidos": "Editado", "nombres": "Tambien", **DOM})
    assert _tres(cuil) == ("Propio, Nombre", "Propio", "Nombre")
    print("OK  test_edicion_panel_cuenta_ajena_no_toca_el_nombre")


# ================================================================== 4. perfil

def _perfil(cliente, **extra):
    datos = {"calle": "Mitre", "numero": "100", **DOM}
    datos.update(extra)
    return cliente.post("/api/perfil", data=datos)


def test_perfil_con_apellidos_y_nombres():
    cuil = _c()
    _afiliado(cuil, apellidos="Viejo", nombres="Dato")
    r = _perfil(_sesion(cuil), apellidos="Castro", nombres="Claudia Beatriz")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j == {"ok": True, "nombre": "Castro, Claudia Beatriz", "primer_nombre": "Claudia",
                 "apellidos": "Castro", "nombres": "Claudia Beatriz"}, j
    assert _tres(cuil) == ("Castro, Claudia Beatriz", "Castro", "Claudia Beatriz")
    p = db.perfil_trabajador(cuil, SID_UNO)
    assert (p["apellidos"], p["nombres"]) == ("Castro", "Claudia Beatriz")
    print("OK  test_perfil_con_apellidos_y_nombres")


def test_perfil_sin_nombre_alguno_es_400():
    cuil = _c()
    _afiliado(cuil, apellidos="Pérez", nombres="Juan")
    for datos in ({}, {"apellidos": "Pérez"}, {"nombres": "Juan"}, {"apellidos": " ", "nombres": " ", "nombre": " "}):
        r = _perfil(_sesion(cuil), **datos)
        assert r.status_code == 400, (datos, r.status_code, r.text)
        assert r.json()["detail"] == "Completá tus apellidos y tus nombres.", r.json()
    assert _tres(cuil) == ("Pérez, Juan", "Pérez", "Juan"), "el 400 no tocó lo guardado"
    print("OK  test_perfil_sin_nombre_alguno_es_400")


def test_perfil_solo_nombre_compatibilidad():
    cuil = _c()
    _afiliado(cuil, nombre="Viejo Nombre")
    r = _perfil(_sesion(cuil), nombre="Molina, Juan")
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["nombre"], j["primer_nombre"], j["apellidos"], j["nombres"]) == ("Molina, Juan", "Juan", "Molina", "Juan"), j
    r = _perfil(_sesion(cuil), nombre="Juan Molina")
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["nombre"], j["primer_nombre"], j["apellidos"], j["nombres"]) == ("Juan Molina", "Juan", "", ""), j
    print("OK  test_perfil_solo_nombre_compatibilidad")


# ================================================================= 5. registro

def _registro(cuil, **extra):
    datos = {"cuil": cuil, "clave": "secreta", **DOM}
    datos.update(extra)
    return TestClient(main.app).post("/trabajador/registro", data=datos, follow_redirects=False)


def test_registro_con_apellidos_y_nombres():
    cuil = _c()
    _afiliado(cuil, registrado=False, con_clave=False, nombre="Nombre Del Padron")
    r = _registro(cuil, apellidos="Gómez", nombres="Ana María")
    assert r.status_code == 303 and "error=" not in r.headers["location"], r.headers
    assert _trab(cuil).registrado is True
    assert _tres(cuil) == ("Gómez, Ana María", "Gómez", "Ana María")
    print("OK  test_registro_con_apellidos_y_nombres")


def test_registro_con_todo_vacio_no_pisa_el_nombre_del_padron():
    cuil = _c()
    _afiliado(cuil, registrado=False, con_clave=False, apellidos="Padrón", nombres="Bueno")
    r = _registro(cuil)
    assert r.status_code == 303 and "error=" not in r.headers["location"], r.headers
    assert _trab(cuil).registrado is True
    assert _tres(cuil) == ("Padrón, Bueno", "Padrón", "Bueno")
    cuil = _c()
    _afiliado(cuil, registrado=False, con_clave=False, nombre="Juan Molina")
    _registro(cuil, nombre="", apellidos="", nombres="")
    assert _tres(cuil) == ("Juan Molina", "", "")
    print("OK  test_registro_con_todo_vacio_no_pisa_el_nombre_del_padron")


def test_registro_solo_nombre_compatibilidad():
    cuil = _c()
    _afiliado(cuil, registrado=False, con_clave=False, nombre="X")
    _registro(cuil, nombre="Ruiz, Luis")
    assert _tres(cuil) == ("Ruiz, Luis", "Ruiz", "Luis")
    print("OK  test_registro_solo_nombre_compatibilidad")


# ======================================================= 6. dos sindicatos

def test_una_persona_en_dos_sindicatos_comparte_el_nombre():
    cuil = _c()
    for sid, cli in ((SID_UNO, admin_uno), (SID_DOS, admin_dos)):
        with db.get_session() as s:
            s.add(Trabajador(sindicato_id=sid, cuil=cuil)); s.commit()
    _guardar(cuil, apellidos="Pérez", nombres="Juan")
    for sid in (SID_UNO, SID_DOS):
        f = _fila(cuil, sid)
        assert (f["nombre"], f["apellidos"], f["nombres"]) == ("Pérez, Juan", "Pérez", "Juan"), sid
    # Lo corrige el panel de uno (la cuenta aún no tiene clave: responde): lo ve el otro.
    t = _trab(cuil, SID_UNO)
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "apellidos": "Pérez Corregido", "nombres": "Juan", **DOM})
    f2 = _fila(cuil, SID_DOS)
    assert (f2["nombre"], f2["apellidos"]) == ("Pérez Corregido, Juan", "Pérez Corregido")
    print("OK  test_una_persona_en_dos_sindicatos_comparte_el_nombre")


# ================================================================ 7. saludo

def test_saludo_de_la_portada():
    a, b, c3, d = _c(), _c(), _c(), _c()
    _afiliado(a, apellidos="Castro", nombres="Claudia")
    _afiliado(b, nombre="Juan Molina")
    _afiliado(c3, nombre="Castro,Claudia")
    _afiliado(d, nombre="Pérez, Juan Carlos")
    for cuil, esperado in ((a, "Claudia"), (b, "Juan"), (c3, "Claudia"), (d, "Juan")):
        r = _sesion(cuil).get("/app/inicio")
        assert r.status_code == 200, (cuil, r.status_code)
        assert '<div class="hola">Hola, <em>%s</em></div>' % esperado in r.text, (cuil, esperado)
        assert "Hola, <em>Castro,</em>" not in r.text
    print("OK  test_saludo_de_la_portada")


# ============================================================ 8. alta masiva

def test_alta_masiva_sigue_entrando_y_queda_sin_partir():
    cuil, cuil2 = _c(), _c()
    lista = "\n".join([
        f"{cuil}, Ruiz Luis, San Martín, 850, , Rosario, Santa Fe",
        f"{cuil2}, Pérez Ana, , , , Córdoba, Córdoba",
    ])
    r = admin_uno.post("/admin/trabajador/masivo", data={"lista": lista}, follow_redirects=False)
    assert "altas=2" in r.headers["location"], r.headers
    assert _tres(cuil) == ("Ruiz Luis", "", "")
    assert _tres(cuil2) == ("Pérez Ana", "", "")
    print("OK  test_alta_masiva_sigue_entrando_y_queda_sin_partir")


# ================================================================== 9. XSII

def test_xsii_padron_une_apellido_y_nombre_y_la_cuenta_queda_partida():
    from xsii.proyectos.colm3na.asistidas import padron
    import padron_carga
    cuil = _c()
    csv = ("Nro CUIL;Apellido;Nombre;Localidad;Provincia\n"
           f"{cuil};Pérez;Juan Carlos;Rosario;Santa Fe\n").encode("utf-8")
    ley = padron.leer(csv, {})
    assert ley["total"] == 1, ley
    campos = ley["filas"][0][2]
    assert campos["nombre"] == "Pérez, Juan Carlos", campos["nombre"]
    with db.get_session() as s:
        padron_carga.procesar(s, SID_UNO, ley["filas"], None, ensayo=False)
        s.commit()
    assert _tres(cuil) == ("Pérez, Juan Carlos", "Pérez", "Juan Carlos")
    print("OK  test_xsii_padron_une_apellido_y_nombre_y_la_cuenta_queda_partida")


# =========================================================== 10. afiliación

def test_afiliacion_aceptada_guarda_apellidos_y_nombres():
    """Barato: `afil_aceptar` llama al setter con `apellidos=sol.apellido,
    nombres=sol.nombre`; se verifica por el mismo camino del setter con los
    datos de una solicitud (el recorrido completo lo cubre
    `test_afiliacion_online_rutas.py`, que ahora espera «Pérez, Juan Pablo»)."""
    cuil = _c()
    _guardar(cuil, apellidos="Pérez", nombres="Juan Pablo")
    assert _tres(cuil) == ("Pérez, Juan Pablo", "Pérez", "Juan Pablo")
    print("OK  test_afiliacion_aceptada_guarda_apellidos_y_nombres")


# ================================================================== 11. HTML

def test_admin_trae_los_inputs_nuevos_y_no_el_viejo():
    html = admin_uno.get("/admin").text
    assert 'name="apellidos"' in html and 'name="nombres"' in html
    assert 'id="trab-apellidos"' in html and 'id="trab-nombres"' in html
    assert 'id="trab-nombre"' not in html and 'name="nombre" id="trab-nombre"' not in html
    assert 'id="trab-nombre-aviso"' in html and "sugerirApellidosNombres" in html
    print("OK  test_admin_trae_los_inputs_nuevos_y_no_el_viejo")


def test_el_json_del_boton_editar_trae_apellidos_y_nombres():
    import html as _html
    import json
    cuil, viejo = _c(), _c()
    admin_uno.post("/admin/trabajador", data={"cuil": cuil, "apellidos": "Zeta", "nombres": "Ana", **DOM})
    admin_uno.post("/admin/trabajador", data={"cuil": viejo, "nombre": "Juan Molina", **DOM})
    for c_, esperado in ((cuil, ("Zeta, Ana", "Zeta", "Ana")), (viejo, ("Juan Molina", "", ""))):
        j = admin_uno.get("/admin/trabajadores/lista", params={"cuil": c_}).json()
        assert j["total"] == 1
        m = re.search(r"editarTrab\((\{.*?\})\)'>Editar", j["html"], re.S)
        assert m, j["html"][:500]
        datos = json.loads(_html.unescape(m.group(1)))
        assert (datos["nombre"], datos["apellidos"], datos["nombres"]) == esperado, datos
    print("OK  test_el_json_del_boton_editar_trae_apellidos_y_nombres")


def test_ingresar_trae_los_dos_inputs_required():
    html = TestClient(main.app).get("/ingresar").text
    assert 'name="apellidos" required' in html and 'name="nombres" required' in html
    assert 'name="nombre" required' not in html
    print("OK  test_ingresar_trae_los_dos_inputs_required")


def test_la_portada_trae_pf_apellidos_y_pf_nombres():
    cuil = _c()
    _afiliado(cuil, apellidos="Castro", nombres="Claudia")
    html = _sesion(cuil).get("/app/inicio").text
    assert 'id="pf-apellidos"' in html and 'id="pf-nombres"' in html and 'id="pf-nombre-aviso"' in html
    assert 'value="Castro"' in html and 'value="Claudia"' in html
    assert 'id="pf-nombre"' not in html
    print("OK  test_la_portada_trae_pf_apellidos_y_pf_nombres")


# ============================================================== 12. seguridad

XSS = "<script>alert(1)</script>"


def test_script_en_apellidos_sale_escapado():
    cuil = _c()
    _afiliado(cuil, apellidos=XSS, nombres="Ana")
    admin_uno.post("/admin/trabajador", data={"cuil": _c(), "apellidos": XSS, "nombres": "Bea", **DOM})
    admin_html = admin_uno.get("/admin").text
    assert XSS not in admin_html, "GET /admin dejó el <script> sin escapar"
    lista = admin_uno.get("/admin/trabajadores/lista", params={"nombre": "alert"}).json()
    assert XSS not in lista["html"], "la lista del padrón dejó el <script> sin escapar"
    portada = _sesion(cuil).get("/app/inicio").text
    assert XSS not in portada, "la portada dejó el <script> sin escapar"
    # Y el compuesto como saludo tampoco.
    cuil2 = _c()
    _afiliado(cuil2, apellidos="X", nombres=XSS)
    assert XSS not in _sesion(cuil2).get("/app/inicio").text
    print("OK  test_script_en_apellidos_sale_escapado")


# ============================================================== 13. búsqueda

def test_buscar_perez_encuentra_a_perez_juan():
    cuil = _c()
    admin_uno.post("/admin/trabajador", data={"cuil": cuil, "apellidos": "Pérez", "nombres": "Juan", **DOM})
    with db.get_session() as s:
        p = db.pagina_del_padron(s, SID_UNO, None, nombre="perez")
    assert cuil in [f["cuil"] for f in p["filas"]]
    j = admin_uno.get("/admin/trabajadores/lista", params={"nombre": "perez juan"}).json()
    assert j["total"] >= 1 and cuil in j["html"].replace("-", "") or "Pérez" in j["html"], j["total"]
    print("OK  test_buscar_perez_encuentra_a_perez_juan")


# ========================================================= 14. la migración

REV_ANTES, REV_NUEVA = "e3f5a7b9c1d4", "b4d6f8a0c2e5"
_NOMBRE_BASE = f"zz_qa_nombres_{os.getpid()}_{uuid.uuid4().hex[:6]}"


def _url_con_base(url, base):
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + base, p.query, p.fragment))


def _alembic(url, *args):
    return subprocess.run([sys.executable, "-m", "alembic", *args],
                          env={**os.environ, "DATABASE_URL": url},
                          capture_output=True, text=True, timeout=300)


def _relleno(tipo):
    t = tipo.lower()
    if "int" in t or "numeric" in t or "double" in t or "real" in t:
        return 0
    if "bool" in t:
        return False
    if "timestamp" in t or "date" in t:
        return "2026-01-01"
    if "json" in t:
        return "{}"
    return ""


def _insertar(c, tabla, **vals):
    """INSERT rellenando las columnas NOT NULL sin default con un valor neutro."""
    cols = c.execute(
        "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name=%s", (tabla,)).fetchall()
    datos = dict(vals)
    for nombre, tipo, nulo, default in cols:
        if nombre not in datos and nulo == "NO" and default is None:
            datos[nombre] = _relleno(tipo)
    claves = list(datos)
    c.execute('INSERT INTO "%s" (%s) VALUES (%s)' % (
        tabla, ",".join('"%s"' % k for k in claves), ",".join(["%s"] * len(claves))),
        [datos[k] for k in claves])


CASOS = [  # (cuil, nombre antes, apellidos esperados, nombres esperados, nombre esperado)
    ("20000000011", "Castro, Claudia", "Castro", "Claudia", "Castro, Claudia"),
    ("20000000012", "Juan Molina", "", "", "Juan Molina"),
    ("20000000013", "DE LA FUENTE,   ANA  MARÍA", "DE LA FUENTE", "ANA MARÍA", "DE LA FUENTE,   ANA  MARÍA"),
    ("20000000014", "A, B, C", "", "", "A, B, C"),
    ("20000000015", ", Juan", "", "", ", Juan"),
    ("20000000016", "Pérez,", "", "", "Pérez,"),
    ("20000000017", "", "", "", ""),
    ("20000000018", "x" * 150 + ", Ana", "x" * 100, "Ana", "x" * 150 + ", Ana"),
    # solicitud ACEPTADA que coincide exacto con «nombre apellido»
    ("20000000019", "Juan Pablo Pérez", "Pérez", "Juan Pablo", "Pérez, Juan Pablo"),
    # solicitud aceptada que NO coincide (el nombre se editó): no se toca
    ("20000000020", "Otro Nombre Distinto", "", "", "Otro Nombre Distinto"),
    # solicitud NO aceptada (pendiente) que coincide: no se toca
    ("20000000021", "Ana Pendiente Gómez", "", "", "Ana Pendiente Gómez"),
]


def _leer_cuentas(c):
    return {cu: (n, a, no) for cu, n, a, no in c.execute(
        "SELECT cuil, nombre, apellidos, nombres FROM cuentatrabajador").fetchall()}


def test_migracion_de_datos_en_base_descartable():
    import psycopg
    base_url = str(db.engine.url.render_as_string(hide_password=False))
    admin_url = _url_con_base(base_url, "postgres").replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(admin_url, autocommit=True) as c:
            c.execute(f'CREATE DATABASE "{_NOMBRE_BASE}"')
    except Exception as e:                                  # sin permiso o sin servidor
        pytest.skip("no se pudo crear la base descartable: %s" % e)
    url = _url_con_base(base_url, _NOMBRE_BASE)
    dsn = url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        r = _alembic(url, "upgrade", REV_ANTES)
        assert r.returncode == 0, r.stderr[-1500:]
        with psycopg.connect(dsn, autocommit=True) as c:
            cols = {x[0] for x in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='cuentatrabajador'")}
            assert "apellidos" not in cols and "nombres" not in cols
            for cuil, nombre, *_ in CASOS:
                _insertar(c, "cuentatrabajador", cuil=cuil, nombre=nombre, clave_hash="")
            _insertar(c, "sindicato", id=1, nombre="QA", slug="qa")
            for cu, no, ap, es in (("20000000019", "Juan Pablo", "Pérez", "aceptada"),
                                   ("20000000020", "Luis", "Ruiz", "aceptada"),
                                   ("20000000021", "Ana Pendiente", "Gómez", "pendiente")):
                _insertar(c, "solicitudafiliacion", sindicato_id=1, cuil=cu, nombre=no,
                          apellido=ap, estado=es)
        r = _alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stderr[-1500:]
        with psycopg.connect(dsn, autocommit=True) as c:
            hoy = _leer_cuentas(c)
            for cuil, _antes, ape, nom, comp in CASOS:
                assert hoy[cuil] == (comp, ape, nom), (cuil, hoy[cuil], (comp, ape, nom))
            # el default '' se quedó en la base
            d = c.execute("SELECT column_default FROM information_schema.columns "
                          "WHERE table_name='cuentatrabajador' AND column_name IN ('apellidos','nombres')").fetchall()
            assert all("''" in (x[0] or "") for x in d), d
        # idempotente
        r = _alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stderr[-1500:]
        with psycopg.connect(dsn, autocommit=True) as c:
            assert _leer_cuentas(c) == hoy
        # downgrade -1 y de nuevo a head
        r = _alembic(url, "downgrade", "-1")
        assert r.returncode == 0, r.stderr[-1500:]
        with psycopg.connect(dsn, autocommit=True) as c:
            cols = {x[0] for x in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='cuentatrabajador'")}
            assert "apellidos" not in cols and "nombres" not in cols
            asi = {cu: n for cu, n, *_ in c.execute("SELECT cuil, nombre FROM cuentatrabajador").fetchall()}
            assert asi["20000000019"] == "Pérez, Juan Pablo", "el nombre de la solicitud aceptada se conserva"
        r = _alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stderr[-1500:]
        with psycopg.connect(dsn, autocommit=True) as c:
            despues = _leer_cuentas(c)
            for cuil, _antes, ape, nom, comp in CASOS:
                # tras el round trip la solicitud 19 ya está «Apellido, Nombre»: se parte por la coma
                if cuil == "20000000019":
                    assert despues[cuil] == ("Pérez, Juan Pablo", "Pérez", "Juan Pablo")
                else:
                    assert despues[cuil] == (comp, ape, nom), (cuil, despues[cuil])
    finally:
        with psycopg.connect(admin_url, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS "{_NOMBRE_BASE}" WITH (FORCE)')
    print("OK  test_migracion_de_datos_en_base_descartable")
