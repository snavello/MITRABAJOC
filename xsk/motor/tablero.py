"""Arma el resumen que la página de avance muestra, a partir del registro de
un proyecto. **Puro**: no importa nada de la app; devuelve un dict listo para
serializar a JSON. La página (en el proyecto evaluado) es solo un lector de
esto, así que cuando XSK se extraiga a su repo, la página se reescribe pero
esta función viaja igual.

Las fichas reservadas (el detalle vive en un registro privado) se muestran
sin título, test ni aclaración: solo eje, estado, riesgo y plazo.

No incluye el cuerpo de los hallazgos (que son un manual de ataque hasta que
se corrigen): solo el encabezado que hace falta para el ranking y los
conteos. El detalle de un hallazgo se lee del archivo, no de acá.
"""

from __future__ import annotations

from . import registro

# Cuántos días puede tener la última corrida de un eje, y el mapa, para que
# sigan contando como vigentes.
VIGENCIA_CORRIDA_DIAS = 30
VIGENCIA_MAPA_DIAS = 30
# "Próximo a vencer": falta esto o menos para el vencimiento del plazo.
PROXIMO_DIAS = 7


def _hallazgo_publico(h: dict, hoy=None, desde=None) -> dict:
    """Los campos de un hallazgo que la página muestra, sin el cuerpo. Con
    `hoy`, suma los días que faltan para el plazo (negativo = vencido)."""
    vence = registro.vencimiento(h, desde)
    dias = registro.dias_restantes(h, hoy, desde) if (hoy is not None and vence) else None
    reservado = registro.es_reservado(h)
    eje_nombre = registro.EJES.get(h["eje"], h["eje"])
    return {
        "reservado": reservado,
        "encontrado": h["encontrado"], "vence": vence or "",
        "dias_restantes": dias,
        "vencido": (dias < 0) if dias is not None else None,
        "explotacion_activa": registro.explotacion_activa(h),
        "id": h["id"], "eje": h["eje"], "eje_nombre": eje_nombre,
        # Una ficha reservada se nombra por su eje y nada más: el detalle vive
        # en el registro privado del proyecto.
        "titulo": f"{registro.TITULO_RESERVADO} · {eje_nombre}" if reservado else h["titulo"],
        "test": "" if reservado else h["test"], "estado": h["estado"],
        "resolucion": registro.resolucion(h["estado"]),
        "aclaracion": "" if reservado else h.get("aclaracion", ""),
        "riesgo": h["riesgo"], "nivel": h["nivel"],
        "probabilidad": h["probabilidad"], "dano": h["dano"],
        "complejidad": h["complejidad"],
        "owasp": "" if reservado else h.get("owasp", ""),
        "cwe": "" if reservado else h.get("cwe", ""),
        "corregido_en": "" if reservado else h.get("corregido_en", ""),
        "archivo": h["archivo"],
    }


def _criterio(clave: str, texto: str, estado: str, detalle: str = "") -> dict:
    return {"clave": clave, "texto": texto, "estado": estado, "detalle": detalle}


def _sin_dato(clave: str, texto: str) -> dict:
    return _criterio(clave, texto, "sin_dato", "Falta la fecha de hoy para calcularlo.")


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def _criterios_de_salida(est: dict, hoy, desde, ultima_eje: dict) -> list[dict]:
    """Los siete criterios de salida a producción. Los que dependen de la fecha
    quedan `sin_dato` si el tablero se armó sin `hoy`."""
    hallazgos = est["hallazgos"]
    ultimo = est["ultimo_por_test"]
    out = []

    # 1. Ningún Crítico ni Alto sin cerrar.
    txt = "Ningún hallazgo Crítico ni Alto sin cerrar."
    bloq = est["bloquean"]
    out.append(_criterio("sin_criticos_ni_altos", txt, "no_cumple" if bloq else "cumple",
        _plural(len(bloq), "hallazgo Crítico o Alto sin cerrar", "hallazgos Críticos o Altos sin cerrar") if bloq else ""))

    # 2. Ningún plazo vencido.
    txt = "Ningún hallazgo con el plazo de corrección vencido."
    if hoy is None:
        out.append(_sin_dato("plazos_al_dia", txt))
    else:
        venc = [h for h in hallazgos
                if (d := registro.dias_restantes(h, hoy, desde)) is not None and d < 0]
        out.append(_criterio("plazos_al_dia", txt, "no_cumple" if venc else "cumple",
            _plural(len(venc), "hallazgo con el plazo vencido", "hallazgos con el plazo vencido") if venc else ""))

    # 3. Aceptaciones vigentes.
    txt = "Toda aceptación de riesgo tiene fecha firme y no está vencida."
    if hoy is None:
        out.append(_sin_dato("aceptados_vigentes", txt))
    else:
        vencidas, sin_fecha = [], []
        for h in hallazgos:
            if h["estado"] != "aceptado":
                continue
            try:
                hasta = registro.a_fecha(h["aceptado_hasta"])
            except registro.ErrorRegistro:
                sin_fecha.append(h["id"])   # sin fecha firme: no vence nunca, así que no es una aceptación vigente
                continue
            if hasta < registro.a_fecha(hoy):
                vencidas.append(h["id"])
        partes = []
        if vencidas:
            partes.append("Vencidas: " + ", ".join(sorted(vencidas)) + ".")
        if sin_fecha:
            partes.append("Sin fecha firme: " + ", ".join(sorted(sin_fecha)) + ".")
        out.append(_criterio("aceptados_vigentes", txt, "no_cumple" if partes else "cumple", " ".join(partes)))

    # 4. Ningún test en error.
    txt = "Ningún test cuyo último resultado sea error."
    en_error = sorted(t for t, u in ultimo.items() if u["resultado"] == "error")
    out.append(_criterio("sin_tests_en_error", txt, "no_cumple" if en_error else "cumple",
        ("En error: " + ", ".join(en_error)) if en_error else ""))

    # 5. Tests de salida en paso.
    txt = "Todos los tests de salida pasaron en su última corrida."
    de_salida = [t["id"] for t in est["catalogo"] if t.get("salida") == "si"]
    faltan = [i for i in de_salida if ultimo.get(i, {}).get("resultado") != "paso"]
    if not de_salida:
        # Sin ningún test marcado como de salida el criterio no prueba nada:
        # darlo por cumplido sería salir con el requisito vacío.
        out.append(_criterio("tests_de_salida", txt, "no_cumple", "Ningún test del catálogo está marcado como de salida."))
    else:
        out.append(_criterio("tests_de_salida", txt, "no_cumple" if faltan else "cumple",
            (f"{len(de_salida) - len(faltan)} de {len(de_salida)}. Faltan: " + ", ".join(faltan)) if faltan else ""))

    # 6. Corridas vigentes por eje.
    txt = f"Todo eje con tests tiene una corrida de {VIGENCIA_CORRIDA_DIAS} días o menos."
    if hoy is None:
        out.append(_sin_dato("corridas_vigentes", txt))
    else:
        con_tests = {t["eje"] for t in est["catalogo"]}
        atrasados = []
        for eje in registro.EJES:
            if eje not in con_tests:
                continue
            u = ultima_eje.get(eje)
            if u is None:
                atrasados.append(f"{eje} (sin corridas)")
            elif (registro.a_fecha(hoy) - registro.a_fecha(u)).days > VIGENCIA_CORRIDA_DIAS:
                atrasados.append(f"{eje} (hace {_plural((registro.a_fecha(hoy) - registro.a_fecha(u)).days, 'día', 'días')})")
        out.append(_criterio("corridas_vigentes", txt, "no_cumple" if atrasados else "cumple",
            ("Atrasados: " + ", ".join(atrasados)) if atrasados else ""))

    # 7. Mapa vigente.
    txt = f"El mapa de la superficie se generó hace {VIGENCIA_MAPA_DIAS} días o menos."
    if est.get("mapa_error"):
        out.append(_criterio("mapa_vigente", txt, "no_cumple",
                             "El mapa no se pudo leer: " + est["mapa_error"]))
    elif hoy is None:
        out.append(_sin_dato("mapa_vigente", txt))
    else:
        m = est["mapa"]
        if m is None:
            out.append(_criterio("mapa_vigente", txt, "no_cumple", "No hay mapa generado."))
        else:
            dias = (registro.a_fecha(hoy) - registro.a_fecha(m["generado"])).days
            out.append(_criterio("mapa_vigente", txt,
                "cumple" if dias <= VIGENCIA_MAPA_DIAS else "no_cumple",
                "" if dias <= VIGENCIA_MAPA_DIAS else f"Generado hace {_plural(dias, 'día', 'días')}."))
    return out


def tablero(nombre: str, hoy=None) -> dict:
    """Todo lo que la página de `/entornos/xsanders` necesita, serializable.
    `hoy` (texto ISO o `date`) llega de afuera: el motor no sabe qué día es.
    Sin `hoy`, lo que depende de la fecha queda en `None` y los criterios que
    lo necesitan, en `sin_dato`."""
    est = registro.estado_proyecto(nombre)
    catalogo = est["catalogo"]
    ultimo = est["ultimo_por_test"]
    hoy_f = registro.a_fecha(hoy) if hoy is not None else None
    desde = est["configuracion"]["plazos_desde"]
    ultima_eje = est["ultima_corrida_por_eje"]

    # Catálogo por eje, con el último resultado de cada test si lo hay.
    por_eje: dict[str, list] = {e: [] for e in registro.EJES}
    for t in catalogo:
        u = ultimo.get(t["id"])
        por_eje[t["eje"]].append({
            "id": t["id"], "titulo": t["titulo"], "tipo": t["tipo"],
            "destructivo": t.get("destructivo", "no"),
            "entorno": t.get("entorno", ""),
            "salida": t.get("salida", "no"),
            "owasp": t.get("owasp", ""), "asvs": t.get("asvs", ""),
            "cwe": t.get("cwe", ""),
            "resultado": u["resultado"] if u else "sin_correr",
            "fecha": u["fecha"] if u else "",
        })

    corridas = [{
        "fecha": c["fecha"], "eje": c["eje"], "entorno": c["entorno"],
        "iteracion": c.get("iteracion", ""),
        "conteo": _conteo_resultados(c["resultados"]),
        "archivo": c["archivo"],
    } for c in est["corridas"]]

    # Todos los hallazgos, del más al menos riesgoso, con su estado de
    # resolución. La página los agrupa en Solucionado / Parcial / Pendiente /
    # Aceptado, que es lo que se mira de un vistazo (pedido de SDN).
    todos = sorted(est["hallazgos"], key=lambda h: (-h["riesgo"], h["id"]))
    por_resolucion = {"solucionado": 0, "parcial": 0, "pendiente": 0, "aceptado": 0}
    for h in est["hallazgos"]:
        por_resolucion[registro.resolucion(h["estado"])] += 1

    pub = lambda h: _hallazgo_publico(h, hoy_f, desde)  # noqa: E731
    ranking = [pub(h) for h in est["ranking"]]
    vencidos = sum(1 for h in ranking if h["vencido"] is True)
    proximos = sum(1 for h in ranking
                   if h["dias_restantes"] is not None and 0 <= h["dias_restantes"] <= PROXIMO_DIAS)

    # Antigüedad de lo que respalda el estado: última corrida por eje y mapa.
    def dias_desde(fecha):
        return (hoy_f - registro.a_fecha(fecha)).days if (hoy_f and fecha) else None
    antiguedad = {
        "por_eje": {e: {"ultima": ultima_eje.get(e) or "", "dias": dias_desde(ultima_eje.get(e))}
                    for e in registro.EJES},
        "mapa": {"generado": (est["mapa"] or {}).get("generado", ""),
                 "dias": dias_desde((est["mapa"] or {}).get("generado"))},
    }

    criterios = _criterios_de_salida(est, hoy_f, desde, ultima_eje)

    return {
        "proyecto": nombre,
        "avance": {
            "iteracion": est["avance"]["iteracion"],
            "etapa_actual": est["avance"]["etapa_actual"],
            "etapas": est["avance"]["etapas"],
        },
        "resumen": est["resumen"],
        "ranking": ranking,
        "bloquean": [pub(h) for h in est["bloquean"]],
        "hallazgos": [pub(h) for h in todos],
        "por_resolucion": por_resolucion,
        "reservados": registro.reservados(est["hallazgos"]),
        "registro_privado": est["configuracion"].get("registro_privado", False),
        "catalogo_por_eje": por_eje,
        "ejes": registro.EJES,
        "corridas": corridas,
        "plazos": {"dias": registro.PLAZOS_DIAS, "desde": desde or "",
                   "vencidos": vencidos, "proximos": proximos},
        "antiguedad": antiguedad,
        "criterios_salida": criterios,
        "puede_salir": all(c["estado"] == "cumple" for c in criterios),
    }


def _conteo_resultados(resultados: list[dict]) -> dict:
    conteo = {r: 0 for r in registro.RESULTADOS}
    for x in resultados:
        conteo[x["resultado"]] = conteo.get(x["resultado"], 0) + 1
    return conteo
