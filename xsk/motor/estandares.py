"""Los estándares que XSK cita, en un solo lugar: OWASP Top 10:2025, su mapeo
desde la edición 2021, los Top 10 de aplicaciones con LLM (2026) y de
aplicaciones con agentes, y la lista de requisitos de ASVS 5.0.0.

**Puro**: no importa `db` ni nada de la app. La lista de requisitos de ASVS
vive como dato en `asvs_5.txt` (un `req_id` por línea, tomados del CSV oficial
de ASVS 5.0.0) y se lee una sola vez.

Fuentes (leídas el 2026-12-01):
- Top 10:2025: https://owasp.org/Top10/2025/ (introducción: mueve SSRF dentro
  de A01 y amplía A06:2021 hasta A03:2025).
- Top 10 de LLM, edición 2026, y Top 10 de agentes: genai.owasp.org.
- ASVS 5.0.0: https://github.com/OWASP/ASVS (CSV de la versión 5.0.0).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

ARCHIVO_ASVS_5 = Path(__file__).resolve().parent / "asvs_5.txt"

TOP10_2025 = {
    "A01": "Broken Access Control",
    "A02": "Security Misconfiguration",
    "A03": "Software Supply Chain Failures",
    "A04": "Cryptographic Failures",
    "A05": "Injection",
    "A06": "Insecure Design",
    "A07": "Authentication Failures",
    "A08": "Software or Data Integrity Failures",
    "A09": "Security Logging & Alerting Failures",
    "A10": "Mishandling of Exceptional Conditions",
}

# Categoría 2021 -> categoría 2025. SSRF (A10:2021) quedó dentro de A01.
MAPEO_2021_A_2025 = {
    "A01": "A01",
    "A02": "A04",
    "A03": "A05",
    "A04": "A06",
    "A05": "A02",
    "A06": "A03",
    "A07": "A07",
    "A08": "A08",
    "A09": "A09",
    "A10": "A01",
}

LLM_2026 = {
    "LLM01": "Prompt Injection",
    "LLM02": "Sensitive Information Disclosure",
    "LLM03": "Excessive Agency",
    "LLM04": "Supply Chain",
    "LLM05": "Data and Model Poisoning",
    "LLM06": "Unbounded Consumption",
    "LLM07": "Misinformation",
    "LLM08": "Hidden Context Exposure",
    "LLM09": "Vector and Embedding Weaknesses",
    "LLM10": "Improper Output Handling",
}

AGENTES = {
    "ASI01": "Agent Goal Hijack",
    "ASI02": "Tool Misuse and Exploitation",
    "ASI03": "Identity and Privilege Abuse",
    "ASI04": "Agentic Supply Chain Vulnerabilities",
    "ASI05": "Unexpected Code Execution",
    "ASI06": "Memory & Context Poisoning",
    "ASI07": "Insecure Inter-Agent Communication",
    "ASI08": "Cascading Failures",
    "ASI09": "Human-Agent Trust Exploitation",
    "ASI10": "Rogue Agents",
}

_ASVS = re.compile(r"^V\d{1,2}\.\d{1,2}\.\d{1,2}$")
_OWASP = re.compile(r"^A(\d{2}):(\d{4})$")
_LLM = re.compile(r"^(LLM\d{2}):2026$")


def nombre_top10_2025(codigo: str) -> str:
    """El nombre de `A07:2025` (o `A07`), o '' si no existe."""
    return TOP10_2025.get(codigo.split(":")[0], "")


def es_owasp_2025(valor: str) -> bool:
    m = _OWASP.match(valor or "")
    return bool(m and m[2] == "2025" and f"A{m[1]}" in TOP10_2025)


def es_owasp_2021(valor: str) -> bool:
    m = _OWASP.match(valor or "")
    return bool(m and m[2] == "2021" and f"A{m[1]}" in MAPEO_2021_A_2025)


def es_llm_2026(valor: str) -> bool:
    m = _LLM.match(valor or "")
    return bool(m and m[1] in LLM_2026)


def es_agentes(valor: str) -> bool:
    return (valor or "") in AGENTES


def tiene_forma_asvs(valor: str) -> bool:
    """`V<capítulo>.<sección>.<requisito>`, sin mirar si existe."""
    return bool(_ASVS.match(valor or ""))


@lru_cache(maxsize=1)
def requisitos_asvs_5() -> frozenset[str]:
    """Los 345 `req_id` de ASVS 5.0.0."""
    texto = ARCHIVO_ASVS_5.read_text(encoding="utf-8")
    return frozenset(l.strip() for l in texto.splitlines() if l.strip())


def existe_asvs_5(valor: str) -> bool:
    return valor in requisitos_asvs_5()


def del_2021_al_2025(valor: str) -> str:
    """`A02:2021` -> `A04:2025`. Falla si no es un valor 2021 válido."""
    if not es_owasp_2021(valor):
        raise ValueError(f"{valor!r} no es una categoría del Top 10:2021")
    return MAPEO_2021_A_2025[valor.split(":")[0]] + ":2025"
