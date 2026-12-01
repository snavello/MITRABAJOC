"""Motor de XSK (`xsk/motor/registro.py`): lectura del registro, riesgo y
ranking. Puro, sin base. Además verifica que las plantillas y los archivos
reales del proyecto `mitrabajo` sean legibles por el motor: un registro que
el motor no puede leer no es un registro."""

from pathlib import Path

import pytest

from xsk.motor import estandares as est
from xsk.motor import registro as r

RAIZ = Path(__file__).resolve().parent
PROYECTO = RAIZ / "xsk" / "proyectos" / "mitrabajo"


def _hallazgo(**cambios):
    base = {
        "archivo": "H-0001.md", "id": "H-0001", "titulo": "t", "eje": "IDS",
        "test": "IDS-01", "estado": "abierto", "probabilidad": "3", "dano": "4",
        "complejidad": "2", "owasp": "A07:2025", "asvs": "V6.3.1", "cwe": "CWE-1",
        "encontrado": "2026-09-20", "corrida": "2026-09-20-1000-IDS",
    }
    base.update(cambios)
    return base


# --- Cabecera -----------------------------------------------------------------

def test_leer_cabecera_separa_claves_y_cuerpo():
    cab, cuerpo = r.leer_cabecera("---\nid: H-0001\n# comentario\ntitulo: Algo: con dos puntos\n---\n\n## Cuerpo\n")
    assert cab == {"id": "H-0001", "titulo": "Algo: con dos puntos"}
    assert cuerpo.strip() == "## Cuerpo"


def test_leer_cabecera_acepta_crlf():
    cab, _ = r.leer_cabecera("---\r\nid: X\r\n---\r\ncuerpo")
    assert cab == {"id": "X"}


@pytest.mark.parametrize("texto", ["sin cabecera", "---\nid: X\n", "---\nlinea sin dos puntos\n---\n"])
def test_leer_cabecera_falla_con_mensaje(texto):
    with pytest.raises(r.ErrorRegistro):
        r.leer_cabecera(texto)


# --- Hallazgos ----------------------------------------------------------------

def test_validar_hallazgo_convierte_numeros():
    h = r.validar_hallazgo(_hallazgo())
    assert (h["probabilidad"], h["dano"], h["complejidad"]) == (3, 4, 2)


def test_validar_hallazgo_nombra_la_clave_que_falta():
    with pytest.raises(r.ErrorRegistro, match="faltan las claves cwe"):
        r.validar_hallazgo(_hallazgo(cwe=""))


@pytest.mark.parametrize("cambio", [
    {"id": "H-1"}, {"eje": "XXX"}, {"test": "ids-1"}, {"estado": "cerrado"},
    {"probabilidad": "6"}, {"dano": "0"}, {"complejidad": "alta"},
])
def test_validar_hallazgo_rechaza_valores_invalidos(cambio):
    with pytest.raises(r.ErrorRegistro):
        r.validar_hallazgo(_hallazgo(**cambio))


def test_aceptado_exige_motivo_y_firma():
    with pytest.raises(r.ErrorRegistro, match="aceptado_por"):
        r.validar_hallazgo(_hallazgo(estado="aceptado"))
    r.validar_hallazgo(_hallazgo(estado="aceptado", aceptado_por="SDN",
                                 aceptado_hasta="2027-01-01", motivo="x"))


@pytest.mark.parametrize("valor,esperado", [
    (1, "bajo"), (4, "bajo"), (5, "medio"), (9, "medio"),
    (10, "alto"), (14, "alto"), (15, "critico"), (25, "critico"),
])
def test_nivel_por_riesgo(valor, esperado):
    assert r.nivel(valor) == esperado


def test_ranking_ordena_por_riesgo_y_luego_complejidad_y_excluye_cerrados():
    hs = [
        r.validar_hallazgo(_hallazgo(id="H-0001", probabilidad="2", dano="2", complejidad="1")),  # 4
        r.validar_hallazgo(_hallazgo(id="H-0002", probabilidad="4", dano="4", complejidad="5")),  # 16
        r.validar_hallazgo(_hallazgo(id="H-0003", probabilidad="4", dano="4", complejidad="1")),  # 16, más fácil
        r.validar_hallazgo(_hallazgo(id="H-0004", probabilidad="5", dano="5", estado="verificado")),
        r.validar_hallazgo(_hallazgo(id="H-0005", probabilidad="3", dano="3", estado="en_correccion")),  # 9
    ]
    for h in hs:
        h["riesgo"], h["nivel"] = r.riesgo(h), r.nivel(r.riesgo(h))
    assert [h["id"] for h in r.ranking(hs)] == ["H-0003", "H-0002", "H-0005", "H-0001"]
    assert [h["id"] for h in r.bloquea_produccion(hs)] == ["H-0003", "H-0002"]


def test_resumen_y_proximo_id():
    hs = [r.validar_hallazgo(_hallazgo(id="H-0007", probabilidad="4", dano="4"))]
    hs[0]["riesgo"], hs[0]["nivel"] = 16, "critico"
    res = r.resumen(hs)
    assert res["por_estado"]["abierto"] == 1
    assert res["por_nivel"]["critico"] == 1
    assert res["por_eje"]["IDS"] == {"total": 1, "abiertos": 1}
    assert r.proximo_id(hs) == "H-0008"
    assert r.proximo_id([]) == "H-0001"


def test_leer_hallazgos_rechaza_ids_repetidos(tmp_path):
    for nombre in ("a.md", "b.md"):
        (tmp_path / nombre).write_text(
            "---\n" + "\n".join(f"{k}: {v}" for k, v in _hallazgo().items() if k != "archivo") + "\n---\n",
            encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="ya está en a.md"):
        r.leer_hallazgos(tmp_path)


# --- Corridas -----------------------------------------------------------------

def test_resultados_de_corrida_lee_solo_las_lineas_con_forma():
    cuerpo = """## Resultados
- IDS-01: paso — todo bien
- IDS-02: fallo — abre H-0001
- IDS-03: no_aplica
- texto suelto que no es resultado
"""
    res = r.resultados_de_corrida(cuerpo)
    assert [(x["test"], x["resultado"]) for x in res] == [("IDS-01", "paso"), ("IDS-02", "fallo"), ("IDS-03", "no_aplica")]
    assert res[0]["nota"] == "todo bien" and res[2]["nota"] == ""


def test_resultado_desconocido_falla():
    with pytest.raises(r.ErrorRegistro, match="aprobado"):
        r.resultados_de_corrida("- IDS-01: aprobado")


def test_ultimo_resultado_por_test_toma_la_corrida_mas_reciente(tmp_path):
    (tmp_path / "2026-09-01-1000-IDS.md").write_text(
        "---\nfecha: 2026-09-01 10:00\neje: IDS\nentorno: pruebas\niteracion: 1\n---\n- IDS-01: fallo\n- IDS-02: paso\n",
        encoding="utf-8")
    (tmp_path / "2026-09-02-1000-IDS.md").write_text(
        "---\nfecha: 2026-09-02 10:00\neje: IDS\nentorno: pruebas\niteracion: 1\n---\n- IDS-01: paso\n",
        encoding="utf-8")
    corridas = r.leer_corridas(tmp_path)
    assert corridas[0]["fecha"] == "2026-09-02 10:00"
    ultimo = r.ultimo_resultado_por_test(corridas)
    assert ultimo["IDS-01"]["resultado"] == "paso"
    assert ultimo["IDS-02"]["fecha"] == "2026-09-01 10:00"


# --- Catálogo y proyecto reales -----------------------------------------------

def test_plantillas_son_validas_para_el_motor():
    """Las plantillas tienen valores válidos a propósito: si el formato del
    motor cambia, este test avisa que la plantilla quedó vieja."""
    r.validar_test(r.leer_archivo(r.CATALOGO / "_plantilla.md"))
    r.validar_hallazgo(r.leer_archivo(PROYECTO / "hallazgos" / "_plantilla.md"))
    c = r.leer_archivo(PROYECTO / "corridas" / "_plantilla.md")
    assert len(r.resultados_de_corrida(c["cuerpo"])) == 4


def test_el_registro_real_de_mitrabajo_se_lee_entero():
    estado = r.estado_proyecto("mitrabajo")
    assert estado["avance"]["iteracion"] >= 1
    assert len(estado["avance"]["etapas"]) == 10
    assert set(estado["resumen"]["por_eje"]) == set(r.EJES)


def test_todo_test_del_catalogo_cae_en_un_eje_del_readme():
    readme = (r.CATALOGO / "README.md").read_text(encoding="utf-8")
    for sigla, nombre in r.EJES.items():
        assert f"| {sigla} | {nombre} |" in readme, f"el README del catálogo no lista el eje {sigla}"


# --- Estándares (Top 10:2025, ASVS 5.0) -----------------------------------------

# Lo que ya existía antes de la migración a los estándares nuevos (decisión K9):
# conserva la edición anterior en `owasp_2021` y `asvs_4`.
TESTS_MIGRADOS = (
    "AUT-01 AUT-02 AUT-03 AUT-04 DAT-01 DAT-02 DAT-03 DAT-04 DIS-01 DIS-02 DIS-03 DIS-04 "
    "ENT-01 ENT-02 ENT-03 ENT-04 IA-01 IDS-01 IDS-02 IDS-03 IDS-04 IDS-05 IDS-06 "
    "INF-01 INF-02 INF-03 INF-04 INF-05 LEY-01 LEY-02 OBS-01"
).split()
HALLAZGOS_MIGRADOS = [f"H-{n:04d}" for n in range(1, 24)]


def test_hay_once_ejes():
    assert len(r.EJES) == 11
    assert {"PER", "CAD"} <= set(r.EJES)


def test_asvs_5_tiene_los_345_requisitos():
    assert len(est.requisitos_asvs_5()) == 345
    assert est.existe_asvs_5("V6.3.1") and not est.existe_asvs_5("V2.9.9")


def test_mapeo_2021_a_2025_cubre_las_diez_y_apunta_a_categorias_reales():
    assert set(est.MAPEO_2021_A_2025) == set(est.TOP10_2025)
    assert set(est.MAPEO_2021_A_2025.values()) <= set(est.TOP10_2025)
    assert est.del_2021_al_2025("A02:2021") == "A04:2025"
    assert est.del_2021_al_2025("A10:2021") == "A01:2025"
    with pytest.raises(ValueError):
        est.del_2021_al_2025("A02:2025")


@pytest.mark.parametrize("valor,ok", [("A07:2025", True), ("A10:2025", True), ("A07:2021", False),
                                      ("A11:2025", False), ("A7:2025", False), ("", False)])
def test_formato_owasp_2025(valor, ok):
    assert est.es_owasp_2025(valor) is ok


def test_formatos_de_llm_agentes_y_asvs():
    assert est.es_llm_2026("LLM01:2026") and not est.es_llm_2026("LLM11:2026") and not est.es_llm_2026("LLM01")
    assert est.es_agentes("ASI10") and not est.es_agentes("ASI11")
    assert est.tiene_forma_asvs("V12.3.3") and not est.tiene_forma_asvs("V6") and not est.tiene_forma_asvs("6.3.1")


@pytest.mark.parametrize("cambio,texto", [
    ({"owasp": "A07:2021"}, "owasp"),
    ({"owasp": "A07"}, "owasp"),
    ({"asvs": "V2"}, "asvs"),
    ({"owasp_2021": "A07:2025"}, "owasp_2021"),
    ({"asvs_4": "6.3.1"}, "asvs_4"),
    ({"owasp_llm": "LLM01"}, "owasp_llm"),
    ({"owasp_agentes": "ASI99"}, "owasp_agentes"),
])
def test_validar_hallazgo_rechaza_referencias_mal_formadas_y_nombra_la_clave(cambio, texto):
    with pytest.raises(r.ErrorRegistro, match=f"H-0001.md: {texto}"):
        r.validar_hallazgo(_hallazgo(**cambio))


def test_validar_hallazgo_acepta_las_claves_opcionales_bien_formadas():
    r.validar_hallazgo(_hallazgo(owasp_2021="A02:2021", asvs_4="V2.4.1",
                                 owasp_llm="LLM02:2026", owasp_agentes="ASI03"))


def test_validar_test_exige_las_mismas_referencias():
    base = {"archivo": "IDS-99.md", "id": "IDS-99", "eje": "IDS", "titulo": "t", "tipo": "dinamico",
            "herramienta": "h", "entorno": "local", "destructivo": "no", "owasp": "A07:2025",
            "asvs": "V6.3.1", "cwe": "CWE-307", "activo": "V6"}
    r.validar_test(dict(base))
    with pytest.raises(r.ErrorRegistro, match="IDS-99.md: owasp"):
        r.validar_test({**base, "owasp": "A07:2021"})
    r.validar_test({**base, "owasp": "-"})


def test_toda_referencia_del_catalogo_y_de_los_hallazgos_es_de_la_edicion_nueva():
    estado = r.estado_proyecto("mitrabajo")
    for item in estado["catalogo"] + estado["hallazgos"]:
        nombre = item["archivo"]
        assert item["owasp"] == "-" or est.es_owasp_2025(item["owasp"]), nombre
        assert est.existe_asvs_5(item["asvs"]), f"{nombre}: {item['asvs']} no existe en ASVS 5.0"
        for clave in ("owasp_llm", "owasp_agentes"):
            if item.get(clave):
                assert (est.es_llm_2026 if clave == "owasp_llm" else est.es_agentes)(item[clave]), nombre


def test_lo_migrado_conserva_la_edicion_anterior_y_es_coherente():
    estado = r.estado_proyecto("mitrabajo")
    por_id = {i["id"]: i for i in estado["catalogo"] + estado["hallazgos"]}
    for id_ in TESTS_MIGRADOS + HALLAZGOS_MIGRADOS:
        item = por_id[id_]
        assert item.get("asvs_4") and est.tiene_forma_asvs(item["asvs_4"]), id_
        if item["owasp"] == "-":
            assert not item.get("owasp_2021"), id_
        else:
            assert item["owasp_2021"], id_
            assert est.del_2021_al_2025(item["owasp_2021"]) == item["owasp"], id_


def test_lo_nuevo_no_lleva_las_claves_de_la_edicion_anterior():
    estado = r.estado_proyecto("mitrabajo")
    migrados = set(TESTS_MIGRADOS + HALLAZGOS_MIGRADOS)
    for item in estado["catalogo"] + estado["hallazgos"]:
        if item["id"] not in migrados:
            assert not item.get("owasp_2021") and not item.get("asvs_4"), item["archivo"]


def test_cada_test_corre_en_un_entorno_conocido_y_lo_destructivo_no_toca_pruebas_ni_demo():
    for t in r.leer_catalogo():
        assert t["entorno"] in r.ENTORNOS_TEST, f"{t['archivo']}: entorno {t['entorno']!r}"
        if t["destructivo"] == "si":
            assert t["entorno"] not in r.ENTORNOS_SOLO_LECTURA, (
                f"{t['archivo']}: destructivo con entorno {t['entorno']}")


def test_los_entornos_destructivos_del_proyecto_son_local_y_descartable():
    c = r.leer_archivo(PROYECTO / "configuracion.md")
    assert {e.strip() for e in c["entornos_destructivos"].split(",")} == {"local", "descartable"}


def test_h0009_esta_aceptado_con_motivo_quien_y_vencimiento():
    h = next(h for h in r.estado_proyecto("mitrabajo")["hallazgos"] if h["id"] == "H-0009")
    assert h["estado"] == "aceptado" and h["aceptado_por"] == "SDN"
    assert h["aceptado_hasta"] == "2027-06-01" and "600.000" in h["motivo"]


# --- Chequeos que el QA encontró fuera del motor (2026-12-01) -------------------

def _test_valido(**cambios):
    base = dict(archivo="x.md", id="IDS-99", eje="IDS", titulo="t", tipo="dinamico",
                herramienta="h", entorno="local", destructivo="no", owasp="A07:2025",
                asvs="V6.3.1", cwe="CWE-1", activo="V6")
    return {**base, **cambios}


def test_el_motor_acepta_un_test_bien_formado():
    assert r.validar_test(_test_valido())["id"] == "IDS-99"


@pytest.mark.parametrize("cambios, dice", [
    ({"asvs": "V2.9.9"}, "no es un requisito de ASVS 5.0"),
    ({"entorno": "marte"}, "entorno"),
    ({"destructivo": "si", "entorno": "pruebas"}, "destructivo"),
    ({"destructivo": "si", "entorno": "demo"}, "destructivo"),
    ({"owasp_llm": "LLM01:2026"}, "owasp_llm"),
])
def test_el_motor_rechaza_lo_que_antes_solo_veia_la_suite(cambios, dice):
    with pytest.raises(r.ErrorRegistro) as e:
        r.validar_test(_test_valido(**cambios))
    assert dice in str(e.value) and "x.md" in str(e.value)


def test_un_hallazgo_con_asvs_inexistente_se_rechaza():
    h = dict(archivo="H-9999.md", id="H-9999", titulo="t", eje="IDS", test="IDS-01",
             estado="abierto", probabilidad="1", dano="1", complejidad="1",
             owasp="A07:2025", asvs="V2.9.9", cwe="CWE-1", encontrado="2026-12-01",
             corrida="x")
    with pytest.raises(r.ErrorRegistro) as e:
        r.validar_hallazgo(h)
    assert "ASVS 5.0" in str(e.value)
