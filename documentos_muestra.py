"""Documentos mínimos y VÁLIDOS para las pruebas que suben un archivo a una ruta
de lectura: una foto JPG, PNG o WEBP chica o un PDF de una página. Las rutas que
mandan un documento a la IA lo reconocen por su contenido, así que un relleno
(`b"x"`) ya no pasa. También los formatos que se rechazan."""
from __future__ import annotations

import io

from PIL import Image


def _imagen(formato: str, lado: int = 24, **kw) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (lado, lado), "white").save(buf, format=formato, **kw)
    return buf.getvalue()


def jpeg(lado: int = 24) -> bytes:
    return _imagen("JPEG", lado)


def png(lado: int = 24) -> bytes:
    return _imagen("PNG", lado)


def webp(lado: int = 24) -> bytes:
    return _imagen("WEBP", lado)


def pdf() -> bytes:
    return _imagen("PDF", 200)


def no_admitidos() -> dict[str, bytes]:
    """Lo que NO se lee: nombre -> bytes."""
    return {
        "tiff": _imagen("TIFF"),
        "bmp": _imagen("BMP"),
        "gif": _imagen("GIF"),
        "ico": _imagen("ICO", 32),
        "jpeg_sin_perdida": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
                            b"\xff\xc3\x00\x0b\x08\x00\x08\x00\x08\x01\x01\x11\x00\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xff\xd9",
        "texto": b"esto es texto plano, no una imagen",
        "vacio": b"",
        "svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"></svg>',
        "heic": b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic",
    }


def png_marcado(marca: bytes | str) -> bytes:
    """Un PNG válido que lleva `marca` en un texto de los metadatos: dos marcas
    distintas dan dos archivos distintos, y `marca_de` la devuelve (para las
    pruebas que simulan la lectura según qué archivo llegó)."""
    from PIL.PngImagePlugin import PngInfo
    texto = marca.decode() if isinstance(marca, bytes) else marca
    info = PngInfo()
    info.add_text("marca", texto)
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), "white").save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def marca_de(contenido: bytes) -> bytes:
    with Image.open(io.BytesIO(contenido), formats=["PNG"]) as img:
        return img.text["marca"].encode()
