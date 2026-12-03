"""Módulo Eventos (PLAN_EVENTOS.md), las pantallas: la pestaña del panel, las pantallas
de gala parametrizadas, la pestaña de la app del afiliado y el bloque de MercadoPago
de la ficha del sindicato en plataforma.

Correr con: python -m pytest test_eventos_pantallas.py -q
"""
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ["PLATAFORMA_PASSWORD"] = "test-plataforma"

import pathlib
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import auth
import db
import fechas
import main
import secretos
from db import Area, PermisoUsuario, Seccional, Sindicato, Trabajador, UsuarioSindicato
from modulos import MODULOS

db.crear_tablas()

AQUI = pathlib.Path(__file__).parent
CLAVE_CIFRADO = secretos.generar_clave()
GENERAL, PUERTISTA, SIN_PERMISOS, SIN_MODULO = "20411111118", "20422222221", "27433333334", "20444444447"
ANA = "20300000019"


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


SID = _sindicato("Sindicato Eventos Pantallas", MODULOS.keys())
SID_SIN = _sindicato("Sindicato Pantallas Sin Eventos", [m for m in MODULOS if m != "eventos"])
with db.get_session() as _s:
    _sec = Seccional(sindicato_id=SID, nombre="Sede")
    _s.add(_sec)
    _s.commit()
    _s.refresh(_sec)
    _area = Area(sindicato_id=SID, seccional_id=_sec.id, nombre="Puerta")
    _s.add(_area)
    _s.commit()
    _s.refresh(_area)
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=GENERAL, cuil=GENERAL, nombre="General",
                            clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
    _pu = UsuarioSindicato(sindicato_id=SID, usuario=PUERTISTA, cuil=PUERTISTA, nombre="Puertista",
                           clave_hash=auth.hashear_clave("pue"), debe_cambiar_clave=False,
                           seccional_id=_sec.id, area_id=_area.id)
    _s.add(_pu)
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=SIN_PERMISOS, cuil=SIN_PERMISOS, nombre="Sin permisos",
                            clave_hash=auth.hashear_clave("sin"), debe_cambiar_clave=False))
    _s.add(UsuarioSindicato(sindicato_id=SID_SIN, usuario=SIN_MODULO, cuil=SIN_MODULO, nombre="Sin módulo",
                            clave_hash=auth.hashear_clave("mod"), debe_cambiar_clave=False, es_super_admin=True))
    _s.add(Trabajador(sindicato_id=SID, cuil=ANA, activo=True, registrado=True))
    db.asegurar_cuenta(_s, ANA).nombre = "Ana Pantallas"
    _s.commit()
    _s.refresh(_pu)
    _s.add(PermisoUsuario(usuario_id=_pu.id, seccion="eventos_puerta", tipo="agregar"))
    _s.commit()


def _panel(usuario, clave):
    c = TestClient(main.app)
    r = c.post("/admin/login", data={"usuario": usuario, "clave": clave})
    assert r.status_code in (200, 303), r.text
    return c


def _afiliado(cuil=ANA):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil))
    return c


def _futuro():
    return (fechas.ahora() + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")


def _evento(c, **kw):
    datos = {"nombre": "Evento pantallas", "fecha_hora": _futuro(), "lugar": "Salón", "precio": 0,
             "tope_general": 10, "tope_por_afiliado": 3, "horas_antes": 720, "acceso": "app"}
    datos.update(kw)
    r = c.post("/admin/eventos", json=datos)
    assert r.status_code == 200, r.text
    eid = r.json()["evento"]["id"]
    assert c.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"}).status_code == 200
    return eid


# ---------------------------------------------------------------------------
# B. El panel de /admin
# ---------------------------------------------------------------------------
def test_la_pestana_eventos_solo_con_modulo_y_permiso():
    html = _panel(GENERAL, "gen").get("/admin").text
    assert 'data-panel="eventos"' in html and 'id="panel-eventos"' in html
    assert re.search(r'id="panel-eventos"[^>]*data-todo="1"', html)
    assert 'data-panel="eventos"' not in _panel(SIN_PERMISOS, "sin").get("/admin").text
    assert 'data-panel="eventos"' not in _panel(SIN_MODULO, "mod").get("/admin").text


def test_la_pestana_va_justo_despues_de_beneficios():
    html = _panel(GENERAL, "gen").get("/admin").text
    i = html.index('data-panel="beneficios"')
    assert i < html.index('data-panel="eventos"') < html.index('data-panel="notificaciones"')


def test_quien_solo_tiene_la_puerta_ve_la_lista_y_no_la_configuracion():
    c = _panel(PUERTISTA, "pue")
    html = c.get("/admin").text
    assert 'data-panel="eventos"' in html
    assert re.search(r'id="panel-eventos"[^>]*data-todo="0"[^>]*data-puerta="1"', html) or \
        re.search(r'id="panel-eventos"[^>]*data-puerta="1"[^>]*data-todo="0"', html)
    assert 'id="ev-nuevo-abrir"' not in html, "sin el permiso de eventos no se crean eventos"
    assert c.get("/admin/eventos/puerta/lista").status_code == 200
    assert c.get("/admin/eventos/lista").status_code == 403
    eid = _evento(_panel(GENERAL, "gen"), nombre="Para la puerta")
    pagina = c.get(f"/admin/eventos/{eid}/puerta")
    assert pagina.status_code == 200
    assert 'data-rol="puerta"' in pagina.text
    assert 'id="form-config"' not in pagina.text and 'id="bloque-ticket"' not in pagina.text
    assert c.get(f"/admin/eventos/{eid}").status_code == 403


def test_el_formulario_de_alta_dice_que_cero_es_gratuito():
    txt = (AQUI / "templates" / "_admin_eventos.html").read_text(encoding="utf-8")
    assert "0 = gratuito, no pasa por el pago" in txt
    cfg = (AQUI / "templates" / "fiesta_sindicato.html").read_text(encoding="utf-8")
    assert "0 = gratuito, no pasa por el pago" in cfg


def test_la_configuracion_monta_el_selector_de_ticket():
    c = _panel(GENERAL, "gen")
    eid = _evento(c, nombre="Config ticket")
    html = c.get(f"/admin/eventos/{eid}").text
    assert 'id="bloque-ticket"' in html and "ticket_selector.js" in html
    assert 'id="form-config"' in html and 'id="barra-estado"' in html
    js = (AQUI / "static" / "fiesta" / "sindicato.js").read_text(encoding="utf-8")
    assert "TicketSelector.montar" in js and "modelo_ticket" in js and "ticket_con_foto" in js
    assert 'data-panel="1"' in html and 'data-modulo="1"' in html


# ---------------------------------------------------------------------------
# A. Las pantallas de gala, parametrizadas
# ---------------------------------------------------------------------------
def test_las_pantallas_de_gala_con_modulo_no_nombran_a_supara():
    c = _panel(GENERAL, "gen")
    eid = _evento(c, nombre="Sin marca ajena")
    paginas = [c.get(f"/admin/eventos/{eid}").text, _afiliado().get(f"/eventos/ver/{eid}").text]
    # El ticket (fiesta_entrada.html) tiene su propio plan y no entra acá.
    r = _afiliado().post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 1})
    assert r.status_code == 200, r.text
    tk = c.get(f"/admin/eventos/{eid}/reservas").json()["reservas"][0]["url_entrada"].split("?t=")[1]
    paginas.append(TestClient(main.app).get(f"/eventos/e/{tk}").text)
    for html in paginas:
        assert "supara" not in html.lower()
        assert "/api/fiesta" not in html
    assert "Sindicato Eventos Pantallas" in paginas[1]


def test_la_pantalla_del_afiliado_apunta_a_las_rutas_del_modulo():
    c = _panel(GENERAL, "gen")
    eid = _evento(c, nombre="Rutas del modulo")
    html = _afiliado().get(f"/eventos/ver/{eid}").text
    assert f'data-api="/api/app/eventos/{eid}"' in html
    assert "/eventos/foto/" in html or "/fiesta/foto/" not in html
    sind = c.get(f"/admin/eventos/{eid}").text
    assert f'data-api="/admin/eventos/{eid}"' in sind and 'data-web="/admin/eventos"' in sind


def test_sin_modulo_las_pantallas_de_gala_se_ven_como_antes():
    t = main.templates.env
    ev = dict(id=1, nombre="Fiesta", fecha_hora="2026-11-14T21:00", fecha_texto="sábado, 21:00", lugar="Palacio",
              precio=30000, tope_por_afiliado=4, horas_antes=24, foto=True)
    h = t.get_template("fiesta_afiliado.html").render(request=None, hay_evento=True, evento=ev, sesion=None,
                                                      mp_modo="mock")
    assert "/fiesta/foto/1" in h and "SUPARA" in h and "/eventos/foto/" not in h
    h = t.get_template("fiesta_sindicato.html").render(
        request=None, evento=ev, operador={"usuario": "x", "nombre": "N", "rol": "admin", "debe_cambiar_clave": False},
        mp_modo="mock")
    assert 'data-modulo' not in h and 'id="bloque-ticket"' not in h and "/fiesta/sindicato" in h


# ---------------------------------------------------------------------------
# C. La pestaña de la app del afiliado
# ---------------------------------------------------------------------------
def test_la_app_tiene_la_pestana_solo_con_el_modulo_y_al_final():
    html = _afiliado().get("/app").text
    assert 'data-tp="eventos"' in html and 'id="tp-eventos"' in html
    barra = html[html.index('<nav class="tabbar"'): html.index("</nav>", html.index('<nav class="tabbar"'))]
    assert barra.rstrip().endswith("</button>") and barra.rfind('data-tp="eventos"') > barra.rfind('data-tp="capacitacion"')
    assert re.search(r'class="tpanel" data-mov-vista id="tp-eventos"', html)
    sin = TestClient(main.app)
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=SID_SIN, cuil="20300000027", activo=True, registrado=True))
        db.asegurar_cuenta(s, "20300000027").nombre = "Sin Eventos"
        s.commit()
    sin.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=SID_SIN, ident="20300000027"))
    assert 'data-tp="eventos"' not in sin.get("/app").text


def test_la_portada_ofrece_el_acceso_a_eventos():
    html = _afiliado().get("/app/inicio").text
    assert 'href="/app?tab=eventos"' in html


APP_JS = (AQUI / "static" / "eventos_app.js").read_text(encoding="utf-8")


def test_el_js_de_la_app_usa_las_rutas_del_modulo_y_no_arma_html_con_datos():
    assert "/api/app/eventos" in APP_JS and "/eventos/entrada/" in APP_JS and "/eventos/ver/" in APP_JS or "pagar" in APP_JS
    for malo in ("innerHTML", "insertAdjacentHTML", "outerHTML", "document.write"):
        assert malo not in APP_JS, malo
    assert "textContent" in APP_JS
    assert "pedirJson" in APP_JS and "NumAR" in APP_JS


# ---------------------------------------------------------------------------
# D. Plataforma: MercadoPago de Eventos
# ---------------------------------------------------------------------------
def _plataforma():
    c = TestClient(main.app)
    with db.get_session() as s:
        usuario = f"eq{os.urandom(3).hex()}"
        u = db.UsuarioPlataforma(usuario=usuario, nombre="Equipo", clave_hash=auth.hashear_clave("x" * 12),
                                 debe_cambiar_clave=False, debe_completar_datos=False, rol="superadmin")
        s.add(u)
        s.commit()
        s.refresh(u)
        uid = u.id
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"], auth.crear_sesion("plataforma", id_usuario=uid, ident=usuario))
    return c


def test_el_bloque_de_mercadopago_esta_en_la_ficha_y_no_muestra_credenciales():
    c = _plataforma()
    with db.get_session() as s:
        db.eventos_guardar_mp(s, SID, "TEST-token-super-secreto", "secreto-webhook-super", "equipo")
    html = c.get("/plataforma").text
    assert 'id="evmp"' in html and "MercadoPago de Eventos" in html
    assert "TEST-token-super-secreto" not in html and "secreto-webhook-super" not in html
    estado = c.get(f"/plataforma/sindicato/{SID}/mercadopago")
    assert estado.status_code == 200 and estado.json()["cargadas"] is True
    assert "TEST-token-super-secreto" not in estado.text and "secreto-webhook-super" not in estado.text
    assert 'name="modulos_ofrecidos" value="eventos"' in html, "el módulo sigue en modulos_ofrecidos"


def test_el_js_de_plataforma_no_dibuja_valores_y_conoce_la_url_del_webhook():
    js = (AQUI / "static" / "eventos_plataforma.js").read_text(encoding="utf-8")
    assert "/api/eventos/mp/webhook/" in js and "/mercadopago" in js
    for malo in ("innerHTML", "insertAdjacentHTML", "outerHTML", "document.write"):
        assert malo not in js
    parcial = (AQUI / "templates" / "_plataforma_eventos_mp.html").read_text(encoding="utf-8")
    assert 'type="password"' in parcial
    assert not re.search(r'<input[^>]*\bname=', parcial), "los campos no viajan con «Guardar sindicato»"
    assert not re.search(r"<form", parcial)


# ---------------------------------------------------------------------------
# E. Estáticos: sellos, nada externo, los dos modelos
# ---------------------------------------------------------------------------
PLANTILLAS = ["_admin_eventos.html", "_plataforma_eventos_mp.html", "trabajador.html", "fiesta_sindicato.html",
              "fiesta_afiliado.html", "plataforma.html", "admin.html"]
NUEVOS = ["eventos_admin.js", "eventos_admin.css", "eventos_app.js", "eventos_app.css", "eventos_plataforma.js",
          "eventos_plataforma.css", "fiesta/eventos_sindicato.css", "temas/laguna-eventos.css",
          "temas/noticiero-eventos.css"]


def test_todo_static_nuevo_se_pide_con_sello():
    texto = "\n".join((AQUI / "templates" / p).read_text(encoding="utf-8") for p in PLANTILLAS)
    for nombre in NUEVOS:
        if nombre.startswith("temas/"):
            assert f"sello_static('temas/' ~ apariencia.tema ~ '-eventos.css')" in texto
            continue
        assert re.search(rf"/static/{re.escape(nombre)}\?v=\{{\{{ sello_static\('{re.escape(nombre)}'\) \}}\}}", texto), nombre
    for p in PLANTILLAS:
        for m in re.finditer(r'(?:src|href)="(/static/[^"?]*eventos[^"?]*)"', (AQUI / "templates" / p).read_text(encoding="utf-8")):
            assert False, f"{p}: {m.group(1)} sin sello"


def test_nada_externo_en_los_archivos_nuevos():
    for nombre in NUEVOS + ["_admin_eventos.html", "_plataforma_eventos_mp.html"]:
        ruta = AQUI / ("templates" if nombre.startswith("_") else "static") / nombre
        txt = ruta.read_text(encoding="utf-8")
        assert not re.search(r"https?://(?!www\.w3\.org)", txt.replace("https://www.mercadopago", "")), nombre
        assert "@import" not in txt and "cdn." not in txt.lower(), nombre


def test_los_dos_modelos_de_diseno_tienen_su_hoja():
    for modelo in ("laguna", "noticiero"):
        hoja = AQUI / "static" / "temas" / f"{modelo}-eventos.css"
        assert hoja.is_file(), modelo
        txt = hoja.read_text(encoding="utf-8")
        assert f'html[data-tema="{modelo}"] #tp-eventos' in txt
        otro = "noticiero" if modelo == "laguna" else "laguna"
        assert f'data-tema="{otro}"' not in txt
        assert "--ev-sel:" in txt and "--ev-hero:" in txt
    base = (AQUI / "static" / "eventos_app.css").read_text(encoding="utf-8")
    assert "#tp-eventos" in base
