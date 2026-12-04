"""Afiliación en línea por delegado (PLAN_AFILIACION_ONLINE.md): el motor puro
(`afiliacion.py`) y las funciones `afil_*` de db.py, sin pasar por HTTP.

Correr con: python -m pytest test_afiliacion_online.py -q
"""
import ast
import os
import threading
from pathlib import Path

os.environ.setdefault("PLATAFORMA_PASSWORD", "test-plataforma")

import pytest
from sqlmodel import Session, select

import afiliacion
import cuit
import db
import errores
import fechas
from db import (AfiliacionIntento, CuentaTrabajador, Seccional, Sindicato, SolicitudAfiliacion,
                SolicitudAfiliacionImagen, Trabajador)

db.crear_tablas()
RAIZ = Path(__file__).parent


# ----------------------------------------------------------------- motor puro
def test_el_motor_no_importa_db():
    arbol = ast.parse((RAIZ / "afiliacion.py").read_text(encoding="utf-8"))
    importados = {n.names[0].name.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.Import)}
    importados |= {n.module.split(".")[0] for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}
    assert "db" not in importados and "main" not in importados


def test_porcentaje_y_disclaimer():
    assert afiliacion.porcentaje_texto(2) == "2" and afiliacion.porcentaje_texto(2.5) == "2,5"
    assert afiliacion.porcentaje_texto(0) == "" and afiliacion.porcentaje_texto(-1) == "" and afiliacion.porcentaje_texto("x") == ""
    texto = afiliacion.texto_disclaimer("", 2.5, "UOM")
    assert "2,5 %" in texto and "UOM" in texto and "25.326" in texto and "{" not in texto
    assert afiliacion.texto_disclaimer("Acepto {porcentaje} % en {sindicato}", 3, " La Bancaria ") == "Acepto 3 % en La Bancaria"
    # sin porcentaje no hay texto (y entonces no hay QR)
    assert afiliacion.texto_disclaimer("lo que sea", 0, "UOM") == ""
    # una llave suelta en el texto de un sindicato no rompe nada
    assert afiliacion.texto_disclaimer("a {b} {porcentaje}", 1, "X") == "a {b} 1"


def test_un_texto_propio_dice_la_cuota_con_el_marcador_o_escribiendola():
    si = afiliacion.dice_la_cuota
    assert si("Acepto {porcentaje} %", 2) and si("Acepto {porcentaje} %", 0)        # el marcador vale siempre
    for texto in ("del 2 % del sueldo", "del 2% del sueldo", "2 por ciento", "2 POR CIENTO", "el 2,0 %", "(2%)"):
        assert si(texto, 2), texto
    for texto in ("del 12 % del sueldo", "del 2,5 % del sueldo", "1,2 %", "2 pesos", "dos por ciento", "20 %", ""):
        assert not si(texto, 2), texto
    for texto in ("2,5 %", "2.5%", "2,50 %", "2,5 por ciento"):
        assert si(texto, 2.5), texto
    for texto in ("2 %", "2,55 %", "12,5 %", "25 %"):
        assert not si(texto, 2.5), texto
    assert not si("del 2 % del sueldo", 0) and not si("del 2 % del sueldo", None)
    assert "«2,5 %»" in afiliacion.error_de_texto_sin_cuota(2.5)
    assert afiliacion.error_de_texto_sin_cuota(0).startswith("Cargá primero la cuota")


def test_nombre_corto_es_primer_nombre_e_inicial():
    assert afiliacion.nombre_corto("juan pablo", "pérez") == "Juan P."
    assert afiliacion.nombre_corto("", "pérez") == "P." and afiliacion.nombre_corto("Ana", "") == "Ana"
    assert "Pérez" not in afiliacion.nombre_corto("Juan", "Pérez")


def test_estados_y_limites():
    assert afiliacion.puede_pasar("verificada", "pendiente") and afiliacion.puede_pasar("pendiente", "aceptada")
    assert afiliacion.puede_pasar("pendiente", "rechazada")
    for de, a in (("verificada", "aceptada"), ("aceptada", "rechazada"), ("rechazada", "pendiente"),
                  ("pendiente", "verificada")):
        assert not afiliacion.puede_pasar(de, a)
    assert afiliacion.meses_validos(6) == 6 and afiliacion.meses_validos(0) == 6 and afiliacion.meses_validos(99) == 6
    assert afiliacion.meses_validos("x") == 6 and afiliacion.meses_validos(36) == 36
    assert afiliacion.tope_valido(20) == 20 and afiliacion.tope_valido(0) == 20 and afiliacion.tope_valido(501) == 20
    assert afiliacion.PREFIJO_QR == "afiliar:"
    # cada flujo tiene su propósito y no se repiten
    props = [afiliacion.PROPOSITO_PASE, afiliacion.PROPOSITO_MAIL, afiliacion.PROPOSITO_MAIL_OK,
             afiliacion.PROPOSITO_SOLICITUD, afiliacion.PROPOSITO_CLAVE]
    assert len(set(props)) == 5


def test_validar_datos():
    cuil = cuit.corregir("20301234560")
    limpios, errs = afiliacion.validar_datos({"cuil": cuil, "dni": "30.123.456", "nombre": " Juan  Pablo ",
                                              "apellido": "Pérez", "nacimiento": "15/01/1990", "genero": "m",
                                              "telefono": "341-555 1234"})
    assert errs == {} and limpios["dni"] == "30123456" and limpios["nombre"] == "Juan Pablo"
    assert limpios["nacimiento"] == "1990-01-15" and limpios["genero"] == "M"
    _, errs = afiliacion.validar_datos({"cuil": cuil, "dni": "1", "nombre": "", "apellido": "x", "nacimiento": "ayer",
                                        "genero": "Z", "telefono": "12"})
    assert set(errs) == {"nombre", "dni", "nacimiento", "genero", "telefono"}


def test_el_recibo_se_mide_contra_los_meses_del_sindicato():
    cuil = cuit.corregir("20301234560")
    declarado = {"cuil": cuil, "nombre": "Juan Pablo", "apellido": "Pérez"}

    def recibo(periodo):
        return {"periodo": periodo, "confianza": "alta",
                "empleado": {"cuil": cuil, "apellido_nombre": "PEREZ, JUAN PABLO"}, "empleador": {"nombre": "X"}}
    assert afiliacion.chequear_recibo(recibo("2026-08"), declarado, "2026-12-01", 6)["estado"] == "aprobado"
    r = afiliacion.chequear_recibo(recibo("2026-05"), declarado, "2026-12-01", 6)
    assert r["estado"] == "rechazado" and any(c["clave"] == "antiguedad" and c["ok"] is False for c in r["chequeos"])
    # el mismo recibo pasa si el sindicato acepta 12 meses
    assert afiliacion.chequear_recibo(recibo("2026-05"), declarado, "2026-12-01", 12)["estado"] == "aprobado"
    # sin tope propio rige el de la herramienta de prueba (no cambió)
    assert afiliacion.chequear_recibo(recibo("2026-05"), declarado, "2026-12-01")["estado"] == "aprobado"
    # un recibo de otra persona se rechaza sea cual sea el tope
    ajeno = recibo("2026-11")
    ajeno["empleado"]["cuil"] = cuit.corregir("20999999990")
    assert afiliacion.chequear_recibo(ajeno, declarado, "2026-12-01", 36)["estado"] == "rechazado"


def test_el_origen_de_nivel_nuevo():
    assert db.ORIGENES_NIVEL["afiliacion_online"] == 4
    assert "afiliacion_online" in db.SSO_ORIGENES_VALIDOS


def test_los_errores_del_modulo_estan_en_el_catalogo():
    codigos = [c for c in errores.MENSAJES if c.startswith("E-AFIL-")]
    assert len(codigos) >= 15
    # solo los errores reales de lectura pueden mandar a «probar con otra foto»
    assert all("otra foto" not in errores.MENSAJES[c][1] for c in codigos)


# ------------------------------------------------------------------ la base
def _mundo(nombre):
    with db.get_session() as s:
        sind = Sindicato(nombre=nombre, slug=nombre.lower().replace(" ", "-"), color_base="#0f2240",
                         modulos_habilitados=["recibos", "afiliacion_online"], afiliacion_cuota_pct=2)
        s.add(sind)
        s.commit()
        s.refresh(sind)
        sec = Seccional(sindicato_id=sind.id, nombre="Sede")
        s.add(sec)
        s.commit()
        s.refresh(sec)
        cuil = cuit.corregir("2000%07d0" % (abs(hash(nombre)) % 10 ** 7))
        deleg = Trabajador(sindicato_id=sind.id, cuil=cuil, seccional_id=sec.id, es_delegado=True, registrado=True,
                           activo=True)
        s.add(deleg)
        s.commit()
        s.refresh(deleg)
        return sind.id, sec.id, deleg.id


def _datos(cuil, **kw):
    d = {"cuil": cuil, "dni": cuil[2:10], "nombre": "Ana", "apellido": "Gómez", "nacimiento": "1991-02-03",
         "genero": "F", "mail": "ana@ejemplo.com", "mail_confirmado": True, "telefono": "",
         "provincia": "Santa Fe", "localidad": "Rosario"}
    d.update(kw)
    return d


IMGS = {"dni_frente": (b"a", "image/webp"), "selfie": (b"b", "image/webp"), "recibo": (b"c", "application/pdf")}


def test_el_tope_diario_se_reserva_antes_de_gastar():
    sid, sec, did = _mundo("Afil Unit Tope")
    with db.get_session() as s:
        d = s.get(Trabajador, did)
        for _ in range(2):
            db.afil_reservar_intento(s, d, 2)
        with pytest.raises(errores.ErrorApp) as e:
            db.afil_reservar_intento(s, d, 2)
        assert e.value.codigo == "E-AFIL-04"
        assert db.afil_intentos_hoy(s, sid, did) == 2
    # un intento cerrado sin gasto deja de contar; uno con gasto, no
    with db.get_session() as s:
        filas = s.exec(select(AfiliacionIntento).where(AfiliacionIntento.delegado_id == did)).all()
        db.afil_cerrar_intento(s, filas[0].id, "error", 0)
        db.afil_cerrar_intento(s, filas[1].id, "rechazar", 1)
        assert db.afil_intentos_hoy(s, sid, did) == 1
        db.afil_anotar_intento(s, s.get(Trabajador, did), "rechazar", 0)       # un rechazo local no cuenta
        assert db.afil_intentos_hoy(s, sid, did) == 1


def test_dos_verificaciones_a_la_vez_no_pasan_las_dos_con_el_ultimo_lugar():
    sid, sec, did = _mundo("Afil Unit Carrera")
    resultados = []

    def intentar():
        with db.get_session() as s:
            try:
                db.afil_reservar_intento(s, s.get(Trabajador, did), 1)
                resultados.append("ok")
            except errores.ErrorApp as e:
                resultados.append(e.codigo)
    hilos = [threading.Thread(target=intentar) for _ in range(4)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert sorted(resultados) == ["E-AFIL-04"] * 3 + ["ok"]


def test_ya_afiliado_o_pendiente():
    sid, sec, did = _mundo("Afil Unit Ya")
    cuil = cuit.corregir("20400000010")
    with db.get_session() as s:
        assert db.afil_ya_afiliado_o_pendiente(s, sid, cuil) == ""
        s.add(Trabajador(sindicato_id=sid, cuil=cuil, activo=False))
        s.commit()
        assert db.afil_ya_afiliado_o_pendiente(s, sid, cuil) == ""           # de baja: puede volver a afiliarse
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil)).first()
        t.activo = True
        s.add(t)
        s.commit()
        assert db.afil_ya_afiliado_o_pendiente(s, sid, cuil) == "afiliado"
    otro = cuit.corregir("20400000020")
    with db.get_session() as s:
        sol = db.afil_crear_verificada(s, s.get(Trabajador, did), _datos(otro), "aprobable", [], {}, IMGS)
        sol_id = sol.id
        s.commit()
        assert db.afil_ya_afiliado_o_pendiente(s, sid, otro) == ""            # verificada no es pendiente
        db.afil_firmar(s, sid, sol_id, b"png", "texto", 2)
        s.commit()
        assert db.afil_ya_afiliado_o_pendiente(s, sid, otro) == "pendiente"
        assert db.afil_ya_afiliado_o_pendiente(s, sid + 999, otro) == ""      # es por sindicato


def test_firmar_solo_una_vez_y_solo_en_el_sindicato_de_la_solicitud():
    sid, sec, did = _mundo("Afil Unit Firma")
    otro_sid, _, _ = _mundo("Afil Unit Firma Otro")
    cuil = cuit.corregir("20400000030")
    with db.get_session() as s:
        sol = db.afil_crear_verificada(s, s.get(Trabajador, did), _datos(cuil), "revisar", [{"clave": "local"}],
                                       {"periodo": "2026-11"}, IMGS)
        sol_id = sol.id
        s.commit()
    with db.get_session() as s:
        with pytest.raises(errores.ErrorApp) as e:
            db.afil_firmar(s, otro_sid, sol_id, b"png", "t", 1)               # sindicato ajeno
        assert e.value.codigo == "E-AFIL-06"
    with db.get_session() as s:
        db.afil_firmar(s, sid, sol_id, b"png", "el texto", 2)
        s.commit()
    with db.get_session() as s:
        with pytest.raises(errores.ErrorApp):
            db.afil_firmar(s, sid, sol_id, b"png", "el texto", 2)
        sol = s.get(SolicitudAfiliacion, sol_id)
        assert sol.estado == "pendiente" and sol.disclaimer_texto == "el texto" and sol.cuota_pct == 2
        assert sol.aceptado_en and sol.resultado == "revisar" and sol.fases == [{"clave": "local"}]


def test_volver_a_empezar_reemplaza_la_verificada_anterior():
    sid, sec, did = _mundo("Afil Unit Reemplazo")
    cuil = cuit.corregir("20400000040")
    with db.get_session() as s:
        d = s.get(Trabajador, did)
        a = db.afil_crear_verificada(s, d, _datos(cuil), "aprobable", [], {}, IMGS).id
        s.commit()
        b = db.afil_crear_verificada(s, d, _datos(cuil, nombre="Otra"), "aprobable", [], {}, IMGS).id
        s.commit()
        assert a != b and s.get(SolicitudAfiliacion, a) is None
        assert len(s.exec(select(SolicitudAfiliacionImagen).where(SolicitudAfiliacionImagen.solicitud_id == a)).all()) == 0
        assert len(s.exec(select(SolicitudAfiliacionImagen).where(SolicitudAfiliacionImagen.solicitud_id == b)).all()) == 3


def test_aceptar_reactiva_a_quien_estaba_de_baja_y_es_todo_o_nada():
    sid, sec, did = _mundo("Afil Unit Aceptar")
    cuil = cuit.corregir("20400000050")
    with db.get_session() as s:
        s.add(Trabajador(sindicato_id=sid, cuil=cuil, activo=False, seccional_id=None))
        d = s.get(Trabajador, did)
        sol = db.afil_crear_verificada(s, d, _datos(cuil), "aprobable", [], {}, IMGS)
        sol_id = sol.id
        s.commit()
        db.afil_firmar(s, sid, sol_id, b"png", "t", 2)
        s.commit()
    # una seccional de otro sindicato: error y NADA queda escrito
    otro_sid, otro_sec, _ = _mundo("Afil Unit Aceptar Otro")
    with db.get_session() as s:
        with pytest.raises(errores.ErrorApp) as e:
            db.afil_aceptar(s, sid, sol_id, None, "quien", otro_sec)
        assert e.value.codigo == "E-AFIL-10"
    with Session(db.engine) as s:
        assert s.get(SolicitudAfiliacion, sol_id).estado == "pendiente"
        assert s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first() is None
    with db.get_session() as s:
        res = db.afil_aceptar(s, sid, sol_id, None, "El General", None)
        s.commit()
        assert res["cuenta_existente"] is False
    with Session(db.engine) as s:
        t = s.exec(select(Trabajador).where(Trabajador.cuil == cuil, Trabajador.sindicato_id == sid)).first()
        assert t.activo and t.seccional_id == sec and t.fecha_afiliacion == fechas.hoy_texto()
        assert s.exec(select(SolicitudAfiliacionImagen).where(SolicitudAfiliacionImagen.solicitud_id == sol_id)).all() == []
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert cuenta.mail_padron == "ana@ejemplo.com" and cuenta.nombre == "Gómez, Ana" and not cuenta.clave_hash
    # una solicitud ya resuelta no se acepta de nuevo
    with db.get_session() as s:
        with pytest.raises(errores.ErrorApp) as e:
            db.afil_aceptar(s, sid, sol_id, None, "x", None)
        assert e.value.codigo == "E-AFIL-09"


def test_un_mail_sin_confirmar_no_es_el_del_padron():
    sid, sec, did = _mundo("Afil Unit Mail")
    cuil = cuit.corregir("20400000060")
    with db.get_session() as s:
        sol = db.afil_crear_verificada(s, s.get(Trabajador, did), _datos(cuil, mail_confirmado=False), "aprobable", [], {}, IMGS)
        sol_id = sol.id
        s.commit()
        db.afil_firmar(s, sid, sol_id, b"png", "t", 2)
        s.commit()
        db.afil_aceptar(s, sid, sol_id, None, "x", None)
        s.commit()
    with Session(db.engine) as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert cuenta.mail_padron == "" and cuenta.mail == "ana@ejemplo.com"


def test_fijar_la_clave_solo_si_esta_aceptada_y_sin_clave():
    sid, sec, did = _mundo("Afil Unit Clave")
    cuil = cuit.corregir("20400000070")
    with db.get_session() as s:
        sol = db.afil_crear_verificada(s, s.get(Trabajador, did), _datos(cuil), "aprobable", [], {}, IMGS)
        sol_id = sol.id
        s.commit()
        db.afil_firmar(s, sid, sol_id, b"png", "t", 2)
        s.commit()
        assert db.afil_fijar_clave(s, sid, sol_id, "hash") is None             # pendiente: no
        assert db.afil_clave_pendiente(s, sid, sol_id) == ""
        db.afil_aceptar(s, sid, sol_id, None, "x", None)
        s.commit()
        assert db.afil_clave_pendiente(s, sid, sol_id) == "Afil Unit Clave"
        assert db.afil_fijar_clave(s, sid + 999, sol_id, "hash") is None        # otro sindicato: no
        assert db.afil_fijar_clave(s, sid, sol_id, "hash") is not None
        s.commit()
        assert db.afil_fijar_clave(s, sid, sol_id, "otro") is None              # ya tiene clave
        assert db.afil_clave_pendiente(s, sid, sol_id) == ""
    with Session(db.engine) as s:
        cuenta = s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()
        assert cuenta.clave_hash == "hash" and cuenta.nivel_fiabilidad == 4 and cuenta.nivel_origen == "afiliacion_online"


def test_el_alcance_de_la_lista_se_impone_en_la_consulta():
    sid, sec, did = _mundo("Afil Unit Alcance")
    cuil = cuit.corregir("20400000080")
    with db.get_session() as s:
        sol = db.afil_crear_verificada(s, s.get(Trabajador, did), _datos(cuil), "aprobable", [], {}, IMGS)
        sol_id = sol.id
        s.commit()
        db.afil_firmar(s, sid, sol_id, b"png", "t", 2)
        s.commit()
        assert db.afil_lista(s, sid, None)["total"] == 1
        assert db.afil_lista(s, sid, {sec})["total"] == 1
        assert db.afil_lista(s, sid, {sec + 999})["total"] == 0
        assert db.afil_lista(s, sid, set())["total"] == 0
        assert db.afil_lista(s, sid + 999, None)["total"] == 0
        assert db.afil_solicitud_de(s, sid, sol_id, {sec}) is not None
        assert db.afil_solicitud_de(s, sid, sol_id, {sec + 999}) is None
        assert db.afil_solicitud_de(s, sid + 999, sol_id, None) is None
        # una solicitud sin seccional solo la ve quien tiene alcance total
        sol_row = s.get(SolicitudAfiliacion, sol_id)
        sol_row.seccional_id = None
        s.add(sol_row)
        s.commit()
        assert db.afil_solicitud_de(s, sid, sol_id, None) is not None
        assert db.afil_solicitud_de(s, sid, sol_id, {sec}) is None
