"""Módulo Eventos (PLAN_EVENTOS.md), las rutas: el panel con su alcance, la app del
afiliado, el padrón propio, la puerta, el ticket con el modelo elegido, el
webhook por sindicato y las credenciales de MercadoPago en plataforma. Con
MP_MOCK o con la red simulada: nada sale a internet.

Correr con: python -m pytest test_eventos_rutas.py -q
"""
import io
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ["PLATAFORMA_PASSWORD"] = "test-plataforma"

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

import auth
import db
import fechas
import main
import mercadopago
import secretos
import ticket_modelos
from db import CuentaTrabajador, FiestaEvento, FiestaReserva, Seccional, Sindicato, Trabajador, UsuarioSindicato
from modulos import MODULOS

db.crear_tablas()

CLAVE_CIFRADO = secretos.generar_clave()
GENERAL, LOCAL, SIN_PERMISOS = "20111111112", "20555555556", "27222222228"
ANA, BETO, CORA = "20300000001", "20300000002", "20300000003"
TOKEN_MP, SECRETO_MP = "TEST-token-del-sindicato", "secreto-webhook-del-sindicato"


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    for v in ("MP_ACCESS_TOKEN", "MP_WEBHOOK_SECRET", "MP_MOCK"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("SECRETOS_CLAVE", CLAVE_CIFRADO)


def _sindicato(nombre, modulos):
    with db.get_session() as s:
        sind = Sindicato(nombre=nombre, slug=nombre.lower().replace(" ", "-"), color_base="#0f2240",
                         modulos_habilitados=list(modulos))
        s.add(sind)
        s.commit()
        s.refresh(sind)
        return sind.id


SID = _sindicato("Sindicato Eventos Rutas", MODULOS.keys())
SID_SIN_MODULO = _sindicato("Sindicato Sin Eventos", [m for m in MODULOS if m != "eventos"])
SID_OTRO = _sindicato("Sindicato Eventos Otro", MODULOS.keys())
with db.get_session() as _s:
    _ros, _cba = Seccional(sindicato_id=SID, nombre="Rosario"), Seccional(sindicato_id=SID, nombre="Córdoba")
    _s.add(_ros)
    _s.add(_cba)
    _s.commit()
    _s.refresh(_ros)
    _s.refresh(_cba)
    ROS, CBA = _ros.id, _cba.id
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=GENERAL, cuil=GENERAL, nombre="General",
                            clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=LOCAL, cuil=LOCAL, nombre="Local Rosario",
                            clave_hash=auth.hashear_clave("loc"), debe_cambiar_clave=False,
                            es_admin_seccional=True, seccional_id=ROS))
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=SIN_PERMISOS, cuil=SIN_PERMISOS, nombre="Sin permisos",
                            clave_hash=auth.hashear_clave("sin"), debe_cambiar_clave=False))
    _s.add(UsuarioSindicato(sindicato_id=SID_SIN_MODULO, usuario="20999999994", cuil="20999999994",
                            nombre="Sin módulo", clave_hash=auth.hashear_clave("mod"),
                            debe_cambiar_clave=False, es_super_admin=True))
    _s.add(UsuarioSindicato(sindicato_id=SID_OTRO, usuario="20888888889", cuil="20888888889",
                            nombre="Otro sindicato", clave_hash=auth.hashear_clave("otr"),
                            debe_cambiar_clave=False, es_super_admin=True))
    for cuil, nombre, sec, sid in ((ANA, "Ana Rosario", ROS, SID), (BETO, "Beto Córdoba", CBA, SID),
                                   (CORA, "Cora Sin Módulo", None, SID_SIN_MODULO)):
        _s.add(Trabajador(sindicato_id=sid, cuil=cuil, seccional_id=sec, activo=True, registrado=True))
        db.asegurar_cuenta(_s, cuil).nombre = nombre
    _s.commit()
with db.get_session() as _s:
    os.environ["SECRETOS_CLAVE"] = CLAVE_CIFRADO
    db.eventos_guardar_mp(_s, SID, TOKEN_MP, SECRETO_MP, "equipo")
    db.eventos_guardar_mp(_s, SID_OTRO, "TEST-otro", "secreto-otro", "equipo")


def _futuro(dias=5):
    return (fechas.ahora() + timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M")


def _panel(usuario, clave):
    c = TestClient(main.app)
    r = c.post("/admin/login", data={"usuario": usuario, "clave": clave})
    assert r.status_code in (200, 303), r.text
    return c


def _afiliado(cuil):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil))
    return c


def _plataforma(nominal=True):
    c = TestClient(main.app)
    uid, usuario = 0, "generico"
    if nominal:
        with db.get_session() as s:
            usuario = f"eq{os.urandom(3).hex()}"
            u = db.UsuarioPlataforma(usuario=usuario, nombre="Equipo", clave_hash=auth.hashear_clave("x" * 12),
                                     debe_cambiar_clave=False, debe_completar_datos=False, rol="superadmin")
            s.add(u)
            s.commit()
            s.refresh(u)
            uid = u.id
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"],
                  auth.crear_sesion("plataforma", id_usuario=uid, ident=usuario))
    return c


def _alta(c, **kw):
    datos = {"nombre": "Evento de prueba", "fecha_hora": _futuro(), "lugar": "Salón", "precio": 0,
             "tope_general": 10, "tope_por_afiliado": 3, "horas_antes": 720, "acceso": "app"}
    datos.update(kw)
    r = c.post("/admin/eventos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()["evento"]["id"]


def _publicar(c, eid):
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"})
    assert r.status_code == 200, r.text


def _evento_publicado(precio=0, **kw):
    c = _panel(GENERAL, "gen")
    eid = _alta(c, precio=precio, **kw)
    _publicar(c, eid)
    return c, eid


@pytest.fixture
def plantillas(monkeypatch):
    """Captura el contexto que recibe cada plantilla."""
    visto = []
    original = main.templates.TemplateResponse

    def _capturar(nombre, contexto=None, *a, **k):
        visto.append((nombre, contexto))
        return original(nombre, contexto, *a, **k)
    monkeypatch.setattr(main.templates, "TemplateResponse", _capturar)
    return visto


def _png():
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (700, 500), (190, 30, 40)).save(b, "PNG")
    return b.getvalue()


# =====================================================================
# Panel: puerta, módulo y permisos
# =====================================================================
def test_sin_sesion_o_sin_permiso_o_sin_modulo_no_entra():
    assert TestClient(main.app).get("/admin/eventos/lista").status_code == 403
    assert _panel(SIN_PERMISOS, "sin").get("/admin/eventos/lista").status_code == 403
    assert _panel("20999999994", "mod").get("/admin/eventos/lista").status_code == 403
    assert _panel(GENERAL, "gen").get("/admin/eventos/lista").status_code == 200


def test_toda_ruta_del_panel_de_eventos_esta_clasificada():
    ruta = {r.path for r in main.app.routes if getattr(r, "path", "").startswith("/admin/eventos")}
    sin = sorted(p for p in ruta if p not in main.PERMISOS_RUTAS)
    assert not sin, f"rutas de /admin/eventos sin sección: {sin}"
    puerta = {p for p in ruta if "/puerta/" in p or p.endswith("/puerta")}
    assert puerta and all(main.PERMISOS_RUTAS[p] == "eventos_puerta" for p in puerta)
    assert all(main.PERMISOS_RUTAS[p] == "eventos" for p in ruta - puerta)


def test_alta_y_pagina_del_evento():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Fiesta del día")
    r = c.get(f"/admin/eventos/{eid}")
    assert r.status_code == 200 and "Fiesta del día" in r.text
    lista = c.get("/admin/eventos/lista").json()
    fila = next(e for e in lista["eventos"] if e["id"] == eid)
    assert fila["estado"] == "borrador" and fila["propio"] and fila["gratuito"]
    assert lista["puede_general"] is True and {s["nombre"] for s in lista["seccionales"]} == {"Rosario", "Córdoba"}
    assert c.post("/admin/eventos", json={"nombre": "", "fecha_hora": _futuro()}).status_code == 400
    assert c.post("/admin/eventos", json={"nombre": "X", "fecha_hora": "mañana"}).status_code == 400


# =====================================================================
# Alcance por seccional (E8)
# =====================================================================
def test_el_admin_local_ve_lo_suyo_y_los_generales_en_solo_lectura():
    gral = _panel(GENERAL, "gen")
    general = _alta(gral, nombre="Alcance General")
    de_ros = _alta(gral, nombre="Alcance Rosario", seccional_id=ROS)
    de_cba = _alta(gral, nombre="Alcance Córdoba", seccional_id=CBA)
    loc = _panel(LOCAL, "loc")
    lista = {e["nombre"]: e for e in loc.get("/admin/eventos/lista").json()["eventos"]}
    assert "Alcance Rosario" in lista and "Alcance General" in lista and "Alcance Córdoba" not in lista
    assert lista["Alcance Rosario"]["propio"] and not lista["Alcance General"]["propio"]
    assert loc.get("/admin/eventos/lista").json()["puede_general"] is False
    assert loc.get(f"/admin/eventos/{general}/resumen").status_code == 200           # lo lee
    assert loc.post(f"/admin/eventos/{general}/configuracion", json={}).status_code == 403
    assert loc.post(f"/admin/eventos/{general}/estado", json={"estado": "publicado"}).status_code == 403
    assert loc.post(f"/admin/eventos/{general}/cortesia", json={}).status_code == 403
    assert loc.get(f"/admin/eventos/{de_cba}/resumen").status_code == 404            # ajeno: 404
    assert loc.get(f"/admin/eventos/{de_cba}/reservas").status_code == 404
    assert loc.get(f"/admin/eventos/{de_ros}/resumen").status_code == 200
    creado = loc.post("/admin/eventos", json={"nombre": "Lo crea el local", "fecha_hora": _futuro()})
    assert creado.status_code == 200 and creado.json()["evento"]["seccional_id"] == ROS   # vacía = la suya
    assert loc.post("/admin/eventos", json={"nombre": "En otra", "fecha_hora": _futuro(),
                                            "seccional_id": CBA}).status_code == 403


def test_un_evento_de_otro_sindicato_es_404():
    otro = _panel("20888888889", "otr")
    ajeno = _alta(otro, nombre="Del otro sindicato")
    gral = _panel(GENERAL, "gen")
    for ruta in (f"/admin/eventos/{ajeno}", f"/admin/eventos/{ajeno}/resumen",
                 f"/admin/eventos/{ajeno}/configuracion", f"/admin/eventos/{ajeno}/reservas",
                 f"/admin/eventos/{ajeno}/operadores"):
        assert gral.get(ruta).status_code == 404, ruta
    assert gral.post(f"/admin/eventos/{ajeno}/estado", json={"estado": "publicado"}).status_code == 404


# =====================================================================
# Configuración, estado y modelos de ticket (E7, E17, E18)
# =====================================================================
def _config(**kw):
    datos = {"nombre": "Config", "fecha_hora": _futuro(), "lugar": "Salón", "precio": 0,
             "tope_por_afiliado": 3, "tope_general": 10, "horas_antes": 24, "minutos_vencimiento": 30}
    datos.update(kw)
    return datos


def test_el_modelo_de_ticket_se_guarda_se_valida_y_se_lee_normalizado():
    c = _panel(GENERAL, "gen")
    eid = _alta(c)
    g = c.get(f"/admin/eventos/{eid}/configuracion").json()
    assert g["modelo_ticket"] == "gala" and g["ticket_con_foto"] is True
    assert [m["clave"] for m in g["modelos_ticket"]] == [m["clave"] for m in ticket_modelos.catalogo()]
    clave = "oro-sueco"
    r = c.post(f"/admin/eventos/{eid}/configuracion", json=_config(modelo_ticket=clave, ticket_con_foto=False))
    assert r.status_code == 200 and r.json()["evento"]["modelo_ticket"] == clave
    g = c.get(f"/admin/eventos/{eid}/configuracion").json()
    assert g["modelo_ticket"] == clave and g["ticket_con_foto"] is False
    # Un modelo inventado o un «con foto» que no es sí/no: 422 y NADA se guarda.
    r = c.post(f"/admin/eventos/{eid}/configuracion",
               json=_config(nombre="No debe guardarse", modelo_ticket="inventado"))
    assert r.status_code == 422
    r = c.post(f"/admin/eventos/{eid}/configuracion",
               json=_config(nombre="No debe guardarse", ticket_con_foto="si"))
    assert r.status_code == 422
    g = c.get(f"/admin/eventos/{eid}/configuracion").json()
    assert g["modelo_ticket"] == clave and g["evento"]["nombre"] != "No debe guardarse"
    # Un valor raro que ya estaba en la base se lee como gala.
    with db.get_session() as s:
        ev = s.get(FiestaEvento, eid)
        ev.modelo_ticket = "viejo-que-se-saco"
        s.add(ev)
        s.commit()
    assert c.get(f"/admin/eventos/{eid}/configuracion").json()["modelo_ticket"] == "gala"


def test_configuracion_valida_antes_de_guardar():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Validar")
    for malo in ({"precio": -1}, {"tope_general": 0}, {"horas_antes": 9999}, {"acceso": "otro"}):
        assert c.post(f"/admin/eventos/{eid}/configuracion", json=_config(**malo)).status_code in (400, 422), malo
    assert c.post(f"/admin/eventos/{eid}/configuracion",
                  json=_config(seccional_id=999999)).status_code == 422
    assert c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]["nombre"] == "Validar"
    r = c.post(f"/admin/eventos/{eid}/configuracion",
               json=_config(nombre="Nuevo", descriptor_cobro="mi sindicato!", filigrana_texto="  mi   fili ",
                            descripcion="Una noche"))
    ev = r.json()["evento"]
    assert ev["descriptor_cobro"] == "MI SINDICATO" and ev["filigrana_texto"] == "mi fili"
    assert ev["descripcion"] == "Una noche"


def test_estados_del_evento():
    c = _panel(GENERAL, "gen")
    eid = _alta(c)
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "finalizado"}).json()["codigo"] == "E-EVENTO-03"
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "inventado"}).json()["codigo"] == "E-EVENTO-03"
    _publicar(c, eid)
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"}).json()["codigo"] == "E-EVENTO-03"
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": "finalizado"})
    assert r.status_code == 200 and r.json()["estado"] == "finalizado"
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "borrador"}).json()["codigo"] == "E-EVENTO-03"


def test_publicar_un_evento_con_precio_pide_credenciales():
    sin = _panel("20888888889", "otr")
    with db.get_session() as s:
        db.eventos_quitar_mp(s, SID_OTRO, "equipo")
    eid = _alta(sin, precio=1500, nombre="Pago sin credenciales")
    r = sin.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"})
    assert r.status_code == 409 and "MercadoPago" in r.json()["detail"]
    gratis = _alta(sin, precio=0, nombre="Gratis sin credenciales")
    assert sin.post(f"/admin/eventos/{gratis}/estado", json={"estado": "publicado"}).status_code == 200
    with db.get_session() as s:
        db.eventos_guardar_mp(s, SID_OTRO, "TEST-otro", "secreto-otro", "equipo")
    assert sin.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"}).status_code == 200


def test_volver_a_borrador_solo_sin_reservas():
    c, eid = _evento_publicado()
    assert _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).status_code == 200
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": "borrador"})
    assert r.status_code == 409
    _, vacio = _evento_publicado()
    assert c.post(f"/admin/eventos/{vacio}/estado", json={"estado": "borrador"}).status_code == 200


# =====================================================================
# Afiliado por la app
# =====================================================================
def test_la_app_lista_y_reserva_un_evento_gratuito():
    c, eid = _evento_publicado(precio=0, nombre="Gratis por la app")
    ana = _afiliado(ANA)
    lista = ana.get("/api/app/eventos").json()["eventos"]
    assert any(e["evento"]["id"] == eid for e in lista)
    r = ana.post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 2})
    assert r.status_code == 200 and r.json()["gratuita"] is True
    rid = r.json()["reserva_id"]
    estado = ana.get(f"/api/app/eventos/{eid}").json()
    assert estado["afiliado"]["nombre"] == "Ana Rosario" and estado["disponibles_mias"] == 1
    assert estado["reservas"][0]["estado"] == "pagada" and estado["reservas"][0]["url_entrada"] == f"/eventos/entrada/{rid}"
    assert ana.post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 2}).json()["codigo"] == "E-FIESTA-03"
    assert ana.post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 0}).status_code == 400


def test_la_app_respeta_sesion_modulo_seccional_y_estado():
    assert TestClient(main.app).get("/api/app/eventos").status_code == 401
    assert _afiliado(CORA).get("/api/app/eventos").status_code == 403        # su sindicato no tiene el módulo
    gral = _panel(GENERAL, "gen")
    de_ros = _alta(gral, nombre="Solo Rosario app", seccional_id=ROS)
    borrador = _alta(gral, nombre="Borrador app")
    _publicar(gral, de_ros)
    assert _afiliado(ANA).get(f"/api/app/eventos/{de_ros}").status_code == 200
    assert _afiliado(BETO).get(f"/api/app/eventos/{de_ros}").status_code == 404       # otra seccional
    assert _afiliado(BETO).post(f"/api/app/eventos/{de_ros}/reservar", json={"cantidad": 1}).status_code == 404
    assert _afiliado(ANA).get(f"/api/app/eventos/{borrador}").status_code == 404       # borrador
    padron = _alta(gral, nombre="Padrón propio", acceso="padron")
    _publicar(gral, padron)
    assert _afiliado(ANA).get(f"/api/app/eventos/{padron}").status_code == 404        # no es «por la app»


def test_pagina_de_reserva_de_la_app(plantillas):
    c, eid = _evento_publicado(nombre="Página app")
    r = _afiliado(ANA).get(f"/eventos/ver/{eid}")
    assert r.status_code == 200
    nombre, ctx = plantillas[-1]
    assert nombre == "fiesta_afiliado.html" and ctx["modulo"] is True and ctx["sesion"]["nombre"] == "Ana Rosario"
    assert ctx["api"] == f"/api/app/eventos/{eid}" and ctx["marca"]["nombre"] == "Sindicato Eventos Rutas"
    sin = TestClient(main.app).get(f"/eventos/ver/{eid}", follow_redirects=False)
    assert sin.status_code == 303 and sin.headers["location"] == "/ingresar"


def test_pago_simulado_de_la_app_y_ticket(monkeypatch, plantillas):
    monkeypatch.setenv("MP_MOCK", "1")
    c, eid = _evento_publicado(precio=2000, nombre="Con cobro simulado")
    ana = _afiliado(ANA)
    r = ana.post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 2})
    assert r.status_code == 200, r.text
    rid = r.json()["reserva_id"]
    assert r.json()["init_point"].endswith(f"/eventos/mp-simulado/{rid}")
    assert ana.get(f"/api/app/eventos/{eid}/reserva/{rid}").json()["url_pago"] == f"/eventos/mp-simulado/{rid}"
    # Quien no es dueño no ve la reserva ni su página de pago.
    assert _afiliado(BETO).get(f"/eventos/mp-simulado/{rid}").status_code == 404
    assert _afiliado(BETO).post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).status_code == 404
    pag = ana.get(f"/eventos/mp-simulado/{rid}")
    assert pag.status_code == 200
    # Una pendiente todavía no tiene ticket: vuelve a la reserva.
    pendiente = ana.get(f"/eventos/entrada/{rid}", follow_redirects=False)
    assert pendiente.status_code == 303 and pendiente.headers["location"].startswith(f"/eventos/ver/{eid}")
    ok = ana.post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"})
    assert ok.status_code == 200 and ok.json()["estado"] == "pagada"
    assert ok.json()["vuelta"] == f"/eventos/ver/{eid}#reserva-{rid}"
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).estado == "pagada"
    t = ana.get(f"/eventos/entrada/{rid}")
    assert t.status_code == 200
    nombre, ctx = plantillas[-1]
    assert nombre == "fiesta_entrada.html" and ctx["ticket"]["volver_url"] == f"/eventos/ver/{eid}"
    assert _afiliado(BETO).get(f"/eventos/entrada/{rid}").status_code == 404


def test_sin_mock_ni_credenciales_un_evento_con_precio_no_se_cobra():
    c, eid = _evento_publicado(precio=500, nombre="Sin credenciales al reservar")
    with db.get_session() as s:
        db.eventos_quitar_mp(s, SID, "equipo")
    try:
        r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1})
        assert r.json()["codigo"] == "E-FIESTA-05"
        with db.get_session() as s:
            assert s.exec(select(FiestaReserva).where(FiestaReserva.evento_id == eid)).first() is None
    finally:
        with db.get_session() as s:
            db.eventos_guardar_mp(s, SID, TOKEN_MP, SECRETO_MP, "equipo")


def test_mercadopago_que_no_responde_anula_la_reserva(monkeypatch):
    c, eid = _evento_publicado(precio=500, nombre="MP caído")
    monkeypatch.setattr(mercadopago, "crear_preferencia", lambda *a, **k: None)
    r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1})
    assert r.json()["codigo"] == "E-FIESTA-04"
    with db.get_session() as s:
        estados = [x.estado for x in s.exec(select(FiestaReserva).where(FiestaReserva.evento_id == eid)).all()]
    assert estados == ["anulada"]


def test_la_preferencia_usa_las_credenciales_y_el_descriptor_del_sindicato(monkeypatch):
    c = _panel(GENERAL, "gen")
    eid = _alta(c, precio=700, nombre="Credenciales del sindicato", descriptor_cobro="Fiesta Gremial")
    _publicar(c, eid)
    visto = {}

    def _pref(reserva_id, titulo, importe, base, vence="", **kw):
        visto.update(kw, reserva_id=reserva_id, importe=importe)
        return {"id": "pref-9", "init_point": "https://mp.test/checkout/pref-9"}
    monkeypatch.setattr(mercadopago, "crear_preferencia", _pref)
    r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 2})
    assert r.json()["init_point"] == "https://mp.test/checkout/pref-9"
    assert visto["token"] == TOKEN_MP and visto["importe"] == 1400
    assert visto["descriptor"] == "FIESTA GREMIAL"
    assert visto["rutas"]["notificacion"] == f"/api/eventos/mp/webhook/{SID}"
    with db.get_session() as s:
        r = s.get(FiestaReserva, visto["reserva_id"])
        assert r.mp_init_point == "https://mp.test/checkout/pref-9"
    # La pantalla recibe el checkout real mientras esté pendiente.
    pub = _afiliado(ANA).get(f"/api/app/eventos/{eid}/reserva/{visto['reserva_id']}").json()
    assert pub["url_pago"] == "https://mp.test/checkout/pref-9" and "nota" not in pub


def test_anular_la_propia_pendiente():
    c, eid = _evento_publicado(precio=500, nombre="Anular propia")
    ana = _afiliado(ANA)
    import mercadopago as mp
    mp_pref = {"id": "p", "init_point": "https://mp.test/p"}
    orig = mp.crear_preferencia
    mp.crear_preferencia = lambda *a, **k: mp_pref
    try:
        rid = ana.post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).json()["reserva_id"]
    finally:
        mp.crear_preferencia = orig
    assert _afiliado(BETO).post(f"/api/app/eventos/{eid}/reserva/{rid}/anular").status_code == 404
    assert ana.post(f"/api/app/eventos/{eid}/reserva/{rid}/anular").json() == {"ok": True}
    assert ana.post(f"/api/app/eventos/{eid}/reserva/{rid}/anular").status_code == 409


# =====================================================================
# El ticket (E17, E18)
# =====================================================================
def _reserva_gratis(cuil=ANA, **kw):
    c, eid = _evento_publicado(precio=0, **kw)
    rid = _afiliado(cuil).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).json()["reserva_id"]
    return c, eid, rid


def test_el_ticket_recibe_el_modelo_la_foto_y_la_marca(plantillas):
    c, eid, rid = _reserva_gratis(nombre="Ticket modelos", fecha_hora=_futuro(), horas_antes=720)
    ana = _afiliado(ANA)
    assert ana.get(f"/eventos/entrada/{rid}").status_code == 200
    nombre, ctx = plantillas[-1]
    t = ctx["ticket"]
    assert nombre == "fiesta_entrada.html"
    assert t["modelo"] == "gala" and t["con_foto"] is False and t["foto_url"] == ""      # sin foto subida
    assert t["logo_alt"] == "Sindicato Eventos Rutas"
    assert t["logo_url"] == "" or t["logo_url"].startswith(f"/logo/{SID}?v=")
    assert t["volver_url"] == f"/eventos/ver/{eid}"
    assert t["filigrana_texto"] == "SINDICATO EVENTOS RUTAS"
    assert t["renovar_url"] == f"/api/eventos/entrada/{rid}/qr"
    assert ctx["url_renovar"] == t["renovar_url"] and "filigrana" in ctx
    # Con modelo elegido y foto subida, con y sin el tilde.
    assert c.post(f"/admin/eventos/{eid}/configuracion",
                  json=_config(nombre="Ticket modelos", horas_antes=720, modelo_ticket="oro-sueco",
                               ticket_con_foto=True, filigrana_texto="Mi fili")).status_code == 200
    f = c.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("foto.png", _png(), "image/png")})
    assert f.status_code == 200 and f.json()["foto"] is True
    ana.get(f"/eventos/entrada/{rid}")
    t = plantillas[-1][1]["ticket"]
    assert t["modelo"] == "oro-sueco" and t["con_foto"] is True and t["filigrana_texto"] == "Mi fili"
    assert t["foto_url"].startswith(f"/eventos/foto/{eid}?v=") and len(t["foto_url"]) > len(f"/eventos/foto/{eid}?v=")
    c.post(f"/admin/eventos/{eid}/configuracion",
           json=_config(nombre="Ticket modelos", horas_antes=720, modelo_ticket="oro-sueco", ticket_con_foto=False))
    ana.get(f"/eventos/entrada/{rid}")
    t = plantillas[-1][1]["ticket"]
    assert t["modelo"] == "oro-sueco" and t["con_foto"] is False and t["foto_url"] != ""
    # La foto se sirve pública mientras el evento está publicado.
    assert TestClient(main.app).get(f"/eventos/foto/{eid}").status_code == 200
    # Y se puede quitar.
    assert c.post(f"/admin/eventos/{eid}/foto", data={"quitar": "1"}).json()["foto"] is False
    assert TestClient(main.app).get(f"/eventos/foto/{eid}").status_code == 404


def test_la_foto_de_un_borrador_solo_la_ve_el_panel_del_sindicato():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Foto borrador")
    assert c.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("f.png", _png(), "image/png")}).status_code == 200
    assert c.get(f"/eventos/foto/{eid}").status_code == 200
    assert TestClient(main.app).get(f"/eventos/foto/{eid}").status_code == 404
    assert _panel("20888888889", "otr").get(f"/eventos/foto/{eid}").status_code == 404
    assert c.post(f"/admin/eventos/{eid}/foto", data={}).status_code == 400
    mala = c.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("f.png", b"no es imagen", "image/png")})
    assert mala.status_code == 400


def test_qr_del_ticket_se_renueva_y_se_verifica():
    c, eid, rid = _reserva_gratis(nombre="QR", horas_antes=720)
    c.post(f"/admin/eventos/{eid}/configuracion", json=_config(nombre="QR", horas_antes=720))
    ana = _afiliado(ANA)
    r = ana.get(f"/api/eventos/entrada/{rid}/qr")
    assert r.status_code == 200 and "/eventos/e/" in r.json()["url_verificar"]
    assert _afiliado(BETO).get(f"/api/eventos/entrada/{rid}/qr").status_code == 404
    assert TestClient(main.app).get(f"/api/eventos/entrada/{rid}/qr").status_code == 404
    url = r.json()["url_verificar"]
    pagina = TestClient(main.app).get(url[url.index("/eventos/e/"):])
    assert pagina.status_code == 200 and "Ana Rosario" in pagina.text
    falsa = TestClient(main.app).get(url[url.index("/eventos/e/"):url.index("?k=")] + "?k=1.falso")
    assert "Ana Rosario" not in falsa.text


# =====================================================================
# Cortesías, reservas y padrón desde el panel
# =====================================================================
def test_cortesia_con_enlace_y_listado(plantillas):
    c, eid = _evento_publicado(nombre="Cortesías", horas_antes=720)
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Invitada Ilustre", "dni": "12.345.678", "cantidad": 2})
    assert r.status_code == 200, r.text
    url = r.json()["url_entrada"]
    assert f"/eventos/entrada/{r.json()['reserva_id']}?t=" in url
    pagina = TestClient(main.app).get(url[url.index("/eventos/entrada/"):])      # sin sesión, por el token
    assert pagina.status_code == 200 and "Invitada Ilustre" in pagina.text
    assert plantillas[-1][1]["ticket"]["volver_url"] == ""
    assert TestClient(main.app).get(f"/eventos/entrada/{r.json()['reserva_id']}?t=falso",
                                    follow_redirects=False).status_code in (303, 404)
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "", "dni": "12345678"}).status_code == 400
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "X", "dni": "1"}).status_code == 400
    lista = c.get(f"/admin/eventos/{eid}/reservas?tipo=cortesia").json()
    rid = lista["reservas"][0]["id"]
    assert lista["total"] == 1 and f"/eventos/entrada/{rid}?t=" in lista["reservas"][0]["url_entrada"]
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/nota", json={"nota": "VIP"}).status_code == 200
    csv = c.get(f"/admin/eventos/{eid}/reservas.csv")
    assert csv.status_code == 200 and "text/csv" in csv.headers["content-type"] and "VIP" in csv.text
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/anular").json() == {"ok": True}
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/anular").status_code == 409
    assert c.post(f"/admin/eventos/{eid}/reserva/999999/anular").status_code == 404


def test_el_evento_por_app_no_tiene_padron_propio_y_el_otro_si():
    c, eid = _evento_publicado(nombre="Sin padrón propio", acceso="app")
    assert c.get(f"/admin/eventos/{eid}/padron").status_code == 409
    assert c.post(f"/admin/eventos/{eid}/padron", json={"legajo": "1", "dni": "12345678", "nombre": "X"}).status_code == 409
    c2 = _panel(GENERAL, "gen")
    pid = _alta(c2, nombre="Con padrón propio", acceso="padron")
    r = c2.post(f"/admin/eventos/{pid}/padron", json={"legajo": "7", "dni": "20.222.333", "nombre": "Rita"})
    assert r.status_code == 200 and r.json()["nuevos"] == 1
    assert c2.post(f"/admin/eventos/{pid}/padron", json={"legajo": "8", "dni": "1", "nombre": "Mal"}).json()["codigo"] == "E-FIESTA-11"
    csv = "legajo;dni;nombre\n9;11222333;Luis\n10;1;Malo\n"
    ensayo = c2.post(f"/admin/eventos/{pid}/padron/csv", files={"archivo": ("p.csv", csv.encode(), "text/csv")})
    assert ensayo.json()["ensayo"] is True and ensayo.json()["nuevos"] == 1 and len(ensayo.json()["errores"]) == 1
    assert c2.get(f"/admin/eventos/{pid}/padron").json()["total"] == 1
    c2.post(f"/admin/eventos/{pid}/padron/csv", files={"archivo": ("p.csv", csv.encode(), "text/csv")},
            data={"confirmar": "1"})
    assert c2.get(f"/admin/eventos/{pid}/padron?q=luis").json()["total"] == 2
    persona = c2.get(f"/admin/eventos/{pid}/padron?q=Rita").json()["padron"][0]
    assert c2.post(f"/admin/eventos/{pid}/padron/{persona['id']}/activo", json={"activo": False}).json()["activo"] is False
    assert c2.post(f"/admin/eventos/{pid}/padron/999999/activo", json={"activo": False}).status_code == 404


def test_no_se_puede_cambiar_quien_saca_entradas_con_reservas():
    c, eid = _evento_publicado(nombre="Acceso fijo", acceso="app")
    _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1})
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=_config(acceso="padron")).status_code == 409


# =====================================================================
# Padrón propio del evento (pública)
# =====================================================================
def test_padron_propio_entra_reserva_y_cobra(monkeypatch, plantillas):
    monkeypatch.setenv("MP_MOCK", "1")
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Padrón propio", acceso="padron", precio=1000)
    _publicar(c, eid)
    c.post(f"/admin/eventos/{eid}/padron", json={"legajo": "55", "dni": "30111222", "nombre": "Paula Ríos"})
    publico = TestClient(main.app)
    assert publico.get(f"/eventos/{eid}").status_code == 200
    assert plantillas[-1][1]["sesion"] is None and plantillas[-1][1]["modulo"] is True
    assert publico.post(f"/api/eventos/{eid}/entrar", json={"legajo": "55", "dni": "99999999"}).status_code >= 400
    assert publico.get(f"/api/eventos/{eid}/estado").status_code == 401
    ok = publico.post(f"/api/eventos/{eid}/entrar", json={"legajo": "55", "dni": "30.111.222"})
    assert ok.status_code == 200 and ok.json()["nombre"] == "Paula Ríos"
    estado = publico.get(f"/api/eventos/{eid}/estado").json()
    assert estado["afiliado"]["legajo"] == "55" and estado["disponibles_mias"] == 3
    r = publico.post(f"/api/eventos/{eid}/reservar", json={"cantidad": 1})
    assert r.status_code == 200 and r.json()["init_point"].endswith("/eventos/mp-simulado/" + str(r.json()["reserva_id"]))
    rid = r.json()["reserva_id"]
    assert publico.post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).json()["estado"] == "pagada"
    assert publico.get(f"/api/eventos/{eid}/reserva/{rid}").json()["url_entrada"] == f"/eventos/entrada/{rid}"
    assert publico.get(f"/eventos/entrada/{rid}").status_code == 200
    # La sesión de un padrón no abre el evento de otro ni el del panel.
    otro = _alta(c, nombre="Otro padrón", acceso="padron")
    _publicar(c, otro)
    assert publico.get(f"/api/eventos/{otro}/estado").status_code == 401
    # Un evento «por la app» no tiene página de padrón; un borrador, tampoco.
    por_app = _alta(c, nombre="Por la app", acceso="app")
    _publicar(c, por_app)
    assert publico.get(f"/eventos/{por_app}").status_code == 404
    assert publico.get(f"/eventos/{_alta(c, nombre='Borrador', acceso='padron')}").status_code == 404
    assert publico.post(f"/api/eventos/{eid}/salir").json() == {"ok": True}


def test_modulo_apagado_todo_publico_es_404():
    otro = _panel("20999999994", "mod")
    # El sindicato sin módulo no puede crear (403); armamos el evento directo.
    with db.get_session() as s:
        e = FiestaEvento(nombre="Sin módulo", sindicato_id=SID_SIN_MODULO, estado="publicado", acceso="padron",
                         fecha_hora=_futuro(), lugar="X")
        s.add(e)
        s.commit()
        s.refresh(e)
        eid = e.id
    assert otro.post("/admin/eventos", json={"nombre": "x", "fecha_hora": _futuro()}).status_code == 403
    publico = TestClient(main.app)
    assert publico.get(f"/eventos/{eid}").status_code == 404
    assert publico.post(f"/api/eventos/{eid}/entrar", json={"legajo": "1", "dni": "1"}).status_code == 404
    assert publico.get(f"/eventos/{eid}/puerta").status_code == 404
    assert publico.get(f"/eventos/foto/{eid}").status_code == 404


# =====================================================================
# Puerta: operadores del evento y usuarios del panel
# =====================================================================
def test_la_puerta_de_operadores(monkeypatch):
    c, eid = _evento_publicado(nombre="Puerta", horas_antes=720)
    _, otro_eid = _evento_publicado(nombre="Puerta otro evento")
    rid = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 2}).json()["reserva_id"]
    token = c.get(f"/admin/eventos/{eid}/reservas").json()["reservas"][0]["url_entrada"].split("?t=")[1]
    alta = c.post(f"/admin/eventos/{eid}/operador", json={"usuario": "puerta1", "nombre": "Puerta Uno",
                                                          "clave_inicial": "inicial1", "rol": "admin"})
    assert alta.status_code == 200 and alta.json()["operador"]["rol"] == "puerta"      # en el módulo, solo puerta
    assert c.post(f"/admin/eventos/{eid}/operador", json={"usuario": "puerta1", "clave_inicial": "inicial1"}).status_code == 409
    assert c.post(f"/admin/eventos/{eid}/operador", json={"usuario": "Mal Usuario", "clave_inicial": "inicial1"}).status_code == 400
    assert c.post(f"/admin/eventos/{eid}/operador", json={"usuario": "otro1", "clave_inicial": "123"}).status_code == 400
    oid = alta.json()["operador"]["id"]
    assert c.get(f"/admin/eventos/{eid}/operadores").json()["operadores"][0]["usuario"] == "puerta1"
    op = TestClient(main.app)
    assert op.post(f"/api/eventos/{eid}/puerta/entrar", json={"usuario": "puerta1", "clave": "mala"}).status_code >= 400
    ing = op.post(f"/api/eventos/{eid}/puerta/entrar", json={"usuario": "puerta1", "clave": "inicial1"})
    assert ing.status_code == 200 and ing.json()["debe_cambiar_clave"] is True
    assert op.post(f"/api/eventos/{eid}/puerta/qr", json={"token": token, "k": "x"}).status_code == 403   # elige clave primero
    assert op.post(f"/api/eventos/{eid}/puerta/clave",
                   json={"actual": "inicial1", "nueva": "definitiva9", "repetir": "definitiva9"}).json() == {"ok": True}
    codigo, _ = main.codigo_efimero(token)
    assert op.post(f"/api/eventos/{eid}/puerta/qr", json={"token": token, "k": "1.falso"}).json()["codigo"] == "E-FIESTA-07"
    verif = op.post(f"/api/eventos/{eid}/puerta/qr", json={"token": token, "k": codigo, "solo_verificar": True}).json()
    assert verif["registrado"] is False and verif["faltan"] == 2
    uno = op.post(f"/api/eventos/{eid}/puerta/qr", json={"token": token, "k": codigo, "cantidad": 1}).json()
    assert uno["registrado"] is True
    docu = op.post(f"/api/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": "perdió el teléfono"})
    assert docu.status_code == 200
    assert op.post(f"/api/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": ""}).status_code == 400
    assert op.get(f"/api/eventos/{eid}/puerta/buscar?q=Ana").json()["reservas"][0]["nombre"] == "Ana Rosario"
    # La sesión de un evento no sirve en otro.
    assert op.get(f"/api/eventos/{otro_eid}/puerta/buscar?q=Ana").status_code == 401
    assert op.get(f"/eventos/{eid}/puerta").status_code == 200
    # Restablecer, desactivar.
    nueva = c.post(f"/admin/eventos/{eid}/operador/{oid}/restablecer").json()["clave"]
    assert nueva and op.post(f"/api/eventos/{eid}/puerta/entrar", json={"usuario": "puerta1", "clave": nueva}).status_code == 200
    assert c.post(f"/admin/eventos/{eid}/operador/{oid}/activo", json={"activo": False}).json()["activo"] is False
    assert op.get(f"/api/eventos/{eid}/puerta/buscar?q=Ana").status_code == 401
    assert c.post(f"/admin/eventos/{eid}/operador/999999/activo", json={"activo": True}).status_code == 404
    assert op.post(f"/api/eventos/{eid}/puerta/salir").json() == {"ok": True}


def test_la_puerta_desde_el_panel_con_su_permiso():
    c, eid = _evento_publicado(nombre="Puerta panel", horas_antes=720)
    _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1})
    token = c.get(f"/admin/eventos/{eid}/reservas").json()["reservas"][0]["url_entrada"].split("?t=")[1]
    codigo, _ = main.codigo_efimero(token)
    r = c.post(f"/admin/eventos/{eid}/puerta/qr", json={"texto": f"https://x.test/eventos/e/{token}?k={codigo}"})
    assert r.status_code == 200 and r.json()["registrado"] is True
    assert c.get(f"/admin/eventos/{eid}/puerta/buscar?q=Ana").json()["reservas"][0]["ingresados"] == 1
    assert _panel(SIN_PERMISOS, "sin").post(f"/admin/eventos/{eid}/puerta/qr", json={}).status_code == 403


# =====================================================================
# Webhook por sindicato (E4)
# =====================================================================
def _aviso(client, sid, data_id, secreto, request_id="req-1", tipo="payment"):
    firma = mercadopago.firmar(data_id, request_id, "1700000000", secreto)
    return client.post(f"/api/eventos/mp/webhook/{sid}?type={tipo}&data.id={data_id}",
                       headers={"x-signature": firma, "x-request-id": request_id})


def test_el_webhook_valida_con_el_secreto_de_su_sindicato(monkeypatch):
    c, eid = _evento_publicado(precio=800, nombre="Webhook")
    monkeypatch.setattr(mercadopago, "crear_preferencia",
                        lambda *a, **k: {"id": "p", "init_point": "https://mp.test/p"})
    rid = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).json()["reserva_id"]
    pago = {"id": "777", "status": "approved", "external_reference": str(rid), "transaction_amount": 800.0}
    consultas = []
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: consultas.append(token) or pago)
    web = TestClient(main.app)
    assert _aviso(web, SID, "777", "secreto-equivocado").status_code == 401
    assert _aviso(web, SID_SIN_MODULO, "777", SECRETO_MP).status_code == 401        # sin credenciales: falla cerrado
    assert _aviso(web, SID, "777", SECRETO_MP, tipo="merchant_order").json()["ignorado"] is True
    assert consultas == []
    # El secreto de OTRO sindicato valida su aviso, pero no puede tocar esta reserva.
    assert _aviso(web, SID_OTRO, "777", "secreto-otro").json()["resultado"] == "reserva inexistente"
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).estado == "pendiente"
    ok = _aviso(web, SID, "777", SECRETO_MP)
    assert ok.status_code == 200, ok.text
    assert consultas[-1] == TOKEN_MP                                                    # consultó con SU token
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).estado == "pagada"
    # El mismo aviso otra vez no hace nada nuevo.
    assert _aviso(web, SID, "777", SECRETO_MP).status_code == 200


def test_el_webhook_viejo_no_toma_reservas_del_modulo(monkeypatch):
    c, eid = _evento_publicado(precio=800, nombre="Webhook viejo")
    monkeypatch.setattr(mercadopago, "crear_preferencia",
                        lambda *a, **k: {"id": "p", "init_point": "https://mp.test/p"})
    rid = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).json()["reserva_id"]
    pago = {"id": "888", "status": "approved", "external_reference": str(rid), "transaction_amount": 800.0}
    with db.get_session() as s:
        assert main._fiesta_procesar_pago(s, pago)["resultado"] == "reserva inexistente"
        assert s.get(FiestaReserva, rid).estado == "pendiente"


def test_vuelta_de_mercadopago_lleva_a_la_pantalla_correcta():
    c, eid = _evento_publicado(precio=0, nombre="Vuelta")
    rid = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).json()["reserva_id"]
    web = TestClient(main.app)
    r = web.get(f"/eventos/pago/vuelta?reserva={rid}&estado=success", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/eventos/ver/{eid}#reserva-{rid}"
    assert web.get("/eventos/pago/vuelta?reserva=999999", follow_redirects=False).headers["location"] == "/"
    assert web.get("/eventos/pago/vuelta", follow_redirects=False).headers["location"] == "/"


def test_el_checkout_simulado_no_existe_sin_mock():
    c, eid = _evento_publicado(precio=0, nombre="Sin mock")
    rid = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1}).json()["reserva_id"]
    assert _afiliado(ANA).get(f"/eventos/mp-simulado/{rid}").status_code == 404
    assert _afiliado(ANA).post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).status_code == 404


# =====================================================================
# Plataforma: credenciales de MercadoPago (E4, E11)
# =====================================================================
def test_solo_un_usuario_nominal_de_plataforma_toca_las_credenciales():
    ruta = f"/plataforma/sindicato/{SID_OTRO}/mercadopago"
    for cliente in (TestClient(main.app), _plataforma(nominal=False)):
        assert cliente.get(ruta).status_code == 403
        assert cliente.post(ruta, json={"access_token": "APP_USR-x", "webhook_secret": "y"}).status_code == 403
    panel = _panel(GENERAL, "gen")                                        # un admin del sindicato tampoco
    assert panel.get(ruta).status_code == 403
    assert panel.post(ruta, json={"access_token": "APP_USR-x", "webhook_secret": "y"}).status_code == 403
    assert _plataforma().get(f"/plataforma/sindicato/999999/mercadopago").status_code == 404


def test_guardar_y_quitar_credenciales_sin_mostrar_el_valor():
    sid = _sindicato("Sindicato Credenciales Ruta", MODULOS.keys())
    ruta = f"/plataforma/sindicato/{sid}/mercadopago"
    p = _plataforma()
    assert p.get(ruta).json()["cargadas"] is False
    r = p.post(ruta, json={"access_token": "APP_USR-super-secreto-123", "webhook_secret": "webhook-super-secreto"})
    assert r.status_code == 200 and r.json()["cargadas"] is True and r.json()["modo"] == "real"
    assert "super-secreto" not in r.text and "super-secreto" not in p.get(ruta).text
    assert p.get(ruta).json()["cargado_por"].startswith("eq")
    # Quedan cifradas y se pueden usar.
    with db.get_session() as s:
        assert "APP_USR" not in s.get(Sindicato, sid).mp_token_cifrado
        assert db.eventos_mp_credenciales(s, sid)["token"] == "APP_USR-super-secreto-123"
        log = s.exec(select(db.LogPlataforma).where(db.LogPlataforma.objetivo == f"sindicato:{sid}")).all()
    assert [x.accion for x in log] == ["mp_guardar"]
    assert all("super-secreto" not in f"{x.accion}{x.objetivo}{x.detalle}{x.usuario}" for x in log)
    assert p.post(ruta, json={}).status_code == 400
    assert p.post(ruta, json={"access_token": "x" * 600}).status_code == 400
    q = p.post(ruta, json={"quitar": True})
    assert q.json()["cargadas"] is False
    with db.get_session() as s:
        assert [x.accion for x in s.exec(select(db.LogPlataforma).where(
            db.LogPlataforma.objetivo == f"sindicato:{sid}")).all()] == ["mp_guardar", "mp_quitar"]


def test_sin_clave_de_cifrado_plataforma_no_puede_guardar(monkeypatch):
    sid = _sindicato("Sindicato Sin Clave Ruta", MODULOS.keys())
    monkeypatch.delenv("SECRETOS_CLAVE")
    p = _plataforma()
    r = p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"access_token": "APP_USR-x", "webhook_secret": "y"})
    assert r.status_code == 503 and r.json()["codigo"] == "E-EVENTO-02"
    with db.get_session() as s:
        assert s.get(Sindicato, sid).mp_token_cifrado == ""
    assert p.get(f"/plataforma/sindicato/{sid}/mercadopago").json()["cifrado_disponible"] is False
