"""XSII: «Marcar como pendiente» (decisión `reabierta`) y «Reverificar».

Motor puro (la reabierta le gana al control y a la confirmación), reglas del
servidor con su 409 y su frase, y la ruta de reverificar.

Correr con: python -m pytest test_xsii_reabrir.py -q
"""
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"

import pytest
from sqlmodel import select

import db
import entorno
from xsii.motor import estados
from xsii.motor.catalogo import Tarea
from xsii.motor.estados import Control

import test_xsii_api as api
from test_xsii_api import BASE, _mundo, _tarea, _tablero, _decidir, _deshacer
from test_xsii_mesa import _de, _enlazar, _hito

OK = Control("completa", "ok")
NO = Control("incompleta", "falta", faltan=["algo"])


def T(codigo, necesita=(), confirmacion=None):
    return Tarea(codigo, f"Tarea {codigo}", "A", "manual", necesita=tuple(necesita),
                 confirmacion=confirmacion, control="c_" + codigo)


def D(tipo, motivo=""):
    return {"tipo": tipo, "motivo": motivo, "quien": "Ana", "cuando": "2026-11-30 10:00:00"}


def hechos(controles, decisiones=None):
    return {"controles": controles, "aplica": {}, "insumos": {}, "decisiones": decisiones or {},
            "ensayos_abiertos": set()}


# ---------------------------------------------------------------- motor puro

def test_reabierta_le_gana_al_control_que_pasa():
    ts = [T("A1")]
    assert estados.resolver(ts, hechos({"A1": OK}))["A1"].estado == "hecha"
    e = estados.resolver(ts, hechos({"A1": OK}, {"A1": [D("reabierta", "se cargó mal")]}))["A1"]
    assert e.estado != "hecha" and e.reabierta is True
    assert e.estado == "en_curso"         # el control pasa: solo falta quitar la marca


def test_reabierta_le_gana_a_la_confirmacion_y_a_mano():
    ts = [T("A1", confirmacion="Está bien")]
    ds = {"A1": [D("confirmada"), D("reabierta", "motivo")]}
    e = estados.resolver(ts, hechos({"A1": OK}, ds))["A1"]
    assert e.estado != "hecha" and e.reabierta
    e = estados.resolver(ts, hechos({"A1": NO}, {"A1": [D("completada_a_mano", "x"), D("reabierta", "y")]}))["A1"]
    assert e.estado == "lista" and e.reabierta


def test_las_dependientes_duras_quedan_bloqueadas_y_al_quitarla_vuelve():
    ts = [T("A1"), T("A2", ["A1"])]
    c = {"A1": OK, "A2": NO}
    assert estados.resolver(ts, hechos(c))["A2"].estado == "lista"
    t = estados.resolver(ts, hechos(c, {"A1": [D("reabierta", "motivo")]}))
    assert t["A1"].estado != "hecha" and t["A2"].estado == "bloqueada" and t["A2"].frenada_por == ["A1"]
    assert t["A2"].reabierta is False
    t = estados.resolver(ts, hechos(c))
    assert t["A1"].estado == "hecha" and t["A2"].estado == "lista" and t["A1"].reabierta is False


def test_reabierta_no_pisa_no_aplica_y_convive_con_pospuesta():
    ts = [T("A1")]
    e = estados.resolver(ts, hechos({"A1": OK}, {"A1": [D("no_aplica", "x"), D("reabierta", "y")]}))["A1"]
    assert e.estado == "no_aplica"
    e = estados.resolver(ts, hechos({"A1": OK}, {"A1": [D("reabierta", "y"), D("pospuesta")]}))["A1"]
    assert e.reabierta and e.pospuesta


# ---------------------------------------------------------------- servidor

def _marcar(c, pid, codigo, motivo="se cargó mal, hay que rehacerla"):
    return _decidir(c, pid, codigo, "reabierta", motivo)


def test_marcar_pendiente_pide_motivo_y_solo_en_tareas_hechas():
    pid, eq = _mundo()
    assert _tarea(eq, pid, "BAS-01")["acciones"]["marcar_pendiente"] is True
    assert _marcar(eq, pid, "BAS-01", "").status_code == 400
    assert _marcar(eq, pid, "BAS-01", "  x ").status_code == 400
    r = _decidir(eq, pid, "EST-01", "reabierta", "no está hecha")       # el control no pasa
    assert r.status_code == 409 and "todavía no figura como hecha" in r.json()["detail"]
    r = _decidir(eq, pid, "REC-08", "reabierta", "no aplica acá")       # no aplica por módulo
    assert r.status_code == 409 and "Volver a aplicar" in r.json()["detail"]
    assert _tarea(eq, pid, "EST-01")["acciones"]["marcar_pendiente"] is False


def test_tarea_hecha_por_control_se_reabre_y_se_quita():
    pid, eq = _mundo()
    assert _tarea(eq, pid, "BAS-01")["estado"] == "hecha"
    r = _marcar(eq, pid, "BAS-01")
    assert r.status_code == 200
    t = r.json()["tarea"]
    assert t["estado"] != "hecha" and t["reabierta"] is True
    assert t["acciones"]["marcar_pendiente"] is False and t["acciones"]["deshacer"] == ["reabierta"]
    assert t["detalle"].startswith("Marcada como pendiente por")
    assert _tarea(eq, pid, "BAS-02")["estado"] == "bloqueada"           # depende de BAS-01
    assert _marcar(eq, pid, "BAS-01").status_code == 409                # ya está
    hist = eq.get(f"{BASE}/p/{pid}/movimientos").json()["movimientos"]
    assert hist[0]["tipo"] == "decision" and "Marcó como pendiente" in hist[0]["texto"] and "rehacerla" in hist[0]["texto"]
    r = _deshacer(eq, pid, "BAS-01", "reabierta")
    assert r.status_code == 200 and r.json()["tarea"]["estado"] == "hecha" and r.json()["tarea"]["reabierta"] is False
    assert _tarea(eq, pid, "BAS-02")["estado"] != "bloqueada"
    hist = eq.get(f"{BASE}/p/{pid}/movimientos").json()["movimientos"]
    assert hist[0]["tipo"] == "decision_deshecha" and "Quitó la marca de pendiente" in hist[0]["texto"]


def test_tarea_confirmada_se_reabre_suelta_la_confirmacion_y_se_confirma_de_nuevo():
    pid, eq = _mundo()
    assert _decidir(eq, pid, "BAS-03", "confirmada").status_code == 200
    r = _marcar(eq, pid, "BAS-03")
    t = r.json()["tarea"]
    assert t["estado"] == "lista" and t["falta_confirmar"] is True and t["reabierta"] is True
    assert [d["tipo"] for d in t["decisiones"]] == ["reabierta"]        # la confirmación quedó inactiva
    with db.get_session() as s:
        filas = s.exec(select(db.XsiiDecision).where(db.XsiiDecision.proyecto_id == pid,
                                                     db.XsiiDecision.codigo == "BAS-03")).all()
        previa = next(f for f in filas if f.tipo == "confirmada")
        assert previa.activa is False and previa.deshecha_por_nombre and previa.deshecha_cuando
        assert len([f for f in filas if f.tipo == "reabierta" and f.activa]) == 1
    assert t["acciones"]["confirmar"] is True
    r = _decidir(eq, pid, "BAS-03", "confirmada")                       # confirmar limpia la marca
    t = r.json()["tarea"]
    assert r.status_code == 200 and t["estado"] == "hecha" and t["reabierta"] is False
    assert [d["tipo"] for d in t["decisiones"]] == ["confirmada"]


def test_completar_a_mano_una_reabierta_quita_la_marca():
    pid, eq = _mundo()
    assert _marcar(eq, pid, "BAS-01").status_code == 200
    r = _decidir(eq, pid, "BAS-01", "completada_a_mano", "se rehízo afuera")
    t = r.json()["tarea"]
    assert r.status_code == 200 and t["reabierta"] is False and t["estado"] == "hecha"


def test_reabierta_y_no_aplica_no_conviven():
    pid, eq = _mundo()
    assert _marcar(eq, pid, "BAS-01").status_code == 200
    r = _decidir(eq, pid, "BAS-01", "no_aplica", "mejor no aplica")
    assert r.status_code == 409 and "quitá esa marca" in r.json()["detail"]
    assert _tarea(eq, pid, "BAS-01")["acciones"]["no_aplica"] is False
    assert _deshacer(eq, pid, "BAS-01", "reabierta").status_code == 200
    assert _decidir(eq, pid, "BAS-01", "no_aplica", "mejor no aplica").status_code == 200
    r = _marcar(eq, pid, "BAS-01")
    assert r.status_code == 409


def test_el_tablero_lleva_la_marca_y_un_hito_deja_de_proponerse():
    pid, eq = _mundo()
    hid = _hito(pid, "Hito de la base lista")
    assert _enlazar(eq, pid, hid, "BAS-01").status_code == 200
    assert _de(eq, pid, hid)["propuesto"] is True               # BAS-01 está hecha
    assert _marcar(eq, pid, "BAS-01").status_code == 200
    tareas = {t["codigo"]: t for t in _tablero(eq, pid)["tareas"]}
    assert tareas["BAS-01"]["reabierta"] is True and tareas["BAS-03"]["reabierta"] is False
    h = _de(eq, pid, hid)
    assert h["propuesto"] is False and h["tareas"][0]["resuelta"] is False
    assert _deshacer(eq, pid, "BAS-01", "reabierta").status_code == 200
    assert _de(eq, pid, hid)["propuesto"] is True


def test_un_hito_ya_marcado_en_la_mesa_no_se_destilda_al_reabrir():
    pid, eq = _mundo()
    hid = _hito(pid, "Hito ya marcado")
    _enlazar(eq, pid, hid, "BAS-01")
    assert eq.post(f"{BASE}/p/{pid}/hitos/{hid}/marcar").status_code == 200
    assert _marcar(eq, pid, "BAS-01").status_code == 200
    h = _de(eq, pid, hid)
    assert h["hecho"] is True and h["propuesto"] is False


def test_en_demo_marcar_pendiente_y_reverificar_son_404(monkeypatch):
    pid, eq = _mundo()
    monkeypatch.setattr(entorno, "MUESTRA_DISTINTIVO", False)
    assert _marcar(eq, pid, "BAS-01").status_code == 404
    assert eq.post(f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", json={}).status_code == 404


# ---------------------------------------------------------------- reverificar

def _reverificar(c, pid, codigo="BAS-01", **cuerpo):
    return c.post(f"{BASE}/p/{pid}/tarea/{codigo}/reverificar", json=cuerpo)


def _movs(c, pid, tipo="control_reverificado"):
    return [m for m in c.get(f"{BASE}/p/{pid}/movimientos").json()["movimientos"] if m["tipo"] == tipo]


def test_reverificar_registra_un_movimiento_y_no_duplica_sin_cambios():
    pid, eq = _mundo()
    r = _reverificar(eq, pid)
    assert r.status_code == 200
    rv = r.json()["reverificacion"]
    assert rv["pasa"] is True and rv["estado"] == "hecha" and rv["cambio"] is False and rv["registrado"] is True
    assert rv["antes"] is None and rv["quien"] and rv["cuando"]
    assert r.json()["tarea"]["codigo"] == "BAS-01"
    movs = _movs(eq, pid)
    assert len(movs) == 1 and "Volvió a correr el control" in movs[0]["texto"] and movs[0]["texto"].endswith(": pasa")
    r = _reverificar(eq, pid)                       # mismo resultado, mismo usuario, < 1 minuto
    assert r.status_code == 200 and r.json()["reverificacion"]["registrado"] is False
    assert r.json()["reverificacion"]["pasa"] is True
    assert len(_movs(eq, pid)) == 1


def test_reverificar_informa_el_cambio_cuando_la_base_cambio_entre_medio():
    pid, eq = _mundo()
    with db.get_session() as s:
        sid = db.impl_proyecto(s, pid).sindicato_id
    assert _reverificar(eq, pid).json()["reverificacion"]["estado"] == "hecha"
    with db.get_session() as s:                      # se rompe el CUIT: el control de BAS-01 deja de pasar
        sind = s.get(db.Sindicato, sid)
        sind.cuit = "12345"
        s.add(sind); s.commit()
    r = _reverificar(eq, pid)
    rv = r.json()["reverificacion"]
    assert rv["pasa"] is False and rv["estado"] != "hecha" and rv["cambio"] is True and rv["antes"] == "hecha"
    assert rv["registrado"] is True
    movs = _movs(eq, pid)
    assert len(movs) == 2 and ": no pasa" in movs[0]["texto"]
    # el cliente puede decir de qué estado venía
    r = _reverificar(eq, pid, antes="hecha")
    assert r.json()["reverificacion"]["cambio"] is True and r.json()["reverificacion"]["antes"] == "hecha"


def test_reverificar_no_toca_decisiones_y_una_confirmada_que_ya_no_pasa_deja_de_estar_hecha():
    pid, eq = _mundo()
    with db.get_session() as s:
        sid = db.impl_proyecto(s, pid).sindicato_id
    assert _decidir(eq, pid, "BAS-01", "completada_a_mano", "x" * 6).status_code == 409   # el control ya la da por hecha
    _decidir(eq, pid, "BAS-03", "confirmada")
    antes = _tarea(eq, pid, "BAS-03")["decisiones"]
    r = _reverificar(eq, pid, "BAS-03")
    assert r.status_code == 200 and r.json()["tarea"]["decisiones"] == antes


def test_reverificar_tarea_inexistente_y_cuerpo_invalido():
    pid, eq = _mundo()
    assert _reverificar(eq, pid, "ZZZ-99").status_code == 404
    assert _reverificar(eq, pid + 100000).status_code == 404
    assert eq.post(f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", content=b"[]",
                   headers={"content-type": "application/json"}).status_code == 400
    sin = api._proyecto(con_sindicato=False)
    assert _reverificar(eq, sin).status_code == 409
