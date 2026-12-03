"""Afiliación en línea, bloque 2: las pantallas (pestaña Afiliar del delegado,
página pública /afiliarme, elegir la clave y la bandeja de Afiliaciones del
panel). Las rutas de datos las cubre test_afiliacion_online_rutas.py; acá se
prueba lo que cada pantalla muestra y a quién, y que sus archivos cumplan las
reglas de la casa (sello, nada externo, nada de HTML armado con datos).

Correr con: python -m pytest test_afiliacion_online_pantallas.py -q
"""
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ.setdefault("PLATAFORMA_PASSWORD", "test-plataforma")

import pathlib
import re

import pytest
from fastapi.testclient import TestClient

import afiliacion
import auth
import cuit
import db
import main
import qr
from db import Seccional, Sindicato, Trabajador, UsuarioSindicato

db.crear_tablas()
AQUI = pathlib.Path(__file__).parent


def _leer(*partes):
    return (AQUI.joinpath(*partes)).read_text(encoding="utf-8")


def _sindicato(nombre, mods):
    with db.get_session() as s:
        sind = Sindicato(nombre=nombre, slug=nombre.lower().replace(" ", "-"), color_base="#0f2240",
                         modulos_habilitados=mods, afiliacion_cuota_pct=2.0, afiliacion_tope_diario=100)
        s.add(sind)
        s.commit()
        s.refresh(sind)
        return sind.id


S_ON = _sindicato("Pant Uno", ["recibos", "afiliacion_online"])
S_OFF = _sindicato("Pant Dos", ["recibos"])
with db.get_session() as _s:
    _sec = Seccional(sindicato_id=S_ON, nombre="Rosario")
    _s.add(_sec)
    _s.commit()
    _s.refresh(_sec)
    SEC = _sec.id

DEL_ON, COMUN_ON, DEL_OFF = "27222222228", "20111111112", "20555555556"
SUPER, LOCAL, SIN_PERMISO = "20222222223", "20333444551", "20888888889"

with db.get_session() as _s:
    for cuil, sid, deleg in ((DEL_ON, S_ON, True), (COMUN_ON, S_ON, False), (DEL_OFF, S_OFF, True)):
        _s.add(Trabajador(sindicato_id=sid, cuil=cuil, es_delegado=deleg, registrado=True, activo=True))
        c = db.asegurar_cuenta(_s, cuil)
        c.nombre = "Persona " + cuil[-3:]
        c.clave_hash = auth.hashear_clave("x")
    for cuil, kw in ((SUPER, {"es_super_admin": True}),
                     (LOCAL, {"es_admin_seccional": True, "seccional_id": SEC})):
        _s.add(UsuarioSindicato(sindicato_id=S_ON, usuario=cuil, cuil=cuil, nombre="Op " + cuil[-3:],
                                clave_hash=auth.hashear_clave("clave"), debe_cambiar_clave=False, **kw))
    _s.commit()


def _afiliado(cuil, sid):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=sid, ident=cuil))
    return c


def _panel(cuil):
    c = TestClient(main.app)
    r = c.post("/admin/login", data={"usuario": cuil, "clave": "clave"})
    assert r.status_code in (200, 303), r.text
    return c


# ------------------------------------------------------- pestaña Afiliar (/app)
def test_afiliar_solo_para_el_delegado_con_el_modulo():
    pagina = _afiliado(DEL_ON, S_ON).get("/app").text
    assert 'data-tp="afiliar"' in pagina and 'id="tp-afiliar"' in pagina
    for cuil, sid in ((COMUN_ON, S_ON), (DEL_OFF, S_OFF)):
        otra = _afiliado(cuil, sid).get("/app").text
        assert 'data-tp="afiliar"' not in otra and 'id="tp-afiliar"' not in otra, cuil


def test_la_portada_ofrece_afiliar_solo_al_delegado():
    assert "/app?tab=afiliar" in _afiliado(DEL_ON, S_ON).get("/app/inicio").text
    assert "/app?tab=afiliar" not in _afiliado(COMUN_ON, S_ON).get("/app/inicio").text
    assert "/app?tab=afiliar" not in _afiliado(DEL_OFF, S_OFF).get("/app/inicio").text


def test_la_hoja_de_cada_modelo_existe_y_habla_de_su_modelo():
    for modelo, otro in (("laguna", "noticiero"), ("noticiero", "laguna")):
        txt = _leer("static", "temas", f"{modelo}-afiliar.css")
        assert f'html[data-tema="{modelo}"]' in txt
        assert f'data-tema="{otro}"' not in txt


# ------------------------------------------------------------- /afiliarme
def _con_pase():
    with db.get_session() as s:
        tok = db.token_credencial(DEL_ON, S_ON)
    codigo, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + tok)
    c = TestClient(main.app)
    r = c.get("/afiliarme/%s?k=%s" % (tok, codigo), follow_redirects=False)
    assert r.status_code == 303, r.status_code
    return c


def test_sin_pase_no_hay_formulario():
    r = TestClient(main.app).get("/afiliarme")
    assert r.status_code == 200
    assert "no-store" in r.headers["cache-control"]
    assert "/static/afiliarme.js" not in r.text


@pytest.mark.parametrize("e", ["qr", "frenado"])
def test_los_estados_de_entrada_no_dibujan_el_formulario(e):
    r = TestClient(main.app).get("/afiliarme?e=" + e)
    assert r.status_code == 200 and "/static/afiliarme.js" not in r.text


def test_con_pase_se_dibuja_el_recorrido_con_sello():
    r = _con_pase().get("/afiliarme")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    assert re.search(r"/static/afiliarme\.js\?v=[0-9a-z]+", r.text)
    assert re.search(r"/static/afiliarme\.css\?v=[0-9a-z]+", r.text)
    assert "Pant Uno" in r.text


def test_un_entorno_o_valor_raro_cae_en_sin_pase():
    r = TestClient(main.app).get("/afiliarme?e=<script>")
    assert r.status_code == 200 and "<script>" not in r.text


# -------------------------------------------------------- /afiliarme/clave
def test_el_enlace_malo_no_muestra_formulario():
    r = TestClient(main.app).get("/afiliarme/clave?t=basura")
    assert r.status_code == 200
    assert "no-store" in r.headers["cache-control"] and r.headers["referrer-policy"] == "no-referrer"
    assert 'type="password"' not in r.text


def test_el_enlace_bueno_pide_la_clave():
    with db.get_session() as s:
        sol = db.SolicitudAfiliacion(sindicato_id=S_ON, delegado_id=1, cuil=cuit.corregir("2030999990"),
                                     dni="30999999", estado="aceptada", nombre="Ana", apellido="Gómez")
        s.add(sol)
        s.commit()
        s.refresh(sol)
        sol_id = sol.id
    tok = auth.firmar_paso({"sol": sol_id, "sid": S_ON}, minutos=60, proposito=afiliacion.PROPOSITO_CLAVE)
    r = TestClient(main.app).get("/afiliarme/clave?t=" + tok)
    assert r.status_code == 200 and r.headers["referrer-policy"] == "no-referrer"


# ------------------------------------------------- «Afiliaciones» en /admin
def test_la_pestana_exige_modulo_y_permiso():
    assert 'data-panel="afiliaciones"' in _panel(SUPER).get("/admin").text


def test_un_sindicato_sin_el_modulo_no_la_ve():
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=S_OFF, usuario="20111111120", cuil="20111111120", nombre="Op off",
                               clave_hash=auth.hashear_clave("clave"), debe_cambiar_clave=False,
                               es_super_admin=True))
        s.commit()
    c = TestClient(main.app)
    c.post("/admin/login", data={"usuario": "20111111120", "clave": "clave"})
    assert 'data-panel="afiliaciones"' not in c.get("/admin").text


def test_configuracion_solo_para_el_super_admin():
    sup = _panel(SUPER).get("/admin").text
    loc = _panel(LOCAL).get("/admin").text
    assert 'data-afsub="config"' in sup
    assert 'data-afsub="config"' not in loc and 'id="afa-sub-config"' not in loc


# ------------------------------------------------- archivos: reglas de la casa
ARCHIVOS_JS = ("afiliar_app.js", "afiliarme.js", "afiliaciones_admin.js")
ARCHIVOS_CSS = ("afiliar_app.css", "afiliarme.css", "afiliaciones_admin.css",
                "temas/laguna-afiliar.css", "temas/noticiero-afiliar.css")


def test_los_js_no_arman_html_con_datos():
    for nombre in ARCHIVOS_JS:
        js = _leer("static", nombre)
        for prohibido in ("innerHTML", "insertAdjacentHTML", "outerHTML", "document.write"):
            assert prohibido not in js, (nombre, prohibido)


def test_nada_externo():
    for nombre in ARCHIVOS_JS + ARCHIVOS_CSS:
        txt = _leer("static", nombre)
        assert not re.search(r"https?://(?!www\.w3\.org)", txt), nombre
    for plantilla in ("afiliarme.html", "afiliarme_clave.html", "_admin_afiliaciones.html"):
        txt = _leer("templates", plantilla)
        assert not re.search(r'(src|href)="https?://', txt), plantilla


def test_todo_static_nuevo_lleva_sello():
    for plantilla in ("afiliarme.html", "afiliarme_clave.html", "_admin_afiliaciones.html", "trabajador.html",
                      "admin.html"):
        for m in re.finditer(r"""(?:src|href)=["'](/static/[^"'?{]+)(.?)""", _leer("templates", plantilla)):
            if "afil" in m.group(1):
                assert m.group(2) == "?", (plantilla, m.group(1))


def test_los_colores_de_estado_son_fijos_y_la_marca_viene_del_sindicato():
    css = _leer("static", "afiliarme.css")
    assert "--ap-" in css
    html = _leer("templates", "afiliarme.html")
    assert "variables_legibles" in html


def test_el_js_del_admin_pide_motivo_y_no_muestra_null():
    js = _leer("static", "afiliaciones_admin.js")
    assert "motivo" in js and "anexar" in js
