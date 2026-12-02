"""La configuración versionada del asistente de programación (.claude/settings.json).

El permiso amplio de consola se conserva (decisión de SDN, 2026-12-02), pero
lleva una lista corta de prohibiciones para los accidentes más caros: leer el
archivo de claves, forzar o borrar ramas y borrar carpetas fuera del proyecto.
Es prevención de accidentes, no una barrera contra alguien decidido: eso lo
cubren las reglas de rama de GitHub y que las claves no vivan en el repositorio.

Este test impide que la lista se vacíe o pierda una familia sin que nadie lo vea.

Correr con: python -m pytest test_config_asistente.py -q
"""
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
CONFIG = RAIZ / ".claude" / "settings.json"

# Cada familia: al menos una regla de la lista tiene que contener el fragmento.
FAMILIAS = {
    "leer el archivo de claves": ["Read(./.env)"],
    "forzar una rama": ["git push --force", "git push -f", "--force-with-lease"],
    "borrar una rama": ["git push --delete", "git push origin :", "git branch -D"],
    "borrar por la API de GitHub": ["gh api -X DELETE"],
    "borrar carpetas fuera del proyecto": ["rm -rf ~", "rm -rf ..", "rm -rf /home"],
    "borrar como administrador": ["sudo rm"],
}


def _config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def test_el_archivo_es_json_valido_y_conserva_lo_que_ya_tenia():
    cfg = _config()
    assert cfg["permissions"]["allow"] == ["Bash"]
    # El hook de sesión sigue registrado: sin él las sesiones en la nube no arman el entorno.
    comandos = [h["command"] for g in cfg["hooks"]["SessionStart"] for h in g["hooks"]]
    assert any(c.endswith("session-start.sh") for c in comandos)


def test_la_lista_de_prohibiciones_cubre_cada_familia():
    prohibidas = _config()["permissions"]["deny"]
    assert all(isinstance(r, str) and r.strip() for r in prohibidas)
    assert len(prohibidas) == len(set(prohibidas)), "hay reglas repetidas"
    for familia, fragmentos in FAMILIAS.items():
        for frag in fragmentos:
            assert any(frag in regla for regla in prohibidas), (
                f"falta una prohibición de la familia «{familia}»: {frag}")


def test_toda_prohibicion_es_de_lectura_o_de_consola():
    for regla in _config()["permissions"]["deny"]:
        assert regla.startswith(("Read(", "Bash(")) and regla.endswith(")"), regla


def test_el_modelo_de_claves_sigue_legible():
    """`.env.example` es la plantilla versionada, sin valores: no se prohíbe."""
    prohibidas = _config()["permissions"]["deny"]
    assert not any(".env.example" in r or r in ("Read(./.env.*)", "Read(./.env*)") for r in prohibidas)
    assert (RAIZ / ".env.example").is_file()


def test_ninguna_regla_permite_saltear_las_prohibiciones():
    """No hay modo que apague los permisos ni una segunda lista que los pise."""
    permisos = _config()["permissions"]
    assert permisos.get("defaultMode") not in ("bypassPermissions", "dontAsk")
    assert not set(permisos.get("allow", [])) & set(permisos["deny"])
