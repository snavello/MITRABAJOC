"""QA independiente de los usuarios iniciales de plataforma sin clave.

Fija: ninguna puerta acepta un hash vacío, el control con `ast` atrapa las
formas de escribir una clave en el código (y no da falsos positivos), la
migración respeta byte a byte lo que no le toca y el script corre como proceso
real sin dejar la clave en ningún otro lado.

Correr con: python -m pytest test_usuarios_iniciales_qa.py -q
"""
import ast
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("PLATAFORMA_PASSWORD", "x")

import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

import auth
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


def _hash_de(nombre):
    return db.usuario_plataforma_por_usuario(nombre).clave_hash


# ------------------------------------------------ verificar_clave sin hash

@pytest.mark.parametrize("hash_roto", ["", None, "x", "$", "$$", "pbkdf2$", "sha256$", "sha256$x$y$z",
                                       "sha256$300000$$", "sha256$-1$a$b", "a$b$c"])
@pytest.mark.parametrize("clave", ["", " ", "cualquiera", "x" * 5000], ids=["vacia", "espacio", "texto", "larga"])
def test_verificar_clave_con_hash_roto_nunca_acepta_ni_revienta(hash_roto, clave):
    assert auth.verificar_clave(clave, hash_roto) is False


# ------------------------------------------------ las puertas de ingreso

CLAVES_RARAS = ["", " ", "   ", "\t", "snavello", "SNAVELLO", "x" * 100_000, "0", "null", "None"]


@pytest.mark.parametrize("debe_cambiar", [True, False])
@pytest.mark.parametrize("ruta", ["/plataforma/login", "/entornos/login"])
def test_hash_vacio_no_abre_sesion_por_ninguna_puerta(ruta, debe_cambiar):
    _limpiar()
    _usuario("snavello", debe_cambiar_clave=debe_cambiar,
             debe_completar_datos=debe_cambiar)
    c = TestClient(main.app)
    for clave in CLAVES_RARAS:
        main._intentos_login.clear()
        r = c.post(ruta, data={"usuario": "snavello", "clave": clave}, follow_redirects=False)
        assert r.status_code in (303, 422), (ruta, clave[:10], r.status_code)
        assert not c.cookies.get(main.COOKIE_PLATAFORMA), (ruta, clave[:10])
        loc = r.headers.get("location", "")
        assert "/completar" not in loc and "/inicio" not in loc, (ruta, clave[:10], loc)
    # sin el campo clave: 422, nunca entra
    r = c.post(ruta, data={"usuario": "snavello"}, follow_redirects=False)
    assert r.status_code == 422 and not c.cookies.get(main.COOKIE_PLATAFORMA)


def test_ninguna_ruta_de_plataforma_se_abre_sin_sesion_con_hash_vacio():
    _limpiar()
    _usuario("snavello")
    c = TestClient(main.app)
    for ruta in ("/plataforma/completar", "/plataforma/usuarios"):
        r = c.get(ruta, follow_redirects=False)
        assert r.status_code in (303, 401, 403), (ruta, r.status_code)
        assert "plataforma_completar" not in r.text


# ------------------------------------------------ el control con ast

def _hallazgos(codigo: str):
    import test_usuarios_iniciales as t
    return t._hallazgos_de_clave_escrita(codigo, "x.py")


def test_el_control_atrapa_el_patron_viejo_de_la_semilla():
    viejo = (
        'SUPERADMINS = [{"usuario": "a", "nombre": "A", "clave": "algo"}]\n'
        'def sembrar():\n'
        '    for sa_ in SUPERADMINS:\n'
        '        x = hashear_clave(sa_["clave"])\n'
    )
    assert _hallazgos(viejo), "el control no ve el patrón del dict con la clave"


@pytest.mark.parametrize("codigo", [
    'hashear_clave("abc")',
    'auth.hashear_clave("abc")',
    'hashear_clave("a" "bc")',
    'hashear_clave("a" + "bc")',
    'hashear_clave(f"abc")',
    'X = "abc"\nhashear_clave(X)',
    'D = {"clave": "abc"}\nhashear_clave(D["clave"])',
    'L = ["abc"]\nhashear_clave(L[0])',
    'from auth import hashear_clave as h\nh("abc")',
    'import auth\ngetattr(auth, "hashear_clave")("abc")',
    'x = {"clave_hash": "sha256$300000$aa$bb"}',
    'UsuarioPlataforma(clave_hash="sha256$300000$aa$bb")',
    'x.clave_hash = "sha256$300000$aa$bb"',
    'hashear_clave(clave="abc")',
    'import db as _db\nfilas = [{"h": auth.hashear_clave(s["clave"])} for s in _db.SUPERADMINS_INICIALES]',
    'def f():\n    c = "abc"\n    return hashear_clave(c)',
    'h = auth.hashear_clave\nh("abc")',
])
def test_el_control_atrapa_las_formas_de_escribir_una_clave(codigo):
    assert _hallazgos(codigo), f"no atrapa: {codigo!r}"


@pytest.mark.parametrize("codigo", [
    'hashear_clave(clave)',
    'auth.hashear_clave(clave_nueva)',
    'hashear_clave(secrets.token_urlsafe(12))',
    'x = {"clave_hash": ""}',
    'UsuarioPlataforma(clave_hash="")',
    'x.clave_hash = ""',
    'x.clave_hash = hashear_clave(c)',
    'def f(clave_hash=""): pass',
    'def f(clave):\n    return hashear_clave(clave)',
    'clave = "x"\ndef f(clave):\n    return hashear_clave(clave)',
    'import os\nhashear_clave(os.environ["X"])',
    'for c in lista:\n    hashear_clave(c)',
    'ADMIN = ("u", "abc")\nx = ADMIN[0]',
])
def test_el_control_no_da_falsos_positivos(codigo):
    assert not _hallazgos(codigo), f"falso positivo: {codigo!r}"


# ------------------------------------------------ el script, como proceso real

def _correr(args, entorno_extra=None, **kw):
    env = {**os.environ, "DATABASE_URL": str(db.engine.url.render_as_string(hide_password=False)),
           **(entorno_extra or {})}
    return subprocess.run([sys.executable, "clave_inicial_plataforma.py", *args], cwd=RAIZ,
                          env=env, capture_output=True, text=True, timeout=120, **kw)


def _fila_completa(nombre):
    f = db.usuario_plataforma_por_usuario(nombre)
    return (f.clave_hash, f.debe_cambiar_clave, f.clave_vence, f.activo)


def test_script_ensayo_como_proceso_no_escribe():
    _limpiar()
    _usuario("snavello")
    antes = _fila_completa("snavello")
    r = _correr(["snavello"])
    assert r.returncode == 0 and "Ensayo" in r.stdout
    assert _fila_completa("snavello") == antes
    with db.get_session() as s:
        assert not s.exec(select(LogPlataforma)).all()


def test_script_aplicar_como_proceso_la_clave_sale_una_vez_y_sirve_en_las_dos_puertas():
    _limpiar()
    _usuario("snavello")
    r = _correr(["snavello", "--si", "--quien", "QA"])
    assert r.returncode == 0, r.stderr
    clave = r.stdout.strip().splitlines()[-1]
    assert r.stdout.count(clave) == 1 and clave not in r.stderr and len(clave) == 20
    f = db.usuario_plataforma_por_usuario("snavello")
    assert auth.verificar_clave(clave, f.clave_hash)
    assert f.debe_cambiar_clave and f.clave_vence and f.clave_vence > "2026"
    with db.get_session() as s:
        logs = s.exec(select(LogPlataforma)).all()
    assert len(logs) == 1 and "QA" in logs[0].detalle
    assert all(clave not in (l.detalle or "") + (l.objetivo or "") + (l.usuario or "") + (l.ip or "")
               for l in logs)
    for ruta in ("/plataforma/login", "/entornos/login"):
        main._intentos_login.clear()
        c = TestClient(main.app)
        resp = c.post(ruta, data={"usuario": "snavello", "clave": clave}, follow_redirects=False)
        assert resp.headers["location"] == "/plataforma/completar", (ruta, resp.headers)
        assert c.cookies.get(main.COOKIE_PLATAFORMA)
    # cumple el cambio obligatorio y entra
    base = {"clave_nueva": "claveLarga2026!", "clave_repetir": "claveLarga2026!",
            "cuil": "20-31000111-3", "dni": "31000111", "email": "qa@example.com",
            "direccion": "x", "telefono": "1"}
    resp = c.post("/plataforma/completar", data=base, follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"] == "/plataforma/inicio"
    assert c.get("/plataforma/inicio", follow_redirects=False).status_code == 200
    assert not auth.verificar_clave(clave, _hash_de("snavello"))


def test_script_dos_veces_la_primera_clave_deja_de_servir():
    _limpiar()
    _usuario("snavello")
    c1 = _correr(["snavello", "--si", "--quien", "QA"]).stdout.strip().splitlines()[-1]
    c2 = _correr(["snavello", "--si", "--quien", "QA"]).stdout.strip().splitlines()[-1]
    assert c1 != c2
    h = _hash_de("snavello")
    assert auth.verificar_clave(c2, h) and not auth.verificar_clave(c1, h)


def test_script_nombre_con_mayusculas_y_espacios():
    _limpiar()
    _usuario("snavello")
    r = _correr(["  SNavello "])
    assert r.returncode == 0 and "snavello" in r.stdout


@pytest.mark.parametrize("args,texto", [
    (["nadie", "--si", "--quien", "QA"], "No existe"),
    (["snavello", "--si"], "--quien"),
    (["snavello", "--si", "--quien", ""], "--quien"),
    (["snavello", "--si", "--quien", "   "], "--quien"),
    (["snavello", "--si", "--quien", "\n"], "--quien"),
    (["", "--si", "--quien", "QA"], "No existe"),
])
def test_script_errores_no_escriben_y_salen_con_codigo_1(args, texto):
    _limpiar()
    _usuario("snavello")
    antes = _fila_completa("snavello")
    r = _correr(args)
    assert r.returncode == 1 and texto in r.stderr and not r.stdout.strip()
    assert "Traceback" not in r.stderr
    assert _fila_completa("snavello") == antes


def test_script_usuario_inactivo():
    _limpiar()
    _usuario("snavello", activo=False)
    r = _correr(["snavello", "--si", "--quien", "QA"])
    assert r.returncode == 1 and "inactivo" in r.stderr
    assert _hash_de("snavello") == ""


@pytest.mark.parametrize("entorno", ["demo", "prod", "pruebas", "local"])
def test_script_corre_igual_en_cada_entorno(entorno):
    _limpiar()
    _usuario("snavello")
    r = _correr(["snavello"], {"ENTORNO": entorno})
    assert r.returncode == 0, (entorno, r.stderr[-500:])


def test_quien_con_saltos_de_linea_no_rompe_la_bitacora():
    _limpiar()
    _usuario("snavello")
    r = _correr(["snavello", "--si", "--quien", "Ana\nOtra línea falsa"])
    assert r.returncode == 0
    with db.get_session() as s:
        logs = s.exec(select(LogPlataforma)).all()
    assert len(logs) == 1 and "\n" not in logs[0].detalle


def test_importar_el_script_no_ejecuta_nada():
    _limpiar()
    _usuario("snavello")
    antes = _fila_completa("snavello")
    r = subprocess.run([sys.executable, "-c", "import clave_inicial_plataforma"], cwd=RAIZ,
                       env={**os.environ, "DATABASE_URL": str(db.engine.url.render_as_string(hide_password=False))},
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    assert _fila_completa("snavello") == antes


def test_el_ensayo_avisa_cuando_el_usuario_ya_tiene_clave():
    import clave_inicial_plataforma as script
    _limpiar()
    _usuario("snavello")
    _usuario("conclave", clave_hash=auth.hashear_clave("una-clave-de-prueba-1"))
    assert "ya tiene una clave" not in script.aplicar("snavello", "", False)[1]
    assert "ya tiene una clave" in script.aplicar("conclave", "", False)[1]
