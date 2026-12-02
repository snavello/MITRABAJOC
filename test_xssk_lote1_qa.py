"""QA del primer lote de correcciones: asistente de trámites sin herramienta
forzada, cookies seguras por entorno, claves del Laboratorio, y los controles
de huellas de librerías y skills copiadas.

Correr con: python -m pytest test_xssk_lote1_qa.py -q
"""
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace as NS

os.environ["ENTORNO"] = "pruebas"   # antes de importar main: se lee al importar
os.environ["PIN_ENTORNOS"] = "13572468"

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

import asistente_tramites_ia as ia
import auth
import db
import entorno
import main
import recursos
import test_skills_terceros as tst
import test_tool_choice as ttc
import test_vendoreados as tv

db.crear_tablas()
RAIZ = Path(__file__).parent
API_LAB = main.API_LABORATORIO


# ---------- Asistente de trámites: la herramienta no se fuerza ----------
class _Cliente:
    def __init__(self, respuesta):
        self.messages = NS(create=lambda **kw: respuesta)


def _resp(*bloques, stop="end_turn"):
    return NS(content=list(bloques), stop_reason=stop, usage=NS(input_tokens=10, output_tokens=5))


_TEXTO = NS(type="text", text="no sé")


def _herr(entrada):
    return NS(type="tool_use", id="t", name="proponer_tramite", input=entrada)


RELATO = "En La Bancaria queremos un kit escolar para los hijos de los afiliados"


@pytest.fixture(autouse=True)
def _sin_cliente():
    ia.usar_cliente(None)
    yield
    ia.usar_cliente(None)


@pytest.mark.parametrize("respuesta", [
    _resp(_TEXTO), _resp(), NS(content=None, stop_reason="end_turn", usage=NS(input_tokens=1, output_tokens=1)),
    _resp(_herr({}), stop="max_tokens"), _resp(_herr({"nombre": "Kit"}), stop="max_tokens"),
    _resp(_herr(None)),
])
def test_sin_propuesta_utilizable_falla_con_el_uso_adentro(respuesta):
    ia.usar_cliente(_Cliente(respuesta))
    with pytest.raises(ia.ErrorModelo) as e:
        ia.entender(RELATO, "claude-sonnet-5-5")
    assert e.value.uso and e.value.uso["tokens_entrada"] >= 1


def test_texto_mas_herramienta_y_dos_herramientas_usan_la_primera():
    ia.usar_cliente(_Cliente(_resp(_TEXTO, _herr({"nombre": "Kit escolar"}))))
    p, _ = ia.entender(RELATO, "claude-sonnet-5-5")
    assert "Kit" in p["nombre"]
    ia.usar_cliente(_Cliente(_resp(_herr({"nombre": "Primero"}), _herr({"nombre": "Segundo"}))))
    p, _ = ia.entender(RELATO, "claude-sonnet-5-5")
    assert p["nombre"] == "Primero"


def _plataforma(usuario="snavello"):
    c = TestClient(main.app)
    c.cookies.set(recursos.COOKIE_PASE, recursos.crear_pase())
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"], auth.crear_sesion("plataforma", id_usuario=1, ident=usuario))
    return c


def test_respuesta_sin_propuesta_da_502_y_queda_registrado_el_gasto():
    ia.usar_cliente(_Cliente(_resp(_TEXTO)))
    with Session(db.engine) as s:
        antes = len(s.exec(select(db.UsoIA)).all())
    r = _plataforma().post(main.API_ASISTENTE + "/entender", json={"relato": RELATO})
    assert r.status_code == 502
    with Session(db.engine) as s:
        assert len(s.exec(select(db.UsoIA)).all()) == antes + 1


@pytest.mark.parametrize("fuente", [
    'c.create(tool_choice={"type": "any"})',
    'c.create(tool_choice={"type": "tool", "name": "x"})',
    'c.create(tool_choice=dict(type="any"))',
    'tc = {"type": "tool", "name": "x"}\nc.create(tool_choice=tc)',
    'extra = {"tools": t, "tool_choice": {"type": "any"}}\nc.create(**extra)',
    'extra = {}\nextra["tool_choice"] = {"type": "any"}\nc.create(**extra)',
])
def test_el_control_de_herramienta_forzada_ve_las_formas_realistas(fuente):
    assert ttc.forzados_en_fuente(fuente)


# ---------- Cookies seguras por entorno ----------
@pytest.mark.parametrize("entorno_,variable,esperado", [
    ("pruebas", None, True), ("pruebas", "", True), ("pruebas", "0", True), ("pruebas", "true", True),
    ("pruebas", "1", False), ("pruebas", " 1 ", False),
    ("demo", "1", True), ("prod", "1", True), ("demo", None, True),
    ("local", None, False), ("", None, False),
])
def test_cookies_seguras_segun_entorno_y_variable_del_arnes(entorno_, variable, esperado):
    assert entorno.cookies_seguras(entorno_, variable if variable is not None else "") is esperado


def test_un_entorno_mal_escrito_se_normaliza_antes_de_decidir():
    for crudo, esperado in [("PRUEBAS", "pruebas"), ("  Demo ", "demo"), ("produccion", ""), ("", "")]:
        assert entorno.normalizar(crudo) == esperado


def test_ninguna_cookie_se_pone_fuera_del_helper_comun():
    import ast
    malos = []
    for p in RAIZ.glob("**/*.py"):
        rel = p.relative_to(RAIZ)
        if any(x.startswith(".") or x in ("e2e", "carga", "node_modules") for x in rel.parts) \
                or rel.name.startswith("test_") or rel.name == "conftest.py":
            continue
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "set_cookie":
                if not (rel.name == "main.py" and n.lineno < 200):
                    malos.append(f"{rel}:{n.lineno}")
    assert not malos, malos


def test_ingreso_completo_en_pruebas_sin_la_variable_del_arnes():
    """Subproceso con ENTORNO=pruebas y sin COOKIES_HTTP_EN_PRUEBAS, por HTTPS:
    la cookie vuelve Secure y el pedido siguiente sigue autenticado."""
    codigo = textwrap.dedent("""
        import os
        os.environ["ENTORNO"] = "pruebas"
        os.environ.pop("COOKIES_HTTP_EN_PRUEBAS", None)
        import db, main
        db.crear_tablas()
        from fastapi.testclient import TestClient
        c = TestClient(main.app, base_url="https://testserver")
        r = c.post("/plataforma/login", data={"usuario": "20000000000", "clave": os.environ["PLATAFORMA_PASSWORD"]},
                   follow_redirects=False)
        assert r.status_code == 303, r.status_code
        sc = r.headers.get_list("set-cookie")
        assert sc and all("Secure" in x and "HttpOnly" in x for x in sc), sc
        assert "strict-transport-security" in {k.lower() for k in r.headers}
        r2 = c.get("/plataforma/fotos-tema", follow_redirects=False)
        assert r2.status_code == 200, r2.status_code
        # y por HTTP plano la cookie no vuelve: el cliente no la reenvía
        c2 = TestClient(main.app, base_url="http://testserver")
        c2.post("/plataforma/login", data={"usuario": "20000000000", "clave": os.environ["PLATAFORMA_PASSWORD"]},
                follow_redirects=False)
        assert c2.get("/plataforma/fotos-tema", follow_redirects=False).status_code != 200
        print("ok")
    """)
    env = {k: v for k, v in os.environ.items() if k != "COOKIES_HTTP_EN_PRUEBAS"}
    env["LOGIN_GENERICO"] = "1"
    out = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, env=env,
                         timeout=180, cwd=str(RAIZ))
    assert out.returncode == 0 and "ok" in out.stdout, (out.stdout + out.stderr)[-1200:]


# ---------- Claves del Laboratorio ----------
def _clave(c):
    return c.post(API_LAB + "/claves", json={"proveedor": "moonshot", "clave": "sk-qa-1234567890"})


@pytest.fixture
def _sin_clave(monkeypatch):
    monkeypatch.delenv("MOONSHOT_API_KEY", raising=False)
    db.set_clave_laboratorio("MOONSHOT_API_KEY", "")
    yield
    db.set_clave_laboratorio("MOONSHOT_API_KEY", "")


def test_guardar_clave_sin_pase_ni_sesion_o_con_otro_rol_no_escribe(_sin_clave):
    assert _clave(TestClient(main.app)).status_code == 403
    solo_pase = TestClient(main.app)
    solo_pase.cookies.set(recursos.COOKIE_PASE, recursos.crear_pase())
    assert _clave(solo_pase).status_code == 403
    for rol, cookie in (("sindicato", "sindicato"), ("trabajador", "trabajador")):
        c = TestClient(main.app)
        c.cookies.set(recursos.COOKIE_PASE, recursos.crear_pase())
        c.cookies.set(main.COOKIES_POR_ROL[cookie], auth.crear_sesion(rol, id_usuario=1, ident="20111111120"))
        assert _clave(c).status_code == 403, rol
    assert db.claves_laboratorio() == {}


def test_guardar_clave_con_el_usuario_generico_no_alcanza(_sin_clave):
    c = TestClient(main.app)
    c.cookies.set(recursos.COOKIE_PASE, recursos.crear_pase())
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"], auth.crear_sesion("plataforma"))
    assert _clave(c).status_code == 403 and db.claves_laboratorio() == {}


def test_la_bitacora_no_lleva_ni_un_fragmento_de_la_clave(_sin_clave):
    assert _clave(_plataforma()).status_code == 200
    _plataforma().post(API_LAB + "/claves", json={"proveedor": "moonshot", "clave": ""})
    with Session(db.engine) as s:
        filas = s.exec(select(db.LogPlataforma).where(db.LogPlataforma.accion == "laboratorio_clave")).all()
    assert filas
    for f in filas:
        assert "sk-qa" not in f"{f.detalle}{f.objetivo}{f.usuario}{f.ip}"


def test_el_catalogo_no_devuelve_la_clave_entera(_sin_clave):
    _clave(_plataforma())
    cuerpo = _plataforma().get(API_LAB + "/catalogo").text
    assert "sk-qa-1234567890" not in cuerpo


def test_la_pantalla_muestra_el_motivo_del_rechazo_al_guardar():
    html = (RAIZ / "templates" / "laboratorio_modelos.html").read_text(encoding="utf-8")
    assert "alert(d.detail" in html


# ---------- Librerías copiadas y skills: fail-closed ----------
@pytest.fixture
def vendor_copia(tmp_path, monkeypatch):
    raiz = tmp_path / "static"
    shutil.copytree(RAIZ / "static" / "vendor", raiz / "vendor")
    shutil.copy(RAIZ / "static" / "chart.umd.min.js", raiz / "chart.umd.min.js")
    monkeypatch.setattr(tv, "RAIZ", raiz)
    monkeypatch.setattr(tv, "FICHAS", sorted((raiz / "vendor").rglob("ORIGEN.md")))
    monkeypatch.setattr(tv, "EXTRA", [raiz / "chart.umd.min.js"])
    return raiz


def test_vendor_copia_intacta_pasa(vendor_copia):
    tv.test_todo_vendoreado_esta_anotado()
    tv.test_la_huella_coincide()


@pytest.mark.parametrize("nombre", ["nuevo.js", "LICENSE.js", "LICENSE.png", "licencia-falsa.js"])
def test_vendor_un_archivo_nuevo_sin_anotar_falla(vendor_copia, nombre):
    (vendor_copia / "vendor" / "leaflet" / nombre).write_text("alert(1)")
    with pytest.raises(AssertionError):
        tv.test_todo_vendoreado_esta_anotado()


def test_vendor_huella_cambiada_o_archivo_inexistente_falla(vendor_copia):
    with open(vendor_copia / "vendor" / "leaflet" / "leaflet.js", "ab") as f:
        f.write(b"\n//x")
    with pytest.raises(AssertionError):
        tv.test_la_huella_coincide()


def test_vendor_ficha_que_anota_un_archivo_inexistente_falla(vendor_copia):
    (vendor_copia / "vendor" / "leaflet" / "leaflet.css").unlink()
    with pytest.raises(AssertionError):
        tv.test_la_huella_coincide()


def test_vendor_el_extra_fuera_de_vendor_tambien_se_verifica(vendor_copia):
    with open(vendor_copia / "chart.umd.min.js", "ab") as f:
        f.write(b"\n//x")
    with pytest.raises(AssertionError):
        tv.test_la_huella_coincide()


@pytest.fixture
def claude_copia(tmp_path, monkeypatch):
    destino = tmp_path / ".claude"
    shutil.copytree(RAIZ / ".claude", destino, ignore=shutil.ignore_patterns("worktrees", "*.log"))
    monkeypatch.setattr(tst, "CLAUDE", destino)
    return destino


def test_skills_copia_intacta_pasa(claude_copia):
    tst.test_cada_archivo_de_las_skills_de_terceros_esta_anotado_y_coincide()


def test_skills_archivo_nuevo_cambiado_o_inexistente_falla(claude_copia):
    (claude_copia / "skills" / "frontend-design" / "extra.md").write_text("x")
    with pytest.raises(AssertionError):
        tst.test_cada_archivo_de_las_skills_de_terceros_esta_anotado_y_coincide()
    (claude_copia / "skills" / "frontend-design" / "extra.md").unlink()
    with open(claude_copia / "skills" / "emil-design-eng" / "SKILL.md", "ab") as f:
        f.write(b"\nx")
    with pytest.raises(AssertionError):
        tst.test_cada_archivo_de_las_skills_de_terceros_esta_anotado_y_coincide()


def test_skills_un_subagente_nuevo_de_impeccable_sin_anotar_falla(claude_copia):
    (claude_copia / "agents" / "impeccable-nuevo.md").write_text("x")
    with pytest.raises(AssertionError):
        tst.test_cada_archivo_de_las_skills_de_terceros_esta_anotado_y_coincide()


def test_en_render_la_marca_de_conexion_segura_va_siempre():
    """Corriendo en Render (variable RENDER en true) las cookies llevan la marca
    con cualquier ENTORNO, también vacío o mal escrito, y la variable del arnés
    no la apaga. Fuera de Render, un entorno desconocido queda como local."""
    import entorno
    for e in ("", "produccion", "local", "pruebas", "demo", "prod"):
        assert entorno.cookies_seguras(e, "1", "true") is True, e
        assert entorno.cookies_seguras(e, "", " TRUE ") is True, e
    assert entorno.cookies_seguras("", "", "") is False
    assert entorno.cookies_seguras("produccion", "", "false") is False
    assert entorno.cookies_seguras("pruebas", "1", "") is False
    assert entorno.cookies_seguras("pruebas", "", "") is True

