"""Los usuarios iniciales de plataforma nacen sin clave utilizable.

Cubre: la semilla (sin clave y sin entrada por ninguna puerta), el control con
`ast` de que ningún hasheo recibe un texto literal, la migración de datos que
anula la clave sembrada que siga vigente y el script de primera clave.

Correr con: python -m pytest test_usuarios_iniciales.py -q
"""
import ast
import importlib.util
import os
import re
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

_RE_HASH_ESCRITO = re.compile(
    r"^(sha256\$\d+\$[0-9a-fA-F]+\$[0-9a-fA-F]+|[0-9a-fA-F]{16,64}\$[0-9a-fA-F]{64})$")
_METODOS_QUE_PROPAGAN = {"get", "format", "strip", "lower", "upper", "encode", "join"}


def _es_literal(n) -> bool:
    """Un valor escrito en el código: texto no vacío, f-string sin variables,
    suma de literales, o un contenedor literal que trae alguno adentro."""
    if isinstance(n, ast.Constant):
        return isinstance(n.value, str) and n.value != ""
    if isinstance(n, ast.JoinedStr):
        return not any(isinstance(v, ast.FormattedValue) for v in n.values)
    if isinstance(n, ast.BinOp):
        return _es_literal(n.left) and _es_literal(n.right)
    if isinstance(n, ast.Dict):
        return any(_es_literal(v) for v in n.values if v is not None)
    if isinstance(n, (ast.List, ast.Tuple, ast.Set)):
        return any(_es_literal(e) for e in n.elts)
    return False


def _nombres_de(n):
    return [x.id for x in ast.walk(n) if isinstance(x, ast.Name)]


def _hallazgos_de_clave_escrita(texto: str, nombre: str = "?"):
    """Dónde un texto escrito en el código llega a `hashear_clave` (directo, por
    una constante, un dict o lista literal, un alias o `getattr`) o un hash ya
    calculado está escrito como texto. Los usos legítimos (la clave que llega
    por parámetro, `secrets`, `""`) no cuentan."""
    arbol = ast.parse(texto)
    alias = {"hashear_clave"}
    for n in ast.walk(arbol):
        if isinstance(n, ast.ImportFrom):
            alias |= {a.asname for a in n.names if a.name == "hashear_clave" and a.asname}
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 \
                and isinstance(n.targets[0], ast.Name):
            v = n.value
            if (isinstance(v, ast.Attribute) and v.attr == "hashear_clave") or \
                    (isinstance(v, ast.Name) and v.id in alias):
                alias.add(n.targets[0].id)
    # Nombres que valen un literal. Se razona por ámbito: un `clave` literal de
    # un script no contamina el `clave` que otra función recibe por parámetro.
    def _del_ambito(raiz):
        pila = list(ast.iter_child_nodes(raiz))
        while pila:
            n = pila.pop()
            yield n
            if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                pila.extend(ast.iter_child_nodes(n))

    def _contaminados(raiz, base):
        vivos = set(base)
        if isinstance(raiz, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = raiz.args
            parametros = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs,
                                          *([a.vararg] if a.vararg else []),
                                          *([a.kwarg] if a.kwarg else [])]}
            vivos -= parametros                      # lo que llega por parámetro no es literal

        def _contaminado(n) -> bool:
            if _es_literal(n):
                return True
            if isinstance(n, ast.Name):
                return n.id in vivos
            if isinstance(n, ast.Attribute) and n.attr.isupper():
                return True                          # constante de otro módulo (db.SUPERADMINS_INICIALES)
            if isinstance(n, (ast.Subscript, ast.Attribute)):
                return _contaminado(n.value)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and n.func.attr in _METODOS_QUE_PROPAGAN:
                return _contaminado(n.func.value)
            if isinstance(n, ast.BinOp):
                return _contaminado(n.left) and _contaminado(n.right)
            return False

        for _ in range(6):
            antes = set(vivos)
            for n in _del_ambito(raiz):
                if isinstance(n, ast.Assign) and _contaminado(n.value):
                    for t in n.targets:
                        vivos.update(_nombres_de(t))
                elif isinstance(n, (ast.For, ast.comprehension)) and _contaminado(n.iter):
                    vivos.update(_nombres_de(n.target))
            if vivos == antes:
                break
        return vivos, _contaminado

    globales, _ = _contaminados(arbol, set())
    malas = []

    def _revisar(raiz, vivos, contaminado):
        for n in _del_ambito(raiz):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            es_hashear = (
                (isinstance(f, ast.Attribute) and f.attr == "hashear_clave")
                or (isinstance(f, ast.Name) and f.id in alias)
                or (isinstance(f, ast.Call) and isinstance(f.func, ast.Name) and f.func.id == "getattr"
                    and len(f.args) >= 2 and isinstance(f.args[1], ast.Constant)
                    and f.args[1].value == "hashear_clave"))
            if es_hashear and any(contaminado(a) for a in [*n.args, *[k.value for k in n.keywords]]):
                malas.append(f"{nombre}:{n.lineno}")

    _vivos, _cont = _contaminados(arbol, set())
    _revisar(arbol, _vivos, _cont)
    for fn in ast.walk(arbol):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            v, c = _contaminados(fn, globales)
            _revisar(fn, v, c)

    for n in ast.walk(arbol):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) \
                and _RE_HASH_ESCRITO.match(n.value):
            malas.append(f"{nombre}:{n.lineno} (hash escrito)")
    return sorted(set(malas))


def _llamadas_a_hashear_con_literal(ruta: Path):
    return _hallazgos_de_clave_escrita(ruta.read_text(encoding="utf-8"), ruta.name)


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


def test_una_sesion_abierta_no_puede_completar_la_cuenta_si_ya_no_hay_clave_vigente():
    """Quien tenía la sesión abierta cuando su clave dejó de valer no elige una
    nueva desde esa sesión: se le cierra y vuelve al ingreso."""
    _limpiar()
    with db.get_session() as s:
        s.add(UsuarioPlataforma(
            usuario="pendiente", nombre="P", clave_hash=auth.hashear_clave("transitoria-de-prueba-1"),
            rol="superadmin", activo=True, debe_cambiar_clave=True, clave_vence=None,
            debe_completar_datos=True, creado_en="2026-01-01 00:00", creado_por="semilla"))
        s.commit()
    c = TestClient(main.app, follow_redirects=False)
    r = c.post("/plataforma/login", data={"usuario": "pendiente", "clave": "transitoria-de-prueba-1"})
    assert r.status_code == 303 and r.headers["location"] == "/plataforma/completar"
    # La clave deja de valer con la sesión ya abierta.
    with db.get_session() as s:
        u = s.exec(select(UsuarioPlataforma).where(UsuarioPlataforma.usuario == "pendiente")).one()
        u.clave_hash = ""
        s.add(u); s.commit()
    r = c.get("/plataforma/completar")
    assert r.status_code == 303 and r.headers["location"] == "/plataforma"
    # Con la cookie de la sesión vieja, el POST tampoco fija una clave.
    c3 = TestClient(main.app, follow_redirects=False)
    with db.get_session() as s:
        u = s.exec(select(UsuarioPlataforma).where(UsuarioPlataforma.usuario == "pendiente")).one()
        u.clave_hash = auth.hashear_clave("transitoria-de-prueba-2"); s.add(u); s.commit()
    c3.post("/plataforma/login", data={"usuario": "pendiente", "clave": "transitoria-de-prueba-2"})
    with db.get_session() as s:
        u = s.exec(select(UsuarioPlataforma).where(UsuarioPlataforma.usuario == "pendiente")).one()
        u.clave_hash = ""; s.add(u); s.commit()
    r = c3.post("/plataforma/completar", data={
        "clave_nueva": "una-clave-nueva-larga-9", "clave_repetir": "una-clave-nueva-larga-9",
        "cuil": "20111111112", "dni": "11111111", "email": "p@example.com",
        "direccion": "x", "telefono": "1"})
    assert r.status_code == 303 and r.headers["location"] == "/plataforma"
    with db.get_session() as s:
        u = s.exec(select(UsuarioPlataforma).where(UsuarioPlataforma.usuario == "pendiente")).one()
        assert u.clave_hash == "" and u.debe_cambiar_clave is True
