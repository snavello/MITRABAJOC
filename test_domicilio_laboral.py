"""Domicilio laboral OPCIONAL del afiliado (Trabajador 0.66.01, Admin 0.83.01).

Es del EMPADRONAMIENTO (`Trabajador.lab_*`), no de la persona
(`CuentaTrabajador`): un gremio puede conocer el lugar de trabajo y otro no.
Entra por dos puertas -- el alta/edición del panel y el perfil del afiliado --
y NO por el registro. Todo vacío = sin domicilio laboral; con algún campo
cargado, provincia y localidad son obligatorias.

Correr con: .venv/Scripts/python.exe -m pytest test_domicilio_laboral.py -q
"""
import auth
import cuit
import db
import geo
import main
from db import Sindicato, UsuarioSindicato, Trabajador, CuentaTrabajador
from fastapi.testclient import TestClient
from sqlmodel import select

db.crear_tablas()


def _c(semilla):
    return cuit.corregir(semilla)


CLAVE_ADMIN = "admin-demo"
CLAVE_TRAB = "trab-demo"
DOM = {"provincia": "Santa Fe", "localidad": "Rosario"}
LAB = {"lab_calle": "Av. Pellegrini", "lab_numero": "1500", "lab_piso_depto": "3B",
       "lab_localidad": "Rosario", "lab_provincia": "Santa Fe", "lab_codigo_postal": "2000"}
VACIO = {c: "" for c in geo.CAMPOS_DOMICILIO_LABORAL}

with db.get_session() as s:
    uno = Sindicato(nombre="Gremio Lab Uno", slug="lab-uno", color_base="#101b2c")
    dos = Sindicato(nombre="Gremio Lab Dos", slug="lab-dos", color_base="#0d2027")
    s.add(uno); s.add(dos); s.commit(); s.refresh(uno); s.refresh(dos)
    SID_UNO, SID_DOS = uno.id, dos.id
    for sid, usuario in ((SID_UNO, "20111111110"), (SID_DOS, "20222222220")):
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=usuario, nombre="Admin",
                               clave_hash=auth.hashear_clave(CLAVE_ADMIN),
                               debe_cambiar_clave=False, es_super_admin=True))
    # Afiliado con clave, empadronado en los DOS sindicatos y registrado en ambos.
    for sid in (SID_UNO, SID_DOS):
        s.add(Trabajador(sindicato_id=sid, cuil="20666666664", registrado=True))
    db.guardar_datos_personales(s, "20666666664", nombre="Doble Gremio",
                                domicilio=geo.campos_para_guardar(
                                    {"calle": "Mitre", "numero": "100",
                                     "localidad": "Rafaela", "provincia": "Santa Fe"},
                                    precision="sin_geo"))
    db.asegurar_cuenta(s, "20666666664").clave_hash = auth.hashear_clave(CLAVE_TRAB)
    s.commit()

admin_uno = TestClient(main.app)
admin_uno.post("/admin/login", data={"usuario": "20111111110", "clave": CLAVE_ADMIN})
admin_dos = TestClient(main.app)
admin_dos.post("/admin/login", data={"usuario": "20222222220", "clave": CLAVE_ADMIN})


def _trab(cuil, sid=SID_UNO):
    with db.get_session() as s:
        return s.exec(select(Trabajador).where(
            Trabajador.sindicato_id == sid, Trabajador.cuil == cuil)).first()


def _lab(cuil, sid=SID_UNO):
    t = _trab(cuil, sid)
    return {c: getattr(t, c) for c in geo.CAMPOS_DOMICILIO_LABORAL}


def _persona(cuil):
    with db.get_session() as s:
        return s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()


def _fila(cuil, sid=SID_UNO):
    with db.get_session() as s:
        return next(f for f in db.padron_del_sindicato(s, sid) if f["cuil"] == cuil)


def _sesion(cuil, sid):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil))
    c.cookies.set("cuil_trab", cuil)
    c.cookies.set("sind_elegido", str(sid))
    return c


def _perfil(cliente, **extra):
    datos = {"nombre": "Doble Gremio", "calle": "Mitre", "numero": "100",
             "localidad": "Rafaela", "provincia": "Santa Fe"}
    datos.update(extra)
    return cliente.post("/api/perfil", data=datos)


# ------------------------------------------------------------ geo puro

def test_todo_vacio_es_valido():
    assert geo.faltan_domicilio_laboral({}) == []
    assert geo.faltan_domicilio_laboral(None) == []
    assert geo.faltan_domicilio_laboral(VACIO) == []
    assert geo.faltan_domicilio_laboral({"lab_calle": "   ", "lab_provincia": " "}) == []
    print("OK  test_todo_vacio_es_valido")


def test_un_campo_solo_exige_provincia_y_localidad():
    assert geo.faltan_domicilio_laboral({"lab_calle": "Mitre"}) == ["provincia", "localidad"]
    assert geo.faltan_domicilio_laboral({"lab_codigo_postal": "2000"}) == ["provincia", "localidad"]
    assert geo.faltan_domicilio_laboral({"lab_provincia": "Santa Fe"}) == ["localidad"]
    assert geo.faltan_domicilio_laboral({"lab_localidad": "Rosario"}) == ["provincia"]
    assert geo.faltan_domicilio_laboral(
        {"lab_provincia": "Santa Fe", "lab_localidad": "Rosario"}) == []
    assert geo.faltan_domicilio_laboral(LAB) == []
    print("OK  test_un_campo_solo_exige_provincia_y_localidad")


def test_topes_y_recorte():
    n = geo.normalizar_domicilio_laboral({
        "lab_calle": "  " + "c" * 300 + "  ", "lab_numero": "9" * 50,
        "lab_piso_depto": "p" * 100, "lab_localidad": "l" * 500,
        "lab_provincia": "p" * 100, "lab_codigo_postal": "1" * 40, "otro": "x"})
    assert set(n) == set(geo.CAMPOS_DOMICILIO_LABORAL), "solo las seis claves"
    assert len(n["lab_calle"]) == 200 and len(n["lab_numero"]) == 20
    assert len(n["lab_piso_depto"]) == 40 and len(n["lab_localidad"]) == 120
    assert len(n["lab_provincia"]) == 60 and len(n["lab_codigo_postal"]) == 12
    assert geo.normalizar_domicilio_laboral({"lab_calle": " Mitre "})["lab_calle"] == "Mitre"
    assert geo.normalizar_domicilio_laboral(None) == VACIO
    print("OK  test_topes_y_recorte")


def test_el_texto_armado():
    assert geo.direccion_laboral_texto(VACIO) == ""
    assert geo.direccion_laboral_texto({"lab_localidad": "Rosario", "lab_provincia": "Santa Fe"}) \
        == "Rosario, Santa Fe"
    texto = geo.direccion_laboral_texto(LAB)
    assert texto.startswith("Av. Pellegrini 1500") and "Rosario" in texto and "Santa Fe" in texto, texto
    print("OK  test_el_texto_armado")


# ------------------------------------------------------- alta del panel

def test_alta_con_domicilio_laboral_se_guarda_y_sale_en_la_fila():
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000010"), "nombre": "Con Lab", **DOM, **LAB}, follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    assert _lab(_c("20100000010")) == LAB
    fila = _fila(_c("20100000010"))
    for c, v in LAB.items():
        assert fila[c] == v, c
    assert fila["lab_direccion_texto"] == geo.direccion_laboral_texto(LAB)
    # No es un dato de la persona
    assert not hasattr(_persona(_c("20100000010")), "lab_calle")
    print("OK  test_alta_con_domicilio_laboral_se_guarda_y_sale_en_la_fila")


def test_alta_sin_domicilio_laboral_queda_vacio_y_funciona():
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000029"), "nombre": "Sin Lab", **DOM}, follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    assert _lab(_c("20100000029")) == VACIO
    assert _fila(_c("20100000029"))["lab_direccion_texto"] == ""
    assert _persona(_c("20100000029")).localidad == "Rosario"
    print("OK  test_alta_sin_domicilio_laboral_queda_vacio_y_funciona")


def test_alta_con_un_campo_y_sin_provincia_o_localidad_no_guarda_nada():
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000037"), "nombre": "Lab Incompleto", **DOM, "lab_calle": "Mitre"},
        follow_redirects=False)
    assert r.status_code == 303
    d = r.headers["location"]
    assert d.startswith("/admin?err=domiciliolaboral&faltan=") and d.endswith("#trabajadores"), d
    assert "provincia" in d and "localidad" in d, d
    assert _trab(_c("20100000037")) is None and _persona(_c("20100000037")) is None
    # Solo falta la localidad
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000037"), "nombre": "Lab Incompleto", **DOM,
        "lab_provincia": "Santa Fe"}, follow_redirects=False)
    d = r.headers["location"]
    assert "err=domiciliolaboral" in d and "localidad" in d and "provincia" not in d.split("faltan=")[1], d
    assert _trab(_c("20100000037")) is None
    print("OK  test_alta_con_un_campo_y_sin_provincia_o_localidad_no_guarda_nada")


def test_edicion_con_laboral_incompleto_no_guarda_nada():
    admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000045"), "nombre": "Editable", **DOM, **LAB})
    t = _trab(_c("20100000045"))
    r = admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": t.cuil, "nombre": "Nombre Nuevo", **DOM,
        **{**LAB, "lab_provincia": ""}}, follow_redirects=False)
    assert "err=domiciliolaboral" in r.headers["location"], r.headers
    assert _lab(_c("20100000045")) == LAB, "quedó como estaba"
    assert _persona(_c("20100000045")).nombre == "Editable", "tampoco se tocó lo personal"
    print("OK  test_edicion_con_laboral_incompleto_no_guarda_nada")


def test_edicion_cambia_un_campo_y_vaciar_todos_los_borra():
    admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000053"), "nombre": "Editable", **DOM, **LAB})
    t = _trab(_c("20100000053"))
    r = admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": t.cuil, "nombre": "Editable", **DOM,
        **{**LAB, "lab_numero": "1600"}}, follow_redirects=False)
    assert "err=" not in r.headers["location"], r.headers
    assert _lab(_c("20100000053")) == {**LAB, "lab_numero": "1600"}
    r = admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": t.cuil, "nombre": "Editable", **DOM, **VACIO},
        follow_redirects=False)
    assert "err=" not in r.headers["location"], r.headers
    assert _lab(_c("20100000053")) == VACIO, "vaciar todos lo borra"
    assert _fila(_c("20100000053"))["lab_direccion_texto"] == ""
    print("OK  test_edicion_cambia_un_campo_y_vaciar_todos_los_borra")


def test_cuenta_ajena_el_laboral_se_guarda_y_lo_personal_no():
    """Persona con clave creada ANTES de estar en este padrón: el padrón no
    responde por ella, pero el domicilio laboral es del empadronamiento."""
    cuil = _c("20100000061")
    with db.get_session() as s:
        db.guardar_datos_personales(s, cuil, nombre="Nombre Propio")
        db.asegurar_cuenta(s, cuil).clave_hash = auth.hashear_clave("clave-larga-123")
        s.commit()
    # Alta: se crea el empadronamiento (no registrado) con una cuenta ajena.
    r = admin_uno.post("/admin/trabajador", data={
        "cuil": cuil, "nombre": "Nombre Del Admin", **DOM, **LAB}, follow_redirects=False)
    assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
    with db.get_session() as s:
        assert db.padron_responde_por(s, SID_UNO, cuil) is False, "el caso no quedó armado"
    assert _lab(cuil) == LAB, "el laboral se guarda en el alta aunque no responda"
    assert _persona(cuil).nombre == "Nombre Propio"
    # Edición: cambia el laboral, lo personal sigue sin tocarse.
    t = _trab(cuil)
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "nombre": "Otro Nombre", **DOM,
        **{**LAB, "lab_calle": "San Lorenzo"}})
    assert _lab(cuil)["lab_calle"] == "San Lorenzo"
    assert _persona(cuil).nombre == "Nombre Propio" and _persona(cuil).localidad != "Rosario"
    # Y vaciar también borra.
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": cuil, "nombre": "Otro Nombre", **DOM, **VACIO})
    assert _lab(cuil) == VACIO
    print("OK  test_cuenta_ajena_el_laboral_se_guarda_y_lo_personal_no")


# ------------------------------------------------------ perfil del afiliado

def test_perfil_guarda_y_borra_al_vaciar():
    c = _sesion("20666666664", SID_UNO)
    r = _perfil(c, **LAB)
    assert r.status_code == 200, r.text
    assert _lab("20666666664", SID_UNO) == LAB
    perfil = db.perfil_trabajador("20666666664", SID_UNO)
    assert perfil["lab_calle"] == "Av. Pellegrini"
    assert perfil["lab_direccion_texto"] == geo.direccion_laboral_texto(LAB)
    r = _perfil(c)  # sin lab_*: vacío borra
    assert r.status_code == 200, r.text
    assert _lab("20666666664", SID_UNO) == VACIO
    assert db.perfil_trabajador("20666666664", SID_UNO)["lab_direccion_texto"] == ""
    print("OK  test_perfil_guarda_y_borra_al_vaciar")


def test_perfil_400_si_falta_provincia_o_localidad():
    c = _sesion("20666666664", SID_UNO)
    _perfil(c, **LAB)
    r = _perfil(c, lab_calle="Mitre", lab_localidad="Rosario")
    assert r.status_code == 400
    assert r.json()["detail"] == "Al domicilio laboral le falta la provincia.", r.json()
    r = _perfil(c, lab_calle="Mitre")
    assert r.status_code == 400
    assert r.json()["detail"] == "Al domicilio laboral le faltan la provincia y la localidad.", r.json()
    r = _perfil(c, lab_calle="Mitre", lab_provincia="Santa Fe")
    assert r.status_code == 400
    assert r.json()["detail"] == "Al domicilio laboral le falta la localidad.", r.json()
    assert _lab("20666666664", SID_UNO) == LAB, "el 400 no tocó lo guardado"
    _perfil(c)
    print("OK  test_perfil_400_si_falta_provincia_o_localidad")


def test_perfil_no_pisa_el_domicilio_personal():
    c = _sesion("20666666664", SID_UNO)
    r = _perfil(c, **{**LAB, "lab_calle": "Solo Laboral"})
    assert r.status_code == 200, r.text
    p = _persona("20666666664")
    assert (p.calle, p.numero, p.localidad, p.provincia) == ("Mitre", "100", "Rafaela", "Santa Fe")
    assert _lab("20666666664")["lab_calle"] == "Solo Laboral"
    _perfil(c)
    print("OK  test_perfil_no_pisa_el_domicilio_personal")


def test_personal_y_laboral_no_se_mezclan_desde_el_panel():
    admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000070"), "nombre": "Mezcla", **DOM, "calle": "Personal", "numero": "1", **LAB})
    p = _persona(_c("20100000070"))
    assert p.calle == "Personal" and p.numero == "1"
    assert _lab(_c("20100000070"))["lab_calle"] == "Av. Pellegrini"
    t = _trab(_c("20100000070"))
    # Cambiar solo lo personal no toca lo laboral
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": t.cuil, "nombre": "Mezcla", **DOM, "calle": "Personal Nueva", **LAB})
    assert _persona(_c("20100000070")).calle == "Personal Nueva" and _lab(_c("20100000070")) == LAB
    # Cambiar solo lo laboral no toca lo personal
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": t.cuil, "nombre": "Mezcla", **DOM, "calle": "Personal Nueva",
        **{**LAB, "lab_calle": "Laboral Nueva"}})
    assert _persona(_c("20100000070")).calle == "Personal Nueva"
    assert _lab(_c("20100000070"))["lab_calle"] == "Laboral Nueva"
    print("OK  test_personal_y_laboral_no_se_mezclan_desde_el_panel")


# ------------------------------------------------------------ aislamiento

def test_cada_sindicato_tiene_su_domicilio_laboral():
    uno = _sesion("20666666664", SID_UNO)
    dos = _sesion("20666666664", SID_DOS)
    assert _perfil(uno, **{**LAB, "lab_calle": "Calle Uno"}).status_code == 200
    assert _lab("20666666664", SID_DOS) == VACIO, "el perfil en uno no toca a dos"
    assert _perfil(dos, **{**LAB, "lab_calle": "Calle Dos", "lab_localidad": "Córdoba",
                           "lab_provincia": "Córdoba"}).status_code == 200
    assert _lab("20666666664", SID_UNO)["lab_calle"] == "Calle Uno"
    assert _lab("20666666664", SID_DOS)["lab_calle"] == "Calle Dos"
    assert _lab("20666666664", SID_DOS)["lab_provincia"] == "Córdoba"
    # El panel de uno edita y no cambia el de dos.
    t = _trab("20666666664", SID_UNO)
    admin_uno.post("/admin/trabajador", data={
        "id": t.id, "cuil": t.cuil, "nombre": "Doble Gremio", **DOM,
        **{**LAB, "lab_calle": "Panel Uno"}})
    assert _lab("20666666664", SID_UNO)["lab_calle"] == "Panel Uno"
    assert _lab("20666666664", SID_DOS)["lab_calle"] == "Calle Dos"
    # Y el perfil en dos que vacía no borra el de uno.
    assert _perfil(dos).status_code == 200
    assert _lab("20666666664", SID_DOS) == VACIO
    assert _lab("20666666664", SID_UNO)["lab_calle"] == "Panel Uno"
    # El admin de dos ve su fila, no la de uno.
    assert _fila("20666666664", SID_DOS)["lab_calle"] == ""
    assert _fila("20666666664", SID_UNO)["lab_calle"] == "Panel Uno"
    print("OK  test_cada_sindicato_tiene_su_domicilio_laboral")


# ------------------------------------------------------------- pantallas

def test_el_panel_trae_los_inputs_y_el_json_de_editar():
    html = admin_uno.get("/admin").text
    for c in geo.CAMPOS_DOMICILIO_LABORAL:
        assert f'name="{c}"' in html, c
        assert '"%s":' % c in html, f"el botón Editar lleva {c}"
    for ident in ("calle", "numero", "piso-depto", "localidad", "provincia", "codigo-postal"):
        assert f'id="trab-lab-{ident}"' in html, ident
    print("OK  test_el_panel_trae_los_inputs_y_el_json_de_editar")


def test_la_portada_del_trabajador_trae_el_bloque_y_lo_precarga():
    c = _sesion("20666666664", SID_UNO)
    _perfil(c, **{**LAB, "lab_calle": "Precargada"})
    html = c.get("/app/inicio").text
    for ident in ("calle", "numero", "piso-depto", "localidad", "provincia", "codigo-postal"):
        assert f'id="pf-lab-{ident}"' in html, ident
    assert 'value="Precargada"' in html
    _perfil(c)
    print("OK  test_la_portada_del_trabajador_trae_el_bloque_y_lo_precarga")


def test_el_registro_no_trae_el_domicilio_laboral():
    html = TestClient(main.app).get("/ingresar").text
    assert "lab_" not in html and "pf-lab" not in html
    print("OK  test_el_registro_no_trae_el_domicilio_laboral")


def test_el_aviso_de_domicilio_laboral_se_ve():
    html = admin_uno.get("/admin?err=domiciliolaboral&faltan=provincia").text
    assert "al domicilio laboral le falta: provincia" in html
    print("OK  test_el_aviso_de_domicilio_laboral_se_ve")


# ------------------------------------------------------------- seguridad

def test_un_script_en_lab_calle_sale_escapado():
    admin_uno.post("/admin/trabajador", data={
        "cuil": _c("20100000088"), "nombre": "Xss", **DOM,
        **{**LAB, "lab_calle": "<script>alert(1)</script>"}})
    assert _lab(_c("20100000088"))["lab_calle"] == "<script>alert(1)</script>"
    html = admin_uno.get("/admin").text
    assert "<script>alert(1)</script>" not in html, "sin escapar en el panel"
    print("OK  test_un_script_en_lab_calle_sale_escapado")


def test_perfil_sin_sesion_es_403():
    r = TestClient(main.app).post("/api/perfil", data={"nombre": "X", **DOM, **LAB})
    assert r.status_code == 403, r.status_code
    print("OK  test_perfil_sin_sesion_es_403")
