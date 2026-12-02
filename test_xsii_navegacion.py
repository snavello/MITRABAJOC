"""XSII: navegación única al pie (Regresar, Continuar, Salir) y mini mapa «Usted está aquí» (2026-11-29)."""
import os
import re

RAIZ = os.path.dirname(os.path.abspath(__file__))


def _leer(ruta):
    with open(os.path.join(RAIZ, ruta), encoding="utf-8") as f:
        return f.read()


def test_plantilla_tiene_salir_y_la_barra():
    html = _leer("templates/xsii.html")
    assert "Volver a Entornos" not in html
    assert re.search(r'id="x-nav-salir"[^>]*href="/entornos"[^>]*>Salir<', html)
    assert 'id="x-nav-atras"' in html and "Regresar" in html
    assert 'id="x-nav-sigue"' in html and "Continuar" in html
    assert 'aria-label="Navegación de XSII"' in html


def test_js_navegacion_y_mini_mapa():
    js = _leer("static/xsii/xsii.js")
    for pieza in ("function navEstado(", "function dibujarNav(", "function miniMapa(", "function columnasMapa(",
                  "Usted está aquí", "Paso recomendado"):
        assert pieza in js, pieza
    assert "fn(); dibujarNav();" in js
    # El mini mapa comparte el cálculo de columnas con el Mapa, no lo duplica.
    assert js.count("function columnasMapa(") == 1 and js.count("columnasMapa(ts)") >= 2


def test_css_barra_y_mini_mapa():
    css = _leer("static/xsii/xsii.css")
    assert ".navpie{" in css and ".mm{" in css


def test_una_sola_navegacion_no_quedan_botones_duplicados():
    js = _leer("static/xsii/xsii.js")
    css = _leer("static/xsii/xsii.css")
    for ident in ("x-as-volver", "x-as-seguir", "x-as-cerrar", "x-as-atras3", "x-rb-seguir'", "x-rb-nota", "x-as-listo",
                  "x-as-reensayar'", "x-rb-revisar", "x-atras'", "x-adelante'", "x-f-atras", "x-f-adelante", "ctlBoton"):
        assert ident not in js, ident
    for literal in ("'Volver a la guía'", "'‹ Atrás'", "'Adelante ›'", "'Seguir'", "'Volver')", "'Listo')"):
        assert literal not in js, literal
    assert ".fnav-b" not in css and ".nav{" not in css
    # La ficha conserva solo el contador del recorrido.
    assert "id: 'x-f-paso'" in js
    # Los textos de ayuda nombran la barra, no los botones que se fueron.
    assert "Volver conserva" not in js and "Regresar conserva el archivo y las opciones." in js


def test_la_linea_para_continuar_es_una_banda_ambar_accesible():
    html = _leer("templates/xsii.html")
    css = _leer("static/xsii/xsii.css")
    assert re.search(r'id="x-nav-nota"[^>]*role="status"', html) and 'id="x-nav-nota-t"' in html
    assert "aria-hidden=\"true\">!<" in html
    bloque = css[css.index(".navpie-nota-i{"):]
    bloque = bloque[:bloque.index("}")]
    assert "var(--esp-s)" in bloque and "var(--esp)" in bloque and "font-size:14.5px" in bloque
    assert "var(--mov-medio)" in css[css.index(".navpie-nota{"):css.index(".navpie-nota.on")]
    js = _leer("static/xsii/xsii.js")
    assert "nota.classList.toggle('on', ver)" in js
