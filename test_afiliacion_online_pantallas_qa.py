"""Afiliación en línea por delegado: las pantallas, leyendo el HTML y el JS que
sirve el servidor. Complementa a test_afiliacion_online_pantallas.py.

Correr con: python -m pytest test_afiliacion_online_pantallas_qa.py -q
"""
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ.setdefault("PLATAFORMA_PASSWORD", "test-plataforma")

import pathlib
import re

from fastapi.testclient import TestClient

import afiliacion
import main
import test_afiliacion_online_pantallas as P

AQUI = pathlib.Path(__file__).parent


def _leer(*partes):
    return AQUI.joinpath(*partes).read_text(encoding="utf-8")


def _js_admin():
    return _leer("static", "afiliaciones_admin.js")


def _js_persona():
    return _leer("static", "afiliarme.js")


# ------------------------------------------------------------ aceptar, con confirmación
def test_aceptar_pide_un_segundo_paso_dentro_del_modal_y_avisa_el_resultado():
    js = _js_admin()
    assert "window.confirm" not in js and "confirm(" not in js.replace("confirmarAceptar(", "")
    assert "Se suma al padrón, se le envía el mail para elegir su clave y se borran las fotos. No se puede deshacer." in js
    assert "'Sí, aceptar'" in js and "'Volver'" in js
    # «Aceptar la afiliación» ya no llama a la API: abre el segundo paso
    clic = js[js.index("bAceptar.addEventListener('click'"):js.index("bRechazar.addEventListener('click'")]
    assert "/aceptar" not in clic and "confirmarAceptar(" in clic
    # el aviso sobrevive al redibujado del detalle y nombra la casilla que devuelve la API
    assert "Afiliación aceptada. Le enviamos el mail a " in js
    assert "dibujar(d); aviso('afa-m-ok', texto)" in js


# ------------------------------------------------------------ foco del modal
def test_el_modal_de_afiliaciones_maneja_el_foco():
    js = _js_admin()
    assert "data-afa-abrir" in js                                     # a dónde vuelve el foco
    assert "est.disparador = document.activeElement" in js
    assert "tit.focus()" in js and "setAttribute('tabindex', '-1')" in js     # entra al título
    assert "ev.key !== 'Tab'" in js and "ev.shiftKey" in js            # Tab y Mayús+Tab quedan adentro
    cierre = js[js.index("function cerrar()"):js.index("document.addEventListener('keydown'")]
    assert "destino.focus()" in cierre
    # X, clic afuera y Escape cierran por la misma función
    plantilla = _leer("templates", "admin.html")
    bloque = plantilla[plantilla.index('id="afa-overlay"'):plantilla.index('id="afa-m-cuerpo"')]
    assert bloque.count("AfiliacionesAdmin.cerrar()") == 2
    assert "ev.key === 'Escape') { cerrar()" in js


# ------------------------------------------------------------ configuración
def test_la_configuracion_nombra_los_marcadores_y_pone_el_error_junto_al_campo():
    t = _leer("templates", "_admin_afiliaciones.html")
    assert "{porcentaje}" in t and "{sindicato}" in t and "tiene que decir la cuota" in t
    # el texto de muestra se puede llevar al campo CON sus marcadores (no hay que copiarlo de la vista previa)
    assert 'id="afa-usar-muestra"' in t and "t.value = est.muestra" in _js_admin()
    for campo in ("cuota", "meses", "tope", "texto"):
        assert 'id="afa-e-%s"' % campo in t and 'aria-describedby="afa-e-%s"' % campo in t
    js = _js_admin()
    assert "e.campos" in js and "'afa-e-' + ids[k]" in js


def test_el_porcentaje_va_en_formato_argentino_en_todo_el_modulo():
    js = _js_admin()
    assert "d.cuota_pct + ' %'" not in js
    assert "pctTexto(d.cuota_pct) + ' %'" in js
    # el mismo formateo, probado contra los valores que importan
    assert afiliacion.porcentaje_texto(1.5) == "1,5" and afiliacion.porcentaje_texto(2) == "2"
    for archivo in ("afiliar_app.js", "afiliarme.js"):
        assert not re.search(r"cuota_pct\s*\+\s*'\s*%", _leer("static", archivo)), archivo


# ------------------------------------------------------------ el paso de datos
def test_el_paso_de_datos_valida_en_el_servidor_y_en_el_navegador():
    js = _js_persona()
    assert "API + '/datos'" in js
    sig = js[js.index("function siguiente()"):js.index("function atras()")]
    assert sig.index("errorLocal") < sig.index("API + '/datos'")       # primero lo obvio, en el navegador
    assert "marcarCampos(e.campos)" in sig
    local = js[js.index("function errorLocal"):js.index("function datosCompletos")]
    assert "El DNI tiene 7 u 8 números." in local
    assert "El mail no parece válido" in local
    assert "no puede ser futura" in local
    # el error de un campo vive junto al campo
    assert "ap-error-campo" in js and "ap-error-campo" in _leer("static", "afiliarme.css")


def test_los_maxlength_del_formulario_acompanan_los_topes_del_servidor():
    t = _leer("templates", "afiliarme.html")
    topes = afiliacion.TOPES_TEXTO
    for nombre, tope in (("nombre", topes["nombre"]), ("apellido", topes["apellido"]),
                         ("telefono", topes["telefono"]), ("mail", topes["mail"]),
                         ("localidad", afiliacion.TOPE_DOMICILIO)):
        m = re.search(r'<input[^>]*name="%s"[^>]*>' % nombre, t)
        assert m and 'maxlength="%d"' % tope in m.group(0), nombre


# ------------------------------------------------------------ atrás, recargar
def test_cada_paso_entra_al_historial_y_se_avisa_antes_de_salir():
    js = _js_persona()
    assert "history.pushState({ ap: clave }" in js
    assert "addEventListener('popstate'" in js
    assert "addEventListener('beforeunload'" in js and "ev.preventDefault()" in js
    bu = js[js.index("addEventListener('beforeunload'"):js.index("function atras()")]
    assert "if (enviada) return;" in bu                                  # ya enviada: nada que perder


def test_recargar_despues_de_enviar_muestra_la_pantalla_final():
    js = _js_persona()
    assert "sessionStorage.setItem(CLAVE_ENVIADA" in js
    arranque = js[js.index("function iniciar(estado)"):]
    assert "sessionStorage.getItem(CLAVE_ENVIADA)" in arranque
    assert "Tu solicitud ya fue enviada." in arranque
    # y nada de la persona queda guardado: solo la hora del envío
    assert js.count("sessionStorage.setItem") == 1


# ------------------------------------------------------------ elegir la clave
def test_elegir_la_clave_muestra_su_propio_mensaje_y_no_el_globo_del_navegador():
    t = _leer("templates", "afiliarme_clave.html")
    assert re.search(r'<form id="ac-f"[^>]*\bnovalidate\b', t)
    assert "La clave tiene que tener al menos {{ clave_minima }} caracteres." in t
    assert "Las dos claves no coinciden." in t


# ------------------------------------------------------------ textos
def test_no_queda_ningun_plural_entre_parentesis_en_los_textos_del_modulo():
    archivos = [("afiliacion.py",), ("static", "afiliarme.js"), ("static", "afiliaciones_admin.js"),
                ("static", "afiliar_app.js"), ("templates", "afiliarme.html"), ("templates", "afiliarme_clave.html"),
                ("templates", "_admin_afiliaciones.html")]
    for partes in archivos:
        txt = _leer(*partes)
        # solo dentro de un texto entre comillas: `mmss(s)` es código, «mes(es)» es una frase
        assert not re.search(r"""(['"])[^'"\n]*[a-záéíóúñ]\((s|es)\)[^'"\n]*\1""", txt), partes
    # los textos del servidor de este módulo
    fuente = _leer("main.py")
    ini = fuente.index("# ---------- Afiliación en línea") if "# ---------- Afiliación en línea" in fuente else 0
    assert "mes(es)" not in fuente[ini:]


# ------------------------------------------------------------ el delegado, y solo él
def test_un_afiliado_comun_no_recibe_nada_de_la_pestana_afiliar():
    c = P._afiliado(P.COMUN_ON, P.S_ON)
    for ruta in ("/app", "/app/inicio"):
        html = c.get(ruta).text
        assert "afiliar_app.js" not in html and "app/afiliar" not in html and 'id="tp-afiliar"' not in html, ruta
    d = P._afiliado(P.DEL_ON, P.S_ON).get("/app").text
    assert "afiliar_app.js" in d and 'id="tp-afiliar"' in d


# ------------------------------------------------------------ la pantalla de datos sirve los topes
def test_la_pagina_con_pase_sirve_los_campos_con_su_tope():
    c = P._con_pase()
    html = c.get("/afiliarme").text
    assert 'maxlength="80"' in html and 'maxlength="120"' in html and 'maxlength="30"' in html
    assert isinstance(c, TestClient)
