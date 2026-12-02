"""Motor de XSK: lee el catálogo, los hallazgos y las corridas de un proyecto y
calcula riesgo y ranking. **Puro**: no importa `db` ni nada de la app, así se
prueba solo y se lleva a otro repositorio sin arrastrar nada.

Todo archivo de XSK es Markdown con una cabecera de líneas `clave: valor`
entre dos `---`. No se usa YAML de verdad a propósito: no hace falta una
dependencia para leer unas pocas claves, y el formato que se puede leer a ojo es el
que sobrevive cuando la herramienta no está.

Principio "hechos, no derivados": los archivos guardan probabilidad, daño y
complejidad; el riesgo, el nivel y el ranking se calculan acá, al mostrarlos.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

from . import estandares

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "catalogo"
PROYECTOS = RAIZ / "proyectos"

# Los once ejes. Genéricos: cualquier sistema web con usuarios y datos los
# tiene, aunque en algunos un eje quede vacío en el alcance. PER y CAD se
# separaron de INF en la revisión de 2026-12 (XSSK, decisión K4): el perímetro
# es un componente con configuración propia y la cadena de suministro pasó a
# ser una categoría aparte en OWASP Top 10:2025.
EJES = {
    "IDS": "Identidad y sesiones",
    "AUT": "Autorización y aislamiento",
    "ENT": "Entradas",
    "IA": "Superficie de la IA",
    "DAT": "Datos y criptografía",
    "DIS": "Disponibilidad y abuso",
    "INF": "Infraestructura",
    "PER": "Perímetro",
    "CAD": "Cadena de suministro y desarrollo con agentes",
    "OBS": "Detección y respuesta",
    "LEY": "Protección de datos",
}

ESTADOS = ("abierto", "en_correccion", "corregido", "verificado", "aceptado")
ESTADOS_NO_CERRADOS = ("abierto", "en_correccion")

# Estado de resolución que se muestra en la página, más llano que los estados
# internos (pedido de SDN, 2026-09-20): un vistazo dice qué se arregló, qué a
# medias y qué falta. Cada hallazgo puede llevar una `aclaracion` (texto libre
# en la cabecera) que explica el "por qué" de su estado.
RESOLUCION = {
    "abierto": "pendiente",
    "en_correccion": "parcial",
    "corregido": "solucionado",
    "verificado": "solucionado",
    "aceptado": "aceptado",
}


# Plazos de corrección por nivel, en días (decisión K5). Cuentan desde que se
# encontró el hallazgo o desde que la regla rige en el proyecto, lo que sea más
# tarde. Un Bajo no tiene plazo. No hay prórroga: lo vencido se corrige o se
# acepta con fecha (`aceptado` + `aceptado_hasta`).
PLAZOS_DIAS = {"critico": 7, "alto": 30, "medio": 90, "bajo": None}


_FECHA_ISO = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})(?:[ T][0-9].*)?$")


def a_fecha(valor) -> date:
    """Una fecha ISO (`AAAA-MM-DD`, con o sin hora a continuación) o un `date`
    como `date`. El motor nunca pregunta qué día es: la fecha de hoy llega
    siempre de afuera. Lo que no tiene esa forma (`2026-10-12abc`, `20261012`,
    texto libre) se rechaza: una fecha a medias no se lee como si fuera firme."""
    if isinstance(valor, date):
        return valor if type(valor) is date else valor.date()
    m = _FECHA_ISO.match(str(valor).strip())
    try:
        if m:
            return date.fromisoformat(m.group(1))
    except ValueError:
        pass
    raise ErrorRegistro(f"fecha {valor!r} no tiene la forma AAAA-MM-DD")


def resolucion(estado: str) -> str:
    """El estado llano (solucionado/parcial/pendiente/aceptado) de un estado interno."""
    return RESOLUCION.get(estado, "pendiente")

TIPOS_TEST = ("revision", "estatico", "dinamico", "configuracion", "manual")
RESULTADOS = ("paso", "fallo", "no_aplica", "error")

# (riesgo mínimo, nivel). Se recorre de arriba a abajo.
NIVELES = ((15, "critico"), (10, "alto"), (5, "medio"), (1, "bajo"))

CLAVES_HALLAZGO = (
    "id", "titulo", "eje", "test", "estado",
    "probabilidad", "dano", "complejidad",
    "owasp", "asvs", "cwe", "encontrado", "corrida",
)
# `explotacion_activa: si|no` (opcional): hay explotación conocida en el mundo.
# Sube la urgencia en el ranking, no el riesgo.
#
# Ficha reservada (`reservado: si`): el hallazgo cuyo detalle vive en un
# registro privado. En el público queda solo lo que hace falta para contar,
# ordenar y vencer: ninguna otra clave y el cuerpo vacío. Si `estado` es
# `aceptado`, además `aceptado_por` y `aceptado_hasta` (el motivo es del
# registro privado). El nivel sale del riesgo, así que "bloquea la salida a
# producción" no necesita una clave propia.
CLAVES_RESERVADA = (
    "id", "eje", "estado", "probabilidad", "dano", "complejidad", "encontrado", "reservado",
)
CLAVES_RESERVADA_OPCIONALES = ("explotacion_activa",)
CLAVES_RESERVADA_ACEPTADO = ("aceptado_por", "aceptado_hasta")
# Lo que el motor agrega al leer un archivo: no es de la cabecera.
CLAVES_INTERNAS = ("archivo", "cuerpo", "comentarios")
TOPE_ACEPTADO_POR = 60
TITULO_RESERVADO = "Hallazgo reservado"
CLAVES_TEST = (
    "id", "eje", "titulo", "tipo", "herramienta", "entorno", "destructivo",
    "owasp", "asvs", "cwe", "activo",
)
# `salida: si|no` (opcional): para salir a producción, su último resultado
# tiene que ser `paso`.
# Dónde puede correr un test (decisión K3). `pruebas` y `demo` son solo lectura.
ENTORNOS_TEST = ("codigo", "local", "descartable", "pruebas", "demo")
ENTORNOS_SOLO_LECTURA = ("pruebas", "demo")

CLAVES_CORRIDA = ("fecha", "eje", "entorno", "iteracion")

_ID_HALLAZGO = re.compile(r"^H-\d{4}$")
_ID_TEST = re.compile(r"^[A-Z]{2,3}-\d{2}$")
# Una línea de resultado dentro de una corrida: "- IDS-01: paso — evidencia".
_LINEA_RESULTADO = re.compile(
    r"^- (?P<test>[A-Z]{2,3}-\d{2}): (?P<resultado>[a-z_]+)(?: [—-] (?P<nota>.*))?$"
)


class ErrorRegistro(ValueError):
    """Un archivo del registro está mal formado. El mensaje nombra el archivo y
    la clave: un registro que no se puede leer no es un registro."""


def leer_cabecera(texto: str) -> tuple[dict, str]:
    """Separa la cabecera `clave: valor` del cuerpo. Devuelve (cabecera, cuerpo)."""
    lineas = texto.replace("\r\n", "\n").split("\n")
    if not lineas or lineas[0].strip() != "---":
        raise ErrorRegistro("falta la cabecera (el archivo no empieza con ---)")
    cabecera: dict[str, str] = {}
    for i, linea in enumerate(lineas[1:], start=1):
        if linea.strip() == "---":
            return cabecera, "\n".join(lineas[i + 1:])
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        if ":" not in linea:
            raise ErrorRegistro(f"línea {i + 1} de la cabecera sin 'clave: valor': {linea!r}")
        clave, valor = linea.split(":", 1)
        cabecera[clave.strip()] = valor.strip()
    raise ErrorRegistro("la cabecera no se cierra (falta el segundo ---)")


def _hay_comentarios(texto: str) -> bool:
    """¿La cabecera tiene líneas de comentario (`# ...`)?"""
    for linea in texto.replace("\r\n", "\n").split("\n")[1:]:
        if linea.strip() == "---":
            return False
        if linea.lstrip().startswith("#"):
            return True
    return False


def leer_archivo(ruta: Path) -> dict:
    """Lee un archivo del registro. Devuelve la cabecera como dict, más `cuerpo`
    y `archivo`."""
    try:
        cabecera, cuerpo = leer_cabecera(ruta.read_text(encoding="utf-8"))
    except ErrorRegistro as e:
        raise ErrorRegistro(f"{ruta.name}: {e}") from None
    cabecera["cuerpo"] = cuerpo
    cabecera["archivo"] = ruta.name
    # Líneas `#` de la cabecera: se ignoran al leer, pero una ficha reservada no
    # puede llevarlas (serían texto libre que nadie mira).
    cabecera["comentarios"] = _hay_comentarios(ruta.read_text(encoding="utf-8"))
    return cabecera


def _archivos(carpeta: Path) -> list[Path]:
    """Los .md de una carpeta, sin las plantillas ni los README, en orden."""
    if not carpeta.is_dir():
        return []
    return sorted(
        p for p in carpeta.glob("*.md")
        if not p.name.startswith("_") and p.name.upper() != "README.MD"
    )


def _exigir(datos: dict, claves: tuple[str, ...]) -> None:
    faltan = [c for c in claves if not datos.get(c)]
    if faltan:
        raise ErrorRegistro(f"{datos.get('archivo', '?')}: faltan las claves {', '.join(faltan)}")


def _validar_referencias(d: dict) -> None:
    """Las claves de estándares de un test o un hallazgo. `owasp` es el Top
    10:2025 (o `-` si el test no cae en ninguna categoría) y `asvs` un
    requisito de ASVS 5.0 con su forma; las claves de la edición anterior
    (`owasp_2021`, `asvs_4`) y las de IA y agentes son opcionales, y si están
    tienen que tener formato válido."""
    a = d["archivo"]
    if d["owasp"] != "-" and not estandares.es_owasp_2025(d["owasp"]):
        raise ErrorRegistro(f"{a}: owasp {d['owasp']!r} no tiene la forma A01:2025 (Top 10:2025)")
    if not estandares.tiene_forma_asvs(d["asvs"]):
        raise ErrorRegistro(f"{a}: asvs {d['asvs']!r} no tiene la forma V6.3.1 (ASVS 5.0)")
    if d["asvs"] not in estandares.requisitos_asvs_5():
        raise ErrorRegistro(f"{a}: asvs {d['asvs']!r} no es un requisito de ASVS 5.0")
    opcionales = (
        ("owasp_2021", estandares.es_owasp_2021, "A07:2021"),
        ("asvs_4", estandares.tiene_forma_asvs, "V2.2.1"),
        ("owasp_llm", estandares.es_llm_2026, "LLM01:2026"),
        ("owasp_agentes", estandares.es_agentes, "ASI02"),
    )
    for clave, valida, ejemplo in opcionales:
        if d.get(clave) and not valida(d[clave]):
            raise ErrorRegistro(f"{a}: {clave} {d[clave]!r} no tiene la forma {ejemplo}")


def _entero_1_a_5(datos: dict, clave: str) -> int:
    try:
        valor = int(datos[clave])
    except (TypeError, ValueError):
        raise ErrorRegistro(f"{datos['archivo']}: {clave} tiene que ser un entero de 1 a 5, no {datos[clave]!r}") from None
    if not 1 <= valor <= 5:
        raise ErrorRegistro(f"{datos['archivo']}: {clave} tiene que estar entre 1 y 5, no {valor}")
    return valor


# --- Hallazgos ----------------------------------------------------------------

def es_reservado(h: dict) -> bool:
    """¿Es una ficha reservada (el detalle vive en el registro privado)?"""
    return h.get("reservado") == "si"


def _validar_comunes(h: dict) -> None:
    """Lo que valen igual un hallazgo completo y una ficha reservada."""
    if not _ID_HALLAZGO.match(h["id"]):
        raise ErrorRegistro(f"{h['archivo']}: id {h['id']!r} no tiene la forma H-0000")
    if h["eje"] not in EJES:
        raise ErrorRegistro(f"{h['archivo']}: eje {h['eje']!r} no es uno de {', '.join(EJES)}")
    if h["estado"] not in ESTADOS:
        raise ErrorRegistro(f"{h['archivo']}: estado {h['estado']!r} no es uno de {', '.join(ESTADOS)}")
    for clave in ("probabilidad", "dano", "complejidad"):
        h[clave] = _entero_1_a_5(h, clave)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", h["encontrado"]):
        raise ErrorRegistro(f"{h['archivo']}: encontrado {h['encontrado']!r} no tiene la forma AAAA-MM-DD")
    try:
        date.fromisoformat(h["encontrado"])
    except ValueError:
        raise ErrorRegistro(f"{h['archivo']}: encontrado {h['encontrado']!r} no es una fecha real") from None
    if h.get("explotacion_activa", "no") not in ("si", "no"):
        raise ErrorRegistro(f"{h['archivo']}: explotacion_activa tiene que ser 'si' o 'no', no {h['explotacion_activa']!r}")


def _validar_reservado(h: dict) -> dict:
    """Una ficha reservada lleva solo la cabecera mínima y el cuerpo vacío: así
    nadie pega detalle por descuido."""
    a = h["archivo"]
    _exigir(h, CLAVES_RESERVADA)
    permitidas = set(CLAVES_RESERVADA) | set(CLAVES_RESERVADA_OPCIONALES) | set(CLAVES_INTERNAS)
    if h.get("estado") == "aceptado":
        permitidas |= set(CLAVES_RESERVADA_ACEPTADO)
    for clave in h:
        if clave not in permitidas:
            raise ErrorRegistro(f"{a}: una ficha reservada no admite la clave {clave!r} "
                                f"(el detalle va en el registro privado)")
    if h.get("cuerpo", "").strip():
        raise ErrorRegistro(f"{a}: una ficha reservada no lleva cuerpo (el detalle va en el registro privado)")
    if h.get("comentarios"):
        raise ErrorRegistro(f"{a}: una ficha reservada no lleva líneas de comentario (el detalle va en el registro privado)")
    _validar_comunes(h)
    if a != f"{h['id']}.md":
        raise ErrorRegistro(f"{a}: el archivo de una ficha reservada se llama exactamente como su id ({h['id']}.md)")
    if h["estado"] == "verificado":
        raise ErrorRegistro(f"{a}: un hallazgo verificado deja de ser reservado: "
                            f"el detalle vuelve al registro público")
    if h["estado"] == "aceptado":
        _exigir(h, CLAVES_RESERVADA_ACEPTADO)
        if len(h["aceptado_por"]) > TOPE_ACEPTADO_POR:
            raise ErrorRegistro(f"{a}: aceptado_por tiene más de {TOPE_ACEPTADO_POR} caracteres")
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", h["aceptado_hasta"]):
            raise ErrorRegistro(f"{a}: aceptado_hasta tiene que ser una fecha AAAA-MM-DD")
    # Valores seguros para lo que una ficha no trae, así ningún lector revienta.
    h.update(titulo=TITULO_RESERVADO, test="", aclaracion="", owasp="", asvs="",
             cwe="", corrida="")
    return h


def validar_hallazgo(h: dict) -> dict:
    """Verifica un hallazgo y convierte los números. Devuelve el mismo dict."""
    if h.get("reservado", "no") not in ("si", "no"):
        raise ErrorRegistro(f"{h.get('archivo', '?')}: reservado tiene que ser 'si' o 'no', no {h['reservado']!r}")
    if es_reservado(h):
        return _validar_reservado(h)
    h.pop("comentarios", None)
    _exigir(h, CLAVES_HALLAZGO)
    _validar_comunes(h)
    if not _ID_TEST.match(h["test"]):
        raise ErrorRegistro(f"{h['archivo']}: test {h['test']!r} no tiene la forma EJE-00")
    _validar_referencias(h)
    if h["estado"] == "aceptado":
        _exigir(h, ("aceptado_por", "aceptado_hasta", "motivo"))
    return h


def riesgo(h: dict) -> int:
    return int(h["probabilidad"]) * int(h["dano"])


def nivel(valor: int) -> str:
    for minimo, nombre in NIVELES:
        if valor >= minimo:
            return nombre
    return "bajo"


def leer_hallazgos(carpeta: Path) -> list[dict]:
    """Todos los hallazgos de la carpeta, validados, con `riesgo` y `nivel`."""
    hallazgos = []
    vistos: dict[str, str] = {}
    for ruta in _archivos(carpeta):
        h = validar_hallazgo(leer_archivo(ruta))
        if h["id"] in vistos:
            raise ErrorRegistro(f"{ruta.name}: el id {h['id']} ya está en {vistos[h['id']]}")
        vistos[h["id"]] = ruta.name
        h["riesgo"] = riesgo(h)
        h["nivel"] = nivel(h["riesgo"])
        hallazgos.append(h)
    return hallazgos


def reservados(hallazgos: list[dict]) -> int:
    """Cuántos hallazgos son fichas reservadas."""
    return sum(1 for h in hallazgos if es_reservado(h))


def exigir_registro_privado(hallazgos: list[dict], reservado_desde) -> None:
    """Regla de un proyecto con `registro_privado: si` (cierra por la negativa):
    ningún hallazgo `abierto` sin reservar, y ninguno encontrado desde
    `reservado_desde` que no esté verificado ni reservado. Lo ya verificado
    puede tener su detalle a la vista. El mensaje nombra el archivo, nunca el
    contenido."""
    desde = a_fecha(reservado_desde)
    for h in hallazgos:
        if es_reservado(h):
            continue
        if h["estado"] == "abierto":
            raise ErrorRegistro(
                f"{h['archivo']}: el proyecto declara registro_privado y un hallazgo abierto "
                f"tiene que ser una ficha reservada (reservado: si, sin detalle)")
        if a_fecha(h["encontrado"]) >= desde and h["estado"] != "verificado":
            raise ErrorRegistro(
                f"{h['archivo']}: encontrado desde {desde.isoformat()} (reservado_desde) y sin verificar: "
                f"tiene que ser una ficha reservada")


def explotacion_activa(h: dict) -> bool:
    return h.get("explotacion_activa") == "si"


def ranking(hallazgos: list[dict]) -> list[dict]:
    """Los no cerrados, del más al menos urgente: primero los que tienen
    explotación activa, después riesgo descendente y, a igual riesgo,
    complejidad ascendente (primero lo más fácil)."""
    abiertos = [h for h in hallazgos if h["estado"] in ESTADOS_NO_CERRADOS]
    return sorted(abiertos, key=lambda h: (
        0 if explotacion_activa(h) else 1, -h["riesgo"], h["complejidad"], h["id"]))


def vencimiento(h: dict, desde=None) -> str | None:
    """La fecha ISO en que vence el plazo de corrección de un hallazgo no
    cerrado, o `None` (cerrado, o nivel Bajo, que no tiene plazo). La base es
    la fecha más tardía entre `encontrado` y `desde` (la fecha desde la que
    rige la regla en el proyecto)."""
    if h["estado"] not in ESTADOS_NO_CERRADOS:
        return None
    dias = PLAZOS_DIAS[h.get("nivel") or nivel(riesgo(h))]
    if dias is None:
        return None
    base = a_fecha(h["encontrado"])
    if desde:
        base = max(base, a_fecha(desde))
    return (base + timedelta(days=dias)).isoformat()


def dias_restantes(h: dict, hoy, desde=None) -> int | None:
    """Días que faltan para el vencimiento; negativo = vencido. `None` si el
    hallazgo no tiene plazo."""
    v = vencimiento(h, desde)
    if v is None:
        return None
    return (a_fecha(v) - a_fecha(hoy)).days


def resumen(hallazgos: list[dict]) -> dict:
    """Conteos para el tablero: por estado, por nivel (solo no cerrados) y por eje."""
    por_estado = {e: 0 for e in ESTADOS}
    por_nivel = {n: 0 for _, n in NIVELES}
    por_eje = {e: {"total": 0, "abiertos": 0} for e in EJES}
    for h in hallazgos:
        por_estado[h["estado"]] += 1
        por_eje[h["eje"]]["total"] += 1
        if h["estado"] in ESTADOS_NO_CERRADOS:
            por_nivel[h["nivel"]] += 1
            por_eje[h["eje"]]["abiertos"] += 1
    return {"por_estado": por_estado, "por_nivel": por_nivel, "por_eje": por_eje,
            "total": len(hallazgos)}


def bloquea_produccion(hallazgos: list[dict]) -> list[dict]:
    """Los que, según el criterio de salida, impiden salir: Críticos y Altos
    no cerrados."""
    return [h for h in ranking(hallazgos) if h["nivel"] in ("critico", "alto")]


def proximo_id(hallazgos: list[dict]) -> str:
    """El id siguiente al mayor existente. Nunca se reutiliza un número."""
    mayor = max((int(h["id"][2:]) for h in hallazgos), default=0)
    return f"H-{mayor + 1:04d}"


# --- Catálogo -----------------------------------------------------------------

def validar_test(t: dict) -> dict:
    _exigir(t, CLAVES_TEST)
    if not _ID_TEST.match(t["id"]):
        raise ErrorRegistro(f"{t['archivo']}: id {t['id']!r} no tiene la forma EJE-00")
    if t["eje"] not in EJES:
        raise ErrorRegistro(f"{t['archivo']}: eje {t['eje']!r} no es uno de {', '.join(EJES)}")
    if not t["id"].startswith(t["eje"] + "-"):
        raise ErrorRegistro(f"{t['archivo']}: el id {t['id']} no empieza por el eje {t['eje']}")
    if t["tipo"] not in TIPOS_TEST:
        raise ErrorRegistro(f"{t['archivo']}: tipo {t['tipo']!r} no es uno de {', '.join(TIPOS_TEST)}")
    if t["destructivo"] not in ("si", "no"):
        raise ErrorRegistro(f"{t['archivo']}: destructivo tiene que ser 'si' o 'no'")
    if t["entorno"] not in ENTORNOS_TEST:
        raise ErrorRegistro(f"{t['archivo']}: entorno {t['entorno']!r} no es uno de {', '.join(ENTORNOS_TEST)}")
    if t["destructivo"] == "si" and t["entorno"] in ENTORNOS_SOLO_LECTURA:
        raise ErrorRegistro(
            f"{t['archivo']}: un test destructivo no puede correr en {t['entorno']!r}: "
            f"va en local o en un entorno descartable")
    _validar_referencias(t)
    if t.get("salida", "no") not in ("si", "no"):
        raise ErrorRegistro(f"{t['archivo']}: salida tiene que ser 'si' o 'no', no {t['salida']!r}")
    if t.get("owasp_llm") and t["eje"] != "IA":
        raise ErrorRegistro(f"{t['archivo']}: owasp_llm solo va en los tests del eje IA, no en {t['eje']!r}")
    return t


def leer_catalogo(carpeta: Path = CATALOGO) -> list[dict]:
    tests = []
    vistos: dict[str, str] = {}
    for ruta in _archivos(carpeta):
        t = validar_test(leer_archivo(ruta))
        if t["id"] in vistos:
            raise ErrorRegistro(f"{ruta.name}: el id {t['id']} ya está en {vistos[t['id']]}")
        vistos[t["id"]] = ruta.name
        tests.append(t)
    return sorted(tests, key=lambda t: t["id"])


# --- Corridas -----------------------------------------------------------------

def resultados_de_corrida(cuerpo: str) -> list[dict]:
    """Las líneas `- EJE-00: resultado — nota` del cuerpo de una corrida."""
    salida = []
    for linea in cuerpo.replace("\r\n", "\n").split("\n"):
        m = _LINEA_RESULTADO.match(linea.strip())
        if not m:
            continue
        if m["resultado"] not in RESULTADOS:
            raise ErrorRegistro(f"resultado {m['resultado']!r} de {m['test']} no es uno de {', '.join(RESULTADOS)}")
        salida.append({"test": m["test"], "resultado": m["resultado"], "nota": m["nota"] or ""})
    return salida


def leer_corridas(carpeta: Path) -> list[dict]:
    """Las corridas, de la más reciente a la más vieja, cada una con `resultados`."""
    corridas = []
    for ruta in _archivos(carpeta):
        c = leer_archivo(ruta)
        _exigir(c, CLAVES_CORRIDA)
        try:
            c["resultados"] = resultados_de_corrida(c["cuerpo"])
        except ErrorRegistro as e:
            raise ErrorRegistro(f"{ruta.name}: {e}") from None
        corridas.append(c)
    return sorted(corridas, key=lambda c: c["fecha"], reverse=True)


def ultimo_resultado_por_test(corridas: list[dict]) -> dict[str, dict]:
    """Para cada test, su resultado en la corrida más reciente que lo incluyó."""
    ultimo: dict[str, dict] = {}
    for c in corridas:  # ya vienen de la más reciente a la más vieja
        for r in c["resultados"]:
            if r["test"] not in ultimo:
                ultimo[r["test"]] = {**r, "fecha": c["fecha"], "entorno": c["entorno"]}
    return ultimo


def ultima_corrida_por_eje(corridas: list[dict]) -> dict[str, str | None]:
    """Para cada eje, la fecha (`AAAA-MM-DD`) de la corrida más nueva que tiene
    al menos un resultado de ese eje, o `None`. El eje de un resultado es el
    prefijo del id de su test (`IDS-01` es de `IDS`): el `eje` que declara una
    corrida es texto libre y no sirve."""
    ultima: dict[str, str | None] = {e: None for e in EJES}
    for c in corridas:
        fecha = a_fecha(c["fecha"]).isoformat()
        for r in c["resultados"]:
            eje = r["test"].split("-")[0]
            if eje in ultima and (ultima[eje] is None or fecha > ultima[eje]):
                ultima[eje] = fecha
    return ultima


# --- Proyecto -----------------------------------------------------------------

def carpeta_proyecto(nombre: str) -> Path:
    carpeta = PROYECTOS / nombre
    if not carpeta.is_dir():
        raise ErrorRegistro(f"no existe el proyecto {nombre!r} en {PROYECTOS}")
    return carpeta


ESTADOS_ETAPA = ("pendiente", "en_curso", "hecha")
# Once etapas, de la 0 a la 10 (la 10 es la vigilancia).
ETAPAS = 11
CLAVES_AVANCE = ("iteracion", "etapa_actual") + tuple(f"etapa{n}" for n in range(ETAPAS))


def leer_avance(carpeta: Path) -> dict:
    """`avance.md` del proyecto: en qué iteración y etapa está, y el estado de
    cada una de las once. El cuerpo es el texto libre de "cómo seguir"."""
    a = leer_archivo(carpeta / "avance.md")
    _exigir(a, CLAVES_AVANCE)
    for n in range(ETAPAS):
        if a[f"etapa{n}"] not in ESTADOS_ETAPA:
            raise ErrorRegistro(f"avance.md: etapa{n} tiene que ser uno de {', '.join(ESTADOS_ETAPA)}")
    a["iteracion"] = int(a["iteracion"])
    a["etapa_actual"] = int(a["etapa_actual"])
    a["etapas"] = [a[f"etapa{n}"] for n in range(ETAPAS)]
    return a


def leer_mapa(carpeta: Path) -> dict | None:
    """La cabecera de `mapa.md`: `generado` (fecha ISO). `None` si el archivo o
    la clave faltan: un mapa que nunca se generó no revienta el tablero."""
    ruta = carpeta / "mapa.md"
    if not ruta.is_file():
        return None
    m = leer_archivo(ruta)
    if not m.get("generado"):
        return None
    try:
        a_fecha(m["generado"])
    except ErrorRegistro as e:
        raise ErrorRegistro(f"mapa.md: generado: {e}") from None
    return {"generado": m["generado"], "commit": m.get("commit", "")}


def leer_configuracion(carpeta: Path) -> dict:
    """La cabecera de `configuracion.md`. Claves que el motor usa, todas
    opcionales: `plazos_desde` (desde cuándo rigen los plazos en el proyecto),
    `registro_privado: si|no` (el detalle de lo no verificado vive en un
    registro privado y acá solo hay fichas reservadas) y `reservado_desde`
    (fecha desde la que rige esa regla; obligatoria con `registro_privado: si`)."""
    ruta = carpeta / "configuracion.md"
    cfg = leer_archivo(ruta) if ruta.is_file() else {}
    desde = cfg.get("plazos_desde") or None
    if desde:
        try:
            a_fecha(desde)
        except ErrorRegistro as e:
            raise ErrorRegistro(f"configuracion.md: plazos_desde: {e}") from None
    privado = cfg.get("registro_privado", "no") or "no"
    if privado not in ("si", "no"):
        raise ErrorRegistro(f"configuracion.md: registro_privado tiene que ser 'si' o 'no', no {privado!r}")
    reservado_desde = cfg.get("reservado_desde") or None
    if reservado_desde:
        try:
            a_fecha(reservado_desde)
        except ErrorRegistro as e:
            raise ErrorRegistro(f"configuracion.md: reservado_desde: {e}") from None
    if privado == "si" and not reservado_desde:
        raise ErrorRegistro("configuracion.md: registro_privado: si exige reservado_desde con una fecha AAAA-MM-DD")
    return {"plazos_desde": desde, "registro_privado": privado == "si",
            "reservado_desde": reservado_desde}


def estado_proyecto(nombre: str) -> dict:
    """Todo lo que la página de avance necesita, en un solo dict."""
    carpeta = carpeta_proyecto(nombre)
    configuracion = leer_configuracion(carpeta)
    hallazgos = leer_hallazgos(carpeta / "hallazgos")
    if configuracion["registro_privado"]:
        exigir_registro_privado(hallazgos, configuracion["reservado_desde"])
    corridas = leer_corridas(carpeta / "corridas")
    # Un mapa que no se puede leer no tumba el tablero: se anota el motivo y el
    # criterio `mapa_vigente` queda en no cumple. El resto del registro sí
    # falla fuerte, porque de él salen el ranking y los plazos.
    try:
        mapa, mapa_error = leer_mapa(carpeta), ""
    except ErrorRegistro as e:
        mapa, mapa_error = None, str(e)
    return {
        "proyecto": nombre,
        "avance": leer_avance(carpeta),
        "catalogo": leer_catalogo(),
        "hallazgos": hallazgos,
        "ranking": ranking(hallazgos),
        "bloquean": bloquea_produccion(hallazgos),
        "resumen": resumen(hallazgos),
        "corridas": corridas,
        "ultimo_por_test": ultimo_resultado_por_test(corridas),
        "ultima_corrida_por_eje": ultima_corrida_por_eje(corridas),
        "configuracion": configuracion,
        "mapa": mapa,
        "mapa_error": mapa_error,
    }
