"""QA independiente del kit XSK (plazos, antigüedad, criterios de salida,
página). Casos de borde que los tests del desarrollo no cubren."""
import ast
import shutil
from datetime import date, datetime
from pathlib import Path

import pytest

from xsk.motor import registro as r
from xsk.motor import tablero as tab

RAIZ = Path(__file__).resolve().parent
PROY = RAIZ / "xsk" / "proyectos" / "mitrabajo"


def _h(**c):
    base = {"archivo": "H-0001.md", "id": "H-0001", "titulo": "t", "eje": "IDS", "test": "IDS-01",
            "estado": "abierto", "probabilidad": 4, "dano": 4, "complejidad": 2, "owasp": "A07:2025",
            "asvs": "V6.3.1", "cwe": "CWE-1", "encontrado": "2026-09-01", "corrida": "x"}
    base.update(c)
    base["riesgo"] = r.riesgo(base)
    base["nivel"] = r.nivel(base["riesgo"])
    return base


def _est(hallazgos=(), catalogo=(), corridas=(), mapa="2026-12-01", desde=None):
    hallazgos, corridas = list(hallazgos), list(corridas)
    return {
        "proyecto": "x", "avance": {"iteracion": 1, "etapa_actual": 1, "etapas": ["hecha"] * 11},
        "catalogo": list(catalogo), "hallazgos": hallazgos,
        "ranking": r.ranking(hallazgos), "bloquean": r.bloquea_produccion(hallazgos),
        "resumen": r.resumen(hallazgos), "corridas": corridas,
        "ultimo_por_test": r.ultimo_resultado_por_test(corridas),
        "ultima_corrida_por_eje": r.ultima_corrida_por_eje(corridas),
        "configuracion": {"plazos_desde": desde},
        "mapa": {"generado": mapa, "commit": ""} if mapa else None,
    }


def _t(id_, salida="no"):
    return {"id": id_, "eje": id_.split("-")[0], "titulo": "t", "tipo": "manual", "salida": salida}


def _c(fecha, *res):
    return {"fecha": fecha, "eje": "x", "entorno": "pruebas", "iteracion": "1", "archivo": "c.md",
            "cuerpo": "", "resultados": [{"test": t, "resultado": x, "nota": ""} for t, x in res]}


def _crit(monkeypatch, est, hoy="2026-12-01"):
    monkeypatch.setattr(r, "estado_proyecto", lambda n: est)
    d = tab.tablero("x", hoy)
    return {c["clave"]: c for c in d["criterios_salida"]}, d


# --- Fechas ---------------------------------------------------------------------

@pytest.mark.parametrize("malo", ["2026-02-30", "", "   ", None, "2026-1-5", "20261012",
                                  "2026-10-12abc", "2026-10-120", "٢٠٢٦-١٠-١٢", "hoy", 20261012, "2026-13-01"])
def test_a_fecha_rechaza_lo_que_no_es_una_fecha_firme(malo):
    with pytest.raises(r.ErrorRegistro):
        r.a_fecha(malo)


@pytest.mark.parametrize("bueno,esperado", [
    ("2026-10-12", date(2026, 10, 12)), (" 2026-10-12 ", date(2026, 10, 12)),
    ("2026-10-12 22:15", date(2026, 10, 12)), ("2026-10-12T22:15:00", date(2026, 10, 12)),
    (date(2026, 10, 12), date(2026, 10, 12)), (datetime(2026, 10, 12, 23, 59), date(2026, 10, 12)),
])
def test_a_fecha_acepta_iso_con_hora_espacios_date_y_datetime(bueno, esperado):
    assert r.a_fecha(bueno) == esperado
    assert type(r.a_fecha(bueno)) is date


# --- Plazos: coherencia en el borde -----------------------------------------------

def test_vence_hoy_no_esta_vencido_y_cuenta_como_proximo(monkeypatch):
    # Crítico encontrado el 2026-11-24: vence el 2026-12-01 (7 días).
    h = _h(encontrado="2026-11-24")
    assert r.vencimiento(h) == "2026-12-01"
    assert r.dias_restantes(h, "2026-12-01") == 0
    c, d = _crit(monkeypatch, _est(hallazgos=[h]))
    f = d["ranking"][0]
    assert f["dias_restantes"] == 0 and f["vencido"] is False
    assert d["plazos"]["vencidos"] == 0 and d["plazos"]["proximos"] == 1
    assert c["plazos_al_dia"]["estado"] == "cumple"


def test_vencio_ayer_esta_vencido_en_los_tres_lugares(monkeypatch):
    h = _h(encontrado="2026-11-23")
    c, d = _crit(monkeypatch, _est(hallazgos=[h]))
    f = d["ranking"][0]
    assert f["dias_restantes"] == -1 and f["vencido"] is True
    assert d["plazos"]["vencidos"] == 1 and d["plazos"]["proximos"] == 0
    assert c["plazos_al_dia"]["estado"] == "no_cumple"


@pytest.mark.parametrize("desde,esperado", [
    ("2026-08-01", "2026-09-08"),    # anterior a encontrado: manda encontrado
    ("2026-09-01", "2026-09-08"),    # igual
    ("2026-12-01", "2026-12-08"),    # posterior: manda el desde
])
def test_plazos_desde_anterior_igual_y_posterior(desde, esperado):
    assert r.vencimiento(_h(), desde) == esperado


def test_plazos_desde_mal_formado_en_la_configuracion(tmp_path):
    (tmp_path / "configuracion.md").write_text("---\nplazos_desde: pronto\n---\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="plazos_desde"):
        r.leer_configuracion(tmp_path)


@pytest.mark.parametrize("estado", ["aceptado", "verificado", "corregido"])
def test_cerrado_o_aceptado_no_tiene_vencimiento(estado, monkeypatch):
    h = _h(estado=estado, aceptado_por="x", aceptado_hasta="2027-01-01", motivo="m")
    assert r.vencimiento(h) is None and r.dias_restantes(h, "2026-12-01") is None
    c, d = _crit(monkeypatch, _est(hallazgos=[h]))
    assert c["plazos_al_dia"]["estado"] == "cumple" and d["plazos"]["vencidos"] == 0


def test_un_bajo_no_vence_nunca(monkeypatch):
    h = _h(probabilidad=1, dano=2, encontrado="2020-01-01")
    assert h["nivel"] == "bajo" and r.vencimiento(h) is None
    c, d = _crit(monkeypatch, _est(hallazgos=[h]))
    assert c["plazos_al_dia"]["estado"] == "cumple"
    assert d["ranking"][0]["vence"] == "" and d["ranking"][0]["vencido"] is None


@pytest.mark.parametrize("valor", ["Si", "SI", "", "true"])
def test_explotacion_activa_solo_acepta_si_o_no_en_minuscula(valor):
    h = _h(explotacion_activa=valor)
    h.update({"probabilidad": "4", "dano": "4", "complejidad": "2"})
    with pytest.raises(r.ErrorRegistro, match="explotacion_activa"):
        r.validar_hallazgo(h)


def test_hoy_como_texto_date_y_datetime_dan_lo_mismo(monkeypatch):
    est = _est(hallazgos=[_h()])
    monkeypatch.setattr(r, "estado_proyecto", lambda n: est)
    a = tab.tablero("x", "2026-12-01")
    b = tab.tablero("x", date(2026, 12, 1))
    c = tab.tablero("x", datetime(2026, 12, 1, 23, 59))
    assert a == b == c


@pytest.mark.parametrize("hoy", ["", "mañana", "2026-02-30"])
def test_hoy_mal_formado_falla_con_error_de_registro(hoy, monkeypatch):
    monkeypatch.setattr(r, "estado_proyecto", lambda n: _est())
    with pytest.raises(r.ErrorRegistro):
        tab.tablero("x", hoy)


# --- Corridas ---------------------------------------------------------------------

def test_ultima_corrida_por_eje_con_varios_ejes_hora_y_sin_resultados():
    cs = [_c("2026-10-12 22:15", ("IDS-01", "paso"), ("AUT-02", "fallo")),
          _c("2026-11-01", ("IDS-02", "paso")),
          _c("2026-11-20 08:00"),                       # sin resultados: no suma a ningún eje
          _c("2026-09-30", ("DIS-01", "error"))]
    u = r.ultima_corrida_por_eje(cs)
    assert u["IDS"] == "2026-11-01" and u["AUT"] == "2026-10-12" and u["DIS"] == "2026-09-30"
    assert u["PER"] is None and set(u) == set(r.EJES)


def test_un_resultado_de_un_eje_desconocido_no_revienta():
    assert r.ultima_corrida_por_eje([_c("2026-11-01", ("ZZZ-01", "paso"))])["IDS"] is None


def test_lineas_mal_formadas_en_una_corrida_se_ignoran_y_resultado_invalido_falla():
    ok = r.resultados_de_corrida("- IDS-01 paso\n* IDS-02: paso\n- ids-03: paso\n- IDS-04: paso — bien\n")
    assert [x["test"] for x in ok] == ["IDS-04"]
    with pytest.raises(r.ErrorRegistro):
        r.resultados_de_corrida("- IDS-01: quizas")


def test_corrida_sin_fecha_o_con_fecha_mala_falla_con_el_nombre_del_archivo(tmp_path):
    (tmp_path / "a.md").write_text("---\neje: IDS\nentorno: local\niteracion: 1\n---\n- IDS-01: paso\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="a.md"):
        r.leer_corridas(tmp_path)
    (tmp_path / "a.md").write_text("---\nfecha: ayer\neje: IDS\nentorno: local\niteracion: 1\n---\n- IDS-01: paso\n", encoding="utf-8")
    cs = r.leer_corridas(tmp_path)          # se lee; la fecha mala se nota al calcular la antigüedad
    with pytest.raises(r.ErrorRegistro):
        r.ultima_corrida_por_eje(cs)


# --- Mapa y avance ----------------------------------------------------------------

def test_mapa_sin_clave_generado_da_none_y_con_generado_malo_falla(tmp_path):
    (tmp_path / "mapa.md").write_text("---\nproyecto: x\n---\n", encoding="utf-8")
    assert r.leer_mapa(tmp_path) is None
    (tmp_path / "mapa.md").write_text("---\ngenerado: la semana pasada\n---\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="mapa.md"):
        r.leer_mapa(tmp_path)
    (tmp_path / "mapa.md").write_text("---\ngenerado: 2026-12-01 10:30\n---\n", encoding="utf-8")
    assert r.leer_mapa(tmp_path)["generado"] == "2026-12-01 10:30"


def test_mapa_sin_cabecera_dice_cual_archivo(tmp_path):
    (tmp_path / "mapa.md").write_text("# solo texto\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="mapa.md"):
        r.leer_mapa(tmp_path)


def test_avance_viejo_con_diez_etapas_avisa_cual_clave_falta(tmp_path):
    cab = "iteracion: 1\netapa_actual: 3\n" + "".join(f"etapa{n}: hecha\n" for n in range(10))
    (tmp_path / "avance.md").write_text(f"---\n{cab}---\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="etapa10"):
        r.leer_avance(tmp_path)


def test_mapa_viejo_y_ausente_son_criterio_no_cumple(monkeypatch):
    base = dict(catalogo=[_t("IDS-01", "si")], corridas=[_c("2026-11-30", ("IDS-01", "paso"))])
    c, _ = _crit(monkeypatch, _est(mapa="2026-10-31", **base))
    assert c["mapa_vigente"]["estado"] == "no_cumple" and "1 mes" not in c["mapa_vigente"]["detalle"]
    c, _ = _crit(monkeypatch, _est(mapa="2026-11-01", **base))
    assert c["mapa_vigente"]["estado"] == "cumple"              # 30 días justos
    c, _ = _crit(monkeypatch, _est(mapa=None, **base))
    assert c["mapa_vigente"]["estado"] == "no_cumple"


def test_el_detalle_no_dice_1_dias(monkeypatch):
    c, _ = _crit(monkeypatch, _est(mapa="2026-10-30", catalogo=[_t("IDS-01", "si")],
                                   corridas=[_c("2026-10-30", ("IDS-01", "paso"))]), hoy="2026-12-01")
    assert "hace 1 días" not in c["mapa_vigente"]["detalle"] + c["corridas_vigentes"]["detalle"]
    from xsk.motor.tablero import _plural
    assert _plural(1, "día", "días") == "1 día"


# --- Criterios en sus tres estados ----------------------------------------------------

def test_sin_criticos_ni_altos_cumple_y_no_cumple(monkeypatch):
    c, _ = _crit(monkeypatch, _est(hallazgos=[_h(probabilidad=1, dano=1)]))
    assert c["sin_criticos_ni_altos"]["estado"] == "cumple"
    c, _ = _crit(monkeypatch, _est(hallazgos=[_h(), _h(id="H-0002", archivo="H-0002.md")]))
    assert c["sin_criticos_ni_altos"]["estado"] == "no_cumple" and "2 hallazgos" in c["sin_criticos_ni_altos"]["detalle"]


def test_aceptado_sin_fecha_firme_no_cumple_y_se_nombra(monkeypatch):
    def acep(i, hasta):
        return _h(id=i, archivo=i + ".md", estado="aceptado", aceptado_por="SDN", aceptado_hasta=hasta, motivo="m")
    hs = [acep("H-0001", "2027-06-01"), acep("H-0011", "antes-de-produccion"),
          acep("H-0013", "revisable"), acep("H-0022", "revisable al cerrar INF-05"),
          acep("H-0009", "2026-11-30")]
    c, d = _crit(monkeypatch, _est(hallazgos=hs))
    k = c["aceptados_vigentes"]
    assert k["estado"] == "no_cumple" and d["puede_salir"] is False
    assert "Sin fecha firme: H-0011, H-0013, H-0022" in k["detalle"]
    assert "Vencidas: H-0009" in k["detalle"] and "H-0001" not in k["detalle"]
    # Solo vigentes y con fecha: cumple. Un aceptado con hora en la fecha también vale.
    c, _ = _crit(monkeypatch, _est(hallazgos=[acep("H-0001", "2027-06-01"), acep("H-0002", "2026-12-01 09:00")]))
    assert c["aceptados_vigentes"]["estado"] == "cumple"
    # Sin hoy: sin dato (no se puede comparar).
    monkeypatch.setattr(r, "estado_proyecto", lambda n: _est(hallazgos=hs))
    assert {x["clave"]: x for x in tab.tablero("x")["criterios_salida"]}["aceptados_vigentes"]["estado"] == "sin_dato"


@pytest.mark.parametrize("resultado", ["no_aplica", "error", "fallo"])
def test_un_test_de_salida_que_no_paso_no_cumple(monkeypatch, resultado):
    c, d = _crit(monkeypatch, _est(catalogo=[_t("PER-01", "si")], corridas=[_c("2026-11-30", ("PER-01", resultado))]))
    assert c["tests_de_salida"]["estado"] == "no_cumple" and "PER-01" in c["tests_de_salida"]["detalle"]
    assert c["sin_tests_en_error"]["estado"] == ("no_cumple" if resultado == "error" else "cumple")
    assert d["puede_salir"] is False


def test_un_test_de_salida_nunca_corrido_no_cumple(monkeypatch):
    c, _ = _crit(monkeypatch, _est(catalogo=[_t("PER-01", "si")]))
    assert c["tests_de_salida"]["estado"] == "no_cumple"


def test_un_test_de_salida_cuyo_ultimo_resultado_es_paso_pero_antes_fallo_cumple(monkeypatch):
    cs = [_c("2026-11-30", ("PER-01", "paso")), _c("2026-11-10", ("PER-01", "fallo"))]
    cs.sort(key=lambda x: x["fecha"], reverse=True)
    c, _ = _crit(monkeypatch, _est(catalogo=[_t("PER-01", "si")], corridas=cs))
    assert c["tests_de_salida"]["estado"] == "cumple"


def test_catalogo_sin_ningun_test_de_salida_no_da_cumple_vacio(monkeypatch):
    # Decisión de QA: un criterio sin nada que probar no puede dar luz verde.
    c, d = _crit(monkeypatch, _est(catalogo=[_t("IDS-01")], corridas=[_c("2026-11-30", ("IDS-01", "paso"))]))
    assert c["tests_de_salida"]["estado"] == "no_cumple"
    assert "marcado como de salida" in c["tests_de_salida"]["detalle"]
    assert d["puede_salir"] is False


def test_eje_con_tests_y_sin_corrida_atrasa_y_eje_sin_tests_no_cuenta(monkeypatch):
    cat = [_t("IDS-01", "si"), _t("PER-01")]
    cs = [_c("2026-11-30", ("IDS-01", "paso"))]
    c, _ = _crit(monkeypatch, _est(catalogo=cat, corridas=cs))
    assert c["corridas_vigentes"]["estado"] == "no_cumple" and "PER (sin corridas)" in c["corridas_vigentes"]["detalle"]
    assert "IDS" not in c["corridas_vigentes"]["detalle"] and "OBS" not in c["corridas_vigentes"]["detalle"]
    c, _ = _crit(monkeypatch, _est(catalogo=cat[:1], corridas=cs))
    assert c["corridas_vigentes"]["estado"] == "cumple"


def test_corrida_de_30_dias_justos_vigente_y_de_31_no(monkeypatch):
    for fecha, esperado in (("2026-11-01", "cumple"), ("2026-10-31", "no_cumple")):
        c, _ = _crit(monkeypatch, _est(catalogo=[_t("IDS-01", "si")], corridas=[_c(fecha + " 23:59", ("IDS-01", "paso"))]))
        assert c["corridas_vigentes"]["estado"] == esperado, fecha


def test_los_tres_estados_de_cada_criterio_de_fecha_sin_hoy(monkeypatch):
    monkeypatch.setattr(r, "estado_proyecto", lambda n: _est(catalogo=[_t("IDS-01", "si")]))
    c = {x["clave"]: x["estado"] for x in tab.tablero("x")["criterios_salida"]}
    assert [k for k, v in c.items() if v == "sin_dato"] == ["plazos_al_dia", "aceptados_vigentes", "corridas_vigentes", "mapa_vigente"]


# --- Pureza del motor -------------------------------------------------------------------

def test_el_motor_no_importa_la_app_ni_pregunta_la_hora_ni_por_alias():
    prohibidos_attr = {"today", "now", "utcnow", "time", "monotonic", "perf_counter", "localtime", "gmtime"}
    permitidos = {"__future__", "re", "pathlib", "datetime", "json", "functools"}
    for ruta in (RAIZ / "xsk" / "motor").glob("*.py"):
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        for n in ast.walk(arbol):
            if isinstance(n, ast.Import):
                assert all(a.name.split(".")[0] in permitidos for a in n.names), ruta.name
            elif isinstance(n, ast.ImportFrom) and n.level == 0:
                assert (n.module or "").split(".")[0] in permitidos, (ruta.name, n.module)
                if n.module == "datetime":
                    assert not any(a.name in prohibidos_attr for a in n.names)
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                assert n.func.attr not in prohibidos_attr, (ruta.name, n.func.attr, n.lineno)
        assert "import time" not in ruta.read_text(encoding="utf-8"), ruta.name


# --- Página ------------------------------------------------------------------------------

def test_la_pagina_escapa_todo_innerhtml_y_no_muestra_claves_internas():
    html = (RAIZ / "templates" / "_xsanders.html").read_text(encoding="utf-8")
    js = html[html.index("<script>"):]
    # Todo lo que viene del registro entra por esc(); lo que se concatena crudo son números o literales.
    for linea in js.splitlines():
        if "innerHTML" in linea or linea.strip().startswith("+ '") or linea.strip().startswith("h +=") or linea.strip().startswith("hr +="):
            for m in __import__("re").finditer(r"\+\s*(?!esc\()(d\.|f\.|c\.|ant\.|mp\.|pz\.)[\w.]+", linea):
                assert False, f"dato sin esc(): {linea.strip()}"
    esc_def = js.split("const esc =")[1].split("\n")[0]
    assert "&#39;" in esc_def and "&quot;" in esc_def


def test_la_pagina_con_un_registro_hostil_no_rompe_el_json_ni_filtra(tmp_path, monkeypatch):
    destino = tmp_path / "hostil"
    shutil.copytree(PROY, destino)
    for h in destino.glob("hallazgos/H-*.md"):
        h.unlink()
    # El registro real declara registro_privado; este caso prueba el escape de una página, no esa regla.
    cfg = destino / "configuracion.md"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("registro_privado: si", "registro_privado: no"), encoding="utf-8")
    (destino / "hallazgos" / "H-0001.md").write_text(
        "---\nid: H-0001\ntitulo: <script>alert(1)</script> & \"comillas\" 'simples'\neje: IDS\ntest: IDS-01\n"
        "estado: abierto\nprobabilidad: 4\ndano: 4\ncomplejidad: 2\nowasp: A07:2025\nasvs: V6.3.1\n"
        "cwe: CWE-1\nencontrado: 2026-12-01\ncorrida: x\naclaracion: <img src=x onerror=alert(2)>\n---\n", encoding="utf-8")
    monkeypatch.setattr(r, "PROYECTOS", tmp_path)
    d = tab.tablero("hostil", "2026-12-01")
    assert d["ranking"][0]["titulo"].startswith("<script>")      # el dato llega crudo: lo escapa la página
    assert d["ranking"][0]["aclaracion"] == "" or "<img" in d["ranking"][0]["aclaracion"]


# --- Textos del kit --------------------------------------------------------------------------

def test_ningun_archivo_del_catalogo_repite_una_oracion():
    import re
    for f in sorted((RAIZ / "xsk" / "catalogo").glob("*.md")):
        t = f.read_text(encoding="utf-8")
        body = t[t.index("---", 3) + 3:]
        sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n", body) if len(x.strip()) > 25]
        assert len(sents) == len(set(sents)), f.name


def test_el_kit_vivo_no_dice_diez_etapas_ni_nueve_ejes():
    vivos = [RAIZ / "xsk" / "METODO.md", RAIZ / "xsk" / "XSANDERS_HERRAMIENTA.md",
             RAIZ / ".claude" / "skills" / "xsk" / "SKILL.md", RAIZ / "templates" / "_xsanders.html"]
    for f in vivos:
        t = f.read_text(encoding="utf-8").lower()
        for malo in ("diez etapas", "nueve ejes", "los nueve"):
            assert malo not in t, (f.name, malo)


def test_el_metodo_nombra_los_siete_criterios_y_la_fecha_firme():
    m = (RAIZ / "xsk" / "METODO.md").read_text(encoding="utf-8")
    for frase in ("Ningún Crítico ni Alto sin cerrar", "Plazos al día", "Aceptaciones vigentes", "Sin tests en error",
                  "Tests de salida en paso", "Corridas vigentes", "Mapa vigente", "fecha firme"):
        assert frase in m, frase


def test_lo_que_agrega_el_kit_no_lleva_identificadores_de_avisos_de_seguridad():
    import re
    for f in list((RAIZ / "xsk").rglob("*.md")):
        if "corridas" in f.parts or "hallazgos" in f.parts:
            continue                      # registros históricos
        assert not re.search(r"\b(CVE-\d{4}-\d+|GHSA-[\w-]+|PYSEC-\d+)", f.read_text(encoding="utf-8")), f


def test_un_mapa_ilegible_no_tumba_el_tablero(tmp_path, monkeypatch):
    """Un `mapa.md` sin cabecera o con la fecha mal escrita deja el criterio en
    no cumple, con el motivo, en vez de romper toda la página."""
    import shutil
    from xsk.motor import tablero as tb
    origen = r.carpeta_proyecto("mitrabajo")
    copia = tmp_path / "mitrabajo"
    shutil.copytree(origen, copia)
    monkeypatch.setattr(r, "carpeta_proyecto", lambda nombre: copia)
    for contenido in ("# solo texto\n", "---\ngenerado: la semana pasada\n---\n"):
        (copia / "mapa.md").write_text(contenido, encoding="utf-8")
        est = r.estado_proyecto("mitrabajo")
        assert est["mapa"] is None and "mapa.md" in est["mapa_error"]
        for hoy in ("2026-12-01", None):
            t = tb.tablero("mitrabajo", hoy=hoy)
            c = next(x for x in t["criterios_salida"] if x["clave"] == "mapa_vigente")
            assert c["estado"] == "no_cumple" and "no se pudo leer" in c["detalle"]
            assert t["puede_salir"] is False
            assert t["antiguedad"]["mapa"] == {"generado": "", "dias": None}
