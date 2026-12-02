"""QA independiente de la lectura por formato: lo que sale hacia un modelo es
siempre una imagen JPG, PNG o WEBP (o una que dibujó el servidor), sea cual sea
el archivo subido, lo que declare el cliente, la ruta y el modo del enmascarado.

Se prueban muchos archivos raros (formatos no admitidos y mezclas de varios) en
cada ruta que manda un documento a un modelo, con los modelos simulados: lo que
reciben se revisa por su CONTENIDO.

Correr con: python -m pytest test_formato_lectura_qa.py -q
"""
import asyncio
import base64
import io
import json
import os
import struct
import zipfile
from types import SimpleNamespace

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ["PLATAFORMA_PASSWORD"] = "test-plataforma"

import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

import db
import documentos_muestra as M
import extractor
import imagenes
import laboratorio_modelos as lab
import main
from errores import ErrorApp
from test_formato_lectura import CUIL, RECIBO, SID, _panel, _plataforma, _trabajador

MODOS = ["apagado", "sombra", "activo"]
DECLARADOS = [("recibo.png", "image/png"), ("recibo.pdf", "application/pdf"), ("recibo", "application/octet-stream")]


def _fmt(formato, lado=24, **kw):
    b = io.BytesIO()
    Image.new("RGB", (lado, lado), "white").save(b, format=formato, **kw)
    return b.getvalue()


def _png_con_texto(texto):
    info = PngInfo()
    info.add_text("x", texto)
    b = io.BytesIO()
    Image.new("RGB", (24, 24), "white").save(b, format="PNG", pnginfo=info)
    return b.getvalue()


def no_admitidos_y_mezclas():
    """Archivos que NO tienen que llegar a un modelo tal cual: formatos de más y
    mezclas. Nombre -> bytes."""
    d = dict(M.no_admitidos())
    gif = io.BytesIO()
    cuadros = [Image.new("P", (8, 8), i) for i in range(3)]
    cuadros[0].save(gif, format="GIF", save_all=True, append_images=cuadros[1:])
    d["gif_animado"] = gif.getvalue()
    d["eps"] = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nshowpage\n"
    d["psd"] = b"8BPS\x00\x01" + b"\x00" * 6 + b"\x00\x03" + struct.pack(">II", 8, 8) + b"\x00\x08\x00\x03" + b"\x00" * 40
    d["avif"] = _fmt("AVIF")
    d["jpeg2000"] = _fmt("JPEG2000")
    d["html"] = b"<html><body>recibo</body></html>"
    z = io.BytesIO()
    zipfile.ZipFile(z, "w").writestr("a.txt", "x")
    d["zip"] = z.getvalue()
    d["ejecutable"] = b"MZ\x90\x00\x03" + b"\x00" * 60
    d["un_byte"] = b"x"
    d["azar"] = bytes((i * 131 + 7) % 256 for i in range(5000))
    # mezclas con una marca de PDF adentro: no son PDF
    t = io.BytesIO()
    Image.new("RGB", (8, 8)).save(t, format="TIFF", description="%PDF-1.4 x")
    d["tiff_con_marca_pdf"] = t.getvalue()
    g = io.BytesIO()
    Image.new("P", (8, 8)).save(g, format="GIF", comment=b"%PDF-1.4")
    d["gif_con_marca_pdf"] = g.getvalue()
    d["png_firma_y_basura"] = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
    d["jpeg_firma_y_basura"] = b"\xff\xd8\xff\xe0" + bytes(range(256))
    d["pdf_tras_1024"] = b"\x00" * 1100 + M.pdf()
    return d


def mezclas_que_se_leen():
    """Archivos con mezclas que sí se leen: salen como imagen de un tipo admitido."""
    return {"png_y_pdf": M.png() + M.pdf(), "pdf_y_png": M.pdf() + M.png(),
            "png_grande_y_pdf": _fmt("PNG", 400) + M.pdf(), "jpeg_y_tiff": M.jpeg() + _fmt("TIFF"), "pdf_con_bom": b"\xef\xbb\xbf" + M.pdf(),
            "pdf_con_espacios": b"   \n" + M.pdf(), "pdf_comun": M.pdf()}


class Captura:
    """Lo que recibe cada modelo simulado: (tipo de medio, bytes)."""

    def __init__(self):
        self.llamadas = 0
        self.enviados = []
        self.messages = self

    def create(self, **kw):
        self.llamadas += 1
        for m in kw["messages"]:
            for parte in m["content"]:
                if parte.get("type") == "image":
                    self.enviados.append((parte["source"]["media_type"], base64.b64decode(parte["source"]["data"])))
                elif parte.get("type") == "document":
                    self.enviados.append(("document", b""))
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(RECIBO))],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    def exigir_solo_imagenes_admitidas(self, que=""):
        for media, datos in self.enviados:
            assert media in imagenes.MIME_DE_TIPO.values(), (que, media)
            assert datos and imagenes.MIME_DE_TIPO[imagenes.tipo_de_documento(datos)] == media, (que, media, datos[:16])
            assert imagenes.tipo_de_documento(datos) != "pdf", que


@pytest.fixture
def modelos(monkeypatch, pdf_dibujable):
    monkeypatch.delenv("MOCK_EXTRACTOR", raising=False)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-q")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-a")
    cap = Captura()
    monkeypatch.setattr(extractor, "client", cap)
    monkeypatch.setattr(db, "registrar_enmascarado", lambda *a, **k: None)

    def post_falso(url, headers, body):
        for m in body["messages"]:
            if isinstance(m["content"], list):
                for parte in m["content"]:
                    if parte.get("type") == "image_url":
                        media, b64 = parte["image_url"]["url"].removeprefix("data:").split(";base64,")
                        cap.enviados.append((media, base64.b64decode(b64)))
        cap.llamadas += 1
        raise RuntimeError("proveedor simulado")
    monkeypatch.setattr(lab, "_post", post_falso)
    return cap


def _todos():
    for nombre, datos in {**no_admitidos_y_mezclas(), **mezclas_que_se_leen()}.items():
        for archivo, ct in DECLARADOS:
            yield nombre, datos, archivo, ct


# ------------------------------------------------------------------ la función
def test_la_marca_de_pdf_en_una_imagen_valida_no_la_vuelve_pdf():
    assert imagenes.tipo_de_documento(_png_con_texto("%PDF-1.4")) == "png"
    assert imagenes.tipo_de_documento(_fmt("JPEG", comment=b"%PDF-1.4")) == "jpeg"
    assert imagenes.tipo_de_documento(_fmt("WEBP")) == "webp"


@pytest.mark.parametrize("nombre", sorted(no_admitidos_y_mezclas()))
def test_ningun_no_admitido_se_reconoce_como_imagen(nombre):
    datos = no_admitidos_y_mezclas()[nombre]
    try:
        tipo = imagenes.tipo_de_documento(datos)
    except imagenes.FormatoNoAdmitido:
        return
    # lo único que puede pasar es que se lo trate como PDF (lo dibuja el servidor)
    assert tipo == "pdf" and b"%PDF-" in datos[:1024]


# ------------------------------------------------------------------ las rutas
def _rutas(c_trab, c_panel, c_plat):
    def leer(datos, nombre, ct):
        return c_trab.post("/api/leer", files={"archivo": (nombre, datos, ct)})

    def aportes(datos, nombre, ct):
        return c_trab.post("/api/aportes", files={"archivo": (nombre, datos, ct)})

    def aprender(datos, nombre, ct):
        return c_panel.post("/admin/aprender", files={"archivos": (nombre, datos, ct)})

    def bancaria(datos, nombre, ct):
        return c_plat.post("/api/entornos/herramientas/bancaria/leer", files={"archivo": (nombre, datos, ct)})

    def banco(datos, nombre, ct):
        return c_plat.post("/plataforma/probar-modelos", data={"tipo": "recibo", "modelos": ["claude-sonnet-4-6"], "tapado": "1"},
                           files={"archivo": (nombre, datos, ct)})

    def lab_correr(datos, nombre, ct):
        return c_plat.post("/api/entornos/herramientas/laboratorio/correr",
                           data={"tipo": "recibo", "modelos": ["alibaba:qwen3.8-flash", "anthropic:claude-sonnet-4-6"], "tapar": "1"},
                           files={"archivo": (nombre, datos, ct)})

    def lab_vivo(datos, nombre, ct):
        return c_plat.post("/api/entornos/herramientas/laboratorio/correr-en-vivo",
                           data={"tipo": "recibo", "modelos": ["alibaba:qwen3.8-flash", "anthropic:claude-sonnet-4-6"], "tapar": "1"},
                           files={"archivo": (nombre, datos, ct)})
    return {"leer": leer, "aportes": aportes, "aprender": aprender, "bancaria": bancaria, "banco": banco,
            "lab_correr": lab_correr, "lab_vivo": lab_vivo}


@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("ruta", ["leer", "aportes", "aprender", "bancaria", "banco", "lab_correr", "lab_vivo"])
def test_a_ningun_modelo_llega_algo_que_no_sea_una_imagen_admitida(monkeypatch, modelos, modo, ruta):
    monkeypatch.setenv("ENMASCARADO", modo)
    llamar = _rutas(_trabajador(), _panel(), _plataforma())[ruta]
    purs = set(no_admitidos_y_mezclas())
    for nombre, datos, archivo, ct in _todos():
        if not datos:
            continue
        modelos.enviados.clear()
        r = llamar(datos, archivo, ct)
        assert r.status_code < 500, (ruta, nombre, ct, r.status_code, r.text[:200])
        modelos.exigir_solo_imagenes_admitidas((ruta, nombre, ct))
        if nombre in purs and nombre not in ("tiff_con_marca_pdf", "gif_con_marca_pdf", "pdf_tras_1024"):
            assert r.status_code == 400 and r.json().get("codigo") == "E-IMAGEN-02", (ruta, nombre, ct, r.status_code, r.text[:200])
            assert modelos.enviados == []


@pytest.mark.parametrize("ruta", ["leer", "aportes", "aprender", "bancaria"])
def test_con_la_ia_simulada_tambien_se_rechaza(monkeypatch, ruta):
    monkeypatch.setenv("MOCK_EXTRACTOR", "1")
    monkeypatch.setenv("ENMASCARADO", "apagado")
    llamar = _rutas(_trabajador(), _panel(), _plataforma())[ruta]
    for nombre, datos in M.no_admitidos().items():
        if not datos:
            continue
        for archivo, ct in DECLARADOS:
            r = llamar(datos, archivo, ct)
            assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (ruta, nombre, ct, r.status_code)


@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("declarado", ["image/jpeg", "image/png", "image/webp", "application/pdf", "application/octet-stream"])
def test_el_tipo_de_medio_sale_del_contenido(monkeypatch, modelos, modo, declarado):
    monkeypatch.setenv("ENMASCARADO", modo)
    c = _trabajador()
    esperado = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "pdf": "image/png"}
    for tipo in esperado:
        modelos.enviados.clear()
        r = c.post("/api/leer", files={"archivo": ("x", getattr(M, tipo)(), declarado)})
        assert r.status_code == 200, (tipo, declarado, r.text[:200])
        assert [m for m, _ in modelos.enviados] == [esperado[tipo]], (tipo, declarado, modelos.enviados)


@pytest.mark.parametrize("modo", MODOS)
def test_una_foto_con_una_marca_de_pdf_en_los_metadatos_se_lee(monkeypatch, modelos, modo):
    monkeypatch.setenv("ENMASCARADO", modo)
    r = _trabajador().post("/api/leer", files={"archivo": ("x.png", _png_con_texto("%PDF-1.4"), "image/png")})
    assert r.status_code == 200, r.text[:200]
    assert [m for m, _ in modelos.enviados] == ["image/png"]
    r = _trabajador().post("/api/leer", files={"archivo": ("x.jpg", _fmt("JPEG", comment=b"%PDF-1.4"), "image/jpeg")})
    assert r.status_code == 200, r.text[:200]


def test_el_pdf_de_un_tipo_de_formato_y_un_cuerpo_enorme_se_rechaza_rapido(monkeypatch, modelos):
    """Un archivo de 9 MB que no es de los cuatro tipos se rechaza sin llamar a
    ningún modelo y sin esperar."""
    import time
    monkeypatch.setenv("ENMASCARADO", "activo")
    grande = b"II*\x00" + b"\x00" * (9 * 1024 * 1024)
    t0 = time.time()
    r = _trabajador().post("/api/leer", files={"archivo": ("x.png", grande, "image/png")})
    assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02" and time.time() - t0 < 5
    assert modelos.llamadas == 0
