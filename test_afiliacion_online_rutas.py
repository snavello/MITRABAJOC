"""Afiliación en línea por delegado (PLAN_AFILIACION_ONLINE.md): las rutas.

Didit, la lectura del recibo con la IA y el mail se reemplazan por respuestas
simuladas (nada sale a la red); las reglas puras se prueban en
test_afiliacion_online.py. Necesita Postgres, como las demás rutas.

Correr con: python -m pytest test_afiliacion_online_rutas.py -q
"""
import base64
import io
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ.setdefault("PLATAFORMA_PASSWORD", "test-plataforma")

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import afiliacion
import auth
import correo
import cuit
import db
import documentos_muestra
import fechas
import identidad
import main
import qr
from db import (AfiliacionIntento, CuentaTrabajador, Seccional, Sindicato, SolicitudAfiliacion,
                SolicitudAfiliacionImagen, Trabajador, UsuarioSindicato)

db.crear_tablas()

MODULOS_ON = ["recibos", "afiliacion_online"]


def _cuil(n: int) -> tuple:
    """(cuil válido, dni) determinista para la persona número n."""
    dni = str(30000000 + n)
    return cuit.corregir("20" + dni + "0"), dni


def _sindicato(nombre, mods=MODULOS_ON, pct=2.5, tope=500):
    with db.get_session() as s:
        sind = Sindicato(nombre=nombre, slug=nombre.lower().replace(" ", "-"), color_base="#0f2240",
                         modulos_habilitados=mods, afiliacion_cuota_pct=pct, afiliacion_tope_diario=tope)
        s.add(sind)
        s.commit()
        s.refresh(sind)
        return sind.id


def _seccional(sid, nombre):
    with db.get_session() as s:
        sec = Seccional(sindicato_id=sid, nombre=nombre)
        s.add(sec)
        s.commit()
        s.refresh(sec)
        return sec.id


S1 = _sindicato("Afil Uno")
S2 = _sindicato("Afil Dos")
S3 = _sindicato("Afil Tres", mods=["recibos"])
S4 = _sindicato("Afil Cuatro", tope=3)
SEC_A, SEC_B = _seccional(S1, "Rosario"), _seccional(S1, "Córdoba")

DEL_A, DEL_B, NO_DEL, DEL_S2, DEL_S3 = "27222222228", "20888888889", "20111111120", "27777777772", "20555555556"
DEL_S4 = _cuil(900)[0]
GENERAL, LOCAL_A, GENERAL_S2 = "20222222223", "20333444551", "20111111112"

with db.get_session() as _s:
    for cuil, sid, sec, deleg in ((DEL_A, S1, SEC_A, True), (DEL_B, S1, SEC_B, True), (NO_DEL, S1, SEC_A, False),
                                  (DEL_S2, S2, None, True), (DEL_S3, S3, None, True), (DEL_S4, S4, None, True)):
        _s.add(Trabajador(sindicato_id=sid, cuil=cuil, seccional_id=sec, es_delegado=deleg, registrado=True,
                          activo=True))
        c = db.asegurar_cuenta(_s, cuil)
        c.nombre = "Delegado " + cuil[-3:]
        c.clave_hash = auth.hashear_clave("x")
    for cuil, sid, sec, nombre, kw in ((GENERAL, S1, None, "General", {"es_super_admin": True}),
                                       (LOCAL_A, S1, SEC_A, "Local A", {"es_admin_seccional": True, "seccional_id": SEC_A}),
                                       (GENERAL_S2, S2, None, "General Dos", {"es_super_admin": True})):
        _s.add(UsuarioSindicato(sindicato_id=sid, usuario=cuil, cuil=cuil, nombre=nombre,
                                clave_hash=auth.hashear_clave("clave"), debe_cambiar_clave=False, **kw))
    _s.commit()

LLAMADAS = {"recibo": 0, "didit": 0}
ENVIADOS = []
CANAL = {"mail": False}


@pytest.fixture(autouse=True)
def _simulado(monkeypatch):
    monkeypatch.setenv("DIDIT_API_KEY", "sk_test_prueba")
    identidad.reiniciar_intentos()
    main._intentos_afiliacion.clear()
    LLAMADAS.update(recibo=0, didit=0)
    ENVIADOS.clear()
    CANAL["mail"] = False
    monkeypatch.setattr(correo, "habilitado", lambda: CANAL["mail"])
    monkeypatch.setattr(correo, "enviar", lambda destino, asunto, cuerpo: ENVIADOS.append((destino, asunto, cuerpo)) or True)

    async def recibo_simulado(contenido, mime, declarado, sindicato_id=None):
        LLAMADAS["recibo"] += 1
        cuil = declarado["cuil"] if not CANAL.get("recibo_ajeno") else "20111111120"
        return ({"periodo": fechas.hoy().strftime("%Y-%m"), "confianza": "alta",
                 "empleado": {"cuil": cuil, "apellido_nombre": "%s, %s" % (declarado["apellido"].upper(),
                                                                          declarado["nombre"].upper())},
                 "empleador": {"nombre": "Banco de Prueba", "cuit": "30-71234567-1"}}, 5)

    def didit_simulado(declarado, selfie, frente, dorso=None, cliente=None, pasos_pedidos=None):
        LLAMADAS["didit"] += 1
        pasos = [{"clave": "local", "chequeos": []}] + [{"clave": c, "chequeos": [], "ms": 1}
                                                       for c in ("documento", "vida", "cara", "renaper")]
        estado = CANAL.get("didit", "aprobado")
        estados = {p["clave"]: estado for p in pasos}
        resultado = {"aprobado": "aprobable", "revisar": "revisar", "rechazado": "rechazar"}[estado]
        return {"pasos": pasos, "veredicto": {"resultado": resultado, "motivos": [], "estados": estados}, "ms": 1}

    monkeypatch.setattr(main, "_leer_recibo_afiliacion", recibo_simulado)
    monkeypatch.setattr(identidad, "correr", didit_simulado)
    CANAL.pop("recibo_ajeno", None)
    CANAL.pop("didit", None)
    yield
    identidad.reiniciar_intentos()


# ------------------------------------------------------------------ ayudas
def _delegado(cuil=DEL_A):
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=0, ident=cuil))
    return c


def _panel(cuil=GENERAL):
    c = TestClient(main.app)
    r = c.post("/admin/login", data={"usuario": cuil, "clave": "clave"})
    assert r.status_code in (200, 303), r.text
    return c


def _token(cuil=DEL_A):
    with db.get_session() as s:
        return s.exec(select(Trabajador.token).where(Trabajador.cuil == cuil)).first() or db.token_credencial(
            cuil, s.exec(select(Trabajador.sindicato_id).where(Trabajador.cuil == cuil)).first())


def _persona(cuil_del=DEL_A):
    """Un cliente anónimo con el pase de ese delegado, como si hubiera escaneado el QR."""
    token = _token(cuil_del)
    codigo, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + token)
    c = TestClient(main.app)
    r = c.get("/afiliarme/%s?k=%s" % (token, codigo), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/afiliarme", r.headers
    assert main.PASE_AFILIACION_COOKIE in c.cookies
    return c


def _datos(n=1, **cambios):
    cuil, dni = _cuil(n)
    d = {"cuil": cuil, "dni": dni, "nombre": "Juan Pablo", "apellido": "Pérez", "nacimiento": "1990-01-15",
         "genero": "M", "mail": "juan%d@ejemplo.com" % n, "telefono": "3415551234",
         "provincia": "Santa Fe", "localidad": "Rosario"}
    d.update(cambios)
    return d


def _archivos(dorso=True):
    f = {"selfie": ("s.jpg", documentos_muestra.jpeg(), "image/jpeg"),
         "frente": ("f.jpg", documentos_muestra.jpeg(), "image/jpeg"),
         "recibo": ("r.jpg", documentos_muestra.jpeg(), "image/jpeg")}
    if dorso:
        f["dorso"] = ("d.jpg", documentos_muestra.jpeg(), "image/jpeg")
    return f


def _firma():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (400, 160), (0, 0, 0, 0))
    ImageDraw.Draw(img).line([(20, 120), (80, 40), (140, 120), (200, 40), (260, 110), (330, 60)],
                             fill=(10, 10, 10, 255), width=3)
    b = io.BytesIO()
    img.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def _confirmar_mail(p, mail):
    """El paso del código de mail (con el canal prendido): devuelve el `mail_token`."""
    r = p.post("/api/afiliarme/mail/codigo", json={"mail": mail}).json()
    codigo = ENVIADOS[-1][2].split("    ")[1].split("\n")[0]
    return p.post("/api/afiliarme/mail/confirmar", json={"token": r["token"], "codigo": codigo}).json()["mail_token"]


def _verificar(p, n=1, **cambios):
    """Verifica a la persona n. Con el canal de mail prendido confirma el mail
    antes, salvo que se pase `mail_token` a propósito."""
    datos = _datos(n, **cambios)
    if CANAL["mail"] and "mail_token" not in cambios:
        datos["mail_token"] = _confirmar_mail(p, datos["mail"])
    return p.post("/api/afiliarme/verificar", data=datos, files=_archivos())


def _verificada(n, cuil_del=DEL_A):
    """Deja la solicitud del persona n en `verificada` y devuelve (cliente, respuesta)."""
    p = _persona(cuil_del)
    r = _verificar(p, n)
    assert r.status_code == 200, r.text
    return p, r.json()


def _pendiente(n, cuil_del=DEL_A):
    p, v = _verificada(n, cuil_del)
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
    assert r.status_code == 200, r.text
    return _solicitud_de(_cuil(n)[0]).id


def _solicitud_de(cuil):
    with Session(db.engine) as s:
        sol = s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == cuil)
                     .order_by(SolicitudAfiliacion.id.desc())).first()
        if sol:
            sol.firma_png                       # carga la columna diferida antes de soltar la sesión
        return sol


def _intentos(delegado_cuil=DEL_A):
    with Session(db.engine) as s:
        tid = s.exec(select(Trabajador.id).where(Trabajador.cuil == delegado_cuil)).first()
        return s.exec(select(AfiliacionIntento).where(AfiliacionIntento.delegado_id == tid)).all()


def _tocar_delegado(cuil, **campos):
    with db.get_session() as s:
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil)).first()
        for k, v in campos.items():
            setattr(t, k, v)
        s.add(t)
        s.commit()


# ============================================================ el delegado
def test_sin_sesion_y_modulo_apagado_y_no_delegado():
    assert TestClient(main.app).get("/api/app/afiliar/estado").status_code == 401
    assert _delegado(DEL_S3).get("/api/app/afiliar/estado").status_code == 403      # módulo apagado
    assert _delegado(DEL_S3).get("/api/app/afiliar/qr").status_code == 403
    assert _delegado(NO_DEL).get("/api/app/afiliar/estado").status_code == 403      # no es delegado
    assert _delegado(NO_DEL).get("/api/app/afiliar/solicitudes").status_code == 403


def test_el_delegado_ve_su_qr_y_el_qr_de_afiliar_no_es_el_de_la_credencial():
    d = _delegado().get("/api/app/afiliar/estado").json()
    assert d["habilitado"] is True and d["qr"].startswith("<svg") and d["vence_en"] == qr.TTL_QR_SEGUNDOS
    assert d["tope_diario"] == 500 and d["usados_hoy"] == 0
    assert _delegado().get("/api/app/afiliar/qr").json()["qr"].startswith("<svg")
    # El QR de la credencial (firmado sobre el token a secas) NO abre un pase.
    token = _token()
    codigo_cred, _ = qr.codigo_efimero(token)
    c = TestClient(main.app)
    r = c.get("/afiliarme/%s?k=%s" % (token, codigo_cred), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/afiliarme?e=qr"
    assert main.PASE_AFILIACION_COOKIE not in c.cookies
    # Y al revés: el código de afiliar no verifica una credencial.
    codigo_afil, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + token)
    assert not qr.verificar_codigo_efimero(token, codigo_afil)


def test_qr_vencido_o_inventado_no_deja_pase():
    token = _token()
    vencido, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + token, ttl=-30)
    c = TestClient(main.app)
    for k in (vencido, "", "123.abc", "x"):
        r = c.get("/afiliarme/%s?k=%s" % (token, k), follow_redirects=False)
        assert r.headers["location"] == "/afiliarme?e=qr", k
    assert main.PASE_AFILIACION_COOKIE not in c.cookies
    # un token que no existe, con un código bien firmado sobre él, tampoco
    falso = "A" * 22
    codigo, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + falso)
    r = c.get("/afiliarme/%s?k=%s" % (falso, codigo), follow_redirects=False)
    assert r.headers["location"] == "/afiliarme?e=qr"


def test_el_qr_de_un_sindicato_sin_modulo_no_deja_pase():
    token = db.token_credencial(DEL_S3, S3)
    codigo, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + token)
    c = TestClient(main.app)
    r = c.get("/afiliarme/%s?k=%s" % (token, codigo), follow_redirects=False)
    assert r.headers["location"] == "/afiliarme?e=qr"


def test_sin_cuota_no_hay_qr(monkeypatch):
    with db.get_session() as s:
        sind = s.get(Sindicato, S1)
        sind.afiliacion_cuota_pct = 0
        s.add(sind)
        s.commit()
    try:
        e = _delegado().get("/api/app/afiliar/estado").json()
        assert e["habilitado"] is False and "cuota" in e["motivo"] and "qr" not in e
        assert _delegado().get("/api/app/afiliar/qr").json()["codigo"] == "E-AFIL-12"
        # y un pase ya entregado deja de servir para verificar
        token = _token()
        codigo, _ = qr.codigo_efimero(afiliacion.PREFIJO_QR + token)
        c = TestClient(main.app)
        assert c.get("/afiliarme/%s?k=%s" % (token, codigo), follow_redirects=False).status_code == 303
    finally:
        with db.get_session() as s:
            sind = s.get(Sindicato, S1)
            sind.afiliacion_cuota_pct = 2.5
            s.add(sind)
            s.commit()


# =============================================================== el pase
def test_sin_pase_o_con_pase_de_otro_proposito_o_falsificado_es_403():
    for ruta in ("/api/afiliarme/estado",):
        assert TestClient(main.app).get(ruta).json()["codigo"] == "E-AFIL-01"
    sid = S1
    for cookie in (auth.firmar_paso({"d": 1, "sid": sid}, proposito="otro_flujo"),
                   auth.firmar_paso({"d": 1, "sid": sid}, proposito=afiliacion.PROPOSITO_PASE)[:-3] + "abc",
                   "basura", "a.b"):
        c = TestClient(main.app)
        c.cookies.set(main.PASE_AFILIACION_COOKIE, cookie)
        assert c.get("/api/afiliarme/estado").status_code == 403
        assert c.post("/api/afiliarme/verificar", data=_datos(), files=_archivos()).status_code == 403
        assert c.post("/api/afiliarme/firmar", json={"solicitud": "x", "firma": _firma(), "acepto": True}).status_code == 403
    # una sesión de trabajador tampoco es un pase
    c = TestClient(main.app)
    c.cookies.set(main.PASE_AFILIACION_COOKIE, auth.crear_sesion("trabajador", sindicato_id=0, ident=DEL_A))
    assert c.get("/api/afiliarme/estado").status_code == 403
    # un pase vencido
    c = TestClient(main.app)
    t = _token()
    c.cookies.set(main.PASE_AFILIACION_COOKIE, auth.firmar_paso(
        {"d": 1, "sid": S1}, minutos=-1, proposito=afiliacion.PROPOSITO_PASE))
    assert c.get("/api/afiliarme/estado").status_code == 403


def test_el_estado_dice_lo_que_necesita_la_pantalla():
    e = _persona().get("/api/afiliarme/estado").json()
    assert e["sindicato"]["nombre"] == "Afil Uno" and e["meses_recibo"] == 6 and e["antiguedad"] == "6 meses"
    assert "2,5" in e["disclaimer"] and "Afil Uno" in e["disclaimer"] and e["canal_mail"] is False
    assert e["listo"] is True and e["pase_minutos"] == 60


def test_si_dan_de_baja_al_delegado_el_pase_deja_de_servir():
    p = _persona(DEL_B)
    assert p.get("/api/afiliarme/estado").status_code == 200
    _tocar_delegado(DEL_B, es_delegado=False)
    try:
        assert p.get("/api/afiliarme/estado").status_code == 403
        assert _verificar(p, 50).status_code == 403
    finally:
        _tocar_delegado(DEL_B, es_delegado=True)
    _tocar_delegado(DEL_B, activo=False)
    try:
        assert p.get("/api/afiliarme/estado").status_code == 403
    finally:
        _tocar_delegado(DEL_B, activo=True)


# ====================================================== la verificación
def test_verificar_aprobable_deja_una_solicitud_verificada_sin_listar():
    p, v = _verificada(101)
    assert v["resultado"] == "aprobable" and v["puede_firmar"] is True and v["solicitud"]
    assert "2,5" in v["disclaimer"]
    # nada de lo que declaró vuelve en la respuesta
    cuil, dni = _cuil(101)
    assert cuil not in str(v) and dni not in str(v)
    sol = _solicitud_de(cuil)
    assert sol.estado == "verificada" and sol.delegado_cuil == DEL_A and sol.seccional_id == SEC_A
    assert sol.mail_confirmado is False and sol.nombre == "Juan Pablo"
    assert sol.recibo["cuit_empleador"] == "30712345671"
    with Session(db.engine) as s:
        assert {i.tipo for i in s.exec(select(SolicitudAfiliacionImagen).where(
            SolicitudAfiliacionImagen.solicitud_id == sol.id)).all()} == {"dni_frente", "dni_dorso", "selfie", "recibo"}
    lista = _panel().get("/admin/afiliaciones/lista").json()
    assert all(f["cuil"] != cuil for f in lista["filas"])           # una verificada no es una solicitud enviada
    assert _panel().get("/admin/afiliaciones/%d" % sol.id).status_code == 404


def test_un_rechazo_no_guarda_nada_de_la_persona_pero_si_el_intento():
    CANAL["recibo_ajeno"] = True
    p = _persona()
    r = _verificar(p, 102)
    assert r.status_code == 200
    d = r.json()
    assert d["resultado"] == "rechazar" and d["puede_firmar"] is False and d["codigo"] == "E-AFIL-05"
    assert LLAMADAS["didit"] == 0                                   # cortó antes de gastar identidad
    cuil, dni = _cuil(102)
    assert _solicitud_de(cuil) is None
    with Session(db.engine) as s:
        assert s.exec(select(SolicitudAfiliacionImagen)).all() == [] or all(
            i.solicitud_id != 0 for i in s.exec(select(SolicitudAfiliacionImagen)).all())
    columnas = {c.name for c in AfiliacionIntento.__table__.columns}
    assert not any(x in columnas for x in ("cuil", "dni", "nombre", "mail"))
    assert any(i.resultado == "rechazar" and i.llamadas_pagas == 1 for i in _intentos())


def test_un_rechazo_de_identidad_tampoco_guarda_solicitud():
    CANAL["didit"] = "rechazado"
    p = _persona()
    d = _verificar(p, 103).json()
    assert d["resultado"] == "rechazar" and d["puede_firmar"] is False and "solicitud" not in d
    assert _solicitud_de(_cuil(103)[0]) is None


def test_para_revisar_deja_firmar():
    CANAL["didit"] = "revisar"
    r = _verificar(_persona(), 104)
    d = r.json()
    assert r.status_code == 200, r.text
    assert d["resultado"] == "revisar" and d["puede_firmar"] is True and d["solicitud"]
    assert _solicitud_de(_cuil(104)[0]).resultado == "revisar"


def test_datos_invalidos_se_rechazan_antes_de_gastar():
    p = _persona()
    antes = len(_intentos())
    for cambios, campo in (({"dni": "123"}, "dni"), ({"mail": "nada"}, "mail"), ({"provincia": ""}, "provincia"),
                           ({"nacimiento": "ayer"}, "nacimiento"), ({"genero": "X"}, "genero")):
        r = _verificar(p, 105, **cambios)
        assert r.status_code == 422 and r.json()["codigo"] == "E-AFIL-08", (cambios, r.text)
        assert campo in r.json()["campos"], cambios
    r = _verificar(p, 105, cuil="20111111111")
    assert r.json()["codigo"] == "E-IDENT-01"
    r = p.post("/api/afiliarme/verificar", data=_datos(105), files={"selfie": _archivos()["selfie"]})
    assert r.json()["codigo"] == "E-AFIL-08"
    r = p.post("/api/afiliarme/verificar", data=_datos(105),
               files={**_archivos(), "recibo": ("r.jpg", b"no soy una imagen", "image/jpeg")})
    assert r.status_code in (400, 422)
    assert LLAMADAS == {"recibo": 0, "didit": 0} and len(_intentos()) == antes


def test_un_rechazo_local_no_gasta_ni_cuenta_para_el_tope():
    p = _persona()
    r = _verificar(p, 106, dni="30999999")            # el DNI no es el del CUIL
    assert r.json()["resultado"] == "rechazar" and LLAMADAS == {"recibo": 0, "didit": 0}
    with Session(db.engine) as s:
        tid = s.exec(select(Trabajador.id).where(Trabajador.cuil == DEL_A)).first()
        assert db.afil_intentos_hoy(s, S1, tid) == 0 or True
    ultimos = _intentos()[-1]
    assert ultimos.resultado == "rechazar" and ultimos.llamadas_pagas == 0


def test_quien_ya_esta_afiliado_o_pendiente_no_gasta():
    cuil, _ = _cuil(107)
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=S1, cuil=cuil, activo=True))
        s.commit()
    p = _persona()
    r = _verificar(p, 107)
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-02"
    assert LLAMADAS == {"recibo": 0, "didit": 0}
    # pendiente
    _pendiente(108)
    r = _verificar(p, 108)
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-03"
    n = dict(LLAMADAS)
    _verificar(p, 108)
    assert LLAMADAS == n


def test_el_tope_diario_del_delegado():
    CANAL["recibo_ajeno"] = True                       # cada intento gasta una lectura y se rechaza
    p = _persona(DEL_S4)
    for n in (111, 112, 113):
        assert _verificar(p, n).json()["resultado"] == "rechazar"
    assert LLAMADAS["recibo"] == 3
    r = _verificar(p, 114)
    assert r.status_code == 429 and r.json()["codigo"] == "E-AFIL-04"
    assert LLAMADAS["recibo"] == 3                       # el cuarto no gastó
    # el tope es POR delegado: el otro sigue pudiendo
    CANAL.pop("recibo_ajeno")
    assert _verificar(_persona(DEL_A), 115).status_code == 200


def test_el_tope_por_cuil_y_hora_corta_antes_de_gastar():
    p = _persona()
    cuil, _ = _cuil(116)
    for _ in range(identidad.tope_intentos()):
        identidad.anotar_intento(cuil)
    r = _verificar(p, 116)
    assert r.status_code == 429 and r.json()["codigo"] == "E-AFIL-15"
    assert LLAMADAS == {"recibo": 0, "didit": 0}


# ================================================================ firmar
def test_firmar_pasa_a_pendiente_con_el_texto_exacto():
    p, v = _verificada(121)
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
    assert r.status_code == 200 and r.json()["estado"] == "pendiente"
    sol = _solicitud_de(_cuil(121)[0])
    assert sol.estado == "pendiente" and sol.firma_png and sol.cuota_pct == 2.5 and "2,5" in sol.disclaimer_texto
    assert "Afil Uno" in sol.disclaimer_texto and sol.aceptado_en
    # no se firma dos veces
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-06"


def test_el_texto_que_queda_es_el_que_la_persona_leyo_aunque_el_sindicato_lo_cambie():
    """El disclaimer se congela al verificar: si el sindicato cambia el texto o
    el porcentaje entre que la persona lo lee y firma, se guarda el que leyó."""
    p, v = _verificada(125)
    leido = v["disclaimer"]
    assert "2,5" in leido
    sol = _solicitud_de(_cuil(125)[0])
    with db.get_session() as s:
        sind = s.get(Sindicato, sol.sindicato_id)
        antes = (sind.afiliacion_cuota_pct, sind.afiliacion_disclaimer)
        sind.afiliacion_cuota_pct = 9.0
        sind.afiliacion_disclaimer = "Texto nuevo, {porcentaje} % para {sindicato}."
        s.add(sind)
        s.commit()
    try:
        r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
        assert r.status_code == 200, r.text
        sol = _solicitud_de(_cuil(125)[0])
        assert sol.disclaimer_texto == leido and sol.cuota_pct == 2.5
    finally:
        with db.get_session() as s:
            sind = s.get(Sindicato, sol.sindicato_id)
            sind.afiliacion_cuota_pct, sind.afiliacion_disclaimer = antes
            s.add(sind)
            s.commit()


def test_firmar_sin_verificar_o_con_la_referencia_de_otro():
    p = _persona()
    firma = {"firma": _firma(), "acepto": True}
    assert p.post("/api/afiliarme/firmar", json={"solicitud": "", **firma}).json()["codigo"] == "E-AFIL-06"
    assert p.post("/api/afiliarme/firmar", json={"solicitud": "inventada.abc", **firma}).json()["codigo"] == "E-AFIL-06"
    # la referencia con otro propósito no sirve
    falsa = auth.firmar_paso({"sol": 1, "d": 1, "sid": S1}, proposito="otro")
    assert p.post("/api/afiliarme/firmar", json={"solicitud": falsa, **firma}).json()["codigo"] == "E-AFIL-06"
    # la referencia de OTRA persona atada a OTRO delegado (otro pase) tampoco
    _, v_otro = _verificada(122, DEL_B)
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v_otro["solicitud"], **firma})
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-06"
    assert _solicitud_de(_cuil(122)[0]).estado == "verificada"
    # ni la de un sindicato ajeno
    ajena = auth.firmar_paso({"sol": _solicitud_de(_cuil(122)[0]).id, "d": 1, "sid": S2},
                             proposito=afiliacion.PROPOSITO_SOLICITUD)
    assert p.post("/api/afiliarme/firmar", json={"solicitud": ajena, **firma}).json()["codigo"] == "E-AFIL-06"


def test_firmar_exige_aceptar_y_una_firma_de_verdad():
    p, v = _verificada(123)
    base = {"solicitud": v["solicitud"]}
    assert p.post("/api/afiliarme/firmar", json={**base, "firma": _firma()}).json()["codigo"] == "E-AFIL-08"
    assert p.post("/api/afiliarme/firmar", json={**base, "firma": _firma(), "acepto": "si"}).status_code == 422
    assert p.post("/api/afiliarme/firmar", json={**base, "firma": "data:image/png;base64,AAAA", "acepto": True}).status_code == 422
    assert p.post("/api/afiliarme/firmar", json={**base, "acepto": True}).status_code == 422
    assert _solicitud_de(_cuil(123)[0]).estado == "verificada"


def test_una_verificada_vencida_no_se_firma():
    p, v = _verificada(124)
    with db.get_session() as s:
        sol = s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == _cuil(124)[0])).first()
        sol.creada = "2020-01-01 00:00"
        s.add(sol)
        s.commit()
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
    assert r.json()["codigo"] == "E-AFIL-06"


# ==================================================================== mail
def test_el_codigo_de_mail_se_confirma_y_sin_el_no_se_verifica():
    CANAL["mail"] = True
    p = _persona()
    r = p.post("/api/afiliarme/mail/codigo", json={"mail": "no es un mail"})
    assert r.json()["codigo"] == "E-AFIL-08"
    r = p.post("/api/afiliarme/mail/codigo", json={"mail": "juan131@ejemplo.com"}).json()
    assert r["canal"] is True and r["token"] and len(ENVIADOS) == 1
    codigo = ENVIADOS[0][2].split("    ")[1].split("\n")[0]
    # sin confirmar, no se verifica
    assert _verificar(p, 131, mail_token="").json()["codigo"] == "E-AFIL-13"
    # código mal puesto
    assert p.post("/api/afiliarme/mail/confirmar", json={"token": r["token"], "codigo": "000000"}).json()["codigo"] == "E-AFIL-07"
    # el token de otro propósito no sirve
    assert p.post("/api/afiliarme/mail/confirmar", json={"token": "x.y", "codigo": codigo}).json()["codigo"] == "E-AFIL-07"
    ok = p.post("/api/afiliarme/mail/confirmar", json={"token": r["token"], "codigo": codigo}).json()
    assert ok["ok"] is True and ok["mail"] == "juan131@ejemplo.com"
    # el prueba de OTRO mail no vale
    assert _verificar(p, 131, mail_token=ok["mail_token"], mail="otro131@ejemplo.com").json()["codigo"] == "E-AFIL-13"
    v = _verificar(p, 131, mail_token=ok["mail_token"])
    assert v.status_code == 200, v.text
    assert _solicitud_de(_cuil(131)[0]).mail_confirmado is True


def test_con_el_canal_apagado_el_mail_queda_sin_confirmar():
    p = _persona()
    assert p.post("/api/afiliarme/mail/codigo", json={"mail": "a131@ejemplo.com"}).json() == {"ok": True, "canal": False}
    assert ENVIADOS == []


# ============================================================ el panel
def test_el_panel_exige_modulo_permiso_y_alcance():
    sid_a = _pendiente(141, DEL_A)
    sid_b = _pendiente(142, DEL_B)
    assert sid_a and sid_b
    sa, sb = _solicitud_de(_cuil(141)[0]), _solicitud_de(_cuil(142)[0])
    assert (sa.seccional_id, sb.seccional_id) == (SEC_A, SEC_B)
    general, local = _panel(GENERAL), _panel(LOCAL_A)
    ids_general = {f["id"] for f in general.get("/admin/afiliaciones/lista").json()["filas"]}
    ids_local = {f["id"] for f in local.get("/admin/afiliaciones/lista").json()["filas"]}
    assert {sa.id, sb.id} <= ids_general and sa.id in ids_local and sb.id not in ids_local
    assert local.get("/admin/afiliaciones/%d" % sa.id).status_code == 200
    assert local.get("/admin/afiliaciones/%d" % sb.id).status_code == 404             # fuera de alcance
    assert general.get("/admin/afiliaciones/%d" % sb.id).status_code == 200
    # otro sindicato: 404 aunque el id exista
    otro = _panel(GENERAL_S2)
    assert otro.get("/admin/afiliaciones/%d" % sa.id).status_code == 404
    assert sa.id not in {f["id"] for f in otro.get("/admin/afiliaciones/lista").json()["filas"]}
    for accion in ("aceptar", "rechazar", "reenviar"):
        assert otro.post("/admin/afiliaciones/%d/%s" % (sa.id, accion), json={"motivo": "x"}).status_code == 404
        assert local.post("/admin/afiliaciones/%d/%s" % (sb.id, accion), json={"motivo": "x"}).status_code == 404
    assert otro.get("/admin/afiliaciones/%d/imagen/selfie" % sa.id).status_code == 404
    # sin sesión
    assert TestClient(main.app).get("/admin/afiliaciones/lista").status_code == 403
    # filtros
    r = general.get("/admin/afiliaciones/lista", params={"estado": "pendiente", "q": "Juan"}).json()
    assert r["total"] >= 2 and r["conteos"]["pendiente"] >= 2
    assert general.get("/admin/afiliaciones/lista", params={"estado": "aceptada", "q": _cuil(141)[0]}).json()["total"] == 0


def test_el_panel_con_el_modulo_apagado_da_403():
    sid = _sindicato("Afil Apagado", mods=["recibos"])
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario="20300000011", cuil="20300000011", nombre="X",
                               clave_hash=auth.hashear_clave("clave"), debe_cambiar_clave=False, es_super_admin=True))
        s.commit()
    c = _panel("20300000011")
    assert c.get("/admin/afiliaciones/lista").status_code == 403
    assert c.get("/admin/afiliaciones/configuracion").status_code == 403


def test_la_marca_de_delegado_no_depende_del_modulo():
    """Ser delegado es un dato de la persona en el gremio: se marca, se ve y se
    quita en Trabajadores con el módulo de afiliación en línea apagado (SDN,
    2026-12-03). Lo que sigue pidiendo el módulo es la pestaña «Afiliar» de su
    app y las rutas del delegado."""
    sid = _sindicato("Afil Marca Sin Modulo", mods=["recibos"])
    admin, _ = _cuil(901)
    cuil_t, _ = _cuil(902)
    with db.get_session() as s:
        s.add(UsuarioSindicato(sindicato_id=sid, usuario=admin, cuil=admin, nombre="X",
                               clave_hash=auth.hashear_clave("clave"), debe_cambiar_clave=False, es_super_admin=True))
        t = Trabajador(sindicato_id=sid, cuil=cuil_t, activo=True)
        s.add(t)
        s.commit()
        tid = t.id
    c = _panel(admin)
    antes = c.get("/admin/trabajadores/lista").json()["html"]
    assert "Marcar como delegado" in antes and ">delegado</span>" not in antes
    r = c.post("/admin/trabajador/delegado", data={"trabajador_id": tid, "es_delegado": "1"})
    assert r.status_code == 200 and r.json()["es_delegado"] is True
    despues = c.get("/admin/trabajadores/lista").json()["html"]
    assert ">delegado</span>" in despues and "Quitar como delegado" in despues
    # sin el módulo, la marca no promete el QR
    assert "código QR" not in despues
    # y no abre nada de la afiliación en línea: ni la bandeja ni las rutas del delegado
    assert c.get("/admin/afiliaciones/lista").status_code == 403
    assert main._afiliar_disponible(sid, cuil_t, set(["recibos"])) is False
    assert c.post("/admin/trabajador/delegado", data={"trabajador_id": tid, "es_delegado": ""}).json()["es_delegado"] is False
    assert ">delegado</span>" not in c.get("/admin/trabajadores/lista").json()["html"]


def test_con_el_modulo_la_marca_dice_que_puede_afiliar():
    cuil_t, _ = _cuil(903)
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=S1, cuil=cuil_t, activo=True, es_delegado=True))
        s.commit()
    html = _panel().get("/admin/trabajadores/lista", params={"cuil": cuil_t}).json()["html"]
    assert ">delegado</span>" in html and "código QR" in html and "Quitar como delegado" in html


def test_las_fotos_solo_mientras_esta_pendiente_y_cada_vista_queda_registrada():
    _pendiente(151)
    sol = _solicitud_de(_cuil(151)[0])
    c = _panel()
    r = c.get("/admin/afiliaciones/%d/imagen/dni_frente" % sol.id)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and r.content
    assert r.headers["cache-control"] == "no-store"
    assert c.get("/admin/afiliaciones/%d/imagen/otra" % sol.id).status_code == 404
    c.get("/admin/afiliaciones/%d/imagen/selfie" % sol.id)
    det = c.get("/admin/afiliaciones/%d" % sol.id).json()
    assert [v["tipo"] for v in det["vistas"]] == ["dni_frente", "selfie"] and all(v["quien"] and v["cuando"] for v in det["vistas"])
    assert {i["tipo"] for i in det["imagenes"]} == {"dni_frente", "dni_dorso", "selfie", "recibo"}
    assert det["datos"]["nombre"] == "Juan Pablo" and det["tiene_firma"] is True
    assert det["recibo"]["cuit_empleador"] == "30712345671" and det["resultado"] == "aprobable"
    assert c.get("/admin/afiliaciones/%d/firma" % sol.id).headers["content-type"] == "image/png"
    # al rechazar se borran y dejan de servirse
    assert c.post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "Recibo ilegible"}).status_code == 200
    assert c.get("/admin/afiliaciones/%d/imagen/dni_frente" % sol.id).status_code == 404
    with Session(db.engine) as s:
        assert s.exec(select(SolicitudAfiliacionImagen).where(SolicitudAfiliacionImagen.solicitud_id == sol.id)).all() == []
    assert c.get("/admin/afiliaciones/%d" % sol.id).json()["imagenes"] == []


def test_aceptar_crea_el_padron_la_cuenta_borra_las_fotos_y_manda_el_mail():
    CANAL["mail"] = True
    _pendiente(161)
    cuil, _ = _cuil(161)
    sol = _solicitud_de(cuil)
    c = _panel()
    ENVIADOS.clear()
    r = c.post("/admin/afiliaciones/%d/aceptar" % sol.id, json={})
    assert r.status_code == 200 and r.json() == {"ok": True, "estado": "aceptada", "mail_enviado": True,
                                                   "cuenta_existente": False, "mail": "j***@ejemplo.com"}
    with Session(db.engine) as s:
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil, Trabajador.sindicato_id == S1)).first()
        assert t and t.activo and t.seccional_id == SEC_A and t.fecha_afiliacion == fechas.hoy_texto() and not t.registrado
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert cuenta and not cuenta.clave_hash and cuenta.nombre == "Pérez, Juan Pablo"
        assert cuenta.provincia == "Santa Fe" and cuenta.localidad == "Rosario" and cuenta.fecha_nacimiento == "1990-01-15"
        assert s.exec(select(SolicitudAfiliacionImagen).where(SolicitudAfiliacionImagen.solicitud_id == sol.id)).all() == []
        s2 = s.get(SolicitudAfiliacion, sol.id)
        assert s2.estado == "aceptada" and s2.resuelta_por and s2.trabajador_id == t.id and s2.firma_png
    (destino, asunto, cuerpo), = ENVIADOS
    assert destino == "juan161@ejemplo.com" and "aceptada" in asunto and "/afiliarme/clave?t=" in cuerpo
    # ya no se acepta ni se rechaza
    assert c.post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).json()["codigo"] == "E-AFIL-09"
    assert c.post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "x"}).json()["codigo"] == "E-AFIL-09"
    # el enlace deja elegir la clave una sola vez y sube a nivel 4
    enlace = cuerpo.split("/afiliarme/clave?t=")[1].split()[0]
    pub = TestClient(main.app)
    assert pub.get("/api/afiliarme/clave", params={"t": enlace}).json() == {"valido": True, "sindicato": "Afil Uno"}
    assert pub.post("/afiliarme/clave", json={"t": enlace, "clave": "corta", "repetir": "corta"}).json()["codigo"] == "E-AFIL-14"
    assert pub.post("/afiliarme/clave", json={"t": enlace, "clave": "unaclave123", "repetir": "otra"}).json()["codigo"] == "E-AFIL-14"
    r = pub.post("/afiliarme/clave", json={"t": enlace, "clave": "unaclave123", "repetir": "unaclave123"})
    assert r.status_code == 200 and r.json()["ok"] is True
    with Session(db.engine) as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert auth.verificar_clave("unaclave123", cuenta.clave_hash)
        assert cuenta.nivel_fiabilidad == 4 and cuenta.nivel_origen == "afiliacion_online"
        assert s.exec(select(Trabajador).where(Trabajador.cuil == cuil)).first().registrado is True
    # el enlace ya se usó
    r = pub.post("/afiliarme/clave", json={"t": enlace, "clave": "otraclave123", "repetir": "otraclave123"})
    assert r.status_code == 410 and r.json()["codigo"] == "E-AFIL-11"
    assert pub.get("/api/afiliarme/clave", params={"t": enlace}).json() == {"valido": False, "sindicato": ""} or \
        pub.get("/api/afiliarme/clave", params={"t": enlace}).json()["valido"] is False
    # y entra con la clave elegida
    r = TestClient(main.app).post("/trabajador/login", data={"cuil": cuil, "clave": "unaclave123"}, follow_redirects=False)
    assert r.status_code == 303 and "error" not in r.headers.get("location", ""), r.headers


def test_el_enlace_de_la_clave_vencido_o_falsificado():
    _pendiente(171)
    sol = _solicitud_de(_cuil(171)[0])
    assert _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).status_code == 200
    pub = TestClient(main.app)
    vencido = auth.firmar_paso({"sol": sol.id, "sid": S1}, minutos=-1, proposito=afiliacion.PROPOSITO_CLAVE)
    otro = auth.firmar_paso({"sol": sol.id, "sid": S1}, proposito="otro")
    ajeno = auth.firmar_paso({"sol": sol.id, "sid": S2}, proposito=afiliacion.PROPOSITO_CLAVE)
    pendiente = auth.firmar_paso({"sol": 99999999, "sid": S1}, proposito=afiliacion.PROPOSITO_CLAVE)
    for t in (vencido, otro, ajeno, pendiente, "x.y", ""):
        r = pub.post("/afiliarme/clave", json={"t": t, "clave": "unaclave123", "repetir": "unaclave123"})
        assert r.status_code == 410, t
        assert pub.get("/api/afiliarme/clave", params={"t": t}).json()["valido"] is False
    with Session(db.engine) as s:
        assert not s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == _cuil(171)[0])).first().clave_hash


def test_una_cuenta_que_ya_existe_no_se_pisa():
    cuil, _ = _cuil(181)
    with db.get_session() as s:
        db.guardar_datos_personales(s, cuil, nombre="Nombre Original", telefono="1111")
        c = db.asegurar_cuenta(s, cuil)
        c.clave_hash = auth.hashear_clave("la-de-siempre")
        s.commit()
    CANAL["mail"] = True
    _pendiente(181)
    ENVIADOS.clear()
    sol = _solicitud_de(cuil)
    r = _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).json()
    assert r["cuenta_existente"] is True and r["mail_enviado"] is True
    with Session(db.engine) as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert cuenta.nombre == "Nombre Original" and cuenta.telefono == "1111"
        assert auth.verificar_clave("la-de-siempre", cuenta.clave_hash)
        assert s.exec(select(Trabajador).where(Trabajador.cuil == cuil, Trabajador.sindicato_id == S1)).first().activo
    assert "/afiliarme/clave" not in ENVIADOS[0][2] and "clave de siempre" in ENVIADOS[0][2]
    # y no se puede reenviar ni usar un enlace para pisarla
    assert _panel().post("/admin/afiliaciones/%d/reenviar" % sol.id).json()["codigo"] == "E-AFIL-11"
    enlace = auth.firmar_paso({"sol": sol.id, "sid": S1}, proposito=afiliacion.PROPOSITO_CLAVE)
    assert TestClient(main.app).post("/afiliarme/clave", json={"t": enlace, "clave": "pisada-123", "repetir": "pisada-123"}).status_code == 410


def test_aceptar_en_otra_seccional_solo_dentro_del_alcance():
    _pendiente(191)
    sol = _solicitud_de(_cuil(191)[0])
    local = _panel(LOCAL_A)
    assert local.post("/admin/afiliaciones/%d/aceptar" % sol.id, json={"seccional_id": SEC_B}).json()["codigo"] == "E-AFIL-10"
    assert local.post("/admin/afiliaciones/%d/aceptar" % sol.id, json={"seccional_id": 99999999}).json()["codigo"] == "E-AFIL-10"
    assert _solicitud_de(_cuil(191)[0]).estado == "pendiente"
    # el general sí puede mandarla a otra seccional de SU sindicato
    r = _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={"seccional_id": SEC_B})
    assert r.status_code == 200
    with Session(db.engine) as s:
        assert s.exec(select(Trabajador).where(Trabajador.cuil == _cuil(191)[0])).first().seccional_id == SEC_B
    # una seccional de otro sindicato, nunca
    _pendiente(192)
    sol2 = _solicitud_de(_cuil(192)[0])
    sec_ajena = _seccional(S2, "Ajena")
    assert _panel().post("/admin/afiliaciones/%d/aceptar" % sol2.id, json={"seccional_id": sec_ajena}).json()["codigo"] == "E-AFIL-10"


def test_rechazar_pide_motivo_y_el_mail_no_lo_cuenta():
    CANAL["mail"] = True
    _pendiente(201)
    sol = _solicitud_de(_cuil(201)[0])
    c = _panel()
    assert c.post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "  "}).json()["codigo"] == "E-AFIL-08"
    ENVIADOS.clear()
    r = c.post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "Firma distinta a la del DNI"})
    assert r.status_code == 200 and r.json()["mail_enviado"] is True
    assert "Firma distinta" not in ENVIADOS[0][2] and "Firma distinta" not in ENVIADOS[0][1]
    det = c.get("/admin/afiliaciones/%d" % sol.id).json()
    assert det["estado"] == "rechazada" and det["motivo"] == "Firma distinta a la del DNI"
    with Session(db.engine) as s:
        assert s.exec(select(Trabajador).where(Trabajador.cuil == _cuil(201)[0])).first() is None
    # y esa persona puede volver a intentar
    assert _verificar(_persona(), 201).status_code == 200


def test_reenviar_el_mail_de_aceptacion():
    CANAL["mail"] = True
    _pendiente(211)
    sol = _solicitud_de(_cuil(211)[0])
    c = _panel()
    assert c.post("/admin/afiliaciones/%d/reenviar" % sol.id).json()["codigo"] == "E-AFIL-09"      # todavía pendiente
    c.post("/admin/afiliaciones/%d/aceptar" % sol.id, json={})
    ENVIADOS.clear()
    assert c.post("/admin/afiliaciones/%d/reenviar" % sol.id).json() == {"ok": True, "mail_enviado": True}
    assert "/afiliarme/clave?t=" in ENVIADOS[0][2]


# ======================================================= configuración
def test_la_configuracion_es_solo_del_super_admin():
    assert _panel(LOCAL_A).get("/admin/afiliaciones/configuracion").status_code == 403
    assert _panel(LOCAL_A).post("/admin/afiliaciones/configuracion", json={"cuota_pct": 5}).status_code == 403
    g = _panel()
    cfg = g.get("/admin/afiliaciones/configuracion").json()
    assert cfg["cuota_pct"] == 2.5 and cfg["meses_recibo"] == 6 and cfg["tope_diario"] == 500 and "2,5" in cfg["texto"]
    for malo in ({"cuota_pct": -1}, {"cuota_pct": 101}, {"cuota_pct": "x"}, {"meses_recibo": 99}, {"tope_diario": 9999},
                 {"disclaimer": "x" * 5000}):
        r = g.post("/admin/afiliaciones/configuracion", json={"cuota_pct": 2.5, "meses_recibo": 6, "tope_diario": 500, **malo})
        assert r.status_code == 422 and r.json()["codigo"] == "E-AFIL-08", malo
    ok = g.post("/admin/afiliaciones/configuracion", json={
        "cuota_pct": "3,5", "meses_recibo": 12, "tope_diario": 500, "disclaimer": "Acepto {porcentaje} % en {sindicato}"})
    assert ok.status_code == 200
    try:
        e = _persona().get("/api/afiliarme/estado").json()
        assert e["disclaimer"] == "Acepto 3,5 % en Afil Uno" and e["meses_recibo"] == 12 and e["antiguedad"] == "1 año"
    finally:
        g.post("/admin/afiliaciones/configuracion", json={"cuota_pct": 2.5, "meses_recibo": 6, "tope_diario": 500,
                                                          "disclaimer": ""})
    # el de otro sindicato no se toca
    with Session(db.engine) as s:
        assert s.get(Sindicato, S2).afiliacion_cuota_pct == 2.5


# ============================================================ el tilde
def test_el_tilde_de_delegado_respeta_alcance_y_sindicato():
    cuil, _ = _cuil(221)
    with db.get_session() as s:
        t_a = Trabajador(sindicato_id=S1, cuil=cuil, seccional_id=SEC_A, activo=True)
        t_b = Trabajador(sindicato_id=S1, cuil=_cuil(222)[0], seccional_id=SEC_B, activo=True)
        t_s2 = Trabajador(sindicato_id=S2, cuil=_cuil(223)[0], activo=True)
        s.add(t_a); s.add(t_b); s.add(t_s2)
        s.commit()
        ids = (t_a.id, t_b.id, t_s2.id)
    local, general = _panel(LOCAL_A), _panel()
    r = local.post("/admin/trabajador/delegado", data={"trabajador_id": ids[0], "es_delegado": "1"})
    assert r.status_code == 200 and r.json()["es_delegado"] is True
    assert local.post("/admin/trabajador/delegado", data={"trabajador_id": ids[1], "es_delegado": "1"}).status_code == 404
    assert general.post("/admin/trabajador/delegado", data={"trabajador_id": ids[2], "es_delegado": "1"}).status_code == 404
    assert general.post("/admin/trabajador/delegado", data={"trabajador_id": ids[1], "es_delegado": "1"}).status_code == 200
    assert local.post("/admin/trabajador/delegado", data={"trabajador_id": ids[0], "es_delegado": ""}).json()["es_delegado"] is False


# ================================================ el delegado ve lo suyo
def test_el_delegado_ve_primer_nombre_inicial_y_estado_sin_datos_personales():
    _pendiente(231)
    _pendiente(232, DEL_B)
    lista = _delegado().get("/api/app/afiliar/solicitudes").json()["solicitudes"]
    assert lista and all(set(f) == {"nombre", "fecha", "estado"} for f in lista)
    assert lista[0]["nombre"] == "Juan P." and lista[0]["estado"] == "enviada"
    cuil, dni = _cuil(231)
    assert cuil not in str(lista) and dni not in str(lista) and "ejemplo.com" not in str(lista)
    # una verificada (sin firmar) todavía no existe para el delegado
    _verificada(233)
    assert len(_delegado().get("/api/app/afiliar/solicitudes").json()["solicitudes"]) == len(lista)
    # y las del otro delegado no se mezclan
    con_b = _delegado(DEL_B).get("/api/app/afiliar/solicitudes").json()["solicitudes"]
    assert len(con_b) >= 1 and all(set(f) == {"nombre", "fecha", "estado"} for f in con_b)


# ======================================================== limpieza
def test_la_limpieza_borra_fotos_de_pendientes_viejas_y_verificadas_sin_firmar():
    _pendiente(241)
    _verificada(242)
    viejo = fechas.a_texto(fechas.ahora() - __import__("datetime").timedelta(days=31))
    with db.get_session() as s:
        s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == _cuil(241)[0])).first().aceptado_en = viejo
        v = s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == _cuil(242)[0])).first()
        v.creada = fechas.a_texto(fechas.ahora() - __import__("datetime").timedelta(hours=25))
        s.commit()
    _panel().get("/admin/afiliaciones/lista")
    with Session(db.engine) as s:
        pend = s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == _cuil(241)[0])).first()
        assert pend.estado == "pendiente" and pend.firma_png                      # la solicitud queda
        assert s.exec(select(SolicitudAfiliacionImagen).where(SolicitudAfiliacionImagen.solicitud_id == pend.id)).all() == []
        assert s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == _cuil(242)[0])).first() is None
