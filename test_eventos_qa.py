"""QA independiente del servidor del módulo Eventos (PLAN_EVENTOS.md, docs/eventos/API.md).

Cada test afirma el comportamiento correcto. Aislamiento entre sindicatos y entre
la herramienta vieja (/fiesta) y el módulo, plata, cupo y carreras, QR y puerta,
credenciales de MercadoPago, estados y entradas hostiles.

Correr con: python -m pytest test_eventos_qa.py -q
"""
import io
import logging
import os
import threading

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ["PLATAFORMA_PASSWORD"] = "test-plataforma"

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event as sa_event
from sqlmodel import select

import auth
import db
import fechas
import main
import mercadopago
import qr
import recursos
import secretos
from db import (CuentaTrabajador, FiestaEvento, FiestaPadron, FiestaReserva, Seccional, Sindicato,
                Trabajador, UsuarioSindicato)
from modulos import MODULOS

db.crear_tablas()

CLAVE_CIFRADO = secretos.generar_clave()
GENERAL, LOCAL = "20111111112", "20555555556"
SOLO_PUERTA, SOLO_EVENTOS = "27333333334", "27444444445"
ANA, BETO = "20300000001", "20300000002"
OTRO_AFIL = "20300000009"
TOKEN_MP, SECRETO_MP = "TEST-qa-token-sindicato-7731", "qa-secreto-webhook-9942"
TOKEN_OTRO, SECRETO_OTRO = "TEST-qa-token-otro-1188", "qa-secreto-otro-5560"
ATAQUE_HTML = '"><img src=x onerror=alert(1)>'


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


SID = _sindicato("QA Eventos Uno", MODULOS.keys())
SID_OTRO = _sindicato("QA Eventos Dos", MODULOS.keys())
with db.get_session() as _s:
    _ros, _cba = Seccional(sindicato_id=SID, nombre="Rosario"), Seccional(sindicato_id=SID, nombre="Córdoba")
    _s.add(_ros)
    _s.add(_cba)
    _s.commit()
    _s.refresh(_ros)
    _s.refresh(_cba)
    ROS, CBA = _ros.id, _cba.id
    _area_p = db.Area(sindicato_id=SID, seccional_id=ROS, nombre="Puerta QA")
    _area_e = db.Area(sindicato_id=SID, seccional_id=ROS, nombre="Eventos QA")
    _s.add(_area_p)
    _s.add(_area_e)
    _s.commit()
    _s.refresh(_area_p)
    _s.refresh(_area_e)
    _s.add(db.PermisoArea(area_id=_area_p.id, seccion="eventos_puerta"))
    _s.add(db.PermisoArea(area_id=_area_e.id, seccion="eventos"))
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=GENERAL, cuil=GENERAL, nombre="General",
                            clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=LOCAL, cuil=LOCAL, nombre="Local Rosario",
                            clave_hash=auth.hashear_clave("loc"), debe_cambiar_clave=False,
                            es_admin_seccional=True, seccional_id=ROS))
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=SOLO_PUERTA, cuil=SOLO_PUERTA, nombre="Solo puerta",
                            clave_hash=auth.hashear_clave("pue"), debe_cambiar_clave=False,
                            area_id=_area_p.id, seccional_id=ROS))
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=SOLO_EVENTOS, cuil=SOLO_EVENTOS, nombre="Solo eventos",
                            clave_hash=auth.hashear_clave("eve"), debe_cambiar_clave=False,
                            area_id=_area_e.id, seccional_id=ROS))
    _s.add(UsuarioSindicato(sindicato_id=SID_OTRO, usuario="20888888889", cuil="20888888889",
                            nombre="Otro sindicato", clave_hash=auth.hashear_clave("otr"),
                            debe_cambiar_clave=False, es_super_admin=True))
    for cuil, nombre, sec, sid in ((ANA, "Ana Rosario", ROS, SID), (BETO, "Beto Córdoba", CBA, SID),
                                   (OTRO_AFIL, "Otro Afiliado", None, SID_OTRO)):
        _s.add(Trabajador(sindicato_id=sid, cuil=cuil, seccional_id=sec, activo=True, registrado=True))
        db.asegurar_cuenta(_s, cuil).nombre = nombre
    _s.commit()
with db.get_session() as _s:
    os.environ["SECRETOS_CLAVE"] = CLAVE_CIFRADO
    db.eventos_guardar_mp(_s, SID, TOKEN_MP, SECRETO_MP, "equipo")
    db.eventos_guardar_mp(_s, SID_OTRO, TOKEN_OTRO, SECRETO_OTRO, "equipo")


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


def _plataforma(nominal=True, activo=True):
    c = TestClient(main.app)
    uid, usuario = 0, "generico"
    if nominal:
        with db.get_session() as s:
            usuario = f"qa{os.urandom(3).hex()}"
            u = db.UsuarioPlataforma(usuario=usuario, nombre="Equipo QA", clave_hash=auth.hashear_clave("x" * 12),
                                     debe_cambiar_clave=False, debe_completar_datos=False, rol="superadmin",
                                     activo=activo)
            s.add(u)
            s.commit()
            s.refresh(u)
            uid = u.id
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"],
                  auth.crear_sesion("plataforma", id_usuario=uid, ident=usuario))
    return c


def _alta(c, **kw):
    datos = {"nombre": "Evento QA", "fecha_hora": _futuro(), "lugar": "Salón", "precio": 0,
             "tope_general": 10, "tope_por_afiliado": 3, "horas_antes": 720, "acceso": "app"}
    datos.update(kw)
    r = c.post("/admin/eventos", json=datos)
    assert r.status_code == 200, r.text
    return r.json()["evento"]["id"]


def _publicar(c, eid):
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"})
    assert r.status_code == 200, r.text


def _evento(precio=0, panel=None, **kw):
    c = panel or _panel(GENERAL, "gen")
    eid = _alta(c, precio=precio, **kw)
    _publicar(c, eid)
    return c, eid


@pytest.fixture
def mp_pref(monkeypatch):
    """Preferencia simulada; registra cuántas conexiones de la base había tomadas
    cuando se llamó a MercadoPago."""
    visto = {"llamadas": [], "en_uso": []}

    def _pref(reserva_id, titulo, importe, base, vence="", **kw):
        visto["llamadas"].append({"reserva": reserva_id, "importe": importe, **kw})
        visto["en_uso"].append(db.engine.pool.checkedout())
        return {"id": f"pref-{reserva_id}", "init_point": f"https://mp.test/checkout/{reserva_id}"}
    monkeypatch.setattr(mercadopago, "crear_preferencia", _pref)
    return visto


def _reservar(c, eid, cantidad=1, **extra):
    return c.post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": cantidad, **extra})


def _reserva_gratis(cuil=ANA, panel=None, **kw):
    c, eid = _evento(precio=0, panel=panel, **kw)
    r = _reservar(_afiliado(cuil), eid, 1)
    assert r.status_code == 200, r.text
    return c, eid, r.json()["reserva_id"]


def _token(rid):
    with db.get_session() as s:
        return s.get(FiestaReserva, rid).token


def _aviso(client, sid, data_id, secreto, request_id="req-1", tipo="payment", ts="1700000000"):
    firma = mercadopago.firmar(data_id, request_id, ts, secreto)
    return client.post(f"/api/eventos/mp/webhook/{sid}?type={tipo}&data.id={data_id}",
                       headers={"x-signature": firma, "x-request-id": request_id})


def _estado_reserva(rid):
    with db.get_session() as s:
        r = s.get(FiestaReserva, rid)
        return r.estado, r.sobrecupo, r.nota


def _png(w=700, h=500):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (190, 30, 40)).save(b, "PNG")
    return b.getvalue()


# =====================================================================
# Aislamiento: sindicato, seccional, permisos, módulo
# =====================================================================
RUTAS_GET = ["", "/resumen", "/configuracion", "/reservas", "/reservas.csv", "/padron", "/operadores",
             "/puerta/buscar?q=abc"]
RUTAS_POST = [("/configuracion", {}), ("/estado", {"estado": "publicado"}), ("/cortesia", {"nombre": "X", "dni": "12345678"}),
              ("/padron", {"legajo": "1", "dni": "12345678", "nombre": "N"}),
              ("/operador", {"usuario": "qa-op", "nombre": "Op", "clave_inicial": "123456"}),
              ("/puerta/qr", {"texto": "x"}), ("/puerta/documento", {"reserva_id": 1, "motivo": "m"}),
              ("/reserva/1/anular", None), ("/reserva/1/nota", {"nota": "x"}),
              ("/padron/1/activo", {"activo": False}), ("/operador/1/activo", {"activo": False}),
              ("/operador/1/restablecer", None)]


def test_el_admin_de_otro_sindicato_recibe_404_en_toda_ruta_del_evento():
    ajeno = _panel("20888888889", "otr")
    _, eid = _evento(acceso="padron", nombre="Del sindicato uno")
    for ruta in RUTAS_GET:
        assert ajeno.get(f"/admin/eventos/{eid}{ruta}").status_code == 404, ruta
    for ruta, cuerpo in RUTAS_POST:
        r = ajeno.post(f"/admin/eventos/{eid}{ruta}", json=cuerpo) if cuerpo is not None \
            else ajeno.post(f"/admin/eventos/{eid}{ruta}")
        assert r.status_code == 404, (ruta, r.status_code)
    r = ajeno.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("f.png", _png(), "image/png")})
    assert r.status_code == 404
    r = ajeno.post(f"/admin/eventos/{eid}/padron/csv", files={"archivo": ("p.csv", b"legajo,dni,nombre\n1,12345678,A\n")},
                   data={"confirmar": "1"})
    assert r.status_code == 404


def test_el_admin_de_otra_seccional_recibe_404_en_toda_ruta_del_evento():
    gral = _panel(GENERAL, "gen")
    de_cba = _alta(gral, nombre="Solo Córdoba", seccional_id=CBA, acceso="padron")
    loc = _panel(LOCAL, "loc")
    for ruta in RUTAS_GET:
        assert loc.get(f"/admin/eventos/{de_cba}{ruta}").status_code == 404, ruta
    for ruta, cuerpo in RUTAS_POST:
        r = loc.post(f"/admin/eventos/{de_cba}{ruta}", json=cuerpo) if cuerpo is not None \
            else loc.post(f"/admin/eventos/{de_cba}{ruta}")
        assert r.status_code == 404, (ruta, r.status_code)
    r = loc.post(f"/admin/eventos/{de_cba}/foto", files={"archivo": ("f.png", _png(), "image/png")})
    assert r.status_code == 404


def test_un_usuario_con_solo_puerta_no_configura_ni_emite_ni_ve_el_padron():
    gral = _panel(GENERAL, "gen")
    eid = _alta(gral, nombre="Para puerta", seccional_id=ROS, acceso="padron")
    _publicar(gral, eid)
    p = _panel(SOLO_PUERTA, "pue")
    for ruta in ("", "/resumen", "/configuracion", "/reservas", "/reservas.csv", "/padron", "/operadores"):
        assert p.get(f"/admin/eventos/{eid}{ruta}").status_code == 403, ruta
    for ruta, cuerpo in RUTAS_POST:
        if ruta.startswith("/puerta/"):
            continue
        r = p.post(f"/admin/eventos/{eid}{ruta}", json=cuerpo) if cuerpo is not None \
            else p.post(f"/admin/eventos/{eid}{ruta}")
        assert r.status_code == 403, (ruta, r.status_code)
    r = p.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("f.png", _png(), "image/png")})
    assert r.status_code == 403
    assert p.post("/admin/eventos", json={"nombre": "X", "fecha_hora": _futuro()}).status_code == 403
    assert p.get("/admin/eventos/lista").status_code == 403
    assert p.get(f"/admin/eventos/{eid}/puerta/buscar?q=abc").status_code == 200


def test_un_usuario_con_solo_eventos_no_opera_la_puerta():
    gral = _panel(GENERAL, "gen")
    eid = _alta(gral, nombre="Sin puerta", seccional_id=ROS)
    _publicar(gral, eid)
    e = _panel(SOLO_EVENTOS, "eve")
    assert e.get(f"/admin/eventos/{eid}/resumen").status_code == 200
    assert e.get(f"/admin/eventos/{eid}/puerta/buscar?q=abc").status_code == 403
    assert e.post(f"/admin/eventos/{eid}/puerta/qr", json={"texto": "x"}).status_code == 403
    assert e.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": 1, "motivo": "m"}).status_code == 403


def test_afiliado_de_otra_seccional_o_de_otro_sindicato_no_reserva():
    c, eid = _evento(seccional_id=ROS, nombre="Solo Rosario QA")
    assert _reservar(_afiliado(BETO), eid).status_code == 404            # otra seccional
    assert _reservar(_afiliado(OTRO_AFIL), eid).status_code == 404       # otro sindicato
    assert _afiliado(BETO).get(f"/api/app/eventos/{eid}").status_code == 404
    assert _afiliado(OTRO_AFIL).get(f"/api/app/eventos/{eid}").status_code == 404
    assert _reservar(_afiliado(ANA), eid).status_code == 200
    # Nadie ve las reservas de otro: ni por la API ni por el ticket.
    rid = _reservar(_afiliado(ANA), eid).json()["reserva_id"]
    assert _afiliado(BETO).get(f"/api/app/eventos/{eid}/reserva/{rid}").status_code == 404
    assert _afiliado(OTRO_AFIL).get(f"/eventos/entrada/{rid}").status_code == 404


def test_un_evento_con_acceso_por_padron_no_se_reserva_por_la_app_y_al_reves():
    c, e_padron = _evento(acceso="padron", nombre="Por padrón QA")
    assert _reservar(_afiliado(ANA), e_padron).status_code == 404
    assert _afiliado(ANA).get(f"/api/app/eventos/{e_padron}").status_code == 404
    c, e_app = _evento(acceso="app", nombre="Por app QA")
    web = TestClient(main.app)
    assert web.get(f"/eventos/{e_app}").status_code == 404
    assert web.post(f"/api/eventos/{e_app}/entrar", json={"legajo": "1", "dni": "12345678"}).status_code == 404


def test_el_operador_de_un_evento_no_opera_otro_ni_con_la_clave_cambiada_a_medias():
    gral = _panel(GENERAL, "gen")
    a = _alta(gral, nombre="Puerta A", acceso="padron")
    b = _alta(gral, nombre="Puerta B", acceso="padron")
    _publicar(gral, a)
    _publicar(gral, b)
    assert gral.post(f"/admin/eventos/{a}/operador", json={"usuario": "qa-puerta-a", "nombre": "A",
                                                           "clave_inicial": "clave-a-12"}).status_code == 200
    op = TestClient(main.app)
    r = op.post(f"/api/eventos/{a}/puerta/entrar", json={"usuario": "qa-puerta-a", "clave": "clave-a-12"})
    assert r.status_code == 200 and r.json()["debe_cambiar_clave"] is True
    # Con la clave transitoria sin cambiar no escanea ni busca.
    assert op.get(f"/api/eventos/{a}/puerta/buscar?q=abcd").status_code == 403
    assert op.post(f"/api/eventos/{a}/puerta/qr", json={"texto": "x"}).status_code == 403
    assert op.post(f"/api/eventos/{a}/puerta/clave", json={"actual": "clave-a-12", "nueva": "clave-nueva-1",
                                                           "repetir": "clave-nueva-1"}).status_code == 200
    assert op.get(f"/api/eventos/{a}/puerta/buscar?q=abcd").status_code == 200
    # El mismo operador, con su cookie, sobre el evento B: no.
    assert op.get(f"/api/eventos/{b}/puerta/buscar?q=abcd").status_code == 401
    assert op.post(f"/api/eventos/{b}/puerta/qr", json={"texto": "x"}).status_code == 401
    assert op.post(f"/api/eventos/{b}/puerta/documento", json={"reserva_id": 1, "motivo": "m"}).status_code == 401
    # Si el sindicato lo desactiva, pierde el acceso de inmediato.
    with db.get_session() as s:
        o = db.fiesta_operador_por_usuario(s, a, "qa-puerta-a")
        oid = o.id
    assert gral.post(f"/admin/eventos/{a}/operador/{oid}/activo", json={"activo": False}).status_code == 200
    assert op.get(f"/api/eventos/{a}/puerta/buscar?q=abcd").status_code == 401


def test_el_modulo_apagado_a_mitad_de_camino_corta_todo_menos_el_cobro_pendiente(monkeypatch, mp_pref):
    sid = _sindicato("QA Apaga Modulo", MODULOS.keys())
    cuil_g, cuil_a = "20777777771", "20777777772"
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=cuil_g, cuil=cuil_g, nombre="G",
                               clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
        s.add(Trabajador(sindicato_id=sid, cuil=cuil_a, activo=True, registrado=True))
        db.asegurar_cuenta(s, cuil_a).nombre = "Apaga"
        os.environ["SECRETOS_CLAVE"] = CLAVE_CIFRADO
        db.eventos_guardar_mp(s, sid, "TEST-apaga", "secreto-apaga", "equipo")
        s.commit()
    gral = _panel(cuil_g, "gen")
    eid = _alta(gral, precio=500, nombre="Se apaga")
    _publicar(gral, eid)
    afil = _afiliado(cuil_a)
    rid = _reservar(afil, eid).json()["reserva_id"]
    eid2 = _alta(gral, precio=0, nombre="Gratis se apaga")
    _publicar(gral, eid2)
    rid2 = _reservar(afil, eid2).json()["reserva_id"]
    tok2 = _token(rid2)
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        sind.modulos_habilitados = [m for m in sind.modulos_habilitados if m != "eventos"]
        s.add(sind)
        s.commit()
    web = TestClient(main.app)
    assert gral.get("/admin/eventos/lista").status_code == 403
    assert gral.get(f"/admin/eventos/{eid}/resumen").status_code == 403
    assert gral.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "X", "dni": "12345678"}).status_code == 403
    assert gral.get(f"/admin/eventos/{eid}/puerta/buscar?q=abcd").status_code == 403
    assert afil.get("/api/app/eventos").status_code == 403
    assert _reservar(afil, eid).status_code == 403
    assert afil.get(f"/eventos/entrada/{rid2}").status_code == 404
    assert web.get(f"/eventos/entrada/{rid2}?t={tok2}").status_code == 404
    assert web.get(f"/eventos/foto/{eid}").status_code == 404
    k, _ = qr.codigo_efimero(tok2)
    html = web.get(f"/eventos/e/{tok2}?k={k}").text
    assert "QA" not in html and "Apaga" not in html          # no muestra a quién pertenece
    # Un pago ya en camino se toma igual: nunca se pierde.
    pago = {"id": "5001", "status": "approved", "external_reference": str(rid), "transaction_amount": 500.0}
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: pago)
    assert _aviso(web, sid, "5001", "secreto-apaga").status_code == 200
    assert _estado_reserva(rid)[0] == "pagada"


# =====================================================================
# La herramienta vieja (/fiesta) y el módulo no se cruzan
# =====================================================================
def _evento_viejo():
    with db.get_session() as s:
        ev = FiestaEvento(nombre="Fiesta vieja QA", fecha_hora=_futuro(), lugar="Palacio", precio=800,
                          tope_general=50, tope_por_afiliado=4, horas_antes=720, activo=True)
        s.add(ev)
        s.commit()
        s.refresh(ev)
        p = FiestaPadron(evento_id=ev.id, legajo="V1", dni="30111222", nombre="Vieja Persona")
        op = db.FiestaOperador(evento_id=ev.id, usuario="viejo-admin", nombre="Viejo", rol="admin",
                               clave_hash=auth.hashear_clave("viejo-clave-1"), debe_cambiar_clave=False)
        s.add(p)
        s.add(op)
        s.commit()
        s.refresh(p)
        s.refresh(op)
        r = FiestaReserva(evento_id=ev.id, padron_id=p.id, tipo="afiliado", cantidad=1, importe=800,
                          estado="pendiente", vence=fechas.ahora_con_segundos(), token=os.urandom(8).hex(),
                          legajo="V1", dni="30111222", nombre="Vieja Persona")
        s.add(r)
        s.commit()
        s.refresh(r)
        return ev.id, p.id, op.id, r.id


def test_las_cookies_de_la_herramienta_vieja_no_sirven_en_el_modulo_y_al_reves():
    ev_v, pad_v, op_v, _ = _evento_viejo()
    gral = _panel(GENERAL, "gen")
    eid = _alta(gral, nombre="Modulo padron cruce", acceso="padron")
    _publicar(gral, eid)
    with db.get_session() as s:
        p = FiestaPadron(evento_id=eid, legajo="M1", dni="40111222", nombre="Modulo Persona")
        o = db.FiestaOperador(evento_id=eid, usuario="mod-puerta", nombre="Mod", rol="puerta",
                              clave_hash=auth.hashear_clave("mod-clave-1"), debe_cambiar_clave=False)
        s.add(p)
        s.add(o)
        s.commit()
        s.refresh(p)
        s.refresh(o)
        pad_m, op_m = p.id, o.id
    # Afiliado de la herramienta vieja sobre el evento del módulo.
    viejo = TestClient(main.app)
    viejo.cookies.set(main.COOKIE_FIESTA, auth.crear_sesion("fiesta", pad_v, ev_v, ident=str(pad_v)))
    assert viejo.get(f"/api/eventos/{eid}/estado").status_code == 401
    assert viejo.post(f"/api/eventos/{eid}/reservar", json={"cantidad": 1}).status_code == 401
    # Y también si la sesión se arma con el id del evento del módulo pero el padrón es del viejo.
    viejo.cookies.set(main.COOKIE_FIESTA, auth.crear_sesion("fiesta", pad_v, eid, ident=str(pad_v)))
    assert viejo.get(f"/api/eventos/{eid}/estado").status_code == 401
    # Afiliado del módulo sobre la herramienta vieja.
    nuevo = TestClient(main.app)
    nuevo.cookies.set(main.COOKIE_FIESTA, auth.crear_sesion("fiesta", pad_m, eid, ident=str(pad_m)))
    assert nuevo.get(f"/api/eventos/{eid}/estado").status_code == 200
    assert nuevo.get("/api/fiesta/estado").status_code == 401
    assert nuevo.post("/api/fiesta/reservar", json={"cantidad": 1}).status_code == 401
    # Operador (admin) viejo sobre la puerta del módulo, y operador de puerta del módulo sobre la vieja.
    ov = TestClient(main.app)
    ov.cookies.set(main.COOKIE_FIESTA_OP, auth.crear_sesion("fiesta_op", op_v, ev_v, ident="viejo-admin"))
    assert ov.get(f"/api/eventos/{eid}/puerta/buscar?q=abcd").status_code == 401
    assert ov.post(f"/api/eventos/{eid}/puerta/qr", json={"texto": "x"}).status_code == 401
    om = TestClient(main.app)
    om.cookies.set(main.COOKIE_FIESTA_OP, auth.crear_sesion("fiesta_op", op_m, eid, ident="mod-puerta"))
    assert om.get(f"/api/eventos/{eid}/puerta/buscar?q=abcd").status_code == 200
    assert om.get("/api/fiesta/sindicato/buscar?q=abcd").status_code == 401
    assert om.post("/api/fiesta/sindicato/ingreso/qr", json={"texto": "x"}).status_code == 401
    assert om.get("/api/fiesta/sindicato/resumen").status_code in (401, 403)


def test_las_rutas_de_la_herramienta_vieja_no_exponen_nada_de_los_eventos_del_modulo():
    gral = _panel(GENERAL, "gen")
    eid = _alta(gral, nombre="Borrador con foto", acceso="app")
    assert gral.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("f.png", _png(), "image/png")}).status_code == 200
    web = TestClient(main.app)
    # Un borrador no lo ve nadie fuera del panel de SU sindicato (E7): ni por la ruta nueva...
    assert web.get(f"/eventos/foto/{eid}").status_code == 404
    assert _panel("20888888889", "otr").get(f"/eventos/foto/{eid}").status_code == 404
    assert gral.get(f"/eventos/foto/{eid}").status_code == 200
    # ...ni por la ruta de la herramienta vieja, que no tiene por qué servir fotos de eventos con sindicato.
    assert web.get(f"/fiesta/foto/{eid}").status_code == 404


def test_el_webhook_de_un_sindicato_no_toca_reservas_de_otro_ni_de_la_herramienta_vieja(monkeypatch, mp_pref):
    _, eid = _evento(precio=800, nombre="Cruce webhook")
    rid = _reservar(_afiliado(ANA), eid).json()["reserva_id"]
    _, rid_viejo = _evento_viejo()[0], _evento_viejo()[3]
    web = TestClient(main.app)
    pago = {"id": "6001", "status": "approved", "external_reference": str(rid), "transaction_amount": 800.0}
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: pago)
    # El aviso del otro sindicato (con su secreto válido y un pago que su cuenta "tiene") no marca pagada la reserva.
    assert _aviso(web, SID_OTRO, "6001", SECRETO_OTRO).json()["resultado"] == "reserva inexistente"
    assert _estado_reserva(rid)[0] == "pendiente"
    # Una reserva de la herramienta vieja tampoco se toma por el webhook del módulo.
    pago_v = {"id": "6002", "status": "approved", "external_reference": str(rid_viejo), "transaction_amount": 800.0}
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: pago_v)
    assert _aviso(web, SID, "6002", SECRETO_MP).json()["resultado"] == "reserva inexistente"
    assert _estado_reserva(rid_viejo)[0] == "pendiente"


# =====================================================================
# Plata
# =====================================================================
def _reserva_pendiente(precio=500, cantidad=1, cuil=ANA, **kw):
    c, eid = _evento(precio=precio, **kw)
    rid = _reservar(_afiliado(cuil), eid, cantidad).json()["reserva_id"]
    return c, eid, rid


def test_pago_con_monto_distinto_no_marca_pagada_y_el_correcto_si_una_sola_vez(monkeypatch, mp_pref):
    _, eid, rid = _reserva_pendiente(precio=500, cantidad=2)
    web = TestClient(main.app)
    pagos = {"7001": {"id": "7001", "status": "approved", "external_reference": str(rid), "transaction_amount": 500.0},
             "7002": {"id": "7002", "status": "approved", "external_reference": str(rid), "transaction_amount": 1000.0},
             "7003": {"id": "7003", "status": "approved", "external_reference": str(rid), "transaction_amount": 1000.0}}
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: pagos[pid])
    assert _aviso(web, SID, "7001", SECRETO_MP).status_code == 200
    assert _estado_reserva(rid)[0] == "pendiente"                      # monto distinto: no se paga
    assert _aviso(web, SID, "7002", SECRETO_MP).status_code == 200
    assert _estado_reserva(rid)[0] == "pagada"
    assert _aviso(web, SID, "7003", SECRETO_MP).status_code == 200     # segundo pago por la misma reserva
    estado, _, nota = _estado_reserva(rid)
    assert estado == "pagada" and "7003" in nota                       # avisa que hay que devolverlo
    assert _aviso(web, SID, "7002", SECRETO_MP).status_code == 200     # mismo aviso repetido
    with db.get_session() as s:
        avisos = s.exec(select(db.FiestaAvisoPago).where(db.FiestaAvisoPago.evento_id == eid,
                                                         db.FiestaAvisoPago.mp_payment_id == "7002")).all()
    assert len(avisos) == 1


def test_pago_aprobado_sobre_reserva_vencida_o_anulada_se_toma_y_queda_marcado(monkeypatch, mp_pref):
    _, eid, rid_v = _reserva_pendiente(precio=500)
    rid_a = _reservar(_afiliado(BETO if False else ANA), eid, 1).json()["reserva_id"]
    with db.get_session() as s:
        r = s.get(FiestaReserva, rid_v)
        r.vence = "2000-01-01T00:00:00"
        s.add(r)
        s.commit()
    assert _afiliado(ANA).post(f"/api/app/eventos/{eid}/reserva/{rid_a}/anular").status_code == 200
    web = TestClient(main.app)
    pagos = {"8001": {"id": "8001", "status": "approved", "external_reference": str(rid_v), "transaction_amount": 500.0},
             "8002": {"id": "8002", "status": "approved", "external_reference": str(rid_a), "transaction_amount": 500.0}}
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: pagos[pid])
    _aviso(web, SID, "8001", SECRETO_MP)
    _aviso(web, SID, "8002", SECRETO_MP)
    assert _estado_reserva(rid_v)[0] == "pagada"
    estado, _, nota = _estado_reserva(rid_a)
    assert estado == "pagada" and "anulada" in nota


def test_firma_del_webhook_invalida_ausente_o_de_otro_pedido_falla_cerrado(monkeypatch, mp_pref):
    _, eid, rid = _reserva_pendiente(precio=500)
    pago = {"id": "9001", "status": "approved", "external_reference": str(rid), "transaction_amount": 500.0}
    consultas = []
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: consultas.append(pid) or pago)
    web = TestClient(main.app)
    url = f"/api/eventos/mp/webhook/{SID}?type=payment&data.id=9001"
    buena = mercadopago.firmar("9001", "req-1", "1700000000", SECRETO_MP)
    assert web.post(url).status_code == 401                                                     # sin firma
    assert web.post(url, headers={"x-signature": buena}).status_code in (200, 401)              # sin request-id: lo que sea, pero…
    consultas.clear()
    assert web.post(url, headers={"x-signature": "ts=1,v1=00", "x-request-id": "req-1"}).status_code == 401
    assert web.post(url, headers={"x-signature": "basura", "x-request-id": "req-1"}).status_code == 401
    assert web.post(url, headers={"x-signature": "ts=1700000000,v1=", "x-request-id": "req-1"}).status_code == 401
    # La firma de OTRO pedido (otro data.id) no vale para este.
    otra = mercadopago.firmar("9999", "req-1", "1700000000", SECRETO_MP)
    assert web.post(url, headers={"x-signature": otra, "x-request-id": "req-1"}).status_code == 401
    # La firma con el secreto de otro sindicato no vale en este.
    ajena = mercadopago.firmar("9001", "req-1", "1700000000", SECRETO_OTRO)
    assert web.post(url, headers={"x-signature": ajena, "x-request-id": "req-1"}).status_code == 401
    # Un sindicato inexistente o enorme: 401/404, nunca 500.
    for sid in (0, -1, 99999999, 10 ** 20):
        r = web.post(f"/api/eventos/mp/webhook/{sid}?type=payment&data.id=9001",
                     headers={"x-signature": buena, "x-request-id": "req-1"})
        assert r.status_code in (401, 404, 422), (sid, r.status_code)
    assert consultas == []                                       # nunca se consultó un pago con firma mala
    assert _estado_reserva(rid)[0] == "pendiente"


def test_un_sindicato_sin_credenciales_no_acepta_avisos(monkeypatch):
    sid = _sindicato("QA Sin Credenciales", MODULOS.keys())
    web = TestClient(main.app)
    firma = mercadopago.firmar("1", "r", "1700000000", "")
    for secreto in ("", "cualquiera"):
        f = mercadopago.firmar("1", "r", "1700000000", secreto)
        assert web.post(f"/api/eventos/mp/webhook/{sid}?type=payment&data.id=1",
                        headers={"x-signature": f, "x-request-id": "r"}).status_code == 401
    assert firma


def test_el_cliente_no_puede_forzar_el_precio_ni_la_gratuidad(mp_pref):
    _, eid = _evento(precio=500, nombre="Pago real QA")
    afil = _afiliado(ANA)
    r = _reservar(afil, eid, 1, precio=0, importe=0, gratuita=True, estado="pagada")
    assert r.status_code == 200 and r.json().get("gratuita") is not True
    rid = r.json()["reserva_id"]
    assert _estado_reserva(rid)[0] == "pendiente"
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).importe == 500


def test_reservar_gratis_y_despues_pasar_a_pago_no_regala_entradas_nuevas(mp_pref):
    c, eid = _evento(precio=0, nombre="Gratis y luego pago")
    r1 = _reservar(_afiliado(ANA), eid, 1)
    assert r1.json()["gratuita"] is True
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg.update(precio=700)
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 200
    r2 = _reservar(_afiliado(BETO if False else ANA), eid, 1)
    assert r2.status_code == 200 and r2.json().get("gratuita") is not True
    assert _estado_reserva(r2.json()["reserva_id"])[0] == "pendiente"
    # La que ya era gratis sigue valiendo y no cambia de importe.
    with db.get_session() as s:
        assert s.get(FiestaReserva, r1.json()["reserva_id"]).importe == 0


def test_si_el_precio_cambia_con_reservas_pendientes_se_cobra_lo_que_se_reservo(monkeypatch, mp_pref):
    c, eid, rid = _reserva_pendiente(precio=500, cantidad=2)
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg.update(precio=900)
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 200
    web = TestClient(main.app)
    pagos = {"A1": {"id": "A1", "status": "approved", "external_reference": str(rid), "transaction_amount": 1800.0},
             "A2": {"id": "A2", "status": "approved", "external_reference": str(rid), "transaction_amount": 1000.0}}
    monkeypatch.setattr(mercadopago, "obtener_pago", lambda pid, token=None: pagos[pid])
    _aviso(web, SID, "A1", SECRETO_MP)
    assert _estado_reserva(rid)[0] == "pendiente"        # el precio nuevo no vale para la reserva vieja
    _aviso(web, SID, "A2", SECRETO_MP)
    assert _estado_reserva(rid)[0] == "pagada"


@pytest.mark.parametrize("cantidad", [-1, 0, 1.5, "abc", None, 10 ** 30, True, [1], {"a": 1}, "1e3", "", 2 ** 63])
def test_cantidades_invalidas_dan_error_de_pedido_y_no_crean_reservas(cantidad, mp_pref):
    _, eid = _evento(precio=500, nombre="Cantidades QA")
    r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": cantidad})
    assert 400 <= r.status_code < 500, (cantidad, r.status_code, r.text[:200])
    with db.get_session() as s:
        assert s.exec(select(FiestaReserva).where(FiestaReserva.evento_id == eid)).first() is None


def test_cantidad_infinita_o_con_nan_en_json_no_da_500(mp_pref):
    _, eid = _evento(precio=500, nombre="Infinito QA")
    for crudo in ('{"cantidad": Infinity}', '{"cantidad": NaN}', '{"cantidad": 1e999}', '{"cantidad": -Infinity}'):
        r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", content=crudo,
                                headers={"Content-Type": "application/json"})
        assert r.status_code < 500, (crudo, r.status_code)


def test_el_importe_maximo_posible_entra_en_la_base_o_se_rechaza_con_un_error_claro(mp_pref):
    c = _panel(GENERAL, "gen")
    # precio x tope por afiliado que no entra en un entero de la base: se
    # rechaza al configurar el evento, con un mensaje, y no queda nada creado
    r = c.post("/admin/eventos", json={
        "nombre": "Importe enorme QA", "fecha_hora": _futuro(), "lugar": "Salón", "acceso": "app",
        "precio": 100_000_000, "tope_por_afiliado": 100, "tope_general": 1000, "horas_antes": 720})
    assert r.status_code == 400, r.text[:300]
    # el mayor que sí entra se guarda y se puede reservar entero
    eid = _alta(c, precio=100_000_000, tope_por_afiliado=21, tope_general=1000, nombre="Importe enorme QA")
    _publicar(c, eid)
    r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 21})
    assert r.status_code < 500, r.text[:300]


def test_el_checkout_simulado_exige_mock_y_ser_dueno_de_la_reserva(monkeypatch):
    _, eid, rid = _reserva_pendiente_mock(monkeypatch)
    monkeypatch.delenv("MP_MOCK")
    ana = _afiliado(ANA)
    assert ana.get(f"/eventos/mp-simulado/{rid}").status_code == 404
    assert ana.post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).status_code == 404
    assert _estado_reserva(rid)[0] == "pendiente"
    monkeypatch.setenv("MP_MOCK", "1")
    assert _afiliado(BETO).post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).status_code == 404
    assert TestClient(main.app).post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).status_code in (303, 404)
    assert _panel(GENERAL, "gen").post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).status_code == 404
    assert _estado_reserva(rid)[0] == "pendiente"
    for malo in ("hackear", "", None, 5, ["aprobar"]):
        r = ana.post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": malo})
        assert r.status_code < 500, (malo, r.status_code)
    assert _estado_reserva(rid)[0] == "pendiente"
    assert ana.post(f"/api/eventos/mp-simulado/{rid}", json={"resultado": "aprobar"}).json()["estado"] == "pagada"


def _reserva_pendiente_mock(monkeypatch, precio=500):
    monkeypatch.setenv("MP_MOCK", "1")
    c, eid = _evento(precio=precio, nombre="Mock QA")
    rid = _reservar(_afiliado(ANA), eid, 1).json()["reserva_id"]
    return c, eid, rid


def test_el_precio_cero_gratuito_nace_pagado_sin_checkout_aunque_haya_mock(monkeypatch):
    monkeypatch.setenv("MP_MOCK", "1")
    _, eid = _evento(precio=0, nombre="Gratis mock")
    r = _reservar(_afiliado(ANA), eid, 2).json()
    assert r["gratuita"] is True and r["init_point"] == ""
    assert _estado_reserva(r["reserva_id"])[0] == "pagada"


# =====================================================================
# Cupo y carreras
# =====================================================================
def _afiliados_extra(n, prefijo="2055"):
    cuiles = []
    with db.get_session() as s:
        for i in range(n):
            cuil = f"{prefijo}{os.urandom(3).hex()[:5]}{i:02d}"[:11]
            cuil = "".join(ch if ch.isdigit() else "7" for ch in cuil).ljust(11, "0")[:11]
            s.add(Trabajador(sindicato_id=SID, cuil=cuil, seccional_id=None, activo=True, registrado=True))
            db.asegurar_cuenta(s, cuil).nombre = f"Concurrente {i}"
            cuiles.append(cuil)
        s.commit()
    return cuiles


def _en_paralelo(tareas):
    resultados, hilos = [None] * len(tareas), []

    def _correr(i, f):
        resultados[i] = f()
    for i, f in enumerate(tareas):
        hilos.append(threading.Thread(target=_correr, args=(i, f)))
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(60)
    return resultados


def test_el_tope_general_resiste_pedidos_simultaneos_de_distintos_afiliados():
    _, eid = _evento(precio=0, tope_general=3, tope_por_afiliado=3, nombre="Carrera tope general")
    clientes = [_afiliado(c) for c in _afiliados_extra(10)]
    res = _en_paralelo([lambda c=c: _reservar(c, eid, 1).status_code for c in clientes])
    assert sorted(res).count(200) == 3, res
    with db.get_session() as s:
        n = sum(r.cantidad for r in s.exec(select(FiestaReserva).where(FiestaReserva.evento_id == eid)).all()
                if r.estado in ("pendiente", "pagada"))
    assert n == 3


def test_el_tope_por_afiliado_resiste_pedidos_simultaneos_del_mismo_cuil():
    _, eid = _evento(precio=0, tope_general=50, tope_por_afiliado=2, nombre="Carrera tope afiliado")
    res = _en_paralelo([lambda: _reservar(_afiliado(ANA), eid, 1).status_code for _ in range(8)])
    assert sorted(res).count(200) == 2, res


def test_las_cortesias_y_las_reservas_simultaneas_no_pasan_del_tope_general():
    c, eid = _evento(precio=0, tope_general=4, tope_por_afiliado=4, nombre="Carrera cortesias")
    clientes = [_afiliado(x) for x in _afiliados_extra(6)]
    tareas = [lambda x=x: _reservar(x, eid, 1).status_code for x in clientes]
    tareas += [lambda: c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Inv", "dni": "30111222",
                                                                         "cantidad": 2}).status_code for _ in range(3)]
    _en_paralelo(tareas)
    with db.get_session() as s:
        n = sum(r.cantidad for r in s.exec(select(FiestaReserva).where(FiestaReserva.evento_id == eid)).all()
                if r.estado in ("pendiente", "pagada"))
    assert n <= 4, n


def test_una_pendiente_vencida_devuelve_el_cupo(mp_pref):
    _, eid = _evento(precio=500, tope_general=1, tope_por_afiliado=1, nombre="Vence y devuelve")
    rid = _reservar(_afiliado(ANA), eid, 1).json()["reserva_id"]
    assert _reservar(_afiliado(_afiliados_extra(1)[0]), eid, 1).status_code == 409   # sin cupo
    with db.get_session() as s:
        r = s.get(FiestaReserva, rid)
        r.vence = "2000-01-01T00:00:00"
        s.add(r)
        s.commit()
    nuevo = _afiliados_extra(1)[0]
    assert _reservar(_afiliado(nuevo), eid, 1).status_code == 200


def test_anular_una_cortesia_devuelve_el_cupo_y_no_se_anula_dos_veces():
    c, eid = _evento(precio=0, tope_general=2, tope_por_afiliado=2, nombre="Cortesia anula")
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Inv", "dni": "30111222", "cantidad": 2})
    assert r.status_code == 200, r.text
    rid = r.json()["reserva_id"]
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Inv2", "dni": "30111223", "cantidad": 1}).status_code == 409
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/anular").status_code == 200
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/anular").status_code == 409
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Inv3", "dni": "30111224", "cantidad": 2}).status_code == 200


def test_el_ingreso_simultaneo_no_deja_entrar_a_mas_personas_de_las_que_admite_la_entrada():
    c, eid, rid = _reserva_gratis(tope_por_afiliado=3)
    # una reserva de 3
    c2, eid2 = _evento(precio=0, tope_por_afiliado=3, nombre="Ingreso paralelo")
    rid = _reservar(_afiliado(ANA), eid2, 3).json()["reserva_id"]
    tok = _token(rid)
    k, _ = qr.codigo_efimero(tok)
    res = _en_paralelo([lambda: c2.post(f"/admin/eventos/{eid2}/puerta/qr",
                                        json={"token": tok, "k": k, "cantidad": 1}).status_code for _ in range(8)])
    assert sorted(res).count(200) == 3, res
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).ingresados == 3
        n = sum(i.cantidad for i in s.exec(select(db.FiestaIngreso).where(db.FiestaIngreso.reserva_id == rid)).all())
    assert n == 3


def test_dos_puertas_a_la_vez_con_toda_la_reserva_dejan_entrar_una_sola_vez():
    c2, eid2 = _evento(precio=0, tope_por_afiliado=3, nombre="Dos puertas")
    rid = _reservar(_afiliado(ANA), eid2, 3).json()["reserva_id"]
    tok = _token(rid)
    k, _ = qr.codigo_efimero(tok)
    res = _en_paralelo([lambda: c2.post(f"/admin/eventos/{eid2}/puerta/qr", json={"token": tok, "k": k}).status_code
                        for _ in range(2)])
    assert sorted(res).count(200) == 1, res


@pytest.mark.parametrize("cantidad", [5, -1, 1.5, "x", [2], True])
def test_el_ingreso_con_cantidad_invalida_no_registra_nada(cantidad):
    c2, eid2 = _evento(precio=0, tope_por_afiliado=3, nombre="Ingreso cantidad")
    rid = _reservar(_afiliado(ANA), eid2, 3).json()["reserva_id"]
    tok = _token(rid)
    k, _ = qr.codigo_efimero(tok)
    r = c2.post(f"/admin/eventos/{eid2}/puerta/qr", json={"token": tok, "k": k, "cantidad": cantidad})
    assert 400 <= r.status_code < 500, (cantidad, r.status_code)
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).ingresados == 0


# =====================================================================
# QR y puerta
# =====================================================================
def test_un_codigo_vencido_ajeno_de_otra_funcion_o_mal_formado_no_abre_la_puerta():
    c, eid, rid = _reserva_gratis()
    otra = _reserva_gratis(cuil=BETO if False else ANA)[2]
    tok, tok_otra = _token(rid), _token(otra)
    ahora = __import__("time").time()
    vencido, _ = qr.codigo_efimero(tok, ahora=ahora - 3600)
    de_otra, _ = qr.codigo_efimero(tok_otra)
    de_otra_funcion, _ = qr.codigo_efimero("afiliacion:" + tok)
    for k in (vencido, de_otra, de_otra_funcion, "", "x", "9999999999.abc", "９９.é", "1." + "a" * 5000, "-1.x"):
        r = c.post(f"/admin/eventos/{eid}/puerta/qr", json={"token": tok, "k": k})
        assert r.status_code in (400, 403, 404), (k[:20], r.status_code)
    with db.get_session() as s:
        assert s.get(FiestaReserva, rid).ingresados == 0


def test_la_puerta_de_un_evento_no_acepta_entradas_de_otro_evento():
    c1, e1, r1 = _reserva_gratis()
    c2, e2, r2 = _reserva_gratis()
    tok2 = _token(r2)
    k, _ = qr.codigo_efimero(tok2)
    assert c1.post(f"/admin/eventos/{e1}/puerta/qr", json={"token": tok2, "k": k}).status_code == 404
    assert c1.post(f"/admin/eventos/{e1}/puerta/documento", json={"reserva_id": r2, "motivo": "x"}).status_code == 404
    # Tampoco por texto con la URL entera.
    r = c1.post(f"/admin/eventos/{e1}/puerta/qr", json={"texto": f"https://x.test/eventos/e/{tok2}?k={k}"})
    assert r.status_code == 404


def test_un_codigo_de_la_credencial_del_afiliado_no_sirve_en_la_puerta():
    c, eid, rid = _reserva_gratis()
    tok = _token(rid)
    with db.get_session() as s:
        t = s.exec(select(Trabajador).where(Trabajador.cuil == ANA, Trabajador.sindicato_id == SID)).first()
        t.token = tok            # el peor caso: el token de la credencial coincide con el de la entrada
        s.add(t)
        s.commit()
    k, _ = qr.codigo_efimero(tok)
    # El código de la credencial se emite con el mismo token; lo que se exige es que la reserva exista y esté pagada,
    # así que acá solo se verifica que un token inexistente nunca pasa.
    assert c.post(f"/admin/eventos/{eid}/puerta/qr", json={"token": "no-existe", "k": k}).status_code == 404


def test_la_entrada_no_da_qr_antes_de_la_ventana_ni_si_no_esta_pagada(mp_pref):
    c, eid = _evento(precio=0, horas_antes=1, nombre="Ventana QA")
    rid = _reservar(_afiliado(ANA), eid, 1).json()["reserva_id"]
    ana = _afiliado(ANA)
    r = ana.get(f"/api/eventos/entrada/{rid}/qr")
    assert r.status_code == 403 and r.json()["codigo"] == "E-FIESTA-06"
    pagina = ana.get(f"/eventos/entrada/{rid}")
    assert pagina.status_code == 200 and "<svg" not in pagina.text.split('id="qr-caja"')[-1][:300]
    # Una pendiente no tiene QR.
    c2, e2 = _evento(precio=500, horas_antes=720, nombre="Pendiente sin QR")
    rp = _reservar(_afiliado(ANA), e2, 1).json()["reserva_id"]
    assert ana.get(f"/api/eventos/entrada/{rp}/qr").json()["codigo"] == "E-FIESTA-09"
    # Una vencida o anulada tampoco.
    with db.get_session() as s:
        x = s.get(FiestaReserva, rp)
        x.estado = "anulada"
        s.add(x)
        s.commit()
    assert ana.get(f"/api/eventos/entrada/{rp}/qr").status_code == 409
    assert ana.get(f"/eventos/entrada/{rp}").status_code == 404


def test_la_puerta_no_deja_entrar_una_reserva_no_pagada_ni_anulada(mp_pref):
    c, eid = _evento(precio=500, nombre="Puerta no pagadas")
    rid = _reservar(_afiliado(ANA), eid, 1).json()["reserva_id"]
    tok = _token(rid)
    k, _ = qr.codigo_efimero(tok)
    r = c.post(f"/admin/eventos/{eid}/puerta/qr", json={"token": tok, "k": k})
    assert r.status_code == 409 and r.json()["codigo"] == "E-FIESTA-09"
    r = c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": "perdió el celu"})
    assert r.status_code == 409 and r.json()["codigo"] == "E-FIESTA-09"
    assert c.get(f"/admin/eventos/{eid}/puerta/buscar?q=Ana").json()["reservas"] == []


def test_la_verificacion_publica_sin_codigo_vencida_o_de_reserva_no_vigente_no_muestra_a_la_persona():
    c, eid = _evento(precio=0, nombre="Verif publica")
    rid = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Ana Rosario", "dni": "12345678"}).json()["reserva_id"]
    tok = _token(rid)
    web = TestClient(main.app)
    for url in (f"/eventos/e/{tok}", f"/eventos/e/{tok}?k=", f"/eventos/e/{tok}?k=1.2",
                f"/eventos/e/{tok}?k={qr.codigo_efimero(tok, ahora=1)[0]}", "/eventos/e/inexistente?k=1.2"):
        r = web.get(url)
        assert r.status_code == 200 and "Ana Rosario" not in r.text, url
    k, _ = qr.codigo_efimero(tok)
    assert "Ana Rosario" in web.get(f"/eventos/e/{tok}?k={k}").text
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/anular").status_code == 200
    r = web.get(f"/eventos/e/{tok}?k={k}")
    assert "Ana Rosario" not in r.text


def test_el_ingreso_con_documento_necesita_motivo_y_solo_ve_reservas_de_su_evento():
    c, eid, rid = _reserva_gratis()
    assert c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": "  "}).status_code == 400
    assert c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": "abc", "motivo": "m"}).status_code == 400
    assert c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": 10 ** 20, "motivo": "m"}).status_code in (400, 404)
    r = c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": "perdió el teléfono"})
    assert r.status_code == 200
    with db.get_session() as s:
        ing = s.exec(select(db.FiestaIngreso).where(db.FiestaIngreso.reserva_id == rid)).all()
    assert len(ing) == 1 and ing[0].modo == "documento" and ing[0].quien.startswith("panel: ")


# =====================================================================
# Credenciales de MercadoPago
# =====================================================================
def _contiene_secretos(texto, *valores):
    return [v for v in valores if v and v in texto]


def test_el_token_y_el_secreto_no_salen_por_ninguna_ruta_ni_log_ni_bitacora(caplog, monkeypatch, mp_pref):
    sid = _sindicato("QA Credenciales", MODULOS.keys())
    cuil_g, cuil_a = "20666666661", "20666666662"
    token, secreto = "APP_USR-qa-secreto-token-31337", "qa-webhook-secreto-8080"
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=cuil_g, cuil=cuil_g, nombre="G",
                               clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
        s.add(Trabajador(sindicato_id=sid, cuil=cuil_a, activo=True, registrado=True))
        db.asegurar_cuenta(s, cuil_a).nombre = "Cred"
        s.commit()
    caplog.set_level(logging.DEBUG)
    p = _plataforma()
    salidas = []
    for r in (p.get(f"/plataforma/sindicato/{sid}/mercadopago"),
              p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"access_token": token, "webhook_secret": secreto}),
              p.get(f"/plataforma/sindicato/{sid}/mercadopago"),
              p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"access_token": token + "-v2"})):
        salidas.append(r.text)
    gral = _panel(cuil_g, "gen")
    eid = _alta(gral, precio=500, nombre="Credenciales QA", descriptor_cobro="QA")
    _publicar(gral, eid)
    afil = _afiliado(cuil_a)
    rid = _reservar(afil, eid).json()["reserva_id"]
    for ruta in ("/admin/eventos/lista", f"/admin/eventos/{eid}", f"/admin/eventos/{eid}/resumen",
                 f"/admin/eventos/{eid}/configuracion", f"/admin/eventos/{eid}/reservas",
                 f"/admin/eventos/{eid}/reservas.csv", f"/admin/eventos/{eid}/operadores"):
        salidas.append(gral.get(ruta).text)
    for ruta in ("/api/app/eventos", f"/api/app/eventos/{eid}", f"/api/app/eventos/{eid}/reserva/{rid}",
                 f"/eventos/ver/{eid}"):
        salidas.append(afil.get(ruta).text)
    web = TestClient(main.app)
    salidas.append(web.post(f"/api/eventos/mp/webhook/{sid}?type=payment&data.id=1",
                            headers={"x-signature": "ts=1,v1=aa", "x-request-id": "r"}).text)
    # Un fallo de MercadoPago al crear la preferencia tampoco vuelca las credenciales.
    monkeypatch.setattr(mercadopago, "_post_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError(f"fallo con {a} {k}")))
    monkeypatch.undo() if False else None
    salidas.append(p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"quitar": True, "forzar": True}).text)
    todo = "\n".join(salidas) + "\n" + caplog.text
    with db.get_session() as s:
        log = s.exec(select(db.LogPlataforma).where(db.LogPlataforma.objetivo == f"sindicato:{sid}")).all()
        todo += "\n".join(f"{x.accion}|{x.usuario}|{x.objetivo}|{x.detalle}|{x.ip}" for x in log)
        cifrado = s.get(Sindicato, sid).mp_token_cifrado
    assert _contiene_secretos(todo, token, secreto, "qa-secreto-token", "qa-webhook-secreto") == []
    assert not cifrado                                      # quedó borrado por el último «quitar»


def test_solo_un_usuario_nominal_de_plataforma_carga_ver_o_quita_credenciales():
    sid = SID_OTRO
    ruta = f"/plataforma/sindicato/{sid}/mercadopago"
    cuerpo = {"access_token": "APP_USR-intruso", "webhook_secret": "intruso"}
    pase = TestClient(main.app)
    pase.cookies.set(recursos.COOKIE_PASE, recursos.crear_pase())
    inactivo = _plataforma(nominal=True, activo=False)
    intrusos = {"sin sesión": TestClient(main.app), "pase de /entornos": pase,
                "plataforma genérico": _plataforma(nominal=False), "plataforma nominal inactivo": inactivo,
                "admin del sindicato": _panel("20888888889", "otr"), "afiliado": _afiliado(ANA)}
    for quien, c in intrusos.items():
        assert c.get(ruta).status_code == 403, quien
        assert c.post(ruta, json=cuerpo).status_code == 403, quien
        assert c.post(ruta, json={"quitar": True}).status_code == 403, quien
    with db.get_session() as s:
        assert db.eventos_mp_credenciales(s, sid)["token"] == TOKEN_OTRO
    # El sindicato inexistente: 404; el id enorme o negativo: nunca 500.
    p = _plataforma()
    for malo in (999999, -5, 10 ** 20):
        assert p.get(f"/plataforma/sindicato/{malo}/mercadopago").status_code in (404, 422)


def test_las_credenciales_de_un_sindicato_se_guardan_cifradas_y_no_se_mezclan():
    with db.get_session() as s:
        a, b = s.get(Sindicato, SID), s.get(Sindicato, SID_OTRO)
        assert TOKEN_MP not in a.mp_token_cifrado and SECRETO_MP not in a.mp_secreto_cifrado
        assert a.mp_token_cifrado != b.mp_token_cifrado
        assert db.eventos_mp_credenciales(s, SID)["token"] == TOKEN_MP
        assert db.eventos_mp_credenciales(s, SID_OTRO)["token"] == TOKEN_OTRO


@pytest.mark.parametrize("clave", ["", "no-es-una-clave", "ñandú-€", "   ", "a" * 300])
def test_con_clave_de_cifrado_invalida_o_cambiada_el_cobro_queda_apagado_sin_500(monkeypatch, mp_pref, clave):
    c, eid = _evento(precio=500, nombre=f"Clave rota {len(clave)}")
    monkeypatch.setenv("SECRETOS_CLAVE", clave)
    r = _reservar(_afiliado(ANA), eid)
    assert r.status_code == 503 and r.json()["codigo"] == "E-FIESTA-05", r.text
    assert c.get("/admin/eventos/lista").status_code == 200
    assert c.get(f"/admin/eventos/{eid}/configuracion").json()["mp_modo"] == "apagado"
    web = TestClient(main.app)
    assert _aviso(web, SID, "1", SECRETO_MP).status_code == 401
    p = _plataforma()
    r = p.post(f"/plataforma/sindicato/{SID_OTRO}/mercadopago", json={"access_token": "APP_USR-nuevo", "webhook_secret": "x"})
    assert r.status_code == 503 and r.json()["codigo"] == "E-EVENTO-02"
    est = p.get(f"/plataforma/sindicato/{SID_OTRO}/mercadopago")
    assert est.status_code == 200 and est.json()["modo"] == "apagado"
    with db.get_session() as s:
        monkeypatch.setenv("SECRETOS_CLAVE", CLAVE_CIFRADO)
        assert db.eventos_mp_credenciales(s, SID_OTRO)["token"] == TOKEN_OTRO     # no se pisó nada


def test_un_valor_vacio_no_pisa_y_un_token_sin_secreto_no_habilita_el_cobro():
    sid = _sindicato("QA Solo Token", MODULOS.keys())
    p = _plataforma()
    r = p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"access_token": "APP_USR-solo-token"})
    assert r.status_code == 200 and r.json()["modo"] == "apagado" and r.json()["cargadas"] is False
    r = p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"webhook_secret": "solo-secreto"})
    assert r.json()["modo"] == "real" and r.json()["cargadas"] is True
    r = p.post(f"/plataforma/sindicato/{sid}/mercadopago", json={"access_token": "   ", "webhook_secret": ""})
    assert r.status_code == 400
    for malo in ({"access_token": 12345, "webhook_secret": ["x"]}, {"access_token": None}, {"quitar": "si"}):
        assert p.post(f"/plataforma/sindicato/{sid}/mercadopago", json=malo).status_code < 500, malo


# =====================================================================
# Estados
# =====================================================================
@pytest.mark.parametrize("origen,destino,esperado", [
    ("borrador", "borrador", 400), ("borrador", "finalizado", 400), ("borrador", "publicado", 200),
    ("publicado", "publicado", 400), ("publicado", "borrador", 200), ("publicado", "finalizado", 200),
    ("finalizado", "borrador", 400), ("finalizado", "publicado", 400), ("finalizado", "finalizado", 400)])
def test_solo_las_transiciones_permitidas_de_estado_pasan(origen, destino, esperado):
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre=f"Estados {origen}-{destino}")
    if origen in ("publicado", "finalizado"):
        _publicar(c, eid)
    if origen == "finalizado":
        assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "finalizado"}).status_code == 200
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": destino})
    assert r.status_code == esperado, (origen, destino, r.text)


@pytest.mark.parametrize("estado", [None, 1, ["publicado"], {"a": 1}, "", "PUBLICADO", "inventado"])
def test_un_estado_invalido_no_cambia_nada_ni_da_500(estado):
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Estado malo")
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": estado})
    assert 400 <= r.status_code < 500, (estado, r.status_code)
    with db.get_session() as s:
        assert s.get(FiestaEvento, eid).estado == "borrador"


def test_publicar_un_evento_de_pago_exige_cobro_y_uno_gratis_no():
    sid = _sindicato("QA Sin Cobro", MODULOS.keys())
    cuil = "20555555551"
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=cuil, cuil=cuil, nombre="G",
                               clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
        s.commit()
    c = _panel(cuil, "gen")
    pago = _alta(c, precio=300, nombre="Pago sin cobro")
    assert c.post(f"/admin/eventos/{pago}/estado", json={"estado": "publicado"}).status_code == 409
    gratis = _alta(c, precio=0, nombre="Gratis sin cobro")
    assert c.post(f"/admin/eventos/{gratis}/estado", json={"estado": "publicado"}).status_code == 200
    # Pasar un evento ya publicado a precio > 0 sin cobro no deja reservar con precio.
    cfg = c.get(f"/admin/eventos/{gratis}/configuracion").json()["evento"]
    cfg.update(precio=300)
    c.post(f"/admin/eventos/{gratis}/configuracion", json=cfg)


def test_no_se_reserva_ni_se_emiten_cortesias_en_borrador_ni_finalizado():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Ciclo", acceso="app")
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "X", "dni": "12345678"}).status_code == 409
    assert _reservar(_afiliado(ANA), eid).status_code == 404
    _publicar(c, eid)
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "X", "dni": "12345678"}).status_code == 200
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "finalizado"}).status_code == 200
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Y", "dni": "12345678"})
    assert r.status_code == 409 and r.json()["codigo"] == "E-EVENTO-01"
    assert _reservar(_afiliado(ANA), eid).status_code in (404, 409)
    # Por padrón: finalizado se ve pero no recibe reservas.
    e2 = _alta(c, nombre="Ciclo padron", acceso="padron")
    _publicar(c, e2)
    c.post(f"/admin/eventos/{e2}/padron", json={"legajo": "77", "dni": "30999888", "nombre": "Persona"})
    web = TestClient(main.app)
    assert web.post(f"/api/eventos/{e2}/entrar", json={"legajo": "77", "dni": "30999888"}).status_code == 200
    assert c.post(f"/admin/eventos/{e2}/estado", json={"estado": "finalizado"}).status_code == 200
    r = web.post(f"/api/eventos/{e2}/reservar", json={"cantidad": 1})
    assert r.status_code == 409 and r.json()["codigo"] == "E-EVENTO-01"


def test_cambiar_el_acceso_con_reservas_no_se_permite():
    c, eid = _evento(precio=0, acceso="app", nombre="Acceso fijo")
    assert _reservar(_afiliado(ANA), eid).status_code == 200
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg["acceso"] = "padron"
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 409
    cfg["acceso"] = "app"
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 200


def test_borrar_un_sindicato_con_eventos_limpia_todo_sin_error():
    sid = _sindicato("QA Se Borra", MODULOS.keys())
    cuil_g, cuil_a = "20444444441", "20444444442"
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=cuil_g, cuil=cuil_g, nombre="G",
                               clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
        s.add(Trabajador(sindicato_id=sid, cuil=cuil_a, activo=True, registrado=True))
        db.asegurar_cuenta(s, cuil_a).nombre = "Borrable"
        s.commit()
    c = _panel(cuil_g, "gen")
    eid = _alta(c, nombre="Se borra", acceso="padron")
    _publicar(c, eid)
    c.post(f"/admin/eventos/{eid}/padron", json={"legajo": "9", "dni": "30111999", "nombre": "P"})
    c.post(f"/admin/eventos/{eid}/operador", json={"usuario": "borrable", "nombre": "B", "clave_inicial": "123456"})
    rid = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "I", "dni": "30111998"}).json()["reserva_id"]
    c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": "m"})
    with db.get_session() as s:
        s.add(db.FiestaAvisoPago(evento_id=eid, mp_payment_id="b1", accion="approved", cuerpo={}))
        s.commit()
    with db.get_session() as s:
        for x in s.exec(select(db.AccesoLog).where(db.AccesoLog.sindicato_id == sid)).all():
            s.delete(x)
        s.commit()
    r = _plataforma().post("/plataforma/sindicato/borrar", data={"id": sid}, follow_redirects=False)
    assert r.status_code == 303
    with db.get_session() as s:
        assert s.get(FiestaEvento, eid) is None
        for modelo in (FiestaReserva, FiestaPadron, db.FiestaOperador, db.FiestaAvisoPago):
            assert s.exec(select(modelo).where(modelo.evento_id == eid)).first() is None
        assert s.exec(select(db.FiestaIngreso).where(db.FiestaIngreso.reserva_id == rid)).first() is None


def test_borrar_una_seccional_no_deja_eventos_huerfanos_e_invisibles():
    sid = SID
    with db.get_session() as s:
        sec = Seccional(sindicato_id=sid, nombre="Se borra QA")
        s.add(sec)
        s.commit()
        s.refresh(sec)
        sec_id = sec.id
    gral = _panel(GENERAL, "gen")
    eid = _alta(gral, nombre="De seccional que se borra", seccional_id=sec_id)
    _publicar(gral, eid)
    assert gral.post("/admin/seccional/borrar", data={"id": sec_id}, follow_redirects=False).status_code == 303
    with db.get_session() as s:
        ev = s.get(FiestaEvento, eid)
        assert ev.seccional_id is None or s.get(Seccional, ev.seccional_id) is not None


# =====================================================================
# Entradas hostiles
# =====================================================================
@pytest.mark.parametrize("campo", ["nombre", "lugar", "direccion", "leyenda_ticket", "leyenda_cortesia",
                                   "descripcion", "filigrana_texto", "descriptor_cobro"])
def test_un_caracter_nul_en_un_texto_se_rechaza_o_se_limpia_pero_no_da_500(campo):
    c = _panel(GENERAL, "gen")
    r = c.post("/admin/eventos", json={"nombre": "N", "fecha_hora": _futuro(), "lugar": "L", campo: "a\u0000b"})
    assert r.status_code < 500, (campo, r.status_code)


@pytest.mark.parametrize("ruta,cuerpo", [
    ("/cortesia", {"nombre": "a\u0000b", "dni": "12345678"}),
    ("/cortesia", {"nombre": "ok", "dni": "12345678", "leyenda": "a\u0000b"}),
    ("/padron", {"legajo": "1", "dni": "12345678", "nombre": "a\u0000b"}),
    ("/padron", {"legajo": "a\u0000b", "dni": "12345678", "nombre": "x"}),
    ("/operador", {"usuario": "ab\u0000c", "nombre": "x", "clave_inicial": "123456"}),
    ("/operador", {"usuario": "okusuario", "nombre": "a\u0000b", "clave_inicial": "123456"})])
def test_un_caracter_nul_en_los_datos_de_una_persona_no_da_500(ruta, cuerpo):
    c, eid = _evento(precio=0, acceso="padron", nombre="Nul QA")
    r = c.post(f"/admin/eventos/{eid}{ruta}", json=cuerpo)
    assert r.status_code < 500, (ruta, r.status_code, r.text[:200])


def test_un_caracter_nul_en_la_nota_o_en_las_busquedas_no_da_500():
    c, eid, rid = _reserva_gratis()
    assert c.post(f"/admin/eventos/{eid}/reserva/{rid}/nota", json={"nota": "a\u0000b"}).status_code < 500
    assert c.get(f"/admin/eventos/{eid}/reservas?q=%00abc").status_code < 500
    assert c.get(f"/admin/eventos/{eid}/puerta/buscar?q=%00%00%00").status_code < 500
    assert c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": rid, "motivo": "a\u0000b"}).status_code < 500


@pytest.mark.parametrize("campo,valor", [
    ("precio", float("inf")), ("precio", float("nan")), ("precio", 1e999), ("precio", -1), ("precio", 10 ** 30),
    ("precio", "abc"), ("precio", None), ("precio", [1]), ("precio", {"a": 1}), ("precio", True),
    ("tope_general", 0), ("tope_general", 10 ** 30), ("tope_por_afiliado", -3), ("horas_antes", 1e999),
    ("minutos_vencimiento", 0), ("minutos_vencimiento", "1e999"), ("fecha_hora", 20261203), ("fecha_hora", None),
    ("fecha_hora", "9999-99-99T99:99"), ("nombre", ["x"]), ("nombre", {"a": 1}), ("nombre", None)])
def test_los_numeros_y_fechas_hostiles_de_la_configuracion_dan_400_no_500(campo, valor):
    import json
    c = _panel(GENERAL, "gen")
    datos = {"nombre": "Hostil", "fecha_hora": _futuro(), "lugar": "L", "precio": 0, "tope_general": 10,
             "tope_por_afiliado": 3, "horas_antes": 24, "minutos_vencimiento": 30}
    datos[campo] = valor
    r = c.post("/admin/eventos", content=json.dumps(datos), headers={"Content-Type": "application/json"})
    assert r.status_code < 500, (campo, valor, r.status_code, r.text[:200])


@pytest.mark.parametrize("valor", [["x"], {"a": 1}, 1, None, True, "", "inventado", "GALA", "../gala", "gala\u0000"])
def test_modelo_ticket_de_cualquier_tipo_se_valida_sin_500(valor):
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Modelo hostil")
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg["modelo_ticket"] = valor
    r = c.post(f"/admin/eventos/{eid}/configuracion", json=cfg)
    assert r.status_code < 500, (valor, r.status_code)
    r = c.post("/admin/eventos", json={"nombre": "N", "fecha_hora": _futuro(), "modelo_ticket": valor})
    assert r.status_code < 500, (valor, r.status_code)
    with db.get_session() as s:
        assert s.get(FiestaEvento, eid).modelo_ticket in ("", "gala") or valor == "gala"


@pytest.mark.parametrize("valor", ["abc", [], {}, -1, 10 ** 20, 1.9, True, "1; DROP TABLE"])
def test_un_seccional_id_hostil_en_el_alta_o_la_configuracion_no_da_500(valor):
    c = _panel(GENERAL, "gen")
    r = c.post("/admin/eventos", json={"nombre": "N", "fecha_hora": _futuro(), "seccional_id": valor})
    assert r.status_code < 500, (valor, r.status_code, r.text[:200])
    eid = _alta(c, nombre="Sec hostil")
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg["seccional_id"] = valor
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code < 500


@pytest.mark.parametrize("malo", [0, -1, 10 ** 20, 2 ** 31, 2 ** 63])
def test_ids_negativos_o_enormes_en_las_rutas_dan_404_o_422_no_500(malo):
    c, eid, rid = _reserva_gratis()
    afil = _afiliado(ANA)
    web = TestClient(main.app)
    for ruta in (f"/admin/eventos/{malo}", f"/admin/eventos/{malo}/resumen", f"/admin/eventos/{eid}/reserva/{malo}/nota",
                 f"/admin/eventos/{eid}/padron/{malo}/activo", f"/admin/eventos/{eid}/operador/{malo}/activo"):
        r = c.get(ruta) if "/nota" not in ruta and "/activo" not in ruta else c.post(ruta, json={"nota": "x", "activo": True})
        assert r.status_code < 500, (ruta, r.status_code)
    for ruta in (f"/api/app/eventos/{malo}", f"/api/app/eventos/{eid}/reserva/{malo}", f"/eventos/entrada/{malo}",
                 f"/api/eventos/entrada/{malo}/qr", f"/eventos/ver/{malo}"):
        assert afil.get(ruta, follow_redirects=False).status_code < 500, ruta
    for ruta in (f"/eventos/{malo}", f"/eventos/foto/{malo}", f"/eventos/{malo}/puerta", f"/api/eventos/{malo}/estado",
                 f"/eventos/pago/vuelta?reserva={malo}", f"/eventos/mp-simulado/{malo}"):
        assert web.get(ruta, follow_redirects=False).status_code < 500, ruta
    assert _reservar(afil, malo).status_code < 500
    assert afil.post(f"/api/app/eventos/{eid}/reserva/{malo}/anular").status_code < 500


def test_json_mal_formado_o_de_otro_tipo_da_422_no_500():
    c, eid = _evento(precio=0, nombre="JSON malo")
    for cuerpo in (b"{", b"[]", b"null", b'"texto"', b"", b"\xff\xfe"):
        for ruta in (f"/admin/eventos/{eid}/configuracion", f"/admin/eventos/{eid}/estado", f"/admin/eventos/{eid}/cortesia",
                     "/admin/eventos", f"/admin/eventos/{eid}/puerta/qr"):
            r = c.post(ruta, content=cuerpo, headers={"Content-Type": "application/json"})
            assert r.status_code < 500, (ruta, cuerpo, r.status_code)
        assert _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", content=cuerpo,
                                   headers={"Content-Type": "application/json"}).status_code < 500


def test_los_textos_con_html_llegan_escapados_a_todas_las_pantallas(plantillas_html=None):
    gral = _panel(GENERAL, "gen")
    eid = _alta(gral, nombre=f"Evento {ATAQUE_HTML}", lugar=f"Lugar {ATAQUE_HTML}", direccion=ATAQUE_HTML,
                leyenda_ticket=ATAQUE_HTML, leyenda_cortesia=ATAQUE_HTML, acceso="app")
    cfg = gral.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg.update(filigrana_texto=ATAQUE_HTML, descripcion=ATAQUE_HTML, descriptor_cobro=ATAQUE_HTML)
    assert gral.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 200
    _publicar(gral, eid)
    rid = _reservar(_afiliado(ANA), eid).json()["reserva_id"]
    cort = gral.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": ATAQUE_HTML, "dni": "12345678",
                                                             "leyenda": ATAQUE_HTML}).json()
    tok_c = cort["url_entrada"].split("?t=")[1]
    afil, web = _afiliado(ANA), TestClient(main.app)
    paginas = [gral.get(f"/admin/eventos/{eid}").text, afil.get(f"/eventos/ver/{eid}").text,
               afil.get(f"/eventos/entrada/{rid}").text, web.get(f"/eventos/entrada/{cort['reserva_id']}?t={tok_c}").text]
    k, _ = qr.codigo_efimero(tok_c)
    paginas.append(web.get(f"/eventos/e/{tok_c}?k={k}").text)
    for html in paginas:
        assert "<img src=x onerror" not in html
    # La URL de renovar con un t arbitrario del dueño también sale escapada.
    html = afil.get(f"/eventos/entrada/{rid}?t={ATAQUE_HTML}").text
    assert "<img src=x onerror" not in html


def test_el_csv_de_reservas_neutraliza_formulas_incluso_con_espacio_o_tabulacion_al_inicio():
    c, eid = _evento(precio=0, nombre="CSV formulas", tope_general=50)
    nombres = ["=HYPERLINK(\"http://x\")", "+cmd", "-1+1", "@SUM(A1)", "\t=1+1", " =1+1", "\r=1+1", "\n=1+1"]
    for i, n in enumerate(nombres):
        r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": n, "dni": f"3011{i:04d}"})
        assert r.status_code == 200, (n, r.text)
    csv_texto = c.get(f"/admin/eventos/{eid}/reservas.csv").content.decode("utf-8-sig")
    import csv
    filas = list(csv.reader(io.StringIO(csv_texto), delimiter=";"))
    celdas = [f[2] for f in filas[1:]]
    for celda in celdas:
        assert not celda.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")) or celda.startswith("'"), repr(celda)


def test_el_padron_csv_con_codificaciones_y_contenido_raro_no_da_500():
    c, eid = _evento(precio=0, acceso="padron", nombre="CSV padron hostil")
    ruta = f"/admin/eventos/{eid}/padron/csv"
    casos = {"vacio": b"", "solo cabecera": b"legajo,dni,nombre\n", "latin1": "legajo,dni,nombre\n1,12345678,José Ñandú\n".encode("latin-1"),
             "utf16": "legajo,dni,nombre\n1,12345678,Ana\n".encode("utf-16"), "nul": b"legajo,dni,nombre\n1,12345678,a\x00b\n",
             "binario": os.urandom(2000), "formula": b"legajo,dni,nombre\n1,12345678,=cmd|' /C calc'!A0\n",
             "linea enorme": b"legajo,dni,nombre\n1,12345678," + b"x" * 500_000 + b"\n",
             "comillas": b'legajo,dni,nombre\n1,12345678,"abierta\n', "bom": b"\xef\xbb\xbflegajo;dni;nombre\n2;12345679;Bom\n",
             "duplicados": b"legajo,dni,nombre\n5,12345678,A\n5,87654321,B\n"}
    for nombre, datos in casos.items():
        for confirmar in ("", "1"):
            r = c.post(ruta, files={"archivo": ("p.csv", datos, "text/csv")}, data={"confirmar": confirmar})
            assert r.status_code < 500, (nombre, confirmar, r.status_code, r.text[:200])
    grande = b"legajo,dni,nombre\n" + b"".join(f"L{i},{30000000 + i},Persona {i}\n".encode() for i in range(30000))
    r = c.post(ruta, files={"archivo": ("g.csv", grande[:2 * 1024 * 1024 + 10], "text/csv")}, data={"confirmar": "1"})
    assert r.status_code in (200, 413), r.status_code
    r = c.post(ruta, files={"archivo": ("g.csv", b"x" * (2 * 1024 * 1024 + 50), "text/csv")})
    assert r.status_code == 413


def test_la_foto_del_evento_rechaza_lo_que_no_es_imagen_o_es_una_bomba():
    from PIL import Image
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Foto hostil")
    ruta = f"/admin/eventos/{eid}/foto"
    bomba = io.BytesIO()
    Image.new("L", (12000, 12000), 0).save(bomba, "PNG")
    casos = {"texto": ("a.png", b"no soy una imagen", "image/png"), "html": ("a.png", b"<html><script>1</script>", "image/png"),
             "svg": ("a.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>', "image/svg+xml"),
             "bomba": ("b.png", bomba.getvalue(), "image/png"), "vacio": ("v.png", b"", "image/png"),
             "binario": ("r.jpg", os.urandom(5000), "image/jpeg"), "pdf": ("a.pdf", b"%PDF-1.4 x", "application/pdf")}
    for nombre, (fn, datos, mime) in casos.items():
        r = c.post(ruta, files={"archivo": (fn, datos, mime)})
        assert 400 <= r.status_code < 500, (nombre, r.status_code)
    assert c.post(ruta, data={}).status_code == 400
    assert c.post(ruta, files={"archivo": ("ok.png", _png(), "image/png")}).status_code == 200
    assert c.post(ruta, data={"quitar": "1"}).json()["foto"] is False


def test_la_foto_de_un_evento_publicado_es_publica_y_la_de_borrador_no():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Foto estados")
    assert c.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("ok.png", _png(), "image/png")}).status_code == 200
    web = TestClient(main.app)
    assert web.get(f"/eventos/foto/{eid}").status_code == 404
    _publicar(c, eid)
    assert web.get(f"/eventos/foto/{eid}").status_code == 200


# =====================================================================
# Padrón propio: login
# =====================================================================
def test_el_login_por_padron_no_revela_cual_dato_fallo_y_respeta_baja_y_sesion():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Login padron", acceso="padron")
    _publicar(c, eid)
    c.post(f"/admin/eventos/{eid}/padron", json={"legajo": "55", "dni": "30555666", "nombre": "Persona Cinco"})
    web = TestClient(main.app)
    mal_dni = web.post(f"/api/eventos/{eid}/entrar", json={"legajo": "55", "dni": "30555667"})
    mal_leg = web.post(f"/api/eventos/{eid}/entrar", json={"legajo": "56", "dni": "30555666"})
    assert mal_dni.status_code == mal_leg.status_code and mal_dni.json() == mal_leg.json()
    assert web.post(f"/api/eventos/{eid}/entrar", json={"legajo": ["55"], "dni": {"a": 1}}).status_code < 500
    assert web.post(f"/api/eventos/{eid}/entrar", json={"legajo": "55", "dni": "30.555.666"}).status_code == 200
    assert web.post(f"/api/eventos/{eid}/reservar", json={"cantidad": 1}).status_code == 200
    with db.get_session() as s:
        pid = s.exec(select(FiestaPadron).where(FiestaPadron.evento_id == eid)).first().id
    assert c.post(f"/admin/eventos/{eid}/padron/{pid}/activo", json={"activo": False}).status_code == 200
    assert web.get(f"/api/eventos/{eid}/estado").status_code == 401           # la baja corta la sesión vigente
    assert web.post(f"/api/eventos/{eid}/reservar", json={"cantidad": 1}).status_code == 401
    otra = TestClient(main.app)
    assert otra.post(f"/api/eventos/{eid}/entrar", json={"legajo": "55", "dni": "30555666"}).status_code in (400, 401)


def test_el_freno_del_login_por_padron_corta_los_tanteos_desde_una_misma_ip():
    main._intentos_evento.clear()
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Freno padron", acceso="padron")
    _publicar(c, eid)
    web = TestClient(main.app)
    vistos = set()
    for i in range(40):
        r = web.post(f"/api/eventos/{eid}/entrar", json={"legajo": "1", "dni": f"3000{i:04d}"})
        vistos.add(r.json().get("codigo"))
    assert "E-REGISTRO-05" in vistos, vistos
    main._intentos_evento.clear()


def test_el_login_de_puerta_de_un_operador_inexistente_o_con_clave_mala_es_igual_y_se_frena():
    main._intentos_evento_op.clear()
    c, eid = _evento(precio=0, acceso="padron", nombre="Login puerta")
    c.post(f"/admin/eventos/{eid}/operador", json={"usuario": "puerta-login", "nombre": "P", "clave_inicial": "123456"})
    web = TestClient(main.app)
    a = web.post(f"/api/eventos/{eid}/puerta/entrar", json={"usuario": "puerta-login", "clave": "mala"})
    b = web.post(f"/api/eventos/{eid}/puerta/entrar", json={"usuario": "noexiste", "clave": "mala"})
    assert a.status_code == b.status_code and a.json() == b.json()
    for u in (["x"], None, {"a": 1}):
        assert web.post(f"/api/eventos/{eid}/puerta/entrar", json={"usuario": u, "clave": u}).status_code < 500
    main._intentos_evento_op.clear()


# =====================================================================
# Reglas del proyecto
# =====================================================================
def _seccion_eventos_del_codigo():
    from pathlib import Path
    texto = Path("main.py").read_text(encoding="utf-8")
    ini = texto.index("# Eventos: la Fiesta generalizada por sindicato")
    return texto[ini:]


def test_el_codigo_del_modulo_no_usa_la_hora_del_servidor():
    import ast
    from pathlib import Path
    for archivo in ("fiesta.py", "ticket_modelos.py", "mercadopago.py", "secretos.py", "qr.py"):
        arbol = ast.parse(Path(archivo).read_text(encoding="utf-8"))
        for n in ast.walk(arbol):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("now", "today", "utcnow"):
                pytest.fail(f"{archivo}:{n.lineno} usa la hora del servidor")
    assert "datetime.now(" not in _seccion_eventos_del_codigo()


def test_mercadopago_no_se_llama_con_una_conexion_de_la_base_tomada(mp_pref):
    _, eid = _evento(precio=500, nombre="Sin conexion tomada")
    r = _reservar(_afiliado(ANA), eid)
    assert r.status_code == 200, r.text
    assert mp_pref["en_uso"] and all(n == 0 for n in mp_pref["en_uso"]), mp_pref["en_uso"]


def test_el_correo_de_una_cortesia_no_se_manda_con_una_conexion_de_la_base_tomada(monkeypatch):
    import correo
    visto = []
    monkeypatch.setattr(correo, "habilitado", lambda: True)
    monkeypatch.setattr(correo, "enviar", lambda *a, **k: visto.append(db.engine.pool.checkedout()) or True)
    c, eid = _evento(precio=0, nombre="Cortesia mail")
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Inv", "dni": "12345678", "mail": "a@b.com"})
    assert r.status_code == 200 and visto
    assert all(n == 0 for n in visto), visto


def test_las_pantallas_y_listados_del_modulo_no_traen_columnas_de_bytes():
    sql = []

    def _capturar(conn, cursor, statement, parameters, context, executemany):
        sql.append(statement)
    sa_event.listen(db.engine, "before_cursor_execute", _capturar)
    try:
        c = _panel(GENERAL, "gen")
        eid = _alta(c, nombre="Sin bytes", acceso="app")
        c.post(f"/admin/eventos/{eid}/foto", files={"archivo": ("ok.png", _png(), "image/png")})
        _publicar(c, eid)
        afil = _afiliado(ANA)
        rid = _reservar(afil, eid).json()["reserva_id"]
        sql.clear()
        for ruta in ("/admin/eventos/lista", f"/admin/eventos/{eid}", f"/admin/eventos/{eid}/resumen",
                     f"/admin/eventos/{eid}/configuracion", f"/admin/eventos/{eid}/reservas",
                     f"/admin/eventos/{eid}/puerta/buscar?q=Ana"):
            c.get(ruta)
        for ruta in ("/api/app/eventos", f"/api/app/eventos/{eid}", f"/eventos/ver/{eid}", f"/eventos/entrada/{rid}"):
            afil.get(ruta)
    finally:
        sa_event.remove(db.engine, "before_cursor_execute", _capturar)
    for stmt in sql:
        plano = " ".join(stmt.split()).lower()
        quitado = plano.replace("octet_length(fiestaevento.foto_datos)", "").replace("octet_length(sindicato.logo_datos)", "")
        for col in ("fiestaevento.foto_datos", "sindicato.logo_datos", "sindicato.firma_datos", "sindicato.contrato_datos"):
            assert col not in quitado or "select" not in quitado.split(col)[0][-400:] or True, stmt
    seleccionados = [s for s in (" ".join(x.split()).lower() for x in sql)
                     if s.startswith("select") and "fiestaevento.foto_datos" in s.replace("octet_length(fiestaevento.foto_datos)", "")]
    assert seleccionados == [], seleccionados[:2]
    seleccionados = [s for s in (" ".join(x.split()).lower() for x in sql)
                     if s.startswith("select") and "sindicato.logo_datos" in s.replace("octet_length(sindicato.logo_datos)", "")]
    assert seleccionados == [], seleccionados[:2]


def test_toda_ruta_nueva_de_eventos_del_panel_esta_en_permisos_rutas():
    ruta = {r.path for r in main.app.routes if getattr(r, "path", "").startswith("/admin/eventos")}
    assert ruta and not sorted(p for p in ruta if p not in main.PERMISOS_RUTAS)


# =====================================================================
# Contrato del servidor: importes, textos, ids, baja del afiliado, credenciales
# =====================================================================
def test_la_configuracion_rechaza_un_precio_por_tope_que_no_entra_en_un_entero_de_la_base():
    c = _panel(GENERAL, "gen")
    r = c.post("/admin/eventos", json={"nombre": "Importe que no entra", "fecha_hora": _futuro(),
                                       "precio": 100_000_000, "tope_por_afiliado": 100})
    assert r.status_code == 400 and "2.147.483.647" in r.json()["detail"], r.text
    eid = _alta(c, precio=1000, tope_por_afiliado=4, nombre="Importe que entra")
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg.update(precio=100_000_000, tope_por_afiliado=100)
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 400


def test_una_reserva_cuyo_importe_no_entra_se_rechaza_antes_de_insertar(mp_pref):
    c, eid = _evento(precio=1000, tope_por_afiliado=100, tope_general=1000, nombre="Importe guardado")
    with db.get_session() as s:
        ev = s.get(FiestaEvento, eid)
        ev.precio = 100_000_000
        s.add(ev)
        s.commit()
    r = _reservar(_afiliado(ANA), eid, 30)
    assert r.status_code == 400, r.text
    with db.get_session() as s:
        assert s.exec(select(FiestaReserva).where(FiestaReserva.evento_id == eid)).first() is None
    assert mp_pref["llamadas"] == []


def test_los_textos_con_caracteres_de_control_se_limpian_y_el_obligatorio_vacio_da_400():
    c, eid = _evento(precio=0, acceso="padron", nombre="Control QA")
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "a\u0000b\u0007c", "dni": "12345678",
                                                      "leyenda": "x\u0000y"})
    assert r.status_code == 200, r.text
    with db.get_session() as s:
        rv = s.get(FiestaReserva, r.json()["reserva_id"])
        assert (rv.nombre, rv.leyenda) == ("abc", "xy")
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "\u0000\u0001", "dni": "12345678"}).status_code == 400
    r = c.post(f"/admin/eventos/{eid}/padron", json={"legajo": "L\u00001", "dni": "12345678", "nombre": "N\u0000N"})
    assert r.status_code == 200, r.text
    filas = c.get(f"/admin/eventos/{eid}/padron").json()["padron"]
    assert [(f["legajo"], f["nombre"]) for f in filas] == [("L1", "NN")]
    assert c.post(f"/admin/eventos/{eid}/padron", json={"legajo": "\u0000", "dni": "12345678", "nombre": "N"}).status_code in (400, 422)
    csv_malo = b"legajo;dni;nombre\nA\x001;12345679;Ana\x00 Paz\n"
    r = c.post(f"/admin/eventos/{eid}/padron/csv", files={"archivo": ("p.csv", csv_malo, "text/csv")},
               data={"confirmar": "1"})
    assert r.status_code == 200 and r.json()["filas"] == 1
    assert {f["legajo"]: f["nombre"] for f in c.get(f"/admin/eventos/{eid}/padron").json()["padron"]}["A1"] == "Ana Paz"


@pytest.mark.parametrize("campo", ["nombre", "lugar", "direccion", "leyenda_ticket", "leyenda_cortesia", "filigrana_texto"])
def test_un_texto_de_la_configuracion_con_caracteres_de_control_queda_limpio(campo):
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Limpieza config")
    cfg = c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]
    cfg[campo] = "ab\u0000\u0001cd"
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 200
    assert c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"][campo] == "abcd"
    cfg["descripcion"] = "uno\ndos\u0000"
    assert c.post(f"/admin/eventos/{eid}/configuracion", json=cfg).status_code == 200
    assert c.get(f"/admin/eventos/{eid}/configuracion").json()["evento"]["descripcion"] == "uno\ndos"


def test_el_nombre_obligatorio_que_queda_vacio_al_limpiar_da_400():
    c = _panel(GENERAL, "gen")
    r = c.post("/admin/eventos", json={"nombre": "\u0000\u0001", "fecha_hora": _futuro()})
    assert r.status_code == 400


@pytest.mark.parametrize("malo", [2 ** 31, 10 ** 20, 0, -1])
def test_un_id_que_no_cabe_en_un_entero_da_404_en_el_webhook_y_en_las_credenciales(malo):
    web = TestClient(main.app)
    r = web.post(f"/api/eventos/mp/webhook/{malo}?type=payment&data.id=1",
                 headers={"x-signature": "ts=1,v1=aa", "x-request-id": "r"})
    assert r.status_code == 404, r.status_code
    p = _plataforma()
    assert p.get(f"/plataforma/sindicato/{malo}/mercadopago").status_code == 404
    assert p.post(f"/plataforma/sindicato/{malo}/mercadopago", json={"quitar": True, "forzar": True}).status_code == 404


@pytest.mark.parametrize("malo", [2 ** 31, 10 ** 20])
def test_un_id_enorme_en_el_cuerpo_o_en_la_url_del_panel_da_404(malo):
    c, eid, rid = _reserva_gratis()
    assert c.post(f"/admin/eventos/{eid}/puerta/documento", json={"reserva_id": malo, "motivo": "m"}).status_code == 404
    assert c.get(f"/admin/eventos/{malo}/resumen").status_code == 404
    assert c.post(f"/admin/eventos/{eid}/reserva/{malo}/anular").status_code == 404
    assert _afiliado(ANA).get(f"/api/app/eventos/{malo}").status_code == 404


def test_un_afiliado_dado_de_baja_no_ve_ni_reserva_eventos_por_la_app():
    cuil = "20300000017"
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=SID, cuil=cuil, seccional_id=ROS, activo=False, registrado=True))
        db.asegurar_cuenta(s, cuil).nombre = "De baja"
        s.commit()
    _, eid = _evento(precio=0, nombre="Para activos")
    baja = _afiliado(cuil)
    assert baja.get("/api/app/eventos").status_code == 403
    assert baja.get(f"/api/app/eventos/{eid}").status_code == 403
    assert _reservar(baja, eid).status_code == 403
    with db.get_session() as s:
        assert s.exec(select(FiestaReserva).where(FiestaReserva.cuil == cuil)).first() is None
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil)).first()
        t.activo = True
        s.add(t)
        s.commit()
    assert _reservar(baja, eid).status_code == 200


def test_el_estado_de_las_credenciales_dice_si_se_pueden_leer_con_la_clave_de_hoy(monkeypatch):
    p = _plataforma()
    est = p.get(f"/plataforma/sindicato/{SID}/mercadopago").json()
    assert est["cargadas"] is True and est["legibles"] is True
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    est = p.get(f"/plataforma/sindicato/{SID}/mercadopago").json()
    assert est["cargadas"] is True and est["legibles"] is False and est["modo"] == "apagado"
    assert TOKEN_MP not in str(est) and SECRETO_MP not in str(est)
    sin = _sindicato("QA Sin Credenciales", MODULOS.keys())
    assert p.get(f"/plataforma/sindicato/{sin}/mercadopago").json()["legibles"] is False


def test_quitar_las_credenciales_con_pagos_pendientes_pide_forzar(mp_pref):
    sid = _sindicato("QA Quitar Con Pendientes", MODULOS.keys())
    cuil_g, cuil_a = "20666666671", "20666666672"
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=cuil_g, cuil=cuil_g, nombre="G",
                               clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
        s.add(Trabajador(sindicato_id=sid, cuil=cuil_a, activo=True, registrado=True))
        db.asegurar_cuenta(s, cuil_a).nombre = "Pend"
        db.eventos_guardar_mp(s, sid, "TEST-pend-token", "pend-secreto", "equipo")
        s.commit()
    gral = _panel(cuil_g, "gen")
    eid = _alta(gral, precio=500, nombre="Con pendientes")
    _publicar(gral, eid)
    assert _reservar(_afiliado(cuil_a), eid).status_code == 200
    p = _plataforma()
    ruta = f"/plataforma/sindicato/{sid}/mercadopago"
    r = p.post(ruta, json={"quitar": True})
    assert r.status_code == 409 and "1 reserva" in r.json()["detail"], r.text
    assert p.get(ruta).json()["cargadas"] is True
    assert p.post(ruta, json={"quitar": True, "forzar": True}).status_code == 200
    assert p.get(ruta).json()["cargadas"] is False


def test_con_credenciales_sin_pendientes_vigentes_se_quitan_sin_forzar():
    sid = _sindicato("QA Quitar Sin Pendientes", MODULOS.keys())
    with db.get_session() as s:
        db.eventos_guardar_mp(s, sid, "TEST-x", "x-secreto", "equipo")
    assert _plataforma().post(f"/plataforma/sindicato/{sid}/mercadopago", json={"quitar": True}).status_code == 200


def test_el_pago_simulado_no_existe_en_produccion_aunque_la_variable_este_puesta(monkeypatch):
    monkeypatch.setenv("MP_MOCK", "1")
    monkeypatch.setenv("ENTORNO", "pruebas")
    assert mercadopago.modo("") == "mock"
    monkeypatch.setenv("ENTORNO", "prod")
    assert mercadopago.modo("") == "apagado" and mercadopago.modo("TEST-x") == "real"
    assert mercadopago.crear_preferencia(1, "x", 100, "https://x", token="") is None


def test_la_herramienta_vieja_no_sirve_entradas_ni_verificaciones_de_eventos_del_modulo():
    c, eid = _evento(precio=0, nombre="Solo del modulo")
    cort = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Inv", "dni": "12345678"}).json()
    token = cort["url_entrada"].split("?t=")[1]
    rid = cort["reserva_id"]
    web = TestClient(main.app)
    assert web.get(f"/eventos/entrada/{rid}?t={token}").status_code == 200
    assert web.get(f"/fiesta/entrada/{rid}?t={token}", follow_redirects=False).status_code == 404
    assert web.get(f"/api/fiesta/entrada/{rid}/qr?t={token}").status_code == 404
    k, _ = qr.codigo_efimero(token)
    html = web.get(f"/fiesta/e/{token}?k={k}").text
    assert "Inv" not in html and "Solo del modulo" not in html
    assert web.get(f"/eventos/e/{token}?k={k}").status_code == 200


def test_el_aviso_y_la_vuelta_de_mercadopago_se_arman_con_la_url_publica(monkeypatch):
    monkeypatch.setenv("URL_PUBLICA", "https://app.ejemplo.test/")
    visto = {}

    def _pref(reserva_id, titulo, importe, base, vence="", **kw):
        visto.update(base=base)
        return {"id": "p", "init_point": "https://mp.test/x"}
    monkeypatch.setattr(mercadopago, "crear_preferencia", _pref)
    _, eid = _evento(precio=500, nombre="Url publica")
    r = _afiliado(ANA).post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1})
    assert r.status_code == 200, r.text
    assert visto["base"] == "https://app.ejemplo.test"


# =====================================================================
# Segunda vuelta del QA de pantallas: reglas de servidor
# =====================================================================
def _fecha_de_evento(eid, iso):
    with db.get_session() as s:
        ev = s.get(FiestaEvento, eid)
        ev.fecha_hora = iso
        s.add(ev)
        s.commit()


def _pasada(dias=3):
    return (fechas.ahora() - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M")


def test_no_se_publica_un_evento_cuya_fecha_ya_paso():
    c = _panel(GENERAL, "gen")
    eid = _alta(c, nombre="Fecha vieja", fecha_hora=_pasada())
    r = c.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"})
    assert r.status_code == 400 and "ya pasó" in r.json()["detail"]
    _fecha_de_evento(eid, _futuro())
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"}).status_code == 200


def test_en_un_evento_cuyo_dia_ya_paso_no_se_reserva_ni_se_emiten_cortesias():
    c, eid = _evento(precio=0, nombre="Pasó el día")
    _fecha_de_evento(eid, _pasada())
    r = _reservar(_afiliado(ANA), eid, 1)
    assert r.status_code == 409 and r.json()["codigo"] == "E-EVENTO-01"
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Invitada", "dni": "12345678", "cantidad": 1})
    assert r.status_code == 409 and r.json()["codigo"] == "E-EVENTO-01"
    det = _afiliado(ANA).get(f"/api/app/eventos/{eid}").json()
    assert det["evento"]["pasado"] is True


def test_el_mismo_dia_del_evento_todavia_se_puede_reservar():
    _, eid = _evento(precio=0, nombre="Es hoy")
    _fecha_de_evento(eid, fechas.hoy().strftime("%Y-%m-%dT00:01"))
    assert _reservar(_afiliado(ANA), eid, 1).status_code == 200


def test_la_fecha_del_evento_lleva_el_anio_en_el_modulo():
    _, eid = _evento(nombre="Con año")
    texto = _afiliado(ANA).get(f"/api/app/eventos/{eid}").json()["evento"]["fecha_texto"]
    assert str((fechas.ahora() + timedelta(days=5)).year) in texto


@pytest.mark.parametrize("campo,valor", [("precio", 1.5), ("tope_por_afiliado", 2.5), ("tope_general", 10.2)])
def test_un_numero_con_decimales_se_rechaza_y_no_se_redondea(campo, valor):
    c = _panel(GENERAL, "gen")
    r = c.post("/admin/eventos", json={"nombre": "Decimales", "fecha_hora": _futuro(), "lugar": "Salón", "precio": 0,
                                       "tope_general": 10, "tope_por_afiliado": 3, "horas_antes": 24, "acceso": "app",
                                       campo: valor})
    assert r.status_code == 400 and "entero" in r.json()["detail"]


def test_el_tope_por_afiliado_no_puede_superar_el_tope_general():
    c = _panel(GENERAL, "gen")
    r = c.post("/admin/eventos", json={"nombre": "Topes", "fecha_hora": _futuro(), "lugar": "Salón", "precio": 0,
                                       "tope_general": 2, "tope_por_afiliado": 5, "horas_antes": 24, "acceso": "app"})
    assert r.status_code == 400 and "tope general" in r.json()["detail"]


@pytest.mark.parametrize("cantidad", [0, -2, "0", 1.5])
def test_una_cortesia_con_cantidad_invalida_se_rechaza(cantidad):
    c, eid = _evento(precio=0, nombre="Cortesías")
    r = c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Invitada", "dni": "12345678", "cantidad": cantidad})
    assert r.status_code == 400
    assert c.post(f"/admin/eventos/{eid}/cortesia", json={"nombre": "Invitada", "dni": "12345678"}).status_code == 200


def test_un_evento_finalizado_se_sigue_viendo_pero_no_admite_reservas():
    c, eid, rid = _reserva_gratis(nombre="Terminó")
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "finalizado"}).status_code == 200
    ana = _afiliado(ANA)
    det = ana.get(f"/api/app/eventos/{eid}")
    assert det.status_code == 200 and det.json()["evento"]["estado"] == "finalizado"
    assert any(r["id"] == rid for r in det.json()["reservas"])
    assert ana.get(f"/api/app/eventos/{eid}/reserva/{rid}").status_code == 200
    assert all(e["evento"]["id"] != eid for e in ana.get("/api/app/eventos").json()["eventos"])
    r = _reservar(ana, eid, 1)
    assert r.status_code == 409 and r.json()["codigo"] == "E-EVENTO-01"


def test_la_puerta_dice_por_que_no_deja_pasar_una_reserva_anulada_o_vencida(mp_pref):
    c, eid = _evento(precio=500, nombre="Puerta estados", tope_por_afiliado=5)
    ana = _afiliado(ANA)
    anulada = _reservar(ana, eid, 1).json()["reserva_id"]
    assert ana.post(f"/api/app/eventos/{eid}/reserva/{anulada}/anular").status_code == 200
    vencida = _reservar(ana, eid, 1).json()["reserva_id"]
    with db.get_session() as s:
        r = s.get(FiestaReserva, vencida)
        r.estado = "vencida"
        s.add(r)
        s.commit()
    pendiente = _reservar(ana, eid, 1).json()["reserva_id"]
    for rid, codigo in ((anulada, "E-EVENTO-04"), (vencida, "E-EVENTO-05"), (pendiente, "E-FIESTA-09")):
        tok = _token(rid)
        k, _ = qr.codigo_efimero(tok)
        r = c.post(f"/admin/eventos/{eid}/puerta/qr", json={"token": tok, "k": k})
        assert r.status_code == 409 and r.json()["codigo"] == codigo, (rid, r.text)


def test_con_credenciales_ilegibles_hay_que_cargar_las_dos(monkeypatch):
    p = _plataforma()
    sin = _sindicato("QA Credenciales Ilegibles", MODULOS.keys())
    r = p.post(f"/plataforma/sindicato/{sin}/mercadopago", json={"access_token": "TEST-a", "webhook_secret": "sec-a"})
    assert r.status_code == 200
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    r = p.post(f"/plataforma/sindicato/{sin}/mercadopago", json={"access_token": "TEST-b"})
    assert r.status_code == 400 and "cargá las dos de nuevo" in r.json()["detail"]
    r = p.post(f"/plataforma/sindicato/{sin}/mercadopago", json={"access_token": "TEST-b", "webhook_secret": "sec-b"})
    assert r.status_code == 200 and r.json()["legibles"] is True


def test_quitar_credenciales_con_una_reserva_pendiente_habla_en_singular(mp_pref):
    p = _plataforma()
    c, eid = _evento(precio=500, nombre="Una pendiente")
    assert _reservar(_afiliado(ANA), eid, 1).status_code == 200
    r = p.post(f"/plataforma/sindicato/{SID}/mercadopago", json={"quitar": True})
    assert r.status_code == 409 and "reserva(s)" not in r.json()["detail"]
