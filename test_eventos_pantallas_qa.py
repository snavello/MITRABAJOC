"""Módulo Eventos, segunda vuelta del QA de pantallas: lo que se lee en el HTML, el JS y el CSS
que sirve la app (el logo del ticket, la fecha con año, el sello, la puerta, la ficha de
plataforma, las pestañas con teclado).

Correr con: python -m pytest test_eventos_pantallas_qa.py -q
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
import fiesta
import main
import secretos
from db import FiestaReserva, Sindicato, Trabajador, UsuarioSindicato
from modulos import MODULOS

db.crear_tablas()

AQUI = pathlib.Path(__file__).parent
GENERAL, ANA = "20611111110", "20300000029"


def _leer(ruta):
    return (AQUI / ruta).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    for v in ("MP_ACCESS_TOKEN", "MP_WEBHOOK_SECRET", "MP_MOCK"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("SECRETOS_CLAVE", secretos.generar_clave())


with db.get_session() as _s:
    _sind = Sindicato(nombre="Sindicato Sin Logo QA", slug="sindicato-sin-logo-qa", color_base="#0f2240",
                      modulos_habilitados=list(MODULOS.keys()))
    _s.add(_sind)
    _s.commit()
    _s.refresh(_sind)
    SID = _sind.id
    _s.add(UsuarioSindicato(sindicato_id=SID, usuario=GENERAL, cuil=GENERAL, nombre="Marta Operadora",
                            clave_hash=auth.hashear_clave("gen"), debe_cambiar_clave=False, es_super_admin=True))
    _s.add(Trabajador(sindicato_id=SID, cuil=ANA, activo=True, registrado=True))
    db.asegurar_cuenta(_s, ANA).nombre = "Ana Sin Logo"
    _s.commit()


def _panel():
    c = TestClient(main.app)
    assert c.post("/admin/login", data={"usuario": GENERAL, "clave": "gen"}).status_code in (200, 303)
    return c


def _afiliado():
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=ANA))
    return c


def _evento_con_entrada(**kw):
    panel = _panel()
    datos = {"nombre": "Evento sin logo", "fecha_hora": (fechas.ahora() + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M"),
             "lugar": "Salón", "precio": 0, "tope_general": 10, "tope_por_afiliado": 3, "horas_antes": 720,
             "acceso": "app"}
    datos.update(kw)
    eid = panel.post("/admin/eventos", json=datos).json()["evento"]["id"]
    assert panel.post(f"/admin/eventos/{eid}/estado", json={"estado": "publicado"}).status_code == 200
    rid = _afiliado().post(f"/api/app/eventos/{eid}/reservar", json={"cantidad": 2}).json()["reserva_id"]
    return panel, eid, rid


# ---------------------------------------------------------------------------
# El logo del ticket
# ---------------------------------------------------------------------------
def test_la_entrada_de_un_sindicato_sin_logo_no_lleva_el_logo_de_supara():
    _, eid, rid = _evento_con_entrada()
    html = _afiliado().get(f"/eventos/entrada/{rid}").text
    assert "logo_supara" not in html and "SUPARA" not in html
    assert 'class="te-logo-t"' in html and "Sindicato Sin Logo QA" in html


def test_la_entrada_de_la_herramienta_conserva_el_logo_de_supara():
    ev = {"id": 1, "nombre": "Fiesta", "fecha_hora": "2026-11-14T21:00", "fecha_texto": "sábado 14 de noviembre, 21:00",
          "lugar": "Palacio", "direccion": "", "url_mapa": "", "leyenda_ticket": "", "foto": False, "sindicato_id": None}
    res = dict(id=5, numero="R-000005", tipo="afiliado", nombre="Ana", cantidad=1, estado="pagada", ingresados=0,
               ultimo_ingreso="", leyenda="")
    html = main.templates.get_template("fiesta_entrada.html").render(
        evento=ev, reserva=res, habilitada=False, entrada_desde="", horas_texto="24 horas", qr_svg="", filigrana="",
        url_renovar="/x", sello_static=main._sello_static)
    assert "logo_supara_tinta.png" in html


def test_el_selector_de_modelos_no_ofrece_el_logo_de_supara_en_el_modulo():
    panel, eid, _ = _evento_con_entrada()
    html = panel.get(f"/admin/eventos/{eid}").text
    assert 'data-logo-defecto=""' in html
    js = _leer("static/fiesta/ticket_selector.js")
    assert "te-logo-t" in js


# ---------------------------------------------------------------------------
# Fechas con año, textos, nombres largos
# ---------------------------------------------------------------------------
def test_la_fecha_con_anio_solo_en_el_modulo():
    assert fiesta.fecha_texto("2027-03-20T21:00", con_anio=True) == "sábado 20 de marzo de 2027, 21:00"
    assert fiesta.fecha_texto("2026-11-14T21:00") == "sábado 14 de noviembre, 21:00"
    js = _leer("static/fiesta/afiliado.js")
    assert "year: 'numeric'" in js and "CON_ANIO" in js


def test_el_texto_del_qr_se_habilita_n_horas_antes():
    _, eid, rid = _evento_con_entrada(horas_antes=24)
    html = _afiliado().get(f"/eventos/entrada/{rid}").text
    assert "El QR de tu entrada se habilita 24 horas antes del evento." in html
    assert "se habilita ' + hs" in _leer("static/eventos_app.js")


def test_un_nombre_largo_parte_donde_haga_falta():
    css = _leer("static/eventos_admin.css")
    assert "overflow-wrap: anywhere" in css and "#ev-tabla" in css
    assert "overflow-wrap: anywhere" in _leer("static/fiesta/eventos_sindicato.css")


def test_los_campos_de_texto_de_la_gestion_llevan_el_tope_del_servidor():
    html = _leer("templates/fiesta_sindicato.html")
    assert re.search(r'name="lugar" required maxlength="200"', html)
    assert re.search(r'name="nombre" required maxlength="200"', html)
    assert re.search(r'name="leyenda_ticket" maxlength="500"', html)
    assert re.search(r'name="leyenda_cortesia" maxlength="100"', html)


# ---------------------------------------------------------------------------
# El ticket: el título y el sello
# ---------------------------------------------------------------------------
def test_el_titulo_del_ticket_se_limita_a_tres_lineas():
    css = _leer("static/fiesta/ticket.css")
    assert re.search(r"\.te-evento > span \{[^}]*-webkit-line-clamp: 3", css)


def test_el_sello_de_ingreso_va_sobre_el_talon_y_no_sobre_el_cuerpo():
    css = _leer("static/fiesta/ticket.css")
    bloque = re.search(r"\.te-sello \{[^}]*\}", css).group(0)
    assert "calc(100% - var(--stub) / 2)" in bloque
    assert "left: 34%" not in css and "top: 66%" not in css
    movil = css[css.index("@container te (max-width: 720px)"):]
    assert re.search(r"\.te-sello \{[^}]*top: calc\(100% - var\(--stub\) / 2\)", movil)
    for hoja in (AQUI / "static/fiesta/tickets").glob("*.css"):
        for regla in re.findall(r"\.te-sello \{[^}]*\}", hoja.read_text(encoding="utf-8")):
            assert not re.search(r"(^|[ ;{])(left|top|translate):", regla), (hoja.name, regla)


def test_esfera_parte_el_titulo_por_palabras():
    css = _leer("static/fiesta/tickets/esfera-relojeria.css")
    regla = re.search(r'\.te-evento \{[^}]*\}', css).group(0)
    assert "max-width: 56%" in regla and "clamp(22px, 6vw, 32px)" in regla


# ---------------------------------------------------------------------------
# La app del afiliado
# ---------------------------------------------------------------------------
def test_la_app_corta_el_sondeo_de_un_pago_rechazado_y_ofrece_reintentar():
    js = _leer("static/eventos_app.js")
    assert "rejected" in js and "El pago no se aprobó" in js and "Volver a intentar el pago" in js
    pagina = _leer("static/fiesta/afiliado.js")
    assert "rechazado(fila)" in pagina and "MODULO" in pagina


def test_la_app_dice_que_el_evento_ya_paso_o_ya_termino():
    js = _leer("static/eventos_app.js")
    assert "Este evento ya terminó." in js and "Este evento ya pasó." in js
    assert "Este evento ya terminó." in _leer("static/fiesta/afiliado.js")


def test_una_afiliacion_inactiva_no_ofrece_volver_a_intentar():
    assert "no est[aá] activa" in _leer("static/eventos_app.js")


# ---------------------------------------------------------------------------
# La gestión y la puerta
# ---------------------------------------------------------------------------
def test_la_cabecera_de_la_gestion_dice_el_sindicato_y_quien_opera():
    panel, eid, _ = _evento_con_entrada()
    html = panel.get(f"/admin/eventos/{eid}").text
    cab = re.search(r'<div class="fs-enc-txt">.*?</div>', html, re.S).group(0)
    assert "Sindicato Sin Logo QA" in cab and "Marta Operadora" in cab
    assert "panel:" not in cab and "Administración" not in cab


def test_las_pestanas_de_la_gestion_se_mueven_con_el_teclado():
    js = _leer("static/fiesta/sindicato.js")
    for tecla in ("ArrowRight", "ArrowLeft", "Home", "End"):
        assert f"'{tecla}'" in js
    assert "'tabindex'" in js


def test_la_puerta_nombra_la_entrada_anulada_y_la_vencida():
    js = _leer("static/fiesta/sindicato.js")
    assert "'Entrada anulada'" in js and "E-EVENTO-04" in js and "E-EVENTO-05" in js
    assert "Reserva vencida" in js


def test_al_destildar_elegir_cantidad_se_olvida_la_cantidad():
    js = _leer("static/fiesta/sindicato.js")
    assert "$('chk-elegir').addEventListener('change'" in js


def test_el_encabezado_personas_no_lleva_la_fuente_mono():
    assert ".fs-tabla th.num { font-family: inherit; }" in _leer("static/fiesta/sindicato.css")


# ---------------------------------------------------------------------------
# La ficha de plataforma
# ---------------------------------------------------------------------------
def test_la_ficha_de_plataforma_con_el_usuario_generico_no_muestra_los_campos():
    js = _leer("static/eventos_plataforma.js")
    assert "Para cargar o quitar las credenciales hay que entrar con un usuario de plataforma con nombre propio." in js
    assert "e.status === 403" in js and "evmp-campos" in js
    assert 'id="evmp-campos"' in _leer("templates/_plataforma_eventos_mp.html")


def test_la_ficha_de_plataforma_confirma_cada_guardado():
    js = _leer("static/eventos_plataforma.js")
    assert "aviso('Guardadas.')" in js
    assert 'id="evmp-ok"' in _leer("templates/_plataforma_eventos_mp.html")


# ---------------------------------------------------------------------------
# Segunda verificación en el navegador
# ---------------------------------------------------------------------------
def test_el_texto_del_logo_en_gala_es_legible_sobre_el_fondo_claro():
    css = _leer("static/fiesta/ticket.css")
    assert '[data-ticket="gala"] .te-logo-t { color: var(--te-tinta); }' in css


def test_el_sello_de_esfera_no_tapa_el_texto_de_renovacion():
    regla = re.search(r'\[data-ticket="esfera-relojeria"\] \.te-sello \{[^}]*\}',
                      _leer("static/fiesta/tickets/esfera-relojeria.css")).group(0)
    assert "width: 124px" in regla and "margin-top: -26px" in regla
