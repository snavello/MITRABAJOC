"""Modelos de ticket del módulo Eventos (PLAN_EVENTOS.md, E17 a E22).

Cubre el catálogo (`ticket_modelos.py`), una hoja CSS por modelo
(`static/fiesta/tickets/<clave>.css`), las tipografías vendoreadas, la plantilla de la
entrada y el selector. No levanta la app: renderiza las plantillas con Jinja directo.
"""
import os
import re

import pytest
from jinja2 import Environment, FileSystemLoader

import filigrana
import qr as qrmod
import ticket_modelos

RAIZ = os.path.dirname(os.path.abspath(__file__))
DIR_HOJAS = os.path.join(RAIZ, "static", "fiesta", "tickets")
DIR_FUENTES = os.path.join(RAIZ, "static", "fonts")
MODELOS = [c for c in ticket_modelos.MODELOS if c != ticket_modelos.GALA]


def _leer(*partes):
    with open(os.path.join(RAIZ, *partes), encoding="utf-8") as f:
        return f.read()


def _sin_comentarios(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _reglas(css):
    """Recorre el CSS y devuelve (selector, cuerpo, contexto) de cada regla de estilo.
    El contexto es '' en el nivel superior o el prefijo del @container / @media que la contiene.
    Los @font-face y los @keyframes se devuelven con selector que empieza con '@'."""
    css = _sin_comentarios(css)
    salida = []

    def recorrer(texto, ctx):
        i = 0
        while i < len(texto):
            j = texto.find("{", i)
            if j < 0:
                break
            cabecera = texto[i:j].strip()
            prof, k = 1, j + 1
            while k < len(texto) and prof:
                if texto[k] == "{":
                    prof += 1
                elif texto[k] == "}":
                    prof -= 1
                k += 1
            cuerpo = texto[j + 1:k - 1]
            if cabecera.startswith(("@container", "@media", "@supports")):
                salida.append((cabecera, "", ctx))
                recorrer(cuerpo, cabecera)
            else:
                salida.append((cabecera, cuerpo, ctx))
            i = k

    recorrer(css, "")
    return salida


def _hoja(clave):
    return _leer("static", "fiesta", "tickets", clave + ".css")


# ------------------------------------------------------------------ las hojas

def test_cada_modelo_tiene_su_hoja_y_no_sobran():
    esperadas = {c + ".css" for c in MODELOS}
    hay = {n for n in os.listdir(DIR_HOJAS) if n.endswith(".css")}
    assert hay == esperadas, "faltan %s, sobran %s" % (sorted(esperadas - hay), sorted(hay - esperadas))


@pytest.mark.parametrize("clave", MODELOS)
def test_toda_regla_esta_bajo_el_alcance_de_su_modelo(clave):
    alcance = '[data-ticket="%s"]' % clave
    for selector, cuerpo, _ctx in _reglas(_hoja(clave)):
        if selector.startswith("@font-face") or selector.startswith("@keyframes"):
            continue
        if selector.startswith("@"):
            continue
        for s in [x.strip() for x in selector.split(",")]:
            assert s.startswith(alcance), "%s: la regla `%s` no está bajo %s" % (clave, s, alcance)


@pytest.mark.parametrize("clave", MODELOS)
def test_los_keyframes_llevan_nombre_propio(clave):
    # una hoja no puede pisar la animación de otra: cada @keyframes empieza con te-
    for selector, _c, _x in _reglas(_hoja(clave)):
        if selector.startswith("@keyframes"):
            assert re.match(r"@keyframes te-[a-z0-9-]+$", selector), selector


@pytest.mark.parametrize("clave", MODELOS)
def test_nada_externo(clave):
    css = _sin_comentarios(_hoja(clave))
    assert "http" not in css.lower()
    assert "@import" not in css.lower()
    for m in re.finditer(r"url\(\s*['\"]?([^'\")]+)", css):
        assert m.group(1).startswith("/static/") and not m.group(1).startswith("//"), m.group(1)
    assert "//" not in css


@pytest.mark.parametrize("clave", MODELOS)
def test_las_tipografias_existen_y_tienen_licencia(clave):
    css = _sin_comentarios(_hoja(clave))
    leeme = _leer("static", "fonts", "licencias", "LEEME.md")
    for m in re.finditer(r"url\(\s*['\"]?(/static/fonts/[^'\")]+)", css):
        ruta = m.group(1)
        archivo = os.path.basename(ruta)
        assert os.path.isfile(os.path.join(DIR_FUENTES, archivo)), ruta
        assert archivo in leeme, "%s no figura en static/fonts/licencias/LEEME.md" % archivo
    # cada @font-face declara font-display: swap
    for selector, cuerpo, _c in _reglas(_hoja(clave)):
        if selector.startswith("@font-face"):
            assert "font-display: swap" in cuerpo


def test_toda_fuente_vendoreada_tiene_licencia_ofl():
    licencias = os.listdir(os.path.join(DIR_FUENTES, "licencias"))
    assert any(n.startswith("OFL-") for n in licencias)
    leeme = _leer("static", "fonts", "licencias", "LEEME.md")
    for n in os.listdir(DIR_FUENTES):
        if n.endswith(".woff2"):
            assert n in leeme, "%s sin anotar en LEEME.md" % n


PROPIEDADES_QR_PROHIBIDAS = ("background", "color", "fill", "stroke", "opacity", "filter", "mix-blend-mode", "backdrop-filter", "mask", "-webkit-mask")


@pytest.mark.parametrize("clave", MODELOS)
def test_ninguna_hoja_toca_el_color_del_qr(clave):
    for selector, cuerpo, _ctx in _reglas(_hoja(clave)):
        if selector.startswith("@"):
            continue
        for s in [x.strip() for x in selector.split(",")]:
            # el QR: la caja .te-qr y lo que tiene adentro
            if re.search(r"\.te-qr(\s|$|:|\.|\[)", s):
                for decl in cuerpo.split(";"):
                    if ":" not in decl:
                        continue
                    prop = decl.split(":", 1)[0].strip().lower()
                    assert prop not in PROPIEDADES_QR_PROHIBIDAS, "%s: `%s` toca %s" % (clave, s, prop)


@pytest.mark.parametrize("clave", MODELOS)
def test_cada_hoja_respeta_reduced_motion(clave):
    css = _sin_comentarios(_hoja(clave))
    assert "prefers-reduced-motion" in css
    # y usa los tokens de movimiento, no tiempos a mano largos
    if "animation:" in css:
        assert "var(--mov-" in css or "ms " in css


# ------------------------------------------------------------------ las plantillas

def _entorno():
    env = Environment(loader=FileSystemLoader(os.path.join(RAIZ, "templates")), autoescape=True)
    env.globals["sello_static"] = lambda nombre: "t"
    return env


def _contexto(estado="qr", **extra):
    evento = dict(id=1, nombre="Fiesta SUPARA", fecha_hora="2026-11-14T21:00", fecha_texto="sábado 14 de noviembre, 21:00 h",
                  lugar="Palacio Anchorena", direccion="Av. Alvear 1840, CABA", url_mapa="https://www.google.com/maps/search/?api=1&query=x",
                  precio=30000, tope_por_afiliado=4, horas_antes=24, foto=False)
    reserva = dict(id=1, numero="R-000123", nombre="Ana Pérez", cantidad=2, tipo="cortesia" if estado == "cortesia" else "afiliado",
                   estado="pagada", leyenda="Invitado Especial", ingresados=2 if estado == "ingreso" else 0,
                   ultimo_ingreso="2026-11-14T21:42:10" if estado == "ingreso" else "")
    ctx = dict(request=None, evento=evento, reserva=reserva, habilitada=estado != "espera", entrada_desde="el 13/11 21:00",
               horas_antes=24, horas_texto="24 horas", qr_svg=qrmod.qr_svg("https://x.example/e/MUESTRA?k=1") if estado != "espera" else "",
               qr_vence_en=600, filigrana=filigrana.filigrana_svg("SUPARA", "#9a7d3e", "#efdfb4"), url_renovar="/renovar", url_verificar="x")
    ctx.update(extra)
    return ctx


def _ticket(modelo, con_foto, **extra):
    t = dict(modelo=modelo, con_foto=con_foto, foto_url="/fiesta/foto/1" if con_foto else "", logo_url="/static/fiesta/logo_supara_tinta.png",
             logo_alt="SUPARA", volver_url="/fiesta", filigrana_texto="SUPARA", renovar_url="/renovar")
    t.update(extra)
    return t


@pytest.mark.parametrize("modelo", list(ticket_modelos.MODELOS))
@pytest.mark.parametrize("con_foto", [False, True])
@pytest.mark.parametrize("estado", ["qr", "espera", "ingreso", "cortesia"])
def test_la_entrada_renderiza_para_los_14_modelos(modelo, con_foto, estado):
    html = _entorno().get_template("fiesta_entrada.html").render(**_contexto(estado, ticket=_ticket(modelo, con_foto)))
    assert 'data-ticket="%s"' % modelo in html
    assert "Fiesta SUPARA" in html and "R-000123" in html and "Ana Pérez" in html
    if modelo == ticket_modelos.GALA:
        assert "tickets/" not in html
    else:
        assert "/static/fiesta/tickets/%s.css" % modelo in html
        assert html.count("/static/fiesta/tickets/") == 1
    assert "/static/fiesta/ticket.css" in html
    if estado == "qr":
        assert 'id="qr-caja"' in html and "<svg" in html
    if estado == "espera":
        assert "te-lacre" in html and 'id="qr-caja"' not in html
    if estado == "ingreso":
        assert "INGRESÓ" in html and "21:42" in html
    if estado == "cortesia":
        assert "te-banda" in html and "INVITADO ESPECIAL" in html
    # la foto va dentro del ticket solo en los modelos que no son Gala
    esperada_foto = con_foto and modelo != ticket_modelos.GALA
    assert ('class="te-foto"' in html) == esperada_foto
    assert ('data-foto="%s"' % ("si" if con_foto else "no")) in html


def test_sin_ticket_sale_gala_como_siempre():
    html = _entorno().get_template("fiesta_entrada.html").render(**_contexto("qr"))
    assert 'data-ticket="gala"' in html
    assert "/static/fiesta/logo_supara_tinta.png" in html and 'alt="SUPARA"' in html
    assert 'href="/renovar"' not in html and 'data-renovar="/renovar"' in html
    assert "tickets/" not in html


def test_con_claves_de_menos_sale_gala_y_un_modelo_raro_no_carga_hoja():
    t = _entorno().get_template("fiesta_entrada.html")
    html = t.render(**_contexto("qr", ticket={"modelo": "../../etc/passwd"}))
    assert 'data-ticket="gala"' in html and "passwd" not in html
    html = t.render(**_contexto("qr", ticket={"modelo": "oro-sueco"}))
    assert "/static/fiesta/tickets/oro-sueco.css" in html and "/static/fiesta/logo_supara_tinta.png" in html


def test_el_logo_y_los_enlaces_del_ticket_se_pueden_cambiar():
    t = _ticket("precision", False, logo_url="/logo/9?v=3", logo_alt="Otro gremio")
    t["volver_url"] = "/otra"
    t["renovar_url"] = "/otra/renovar"
    ctx = _contexto("qr", ticket=t)
    ctx["reserva"]["tipo"] = "afiliado"
    html = _entorno().get_template("fiesta_entrada.html").render(**ctx)
    assert 'src="/logo/9?v=3"' in html and 'alt="Otro gremio"' in html
    assert 'href="/otra"' in html and 'data-renovar="/otra/renovar"' in html


def test_los_textos_de_personas_van_escapados():
    ctx = _contexto("qr", ticket=_ticket("estadio-led", False, logo_alt='"><script>x</script>'))
    ctx["evento"]["nombre"] = "<img src=x onerror=alert(1)>"
    ctx["reserva"]["nombre"] = "<b>Ana</b>"
    html = _entorno().get_template("fiesta_entrada.html").render(**ctx)
    assert "<img src=x" not in html and "<script>x" not in html and "<b>Ana</b>" not in html


# ------------------------------------------------------------------ el selector

def _claves_de(texto):
    m = re.search(r"\{%\s*set\s+_modelos(?:_ts)?\s*=\s*\[(.*?)\]\s*%\}", texto, flags=re.S)
    assert m, "no se encontró la lista de modelos"
    return re.findall(r"'([a-z0-9-]+)'", m.group(1))


def test_la_lista_de_modelos_de_las_plantillas_coincide_con_el_catalogo():
    catalogo = list(ticket_modelos.MODELOS)
    assert _claves_de(_leer("templates", "fiesta_entrada.html")) == catalogo
    assert _claves_de(_leer("templates", "_ticket_selector.html")) == [c for c in catalogo if c != ticket_modelos.GALA]


def test_el_catalogo_conserva_orden_y_funciones():
    assert list(ticket_modelos.MODELOS)[:3] == ["gala", "electrico-laguna", "noticiero-indigo-claro"]
    assert len(ticket_modelos.MODELOS) == 14
    assert ticket_modelos.es_valido("oro-sueco") and not ticket_modelos.es_valido("")
    assert ticket_modelos.normalizar("nada") == "gala"
    assert ticket_modelos.usa_foto("oro-sueco", True, True) and not ticket_modelos.usa_foto("oro-sueco", True, False)
    assert [m["clave"] for m in ticket_modelos.catalogo()] == list(ticket_modelos.MODELOS)


def test_el_selector_renderiza():
    html = _entorno().get_template("_ticket_selector.html").render()
    assert "data-ts" in html and "data-ts-grilla" in html and "<template" in html
    assert "ticket_selector.css" in html and "ticket.css" in html
    for c in MODELOS:
        assert "/static/fiesta/tickets/%s.css" % c in html
    assert "Con foto" in html and "Sin foto" in html
    # el ticket de muestra es el marcado real de la entrada, sin ids repetibles
    assert "te-ticket" in html and 'id="qr-caja"' not in html and "data-armado" not in html
    assert "Nombre Apellido" in html and "ADMITE 2 PERSONAS" in html


def test_el_selector_no_usa_innerhtml_ni_fetch():
    js = _leer("static", "fiesta", "ticket_selector.js")
    sin_comentarios = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "fetch(", "XMLHttpRequest", "sendBeacon"):
        assert prohibido not in sin_comentarios, prohibido
    assert "window.TicketSelector" in js and "montar" in js
    assert "textContent" in js


def test_la_hoja_del_selector_no_trae_nada_externo():
    css = _sin_comentarios(_leer("static", "fiesta", "ticket_selector.css"))
    assert "http" not in css and "@import" not in css and "//" not in css


def test_ticket_css_no_trae_nada_externo():
    css = _sin_comentarios(_leer("static", "fiesta", "ticket.css"))
    assert "http" not in css and "@import" not in css


def test_ticket_css_conserva_la_estructura_de_gala():
    css = _leer("static", "fiesta", "ticket.css")
    for clase in (".te-ticket", ".te-cuerpo", ".te-talon", ".te-qr", ".te-sello", ".te-lacre", ".te-banda", ".te-foto", ".te-deco"):
        assert clase in css
    assert "@container te (max-width: 720px)" in css and "prefers-reduced-motion" in css
