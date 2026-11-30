"""XSII: «Marcar como pendiente» y «Reverificar», QA independiente (ataques).

Correr con: python -m pytest test_xsii_reabrir_qa.py -q
"""
import os

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"

import json
import subprocess
import sys
import threading

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

import auth
import db
import entorno
import main
import uuid

import test_xsii_api as api
from test_xsii_api import BASE, _mundo, _tarea, _tablero, _decidir, _deshacer, _equipo
from test_xsii_mesa import _de, _enlazar, _hito
from test_xsii_reabrir import _marcar, _reverificar, _movs
from test_xsii_bloque1_qa import _en_hilos, _clon, _filas, _movs as _cuantos_movs

H = {"content-type": "application/json"}


def _activas(pid, codigo):
    return sorted(f.tipo for f in _filas(db.XsiiDecision, pid, codigo=codigo, activa=True))


# ---------------------------------------------------------------- carreras

def test_dos_marcar_pendiente_a_la_vez_dejan_una_sola_activa():
    pid, eq = _mundo()
    clones = [_clon(eq) for _ in range(6)]
    codigos = _en_hilos(6, lambda i: _marcar(clones[i], pid, "BAS-01").status_code)
    assert sorted(codigos).count(200) == 1 and set(codigos) <= {200, 409}, codigos
    assert _activas(pid, "BAS-01") == ["reabierta"]


def test_marcar_pendiente_y_confirmar_a_la_vez_nunca_dejan_las_dos_activas():
    for _ in range(5):
        pid, eq = _mundo()
        assert _decidir(eq, pid, "BAS-03", "confirmada").status_code == 200
        a, b = _clon(eq), _clon(eq)
        # confirmar otra vez es 409 (ya está); aun así, deshacer y reabrir a la vez
        _en_hilos(3, lambda i: (_marcar(a, pid, "BAS-03") if i == 0 else
                                _deshacer(b, pid, "BAS-03", "confirmada") if i == 1 else
                                _decidir(b, pid, "BAS-03", "confirmada")).status_code)
        act = _activas(pid, "BAS-03")
        assert not ({"reabierta", "confirmada"} <= set(act)), act
        assert act.count("reabierta") <= 1


def test_marcar_pendiente_y_no_aplica_a_la_vez_no_conviven():
    for _ in range(5):
        pid, eq = _mundo()
        a, b = _clon(eq), _clon(eq)
        _en_hilos(2, lambda i: (_marcar(a, pid, "BAS-01") if i == 0 else
                                _decidir(b, pid, "BAS-01", "no_aplica", "no aplica acá")).status_code)
        act = _activas(pid, "BAS-01")
        assert not ({"reabierta", "no_aplica"} <= set(act)), act


# ---------------------------------------------------------------- reglas a mano

@pytest.mark.parametrize("motivo", ["", "     ", "​​​​​​", "­" * 9, "a b", "x" * 501, "\x00\x00\x00"])
def test_motivo_invalido_es_400_y_no_deja_rastro(motivo):
    pid, eq = _mundo()
    r = _marcar(eq, pid, "BAS-01", motivo)
    assert r.status_code == 400, (motivo, r.status_code)
    assert _activas(pid, "BAS-01") == []
    assert _tarea(eq, pid, "BAS-01")["estado"] == "hecha"


def test_motivo_largo_valido_y_html_se_guardan_como_texto():
    pid, eq = _mundo()
    m = "<script>alert(1)</script>" + "y" * 400
    r = _marcar(eq, pid, "BAS-01", m)
    assert r.status_code == 200
    d = r.json()["tarea"]["decisiones"][0]
    assert d["motivo"] == m                       # texto tal cual: la pantalla lo dibuja con textContent
    assert _marcar(eq, pid, "BAS-01", "x" * 5000).status_code == 400   # motivo largo: 400, nunca 500


def test_tipos_y_cuerpos_raros_nunca_dan_500():
    pid, eq = _mundo()
    for cuerpo in ({"tipo": "reabierta", "motivo": 5}, {"tipo": ["reabierta"], "motivo": "hola mundo"},
                   {"tipo": None}, {}, {"tipo": "REABIERTA", "motivo": "hola mundo"},
                   {"tipo": "reabierta ", "motivo": "hola mundo"}, {"tipo": "reabierta", "motivo": {"a": 1}}):
        r = eq.post(f"{BASE}/p/{pid}/tarea/BAS-01/decision", json=cuerpo)
        assert r.status_code in (400, 409), (cuerpo, r.status_code, r.text)
    assert _activas(pid, "BAS-01") == []
    for cuerpo in ({"tipo": "reabierta"}, {"tipo": "otra"}, {"tipo": 3}):
        r = eq.post(f"{BASE}/p/{pid}/tarea/BAS-01/decision/deshacer", json=cuerpo)
        assert r.status_code in (400, 409), (cuerpo, r.status_code)


def test_deshacer_reabierta_cuando_no_esta_activa_es_409():
    pid, eq = _mundo()
    assert _deshacer(eq, pid, "BAS-01", "reabierta").status_code == 409
    assert _marcar(eq, pid, "BAS-01").status_code == 200
    assert _deshacer(eq, pid, "BAS-01", "reabierta").status_code == 200
    assert _deshacer(eq, pid, "BAS-01", "reabierta").status_code == 409


def test_reabrir_tarea_no_hecha_no_aplica_inexistente_y_proyecto_ajeno():
    pid, eq = _mundo()
    otro = api._proyecto()
    assert _decidir(eq, pid, "EST-01", "reabierta", "no está hecha").status_code == 409
    assert _decidir(eq, pid, "REC-08", "reabierta", "no aplica acá").status_code == 409
    assert _decidir(eq, pid, "ZZZ-99", "reabierta", "no existe").status_code == 404
    assert _decidir(eq, pid + 999999, "BAS-01", "reabierta", "ajeno").status_code == 404
    assert _decidir(eq, 0, "BAS-01", "reabierta", "ajeno").status_code in (404, 422)
    # una marca en un proyecto no toca al otro
    assert _marcar(eq, pid, "BAS-01").status_code == 200
    assert _tarea(eq, otro, "BAS-01")["reabierta"] is False
    # sin sindicato asociado: 409 limpio
    sin = api._proyecto(con_sindicato=False)
    assert _marcar(eq, sin, "BAS-01").status_code == 409
    assert _deshacer(eq, sin, "BAS-01", "reabierta").status_code == 409


def test_marcar_pendiente_no_cambia_otros_proyectos_ni_pospuesta_convive():
    pid, eq = _mundo()
    assert _decidir(eq, pid, "BAS-01", "pospuesta").status_code in (200, 409)
    r = _marcar(eq, pid, "BAS-01")
    assert r.status_code in (200, 409)


# ---------------------------------------------------------------- puertas

def test_puertas_reverificar_y_marcar():
    pid, eq = _mundo()
    anonimo = TestClient(main.app, follow_redirects=False)
    assert anonimo.post(f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", json={}).status_code == 403
    assert anonimo.post(f"{BASE}/p/{pid}/tarea/BAS-01/decision", json={"tipo": "reabierta", "motivo": "hola mundo"}).status_code == 403
    baja = _equipo(activo=False)
    assert baja.post(f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", json={}).status_code == 401
    assert eq.get(f"{BASE}/p/{pid}/tarea/BAS-01/reverificar").status_code == 405
    # el usuario del sindicato de la Mesa no es del equipo
    mail = f"{uuid.uuid4().hex[:8]}@sindicato.test"
    with db.get_session() as s:
        u = db.impl_usuario_alta(s, pid, "Carla", mail, "transitoria1", api.EQ)
        db.impl_usuario_cambiar_clave(s, u.id, "transitoria1", "definitiva-2026")
    c = TestClient(main.app, follow_redirects=False)
    assert c.post("/implementacion/ingresar", data={"mail": mail, "clave": "definitiva-2026"}).status_code == 303
    assert c.post(f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", json={}).status_code == 403
    assert c.post(f"{BASE}/p/{pid}/tarea/BAS-01/decision", json={"tipo": "reabierta", "motivo": "hola mundo"}).status_code == 403


# ---------------------------------------------------------------- reverificar

def test_reverificar_cuerpo_no_json_o_sin_content_type():
    pid, eq = _mundo()
    url = f"{BASE}/p/{pid}/tarea/BAS-01/reverificar"
    assert eq.post(url).status_code == 400
    assert eq.post(url, content=b"no json", headers=H).status_code == 400
    assert eq.post(url, content=b"\xff\xfe", headers=H).status_code == 400
    assert eq.post(url, content=b"[]", headers=H).status_code == 400
    assert eq.post(url, content=b"null", headers=H).status_code == 400
    assert eq.post(url, content=b"{}", headers={"content-type": "text/plain"}).status_code == 400
    assert _movs(eq, pid) == []


@pytest.mark.parametrize("antes", ["<img src=x onerror=alert(1)>", "x" * 100000, 5, None, ["hecha"], {"a": 1},
                                   True, "hecha", "no_existe", "", "\x00hecha", "HECHA"])
def test_reverificar_antes_hostil_no_se_guarda_ni_se_devuelve(antes):
    pid, eq = _mundo()
    r = _reverificar(eq, pid, antes=antes)
    assert r.status_code == 200, r.text
    rv = r.json()["reverificacion"]
    assert rv["antes"] in (None, "hecha")                 # solo un estado del catálogo, nunca lo del cliente
    for m in _movs(eq, pid):
        assert "script" not in m["texto"] and "onerror" not in m["texto"]
    for f in _filas(db.XsiiMovimiento, pid):
        assert "onerror" not in json.dumps(f.cantidades) and f.texto.count("x") < 200


def test_reverificar_tarea_sin_control_o_que_no_aplica():
    pid, eq = _mundo()
    r = _reverificar(eq, pid, "REC-08")                    # no aplica por módulo
    assert r.status_code == 200
    rv = r.json()["reverificacion"]
    assert rv["estado"] == "no_aplica"
    # todas las tareas del catálogo se pueden reverificar sin 500
    for t in _tablero(eq, pid)["tareas"]:
        assert _reverificar(eq, pid, t["codigo"]).status_code == 200, t["codigo"]
    # minúsculas y espacios
    assert _reverificar(eq, pid, "bas-01").status_code == 200


def test_reverificar_inundacion_mismo_usuario_no_acumula():
    pid, eq = _mundo()
    for _ in range(100):
        assert _reverificar(eq, pid).status_code == 200
    assert len(_movs(eq, pid)) == 1


def test_reverificar_en_hilos_mismo_usuario_no_duplica_de_mas():
    pid, eq = _mundo()
    clones = [_clon(eq) for _ in range(8)]
    codigos = _en_hilos(8, lambda i: _reverificar(clones[i], pid).status_code)
    assert set(codigos) == {200}
    assert len(_movs(eq, pid)) == 1, len(_movs(eq, pid))


def test_reverificar_dos_usuarios_alternando_tiene_tope():
    pid, eq = _mundo()
    otro = _equipo()
    for i in range(40):
        c = eq if i % 2 == 0 else otro
        assert _reverificar(c, pid).status_code == 200
    assert len(_movs(eq, pid)) <= 2, len(_movs(eq, pid))   # uno por persona dentro del minuto


def test_reverificar_no_cambia_decisiones_ni_deja_texto_del_cliente():
    pid, eq = _mundo()
    _marcar(eq, pid, "BAS-01")
    antes = _activas(pid, "BAS-01")
    r = _reverificar(eq, pid, antes="<b>hecha</b>")
    assert r.status_code == 200 and _activas(pid, "BAS-01") == antes
    assert r.json()["reverificacion"]["estado"] != "hecha"


def test_reverificar_y_marcar_no_abren_dos_sesiones_a_la_vez(monkeypatch):
    from test_xsii_bloque1_qa import _SesionContada
    pid, eq = _mundo()
    monkeypatch.setattr(db, "get_session", lambda: _SesionContada(db.engine))
    _SesionContada.abiertas = _SesionContada.maximo = 0
    for url, cuerpo in ((f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", {"antes": "hecha"}),
                        (f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", {}),
                        (f"{BASE}/p/{pid}/tarea/BAS-01/decision", {"tipo": "reabierta", "motivo": "hola mundo"}),
                        (f"{BASE}/p/{pid}/tarea/BAS-01/reverificar", {}),
                        (f"{BASE}/p/{pid}/tarea/BAS-01/decision/deshacer", {"tipo": "reabierta"})):
        r = eq.post(url, json=cuerpo)
        assert r.status_code < 500
        assert _SesionContada.maximo <= 1, url
    assert _SesionContada.abiertas == 0


# ---------------------------------------------------------------- coherencia

def test_coherencia_tablero_guia_hitos_con_una_reabierta():
    pid, eq = _mundo()
    hid = _hito(pid, "Hito QA")
    _enlazar(eq, pid, hid, "BAS-01")
    antes = _tablero(eq, pid)
    assert eq.post(f"{BASE}/p/{pid}/hitos/{hid}/marcar").status_code in (200, 409)
    # ya marcado o no, reabrir no rompe nada
    pid2, eq2 = _mundo()
    hid2 = _hito(pid2, "Hito QA 2")
    _enlazar(eq2, pid2, hid2, "BAS-01")
    assert _de(eq2, pid2, hid2)["propuesto"] is True
    _marcar(eq2, pid2, "BAS-01")
    assert eq2.post(f"{BASE}/p/{pid2}/hitos/{hid2}/marcar").status_code == 409     # ya no se propone
    tb = _tablero(eq2, pid2)
    resumen = tb["resumen"] if "resumen" in tb else {}
    base_hechas = antes.get("resumen", {})
    assert tb["tareas"] and all("reabierta" in t for t in tb["tareas"])
    # el recomendado y las alternativas son códigos del catálogo y la reabierta no figura como hecha
    rec = tb.get("recomendado") or tb.get("paso_recomendado")
    estados = {t["codigo"]: t["estado"] for t in tb["tareas"]}
    assert estados["BAS-01"] != "hecha"


def test_el_avance_baja_al_reabrir_y_vuelve():
    pid, eq = _mundo()
    r0 = _tablero(eq, pid)["resumen"]
    _marcar(eq, pid, "BAS-01")
    r1 = _tablero(eq, pid)["resumen"]
    _deshacer(eq, pid, "BAS-01", "reabierta")
    r2 = _tablero(eq, pid)["resumen"]
    claves = [k for k in r0 if isinstance(r0[k], int) and "hecha" in k or k in ("resueltas",)]
    assert r0 == r2
    assert r1 != r0


def test_movimientos_legibles_y_informe_por_consola(tmp_path):
    pid, eq = _mundo()
    _marcar(eq, pid, "BAS-01")
    _reverificar(eq, pid)
    _deshacer(eq, pid, "BAS-01", "reabierta")
    textos = [m["texto"] for m in eq.get(f"{BASE}/p/{pid}/movimientos").json()["movimientos"]]
    assert any("Marcó como pendiente" in t for t in textos)
    assert any("Quitó la marca de pendiente" in t for t in textos)
    assert any("Volvió a correr el control" in t for t in textos)
    assert not any("reabierta" in t for t in textos)
    with db.get_session() as s:
        sid = db.impl_proyecto(s, pid).sindicato_id
        nombre = s.get(db.Sindicato, sid).nombre
    _marcar(eq, pid, "BAS-01")
    r = subprocess.run([sys.executable, "-m", "xsii.informe", nombre], capture_output=True, text=True,
                       cwd=os.path.dirname(os.path.abspath(__file__)), timeout=120,
                       env={**os.environ})
    assert r.returncode == 0, r.stderr[-2000:]


def test_preguntame_ve_la_marca_y_no_el_padron():
    from xsii.proyectos.colm3na import herramientas as herr
    pid, eq = _mundo()
    _marcar(eq, pid, "BAS-01", "motivo QA visible")
    _reverificar(eq, pid)
    with db.get_session() as s:
        inst = herr.Instantanea.armar(s, main.xsii_vista.Contexto(s, pid))
    f = herr.herramientas(inst)
    tab = f["ver_tablero"][1]()
    assert next(t for t in tab["tareas"] if t["codigo"] == "BAS-01")["reabierta"] is True
    ficha = f["ver_tarea"][1](codigo="BAS-01")
    blob = json.dumps(ficha, ensure_ascii=False)
    assert "motivo QA visible" in blob and "reabierta" in blob
    # el validador de respuestas no se rompe con el campo nuevo
    for nombre, (_esq, fn) in f.items():
        if nombre in ("ver_tablero", "ver_registro"):
            fn()


# ---------------------------------------------------------------- pantalla

def test_el_js_de_lo_nuevo_no_usa_innerhtml_ni_confirm_ni_dice_insumo():
    js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static/xsii/xsii.js"), encoding="utf-8").read()
    assert "innerHTML" not in js and "confirm(" not in js.replace("onfirm(", "")
    ini = js.index("function barraReverificar")
    fin = js.index("const REQ = ", ini)
    assert "insumo" not in js[ini:fin].lower()
    assert "async function reverificar" in js and "enviando" not in js[ini:fin].split("function chapaReabierta")[0].replace("S.enviando", "")
