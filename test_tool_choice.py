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


def _tipos_forzados(nodo):
    """Valores 'any'/'tool' de un dict {"type": ...} dentro del nodo."""
    for n in ast.walk(nodo):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "type" \
                        and isinstance(v, ast.Constant) and v.value in ("any", "tool"):
                    yield v.value


def test_ninguna_llamada_fuerza_la_herramienta():
    malos = []
    for p, rel in _produccion():
        try:
            arbol = ast.parse(p.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for n in ast.walk(arbol):
            candidatos = []
            if isinstance(n, ast.keyword) and n.arg == "tool_choice":
                candidatos.append(n.value)
            elif isinstance(n, ast.Dict):
                for k, v in zip(n.keys, n.values):
                    if isinstance(k, ast.Constant) and k.value == "tool_choice":
                        candidatos.append(v)
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id == "tool_choice":
                        candidatos.append(n.value)
            for c in candidatos:
                if list(_tipos_forzados(c)) and str(rel) not in EXCEPCIONES:
                    malos.append(f"{rel}:{n.lineno}")
    assert not malos, f"tool_choice forzado en: {malos}"
