"""QA adversarial de los formatos de imagen (imagenes.abrir_imagen / jpeg_admitido).

Corre cada puerta de subida con archivos de formatos que la app no ofrece y con
cabeceras JPEG armadas a mano; mira que la respuesta sea la de siempre (400 o
el aviso) y que no quede guardado el archivo rechazado.

Correr con: python -m pytest test_qa_formatos_imagen.py -q
"""
import os
import struct
from io import BytesIO

os.environ.setdefault("PLATAFORMA_PASSWORD", "test-plataforma")

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import auth
import db
import imagenes
import main

db.crear_tablas()


def _img(formato, **kw):
    s = BytesIO()
    Image.new("RGB", (300, 200), (200, 60, 20)).save(s, formato, **kw)
    return s.getvalue()


def _jpeg() -> bytes:
    return _img("JPEG")


def _sof(datos: bytes, codigo: int) -> bytes:
    return datos.replace(b"\xff\xc0", bytes([0xFF, codigo]), 1)


# Lo que ninguna puerta tiene que guardar ni dar por buena.
MALOS = {
    "tiff": _img("TIFF"),
    "bmp": _img("BMP"),
    "ico": _img("ICO"),
    "ppm": _img("PPM"),
    "sin_perdida": _sof(_jpeg(), 0xC3),
    "aritmetico": _sof(_jpeg(), 0xC9),
    "vacio": b"",
    "azar": bytes(range(256)) * 20,
}


# ------------------------------------------------------------ jpeg_admitido

def _segmento_sof(jpeg: bytes) -> bytes:
    k = jpeg.index(b"\xff\xc0")
    return jpeg[k:k + 2 + int.from_bytes(jpeg[k + 2:k + 4], "big")]


def test_ff00_es_relleno_y_no_un_marcador():
    """FF 00 no es un marcador: se salta igual que lo hace el decodificador."""
    j = _jpeg()
    oculto = bytes([0xFF, 0xC3]) + _segmento_sof(j)[2:]
    falso = b"\xff\x00" + struct.pack(">H", 2 + len(oculto)) + oculto
    assert not imagenes.jpeg_admitido(j[:2] + falso + j[2:])


def test_jpeg_comunes_de_distintas_formas_pasan():
    from PIL import ImageCms
    base = Image.effect_noise((300, 200), 60).convert("RGB")

    def sv(im, **kw):
        s = BytesIO(); im.save(s, "JPEG", **kw); return s.getvalue()
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    exif = Image.Exif(); exif[274] = 6
    for datos in (sv(base, quality=100), sv(base, progressive=True), sv(base.convert("CMYK")),
                  sv(base.convert("L")), sv(base, subsampling=0), sv(base, subsampling=2),
                  sv(base, exif=exif), sv(base, icc_profile=icc + b"\0" * 200000),
                  sv(base, comment=b"c" * 60000), sv(base, optimize=True)):
        assert imagenes.jpeg_admitido(datos)
        imagenes.achicar(datos, "publicacion", "f.jpg")


def test_el_relleno_ff_y_los_bytes_finales_no_molestan():
    j = _jpeg()
    assert imagenes.jpeg_admitido(j[:2] + b"\xff\xff\xff" + j[2:])
    assert imagenes.jpeg_admitido(j + b"basura")


def test_jpeg_truncado_y_cabeceras_raras_no_tiran_excepcion():
    j = _jpeg()
    for n in range(0, 200):
        assert imagenes.jpeg_admitido(j[:n]) in (True, False)
    assert not imagenes.jpeg_admitido(b"\xff\xd8\xff\xfe\x00\x00")
    assert not imagenes.jpeg_admitido(b"\xff\xd8\xff\xfe\x00\x01\xff")


# ----------------------------------------------------------------- puertas

def _plataforma():
    c = TestClient(main.app)
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"],
                  auth.crear_sesion("plataforma", id_usuario=1, ident="snavello"))
    return c


def _admin(modulos):
    with db.get_session() as s:
        sind = db.Sindicato(nombre="QAF " + "-".join(modulos), slug="qaf-" + "-".join(modulos),
                            modulos_habilitados=modulos)
        s.add(sind); s.commit(); s.refresh(sind)
        u = db.UsuarioSindicato(sindicato_id=sind.id, usuario=f"20{sind.id:09d}", nombre="Admin",
                                clave_hash=auth.hashear_clave("x"), debe_cambiar_clave=False,
                                es_super_admin=True)
        s.add(u); s.commit(); s.refresh(u)
        sid, uid = sind.id, u.id
    c = TestClient(main.app)
    c.cookies.set("sesion_sindicato", auth.crear_sesion("sindicato", uid, sid))
    return c, sid


@pytest.mark.parametrize("nombre", sorted(MALOS))
def test_perfil_del_afiliado_rechaza_con_400(nombre):
    cuil = "20111111112"
    with db.get_session() as s:
        if not s.exec(
                db.select(db.CuentaTrabajador).where(db.CuentaTrabajador.cuil == cuil)).first():
            s.add(db.CuentaTrabajador(cuil=cuil, clave_hash=auth.hashear_clave("x"))); s.commit()
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil))
    r = c.post("/api/perfil/foto", files={"foto": ("f.jpg", MALOS[nombre], "image/jpeg")})
    assert r.status_code == 400, r.text
    with db.get_session() as s:
        cu = s.exec(db.select(db.CuentaTrabajador).where(db.CuentaTrabajador.cuil == cuil)).first()
        assert cu.foto_datos is None or cu.foto_datos[:4] == b"RIFF"


@pytest.mark.parametrize("nombre", sorted(MALOS))
def test_noticia_y_beneficio_no_guardan_lo_rechazado(nombre):
    c, sid = _admin(["noticias", "beneficios"])
    r = c.post("/admin/noticia", data={"titulo": "T", "fecha_desde": "2020-01-01", "fecha_hasta": "2099-12-31"},
               files={"imagen1": ("f.jpg", MALOS[nombre], "image/jpeg")},
               headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code in (303, 400), r.text
    r = c.post("/admin/beneficio", data={"rubro": "X", "fecha_desde": "2020-01-01", "fecha_hasta": "2099-12-31"},
               files={"imagen": ("f.png", MALOS[nombre], "image/png")},
               headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code in (303, 400), r.text
    with db.get_session() as s:
        for n in s.exec(db.select(db.Noticia).where(db.Noticia.sindicato_id == sid)).all():
            assert n.imagen1_datos is None or n.imagen1_datos[:4] == b"RIFF"
        for b in s.exec(db.select(db.Beneficio).where(db.Beneficio.sindicato_id == sid)).all():
            assert b.imagen_datos is None or b.imagen_datos[:4] == b"RIFF"


@pytest.mark.parametrize("nombre", sorted(MALOS))
def test_logo_de_sindicato_rechaza_sin_guardar(nombre):
    c = _plataforma()
    nom = "QAF Logo " + nombre
    r = c.post("/plataforma/sindicato", data={"nombre": nom, "color_base": "#0f2240"},
               files={"logo": ("l.png", MALOS[nombre], "image/png")},
               headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code in (303, 400), r.text
    with db.get_session() as s:
        sind = s.exec(db.select(db.Sindicato).where(db.Sindicato.nombre == nom)).first()
        if nombre == "vacio":      # un archivo vacío cuenta como «no subió logo»
            return
        assert sind is None or not sind.logo_datos


@pytest.mark.parametrize("nombre", sorted(MALOS) + ["gif"])
def test_fotos_de_portada_rechazan_con_400(nombre):
    datos = _img("GIF") if nombre == "gif" else MALOS[nombre]
    r = _plataforma().post("/plataforma/fotos-tema", data={"tema": "laguna"},
                           files={"archivo": ("f.jpg", datos, "image/jpeg")})
    assert r.status_code == 400, r.text


@pytest.mark.parametrize("nombre", sorted(MALOS))
def test_adjunto_de_notificacion_imagen_rechazada_no_se_guarda(nombre):
    c, sid = _admin(["notificaciones"])
    r = c.post("/admin/notificacion", data={"texto": "hola", "criterio": "todos"},
               files={"adjunto": ("f.jpg", MALOS[nombre], "image/jpeg")}, follow_redirects=False)
    assert r.status_code in (303, 400), r.text
    with db.get_session() as s:
        for n in s.exec(db.select(db.Notificacion).where(db.Notificacion.sindicato_id == sid)).all():
            assert n.adjunto_datos is None


def test_fotos_de_portada_siguen_aceptando_lo_de_siempre():
    for f in ("JPEG", "PNG", "WEBP"):
        r = _plataforma().post("/plataforma/fotos-tema", data={"tema": "laguna"},
                               files={"archivo": ("f", Image.new("RGB", (900, 700), "red"), "image/png")}
                               if False else {"archivo": ("f", _img_grande(f), "image/png")})
        assert r.status_code == 200, (f, r.text)


def _img_grande(formato):
    s = BytesIO()
    Image.effect_noise((900, 700), 40).convert("RGB").save(s, formato)
    return s.getvalue()
