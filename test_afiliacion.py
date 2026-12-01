"""Afiliación en línea de prueba (Herramientas de /entornos): las reglas puras.
Sin base ni red. Correr con: python -m pytest test_afiliacion.py -q
"""
import base64
import io

import afiliacion as a

DECLARADO = {"cuil": "20-20279041-1", "nombre": "Juan Pablo", "apellido": "Pérez"}
HOY = "2026-12-01"


def _recibo(**cambios):
    r = {"periodo": "2026-10", "confianza": "alta",
         "empleado": {"cuil": "20202790411", "apellido_nombre": "PEREZ, JUAN PABLO"},
         "empleador": {"nombre": "Banco de Prueba"}}
    r.update(cambios)
    return r


def test_antiguedad_del_periodo():
    assert a.meses_de_antiguedad("2026-12", HOY) == 0
    assert a.meses_de_antiguedad("2026-06", HOY) == 6
    assert a.meses_de_antiguedad("2023-12", HOY) == 36
    assert a.meses_de_antiguedad("2027-01", HOY) == -1
    assert a.meses_de_antiguedad("10/2026", HOY) == 2          # MM/AAAA también vale
    assert a.meses_de_antiguedad("2025-12", HOY) == 12          # cruza el año
    assert a.meses_de_antiguedad("basura", HOY) is None
    assert a.meses_de_antiguedad("2026-13", HOY) is None


def test_recibo_en_regla():
    r = a.chequear_recibo(_recibo(), DECLARADO, HOY)
    assert r["estado"] == "aprobado"
    assert r["resumen"] == {"periodo": "2026-10", "empleador": "Banco de Prueba", "meses": 2}
    assert all(c["ok"] is True for c in r["chequeos"])


def test_recibo_de_otra_persona_se_rechaza():
    ajeno = _recibo(empleado={"cuil": "27111111116", "apellido_nombre": "PEREZ, JUAN PABLO"})
    r = a.chequear_recibo(ajeno, DECLARADO, HOY)
    assert r["estado"] == "rechazado"
    assert [c["ok"] for c in r["chequeos"] if c["clave"] == "cuil_del_recibo"] == [False]


def test_recibo_viejo_o_del_futuro_se_rechaza():
    assert a.chequear_recibo(_recibo(periodo="2023-11"), DECLARADO, HOY)["estado"] == "rechazado"
    assert a.chequear_recibo(_recibo(periodo="2027-02"), DECLARADO, HOY)["estado"] == "rechazado"
    # justo en el límite (36 meses) sí pasa
    assert a.chequear_recibo(_recibo(periodo="2023-12"), DECLARADO, HOY)["estado"] == "aprobado"


def test_el_tope_dicho_en_texto(monkeypatch):
    for meses, texto in ((6, "6 meses"), (12, "1 año"), (36, "3 años")):
        monkeypatch.setattr(a, "MESES_MAX_RECIBO", meses)
        assert a.texto_antiguedad() == texto


def test_nombre_distinto_se_rechaza_y_sin_nombre_se_revisa():
    otro = _recibo(empleado={"cuil": "20202790411", "apellido_nombre": "GOMEZ, MARIA"})
    assert a.chequear_recibo(otro, DECLARADO, HOY)["estado"] == "rechazado"
    sin = _recibo(empleado={"cuil": "20202790411", "apellido_nombre": None})
    assert a.chequear_recibo(sin, DECLARADO, HOY)["estado"] == "revisar"


def test_lo_que_no_se_pudo_leer_se_revisa_y_la_lectura_baja_se_rechaza():
    sin_cuil = _recibo(empleado={"cuil": None, "apellido_nombre": "PEREZ, JUAN PABLO"})
    assert a.chequear_recibo(sin_cuil, DECLARADO, HOY)["estado"] == "revisar"
    assert a.chequear_recibo(_recibo(periodo=None), DECLARADO, HOY)["estado"] == "revisar"
    assert a.chequear_recibo(_recibo(alerta_adulteracion={"detectada": True}), DECLARADO, HOY)["estado"] == "revisar"
    baja = a.chequear_recibo(_recibo(confianza="baja"), DECLARADO, HOY)
    assert baja["estado"] == "rechazado" and baja["resumen"] == {}


def test_el_resumen_no_lleva_datos_personales():
    r = a.chequear_recibo(_recibo(), DECLARADO, HOY)
    texto = repr(r["resumen"]) + repr([c["detalle"] for c in r["chequeos"]])
    for dato in ("20202790411", "PEREZ", "JUAN", "20279041"):
        assert dato not in texto.upper()


def test_resultado_final():
    assert a.resultado_final("aprobable", "aprobado") == "aprobable"
    assert a.resultado_final("aprobable", "revisar") == "revisar"
    assert a.resultado_final("revisar", "aprobado") == "revisar"
    assert a.resultado_final("rechazar", "aprobado") == "rechazar"
    assert a.resultado_final("aprobable", "rechazado") == "rechazar"


def _png(trazo=True, ancho=400, alto=160, grueso=3):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    if trazo:
        d = ImageDraw.Draw(img)
        d.line([(20, 120), (80, 40), (140, 120), (200, 40), (260, 110), (330, 60)], fill=(10, 10, 10, 255), width=grueso)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def test_firma_con_trazo_pasa():
    assert a.firma_valida(_png()) == (True, "")


def test_firma_vacia_corta_o_rara_no_pasa():
    assert a.firma_valida(b"")[0] is False
    assert a.firma_valida(_png(trazo=False))[0] is False
    assert a.firma_valida(b"no soy una imagen")[0] is False
    # un punto: casi sin tinta y sin ancho
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (400, 160), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((100, 60, 106, 66), fill=(0, 0, 0, 255))
    b = io.BytesIO()
    img.save(b, "PNG")
    assert a.firma_valida(b.getvalue())[0] is False
    # una imagen que no es PNG
    jpg = io.BytesIO()
    Image.new("RGB", (400, 160), "white").save(jpg, "JPEG")
    assert a.firma_valida(jpg.getvalue())[0] is False


def test_firma_de_dataurl():
    datos = _png()
    url = "data:image/png;base64," + base64.b64encode(datos).decode()
    assert a.firma_de_dataurl(url) == datos
    assert a.firma_de_dataurl("data:image/jpeg;base64,AAAA") == b""
    assert a.firma_de_dataurl("hola") == b""
    assert a.firma_de_dataurl(None) == b""


def test_bienvenida():
    assert a.bienvenida("juan pablo", "La Bancaria") == "Bienvenido/a Juan al sindicato La Bancaria"
    assert a.bienvenida("", "La Bancaria") == "Bienvenido/a al sindicato La Bancaria"
