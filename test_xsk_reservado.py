"""Fichas reservadas de XSK y regla `registro_privado` (xsk/motor/registro.py):
en un repositorio público, el detalle de un hallazgo sin verificar vive en un
registro privado y acá queda solo una ficha mínima. Estos tests usan
registros armados en carpetas temporales; el último grupo vigila el registro
REAL del repositorio para que nadie vuelva a escribir detalle."""

import shutil
from pathlib import Path

import pytest

from xsk.motor import registro as r
from xsk.motor import tablero as tab

RAIZ = Path(__file__).resolve().parent
PROY = RAIZ / "xsk" / "proyectos" / "mitrabajo"
CABECERA = {"id": "H-0001", "eje": "PER", "estado": "abierto", "probabilidad": "4",
            "dano": "3", "complejidad": "2", "encontrado": "2026-12-01", "reservado": "si"}


def _ficha(cuerpo="", **cambios):
    datos = {**CABECERA, **cambios}
    datos = {k: v for k, v in datos.items() if v is not None}
    lineas = "".join(f"{k}: {v}\n" for k, v in datos.items())
    return f"---\n{lineas}---\n{cuerpo}"


def _completo(**cambios):
    """Un hallazgo común (con detalle), para comparar y para probar la regla."""
    datos = {"id": "H-0001", "titulo": "t", "eje": "IDS", "test": "IDS-01", "estado": "abierto",
             "probabilidad": "3", "dano": "4", "complejidad": "2", "owasp": "A07:2025",
             "asvs": "V6.3.1", "cwe": "CWE-1", "encontrado": "2026-09-20", "corrida": "x"}
    datos.update(cambios)
    cabecera = "".join(f"{k}: {v}\n" for k, v in datos.items())
    return f"---\n{cabecera}---\n"


def _carpeta(tmp_path, **archivos):
    c = tmp_path / "hallazgos"
    c.mkdir(exist_ok=True)
    for nombre, texto in archivos.items():
        (c / f"{nombre}.md").write_text(texto, encoding="utf-8")
    return c


def _leer(tmp_path, texto, nombre="H-0001"):
    return r.leer_hallazgos(_carpeta(tmp_path, **{nombre: texto}))


def _proyecto(tmp_path, monkeypatch, config, hallazgos):
    """Un proyecto mínimo (copiando avance y catálogo del real) con la configuración y los hallazgos dados."""
    destino = tmp_path / "p"
    destino.mkdir()
    shutil.copy(PROY / "avance.md", destino / "avance.md")
    (destino / "corridas").mkdir()
    (destino / "configuracion.md").write_text(config, encoding="utf-8")
    (destino / "hallazgos").mkdir()
    for nombre, texto in hallazgos.items():
        (destino / "hallazgos" / f"{nombre}.md").write_text(texto, encoding="utf-8")
    monkeypatch.setattr(r, "PROYECTOS", tmp_path)
    return "p"


# --- La ficha reservada ---------------------------------------------------------

def test_una_ficha_reservada_valida_se_lee_con_riesgo_y_nivel_como_una_comun(tmp_path):
    (res,) = _leer(tmp_path, _ficha())
    otra = tmp_path / "otra"
    otra.mkdir()
    (comun,) = _leer(otra, _completo(probabilidad="4", dano="3", eje="PER", encontrado="2026-12-01"))
    assert r.es_reservado(res) and not r.es_reservado(comun)
    assert (res["riesgo"], res["nivel"]) == (comun["riesgo"], comun["nivel"]) == (12, "alto")
    assert res["titulo"] == "Hallazgo reservado" and res["test"] == "" and res["aclaracion"] == ""
    assert r.vencimiento(res) == r.vencimiento(comun) == "2026-12-31"
    assert r.vencimiento(res, desde="2026-12-10") == "2027-01-09"


def test_la_reservada_ordena_el_ranking_y_bloquea_la_salida_como_una_comun(tmp_path):
    hs = r.leer_hallazgos(_carpeta(tmp_path, **{
        "H-0001": _ficha(probabilidad="5", dano="5"),
        "H-0002": _completo(id="H-0002", probabilidad="5", dano="4", complejidad="1"),
        "H-0003": _ficha(id="H-0003", probabilidad="1", dano="1", estado="corregido"),
        "H-0004": _ficha(id="H-0004", probabilidad="2", dano="2", explotacion_activa="si")}))
    assert [h["id"] for h in r.ranking(hs)] == ["H-0004", "H-0001", "H-0002"]
    assert [h["id"] for h in r.bloquea_produccion(hs)] == ["H-0001", "H-0002"]
    assert r.reservados(hs) == 3
    assert r.resumen(hs)["por_estado"]["corregido"] == 1


@pytest.mark.parametrize("clave", ["titulo", "test", "owasp", "asvs", "cwe", "corrida", "aclaracion",
                                   "corregido_en", "motivo", "dueno", "rama"])
def test_una_clave_de_detalle_en_una_ficha_reservada_es_error_y_se_nombra(tmp_path, clave):
    with pytest.raises(r.ErrorRegistro, match=f"H-0001.md.*{clave}"):
        _leer(tmp_path, _ficha(**{clave: "x"}))


def test_el_cuerpo_de_una_ficha_reservada_tiene_que_estar_vacio(tmp_path):
    _leer(tmp_path, _ficha("\n  \n\n"))
    with pytest.raises(r.ErrorRegistro, match="H-0001.md.*cuerpo"):
        _leer(tmp_path, _ficha("## Qué se encontró\n"))


@pytest.mark.parametrize("clave", ["id", "eje", "estado", "probabilidad", "dano", "complejidad", "encontrado"])
def test_a_una_ficha_reservada_no_le_puede_faltar_la_cabecera_minima(tmp_path, clave):
    with pytest.raises(r.ErrorRegistro, match=f"faltan las claves {clave}"):
        _leer(tmp_path, _ficha(**{clave: None}))


def test_reservado_solo_admite_si_o_no(tmp_path):
    with pytest.raises(r.ErrorRegistro, match="reservado tiene que ser 'si' o 'no'"):
        _leer(tmp_path, _ficha(reservado="quizas"))
    otra = tmp_path / "otra"
    otra.mkdir()
    (h,) = _leer(otra, _completo(reservado="no"))
    assert not r.es_reservado(h)


def test_una_ficha_reservada_no_puede_estar_verificada(tmp_path):
    with pytest.raises(r.ErrorRegistro, match="verificado deja de ser reservado"):
        _leer(tmp_path, _ficha(estado="verificado"))


def test_una_ficha_aceptada_exige_quien_y_hasta_cuando_y_no_admite_motivo(tmp_path):
    ok = _ficha(estado="aceptado", aceptado_por="SDN", aceptado_hasta="2027-06-01")
    (h,) = _leer(tmp_path, ok)
    assert h["aceptado_por"] == "SDN"
    for quitar in ("aceptado_por", "aceptado_hasta"):
        datos = {"estado": "aceptado", "aceptado_por": "SDN", "aceptado_hasta": "2027-06-01", quitar: None}
        with pytest.raises(r.ErrorRegistro, match=f"faltan las claves {quitar}"):
            _leer(tmp_path, _ficha(**datos))
    with pytest.raises(r.ErrorRegistro, match="motivo"):
        _leer(tmp_path, _ficha(estado="aceptado", aceptado_por="SDN", aceptado_hasta="2027-06-01", motivo="x"))
    with pytest.raises(r.ErrorRegistro, match="aceptado_por"):      # solo valen con estado aceptado
        _leer(tmp_path, _ficha(aceptado_por="SDN"))


def test_los_valores_de_una_ficha_reservada_se_validan_igual(tmp_path):
    with pytest.raises(r.ErrorRegistro, match="probabilidad"):
        _leer(tmp_path, _ficha(probabilidad="9"))
    with pytest.raises(r.ErrorRegistro, match="eje"):
        _leer(tmp_path, _ficha(eje="XXX"))
    with pytest.raises(r.ErrorRegistro, match="explotacion_activa"):
        _leer(tmp_path, _ficha(explotacion_activa="tal vez"))


# --- Regla de registro_privado -------------------------------------------------

CFG_PRIVADO = "---\nproyecto: p\nregistro_privado: si\nreservado_desde: 2026-12-01\n---\n"


def test_con_registro_privado_un_abierto_sin_reservar_es_error(tmp_path, monkeypatch):
    p = _proyecto(tmp_path, monkeypatch, CFG_PRIVADO, {"H-0001": _completo()})
    with pytest.raises(r.ErrorRegistro, match="H-0001.md.*ficha reservada"):
        r.estado_proyecto(p)


def test_con_registro_privado_lo_nuevo_sin_verificar_tiene_que_ser_reservado(tmp_path, monkeypatch):
    p = _proyecto(tmp_path, monkeypatch, CFG_PRIVADO,
                  {"H-0001": _completo(estado="corregido", encontrado="2026-12-01")})
    with pytest.raises(r.ErrorRegistro, match="H-0001.md.*reservado_desde"):
        r.estado_proyecto(p)


def test_con_registro_privado_pasan_lo_viejo_sin_abrir_lo_verificado_y_las_fichas(tmp_path, monkeypatch):
    p = _proyecto(tmp_path, monkeypatch, CFG_PRIVADO, {
        "H-0001": _completo(estado="en_correccion", encontrado="2026-11-30"),
        "H-0002": _completo(id="H-0002", estado="verificado", encontrado="2026-12-05"),
        "H-0003": _ficha(id="H-0003")})
    est = r.estado_proyecto(p)
    assert est["configuracion"]["registro_privado"] is True
    assert r.reservados(est["hallazgos"]) == 1


def test_registro_privado_exige_reservado_desde_con_fecha_valida(tmp_path, monkeypatch):
    p = _proyecto(tmp_path, monkeypatch, "---\nregistro_privado: si\n---\n", {"H-0001": _ficha()})
    with pytest.raises(r.ErrorRegistro, match="reservado_desde"):
        r.estado_proyecto(p)
    p = _proyecto(tmp_path / "b" if (tmp_path / "b").mkdir() is None else tmp_path, monkeypatch,
                  "---\nregistro_privado: si\nreservado_desde: ayer\n---\n", {"H-0001": _ficha()})
    with pytest.raises(r.ErrorRegistro, match="reservado_desde"):
        r.estado_proyecto(p)


def test_registro_privado_solo_admite_si_o_no(tmp_path):
    (tmp_path / "configuracion.md").write_text("---\nregistro_privado: tal vez\n---\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro, match="registro_privado"):
        r.leer_configuracion(tmp_path)


def test_sin_registro_privado_la_regla_no_rige_y_las_fichas_igual_valen(tmp_path, monkeypatch):
    for cfg in ("---\nproyecto: p\n---\n", "---\nregistro_privado: no\n---\n"):
        p = _proyecto(tmp_path, monkeypatch, cfg, {"H-0001": _completo(), "H-0002": _ficha(id="H-0002")})
        est = r.estado_proyecto(p)
        assert est["configuracion"]["registro_privado"] is False
        assert len(est["hallazgos"]) == 2
        shutil.rmtree(tmp_path / "p")


# --- Tablero y página ----------------------------------------------------------------

def test_el_tablero_muestra_la_reservada_sin_titulo_test_ni_aclaracion(tmp_path, monkeypatch):
    p = _proyecto(tmp_path, monkeypatch, CFG_PRIVADO, {
        "H-0001": _ficha(eje="PER"),
        "H-0002": _ficha(id="H-0002", eje="CAD", estado="corregido", probabilidad="1", dano="1"),
        "H-0003": _completo(id="H-0003", titulo="Titulo comun visible", estado="verificado",
                            encontrado="2026-12-05", aclaracion="se ve")})
    d = tab.tablero(p, "2026-12-02")
    por_id = {h["id"]: h for h in d["hallazgos"]}
    res = por_id["H-0001"]
    assert res["reservado"] is True and res["titulo"] == "Hallazgo reservado · Perímetro"
    assert res["test"] == "" and res["aclaracion"] == "" and res["owasp"] == "" and res["cwe"] == ""
    assert res["nivel"] == "alto" and res["vence"] == "2026-12-31" and res["dias_restantes"] == 29
    assert por_id["H-0002"]["titulo"] == "Hallazgo reservado · Cadena de suministro y desarrollo con agentes"
    assert por_id["H-0003"]["reservado"] is False and por_id["H-0003"]["titulo"] == "Titulo comun visible"
    assert d["reservados"] == 2 and d["registro_privado"] is True
    assert [h["id"] for h in d["ranking"]] == ["H-0001"] and d["ranking"][0]["reservado"] is True
    assert [h["id"] for h in d["bloquean"]] == ["H-0001"]
    assert not any(v is None for h in d["hallazgos"] for k, v in h.items()
                   if k not in ("vencido", "dias_restantes"))


def test_la_pagina_explica_lo_reservado_una_sola_vez_y_escapa_lo_que_dibuja():
    html = (RAIZ / "templates" / "_xsanders.html").read_text(encoding="utf-8")
    frase = "El detalle de los hallazgos reservados está en el registro privado del proyecto y vuelve acá cuando quedan verificados."
    assert html.count(frase) == 1
    assert ">Reservado<" in html and "d.reservados" in html and "f.reservado" in html
    # El ranking no enlaza un test ni muestra referencias de una reservada.
    assert "f.reservado ? ''" in html
    js = html[html.index("<script>"):]
    assert "rsv(f)" in js and "None" not in js.replace("NONE", "")


# --- El registro real del repositorio (público) -------------------------------------

# Las del primer registro reservado. La lista crece con cada hallazgo nuevo: lo que se
# exige es que estas sigan estando y que TODA ficha reservada cumpla la forma.
RESERVADAS = {"H-0010", "H-0012", "H-0018", "H-0019"} | {f"H-{n:04d}" for n in range(24, 38)}
ANTERIORES = {"H-0010", "H-0012", "H-0018", "H-0019"}


def _reservadas_reales():
    return {h["id"] for h in r.estado_proyecto("mitrabajo")["hallazgos"] if r.es_reservado(h)}


def test_el_registro_real_tiene_sus_fichas_reservadas_y_se_lee_sin_error():
    est = r.estado_proyecto("mitrabajo")
    assert est["configuracion"]["registro_privado"] is True
    assert est["configuracion"]["reservado_desde"] == "2026-12-01"
    reales = _reservadas_reales()
    assert RESERVADAS <= reales
    d = tab.tablero("mitrabajo", "2026-12-02")
    assert d["reservados"] == len(reales)
    for h in d["hallazgos"]:
        if h["reservado"]:
            assert h["titulo"].startswith("Hallazgo reservado · ")
            assert not any(v is None for k, v in h.items() if k not in ("vencido", "dias_restantes")), h["id"]


def test_ninguna_ficha_reservada_del_registro_real_lleva_cuerpo_ni_claves_de_mas():
    permitidas = set(r.CLAVES_RESERVADA) | set(r.CLAVES_RESERVADA_OPCIONALES) | set(r.CLAVES_RESERVADA_ACEPTADO)
    vistas = 0
    for f in sorted((PROY / "hallazgos").glob("H-*.md")):
        h = r.leer_archivo(f)
        if h.get("reservado") != "si":
            continue
        vistas += 1
        assert not h["cuerpo"].strip(), f"{f.name}: una ficha reservada no lleva cuerpo"
        extras = set(h) - permitidas - set(r.CLAVES_INTERNAS)
        assert not extras, f"{f.name}: claves de más {sorted(extras)}"
        assert len(f.read_text(encoding="utf-8").splitlines()) <= len(permitidas) + 2, f.name
    assert vistas == len(_reservadas_reales()) >= len(RESERVADAS)


def test_ningun_hallazgo_abierto_del_registro_real_lleva_cuerpo():
    """Lo abierto es un manual de ataque: nunca con detalle en un repositorio público."""
    for f in sorted((PROY / "hallazgos").glob("H-*.md")):
        h = r.leer_archivo(f)
        if h["estado"] == "abierto":
            assert h.get("reservado") == "si" and not h["cuerpo"].strip(), f.name
            assert "titulo" not in h and "test" not in h, f.name


def test_ninguna_corrida_publica_nombra_un_hallazgo_reservado_nuevo():
    """Las corridas con resultados que fallan no se publican en un proyecto con registro privado."""
    for f in (PROY / "corridas").glob("*.md"):
        texto = f.read_text(encoding="utf-8")
        for ident in sorted(_reservadas_reales() - ANTERIORES):
            assert ident not in texto, (f.name, ident)
