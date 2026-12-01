"""Formatos de imagen que la app abre (imagenes.py).

La app solo ofrece JPG, PNG, WEBP y GIF: todo lo demás que Pillow sabe leer
(TIFF, BMP, ICO, EPS, JPEG 2000...) se rechaza igual que un archivo que no es
una imagen. Dos reglas:

- toda apertura de bytes subidos por una persona pasa por `imagenes.abrir_imagen`
  (el último test recorre el código con `ast` y falla nombrando al que no);
- un JPEG de una variante poco común (sin pérdida, aritmética, jerárquica) se
  rechaza mirando los marcadores, antes de decodificar nada.

Correr con: python -m pytest test_formatos_imagen.py -q
"""
import ast
import os
import struct
from io import BytesIO
from pathlib import Path

os.environ.setdefault("PLATAFORMA_PASSWORD", "test-plataforma")

import pytest
from PIL import Image, UnidentifiedImageError

import fotos_tema
import imagenes
import lectores
import logos

RAIZ = Path(__file__).resolve().parent


def _bytes(formato, modo="RGB", tam=(700, 500), **kw) -> bytes:
    im = Image.new(modo, tam, (200, 60, 20) if modo == "RGB" else 0)
    if modo == "RGBA":
        im = Image.new("RGBA", tam, (200, 60, 20, 128))
    salida = BytesIO()
    im.save(salida, formato, **kw)
    return salida.getvalue()


def _mpo() -> bytes:
    a, b = Image.new("RGB", (700, 500), "red"), Image.new("RGB", (700, 500), "blue")
    salida = BytesIO()
    a.save(salida, "MPO", save_all=True, append_images=[b])
    return salida.getvalue()


def _gif_animado() -> bytes:
    cuadros = [Image.new("P", (700, 500), i) for i in (1, 5)]
    salida = BytesIO()
    cuadros[0].save(salida, "GIF", save_all=True, append_images=cuadros[1:], duration=50)
    return salida.getvalue()


def _webp_animado() -> bytes:
    cuadros = [Image.new("RGB", (700, 500), c) for c in ("red", "blue")]
    salida = BytesIO()
    cuadros[0].save(salida, "WEBP", save_all=True, append_images=cuadros[1:], duration=50)
    return salida.getvalue()


def _jpeg_con_sof(codigo: int) -> bytes:
    """Cabecera sintética: SOI, un APP0 y un SOF con el marcador pedido."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = bytes([0xFF, codigo]) + struct.pack(">HBHHB", 11, 8, 8, 8, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xff\xd9"


VALIDOS = {
    "jpeg_baseline": lambda: _bytes("JPEG"),
    "jpeg_progresivo": lambda: _bytes("JPEG", progressive=True),
    "jpeg_cmyk": lambda: _bytes("JPEG", modo="CMYK"),
    "mpo": _mpo,
    "png_alfa": lambda: _bytes("PNG", modo="RGBA"),
    "png_paleta": lambda: _bytes("PNG", modo="P"),
    "webp_alfa": lambda: _bytes("WEBP", modo="RGBA"),
    "webp_animado": _webp_animado,
    "gif_animado": _gif_animado,
}
RECHAZADOS = {
    "tiff": lambda: _bytes("TIFF"),
    "bmp": lambda: _bytes("BMP"),
    "ico": lambda: _bytes("ICO", tam=(64, 64)),
    "eps": lambda: _bytes("EPS"),
    "jpeg2000": lambda: _bytes("JPEG2000"),
    "ppm": lambda: _bytes("PPM"),
    "pdf": lambda: _bytes("PDF"),
}


# ------------------------------------------------------------- marcadores

@pytest.mark.parametrize("codigo", [0xC0, 0xC1, 0xC2])
def test_sof_comunes_pasan(codigo):
    assert imagenes.jpeg_admitido(_jpeg_con_sof(codigo))


@pytest.mark.parametrize("codigo", [0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF])
def test_sof_no_admitidos_se_rechazan(codigo):
    assert not imagenes.jpeg_admitido(_jpeg_con_sof(codigo))


def test_sin_perdida_se_rechaza_antes_de_decodificar():
    datos = _jpeg_con_sof(0xC3)
    with pytest.raises(UnidentifiedImageError):
        imagenes.abrir_imagen(datos)
    with pytest.raises(imagenes.ImagenInvalida):
        imagenes.achicar(datos, "perfil", "x.jpg")


def test_cabecera_cortada_o_sin_sof_se_rechaza():
    assert not imagenes.jpeg_admitido(b"\xff\xd8")
    assert not imagenes.jpeg_admitido(b"\xff\xd8\xff\xe0\x00\x10JFIF")
    assert not imagenes.jpeg_admitido(b"\xff\xd8\xff\xda\x00\x08")
    assert not imagenes.jpeg_admitido(b"no es un jpeg")


@pytest.mark.parametrize("nombre", ["jpeg_baseline", "jpeg_progresivo", "jpeg_cmyk", "mpo"])
def test_jpeg_reales_pasan_el_chequeo(nombre):
    assert imagenes.jpeg_admitido(VALIDOS[nombre]())


# ------------------------------------------------------- imagenes.achicar

@pytest.mark.parametrize("nombre", sorted(VALIDOS))
def test_achicar_acepta_lo_de_siempre(nombre):
    r = imagenes.achicar(VALIDOS[nombre](), "publicacion", "f")
    assert r["mime"] == "image/webp" and r["ancho"] > 0


@pytest.mark.parametrize("nombre", sorted(RECHAZADOS))
def test_achicar_rechaza_el_resto_como_archivo_que_no_es_imagen(nombre):
    with pytest.raises(imagenes.ImagenInvalida) as e:
        imagenes.achicar(RECHAZADOS[nombre](), "publicacion", "f")
    assert "no es una imagen" in str(e.value)


# ------------------------------------------------------------ fotos_tema

@pytest.mark.parametrize("nombre", ["jpeg_baseline", "jpeg_progresivo", "jpeg_cmyk", "mpo",
                                    "png_alfa", "png_paleta", "webp_alfa", "webp_animado"])
def test_fotos_tema_acepta(nombre):
    r = fotos_tema.normalizar(VALIDOS[nombre]())
    assert r["mime"] == "image/webp" and r["datos_color"]


@pytest.mark.parametrize("nombre", sorted(RECHAZADOS) + ["gif_animado"])
def test_fotos_tema_rechaza(nombre):
    datos = (RECHAZADOS.get(nombre) or VALIDOS[nombre])()
    with pytest.raises(fotos_tema.FotoInvalida):
        fotos_tema.normalizar(datos)


def test_fotos_tema_normalizar_imagen_acepta_y_rechaza():
    assert fotos_tema.normalizar_imagen(VALIDOS["gif_animado"]())["mime"] == "image/webp"
    with pytest.raises(fotos_tema.FotoInvalida):
        fotos_tema.normalizar_imagen(RECHAZADOS["tiff"]())
    with pytest.raises(fotos_tema.FotoInvalida):
        fotos_tema.normalizar_imagen(_jpeg_con_sof(0xC3))


# ------------------------------------------------------------- lectores

@pytest.mark.parametrize("nombre", ["jpeg_baseline", "jpeg_progresivo", "mpo", "png_alfa", "webp_alfa"])
def test_lectores_abre(nombre):
    assert lectores.abrir_imagen(VALIDOS[nombre]()).mode == "RGB"


@pytest.mark.parametrize("nombre", sorted(RECHAZADOS))
def test_lectores_rechaza(nombre):
    with pytest.raises(UnidentifiedImageError):
        lectores.abrir_imagen(RECHAZADOS[nombre]())


def test_lectores_tope_de_tamano_ignora_lo_que_no_es_imagen_admitida():
    # No es asunto de esta función: lo rechaza quien lo abre de verdad.
    lectores.exigir_tamano_razonable(RECHAZADOS["tiff"](), "image/tiff")
    lectores.exigir_tamano_razonable(_jpeg_con_sof(0xC3), "image/jpeg")


# ----------------------------------------------------------------- logos

def test_logos_deja_igual_lo_que_no_es_formato_admitido():
    for nombre in ("tiff", "bmp"):
        datos = RECHAZADOS[nombre]()
        assert logos.recortar(datos, "image/png") == (datos, "image/png")
        assert logos.monocromo(datos, "image/png") == (datos, "image/png")
    sin_perdida = _jpeg_con_sof(0xC3)
    assert logos.recortar(sin_perdida, "image/jpeg") == (sin_perdida, "image/jpeg")


def test_logos_sigue_recortando_un_png_con_margen():
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (100, 100), (10, 20, 200, 255)), (150, 150))
    s = BytesIO()
    im.save(s, "PNG")
    datos, mime = logos.recortar(s.getvalue(), "image/png")
    assert datos != s.getvalue()


# ------------------------------------------------- la regla, para siempre

EXCLUIDAS = {".venv", "venv", "e2e", "carga", "docs", ".claude", ".git", "node_modules"}


def _nombres_de_pil(arbol) -> set:
    """Nombres con los que el archivo trae `PIL.Image` (Image, PIL, alias) y las
    funciones `open` importadas sueltas."""
    modulos, sueltas = {"Image"}, set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.ImportFrom) and n.module == "PIL":
            modulos |= {a.asname or a.name for a in n.names if a.name == "Image"}
        elif isinstance(n, ast.ImportFrom) and n.module == "PIL.Image":
            sueltas |= {a.asname or a.name for a in n.names if a.name == "open"}
        elif isinstance(n, ast.Import):
            modulos |= {a.asname for a in n.names if a.name == "PIL.Image" and a.asname}
    return modulos, sueltas


def _abre_sin_lista(ruta: Path) -> list:
    faltas = []
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    modulos, sueltas = _nombres_de_pil(arbol)
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Call):
            continue
        if isinstance(nodo.func, ast.Name):
            es = nodo.func.id in sueltas
        elif isinstance(nodo.func, ast.Attribute) and nodo.func.attr == "open":
            dueño = nodo.func.value
            nombre = dueño.id if isinstance(dueño, ast.Name) else getattr(dueño, "attr", "")
            es = nombre in modulos
        else:
            continue
        if es and not any(k.arg == "formats" for k in nodo.keywords):
            faltas.append(nodo.lineno)
    return faltas


def test_ninguna_apertura_de_imagen_sin_lista_de_formatos():
    """`Image.open` sin `formats=` solo vive en el cuerpo de `abrir_imagen`.
    Fail-closed: un archivo nuevo entra solo a la revisión."""
    malas = []
    for ruta in sorted(RAIZ.rglob("*.py")):
        rel = ruta.relative_to(RAIZ)
        if set(rel.parts[:-1]) & EXCLUIDAS or rel.name.startswith(("test_", "medicion_")):
            continue
        if any(p.startswith("medicion_") for p in rel.parts):
            continue
        for linea in _abre_sin_lista(ruta):
            malas.append(f"{rel}:{linea}")
    assert malas == [], f"Image.open sin formats= (usá imagenes.abrir_imagen): {malas}"


def test_el_detector_ve_una_apertura_sin_lista(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("from PIL import Image\nImage.open(b)\nImage.open(b, formats=['PNG'])\n")
    assert _abre_sin_lista(f) == [2]


def test_el_detector_ve_los_alias(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("from PIL import Image as I\nimport PIL.Image as P\nfrom PIL.Image import open as abrir\n"
                 "import PIL\nI.open(b)\nP.open(b)\nabrir(b)\nPIL.Image.open(b)\nP.open(b, formats=['PNG'])\n")
    assert _abre_sin_lista(f) == [5, 6, 7, 8]
