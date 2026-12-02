"""Ninguna llamada a la API fuerza la herramienta: los modelos vigentes rechazan
`tool_choice` de tipo `any` o `tool`; se usa `auto`."""
import ast
from pathlib import Path

RAIZ = Path(__file__).parent
EXCEPCIONES: set = set()
SALTAR = {".venv", "e2e", "carga", "node_modules", ".git", "migrations"}


def _produccion():
    for p in RAIZ.rglob("*.py"):
        rel = p.relative_to(RAIZ)
        if any(parte in SALTAR or parte.startswith(".") for parte in rel.parts):
            continue
        if rel.name.startswith("test_") or rel.name == "conftest.py":
            continue
        yield p, rel


FORZADOS = ("any", "tool")


def _forzados_en(nodo):
    """Formas de pedir una herramienta obligatoria dentro del nodo: el dict
    {"type": "any"|"tool"} y la llamada dict(type="any"|"tool")."""
    for n in ast.walk(nodo):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "type" \
                        and isinstance(v, ast.Constant) and v.value in FORZADOS:
                    yield n.lineno
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "dict":
            for kw in n.keywords:
                if kw.arg == "type" and isinstance(kw.value, ast.Constant) and kw.value.value in FORZADOS:
                    yield n.lineno


def _menciona_tool_choice(arbol) -> bool:
    for n in ast.walk(arbol):
        if isinstance(n, ast.keyword) and n.arg == "tool_choice":
            return True
        if isinstance(n, ast.Name) and n.id == "tool_choice":
            return True
        if isinstance(n, ast.Constant) and n.value == "tool_choice":
            return True
    return False


def forzados_en_fuente(texto: str) -> list:
    """Líneas donde un módulo que arma `tool_choice` escribe una herramienta
    obligatoria, la pase directo, por una variable, por `**extra` o con dict()."""
    arbol = ast.parse(texto)
    if not _menciona_tool_choice(arbol):
        return []
    return sorted(set(_forzados_en(arbol)))


def test_ninguna_llamada_fuerza_la_herramienta():
    malos = []
    for p, rel in _produccion():
        try:
            lineas = forzados_en_fuente(p.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        if lineas and str(rel) not in EXCEPCIONES:
            malos.append(f"{rel}:{lineas}")
    assert not malos, f"tool_choice forzado en: {malos}"


def test_el_control_detecta_las_formas_de_forzar():
    formas = [
        'c.create(tool_choice={"type": "any"})',
        'c.create(tool_choice={"type": "tool", "name": "x"})',
        'c.create(tool_choice=dict(type="any"))',
        'tc = {"type": "tool", "name": "x"}\nc.create(tool_choice=tc)',
        'extra = {"tools": t, "tool_choice": {"type": "any"}}\nc.create(**extra)',
        'extra = {}\nextra["tool_choice"] = {"type": "any"}\nc.create(**extra)',
        'tc = dict(type="tool", name="x")\nextra = {"tool_choice": tc}',
    ]
    for f in formas:
        assert forzados_en_fuente(f), f
    for ok in ['c.create(tool_choice={"type": "auto"})', 'x = {"type": "any"}']:
        assert not forzados_en_fuente(ok), ok
