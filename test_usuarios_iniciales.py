"""Los usuarios iniciales de plataforma nacen sin clave utilizable.

Cubre: la semilla (sin clave y sin entrada por ninguna puerta), el control con
`ast` de que ningún hasheo recibe un texto literal, la migración de datos que
anula la clave sembrada que siga vigente y el script de primera clave.

Correr con: python -m pytest test_usuarios_iniciales.py -q
"""
import ast
import importlib.util
import os
from pathlib import Path

os.environ.setdefault("PLATAFORMA_PASSWORD", "x")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import select

import auth
import clave_inicial_plataforma as script
import db
import main
from db import LogPlataforma, UsuarioPlataforma

RAIZ = Path(__file__).resolve().parent


def _limpiar():
    with db.get_session() as s:
        for u in s.exec(select(UsuarioPlataforma)).all():
            s.delete(u)
        for l in s.exec(select(LogPlataforma)).all():
            s.delete(l)
        s.commit()


def _usuario(nombre, **campos):
    base = dict(usuario=nombre, nombre=nombre, clave_hash="", rol="superadmin",
                activo=True, debe_cambiar_clave=True, clave_vence=None,
                debe_completar_datos=True, creado_en="2026-01-01 00:00",
                creado_por="semilla")
    base.update(campos)
    with db.get_session() as s:
        s.add(UsuarioPlataforma(**base))
        s.commit()


# ---------------------------------------------------------------- la semilla

def test_los_iniciales_no_traen_clave_en_el_codigo():
    for fila in db.SUPERADMINS_INICIALES:
        assert set(fila) == {"usuario", "nombre"}


def test_los_iniciales_nacen_sin_clave_y_no_entran_por_ninguna_puerta():
    _limpiar()
    assert db.sembrar_superadmins_iniciales() == 2
    for u in db.SUPERADMINS_INICIALES:
        assert db.usuario_plataforma_por_usuario(u["usuario"]).clave_hash == ""
    assert auth.verificar_clave("", "") is False
    assert auth.verificar_clave("cualquiera", "") is False
    c = TestClient(main.app)
    for ruta in ("/plataforma/login", "/entornos/login"):
        for clave in ("", " ", "   ", "cualquiera", "admin"):
            r = c.post(ruta, data={"usuario": "snavello", "clave": clave},
                       follow_redirects=False)
            assert not c.cookies.get(main.COOKIE_PLATAFORMA), (ruta, clave)
            loc = r.headers.get("location", "")
            assert "/completar" not in loc and "/inicio" not in loc, (ruta, clave, loc)


def test_un_superadmin_puede_restablecer_la_clave_de_un_usuario_sin_clave():
    _limpiar()
    db.sembrar_superadmins_iniciales()
    ars = db.usuario_plataforma_por_usuario("arsantagati")
    db.resetear_clave_plataforma(ars.id, auth.hashear_clave("transitoria-de-prueba"))
    fila = db.usuario_plataforma_por_usuario("arsantagati")
    assert auth.verificar_clave("transitoria-de-prueba", fila.clave_hash)
    assert fila.debe_cambiar_clave and fila.clave_vence


# ---------------------------------------------------- control con ast

def _llamadas_a_hashear_con_literal(ruta: Path):
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    malas = []
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Call):
            continue
        f = nodo.func
        nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        if nombre != "hashear_clave" or not nodo.args:
            continue
        arg = nodo.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            malas.append(f"{ruta.name}:{nodo.lineno}")
    return malas


def test_ningun_hasheo_recibe_una_clave_escrita_en_el_codigo():
    archivos = [RAIZ / "db.py", RAIZ / "main.py", RAIZ / "auth.py",
                *sorted((RAIZ / "migrations" / "versions").glob("*.py"))]
    malas = [m for a in archivos for m in _llamadas_a_hashear_con_literal(a)]
    assert not malas, f"hasheo de un texto literal en: {malas}"


# ------------------------------------------------------- la migración

def _cargar_migracion():
    ruta = RAIZ / "migrations" / "versions" / "a8c1e5d3b7f9_anular_clave_sembrada_plataforma.py"
    spec = importlib.util.spec_from_file_location("mig_anular_sembrada", ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _correr_migracion():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    mod = _cargar_migracion()
    with db.engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()


def _hash_de(nombre):
    return db.usuario_plataforma_por_usuario(nombre).clave_hash


def test_la_migracion_anula_solo_la_clave_sembrada_vigente():
    _limpiar()
    h = auth.hashear_clave("una-clave-cualquiera-1")
    _usuario("sembrada", clave_hash=h)                                    # vigente: se anula
    _usuario("ya_eligio", clave_hash=h, debe_cambiar_clave=False)         # eligió la suya
    _usuario("transitoria", clave_hash=h, clave_vence="2099-01-01 00:00") # reseteo con fecha
    _usuario("creado_por_otro", clave_hash=h, creado_por="snavello")      # alta de un superadmin
    _usuario("sin_clave", clave_hash="")                                  # ya vacío

    _correr_migracion()
    assert _hash_de("sembrada") == ""
    for n in ("ya_eligio", "transitoria", "creado_por_otro"):
        assert _hash_de(n) == h, n
    assert _hash_de("sin_clave") == ""

    _correr_migracion()                                                   # idempotente
    assert _hash_de("sembrada") == ""
    assert _hash_de("ya_eligio") == h


# --------------------------------------------------------- el script

def test_el_ensayo_no_escribe_nada():
    _limpiar()
    db.sembrar_superadmins_iniciales()
    clave, msg = script.aplicar("snavello", "", False)
    assert clave is None and "Ensayo" in msg
    assert _hash_de("snavello") == ""
    with db.get_session() as s:
        assert not s.exec(select(LogPlataforma)).all()


def test_con_si_deja_clave_vencimiento_y_bitacora(capsys):
    _limpiar()
    db.sembrar_superadmins_iniciales()
    assert script.main(["snavello", "--si", "--quien", "SDN"]) == 0
    salida = capsys.readouterr().out.strip().splitlines()
    clave = salida[-1]
    assert len(clave) >= 16
    fila = db.usuario_plataforma_por_usuario("snavello")
    assert auth.verificar_clave(clave, fila.clave_hash)
    assert fila.debe_cambiar_clave and fila.clave_vence
    with db.get_session() as s:
        logs = s.exec(select(LogPlataforma)).all()
    assert len(logs) == 1 and logs[0].objetivo == "snavello" and logs[0].usuario == "consola"
    assert all(clave not in (l.detalle + l.objetivo + l.usuario) for l in logs)
    # entra y lo obliga a elegir la suya
    c = TestClient(main.app)
    r = c.post("/plataforma/login", data={"usuario": "snavello", "clave": clave},
               follow_redirects=False)
    assert r.headers["location"] == "/plataforma/completar"


def test_usuario_inexistente_o_inactivo_da_error(capsys):
    _limpiar()
    db.sembrar_superadmins_iniciales()
    assert script.main(["nadie", "--si", "--quien", "SDN"]) == 1
    u = db.usuario_plataforma_por_usuario("arsantagati")
    db.set_activo_usuario_plataforma(u.id, False)
    assert script.main(["arsantagati", "--si", "--quien", "SDN"]) == 1
    assert "inactivo" in capsys.readouterr().err
    assert _hash_de("arsantagati") == ""


def test_con_si_exige_quien():
    _limpiar()
    db.sembrar_superadmins_iniciales()
    with pytest.raises(ValueError):
        script.aplicar("snavello", "  ", True)
    assert _hash_de("snavello") == ""
