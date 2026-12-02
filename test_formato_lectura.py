"""Un archivo que no es una foto JPG, PNG o WEBP ni un PDF se rechaza antes de
cualquier otro trabajo y nunca sale hacia la IA (E-IMAGEN-02). El tipo se decide
por el CONTENIDO, no por el tipo que declara el cliente. Rige en los tres modos
del enmascarado y con la IA simulada.

Cada ruta que manda un documento a un modelo se prueba con el cliente de la IA
simulado y contando llamadas: un formato no admitido da el error propio y cero
llamadas; uno admitido sigue andando y el tipo de medio que recibe la IA sale
del contenido.

Correr con: python -m pytest test_formato_lectura.py -q
"""
import ast
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

os.environ["ENTORNO"] = "pruebas"
os.environ["PIN_ENTORNOS"] = "13572468"
os.environ["PLATAFORMA_PASSWORD"] = "test-plataforma"

import pytest
from fastapi.testclient import TestClient

import auth
import db
import documentos_muestra as M
import extractor
import imagenes
import laboratorio_modelos as lab
import main
from errores import ErrorApp
from modulos import MODULOS_INICIALES

db.crear_tablas()
CUIL = "20111111119"
with db.get_session() as s:
    sind = db.Sindicato(nombre="Formato Lectura", slug="formato-lectura", modulos_habilitados=list(MODULOS_INICIALES))
    s.add(sind)
    s.commit()
    s.refresh(sind)
    SID = sind.id
    s.add(db.Trabajador(sindicato_id=SID, cuil=CUIL, activo=True, registrado=True))
    db.guardar_datos_personales(s, CUIL, nombre="Juan")
    s.add(db.UsuarioSindicato(sindicato_id=SID, usuario="20111111110", nombre="Admin",
                              clave_hash=auth.hashear_clave("clave-test"), debe_cambiar_clave=False,
                              es_super_admin=True))
    s.commit()

RECIBO = {"formato": "clasico", "confianza": "alta", "empleado": {"cuil": CUIL},
          "empleador": {"nombre": "X", "cuit": None}, "periodo": "2026-08", "lineas": [], "totales_impresos": {}}
APORTES = {"cuil": CUIL, "meses": [], "confianza": "alta"}

MODOS = ["apagado", "sombra", "activo"]
DECLARADOS = ["image/png", "image/jpeg", "application/pdf"]


def _trabajador():
    c = TestClient(main.app)
    c.cookies.set(main.COOKIE_TRABAJADOR, auth.crear_sesion("trabajador", sindicato_id=SID, ident=CUIL))
    return c


def _panel():
    c = TestClient(main.app)
    assert c.post("/admin/login", data={"usuario": "20111111110", "clave": "clave-test"}).status_code in (200, 303)
    return c


def _plataforma():
    c = TestClient(main.app)
    c.cookies.set(main.COOKIES_POR_ROL["plataforma"], auth.crear_sesion("plataforma", id_usuario=1, ident="snavello"))
    return c


class IA:
    """Cliente de la IA simulado: cuenta llamadas y guarda el tipo de medio."""

    def __init__(self, datos=None):
        self.llamadas, self.medios = 0, []
        self.datos = datos if datos is not None else RECIBO
        self.messages = self

    def create(self, **kw):
        self.llamadas += 1
        for m in kw["messages"]:
            for parte in m["content"]:
                if parte.get("type") == "image":
                    self.medios.append(parte["source"]["media_type"])
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(self.datos))],
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))


@pytest.fixture
def ia(monkeypatch, pdf_dibujable):
    monkeypatch.delenv("MOCK_EXTRACTOR", raising=False)
    falsa = IA()
    monkeypatch.setattr(extractor, "client", falsa)
    monkeypatch.setattr(db, "registrar_enmascarado", lambda *a, **k: None)
    return falsa


def _no_admitidos():
    return list(M.no_admitidos().items())


def _con_cada_declarado():
    return [(n, d, ct) for n, d in _no_admitidos() for ct in DECLARADOS]


# ---------------------------------------------------------------- la función
def test_el_tipo_sale_del_contenido():
    assert imagenes.tipo_de_documento(M.jpeg()) == "jpeg"
    assert imagenes.tipo_de_documento(M.png()) == "png"
    assert imagenes.tipo_de_documento(M.webp()) == "webp"
    assert imagenes.tipo_de_documento(M.pdf()) == "pdf"
    assert imagenes.tipo_de_documento(b"\n\n%PDF-1.4 resto") == "pdf"
    for nombre, datos in _no_admitidos():
        with pytest.raises(imagenes.FormatoNoAdmitido):
            imagenes.tipo_de_documento(datos)


def test_preparar_imagen_usa_el_tipo_real_y_no_codifica_lo_demas():
    b64, media = extractor.preparar_imagen(M.png(), "image/jpeg")        # lo declarado no manda
    assert media == "image/png"
    assert extractor.preparar_imagen(M.webp(), "image/png")[1] == "image/webp"
    for nombre, datos in _no_admitidos():
        with pytest.raises(imagenes.FormatoNoAdmitido):
            extractor.preparar_imagen(datos, "image/png")


def test_el_error_propio_no_dice_probar_con_otra_foto():
    from errores import MENSAJES
    status, mensaje = MENSAJES["E-IMAGEN-02"]
    assert status == 400 and "JPG, PNG o WEBP" in mensaje and "otra foto" not in mensaje


# ---------------------------------------------------------------- /api/leer y /api/aportes
@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("ruta", ["/api/leer", "/api/aportes"])
def test_un_formato_no_admitido_no_llega_a_la_ia(monkeypatch, ia, modo, ruta):
    monkeypatch.setenv("ENMASCARADO", modo)
    c = _trabajador()
    for nombre, datos, ct in _con_cada_declarado():
        r = c.post(ruta, files={"archivo": ("doc", datos, ct)})
        assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (nombre, ct, r.text[:200])
    assert ia.llamadas == 0


@pytest.mark.parametrize("ruta", ["/api/leer", "/api/aportes"])
def test_tampoco_con_la_ia_simulada(monkeypatch, ruta):
    monkeypatch.setenv("MOCK_EXTRACTOR", "1")
    monkeypatch.setenv("ENMASCARADO", "apagado")
    c = _trabajador()
    for nombre, datos, ct in _con_cada_declarado():
        r = c.post(ruta, files={"archivo": ("doc", datos, ct)})
        assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (nombre, ct)
    r = c.post(ruta, files={"archivo": ("ok.png", M.png(), "image/png")})
    assert r.status_code != 400 or r.json().get("codigo") != "E-IMAGEN-02"


@pytest.mark.parametrize("modo", MODOS)
@pytest.mark.parametrize("tipo", ["jpeg", "png", "webp", "pdf"])
def test_un_documento_admitido_sigue_andando(monkeypatch, ia, modo, tipo):
    monkeypatch.setenv("ENMASCARADO", modo)
    datos = getattr(M, tipo)()
    declarado = "application/pdf" if tipo == "pdf" else f"image/{tipo}"
    r = _trabajador().post("/api/leer", files={"archivo": ("doc", datos, declarado)})
    assert r.status_code == 200, r.text
    assert ia.llamadas == 1
    esperado = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "pdf": "image/png"}[tipo]
    assert ia.medios == [esperado], ia.medios      # nada que tapar: viaja el original con su tipo real


def test_un_png_declarado_como_jpeg_viaja_como_png(monkeypatch, ia):
    monkeypatch.setenv("ENMASCARADO", "apagado")
    r = _trabajador().post("/api/leer", files={"archivo": ("doc.jpg", M.png(), "image/jpeg")})
    assert r.status_code == 200, r.text
    assert ia.medios == ["image/png"]


def test_primero_el_tamano_y_despues_el_formato(monkeypatch, ia):
    """Una imagen admitida y absurda de grande sigue dando E-IMAGEN-01 (la
    cabecera se mira antes de decodificar); lo que no es imagen, E-IMAGEN-02."""
    monkeypatch.setenv("ENMASCARADO", "apagado")
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("L", (8000, 8000), 255).save(buf, format="PNG")        # 64 Mpx > tope de lectura
    c = _trabajador()
    r = c.post("/api/leer", files={"archivo": ("g.png", buf.getvalue(), "application/pdf")})
    assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-01", r.text[:200]
    assert ia.llamadas == 0


# ---------------------------------------------------------------- panel: Aprendizaje
@pytest.mark.parametrize("modo", MODOS)
def test_aprendizaje_del_panel(monkeypatch, ia, modo):
    monkeypatch.setenv("ENMASCARADO", modo)
    c = _panel()
    for nombre, datos, ct in _con_cada_declarado():
        r = c.post("/admin/aprender", files={"archivos": ("doc", datos, ct)})
        assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (nombre, ct, r.text[:200])
    assert ia.llamadas == 0
    r = c.post("/admin/aprender", files={"archivos": ("ok.png", M.png(), "image/png")})
    assert r.status_code == 200 and ia.llamadas == 1


@pytest.mark.parametrize("modo", MODOS)
def test_el_recibo_de_muestra_compartido_con_xsii(monkeypatch, ia, modo):
    """`_leer_recibo_de_muestra` lo usan Aprendizaje y la tarea asistida de XSII."""
    monkeypatch.setenv("ENMASCARADO", modo)
    for nombre, datos, ct in _con_cada_declarado():
        with pytest.raises(ErrorApp) as e:
            asyncio.run(main._leer_recibo_de_muestra(datos, ct, None, SID))
        assert e.value.codigo == "E-IMAGEN-02"
    assert ia.llamadas == 0


# ---------------------------------------------------------------- herramientas de /entornos
@pytest.mark.parametrize("modo", MODOS)
def test_calculadora_bancaria(monkeypatch, ia, modo):
    monkeypatch.setenv("ENMASCARADO", modo)
    c = _plataforma()
    api = "/api/entornos/herramientas/bancaria/leer"
    for nombre, datos, ct in _con_cada_declarado():
        if not datos:
            continue                      # vacío: la ruta ya lo rechaza antes con 422 propio
        r = c.post(api, files={"archivo": ("doc", datos, ct)})
        assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (nombre, ct, r.text[:200])
    r = c.post(api, files={"archivo": ("doc", b"", "image/png")})
    assert r.status_code == 422
    assert ia.llamadas == 0


@pytest.mark.parametrize("tipo", ["recibo", "aportes"])
def test_banco_de_pruebas_de_plataforma(monkeypatch, ia, tipo):
    monkeypatch.setenv("ENMASCARADO", "activo")
    c = _plataforma()
    for nombre, datos, ct in _con_cada_declarado():
        if not datos:
            continue
        r = c.post("/plataforma/probar-modelos", data={"tipo": tipo, "modelos": ["claude-sonnet-4-6"], "tapado": "1"},
                   files={"archivo": ("doc", datos, ct)})
        assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (nombre, ct, r.text[:200])
    assert ia.llamadas == 0


@pytest.mark.parametrize("ruta", ["/correr", "/correr-en-vivo"])
@pytest.mark.parametrize("modo", MODOS)
def test_laboratorio_de_modelos_incluye_otros_proveedores(monkeypatch, ia, ruta, modo):
    monkeypatch.setenv("ENMASCARADO", modo)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-q")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-a")
    enviados = []
    monkeypatch.setattr(lab, "_post", lambda *a, **k: enviados.append(a) or (_ for _ in ()).throw(AssertionError("salió")))
    c = _plataforma()
    api = "/api/entornos/herramientas/laboratorio"
    for nombre, datos, ct in _con_cada_declarado():
        if not datos:
            continue
        r = c.post(api + ruta, data={"tipo": "recibo", "modelos": ["alibaba:qwen3.8-flash", "anthropic:claude-sonnet-4-6"],
                                     "tapar": "1"}, files={"archivo": ("doc", datos, ct)})
        assert r.status_code == 400 and r.json()["codigo"] == "E-IMAGEN-02", (nombre, ct, r.text[:200])
    assert ia.llamadas == 0 and enviados == []


# ---------------------------------------------------------------- afiliación de prueba
@pytest.mark.parametrize("modo", MODOS)
def test_recibo_de_la_afiliacion_de_prueba(monkeypatch, ia, modo):
    monkeypatch.setenv("ENMASCARADO", modo)
    declarado = {"cuil": CUIL, "apellido": "Pérez", "nombre": "Juan"}
    for nombre, datos, ct in _con_cada_declarado():
        with pytest.raises(ErrorApp) as e:
            asyncio.run(main._leer_recibo_afiliacion(datos, ct, declarado))
        assert e.value.codigo == "E-IMAGEN-02"
    assert ia.llamadas == 0


# ---------------------------------------------------------------- controles de código
RAIZ = Path(__file__).parent


def _modulos_de_produccion():
    for p in sorted(RAIZ.rglob("*.py")):
        rel = p.relative_to(RAIZ).parts
        if rel[0] in {".venv", "e2e", "carga", "docs", "medicion_rag", "medicion_asistente", "node_modules"} \
                or p.name.startswith("test_") or p.name in ("conftest.py",):
            continue
        yield p


def _funcion_de_cada_nodo(arbol):
    """(nodo, nombre de la función que lo contiene o '')."""
    salida = []

    def visitar(nodo, actual):
        for hijo in ast.iter_child_nodes(nodo):
            sig = hijo.name if isinstance(hijo, (ast.FunctionDef, ast.AsyncFunctionDef)) else actual
            salida.append((hijo, sig))
            visitar(hijo, sig)
    visitar(arbol, "")
    return salida


# Quien codifica a base64 un documento para un modelo. Todo lo demás de este
# listado no es un documento subido: sesiones, mail, QR, logos propios, métricas.
CODIFICAN = {
    ("extractor.py", "preparar_imagen"),        # bytes subidos: pasa por tipo_de_documento
    ("extractor.py", "_imagen_desde_pdf"),      # PNG que dibuja poppler de un PDF ya reconocido
    ("preparacion.py", "_codificar"),           # imagen que ya decodificó y tapó Pillow
    ("escalas_lectura.py", "paginas_a_imagenes"),   # páginas que dibuja pdfium del PDF de la fuente oficial
    ("rag.py", "_ocr_con_claude"),              # páginas que dibuja poppler del convenio del admin
    ("medicion_enmascarado/medir.py", "_png"),  # herramienta de medición a mano, con PNG propios
}
NO_SON_DOCUMENTOS = {"auth.py", "empaquetar.py", "mapa_funcional.py", "observabilidad/aplicar_grafana.py",
                     "observabilidad/remote_write.py"}


def test_ninguna_funcion_nueva_codifica_un_documento_sin_pasar_por_el_control():
    """Toda llamada a `b64encode` de producción está en CODIFICAN (o es de un
    módulo que no maneja documentos). Una función nueva que codifique bytes para
    mandarlos a un modelo falla acá y obliga a decidir: pasa por
    `imagenes.tipo_de_documento` o es una imagen que dibujó la propia app."""
    vistos = set()
    for p in _modulos_de_produccion():
        rel = p.relative_to(RAIZ).as_posix()
        if rel in NO_SON_DOCUMENTOS:
            continue
        arbol = ast.parse(p.read_text(encoding="utf-8"))
        for nodo, funcion in _funcion_de_cada_nodo(arbol):
            if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute) \
                    and nodo.func.attr in ("b64encode", "standard_b64encode"):
                vistos.add((rel, funcion or "<modulo>"))
    assert vistos <= CODIFICAN, f"codifica sin estar revisado: {sorted(vistos - CODIFICAN)}"


def test_la_unica_puerta_de_bytes_subidos_llama_a_tipo_de_documento():
    fuente = (RAIZ / "extractor.py").read_text(encoding="utf-8")
    arbol = ast.parse(fuente)
    fn = next(n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef) and n.name == "preparar_imagen")
    llamadas = {n.func.attr for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "tipo_de_documento" in llamadas
    # y no se vuelve a usar el tipo declarado por el cliente como tipo de medio
    asignaciones = [n for n in ast.walk(fn) if isinstance(n, ast.Return)]
    assert all("content_type" not in ast.dump(r) for r in asignaciones)


def test_toda_ruta_que_manda_un_documento_a_la_ia_lo_reconoce_antes():
    """Cada función de main que llama a `extraer`/`extraer_aportes`/`preparar_imagen`
    con bytes subidos pasa antes por `_preparar_para_ia` (que mira el contenido) o por
    `preparar_imagen` (que lo mira ella). Una ruta nueva que se olvide, falla acá."""
    arbol = ast.parse((RAIZ / "main.py").read_text(encoding="utf-8"))
    objetivos = {"extraer", "extraer_aportes", "preparar_imagen"}
    cubiertas = {"_preparar_para_ia", "preparar_imagen"}
    sin_control = []
    for fn in [n for n in ast.walk(arbol) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        nombres = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        usa = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)} | nombres
        if usa & objetivos and fn.name not in ("_para_la_ia",) and not (usa & cubiertas):
            sin_control.append(fn.name)
    assert not sin_control, sin_control
