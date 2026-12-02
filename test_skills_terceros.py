"""Las skills y subagentes de terceros copiados en `.claude/` son los que dicen
sus ORIGEN.md: cada archivo está anotado con su SHA-256 y coincide. Fail-closed:
un archivo nuevo sin anotar, o cambiado sin actualizar la ficha, falla."""
import hashlib
import re
from pathlib import Path

CLAUDE = Path(__file__).resolve().parent / ".claude"
SKILLS = ("emil-design-eng", "impeccable", "frontend-design")
LINEA = re.compile(r"^([0-9a-f]{64})\s+(\S+)$", re.M)


def _registro(skill: str) -> dict:
    ficha = CLAUDE / "skills" / skill / "ORIGEN.md"
    assert ficha.is_file(), f"{skill} sin ORIGEN.md"
    return {(ficha.parent / ruta).resolve(): sha
            for sha, ruta in LINEA.findall(ficha.read_text(encoding="utf-8"))}


def test_cada_archivo_de_las_skills_de_terceros_esta_anotado_y_coincide():
    for skill in SKILLS:
        reg = _registro(skill)
        carpeta = CLAUDE / "skills" / skill
        reales = {p.resolve() for p in carpeta.rglob("*")
                  if p.is_file() and p.name != "ORIGEN.md" and "__pycache__" not in p.parts}
        if skill == "impeccable":
            reales |= {p.resolve() for p in (CLAUDE / "agents").glob("impeccable-*.md")}
        assert reales == set(reg), f"{skill}: archivos sin anotar o anotados que no existen: {sorted(str(p) for p in reales ^ set(reg))}"
        for ruta, sha in reg.items():
            assert hashlib.sha256(ruta.read_bytes()).hexdigest() == sha, f"{skill}: {ruta.name} cambió sin actualizar su ORIGEN.md"


def test_los_cuatro_subagentes_de_impeccable_estan_registrados():
    reg = {p.name for p in _registro("impeccable")}
    assert {"impeccable-asset-producer.md", "impeccable-documenter.md",
            "impeccable-finish-reviewer.md", "impeccable-manual-edit-applier.md"} <= reg
