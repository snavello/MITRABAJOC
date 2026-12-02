"""QA independiente de las fichas reservadas de XSK: intentos de colar texto
libre en una ficha reservada y reglas del registro privado. Todo con registros
inventados en carpetas temporales y textos neutros."""

import pytest

from xsk.motor import registro as r

BASE = ["id: H-0099", "eje: PER", "estado: abierto", "probabilidad: 2", "dano: 3",
        "complejidad: 2", "encontrado: 2026-12-01", "reservado: si"]


def _leer(tmp_path, lineas=None, cuerpo="", archivo="H-0099.md"):
    c = tmp_path / "hallazgos"
    c.mkdir(exist_ok=True)
    (c / archivo).write_text("---\n" + "\n".join(BASE if lineas is None else lineas) + "\n---\n" + cuerpo, encoding="utf-8")
    return r.leer_hallazgos(c)


def test_la_base_pasa_y_con_crlf_tambien(tmp_path):
    assert _leer(tmp_path)[0]["id"] == "H-0099"
    c = tmp_path / "crlf"
    c.mkdir()
    (c / "H-0099.md").write_text("---\r\n" + "\r\n".join(BASE) + "\r\n---\r\n", encoding="utf-8")
    assert r.leer_hallazgos(c)[0]["id"] == "H-0099"


@pytest.mark.parametrize("extra", ["Titulo: texto de prueba", "titulo : texto de prueba",
                                   "  titulo: texto de prueba", "test: IDS-01", "owasp: A01:2025"])
def test_clave_de_mas_en_una_reservada_se_rechaza(tmp_path, extra):
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, BASE + [extra])


@pytest.mark.parametrize("valor", ["Si", "SI", "sí", '"si"', "true", "1", ""])
def test_reservado_solo_acepta_si_o_no_exactos(tmp_path, valor):
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, [l if not l.startswith("reservado") else "reservado: " + valor for l in BASE])


@pytest.mark.parametrize("cuerpo", ["<!-- texto de prueba -->", "​", "﻿", "---\ntitulo: x\n---\n", "texto de prueba"])
def test_el_cuerpo_de_una_reservada_tiene_que_estar_vacio(tmp_path, cuerpo):
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, cuerpo=cuerpo)


@pytest.mark.parametrize("campo,valor", [
    ("eje", "eje: PER texto de prueba"), ("encontrado", "encontrado: 2026-12-01 texto de prueba"),
    ("estado", "estado: abierto # texto de prueba"), ("id", "id: H-0099 texto de prueba"),
    ("complejidad", "complejidad: 2 texto de prueba"), ("explotacion_activa", "explotacion_activa: si texto de prueba")])
def test_los_valores_de_las_claves_permitidas_no_cuelan_texto(tmp_path, campo, valor):
    lineas = [l for l in BASE if not l.startswith(campo)] + [valor]
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, lineas)


@pytest.mark.parametrize("comentario", ["# texto de prueba", "    # texto de prueba"])
def test_una_reservada_no_admite_lineas_de_comentario(tmp_path, comentario):
    """El lector de cabeceras ignora las líneas `#`: sin este control serían una vía para pegar texto libre."""
    with pytest.raises(r.ErrorRegistro, match="comentario"):
        _leer(tmp_path, BASE + [comentario])


def test_un_hallazgo_comun_puede_seguir_llevando_comentarios_y_no_arrastra_la_marca(tmp_path):
    c = tmp_path / "hallazgos"
    c.mkdir()
    (c / "H-0001.md").write_text(
        "---\nid: H-0001\n# nota\ntitulo: t\neje: IDS\ntest: IDS-01\nestado: abierto\nprobabilidad: 2\ndano: 2\n"
        "complejidad: 2\nowasp: A07:2025\nasvs: V6.3.1\ncwe: CWE-1\nencontrado: 2026-01-01\ncorrida: x\n---\n", encoding="utf-8")
    (h,) = r.leer_hallazgos(c)
    assert "comentarios" not in h


@pytest.mark.parametrize("archivo", ["H-0099-nota.md", "cualquiera.md", "H-0098.md"])
def test_el_archivo_de_una_reservada_se_llama_como_su_id(tmp_path, archivo):
    with pytest.raises(r.ErrorRegistro, match="se llama exactamente"):
        _leer(tmp_path, archivo=archivo)


def test_los_datos_de_aceptacion_de_una_reservada_van_acotados(tmp_path):
    acep = [l if not l.startswith("estado") else "estado: aceptado" for l in BASE]
    assert _leer(tmp_path, acep + ["aceptado_por: SDN", "aceptado_hasta: 2027-01-01"])[0]["aceptado_por"] == "SDN"
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, acep + ["aceptado_por: " + "x" * 500, "aceptado_hasta: 2027-01-01"])
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, acep + ["aceptado_por: SDN", "aceptado_hasta: texto libre de prueba"])
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, BASE + ["aceptado_por: SDN"])   # fuera de `aceptado` no se admite


def test_una_clave_repetida_no_deja_pasar_una_prohibida(tmp_path):
    with pytest.raises(r.ErrorRegistro):
        _leer(tmp_path, BASE + ["eje: IDS", "titulo: texto de prueba"])


# --- Regla del proyecto (registro_privado) -----------------------------------------

def _comun(estado, encontrado, id="H-0001"):
    extra = "aceptado_por: x\naceptado_hasta: 2027-01-01\nmotivo: m\n" if estado == "aceptado" else ""
    return (f"---\nid: {id}\ntitulo: t\neje: IDS\ntest: IDS-01\nestado: {estado}\nprobabilidad: 3\ndano: 4\n"
            f"complejidad: 2\nowasp: A07:2025\nasvs: V6.3.1\ncwe: CWE-1\nencontrado: {encontrado}\ncorrida: x\n{extra}---\n")


def _regla(tmp_path, estado, encontrado, desde="2026-12-01"):
    c = tmp_path / "hallazgos"
    c.mkdir(exist_ok=True)
    (c / "H-0001.md").write_text(_comun(estado, encontrado), encoding="utf-8")
    r.exigir_registro_privado(r.leer_hallazgos(c), desde)


@pytest.mark.parametrize("estado,encontrado", [
    ("en_correccion", "2026-11-30"), ("corregido", "2026-11-30"), ("aceptado", "2026-11-30"),
    ("verificado", "2026-12-01"), ("verificado", "2026-12-05")])
def test_lo_que_la_regla_deja_pasar(tmp_path, estado, encontrado):
    _regla(tmp_path, estado, encontrado)


@pytest.mark.parametrize("estado,encontrado", [
    ("abierto", "2025-01-01"), ("en_correccion", "2026-12-01"), ("corregido", "2026-12-02"),
    ("aceptado", "2026-12-02")])
def test_lo_que_la_regla_rechaza_nombra_el_archivo_y_no_vuelca_el_contenido(tmp_path, estado, encontrado):
    with pytest.raises(r.ErrorRegistro) as e:
        _regla(tmp_path, estado, encontrado)
    assert "H-0001.md" in str(e.value) and "t" != str(e.value)
    assert "CWE-1" not in str(e.value) and "A07:2025" not in str(e.value)


@pytest.mark.parametrize("valor", ["Si", "SI", "true", "1"])
def test_registro_privado_solo_acepta_si_o_no_exactos(tmp_path, valor):
    (tmp_path / "configuracion.md").write_text(f"---\nregistro_privado: {valor}\nreservado_desde: 2026-12-01\n---\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro):
        r.leer_configuracion(tmp_path)


@pytest.mark.parametrize("desde", ["", "2026-13-40", "ayer", "20261201"])
def test_reservado_desde_invalido_o_ausente_se_rechaza(tmp_path, desde):
    (tmp_path / "configuracion.md").write_text(f"---\nregistro_privado: si\nreservado_desde: {desde}\n---\n", encoding="utf-8")
    with pytest.raises(r.ErrorRegistro):
        r.leer_configuracion(tmp_path)
