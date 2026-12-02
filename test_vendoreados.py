"""Toda librería de pantalla copiada al repositorio tiene su origen y su huella
anotados en un ORIGEN.md y coincide con ella. Fail-closed: un archivo nuevo sin
anotar, o cambiado sin actualizar la ficha, hace fallar el test."""
import hashlib
import re
from pathlib import Path

RAIZ = Path(__file__).parent / "static"
FICHAS = sorted((RAIZ / "vendor").rglob("ORIGEN.md"))
EXTRA = [RAIZ / "chart.umd.min.js"]   # vive fuera de static/vendor (lo referencian las plantillas)
LINEA = re.compile(r"^([0-9a-f]{64})\s+(\S+)$", re.M)


def _registro():
    reg = {}
    for ficha in FICHAS:
        for sha, ruta in LINEA.findall(ficha.read_text(encoding="utf-8")):
            reg[(ficha.parent / ruta).resolve()] = sha
    return reg


def _es_ficha_o_licencia(p: Path) -> bool:
    # Una licencia es texto: un "LICENSE.js" o un "LICENSE.png" es un archivo
    # cualquiera con otro nombre y tiene que estar anotado.
    licencia = p.name.upper().startswith("LICENSE") and p.suffix.lower() in ("", ".txt", ".md")
    return p.name == "ORIGEN.md" or licencia


def test_todo_vendoreado_esta_anotado():
    reg = _registro()
    archivos = [p.resolve() for p in (RAIZ / "vendor").rglob("*")
                if p.is_file() and not _es_ficha_o_licencia(p)] + [p.resolve() for p in EXTRA]
    sin_anotar = sorted(str(p.relative_to(RAIZ.resolve())) for p in archivos if p not in reg)
    assert not sin_anotar, f"archivos sin su huella en un ORIGEN.md: {sin_anotar}"


def test_la_huella_coincide():
    for ruta, sha in _registro().items():
        assert ruta.is_file(), f"ORIGEN.md nombra un archivo que no existe: {ruta}"
        real = hashlib.sha256(ruta.read_bytes()).hexdigest()
        assert real == sha, f"{ruta.name} cambió sin actualizar su ORIGEN.md"


def test_cada_ficha_dice_version_y_licencia():
    assert len(FICHAS) >= 5
    for ficha in FICHAS:
        t = ficha.read_text(encoding="utf-8").lower()
        assert "licencia" in t and "versi" in t, f"{ficha} sin versión o licencia"
