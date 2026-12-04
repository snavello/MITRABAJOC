"""QA independiente de la Afiliación en línea por delegado (servidor).

Reusa los ayudantes y las simulaciones (Didit, IA, mail) de
test_afiliacion_online_rutas.py y afirma el comportamiento esperado según
PLAN_AFILIACION_ONLINE.md y docs/afiliacion/API.md.

Correr con: python -m pytest test_afiliacion_online_qa.py -q
"""
import base64
import io
import threading

import pytest
from sqlmodel import Session, select

import afiliacion  # noqa: F401
import auth
import db
import fechas
import main
import test_afiliacion_online_rutas as T
from db import (Area, AfiliacionIntento, CuentaTrabajador, Sindicato, SolicitudAfiliacion,
                SolicitudAfiliacionImagen, Trabajador, UsuarioSindicato)

_simulado = T._simulado          # fixture autouse: Didit, IA y mail simulados
CANAL, LLAMADAS, ENVIADOS = T.CANAL, T.LLAMADAS, T.ENVIADOS
_persona, _verificar, _verificada, _pendiente = T._persona, T._verificar, T._verificada, T._pendiente
_panel, _cuil, _firma, _archivos, _datos = T._panel, T._cuil, T._firma, T._archivos, T._datos
_solicitud_de, _sindicato = T._solicitud_de, T._sindicato
S1, S2, SEC_A, SEC_B, DEL_A, DEL_B = T.S1, T.S2, T.SEC_A, T.SEC_B, T.DEL_A, T.DEL_B


def _delegado_nuevo(sid, n):
    """Un delegado propio (para no compartir tope ni estado con otros tests)."""
    cuil = _cuil(n)[0]
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=sid, cuil=cuil, es_delegado=True, registrado=True, activo=True))
        c = db.asegurar_cuenta(s, cuil)
        c.clave_hash = auth.hashear_clave("x")
        s.commit()
    return cuil


def _png_firma_enorme():
    from PIL import Image
    img = Image.new("1", (60000, 60000), 0)
    b = io.BytesIO()
    img.save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


# ------------------------------------------------------------ entradas hostiles
def test_un_archivo_que_no_es_pdf_declarado_como_pdf_se_rechaza_antes_de_gastar():
    p = _persona()
    archivos = _archivos()
    archivos["frente"] = ("f.pdf", b"<html><script>alert(1)</script></html>", "application/pdf")
    r = p.post("/api/afiliarme/verificar", data=_datos(301), files=archivos)
    assert r.status_code in (400, 422), r.text
    assert LLAMADAS == {"recibo": 0, "didit": 0}
    assert _solicitud_de(_cuil(301)[0]) is None


@pytest.mark.parametrize("campo", ["nombre", "apellido", "provincia", "localidad", "telefono"])
def test_un_caracter_nulo_en_un_dato_no_da_500(campo):
    p = _persona()
    valor = "Juan\x00Perez" if campo != "telefono" else "3415\x005551234"
    r = _verificar(p, 302, **{campo: valor})
    assert r.status_code < 500, (campo, r.status_code, r.text[:200])


def test_un_dato_de_un_megabyte_no_se_guarda_ni_da_500():
    p = _persona()
    r = _verificar(p, 303, provincia="Santa Fe" + "x" * 1_000_000)
    assert r.status_code in (400, 413, 422), r.status_code
    sol = _solicitud_de(_cuil(303)[0])
    assert sol is None or len(sol.provincia) <= 200


def test_una_imagen_bomba_de_pixeles_se_rechaza_sin_gastar():
    from PIL import Image
    img = Image.new("1", (11000, 11000), 0)
    b = io.BytesIO()
    img.save(b, "PNG")
    p = _persona()
    archivos = _archivos()
    archivos["selfie"] = ("s.png", b.getvalue(), "image/png")
    r = p.post("/api/afiliarme/verificar", data=_datos(304), files=archivos)
    assert r.status_code in (400, 422), r.status_code
    assert LLAMADAS == {"recibo": 0, "didit": 0}


def test_una_firma_con_cabecera_gigante_se_rechaza_sin_500():
    p, v = _verificada(305)
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _png_firma_enorme(), "acepto": True})
    assert r.status_code == 422, r.status_code
    assert _solicitud_de(_cuil(305)[0]).estado == "verificada"


@pytest.mark.parametrize("cuerpo", ['{"mal json', "[]", '"texto"', "null"])
def test_json_mal_formado_en_las_rutas_de_la_persona_no_da_500(cuerpo):
    p = _persona()
    for ruta in ("/api/afiliarme/firmar", "/api/afiliarme/mail/codigo", "/api/afiliarme/mail/confirmar"):
        r = p.post(ruta, content=cuerpo, headers={"content-type": "application/json"})
        assert r.status_code < 500, (ruta, cuerpo, r.status_code)


def test_ids_enormes_o_negativos_en_el_panel_no_dan_500():
    c = _panel()
    for ruta in ("/admin/afiliaciones/99999999999999999999", "/admin/afiliaciones/-5",
                 "/admin/afiliaciones/99999999999999999999/firma",
                 "/admin/afiliaciones/99999999999999999999/imagen/selfie"):
        assert c.get(ruta).status_code in (404, 422), ruta
    for accion in ("aceptar", "rechazar", "reenviar"):
        r = c.post("/admin/afiliaciones/99999999999999999999/%s" % accion, json={"motivo": "x"})
        assert r.status_code in (404, 422), accion
    r = c.post("/admin/trabajador/delegado", data={"trabajador_id": "99999999999999999999", "es_delegado": "1"})
    assert r.status_code == 404, r.status_code


def test_la_busqueda_de_la_bandeja_acepta_caracteres_raros():
    c = _panel()
    for q in ("\x00", "%", "_", "\\", "ñ" * 500, "' OR 1=1 --"):
        assert c.get("/admin/afiliaciones/lista", params={"q": q}).status_code == 200, repr(q[:10])
    r = c.get("/admin/afiliaciones/lista", params={"pagina": 10 ** 30})
    assert r.status_code in (200, 422)


@pytest.mark.parametrize("n,valor", list(enumerate(["abc", 10 ** 30, -1, [], {"a": 1}, True, 1.5], start=312)))
def test_aceptar_con_una_seccional_rara_no_da_500(n, valor):
    _pendiente(n)
    sol = _solicitud_de(_cuil(n)[0])
    r = _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={"seccional_id": valor})
    assert r.status_code < 500, (valor, r.status_code, r.text[:200])


def test_rechazar_con_un_motivo_con_caracter_nulo_no_da_500():
    _pendiente(311)
    sol = _solicitud_de(_cuil(311)[0])
    r = _panel().post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "mal\x00motivo"})
    assert r.status_code < 500, r.status_code


# ------------------------------------------------------------ texto aceptado
def test_lo_firmado_es_el_texto_que_la_persona_leyo_aunque_el_sindicato_lo_cambie_en_el_medio():
    sid = _sindicato("Afil Texto QA", pct=2.5)
    deleg = _delegado_nuevo(sid, 320)
    p = _persona(deleg)
    r = _verificar(p, 321)
    assert r.status_code == 200, r.text
    v = r.json()
    leido = v["disclaimer"]
    assert "2,5" in leido
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        sind.afiliacion_cuota_pct = 4.0
        s.add(sind)
        s.commit()
    f = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
    sol = _solicitud_de(_cuil(321)[0])
    if f.status_code == 200:
        assert sol.disclaimer_texto == leido and sol.cuota_pct == 2.5, (sol.cuota_pct, sol.disclaimer_texto[:80])
    else:
        assert sol.estado == "verificada"          # rechazar la firma también es correcto


def test_con_la_cuota_en_cero_no_hay_qr_ni_se_firma():
    sid = _sindicato("Afil Cero QA", pct=2.5)
    deleg = _delegado_nuevo(sid, 322)
    p = _persona(deleg)
    v = _verificar(p, 323).json()
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        sind.afiliacion_cuota_pct = 0
        s.add(sind)
        s.commit()
    r = p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True})
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-12"
    assert _solicitud_de(_cuil(323)[0]).estado == "verificada"
    c = T._delegado(deleg)
    assert c.get("/api/app/afiliar/estado").json()["habilitado"] is False
    assert c.get("/api/app/afiliar/qr").status_code == 409


# ------------------------------------------------------------ módulo apagado a mitad
def test_si_el_sindicato_apaga_el_modulo_a_mitad_el_pase_y_la_firma_dejan_de_servir():
    sid = _sindicato("Afil Apaga QA")
    deleg = _delegado_nuevo(sid, 330)
    p = _persona(deleg)
    v = _verificar(p, 331).json()
    with db.get_session() as s:
        sind = s.get(Sindicato, sid)
        sind.modulos_habilitados = ["recibos"]
        s.add(sind)
        s.commit()
    assert p.get("/api/afiliarme/estado").status_code == 403
    assert p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(), "acepto": True}).status_code == 403
    assert _verificar(p, 332).status_code == 403
    assert p.post("/api/afiliarme/mail/codigo", json={"mail": "a@ejemplo.com"}).status_code == 403


# ------------------------------------------------------------ frenos y gasto
def test_una_lectura_de_recibo_que_falla_tambien_cuenta_para_el_tope_diario(monkeypatch):
    """La lectura con la IA se paga aunque la respuesta venga rota: no puede
    ser una canilla abierta dentro de los 60 minutos del pase."""
    sid = _sindicato("Afil Tope QA", tope=3)
    deleg = _delegado_nuevo(sid, 340)
    p = _persona(deleg)

    async def rota(contenido, mime, declarado, sindicato_id=None):
        LLAMADAS["recibo"] += 1
        raise ValueError("respuesta mal formada")

    monkeypatch.setattr(main, "_leer_recibo_afiliacion", rota)
    codigos = [_verificar(p, 341 + i).status_code for i in range(6)]
    assert 429 in codigos, codigos
    assert LLAMADAS["recibo"] <= 3, LLAMADAS


def test_el_tope_diario_aguanta_pedidos_simultaneos(monkeypatch):
    sid = _sindicato("Afil Carrera QA", tope=3)
    deleg = _delegado_nuevo(sid, 360)

    async def lenta(contenido, mime, declarado, sindicato_id=None):
        import asyncio
        LLAMADAS["recibo"] += 1
        await asyncio.sleep(0.4)
        return ({"periodo": fechas.hoy().strftime("%Y-%m"), "confianza": "alta",
                 "empleado": {"cuil": "20111111120", "apellido_nombre": "OTRO"},
                 "empleador": {"nombre": "B", "cuit": "30-71234567-1"}}, 5)

    monkeypatch.setattr(main, "_leer_recibo_afiliacion", lenta)
    resultados = []

    def correr(n):
        p = _persona(deleg)
        resultados.append(_verificar(p, n).status_code)

    hilos = [threading.Thread(target=correr, args=(370 + i,)) for i in range(8)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert LLAMADAS["recibo"] <= 3, (LLAMADAS, resultados)


def test_el_codigo_de_mail_no_se_adivina_aunque_se_cambie_de_ip():
    CANAL["mail"] = True
    p = _persona()
    r = p.post("/api/afiliarme/mail/codigo", json={"mail": "fuerza@ejemplo.com"}).json()
    real = ENVIADOS[-1][2].split("    ")[1].split("\n")[0]
    adivinar = [c for c in ("%06d" % i for i in range(0, 40)) if c != real][:12]
    for i, g in enumerate(adivinar):
        p.post("/api/afiliarme/mail/confirmar", json={"token": r["token"], "codigo": g},
               headers={"X-Forwarded-For": "10.9.%d.1" % i})
    ok = p.post("/api/afiliarme/mail/confirmar", json={"token": r["token"], "codigo": real},
                headers={"X-Forwarded-For": "10.9.99.1"})
    assert ok.status_code != 200 or ok.json().get("ok") is not True     # agotó sus 5 intentos


def test_con_el_canal_prendido_no_se_confirma_el_mail_con_un_token_de_otro_delegado():
    CANAL["mail"] = True
    pa, pb = _persona(DEL_A), _persona(DEL_B)
    r = pa.post("/api/afiliarme/mail/codigo", json={"mail": "cruz@ejemplo.com"}).json()
    codigo = ENVIADOS[-1][2].split("    ")[1].split("\n")[0]
    cruzado = pb.post("/api/afiliarme/mail/confirmar", json={"token": r["token"], "codigo": codigo})
    assert cruzado.json().get("ok") is not True


# ------------------------------------------------------------ cuentas
def test_aceptar_a_quien_tiene_cuenta_sin_clave_escribe_sus_datos_y_con_clave_no_los_toca():
    """La regla vigente (`db.padron_responde_por`): una cuenta que todavía NO
    tiene clave la puede escribir cualquier padrón que tenga a la persona, y acá
    además los datos los declaró la propia persona con su identidad verificada
    (A15). Una cuenta CON clave no se toca: ni nombre, ni mails, ni nivel, ni clave."""
    # (a) cuenta sin clave, con ficha de otro sindicato: quedan los datos y el mail confirmado de la solicitud
    cuil, _ = _cuil(400)
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=S2, cuil=cuil, activo=True))
        db.guardar_datos_personales(s, cuil, nombre="Nombre Del Padron", telefono="111111",
                                    mail_padron="padron@otro.com")
        s.commit()
    CANAL["mail"] = True
    _pendiente(400)
    sol = _solicitud_de(cuil)
    mail_solicitud, nombre_solicitud = sol.mail, ("%s, %s" % (sol.apellido, sol.nombre)).strip()
    assert _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).status_code == 200
    with Session(db.engine) as s:
        c = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert c.nombre == nombre_solicitud
        assert c.mail_padron == mail_solicitud and not c.clave_hash
    # (b) cuenta con clave: no cambia nada de la ficha
    cuil2, _ = _cuil(401)
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=S2, cuil=cuil2, activo=True))
        db.guardar_datos_personales(s, cuil2, nombre="Nombre Con Clave", telefono="222222",
                                    mail_padron="conclave@otro.com")
        c = db.asegurar_cuenta(s, cuil2)
        c.clave_hash = auth.hashear_clave("la-de-siempre")
        nivel, clave, mail_declarado = c.nivel_fiabilidad, c.clave_hash, c.mail_declarado
        s.commit()
    _pendiente(401)
    sol2 = _solicitud_de(cuil2)
    assert _panel().post("/admin/afiliaciones/%d/aceptar" % sol2.id, json={}).status_code == 200
    with Session(db.engine) as s:
        c = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil2)).first()
        assert c.nombre == "Nombre Con Clave" and c.telefono == "222222"
        assert c.mail_padron == "conclave@otro.com" and c.mail_declarado == mail_declarado
        assert c.nivel_fiabilidad == nivel and c.clave_hash == clave


def test_quien_ya_tenia_cuenta_queda_habilitado_en_el_sindicato_nuevo():
    """Para ser delegado alcanza con tener cuenta con clave en la app; no
    depende de `Trabajador.registrado` (que significa «ya estaba en este padrón
    cuando creó su cuenta», de lo que depende `padron_responde_por`, y no se
    toca al aceptar). Una persona con cuenta, aceptada en un segundo sindicato y
    marcada delegado ahí, puede generar el QR."""
    cuil, _ = _cuil(410)
    with db.get_session() as s:
        db.guardar_datos_personales(s, cuil, nombre="Con Cuenta")
        c = db.asegurar_cuenta(s, cuil)
        c.clave_hash = auth.hashear_clave("la-de-siempre")
        s.commit()
    _pendiente(410)
    sol = _solicitud_de(cuil)
    assert _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).json()["cuenta_existente"] is True
    with Session(db.engine) as s:
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil, Trabajador.sindicato_id == S1)).first()
        assert t.registrado is False                 # aceptar no lo toca
        t.es_delegado = True
        s.add(t)
        s.commit()
        assert db.afil_delegado_habilitado(s, t.id) is not None
    estado = T._delegado(cuil).get("/api/app/afiliar/estado")
    assert estado.status_code == 200 and estado.json()["habilitado"] is True and estado.json().get("qr")


def test_las_fotos_viejas_se_borran_al_arrancar_y_al_pedir_el_estado_sin_abrir_la_bandeja():
    """A5: a los 30 días de firmada, las fotos de una solicitud pendiente se
    borran aunque nadie abra la bandeja (arranque de la app y estado del delegado)."""
    from datetime import timedelta

    def vieja(n):
        _pendiente(n)
        sol = _solicitud_de(_cuil(n)[0])
        with db.get_session() as s:
            x = s.get(SolicitudAfiliacion, sol.id)
            x.aceptado_en = fechas.a_texto(fechas.ahora() - timedelta(days=31))
            s.add(x)
            s.commit()
        return sol.id

    def imagenes(sol_id):
        with Session(db.engine) as s:
            return len(s.exec(select(SolicitudAfiliacionImagen).where(
                SolicitudAfiliacionImagen.solicitud_id == sol_id)).all())

    a = vieja(480)
    assert imagenes(a) > 0
    main._startup_afiliacion()
    assert imagenes(a) == 0
    b = vieja(481)
    assert imagenes(b) > 0
    assert T._delegado().get("/api/app/afiliar/estado").status_code == 200
    assert imagenes(b) == 0


def test_dos_aceptaciones_a_la_vez_dejan_una_sola_ganadora():
    _pendiente(420)
    sol = _solicitud_de(_cuil(420)[0])
    codigos = []

    def aceptar():
        codigos.append(_panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).status_code)

    hilos = [threading.Thread(target=aceptar) for _ in range(4)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert sorted(codigos).count(200) == 1, codigos
    assert all(c in (200, 409) for c in codigos), codigos
    with Session(db.engine) as s:
        assert len(s.exec(select(Trabajador).where(Trabajador.cuil == _cuil(420)[0],
                                                   Trabajador.sindicato_id == S1)).all()) == 1


def test_aceptar_y_rechazar_a_la_vez_dejan_un_solo_resultado():
    _pendiente(421)
    sol = _solicitud_de(_cuil(421)[0])
    salida = {}

    def a():
        salida["a"] = _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).status_code

    def r():
        salida["r"] = _panel().post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "x"}).status_code

    hs = [threading.Thread(target=a), threading.Thread(target=r)]
    [h.start() for h in hs]
    [h.join() for h in hs]
    assert sorted(salida.values()) == [200, 409], salida
    with Session(db.engine) as s:
        est = s.get(SolicitudAfiliacion, sol.id).estado
        existe = s.exec(select(Trabajador).where(Trabajador.cuil == _cuil(421)[0])).first()
        assert (est == "aceptada") == bool(existe)


def test_dos_firmas_a_la_vez_dejan_una_sola():
    p, v = _verificada(422)
    codigos = []

    def firmar():
        codigos.append(p.post("/api/afiliarme/firmar", json={"solicitud": v["solicitud"], "firma": _firma(),
                                                              "acepto": True}).status_code)

    hs = [threading.Thread(target=firmar) for _ in range(4)]
    [h.start() for h in hs]
    [h.join() for h in hs]
    assert sorted(codigos).count(200) == 1, codigos


def test_dos_verificaciones_seguidas_del_mismo_cuil_dejan_una_sola_verificada():
    p = _persona()
    _verificar(p, 430)
    _verificar(p, 430)
    with Session(db.engine) as s:
        n = len(s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == _cuil(430)[0])).all())
    assert n == 1


# ------------------------------------------------------------ aislamiento y permisos
def test_un_usuario_de_area_sin_la_seccion_afiliaciones_no_entra_a_la_bandeja():
    cuil = "20300000029"
    with db.get_session() as s:
        area = Area(sindicato_id=S1, seccional_id=SEC_A, nombre="Prensa QA")
        s.add(area)
        s.commit()
        s.refresh(area)
        s.add(UsuarioSindicato(sindicato_id=S1, usuario=cuil, cuil=cuil, nombre="Area QA", area_id=area.id, seccional_id=SEC_A,
                               clave_hash=auth.hashear_clave("clave"), debe_cambiar_clave=False))
        s.commit()
    c = _panel(cuil)
    _pendiente(440)
    sol = _solicitud_de(_cuil(440)[0])
    for metodo, ruta in (("get", "/admin/afiliaciones/lista"), ("get", "/admin/afiliaciones/%d" % sol.id),
                         ("get", "/admin/afiliaciones/%d/imagen/selfie" % sol.id),
                         ("get", "/admin/afiliaciones/%d/firma" % sol.id),
                         ("post", "/admin/afiliaciones/%d/aceptar" % sol.id),
                         ("post", "/admin/afiliaciones/%d/rechazar" % sol.id),
                         ("get", "/admin/afiliaciones/configuracion")):
        r = getattr(c, metodo)(ruta, **({"json": {"motivo": "x"}} if metodo == "post" else {}))
        assert r.status_code == 403, (ruta, r.status_code)
    assert _solicitud_de(_cuil(440)[0]).estado == "pendiente"


def test_un_admin_de_seccional_no_ve_la_firma_ni_las_fotos_de_otra_seccional():
    _pendiente(441, DEL_B)
    sol = _solicitud_de(_cuil(441)[0])
    assert sol.seccional_id == SEC_B
    local = _panel(T.LOCAL_A)
    assert local.get("/admin/afiliaciones/%d/firma" % sol.id).status_code == 404
    assert local.get("/admin/afiliaciones/%d/imagen/dni_frente" % sol.id).status_code == 404
    assert local.post("/admin/afiliaciones/%d/rechazar" % sol.id, json={"motivo": "x"}).status_code == 404
    assert _solicitud_de(_cuil(441)[0]).vistas == []


def test_un_admin_de_otro_sindicato_no_toca_la_firma_ni_las_fotos():
    _pendiente(442)
    sol = _solicitud_de(_cuil(442)[0])
    otro = _panel(T.GENERAL_S2)
    assert otro.get("/admin/afiliaciones/%d/firma" % sol.id).status_code == 404
    assert otro.get("/admin/afiliaciones/%d/imagen/dni_frente" % sol.id).status_code == 404
    assert otro.post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).status_code == 404


def test_marcar_delegado_a_un_trabajador_ajeno_es_404_y_no_cambia_nada():
    with db.get_session() as s:
        t = Trabajador(sindicato_id=S2, cuil=_cuil(450)[0], activo=True)
        s.add(t)
        s.commit()
        tid = t.id
    r = _panel().post("/admin/trabajador/delegado", data={"trabajador_id": tid, "es_delegado": "1"})
    assert r.status_code == 404
    with Session(db.engine) as s:
        assert s.get(Trabajador, tid).es_delegado is False


# ------------------------------------------------------------ privacidad
def test_la_respuesta_de_verificar_no_devuelve_nada_de_lo_que_declaro():
    p = _persona()
    r = _verificar(p, 460, nombre="Zacarías Ildefonso", apellido="Quiroganuevo", telefono="3415559999")
    assert r.status_code == 200
    texto = r.text
    for dato in ("Zacarías", "Quiroganuevo", "ZACAR", "QUIROGANUEVO", "3415559999", "juan460@ejemplo.com",
                 _cuil(460)[0], _cuil(460)[1]):
        assert dato not in texto, dato


def test_la_bandeja_y_el_detalle_no_llevan_bytes_ni_la_firma():
    _pendiente(461)
    c = _panel()
    lista = c.get("/admin/afiliaciones/lista").json()
    assert all("firma_png" not in f and "datos" not in f for f in lista["filas"])
    sol = _solicitud_de(_cuil(461)[0])
    det = c.get("/admin/afiliaciones/%d" % sol.id).json()
    assert "firma_png" not in det and all(set(i) == {"tipo", "mime", "bytes"} for i in det["imagenes"])


def test_las_fotos_se_borran_al_aceptar():
    _pendiente(462)
    sol = _solicitud_de(_cuil(462)[0])
    assert _panel().post("/admin/afiliaciones/%d/aceptar" % sol.id, json={}).status_code == 200
    with Session(db.engine) as s:
        assert s.exec(select(SolicitudAfiliacionImagen).where(
            SolicitudAfiliacionImagen.solicitud_id == sol.id)).all() == []


def test_un_rechazo_automatico_no_deja_ningun_rastro_de_la_persona():
    CANAL["recibo_ajeno"] = True
    p = _persona()
    cuil, dni = _cuil(463)
    _verificar(p, 463)
    with Session(db.engine) as s:
        assert s.exec(select(SolicitudAfiliacion).where(SolicitudAfiliacion.cuil == cuil)).first() is None
        for i in s.exec(select(AfiliacionIntento)).all():
            assert cuil not in repr(i.model_dump()) and dni not in repr(i.model_dump())


def test_borrar_una_seccional_deja_sin_seccional_a_sus_solicitudes():
    sec = T._seccional(S1, "Se borra con solicitudes")
    sol_id = _pendiente(470)
    with db.get_session() as s:
        sol = s.get(SolicitudAfiliacion, sol_id)
        sol.seccional_id = sec
        s.add(sol)
        s.commit()
    r = _panel().post("/admin/seccional/borrar", data={"id": sec}, follow_redirects=False)
    assert r.status_code == 303
    with db.get_session() as s:
        assert s.get(db.Seccional, sec) is None
        assert s.get(SolicitudAfiliacion, sol_id).seccional_id is None


# ============================================================ datos del paso 1 (/api/afiliarme/datos)
def _datos_json(n=1, **cambios):
    d = _datos(n, **cambios)
    d.pop("mail_token", None)
    return d


def _nacido_hace(anios, dias=0):
    """La fecha en que alguien cumple `anios` hoy, corrida `dias` hacia atrás."""
    import datetime
    hoy = fechas.hoy()
    return (hoy.replace(year=hoy.year - anios) - datetime.timedelta(days=dias)).isoformat()


def test_datos_sin_pase_es_403():
    from fastapi.testclient import TestClient
    r = TestClient(main.app).post("/api/afiliarme/datos", json=_datos_json(401))
    assert r.status_code == 403 and r.json()["codigo"] == "E-AFIL-01"


def test_datos_validos_no_gastan_ni_guardan_nada():
    p = _persona()
    r = p.post("/api/afiliarme/datos", json=_datos_json(402))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert LLAMADAS == {"recibo": 0, "didit": 0}
    assert _solicitud_de(_cuil(402)[0]) is None
    with db.get_session() as s:
        assert db.afil_ya_afiliado_o_pendiente(s, S1, _cuil(402)[0]) == ""


def test_datos_dicen_el_error_de_cada_campo():
    p = _persona()
    r = p.post("/api/afiliarme/datos", json=_datos_json(403, dni="123", nacimiento="", genero="", provincia=""))
    assert r.status_code == 422 and r.json()["codigo"] == "E-AFIL-08"
    campos = r.json()["campos"]
    assert {"dni", "nacimiento", "genero", "provincia"} <= set(campos)
    assert LLAMADAS == {"recibo": 0, "didit": 0}


def test_datos_y_verificar_dan_los_mismos_errores_de_campo():
    p = _persona()
    malo = dict(dni="123", nombre="x" * 81, mail="no-es-mail", nacimiento=_nacido_hace(10))
    a = p.post("/api/afiliarme/datos", json=_datos_json(404, **malo))
    b = p.post("/api/afiliarme/verificar", data=_datos(404, **malo), files=_archivos())
    assert a.status_code == b.status_code == 422
    assert a.json()["campos"] == b.json()["campos"]
    assert LLAMADAS == {"recibo": 0, "didit": 0}


def test_datos_dicen_si_ya_esta_afiliado_o_ya_tiene_solicitud_y_cuentan_para_el_freno():
    p = _persona()
    cuil, _ = _cuil(405)
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=S1, cuil=cuil, registrado=True, activo=True))
        db.asegurar_cuenta(s, cuil)
        s.commit()
    r = p.post("/api/afiliarme/datos", json=_datos_json(405))
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-02"
    _pendiente(406)
    r = p.post("/api/afiliarme/datos", json=_datos_json(406))
    assert r.status_code == 409 and r.json()["codigo"] == "E-AFIL-03"
    # el freno por IP corta tras demasiadas respuestas «ya está afiliado»: no sirve para barrer CUIL
    main._intentos_afiliacion.clear()
    for _ in range(main.LOGIN_MAX_FALLOS):
        assert p.post("/api/afiliarme/datos", json=_datos_json(405)).status_code == 409
    r = p.post("/api/afiliarme/datos", json=_datos_json(407))
    assert r.status_code == 429 and r.json()["codigo"] == "E-AFIL-15"


def test_datos_con_el_canal_de_mail_prendido_exigen_el_mail_confirmado():
    CANAL["mail"] = True
    p = _persona()
    r = p.post("/api/afiliarme/datos", json=_datos_json(408))
    assert r.status_code == 422 and r.json()["codigo"] == "E-AFIL-13"
    token = T._confirmar_mail(p, _datos(408)["mail"])
    r = p.post("/api/afiliarme/datos", json={**_datos_json(408), "mail_token": token})
    assert r.status_code == 200


# ------------------------------------------------------------ topes y edad
def test_los_textos_que_se_pasan_del_tope_se_rechazan_no_se_truncan():
    limpios, errs = afiliacion.validar_datos({**_datos(409), "nombre": "a" * 81, "apellido": "b" * 81,
                                              "telefono": "1" * 31}, fechas.hoy_texto())
    assert set(errs) >= {"nombre", "apellido", "telefono"}
    assert len(limpios["nombre"]) == 81            # lo que escribió la persona, sin recortar
    _l, ok = afiliacion.validar_datos({**_datos(409), "nombre": "a" * 80, "apellido": "b" * 80,
                                       "telefono": "1" * 30}, fechas.hoy_texto())
    assert not ok
    p = _persona()
    r = p.post("/api/afiliarme/datos", json=_datos_json(409, mail="a" * 120 + "@ejemplo.com"))
    assert r.status_code == 422 and "mail" in r.json()["campos"]
    r = p.post("/api/afiliarme/datos", json=_datos_json(409, localidad="L" * 81))
    assert r.status_code == 422 and "localidad" in r.json()["campos"]


def test_edad_minima_16_y_maxima_100_con_mensaje_que_dice_que_corregir():
    assert afiliacion.EDAD_MINIMA == 16
    hoy = fechas.hoy_texto()
    minimo = "Para afiliarte tenés que tener al menos 16 años."
    assert afiliacion.error_de_nacimiento(_nacido_hace(16), hoy) == ""
    assert afiliacion.error_de_nacimiento(_nacido_hace(16, dias=-1), hoy) == minimo
    assert afiliacion.error_de_nacimiento(_nacido_hace(15), hoy) == minimo
    assert afiliacion.error_de_nacimiento(_nacido_hace(101), hoy) == "Revisá la fecha de nacimiento."
    futura = "%d-01-01" % (fechas.hoy().year + 1)
    msj = afiliacion.error_de_nacimiento(futura, hoy)
    assert "futura" in msj and "sindicato" not in msj
    assert "sindicato" not in afiliacion.error_de_nacimiento("1899-01-01", hoy)
    p = _persona()
    r = p.post("/api/afiliarme/datos", json=_datos_json(410, nacimiento=_nacido_hace(15)))
    assert r.status_code == 422 and r.json()["campos"]["nacimiento"] == minimo
    p.post("/api/afiliarme/verificar", data=_datos(410, nacimiento=_nacido_hace(15)), files=_archivos())
    assert LLAMADAS == {"recibo": 0, "didit": 0}


def test_el_recibo_dice_su_antiguedad_sin_mes_es():
    hoy = fechas.hoy_texto()
    anio, m = int(hoy[:4]), int(hoy[5:7])
    for atras, esperado in ((0, "El recibo es de este mes"), (1, "El recibo tiene 1 mes"),
                            (3, "El recibo tiene 3 meses")):
        k = anio * 12 + m - 1 - atras
        periodo = "%d-%02d" % (k // 12, k % 12 + 1)
        r = afiliacion.chequear_recibo({"periodo": periodo, "empleado": {"cuil": "20300000001"}},
                                       {"cuil": "20300000001"}, hoy, 6)
        det = [c["detalle"] for c in r["chequeos"] if c["clave"] == "antiguedad"][0]
        assert det.startswith(esperado + ":") and "(es)" not in det and "(s)" not in det, det


# ------------------------------------------------------------ configuración del texto
def test_el_texto_de_aceptacion_propio_tiene_que_decir_la_cuota():
    """Con el marcador o escribiendo la misma cuota que se guarda (SDN,
    2026-12-03: el aviso salía con la cuota cargada y el texto diciéndola)."""
    g = _panel()
    base = {"cuota_pct": 2.5, "meses_recibo": 6, "tope_diario": 500}
    cfg = "/admin/afiliaciones/configuracion"
    r = g.post(cfg, json={**base, "disclaimer": "Acepto la cuota en {sindicato}."})
    assert r.status_code == 400 and r.json()["campos"] == {
        "disclaimer": "El texto no dice la cuota. Tiene que decir «2,5 %», que es la cuota cargada, "
                      "o llevar el marcador {porcentaje}, que se reemplaza solo."}
    assert r.json()["detail"] == r.json()["campos"]["disclaimer"]      # un solo mensaje, sin repetir
    try:
        assert g.post(cfg, json={**base, "disclaimer": ""}).status_code == 200
        assert g.post(cfg, json={**base, "disclaimer": "Acepto {porcentaje} % en {sindicato}"}).status_code == 200
        # escrita tal cual, en las formas en que una persona la escribe
        for texto in ("Acepto el descuento del 2,5 % de mi sueldo.", "Acepto el 2.5% de cuota.",
                      "Cuota sindical: 2,50 por ciento del sueldo.", "Cuota (2,5%)."):
            assert g.post(cfg, json={**base, "disclaimer": texto}).status_code == 200, texto
        # el texto queda como se escribió y es lo que lee la persona
        g.post(cfg, json={**base, "disclaimer": "Acepto el descuento del 2,5 % de mi sueldo en {sindicato}."})
        leido = g.get(cfg).json()
        assert leido["disclaimer"] == "Acepto el descuento del 2,5 % de mi sueldo en {sindicato}."
        assert leido["texto"].startswith("Acepto el descuento del 2,5 % de mi sueldo en ") and "{" not in leido["texto"]
        # otra cuota que la cargada no vale: ni una parecida ni una que la contiene
        for texto in ("Acepto el 3 % de cuota.", "Acepto el 12,5 % de cuota.", "Acepto el 2 % de cuota.",
                      "Acepto el 2,55 % de cuota.", "Acepto una cuota de 2,5 pesos."):
            assert g.post(cfg, json={**base, "disclaimer": texto}).status_code == 400, texto
        # cambiar la cuota sin cambiar el texto que la nombra no pasa: no puede quedar diciendo la vieja
        r = g.post(cfg, json={**base, "cuota_pct": 3, "disclaimer": "Acepto el descuento del 2,5 % de mi sueldo."})
        assert r.status_code == 400 and "«3 %»" in r.json()["campos"]["disclaimer"]
        # sin cuota, un texto propio solo vale con el marcador
        r = g.post(cfg, json={**base, "cuota_pct": 0, "disclaimer": "Acepto el 2,5 % de cuota."})
        assert r.status_code == 400 and r.json()["campos"]["disclaimer"].startswith("Cargá primero la cuota")
        # con la cuota mal escrita se corrige eso primero: un solo error, el de la cuota
        r = g.post(cfg, json={**base, "cuota_pct": "abc", "disclaimer": "Acepto la cuota."})
        assert r.status_code == 422 and set(r.json()["campos"]) == {"cuota_pct"}
    finally:
        g.post(cfg, json={**base, "disclaimer": ""})


def test_una_cuota_mal_escrita_da_un_solo_mensaje_junto_al_campo():
    g = _panel()
    r = g.post("/admin/afiliaciones/configuracion", json={"cuota_pct": "abc", "meses_recibo": 6, "tope_diario": 500})
    assert r.status_code == 422 and r.json()["codigo"] == "E-AFIL-08"
    campos = r.json()["campos"]
    assert list(campos) == ["cuota_pct"]
    assert "formato inválido" not in r.json()["detail"] and r.json()["detail"] == campos["cuota_pct"]
