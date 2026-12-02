"""XSII: textos claros para una persona funcional (2026-11-28). Fija que no vuelva la jerga «insumo» en lo
que se dibuja, las etiquetas de las cifras, la aclaración de una tarea hecha con tareas previas sin resolver y
el aviso de confirmar con observaciones."""
import ast
import re
from pathlib import Path

from xsii.proyectos.colm3na import vista
from xsii.proyectos.colm3na.catalogo import TAREAS

RAIZ = Path(__file__).parent
JS = (RAIZ / "static" / "xsii" / "xsii.js").read_text(encoding="utf-8")


def _literales_visibles(js: str):
    """Cadenas de texto del JS que se leen en pantalla: sin comentarios ni rutas, ids o clases."""
    sin_comentarios = re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", js, flags=re.S)
    for m in re.finditer(r"'((?:[^'\\\n]|\\.)*)'", sin_comentarios):
        t = m.group(1)
        if " " in t.strip():
            yield t


def test_no_hay_insumo_en_los_textos_visibles_del_js():
    malos = [t for t in _literales_visibles(JS) if re.search(r"insumo", t, re.I)]
    assert malos == []


def test_no_hay_insumo_en_los_mensajes_del_servidor():
    for ruta in (RAIZ / "db.py", RAIZ / "main.py", RAIZ / "xsii" / "proyectos" / "colm3na" / "vista.py"):
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if re.search(r"(XsiiError|HTTPException)\(\d+,\s*f?\"[^\"]*insumo", linea, re.I):
                raise AssertionError(f"{ruta.name}: {linea.strip()}")


def _claves_de_cifras() -> set:
    """Toda clave que `controles.py` pone en un diccionario `cifras` (asignación, update o subíndice)."""
    arbol = ast.parse((RAIZ / "xsii" / "proyectos" / "colm3na" / "controles.py").read_text(encoding="utf-8"))
    claves = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "cifras" for t in n.targets) \
                and isinstance(n.value, ast.Dict):
            claves |= {k.value for k in n.value.keys if isinstance(k, ast.Constant)}
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name)
                                               and t.value.id == "cifras" for t in n.targets):
            claves.add(n.targets[0].slice.value)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update" \
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "cifras" and isinstance(n.args[0], ast.Dict):
            claves |= {k.value for k in n.args[0].keys}
    return claves


def test_cada_cifra_de_los_controles_tiene_su_frase():
    claves = _claves_de_cifras()
    assert len(claves) > 40
    assert sorted(claves - set(vista.ETIQUETAS_CIFRA)) == []
    assert vista._nombre_de_cifra("con_alcance_total") == "Sedes centrales (ven todo el sindicato)"


def test_ninguna_frase_de_cifra_usa_jerga():
    for frase in vista.ETIQUETAS_CIFRA.values():
        assert not re.search(r"insumo|alcance total|plantillas", frase, re.I), frase


def test_aclaracion_de_tarea_hecha_con_previa_sin_resolver():
    class E:  # lo mínimo que lee la función
        def __init__(self, estado):
            self.estado = estado
            self.resuelta = estado in ("hecha", "no_aplica")

    t = next(x for x in TAREAS if x.codigo == "EST-02")
    previa = t.necesita[0]

    class Ctx:
        tb = {c.codigo: E("hecha") for c in TAREAS}
    Ctx.tb[previa] = E("en_curso")
    txt = vista._aclaracion_previas(Ctx, t, Ctx.tb["EST-02"])
    assert txt.startswith("Vale para lo cargado hasta ahora: «")
    assert "sigue en curso" in txt and "puede volver a quedar pendiente" in txt
    Ctx.tb[previa] = E("hecha")
    assert vista._aclaracion_previas(Ctx, t, Ctx.tb["EST-02"]) == ""
    Ctx.tb[previa] = E("en_curso")
    Ctx.tb["EST-02"] = E("lista")
    assert vista._aclaracion_previas(Ctx, t, Ctx.tb["EST-02"]) == ""


def test_el_aviso_de_confirmar_con_observaciones_esta_en_la_pantalla():
    assert "¿Confirmás igual?" in JS and "Esta tarea tiene observaciones: " in JS
    assert "Sí, confirmar igual" in JS and "Revisar antes" in JS
    assert "confirm(" not in re.sub(r"function confirmarReclamo|confirmarReclamo\(|armarConfirmar", "", JS)


def test_botones_y_ayudas_de_lo_que_se_espera():
    for literal in ("Ya llegó", "Ya lo pedí", "Pedirlo en la Mesa", "Borrar la marca", "El ensayo no guarda nada.",
                    "Ensayar con el archivo de la Mesa", TXT := "Lista: falta que alguien la confirme",
                    "Marcar como hecho en la Mesa", "Asociar tareas", "listos para marcar como hechos"):
        assert literal in JS, literal
    assert TXT
