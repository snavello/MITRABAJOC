"""Módulo Eventos (PLAN_EVENTOS.md), la parte que no es HTTP: los textos por
defecto de la marca, MercadoPago con credenciales por parámetro, las credenciales
cifradas por sindicato, el alcance por seccional, y la reserva generalizada
(gratuita, por la app, con el estado del evento).

Correr con: python -m pytest test_eventos.py -q
"""
import io
import json
import os

os.environ["ENTORNO"] = "pruebas"

from datetime import timedelta

import pytest

import db
import errores
import fechas
import fiesta
import mercadopago
import secretos
import ticket_modelos
from db import FiestaEvento, FiestaReserva, Seccional, Sindicato

db.crear_tablas()


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    for v in ("MP_ACCESS_TOKEN", "MP_WEBHOOK_SECRET", "MP_MOCK"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())


def _sindicato(nombre, modulos=("eventos",)):
    with db.get_session() as s:
        sind = Sindicato(nombre=nombre, slug=nombre.lower().replace(" ", "-"), color_base="#0f2240",
                         modulos_habilitados=list(modulos))
        s.add(sind)
        s.commit()
        s.refresh(sind)
        return sind.id


def _seccional(sid, nombre):
    with db.get_session() as s:
        x = Seccional(sindicato_id=sid, nombre=nombre)
        s.add(x)
        s.commit()
        s.refresh(x)
        return x.id


def _evento(sid, **kw):
    datos = dict(nombre="Evento", lugar="Salón", precio=0, tope_general=10, tope_por_afiliado=3,
                 sindicato_id=sid, estado="publicado", acceso="app",
                 fecha_hora=(fechas.ahora() + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"))
    datos.update(kw)
    with db.get_session() as s:
        e = FiestaEvento(**datos)
        s.add(e)
        s.commit()
        s.refresh(e)
        return e.id


# ---------- Textos por defecto (E9) ----------
def test_descriptor_y_filigrana_por_defecto():
    assert fiesta.descriptor_por_defecto("La Bancaria") == "LA BANCARIA"
    assert fiesta.descriptor_por_defecto("Sindicato de Peluqueros y Peluqueras de Argentina") == "SINDICATO DE PELUQUERO"
    assert fiesta.descriptor_por_defecto("") == "ENTRADAS"
    assert len(fiesta.descriptor_por_defecto("x" * 80)) <= fiesta.DESCRIPTOR_LARGO
    assert fiesta.filigrana_por_defecto("La Bancaria") == "LA BANCARIA"
    assert fiesta.filigrana_por_defecto("") == "ENTRADA"
    assert len(fiesta.filigrana_por_defecto("y" * 80)) <= 24


def test_el_qr_del_modulo_va_a_eventos_y_la_puerta_lee_los_dos_formatos():
    url = fiesta.contenido_qr("https://x.test/", "tok-1", "170.abc", "/eventos")
    assert url == "https://x.test/eventos/e/tok-1?k=170.abc"
    assert fiesta.leer_qr(url) == ("tok-1", "170.abc")
    assert fiesta.leer_qr("https://x.test/fiesta/e/tok-2?k=9.z") == ("tok-2", "9.z")


# ---------- Modelos de ticket (E17, E18) ----------
def test_modelo_de_ticket_raro_se_lee_como_gala():
    assert ticket_modelos.normalizar("") == ticket_modelos.GALA
    assert ticket_modelos.normalizar("inventado") == ticket_modelos.GALA
    assert not ticket_modelos.es_valido("inventado")
    clave = next(iter(ticket_modelos.MODELOS))
    assert ticket_modelos.es_valido(clave) and ticket_modelos.normalizar(clave) == clave
    sid = _sindicato("Eventos Modelo Raro")
    eid = _evento(sid, modelo_ticket="valor-viejo-que-ya-no-existe")
    with db.get_session() as s:
        d = db.fiesta_evento_dict(s, s.get(FiestaEvento, eid))
    assert d["modelo_ticket"] == ticket_modelos.GALA and d["ticket_con_foto"] is True


# ---------- MercadoPago por parámetro (E4, E12) ----------
class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_token_vacio_es_apagado_y_nunca_cae_a_las_variables(monkeypatch):
    monkeypatch.setenv("MP_ACCESS_TOKEN", "TEST-del-entorno")
    assert mercadopago.modo() == "real"                       # legado: variables
    assert mercadopago.modo("") == "apagado"                  # un sindicato sin credenciales
    assert mercadopago.modo("TEST-del-sindicato") == "real"
    assert mercadopago.crear_preferencia(1, "E", 10, "https://x.test", token="") is None


def test_el_mock_simula_para_todos_los_sindicatos(monkeypatch):
    monkeypatch.setenv("MP_MOCK", "1")
    assert mercadopago.modo("") == "mock"
    pref = mercadopago.crear_preferencia(7, "E ×2", 100, "http://localhost:8000", token="",
                                         rutas={"notificacion": "/api/eventos/mp/webhook/3",
                                                "vuelta": "/eventos/pago/vuelta",
                                                "simulado": "/eventos/mp-simulado"})
    assert pref == {"id": "MOCK-7", "init_point": "http://localhost:8000/eventos/mp-simulado/7"}


def test_preferencia_con_las_credenciales_y_rutas_del_sindicato(monkeypatch):
    visto = {}

    def _urlopen(pedido, timeout=0):
        visto["auth"] = pedido.get_header("Authorization")
        visto["cuerpo"] = json.loads(pedido.data.decode())
        return _Respuesta(json.dumps({"id": "p-1", "init_point": "https://mp.test/p-1"}).encode())
    monkeypatch.setattr(mercadopago.urllib.request, "urlopen", _urlopen)
    pref = mercadopago.crear_preferencia(
        42, "Evento ×2", 5000, "https://pruebas.test/", "", token="TEST-del-sindicato",
        descriptor="LA BANCARIA",
        rutas={"notificacion": "/api/eventos/mp/webhook/3", "vuelta": "/eventos/pago/vuelta",
               "simulado": "/eventos/mp-simulado"})
    assert pref["id"] == "p-1"
    assert visto["auth"] == "Bearer TEST-del-sindicato"
    c = visto["cuerpo"]
    assert c["notification_url"] == "https://pruebas.test/api/eventos/mp/webhook/3"
    assert c["back_urls"]["success"].startswith("https://pruebas.test/eventos/pago/vuelta?reserva=42")
    assert c["statement_descriptor"] == "LA BANCARIA"


def test_limpiar_descriptor():
    assert mercadopago.limpiar_descriptor("  la bancaria!!  ", 22) == "LA BANCARIA"
    assert len(mercadopago.limpiar_descriptor("a" * 50, 22)) <= 22


# ---------- Credenciales cifradas por sindicato (E4, E11) ----------
def test_las_credenciales_se_guardan_cifradas_y_no_se_muestran():
    sid = _sindicato("Eventos Credenciales")
    with db.get_session() as s:
        assert db.eventos_mp_estado(s, sid)["cargadas"] is False
        assert db.eventos_mp_modo(s, sid) == "apagado"
        assert db.eventos_guardar_mp(s, sid, "APP_USR-token-secreto", "secreto-webhook", "equipo")
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        assert "APP_USR" not in sind.mp_token_cifrado and sind.mp_token_cifrado
        assert "secreto-webhook" not in sind.mp_secreto_cifrado
        estado = db.eventos_mp_estado(s, sid)
        assert estado["cargadas"] and estado["cargado_por"] == "equipo" and estado["modo"] == "real"
        assert "APP_USR" not in json.dumps(estado) and "secreto-webhook" not in json.dumps(estado)
        assert db.eventos_mp_credenciales(s, sid) == {"token": "APP_USR-token-secreto",
                                                      "secreto": "secreto-webhook"}
        # Un valor vacío no pisa el que ya estaba.
        db.eventos_guardar_mp(s, sid, "", "otro-secreto", "equipo2")
        c = db.eventos_mp_credenciales(s, sid)
        assert c["token"] == "APP_USR-token-secreto" and c["secreto"] == "otro-secreto"
        db.eventos_quitar_mp(s, sid, "equipo2")
        assert db.eventos_mp_estado(s, sid)["cargadas"] is False
        assert db.eventos_mp_modo(s, sid) == "apagado"


def test_sin_clave_de_cifrado_no_se_guarda_nada(monkeypatch):
    sid = _sindicato("Eventos Sin Clave")
    monkeypatch.delenv("SECRETOS_CLAVE")
    with db.get_session() as s:
        with pytest.raises(secretos.ErrorSecretos):
            db.eventos_guardar_mp(s, sid, "APP_USR-x", "y", "equipo")
        assert db.eventos_mp_estado(s, sid)["cargadas"] is False
        assert db.eventos_mp_estado(s, sid)["cifrado_disponible"] is False


def test_solo_con_token_y_secreto_el_cobro_es_real():
    sid = _sindicato("Eventos Medio Cargado")
    with db.get_session() as s:
        db.eventos_guardar_mp(s, sid, "APP_USR-solo-token", "", "equipo")
        assert db.eventos_mp_modo(s, sid) == "apagado"         # sin secreto no se confirmaría el pago


def test_un_cambio_de_la_clave_deja_las_credenciales_ilegibles_sin_romper(monkeypatch):
    sid = _sindicato("Eventos Clave Rotada")
    with db.get_session() as s:
        db.eventos_guardar_mp(s, sid, "APP_USR-t", "s", "equipo")
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())
    with db.get_session() as s:
        assert db.eventos_mp_credenciales(s, sid) == {"token": "", "secreto": ""}
        assert db.eventos_mp_modo(s, sid) == "apagado"


# ---------- Alcance por seccional (E8) ----------
def test_alcance_en_la_consulta_y_generales_de_lectura():
    sid = _sindicato("Eventos Alcance")
    ros, cba = _seccional(sid, "Rosario"), _seccional(sid, "Córdoba")
    general = _evento(sid, nombre="General")
    de_ros = _evento(sid, nombre="De Rosario", seccional_id=ros)
    de_cba = _evento(sid, nombre="De Córdoba", seccional_id=cba)
    otro = _evento(_sindicato("Eventos Alcance Ajeno"), nombre="Ajeno")
    with db.get_session() as s:
        todos = {e["nombre"]: e for e in db.eventos_del_sindicato(s, sid, None)}
        assert set(todos) == {"General", "De Rosario", "De Córdoba"}
        assert all(e["propio"] for e in todos.values())
        locales = {e["nombre"]: e for e in db.eventos_del_sindicato(s, sid, {ros})}
        assert set(locales) == {"General", "De Rosario"}
        assert locales["De Rosario"]["propio"] and not locales["General"]["propio"]
        assert locales["De Rosario"]["seccional"] == "Rosario"
        assert {e["nombre"] for e in db.eventos_del_sindicato(s, sid, set())} == {"General"}
        assert db.evento_de_sindicato(s, sid, de_cba, {ros}) is None        # otra seccional
        assert db.evento_de_sindicato(s, sid, otro, None) is None           # otro sindicato
        ev, propio = db.evento_de_sindicato(s, sid, general, {ros})
        assert ev.id == general and propio is False
        ev, propio = db.evento_de_sindicato(s, sid, de_ros, {ros})
        assert propio is True


def test_el_afiliado_ve_solo_publicados_por_la_app_de_su_seccional():
    sid = _sindicato("Eventos Afiliado")
    ros, cba = _seccional(sid, "Rosario"), _seccional(sid, "Córdoba")
    _evento(sid, nombre="General")
    _evento(sid, nombre="Rosario", seccional_id=ros)
    _evento(sid, nombre="Córdoba", seccional_id=cba)
    _evento(sid, nombre="Borrador", estado="borrador")
    _evento(sid, nombre="Terminado", estado="finalizado")
    _evento(sid, nombre="Con padrón propio", acceso="padron")
    with db.get_session() as s:
        assert [e.nombre for e in db.eventos_para_afiliado(s, sid, ros)] == ["General", "Rosario"]
        assert [e.nombre for e in db.eventos_para_afiliado(s, sid, None)] == ["General"]
        assert db.evento_para_afiliado(s, sid, ros, db.eventos_para_afiliado(s, sid, cba)[1].id) is None


# ---------- Reserva generalizada ----------
def _app(eid, cuil, cantidad, nombre="Ana"):
    with db.get_session() as s:
        ev = s.get(FiestaEvento, eid)
        return db.fiesta_crear_reserva_app(s, ev, cuil, nombre, None, cantidad)


def test_un_evento_gratuito_nace_pagado_y_sigue_sujeto_al_cupo():
    sid = _sindicato("Eventos Gratis")
    eid = _evento(sid, precio=0, tope_general=3, tope_por_afiliado=2)
    r = _app(eid, "20111111112", 2)
    assert r.estado == "pagada" and r.importe == 0 and r.vence == "" and r.cuil == "20111111112"
    with pytest.raises(errores.ErrorApp) as e:
        _app(eid, "20111111112", 1)                            # tope por afiliado (por CUIL)
    assert e.value.codigo == "E-FIESTA-03"
    _app(eid, "27222222228", 1)
    with pytest.raises(errores.ErrorApp) as e:
        _app(eid, "20333333334", 1)                            # cupo general
    assert e.value.codigo == "E-FIESTA-02"


def test_un_evento_con_precio_nace_pendiente_y_vence():
    sid = _sindicato("Eventos Con Precio")
    eid = _evento(sid, precio=1000, minutos_vencimiento=20)
    r = _app(eid, "20111111112", 2)
    assert r.estado == "pendiente" and r.importe == 2000 and r.vence
    with db.get_session() as s:
        assert db.fiesta_disponibles(s, s.get(FiestaEvento, eid), None, "20111111112") == 1


def test_solo_un_evento_publicado_recibe_reservas_y_cortesias():
    sid = _sindicato("Eventos Estado")
    for estado in ("borrador", "finalizado"):
        eid = _evento(sid, estado=estado)
        with pytest.raises(errores.ErrorApp) as e:
            _app(eid, "20111111112", 1)
        assert e.value.codigo == "E-EVENTO-01"
        with db.get_session() as s:
            with pytest.raises(errores.ErrorApp) as e:
                db.fiesta_crear_cortesia(s, s.get(FiestaEvento, eid), "Invitada", "12345678", 1, "", "panel")
            assert e.value.codigo == "E-EVENTO-01"


def test_los_pagos_de_otro_ambito_no_se_toman():
    """La herramienta vieja (sin sindicato) y cada sindicato son mundos aparte."""
    import main
    sid, otro = _sindicato("Eventos Pago A"), _sindicato("Eventos Pago B")
    eid = _evento(sid, precio=500)
    r = _app(eid, "20111111112", 1)
    pago = {"id": "999", "status": "approved", "external_reference": str(r.id),
            "transaction_amount": 500.0}
    with db.get_session() as s:
        assert main._ev_procesar_pago(s, pago, otro)["resultado"] == "reserva inexistente"
        assert main._ev_procesar_pago(s, pago, None)["resultado"] == "reserva inexistente"
        assert s.get(FiestaReserva, r.id).estado == "pendiente"
        assert main._ev_procesar_pago(s, pago, sid)["estado"] == "pagada"


# ---------- Borrado del sindicato ----------
def test_borrar_el_sindicato_se_lleva_sus_eventos():
    sid = _sindicato("Eventos Borrar")
    eid = _evento(sid, precio=0)
    _app(eid, "20111111112", 1)
    with db.get_session() as s:
        s.add(db.FiestaOperador(evento_id=eid, usuario="p1", rol="puerta", clave_hash="x"))
        s.add(db.FiestaPadron(evento_id=eid, legajo="1", dni="12345678", nombre="X"))
        s.commit()
    with db.get_session() as s:
        db.eventos_borrar_del_sindicato(s, sid)
        s.commit()
    with db.get_session() as s:
        assert s.get(FiestaEvento, eid) is None
        assert s.exec(db.select(FiestaReserva).where(FiestaReserva.evento_id == eid)).first() is None
        assert s.exec(db.select(db.FiestaOperador).where(db.FiestaOperador.evento_id == eid)).first() is None
        assert s.exec(db.select(db.FiestaPadron).where(db.FiestaPadron.evento_id == eid)).first() is None
