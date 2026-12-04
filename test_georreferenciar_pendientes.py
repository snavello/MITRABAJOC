"""«Georreferenciar pendientes» arranca, y el total que anuncia es el que recorre.

El botón del panel (Trabajadores → Georreferenciar pendientes) reclama la
corrida con `db.iniciar_georreferenciacion` y recién después lanza el hilo que
ubica a cada afiliado. Ese primer paso contaba los pendientes con SQL crudo
sobre `trabajador.latitud` y `trabajador.localidad`, columnas que la migración
`a7e3f90b5c21` mudó a `cuentatrabajador` (el domicilio es de la PERSONA, una
fila por CUIL). En Postgres la consulta fallaba y el botón no arrancaba nunca.
Ningún test llamaba a esa función: por eso este archivo.

Lo que cuida:

- Que la corrida **arranque** y deje en `GeoPadron.total` la cantidad de
  pendientes: afiliados activos de ESE sindicato, con localidad y sin
  coordenadas. Ni el ya ubicado, ni el que no tiene localidad, ni el dado de
  baja, ni el de otro gremio.
- Que ese total sea **el mismo número** que después recorre el hilo
  (`db.trabajadores_sin_geo`), también cuando quien aprieta es un Admin de
  Seccional: si la barra anuncia el padrón entero y el hilo camina una sola
  delegación, no llega nunca al final.
- Que el segundo clic no arranque una segunda corrida.
- Y el botón de punta a punta, con la red simulada: no se le pregunta nada a
  Georef ni a Nominatim.

Correr con: .venv/bin/python -m pytest test_georreferenciar_pendientes.py -q
"""
import time

import auth
import db
import geo
import main
from db import (CuentaTrabajador, GeoPadron, Seccional, Sindicato, Trabajador,
                UsuarioSindicato)
from fastapi.testclient import TestClient
from sqlmodel import select

db.crear_tablas()

CLAVE_ADMIN = "uom-demo"

# Los tres pendientes del sindicato: con localidad y sin coordenadas.
PEND_NORTE, PEND_SUR, PEND_SIN_SECCIONAL = "20301000017", "20301000025", "20301000033"
YA_UBICADO, SIN_LOCALIDAD, DADO_DE_BAJA = "20301000041", "20301000050", "20301000068"
DEL_OTRO_GREMIO = "20301000076"


def _domicilio(localidad, provincia, calle="", numero="", lat=None, lon=None):
    return geo.campos_para_guardar(
        {"calle": calle, "numero": numero, "localidad": localidad, "provincia": provincia},
        precision="exacta" if lat is not None else "sin_geo", lat=lat, lon=lon)


with db.get_session() as s:
    uom = Sindicato(nombre="UOM Pendientes", slug="uom-pend", color_base="#0f1b2d")
    otro = Sindicato(nombre="Fega Pendientes", slug="fega-pend", color_base="#0d2027")
    s.add(uom); s.add(otro); s.commit(); s.refresh(uom); s.refresh(otro)
    SID, SID_OTRO = uom.id, otro.id
    s.add(UsuarioSindicato(sindicato_id=SID, usuario="20111111110", nombre="Admin",
                           clave_hash=auth.hashear_clave(CLAVE_ADMIN),
                           debe_cambiar_clave=False, es_super_admin=True))
    norte = Seccional(sindicato_id=SID, nombre="Norte")
    sur = Seccional(sindicato_id=SID, nombre="Sur")
    s.add(norte); s.add(sur); s.commit(); s.refresh(norte); s.refresh(sur)
    NORTE, SUR = norte.id, sur.id

    s.add(Trabajador(sindicato_id=SID, cuil=PEND_NORTE, seccional_id=NORTE))
    db.guardar_datos_personales(s, PEND_NORTE, nombre="Pendiente Norte",
                                domicilio=_domicilio("Rosario", "Santa Fe", "San Martín", "850"))
    s.add(Trabajador(sindicato_id=SID, cuil=PEND_SUR, seccional_id=SUR))
    db.guardar_datos_personales(s, PEND_SUR, nombre="Pendiente Sur",
                                domicilio=_domicilio("Rafaela", "Santa Fe"))
    s.add(Trabajador(sindicato_id=SID, cuil=PEND_SIN_SECCIONAL))
    db.guardar_datos_personales(s, PEND_SIN_SECCIONAL, nombre="Pendiente Suelto",
                                domicilio=_domicilio("Córdoba", "Córdoba"))
    # Los que NO son pendientes: el que ya tiene el globo puesto, el que no
    # tiene localidad (no hay nada que preguntarle a Georef) y el dado de baja.
    s.add(Trabajador(sindicato_id=SID, cuil=YA_UBICADO, seccional_id=NORTE))
    db.guardar_datos_personales(s, YA_UBICADO, nombre="Ya Ubicado",
                                domicilio=_domicilio("Rosario", "Santa Fe", "Mitre", "100",
                                                     lat=-32.9500, lon=-60.6400))
    s.add(Trabajador(sindicato_id=SID, cuil=SIN_LOCALIDAD, seccional_id=NORTE))
    db.guardar_datos_personales(s, SIN_LOCALIDAD, nombre="Sin Localidad")
    s.add(Trabajador(sindicato_id=SID, cuil=DADO_DE_BAJA, seccional_id=NORTE, activo=False))
    db.guardar_datos_personales(s, DADO_DE_BAJA, nombre="Dado De Baja",
                                domicilio=_domicilio("Rosario", "Santa Fe"))
    # Otro gremio, con un pendiente propio y con el MISMO CUIL de uno de los
    # nuestros (pluriempleo): cada sindicato cuenta su padrón, y la persona
    # -- con su único domicilio -- figura en los dos.
    s.add(Trabajador(sindicato_id=SID_OTRO, cuil=DEL_OTRO_GREMIO))
    db.guardar_datos_personales(s, DEL_OTRO_GREMIO, nombre="Del Otro Gremio",
                                domicilio=_domicilio("Santa Fe", "Santa Fe"))
    s.add(Trabajador(sindicato_id=SID_OTRO, cuil=PEND_NORTE))
    s.commit()

admin = TestClient(main.app)
admin.post("/admin/login", data={"usuario": "20111111110", "clave": CLAVE_ADMIN})


def _corrida(sindicato_id):
    with db.get_session() as s:
        return s.exec(select(GeoPadron).where(
            GeoPadron.sindicato_id == sindicato_id)).first()


def _persona(cuil):
    with db.get_session() as s:
        return s.exec(select(CuentaTrabajador).where(CuentaTrabajador.cuil == cuil)).first()


def _cuils(pendientes):
    return {cuil for cuil, _ in pendientes}


# ------------------------------------------------------ 1. reclamar la corrida

def test_iniciar_reclama_la_corrida_y_cuenta_los_pendientes():
    """El caso que estaba roto: la consulta leía columnas que `trabajador` ya
    no tiene y la función moría antes de reclamar nada."""
    assert db.iniciar_georreferenciacion(SID) is True
    fila = _corrida(SID)
    assert fila.corriendo is True
    assert fila.total == 3, fila.total
    assert (fila.hechos, fila.ubicados) == (0, 0)
    assert fila.iniciado and fila.actualizado
    print("OK  test_iniciar_reclama_la_corrida_y_cuenta_los_pendientes")


def test_el_total_es_lo_que_despues_recorre_el_hilo():
    """La barra de progreso divide `hechos` por `total`: si el total sale de
    un criterio y la lista del hilo de otro, no cierra nunca en 100 %."""
    recorre = db.trabajadores_sin_geo(SID, None)
    assert _cuils(recorre) == {PEND_NORTE, PEND_SUR, PEND_SIN_SECCIONAL}
    assert _corrida(SID).total == len(recorre)
    assert db.estado_georreferenciacion(SID)["total"] == len(recorre)
    print("OK  test_el_total_es_lo_que_despues_recorre_el_hilo")


def test_el_segundo_clic_no_arranca_otra_corrida():
    assert db.iniciar_georreferenciacion(SID) is False
    assert _corrida(SID).total == 3, "la corrida viva queda como estaba"
    db.terminar_georreferenciacion(SID)
    assert db.estado_georreferenciacion(SID)["corriendo"] is False
    print("OK  test_el_segundo_clic_no_arranca_otra_corrida")


def test_el_total_de_un_admin_de_seccional_es_el_de_su_alcance():
    """El hilo recorre SU padrón (el alcance va dentro de la consulta), así
    que el total que se anuncia tiene que salir con el mismo recorte."""
    assert db.iniciar_georreferenciacion(SID, {NORTE}) is True
    recorre = db.trabajadores_sin_geo(SID, {NORTE})
    assert _cuils(recorre) == {PEND_NORTE}
    assert _corrida(SID).total == 1 == len(recorre)
    db.terminar_georreferenciacion(SID)
    # Un alcance vacío no alcanza a nadie: arranca y no tiene nada que hacer.
    assert db.iniciar_georreferenciacion(SID, set()) is True
    assert _corrida(SID).total == 0
    db.terminar_georreferenciacion(SID)
    print("OK  test_el_total_de_un_admin_de_seccional_es_el_de_su_alcance")


def test_cada_sindicato_cuenta_su_padron():
    assert db.iniciar_georreferenciacion(SID_OTRO) is True
    assert _corrida(SID_OTRO).total == 2 == len(db.trabajadores_sin_geo(SID_OTRO, None))
    assert _cuils(db.trabajadores_sin_geo(SID_OTRO, None)) == {DEL_OTRO_GREMIO, PEND_NORTE}
    db.terminar_georreferenciacion(SID_OTRO)
    assert _corrida(SID).corriendo is False, "la corrida de un gremio no toca la del otro"
    print("OK  test_cada_sindicato_cuenta_su_padron")


# ------------------------------------------------- 2. el botón, de punta a punta

def _esperar_fin(sindicato_id, segundos=20):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if not db.estado_georreferenciacion(sindicato_id)["corriendo"]:
            return
        time.sleep(0.05)
    raise AssertionError("la georreferenciación no terminó a tiempo")


def test_el_boton_del_panel_arranca_y_ubica_a_los_pendientes(monkeypatch):
    pedidos = []

    def _normalizar_simulado(provincia, localidad, calle="", numero="", **_):
        pedidos.append(localidad)
        return {"candidatos": [{"lat": -32.9473, "lon": -60.6369, "precision": "aproximada"}],
                "aviso": "", "provincia": provincia, "localidad": localidad}

    monkeypatch.setattr(geo, "normalizar_direccion", _normalizar_simulado)

    r = admin.post("/admin/trabajador/georreferenciar-pendientes")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 3, r.json()
    _esperar_fin(SID)

    estado = admin.get("/admin/trabajador/georreferenciar-pendientes").json()
    assert estado["corriendo"] is False
    assert (estado["total"], estado["hechos"], estado["ubicados"]) == (3, 3, 3), estado
    assert sorted(pedidos) == ["Córdoba", "Rafaela", "Rosario"], pedidos

    for cuil in (PEND_NORTE, PEND_SUR, PEND_SIN_SECCIONAL):
        p = _persona(cuil)
        assert p.latitud == -32.9473 and p.longitud == -60.6369, cuil
        assert p.precision_geo == "aproximada", cuil
    # Lo que no era pendiente queda como estaba: ni se pisa la ubicación que
    # ya había, ni se inventa una para quien no tiene localidad o está de baja.
    ubicado = _persona(YA_UBICADO)
    assert (ubicado.latitud, ubicado.longitud) == (-32.95, -60.64)
    assert ubicado.precision_geo == "exacta"
    assert _persona(SIN_LOCALIDAD).latitud is None
    assert _persona(DADO_DE_BAJA).latitud is None
    assert _persona(DEL_OTRO_GREMIO).latitud is None
    assert db.trabajadores_sin_geo(SID, None) == []
    print("OK  test_el_boton_del_panel_arranca_y_ubica_a_los_pendientes")


def test_sin_pendientes_el_boton_arranca_y_termina_en_cero():
    """Volver a apretarlo no rehace lo hecho: no queda nadie por ubicar."""
    r = admin.post("/admin/trabajador/georreferenciar-pendientes")
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 0, r.json()
    _esperar_fin(SID)
    estado = db.estado_georreferenciacion(SID)
    assert (estado["total"], estado["hechos"], estado["ubicados"]) == (0, 0, 0), estado
    print("OK  test_sin_pendientes_el_boton_arranca_y_termina_en_cero")
