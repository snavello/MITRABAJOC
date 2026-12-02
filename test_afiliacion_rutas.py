"""Afiliación en línea de prueba (Herramientas de /entornos): las rutas. Didit y
la lectura del recibo se reemplazan por respuestas simuladas; las reglas se
prueban aparte en test_afiliacion.py. Necesita Postgres (como las demás rutas).

Correr con: python -m pytest test_afiliacion_rutas.py -q
"""
import documentos_muestra
import base64
import io
import os

os.environ["ENTORNO"] = "pruebas"   # antes de importar main: se lee al importar
os.environ["PIN_ENTORNOS"] = "13572468"

import pytest
from fastapi.testclient import TestClient

import afiliacion
import auth
import db
import entorno
import fechas
import identidad
import main

db.crear_tablas()
API = "/api/entornos/herramientas/afiliacion"
PAGINA = "/entornos/herramientas/afiliacion-prueba"
JPG = b"\xff\xd8\xff\xe0fake"

DATOS = {"cuil": "20-20279041-1", "dni": "20279041", "nombre": "Juan Pablo", "apellido": "Pérez",
         "nacimiento": "1990-01-15", "genero": "M"}


def _con_plataforma(usuario="snavello"):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"], auth.crear_sesion("plataforma", id_usuario=1, ident=usuario))
    return c


def _archivos(dorso=False):
    f = {"selfie": ("s.jpg", JPG, "image/jpeg"), "frente": ("f.jpg", JPG, "image/jpeg"),
         "recibo": ("r.jpg", documentos_muestra.jpeg(), "image/jpeg")}
    if dorso:
        f["dorso"] = ("d.jpg", JPG, "image/jpeg")
    return f


def _didit_simulado(ruta, campos, archivos):
    if ruta == "/id-verification/":
        return {"id_verification": {"status": "Approved", "document_number": "20279041", "first_name": "JUAN PABLO",
                                    "last_name": "PEREZ", "date_of_birth": "1990-01-15", "expiration_date": "2099-01-01",
                                    "warnings": []}}
    if ruta == "/passive-liveness/":
        return {"liveness": {"status": "Approved", "score": 98, "warnings": []}}
    if ruta == "/face-match/":
        return {"face_match": {"status": "Approved", "score": 90, "warnings": []}}
    if ruta == "/database-validation/":
        return {"database_validation": {"status": "Approved", "match_type": "full_match", "match_score": 100,
                                        "validations": {"identification_number": "full_match"}, "warnings": []}}
    raise AssertionError(ruta)


def _recibo(**cambios):
    r = {"periodo": "2026-10", "confianza": "alta",
         "empleado": {"cuil": "20202790411", "apellido_nombre": "PEREZ, JUAN PABLO"},
         "empleador": {"nombre": "Banco de Prueba"}}
    r.update(cambios)
    return r


@pytest.fixture(autouse=True)
def _limpio(monkeypatch):
    monkeypatch.setenv("DIDIT_API_KEY", "sk_test_prueba")
    monkeypatch.delenv("IDENTIDAD_TOPE_INTENTOS", raising=False)
    monkeypatch.setattr(identidad, "_post", _didit_simulado)
    monkeypatch.setattr(fechas, "hoy_texto", lambda: "2026-12-01")
    identidad.reiniciar_intentos()
    monkeypatch.setattr(main, "extraer", lambda *a, **k: (
        _recibo(), {"modelo": "m", "tokens_entrada": 1, "tokens_salida": 1, "duracion_ms": 5}))
    yield
    identidad.reiniciar_intentos()


def _con_recibo(monkeypatch, recibo):
    monkeypatch.setattr(main, "extraer", lambda *a, **k: (
        recibo, {"modelo": "m", "tokens_entrada": 1, "tokens_salida": 1, "duracion_ms": 5}))


def _estados(r):
    return {f["clave"]: f["estado"] for f in r["fases"]}


def _png_firma():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (400, 160), (0, 0, 0, 0))
    ImageDraw.Draw(img).line([(20, 120), (80, 40), (140, 120), (200, 40), (260, 110), (330, 60)],
                             fill=(10, 10, 10, 255), width=3)
    b = io.BytesIO()
    img.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def test_sin_pase_no_se_ve():
    c = TestClient(main.app)
    assert c.get(API + "/estado").status_code == 403
    assert c.post(API + "/verificar", data=DATOS, files=_archivos()).status_code == 403
    assert c.post(API + "/firmar", json={"firma": _png_firma()}).status_code == 403
    r = c.get(PAGINA, headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/entornos")


def test_en_la_demo_no_existe(monkeypatch):
    monkeypatch.setattr(entorno, "MUESTRA_DISTINTIVO", False)
    c = _con_plataforma()
    assert c.get(PAGINA).status_code == 404
    assert c.get(API + "/estado").status_code == 404
    assert c.post(API + "/verificar", data=DATOS, files=_archivos()).status_code == 404
    assert c.post(API + "/firmar", json={"firma": _png_firma()}).status_code == 404


def test_la_pagina_y_el_estado():
    c = _con_plataforma()
    r = c.get(PAGINA)
    assert r.status_code == 200 and "Afiliación en línea" in r.text
    e = c.get(API + "/estado").json()
    assert e["configurado"] and e["sandbox"] and e["meses_recibo"] == afiliacion.MESES_MAX_RECIBO
    assert [f["clave"] for f in e["fases"]] == ["local", "recibo", "documento", "vida", "cara", "renaper"]
    assert e["sindicato"]


def test_todo_en_regla_deja_firmar():
    c = _con_plataforma()
    r = c.post(API + "/verificar", data=DATOS, files=_archivos(dorso=True))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["resultado"] == "aprobable" and d["puede_firmar"] is True
    assert set(_estados(d).values()) == {"aprobado"}
    assert [f["clave"] for f in d["fases"]] == ["local", "recibo", "documento", "vida", "cara", "renaper"]
    assert d["recibo"]["periodo"] == "2026-10" and d["recibo"]["meses"] == 2
    assert d["llamadas_pagas"] == 5          # recibo + los cuatro de identidad
    texto = r.text
    for dato in ("20202790411", "20279041", "PEREZ", "Pérez"):
        assert dato not in texto             # nada personal en la respuesta


def test_cuil_invalido_corta_antes_de_gastar():
    c = _con_plataforma()
    r = c.post(API + "/verificar", data={**DATOS, "cuil": "20-20279041-9"}, files=_archivos()).json()
    assert r["resultado"] == "rechazar" and r["puede_firmar"] is False
    est = _estados(r)
    assert est["local"] == "rechazado" and est["recibo"] == "sin_correr" and est["documento"] == "sin_correr"
    assert r["llamadas_pagas"] == 0


def test_recibo_ajeno_o_viejo_corta_antes_de_didit(monkeypatch):
    c = _con_plataforma()
    llamadas = []
    monkeypatch.setattr(identidad, "_post", lambda *a: llamadas.append(a) or _didit_simulado(*a))
    _con_recibo(monkeypatch, _recibo(empleado={"cuil": "27111111116", "apellido_nombre": "OTRA PERSONA"}))
    r = c.post(API + "/verificar", data=DATOS, files=_archivos()).json()
    assert r["resultado"] == "rechazar" and r["puede_firmar"] is False
    assert _estados(r)["recibo"] == "rechazado" and _estados(r)["documento"] == "sin_correr"
    _con_recibo(monkeypatch, _recibo(periodo="2023-03"))
    r = c.post(API + "/verificar", data=DATOS, files=_archivos()).json()
    assert r["resultado"] == "rechazar" and _estados(r)["recibo"] == "rechazado"
    assert llamadas == []                      # no se gastó ninguna llamada a Didit


def test_recibo_dudoso_pasa_a_revision(monkeypatch):
    c = _con_plataforma()
    _con_recibo(monkeypatch, _recibo(alerta_adulteracion={"detectada": True, "motivo": "x"}))
    r = c.post(API + "/verificar", data=DATOS, files=_archivos()).json()
    assert r["resultado"] == "revisar" and r["puede_firmar"] is True
    assert _estados(r)["recibo"] == "revisar" and _estados(r)["renaper"] == "aprobado"


def test_si_la_ia_falla_queda_para_revision(monkeypatch):
    c = _con_plataforma()

    def falla(*a, **k):
        raise RuntimeError("sin crédito")
    monkeypatch.setattr(main, "extraer", falla)
    r = c.post(API + "/verificar", data=DATOS, files=_archivos()).json()
    assert r["resultado"] == "revisar" and _estados(r)["recibo"] == "error"
    assert _estados(r)["documento"] == "sin_correr"


def test_identidad_rechazada_no_deja_firmar(monkeypatch):
    c = _con_plataforma()

    def didit(ruta, campos, archivos):
        if ruta == "/passive-liveness/":
            return {"liveness": {"status": "Declined", "score": 10, "warnings": [{"risk": "FACE_IN_BLOCKLIST"}]}}
        return _didit_simulado(ruta, campos, archivos)
    monkeypatch.setattr(identidad, "_post", didit)
    r = c.post(API + "/verificar", data=DATOS, files=_archivos()).json()
    assert r["resultado"] == "rechazar" and r["puede_firmar"] is False
    assert _estados(r)["vida"] == "rechazado" and _estados(r)["cara"] == "sin_correr"


def test_faltan_archivos_y_formatos():
    c = _con_plataforma()
    sin_recibo = {k: v for k, v in _archivos().items() if k != "recibo"}
    assert c.post(API + "/verificar", data=DATOS, files=sin_recibo).status_code == 422
    malo = {**_archivos(), "recibo": ("r.gif", b"GIF89a", "image/gif")}
    assert c.post(API + "/verificar", data=DATOS, files=malo).status_code == 422


def test_tope_de_intentos(monkeypatch):
    monkeypatch.setenv("IDENTIDAD_TOPE_INTENTOS", "1")
    c = _con_plataforma()
    assert c.post(API + "/verificar", data=DATOS, files=_archivos()).status_code == 200
    assert c.post(API + "/verificar", data=DATOS, files=_archivos()).status_code == 429


def test_nada_se_guarda_en_la_base():
    c = _con_plataforma()
    antes = len(db.casos_herramienta(identidad.HERRAMIENTA))
    assert c.post(API + "/verificar", data=DATOS, files=_archivos()).status_code == 200
    assert len(db.casos_herramienta(identidad.HERRAMIENTA)) == antes
    assert db.casos_herramienta("afiliacion") == []


def test_firma_y_bienvenida():
    c = _con_plataforma()
    r = c.post(API + "/firmar", json={"firma": _png_firma(), "nombre": "juan pablo"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] and d["mensaje"].startswith("Bienvenido/a Juan al sindicato ")
    assert d["sindicato"] in d["mensaje"]


def test_firma_vacia_se_rechaza():
    c = _con_plataforma()
    assert c.post(API + "/firmar", json={"firma": ""}).status_code == 422
    assert c.post(API + "/firmar", json={"firma": "data:image/png;base64,AAAA"}).status_code == 422
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGBA", (400, 160), (0, 0, 0, 0)).save(b, "PNG")
    vacia = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    assert c.post(API + "/firmar", json={"firma": vacia}).status_code == 422


def test_la_marca_de_la_bancaria_si_existe():
    marca = main._marca_afiliacion()
    assert marca["nombre"]
    assert marca["color_base"].startswith("#")
    assert afiliacion.MESES_MAX_RECIBO == 36
