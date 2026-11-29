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
