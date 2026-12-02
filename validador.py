"""Motor de validación de recibos. Matchea conceptos y evalúa fórmulas.

Sin dependencias externas: solo biblioteca estándar.
Verificado contra recibos reales AEFIP (ago/sep 2024): diferencia 0.00.
"""
import re
import math
import difflib
import unicodedata
from collections import defaultdict

import cuit

TOLERANCIA_TOTALES = 1.0  # pesos

# Código que se le pone a un concepto detectado en un recibo cuando la IA no
# pudo leer su código. Ver detectar_nuevos() y detectar_provisorios().
PREFIJO_PROVISORIO = "NUEVO-"
UMBRAL_SIMILITUD = 0.75

# Aportes de ley, casi idénticos en cualquier recibo argentino en blanco
# (cambia el nombre/código que le puso cada empleador, no el %). El
# extractor (ver extractor.py) etiqueta cada línea de aporte del trabajador
# con una de estas 4 categorías cuando la reconoce con confianza; acá se
# mapean al código genérico FIJO con el que se busca/sugiere el concepto en
# el catálogo del sindicato. "jubilacion"/"pami"/"obra_social" se autocargan
# (concepto + fórmula) al dar de alta un sindicato — ver db.crear_conceptos_universales().
# "cuota_sindical" NO se autocarga (el % varía por sindicato) pero si el
# admin crea a mano un concepto genérico con este código, se beneficia del
# mismo mecanismo de sugerencia/respaldo.
CATEGORIAS_UNIVERSALES = {
    "jubilacion": "JUBILACION",
    "pami": "PAMI",
    "obra_social": "OBRASOCIAL",
    "cuota_sindical": "CUOTA_SINDICAL",
}

# Aclaración en lenguaje llano para discrepancias de aportes sujetos a tope
# de base imponible (ver TopeSS_contexto.md, puntos 2.3 y 2.5). A diferencia
# de las demás notas de discrepancia, ésta NO se agrega al `detalle` de cada
# concepto (se repetiría una vez por cada aporte con tope afectado, jubilación
# + PAMI + obra social) -- se junta una sola vez por recibo en una `alerta`
# (ver más abajo, tope_posible_explicacion).
#
# SOLO vale hacia abajo, y por eso el signo se mira antes de agregarla: que el
# tope se haya alcanzado entre dos recibos puede hacer que un empleador retenga
# de MENOS, nunca de más. Ofrecerla cuando el recibo retuvo de más es peor que
# no decir nada -- tranquiliza justo en el caso en que al trabajador le
# descontaron de más y conviene que consulte. Ese caso tiene su propia alerta
# (tope_no_aplicado, más abajo).
# Una regla con una tolerancia mayor a este monto (en pesos) deja pasar como
# "correctas" diferencias que en un aporte son reales: un lote de la Bancaria
# con tolerancia 5.000 dio OK recibos con $ 29.000 de diferencia. No se
# bloquea (cada sindicato sabe lo que hace), pero Reglas y chequeo.py lo avisan.
TOLERANCIA_AVISO = 100


def texto_tolerancia_alta(tolerancia) -> str:
    """El aviso de Reglas, o "" si la tolerancia no pasa de TOLERANCIA_AVISO."""
    t = a_numero(tolerancia)
    if t is None or t <= TOLERANCIA_AVISO:
        return ""
    return (f"Tolerancia alta: una diferencia menor a $ {t:,.0f} no se marca."
            .replace(",", "."))


def diferencias_de_topes(topes_bd: list, topes_csv: list) -> list:
    """Compara la tabla de topes de un entorno con data/topes_ss.csv (la
    referencia del repo). Cada elemento: dict con vigencia_desde y tope_maximo.
    Devuelve frases legibles: vigencias que faltan o sobran, valores distintos
    y un tope MAYOR que el del mes siguiente (un tope nunca baja)."""
    bd = {t["vigencia_desde"]: float(t["tope_maximo"]) for t in topes_bd}
    ref = {t["vigencia_desde"]: float(t["tope_maximo"]) for t in topes_csv}
    out = []
    for v in sorted(ref):
        if v not in bd:
            out.append(f"{v}: falta en la base (el CSV dice {ref[v]:,.2f})")
        elif abs(bd[v] - ref[v]) > 0.005:
            out.append(f"{v}: la base tiene {bd[v]:,.2f} y el CSV {ref[v]:,.2f}")
    for v in sorted(set(bd) - set(ref)):
        out.append(f"{v}: está en la base y no en el CSV ({bd[v]:,.2f})")
    orden = sorted(bd)
    for a, b in zip(orden, orden[1:]):
        if bd[a] > bd[b]:
            out.append(f"{a}: tope {bd[a]:,.2f} mayor que el de {b} ({bd[b]:,.2f})")
    return out


NOTA_TOPE_DISCREPANCIA = (
    "puede deberse a que tuviste más de un recibo este mes (otro empleador, "
    "un adelanto) y el tope se alcanzó entre los dos -- no se puede confirmar "
    "mirando un solo recibo."
)
NOTA_PISO_PROPORCIONAL = " También puede deberse a jornada parcial o mes incompleto."

# Los 3 que se autocargan al crear un sindicato (ver db.crear_conceptos_universales).
CONCEPTOS_UNIVERSALES = [
    {"codigo": "JUBILACION", "nombre": "Aporte jubilatorio (SIPA)", "pct": 0.11,
     "descripcion_formula": "Jubilación (SIPA) = 11% del remunerativo"},
    {"codigo": "PAMI", "nombre": "Ley 19.032 (PAMI)", "pct": 0.03,
     "descripcion_formula": "Ley 19.032 (PAMI) = 3% del remunerativo"},
    {"codigo": "OBRASOCIAL", "nombre": "Obra Social", "pct": 0.03,
     "descripcion_formula": "Obra Social = 3% del remunerativo"},
]


def normalizar(texto) -> str:
    # str() y no solo `texto or ""`: un código numérico (288 en vez de "288")
    # o cualquier valor que no sea texto hacía explotar unicodedata.normalize
    # con un TypeError. Tanto el recibo (lo devuelve un modelo) como el
    # catálogo (lo carga una persona) pueden traer una forma inesperada.
    if texto is None:
        texto = ""
    elif not isinstance(texto, str):
        texto = str(texto)
    t = unicodedata.normalize("NFD", texto)
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    return " ".join(t.upper().split())


def _norm_cuil(cuil: str) -> str:
    return cuit.normalizar(cuil)


def a_numero(valor):
    """Un importe tal como vino de la IA -> float, o None si no se puede leer.

    El extractor tiene instruccion de devolver numeros y de poner null cuando
    algo es ilegible, pero la salida de un modelo NO es un contrato: un null,
    un "1.234,56" o cualquier texto llegaban crudos hasta las sumas de mas
    abajo y reventaban con un TypeError. Como esa excepcion no la manejaba
    nadie, el trabajador terminaba viendo el 500 generico de la app ("proba
    con una foto mas nitida"), que no tenia nada que ver con la causa real.
    Todo importe que entra al motor pasa primero por aca.

    Los separadores se interpretan con el criterio argentino cuando no hay
    ambiguedad posible: coma decimal si separa 1 o 2 digitos finales, y punto
    de miles cuando hay mas de uno. Ante cualquier duda devuelve None (linea
    ilegible, se avisa) en vez de arriesgar un numero equivocado: un importe
    mal leido en silencio es peor que uno declarado ilegible.
    """
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor) if math.isfinite(valor) else None
    if not isinstance(valor, str):
        return None
    t = valor.strip().replace("\u00a0", "").replace(" ", "").replace("$", "")
    if t.startswith("(") and t.endswith(")"):   # (1.234) = negativo
        t = "-" + t[1:-1]
    if not t:
        return None
    if "," in t and "." in t:                   # el ultimo separador es el decimal
        decimal = "," if t.rfind(",") > t.rfind(".") else "."
        t = t.replace("," if decimal == "." else ".", "").replace(decimal, ".")
    elif "," in t:
        entero, _, resto = t.rpartition(",")
        t = f"{entero}.{resto}" if len(resto) in (1, 2) else t.replace(",", "")
    elif t.count(".") > 1:                      # 1.234.567 -> puntos de miles
        t = t.replace(".", "")
    try:
        n = float(t)
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def lineas_legibles(recibo: dict) -> tuple[list, list]:
    """Separa las lineas del recibo en (utilizables, ilegibles).

    Una linea sin importe numerico no se puede sumar ni comparar: queda
    afuera de los calculos y se informa aparte, en vez de contarla como $0
    (inventaria discrepancias que el recibo no tiene) o de hacer explotar la
    validacion entera por una sola linea que la IA no pudo leer.
    """
    utilizables, ilegibles = [], []
    for ln in recibo.get("lineas") or []:
        if not isinstance(ln, dict):
            continue
        importe = a_numero(ln.get("importe"))
        if importe is None:
            ilegibles.append(ln)
        else:
            utilizables.append({**ln, "importe": importe})
    return utilizables, ilegibles


# Valores de juguete para probar una expresion SIN un recibo real (ver
# error_de_expresion). Los nombres son los mismos que ve una formula al
# validar de verdad; si se agrega una variable al motor, va tambien aca.
VARIABLES_DE_PRUEBA = {
    "total_ingresos": 1000.0,
    "base_remunerativa": 1000.0,
    "c": lambda codigo: 0.0,
}


def error_de_expresion(expr: str) -> str | None:
    """None si la expresion es evaluable; si no, el motivo en castellano.

    Se usa al GUARDAR la formula (ver POST /admin/formula). Antes no se
    probaba nada al guardar, y una formula mal escrita no fallaba ahi: se
    guardaba lo mas tranquila y explotaba semanas despues en la pantalla del
    TRABAJADOR, la primera vez que llegaba un recibo que trajera ese concepto
    (una formula solo se evalua si su concepto esta en el recibo). El que veia
    el error no era el que la habia cargado.
    """
    if not (expr or "").strip():
        return "La expresión está vacía."
    ayuda_coma = (" Ojo con las comas: el decimal se escribe con punto (0.015), "
                  "no con coma.") if "," in expr else ""
    try:
        _evaluar(expr, dict(VARIABLES_DE_PRUEBA))
    except SyntaxError:
        return ("No es una expresión válida: usá punto decimal (0.015), * para "
                "multiplicar, y no escribas el signo %." + ayuda_coma)
    except NameError as e:
        nombre = str(e).split("'")[1] if "'" in str(e) else "?"
        return (f"No existe ninguna variable llamada '{nombre}'. Las que podés "
                'usar son base_remunerativa, total_ingresos y c("CODIGO").')
    except ZeroDivisionError:
        return "La expresión divide por cero."
    except Exception as e:
        return f"No se pudo evaluar ({type(e).__name__})." + ayuda_coma
    return None


def _mes(fecha: str) -> str:
    """'AAAA-MM' o 'AAAA-MM-DD' -> 'AAAA-MM' (para comparar por mes; el
    período del recibo solo tiene resolución mensual)."""
    return (fecha or "")[:7]


def formula_vigente_en(formula: dict, periodo: str) -> bool:
    """¿Esta fórmula regía en el período (AAAA-MM) del recibo?

    fecha_desde/fecha_hasta en None = sin límite de ese lado (una fórmula sin
    fechas cargadas sigue vigente siempre, igual que antes de esta feature).
    Si la fórmula SÍ tiene un límite de un lado pero no se puede determinar el
    período del recibo, no se la considera vigente para ese lado: mejor no
    chequear el concepto que aplicar una fórmula que podría no corresponder.
    """
    mp = _mes(periodo)
    desde, hasta = formula.get("fecha_desde"), formula.get("fecha_hasta")
    if desde and (not mp or mp < _mes(desde)):
        return False
    if hasta and (not mp or mp > _mes(hasta)):
        return False
    return True


def tope_vigente_en(topes: list, periodo: str) -> dict | None:
    """El tope de base imponible de la seguridad social vigente en el
    período (AAAA-MM) del recibo, o None si no hay ninguno cargado para esa
    fecha o antes -- a propósito NO se usa el más cercano (ni anterior ni
    posterior): si no hay dato, no se inventa uno.

    A diferencia de formula_vigente_en (que compara contra un rango
    desde/hasta), acá cada tope no tiene "hasta": rige desde su
    vigencia_desde hasta que empieza el siguiente. Es una búsqueda "as of":
    entre los que ya regían en el período (vigencia_desde <= período), el
    vigente es el de vigencia_desde más reciente."""
    mp = _mes(periodo)
    if not mp:
        return None
    candidatos = [t for t in topes if t.get("vigencia_desde") and t["vigencia_desde"] <= mp]
    if not candidatos:
        return None
    return max(candidatos, key=lambda t: t["vigencia_desde"])


def rangos_se_superponen(desde1, hasta1, desde2, hasta2) -> bool:
    """¿Los rangos [desde1,hasta1] y [desde2,hasta2] (AAAA-MM-DD o None = sin
    límite de ese lado) se pisan en algún período? Los límites son inclusivos:
    un rango que termina en 2020-12 y otro que empieza en 2020-12 SÍ se pisan
    (ambos vigentes ese mes)."""
    d1, h1, d2, h2 = _mes(desde1) or None, _mes(hasta1) or None, _mes(desde2) or None, _mes(hasta2) or None
    cond1 = h2 is None or d1 is None or d1 <= h2
    cond2 = h1 is None or d2 is None or d2 <= h1
    return cond1 and cond2


def _clave(valor) -> str:
    """El código tal cual, pasado a texto y sin espacios de más. Un código
    puede venir como número (del recibo) o con un espacio al final (del
    formulario del admin): sin esto, '288-001 ' y '288-001' son dos claves
    distintas y el concepto cargado no matchea nunca."""
    if valor is None:
        return ""
    return (valor if isinstance(valor, str) else str(valor)).strip()


def _alias_de(concepto: dict) -> list:
    """Los alias de un concepto, sea lo que sea que haya en la columna.

    Es JSON en la base: si por lo que sea quedó un texto suelto en vez de una
    lista, iterarlo devolvía LETRA POR LETRA y ensuciaba el índice de matcheo
    con entradas de un caracter -- sin fallar, que es lo peor: una línea del
    recibo podía matchear contra un concepto equivocado."""
    alias = concepto.get("alias")
    if isinstance(alias, str):
        return [alias]
    if not isinstance(alias, (list, tuple)):
        return []
    return list(alias)


def indexar_conceptos(conceptos: list, cuit_empleador: str = None) -> dict:
    """{codigo o alias normalizado: concepto} para matchear líneas del recibo.

    Con muchos empleadores por sindicato, un concepto puede ser específico de
    uno (`cuit_empleador` cargado) o genérico (`cuit_empleador` NULL, visible
    para cualquier recibo). Se indexan primero los genéricos y después los
    específicos del CUIT del recibo, así estos últimos pisan a los genéricos
    en caso de colisión de clave: el específico es siempre más preciso. Si no
    se pasa `cuit_empleador` (o no hay conceptos de ese CUIT), el resultado es
    el catálogo genérico de siempre.
    """
    idx = {}
    conceptos = [c for c in conceptos if isinstance(c, dict) and _clave(c.get("codigo"))]
    genericos = [c for c in conceptos if not c.get("cuit_empleador")]
    especificos = [c for c in conceptos if cuit_empleador and c.get("cuit_empleador") == cuit_empleador]
    for c in genericos + especificos:
        idx[_clave(c["codigo"])] = c
        nombre = normalizar(c.get("nombre"))
        if nombre:
            idx[nombre] = c
        for a in _alias_de(c):
            clave_alias = normalizar(a)
            if clave_alias:
                idx[clave_alias] = c
    return idx


def codigo_efectivo(concepto: dict) -> str:
    """El código que realmente controla una Formula: el propio `codigo` para
    un concepto genérico, o `codigo_generico` para uno específico de un
    empleador (así todas las variantes de distintos empleadores para "lo
    mismo" se validan con una única fórmula por sindicato, sin duplicarlas)."""
    return _clave(concepto.get("codigo_generico")) or _clave(concepto.get("codigo"))


def codigo_provisorio(descripcion) -> str:
    """El código que se le inventa a una línea que el recibo imprime SIN
    código (Galicia, por ejemplo), para darla de alta como concepto nuevo.

    Sale del nombre SIN lo que cambia de una persona o de un mes a otro: lo que
    va entre paréntesis y los números. Antes eran las 12 primeras letras del
    nombre tal cual, y «Antigüedad (16 años)» y «Antigüedad (24 años)» daban
    los dos `NUEVO-ANTIGUEDAD (`: el segundo concepto no se creaba porque "ya
    existía", la línea no encajaba con ninguno y salía de la suma de haberes
    (prueba piloto del lote bancario, 2026-11-03). Ahora las dos dan
    `NUEVO-ANTIGUEDAD` y encajan con el mismo concepto."""
    t = normalizar(descripcion)
    sin_variable = re.sub(r"\([^)]*\)", " ", t)
    sin_variable = " ".join(re.sub(r"[$%]|\d+(?:[.,/]\d+)*", " ", sin_variable).split())
    return f"{PREFIJO_PROVISORIO}{(sin_variable or t)[:24]}"


def _concepto_de_linea(ln: dict, idx: dict):
    """El concepto del catálogo para una línea: por código, por nombre o alias
    y, si la línea no trae código, por el código provisorio que se le habría
    inventado al darla de alta."""
    codigo = _clave(ln.get("codigo"))
    concepto = idx.get(codigo) or idx.get(normalizar(ln.get("descripcion")))
    if not concepto and not codigo:
        concepto = idx.get(codigo_provisorio(ln.get("descripcion")))
    return concepto


def generico_de_categoria(categoria_universal, conceptos) -> dict | None:
    """El concepto GENÉRICO del sindicato para una categoría universal que
    puso la IA (jubilación, PAMI, obra social, cuota sindical), o None.

    Primero por el código universal (`CATEGORIAS_UNIVERSALES`). Para la cuota
    sindical, si el sindicato no tiene un `CUOTA_SINDICAL`, el concepto
    genérico que marcó como cuota de afiliación (`categoria_sindical =
    "afiliacion"`), si hay uno solo: así se llama en La Bancaria (`CUOTA`) y en
    cualquier sindicato dado de alta a mano. Antes la cuota de un banco nuevo
    no se vinculaba nunca y su regla decía «el recibo no incluye la cuota».
    Si además hay un genérico de convenio (aporte solidario), no se elige: la
    etiqueta de la IA no distingue uno de otro."""
    codigo = CATEGORIAS_UNIVERSALES.get(categoria_universal)
    if not codigo:
        return None
    valores = conceptos.values() if isinstance(conceptos, dict) else conceptos
    genericos = {id(c): c for c in valores if isinstance(c, dict) and not c.get("cuit_empleador")}
    for c in genericos.values():
        if _clave(c.get("codigo")) == codigo:
            return c
    if categoria_universal == "cuota_sindical":
        cuotas = [c for c in genericos.values() if c.get("categoria_sindical") == "afiliacion"]
        de_convenio = [c for c in genericos.values() if c.get("categoria_sindical") == "convenio"]
        # Para la IA, el aporte solidario de convenio (el del no afiliado) también
        # es "un aporte al gremio". Si el sindicato tiene cargados los dos, la
        # etiqueta no alcanza para saber cuál es: no se elige, y la línea queda
        # pendiente para que el sindicato la confirme en Conceptos.
        if len(cuotas) == 1 and not de_convenio:
            return cuotas[0]
    return None


def es_cuota_de_afiliacion(codigo, conceptos) -> bool:
    """¿El código de esta regla es la cuota sindical del sindicato? El genérico
    marcado como cuota de afiliación, o el código universal de la cuota."""
    codigo = _clave(codigo)
    if codigo == CATEGORIAS_UNIVERSALES["cuota_sindical"]:
        return True
    return any(isinstance(c, dict) and not c.get("cuit_empleador")
               and _clave(c.get("codigo")) == codigo and c.get("categoria_sindical") == "afiliacion"
               for c in conceptos)


def trae_aporte_solidario(lineas: list, matcheadas: list) -> bool:
    """¿El recibo trae un aporte solidario de convenio (el que paga el no
    afiliado)? Por el concepto (`categoria_sindical = "convenio"`) o por el
    nombre impreso."""
    if any((m.get("concepto") or {}).get("categoria_sindical") == "convenio" for m in matcheadas):
        return True
    return any("SOLIDARI" in normalizar(ln.get("descripcion")) for ln in lineas if isinstance(ln, dict))


def detalle_cuota_faltante(con_solidario: bool) -> str:
    """El texto de una cuota sindical que el recibo no trae (definido por SDN,
    2026-11-03): la regla se le exige a todos, y el texto dice qué pasó."""
    return ("Con aporte solidario, sin cuota de aporte sindical." if con_solidario
            else "Sin cuota de aporte sindical.")


def matchear_lineas(lineas: list, idx: dict):
    """Matchea cada línea del recibo contra el catálogo (por código o por
    nombre/alias normalizado). Si una línea no matchea así pero la IA la
    etiquetó con una categoría universal (ver CATEGORIAS_UNIVERSALES) y el
    sindicato tiene el concepto genérico correspondiente, se la matchea IGUAL
    contra ese concepto — red de seguridad para un empleador recién agregado
    que todavía no tiene ningún concepto propio cargado. Esas líneas quedan
    marcadas con "chequeo_automatico": True para que quede claro que no pasó
    por el catálogo curado del sindicato."""
    matcheadas, desconocidas = [], []
    for ln in lineas:
        concepto = _concepto_de_linea(ln, idx)
        automatico = False
        generico = generico_de_categoria(ln.get("categoria_universal"), idx)
        if not concepto:
            concepto = generico
            automatico = concepto is not None
        elif (generico and concepto.get("cuit_empleador") and concepto.get("pendiente_revision")
              and not concepto.get("codigo_generico")
              and _clave(generico.get("codigo")) != _clave(concepto.get("codigo"))):
            # El concepto del banco todavía sin revisar y sin vincular, pero la
            # IA dijo qué es (la cuota de un banco nuevo, típicamente): se
            # valida contra la regla del genérico, marcado como automático,
            # hasta que el sindicato lo revise.
            concepto = {**concepto, "codigo_generico": generico.get("codigo")}
            automatico = True
        if concepto:
            entrada = {**ln, "concepto": concepto}
            if automatico:
                entrada["chequeo_automatico"] = True
            matcheadas.append(entrada)
        else:
            desconocidas.append(ln)
    return matcheadas, desconocidas


# ----------------------------------------------- zonas del recibo y reintegros
# Un recibo tiene dos zonas: los HABERES (los que forman el total de
# remuneraciones) y los DESCUENTOS. A qué zona pertenece una línea lo dice
# DÓNDE está impresa, nunca el signo de su importe. El signo solo dice si,
# dentro de su zona, la línea va en el sentido de la zona o al revés:
#
#   - Un importe con el signo CONTRARIO al de los descuentos, impreso ENTRE los
#     descuentos, es un REINTEGRO: plata que se le devuelve al trabajador
#     (Impuesto a las Ganancias retenido de más, aportes, un descuento
#     indebido de otro mes). No es remuneración: no suma al bruto ni lleva
#     aportes, y entra directo al neto. Muchos recibos imprimen el "Total
#     descuentos" ya neto de reintegros.
#   - Un importe negativo impreso ENTRE los haberes (inasistencias, ajuste de
#     un mes anterior) es un haber que resta: baja el bruto y la base de los
#     aportes. No es un descuento.
#
# Antes se decidía por el signo, y un reintegro de Ganancias de $62.949,21 en
# un recibo de AEFIP de febrero de 2015 terminó dado de alta como haber
# REMUNERATIVO: inflaba el bruto, la base de los aportes y desarmaba los
# chequeos de totales (reportado por SDN el 2026-10-11).
#
# El "signo de los descuentos" no es fijo: cada recibo tiene el suyo. La IA
# transcribe el signo tal como está impreso, y hay recibos que imprimen los
# descuentos en negativo y otros que los imprimen sin signo, en su columna. Lo
# define la mayoría de los aportes de ley (jubilación, PAMI, obra social, cuota
# sindical), que son descuentos por definición; sin ninguno, la mayoría de la
# zona; ante un empate, negativo, que es lo que le pide el extractor a la IA.
SECCIONES = ("haberes", "no_remunerativos", "descuentos")


def seccion_de(linea) -> str | None:
    """La sección del recibo donde la IA vio impresa la línea (ver
    extractor.ESQUEMA), o None si no la dijo o dijo algo que no es una."""
    s = linea.get("seccion") if isinstance(linea, dict) else None
    if not isinstance(s, str):
        return None
    s = "_".join(s.strip().lower().replace("-", " ").split())
    return s if s in SECCIONES else None


def _zona_leida(linea) -> str:
    """'ingreso' o 'descuento' de una línea tal como se leyó, sin catálogo:
    por su sección y, solo si la IA no la dijo, por el signo."""
    seccion = seccion_de(linea)
    importe = a_numero(linea.get("importe")) or 0
    # Un aporte del trabajador (jubilación, PAMI, obra social, cuota sindical)
    # con importe positivo es un descuento aunque la IA no lo haya ubicado
    # entre los descuentos: en una tabla única con columnas Haberes /
    # Descuentos y sin encabezados de sección, los descuentos vienen como
    # positivos y la sección sale mal o en null (BBVA, lote bancario,
    # 2026-11-05). Un aporte negativo no se toca: sigue por su sección/signo.
    if linea.get("tipo") == "aporte_trabajador" and importe > 0 and seccion != "descuentos":
        return "descuento"
    if seccion:
        return "descuento" if seccion == "descuentos" else "ingreso"
    return "descuento" if importe < 0 else "ingreso"


def _zona_catalogo(m) -> str:
    """El tipo de una línea ya matcheada: lo dice el catálogo del sindicato.

    Salvo que el concepto esté PENDIENTE de revisión: ese tipo no lo decidió
    nadie, lo dedujo la app al darlo de alta (hasta 2026-10 por el signo,
    que es justo como un reintegro de Ganancias quedó cargado como haber).
    Ahí manda lo que dice el recibo de esta línea, si lo dice."""
    concepto = m["concepto"]
    seccion = seccion_de(m)
    if concepto.get("pendiente_revision") and seccion:
        return "descuento" if seccion == "descuentos" else "ingreso"
    return concepto.get("tipo")


def dice_no_remunerativo(descripcion) -> bool:
    """¿El nombre impreso dice que no es remunerativo? («Compensación no
    remunerativa», «Suma no rem.», «Asig. no remunerativa»). Es el término
    legal y los bancos lo escriben en el nombre aunque lo impriman en la
    misma columna que los haberes (Galicia, prueba del lote bancario,
    2026-11-03)."""
    t = normalizar(descripcion).replace(".", " ")
    return "NO REMUNERATIV" in t or " NO REM " in f" {t} " or "NO REMUN" in t


def _es_remunerativa(m) -> bool:
    """¿Suma a la base de los aportes esta línea de haberes? Lo dice el
    concepto si es un haber del catálogo ya REVISADO por el sindicato. Si el
    concepto está pendiente de revisión (lo dio de alta la IA con lo que vio
    en un recibo), mandan el recibo: no suma si está impresa entre los no
    remunerativos o si su nombre dice que no es remunerativa. Si está entre
    los haberes por lo que leyó la IA y no por el catálogo (un concepto
    cargado como descuento), la marca de remunerativo de ese concepto no
    significa nada y lo dice la sección: la columna de no remunerativos no
    suma."""
    concepto = m["concepto"]
    if concepto.get("tipo") == "ingreso" and not concepto.get("pendiente_revision"):
        return bool(concepto.get("remunerativo", True))
    if seccion_de(m) == "no_remunerativos" or dice_no_remunerativo(m.get("descripcion")):
        return False
    if concepto.get("tipo") == "ingreso":
        return bool(concepto.get("remunerativo", True))
    return True


def _es_aporte_de_ley(linea) -> bool:
    if linea.get("tipo") == "aporte_trabajador":
        return True
    if linea.get("categoria_universal") in CATEGORIAS_UNIVERSALES:
        return True
    concepto = linea.get("concepto")
    return bool(concepto) and codigo_efectivo(concepto) in CATEGORIAS_UNIVERSALES.values()


def signo_de_los_descuentos(lineas_descuento: list) -> int:
    """-1 si en ESTE recibo los descuentos vienen en negativo, +1 si vienen
    sin signo. Las líneas ya con el importe como número."""
    con_importe = [ln for ln in lineas_descuento if ln["importe"]]
    pool = [ln for ln in con_importe if _es_aporte_de_ley(ln)] or con_importe
    positivos = sum(1 for ln in pool if ln["importe"] > 0)
    return 1 if positivos * 2 > len(pool) else -1


def repartir_por_zona(lineas: list, zona_de) -> dict:
    """Reparte las líneas (con el importe ya como número) en haberes,
    descuentos, reintegros y otras, según `zona_de(linea)` -> 'ingreso' |
    'descuento' | otra cosa. ÚNICA implementación de la regla de los
    reintegros: la usan la validación, la pantalla de confirmar y la
    detección de conceptos nuevos.

    `neto` es la suma con el signo de cada zona (haberes como vienen,
    descuentos restando, reintegros sumando); `descuentos` y `reintegros`
    son montos positivos."""
    zonas = [zona_de(ln) for ln in lineas]
    signo = signo_de_los_descuentos([ln for ln, z in zip(lineas, zonas) if z == "descuento"])
    haberes, descuentos, reintegros, otras = [], [], [], []
    for ln, zona in zip(lineas, zonas):
        if zona == "ingreso":
            haberes.append(ln)
        elif zona == "descuento":
            (reintegros if ln["importe"] * signo < 0 else descuentos).append(ln)
        else:
            otras.append(ln)
    total_descuentos = sum(abs(ln["importe"]) for ln in descuentos)
    total_reintegros = sum(abs(ln["importe"]) for ln in reintegros)
    return {
        "haberes": haberes, "descuentos": descuentos,
        "reintegros": reintegros, "otras": otras, "signo": signo,
        "total_haberes": sum(ln["importe"] for ln in haberes),
        "total_descuentos": total_descuentos,
        "total_reintegros": total_reintegros,
        "neto": (sum(ln["importe"] for ln in haberes) - total_descuentos
                 + total_reintegros + sum(ln["importe"] for ln in otras)),
    }


def totales_leidos(recibo: dict) -> dict:
    """Ingresos, descuentos, reintegros y neto sumando las líneas TAL COMO SE
    LEYERON, antes de cruzarlas con el catálogo: es lo que muestra la
    pantalla de confirmar. Antes eso lo sumaba el navegador por el signo, y un
    reintegro aparecía como ingreso desde el primer paso."""
    lineas, _ = lineas_legibles(recibo)
    z = repartir_por_zona(lineas, _zona_leida)
    return {
        "ingresos": round(z["total_haberes"], 2),
        "descuentos": round(z["total_descuentos"], 2),
        "reintegros": round(z["total_reintegros"], 2),
        "neto": round(z["neto"], 2),
    }


def _zona_impresa(m) -> str | None:
    """'ingreso' o 'descuento' según DÓNDE leyó la IA la línea, o None."""
    seccion = seccion_de(m)
    if seccion is None:
        return None
    return "descuento" if seccion == "descuentos" else "ingreso"


def _cierra(calculado, impreso) -> bool:
    return abs(round(calculado - impreso, 2)) <= TOLERANCIA_TOTALES


def _total_haberes(zonas: dict) -> float | None:
    """Lo que se compara contra el total de remuneraciones impreso. Sin
    ningún haber reconocido, None: ese chequeo no dice nada (la validación
    usa ahí el impreso como base aproximada)."""
    return zonas["total_haberes"] if zonas["haberes"] else None


def controlar_totales(zonas: dict, impresos: dict) -> dict:
    """¿Cierran las sumas de ESTE reparto contra los totales impresos?

    Por cada total, True / False, o None si el recibo no lo trae (o no se
    pudo leer). El de descuentos se compara SIN signo -- que esté impreso
    con o sin el menos es presentación, igual que en cada línea -- y, si hay
    reintegros, vale cualquiera de las dos formas de imprimirlo: solo los
    descuentos, o los descuentos menos los reintegros (un recibo de AEFIP
    imprime 46.460,13 = 62.949,21 de reintegro - 16.489,08 de descuentos);
    `descuentos_neto_de_reintegros` dice si cerró de la segunda forma.

    Es la ÚNICA implementación de este control: la usan los chequeos de
    totales de `validar` y el arbitraje entre el catálogo y el recibo."""
    rem, neto, desc = (impresos.get("remuneraciones"), impresos.get("neto"),
                       impresos.get("descuentos"))
    haberes = _total_haberes(zonas)
    r = {
        "remuneraciones": None if rem is None or haberes is None else _cierra(haberes, rem),
        "neto": None if neto is None else _cierra(zonas["neto"], neto),
        "descuentos": None, "descuentos_neto_de_reintegros": False,
    }
    if desc is not None:
        if _cierra(zonas["total_descuentos"], abs(desc)):
            r["descuentos"] = True
        elif zonas["reintegros"] and _cierra(
                abs(zonas["total_descuentos"] - zonas["total_reintegros"]), abs(desc)):
            r["descuentos"] = True
            r["descuentos_neto_de_reintegros"] = True
        else:
            r["descuentos"] = False
    return r


def _fallas(control: dict) -> tuple[int, int]:
    """(totales que no cierran, totales que se pudieron controlar)."""
    valores = [control[k] for k in ("remuneraciones", "descuentos", "neto")]
    return sum(1 for v in valores if v is False), sum(1 for v in valores if v is not None)


def clasificacion_vista(conteos: dict) -> dict | None:
    """Qué rubro sugieren los recibos para un concepto, a partir de cuántas
    veces la IA lo leyó en cada sección ({"haberes": n, "descuentos": n,
    "no_remunerativos": n}). None si no hay datos o si empatan: no se
    propone nada que los recibos no digan con claridad.

    Un reintegro (Ganancias o aportes devueltos) se lee entre los
    descuentos y por eso se propone como descuento: el sistema lo reconoce
    como reintegro por el signo, el mes que venga así (ver repartir_por_zona)."""
    hab = conteos.get("haberes", 0)
    no_rem = conteos.get("no_remunerativos", 0)
    desc = conteos.get("descuentos", 0)
    if desc == hab + no_rem:
        return None
    if desc > hab + no_rem:
        return {"tipo": "descuento", "remunerativo": False, "veces": desc,
                "total": desc + hab + no_rem}
    return {"tipo": "ingreso", "remunerativo": hab >= no_rem, "veces": hab + no_rem,
            "total": desc + hab + no_rem}


import ast as _ast
import operator as _op

_BINOPS = {_ast.Add: _op.add, _ast.Sub: _op.sub, _ast.Mult: _op.mul,
           _ast.Div: _op.truediv, _ast.Mod: _op.mod, _ast.Pow: _op.pow}
_UNARIOS = {_ast.UAdd: _op.pos, _ast.USub: _op.neg}


def _ev_nodo(nodo, variables):
    """Evalúa UN nodo del árbol de la fórmula. Solo permite lo que una
    fórmula del catálogo necesita; cualquier otra cosa levanta SyntaxError."""
    if isinstance(nodo, _ast.Constant):
        # Solo números. Un string suelto (o bool) no es una fórmula válida;
        # los strings solo valen como el código dentro de c("...").
        if isinstance(nodo.value, bool) or not isinstance(nodo.value, (int, float)):
            raise SyntaxError("solo se permiten números")
        return nodo.value
    if isinstance(nodo, _ast.Name):
        if nodo.id not in variables:
            raise NameError(f"name '{nodo.id}' is not defined")
        return variables[nodo.id]
    if isinstance(nodo, _ast.BinOp) and type(nodo.op) in _BINOPS:
        return _BINOPS[type(nodo.op)](_ev_nodo(nodo.left, variables),
                                      _ev_nodo(nodo.right, variables))
    if isinstance(nodo, _ast.UnaryOp) and type(nodo.op) in _UNARIOS:
        return _UNARIOS[type(nodo.op)](_ev_nodo(nodo.operand, variables))
    if isinstance(nodo, _ast.Call):
        # Única llamada permitida: c("CODIGO") con un string literal.
        if (isinstance(nodo.func, _ast.Name) and nodo.func.id == "c"
                and "c" in variables and len(nodo.args) == 1 and not nodo.keywords
                and isinstance(nodo.args[0], _ast.Constant)
                and isinstance(nodo.args[0].value, str)):
            return variables["c"](nodo.args[0].value)
        raise SyntaxError("llamada no permitida")
    raise SyntaxError("expresión no permitida")


def _evaluar(expr: str, variables: dict) -> float:
    """Evalúa una fórmula del catálogo sin usar la función incorporada de
    Python (XSK H-0005).

    Antes se evaluaba con __builtins__ vacío, que NO es un sandbox: desde un
    literal se llega a las clases del intérprete por dunders y se ejecuta
    código arbitrario. Como la fórmula la escribe un admin de sindicato
    (`/admin/formula`), eso era ejecución de código en el servidor
    multi-tenant. Ahora se parsea a un árbol y se recorre a mano, permitiendo
    solo números, las variables provistas (total_ingresos, base_remunerativa),
    aritmética y la función c("CODIGO"). Se conservan los tipos de excepción
    (SyntaxError/NameError/ZeroDivisionError) que espera error_de_expresion()."""
    # .strip(): en modo "eval" ast.parse NO tolera espacios/saltos al inicio
    # (da IndentationError), cosa que la función incorporada sí aceptaba. Una
    # fórmula guardada como "  0.03*total_ingresos " tiene que evaluar igual.
    arbol = _ast.parse((expr or "").strip(), mode="eval")
    return float(_ev_nodo(arbol.body, variables))


def cuil_impreso_con_error(cuil_leido, cuil_sesion) -> bool:
    """¿El CUIL impreso es el de la persona con el dígito verificador mal?
    Diez primeros dígitos iguales a los de la sesión y un verificador que no
    cumple el módulo 11 (la sesión sí). Es un error de quien hizo el recibo:
    un CUIL inválido no es de nadie, así que no es "otra persona" (tirada de
    40 del lote bancario, 2026-11-04: Nación imprimió 27-34070910-0 en vez de
    27-34070910-7)."""
    a, b = _norm_cuil(cuil_leido), _norm_cuil(cuil_sesion)
    return (len(a) == 11 and len(b) == 11 and a != b and a[:10] == b[:10]
            and not cuit.es_valido(a) and cuit.es_valido(b))


def cuil_impreso_invalido(candidatos, cuil_sesion) -> str | None:
    """De lo leído en el documento (lo que leyó la IA, lo que leyó el tapado),
    el primer CUIL que sea el de la sesión con el verificador mal, con guiones;
    o None."""
    for c in candidatos or []:
        if cuil_impreso_con_error(c, cuil_sesion):
            d = _norm_cuil(c)
            return f"{d[:2]}-{d[2:10]}-{d[10]}"
    return None


def detalle_cuil_impreso(impreso: str, cuil_sesion: str) -> str:
    d = _norm_cuil(cuil_sesion)
    return (f"Tu recibo trae el CUIL mal impreso: dice {impreso} y el tuyo es "
            f"{d[:2]}-{d[2:10]}-{d[10]}. El recibo se verificó igual, pero conviene "
            "pedirle a tu empleador que lo corrija: un CUIL mal cargado puede "
            "afectar tus aportes.")


def cuiles_distintos(cuil_leido, cuil_sesion) -> bool:
    """¿Dos CUIL son distintos, normalizados? (Si alguno falta, no se puede
    afirmar que no coinciden -> False: no se bloquea con datos incompletos,
    solo ante una discrepancia real y verificable.)

    Está separado de cuil_no_coincide() porque el comprobante de aportes de
    ARCA trae el CUIL suelto y no adentro de un recibo: el criterio de
    comparación tiene que ser UNO solo para los dos documentos que sube el
    trabajador.
    """
    a, b = _norm_cuil(cuil_leido), _norm_cuil(cuil_sesion)
    if cuil_impreso_con_error(a, b):
        return False        # la misma persona, con el verificador mal impreso
    return bool(a and b and a != b)


def cuil_no_coincide(recibo: dict, cuil_sesion: str) -> bool:
    """¿El CUIL que leyó la IA del recibo es distinto del de la sesión?"""
    return cuiles_distintos((recibo.get("empleado") or {}).get("cuil"), cuil_sesion)


def _resultado_bloqueado_por_cuil(recibo: dict, cuil_sesion: str) -> dict:
    cuil_recibo = _norm_cuil((recibo.get("empleado") or {}).get("cuil"))
    cuil_sesion_norm = _norm_cuil(cuil_sesion)
    return {
        "periodo": recibo.get("periodo"),
        "cuil": cuil_recibo,
        "estado": "CUIL_NO_COINCIDE",
        "bloqueado": True,
        "formulas_validadas": [],
        "discrepancias": [{
            "tipo": "cuil_no_coincide",
            "detalle": f"Este recibo pertenece al CUIL {cuil_recibo}, pero iniciaste sesión "
                       f"con el CUIL {cuil_sesion_norm}. No se hizo ningún chequeo: subí tu "
                       "propio recibo para verificarlo.",
        }],
        "avisos": [], "alertas": [],
        "retencion_sindical": {"convenio": 0.0, "afiliacion": 0.0, "total": 0.0},
        "reintegros": [],
        "totales": {"remunerativo": 0.0, "ingresos": 0.0, "descuentos": 0.0,
                    "reintegros": 0.0, "neto": 0.0},
    }


def validar(conceptos: list, formulas: list, recibo: dict, tope_sindical_pct: float = 2.0,
            cuil_sesion: str = None, topes: list = None) -> dict:
    # El CUIL que leyó la IA del recibo tiene que ser el mismo que el de la
    # sesión (no el que diga el trabajador). Si no coincide, se corta ACÁ: no
    # se matchea, no se evalúa ninguna fórmula, no se detecta ninguna
    # discrepancia de monto — evita validar/enviar el recibo de otra persona,
    # a propósito o por error.
    if cuil_no_coincide(recibo, cuil_sesion):
        return _resultado_bloqueado_por_cuil(recibo, cuil_sesion)

    cuit_empleador = _norm_cuil((recibo.get("empleador") or {}).get("cuit"))
    idx = indexar_conceptos(conceptos, cuit_empleador)
    # Nada de lo que devolvio la IA se usa crudo: los importes se pasan a
    # numero y lo que no se pueda leer queda afuera (ver lineas_legibles).
    lineas, lineas_ilegibles = lineas_legibles(recibo)
    impresos = {k: a_numero(v) for k, v in (recibo.get("totales_impresos") or {}).items()}
    matcheadas, desconocidas = matchear_lineas(lineas, idx)

    # Zona de cada línea, y cuáles de las de descuentos son reintegros: ver
    # repartir_por_zona. Un reintegro no está en `ingresos`, así que no suma
    # al bruto ni a la base de los aportes.
    zonas = repartir_por_zona(matcheadas, _zona_catalogo)
    # Catálogo contra recibo. Si un concepto YA REVISADO está cargado en un
    # rubro y la IA lo leyó impreso en el otro (alguien confirmó como haber
    # una devolución de Ganancias), deciden los totales impresos: se usa lo
    # que dice el recibo SOLO si así cierran todos los que se pueden
    # controlar y con el catálogo no. Si los totales no lo deciden (no están,
    # o no cierran de ninguna de las dos formas), manda el catálogo, que es
    # del sindicato. Cuando gana el recibo se avisa, para que lo corrijan.
    mal_clasificados = []
    en_conflicto = [m for m in matcheadas
                    if _zona_catalogo(m) in ("ingreso", "descuento")
                    and _zona_impresa(m) not in (None, _zona_catalogo(m))]
    if en_conflicto:
        ids = {id(m) for m in en_conflicto}
        segun_recibo = repartir_por_zona(
            matcheadas, lambda m: _zona_impresa(m) if id(m) in ids else _zona_catalogo(m))
        fallas_recibo, controlados = _fallas(controlar_totales(segun_recibo, impresos))
        fallas_catalogo, _ = _fallas(controlar_totales(zonas, impresos))
        if controlados and fallas_recibo == 0 and fallas_catalogo > 0:
            zonas, mal_clasificados = segun_recibo, en_conflicto
    ingresos, descuentos, reintegros = zonas["haberes"], zonas["descuentos"], zonas["reintegros"]
    for m in reintegros:
        m["reintegro"] = True
    # Las fórmulas siempre apuntan a un código genérico (ver codigo_efectivo):
    # un concepto específico de un empleador aporta su importe bajo ESE código,
    # no bajo el propio, para que una sola fórmula controle a todos los
    # empleadores sin tener que duplicarla por cada variante.
    importe_por_codigo = {codigo_efectivo(m["concepto"]): m["importe"] for m in matcheadas}
    # Códigos que solo matchearon por la red de seguridad de categoría
    # universal (ver matchear_lineas) — para avisar en el resultado que ESE
    # chequeo puntual no pasó por el catálogo curado del sindicato.
    codigos_automaticos = {codigo_efectivo(m["concepto"]) for m in matcheadas if m.get("chequeo_automatico")}

    total_ingresos = sum(m["importe"] for m in ingresos)
    base_remunerativa = sum(m["importe"] for m in ingresos if _es_remunerativa(m))
    # Si no matcheó NINGÚN ingreso (típico junto con la red de seguridad de
    # categoría universal: un sindicato que solo cargó los 3 conceptos
    # genéricos de descuento, sin ningún concepto de haberes para este
    # empleador), la base remunerativa da 0 y las fórmulas de % terminan
    # comparando contra $0 — una discrepancia falsa, no real. Se usa el total
    # de remuneraciones IMPRESO en el recibo como aproximación: mejor una
    # base aproximada que compararlo todo contra cero.
    base_aproximada = False
    if not ingresos:
        impreso_remuneraciones = impresos.get("remuneraciones")
        if impreso_remuneraciones is not None:
            total_ingresos = impreso_remuneraciones
            base_remunerativa = impreso_remuneraciones
            base_aproximada = True

    variables = {
        "total_ingresos": total_ingresos,
        "base_remunerativa": base_remunerativa,
        "c": lambda codigo: importe_por_codigo.get(codigo, 0.0),
    }

    resultados, discrepancias = [], []

    # Un mismo target puede tener varias fórmulas históricas (vigencias que no
    # se superponen, se garantiza al cargar/editar — ver rangos_se_superponen).
    # Para este recibo se usa la que regía en SU período, no la fórmula
    # actual. Si ninguna estaba vigente en ese período, el concepto
    # simplemente no se chequea (no se inventa una discrepancia de monto).
    formulas_por_target = defaultdict(list)
    for f in formulas:
        formulas_por_target[f["target"]].append(f)
    periodo_recibo = recibo.get("periodo")

    # Base imponible con tope: el mismo tope (vigente en el período de ESTE
    # recibo) se usa para todas las fórmulas sujetas a tope, así que se
    # busca una sola vez, no por fórmula. Sin tope cargado para el período
    # no se usa el más cercano (ver tope_vigente_en): se evalúa igual con
    # la base sin topear, y se avisa después del loop (alertas).
    topes = topes or []
    tope_periodo = tope_vigente_en(topes, periodo_recibo)
    conceptos_con_tope = []  # descripciones de las fórmulas sujetas a tope evaluadas, para las alertas
    formulas_rotas = []      # (descripción, motivo) de las que no se pudieron evaluar
    # Los dos subsets de los de arriba que dieron discrepancia, SEPARADOS por
    # signo: cada uno tiene su explicación y son opuestas (ver
    # NOTA_TOPE_DISCREPANCIA). Un recibo puede caer en las dos listas a la vez
    # (un aporte de menos y otro de más), y entonces se emiten las dos alertas.
    conceptos_tope_retuvo_de_menos = []
    conceptos_tope_retuvo_de_mas = []
    exceso_retenido_con_tope = 0.0   # cuánto suman las diferencias de la 2da lista
    aplico_piso_en_discrepancia = False
    aplico_techo_en_discrepancia = False

    for target, fs in formulas_por_target.items():
        f = next((x for x in fs if formula_vigente_en(x, periodo_recibo)), None)
        if f is None:
            continue
        codigo = f["target"]
        sujeto_a_tope = bool(f.get("sujeto_a_tope"))
        if sujeto_a_tope:
            conceptos_con_tope.append(f["descripcion"])
        if codigo not in importe_por_codigo:
            # No figura la línea: se retuvo 0, que es menos de lo esperado.
            if sujeto_a_tope:
                conceptos_tope_retuvo_de_menos.append(f["descripcion"])
            if es_cuota_de_afiliacion(codigo, conceptos):
                con_solidario = trae_aporte_solidario(lineas, matcheadas)
                discrepancias.append({
                    "tipo": "concepto_faltante", "codigo": codigo, "cuota_sindical": True,
                    "aporte_solidario": con_solidario,
                    "detalle": detalle_cuota_faltante(con_solidario),
                })
            else:
                discrepancias.append({
                    "tipo": "concepto_faltante", "codigo": codigo,
                    "detalle": f"El recibo no incluye '{f['descripcion']}'.",
                })
            continue

        variables_f = variables
        aplico_piso = aplico_techo = False
        piso = a_numero((tope_periodo or {}).get("base_minima"))
        techo = a_numero((tope_periodo or {}).get("tope_maximo"))
        if sujeto_a_tope and piso is not None and techo is not None:
            base_topeada = min(max(base_remunerativa, piso), techo)
            aplico_piso = base_remunerativa < piso
            aplico_techo = base_remunerativa > techo
            variables_f = dict(variables, base_remunerativa=base_topeada)

        # Una fórmula mal escrita (la carga un humano en /admin) NO puede
        # tumbar la verificación entera del recibo: se saltea ese chequeo y se
        # avisa cuál falló. Ver error_de_expresion(), que además ahora impide
        # guardarla así.
        try:
            esperado = _evaluar(f["expr"], variables_f)
        except Exception as e:
            formulas_rotas.append((f.get("descripcion") or codigo, type(e).__name__))
            continue
        real = abs(importe_por_codigo[codigo])  # los descuentos figuran en negativo
        dif = round(real - esperado, 2)
        tolerancia = a_numero(f.get("tolerancia"))
        ok = abs(dif) <= (1.0 if tolerancia is None else tolerancia)
        resultados.append({
            "codigo": codigo, "descripcion": f["descripcion"],
            "esperado": round(esperado, 2), "en_recibo": round(real, 2),
            "diferencia": dif, "ok": ok,
            "chequeo_automatico": codigo in codigos_automaticos,
        })
        if not ok:
            if sujeto_a_tope and dif < 0:
                conceptos_tope_retuvo_de_menos.append(f["descripcion"])
                aplico_piso_en_discrepancia = aplico_piso_en_discrepancia or aplico_piso
            elif sujeto_a_tope:
                conceptos_tope_retuvo_de_mas.append(f["descripcion"])
                exceso_retenido_con_tope += dif
                aplico_techo_en_discrepancia = aplico_techo_en_discrepancia or aplico_techo
            discrepancias.append({
                "tipo": "formula", "codigo": codigo,
                "detalle": (f"{f['descripcion']}: esperado ${esperado:,.2f}, "
                            f"figura ${real:,.2f} (diferencia ${dif:,.2f})."),
            })

    # Consistencia interna: la suma de líneas debe coincidir con los totales
    # impresos (los que no se hayan podido leer como número valen None y ese
    # chequeo se saltea, igual que cuando el recibo no los trae).
    total_descuentos = zonas["total_descuentos"]
    total_reintegros = zonas["total_reintegros"]
    control = controlar_totales(zonas, impresos)
    impreso_descuentos = impresos.get("descuentos")
    impreso_neto_de_reintegros = control["descuentos_neto_de_reintegros"]

    def _no_cierra(nombre, calculado_txt, impreso):
        discrepancias.append({
            "tipo": "total_inconsistente", "codigo": nombre,
            "detalle": f"Suma de {nombre} ({calculado_txt}) no coincide con el "
                       f"impreso (${impreso:,.2f}). Puede ser un error de lectura; "
                       "conviene revisar la foto antes de reportar.",
        })

    if control["remuneraciones"] is False:
        _no_cierra("remuneraciones", f"${zonas['total_haberes']:,.2f}",
                   impresos["remuneraciones"])
    if control["descuentos"] is False:
        _no_cierra("descuentos", f"${total_descuentos:,.2f}" + (
            f"; ${abs(total_descuentos - total_reintegros):,.2f} restando los reintegros"
            if reintegros else ""), abs(impreso_descuentos))
    if control["neto"] is False:
        _no_cierra("neto", f"${zonas['neto']:,.2f}", impresos["neto"])

    avisos = [{
        "codigo": ln.get("codigo"), "descripcion": ln.get("descripcion"),
        "importe": ln.get("importe"),
    } for ln in desconocidas]

    alertas = []

    # El CUIL impreso con el verificador mal (lo marca /api/leer en
    # `cuil_impreso_invalido`, con lo que se leyó del documento antes de
    # rearmarlo). No frena nada: se avisa (SDN, 2026-11-04).
    impreso = recibo.get("cuil_impreso_invalido")
    if impreso and cuil_sesion and cuil_impreso_con_error(impreso, cuil_sesion):
        alertas.append({"tipo": "cuil_impreso_invalido",
                        "detalle": detalle_cuil_impreso(impreso, cuil_sesion)})

    # Líneas que la IA no pudo leer: quedaron afuera de todos los cálculos,
    # así que hay que decirlo -- si no, el trabajador ve un "todo en orden"
    # sacado con un recibo incompleto.
    if lineas_ilegibles:
        cuales = ", ".join(
            (ln.get("descripcion") or ln.get("codigo") or "(sin descripción)")
            for ln in lineas_ilegibles)
        alertas.append({
            "tipo": "importe_ilegible",
            "detalle": f"No pudimos leer el importe de {len(lineas_ilegibles)} línea(s) "
                       f"del recibo ({cuales}), así que quedaron afuera de los cálculos. "
                       "Si el resultado no te cierra, probá con una foto más nítida o "
                       "con el PDF original.",
        })

    # Fórmulas del sindicato que no se pudieron evaluar (mal escritas). Se
    # avisa sin tecnicismos: el trabajador no puede hacer nada, pero tiene que
    # saber que ESE aporte no se chequeó.
    if formulas_rotas:
        cuales = ", ".join(d for d, _ in formulas_rotas)
        alertas.append({
            "tipo": "formula_invalida",
            "detalle": f"No pudimos chequear {cuales}: la fórmula que cargó tu "
                       "sindicato tiene un error de escritura. El resto del recibo se "
                       "verificó igual. Conviene avisarle al sindicato.",
        })

    # Conceptos que el catálogo tiene en un rubro y el recibo en el otro, y
    # que se tomaron como dice el recibo (ver el arbitraje de arriba).
    if mal_clasificados:
        def _nombre(m):
            return m.get("descripcion") or m["concepto"].get("nombre") or m.get("codigo") or "?"

        def _rubro(zona):
            return "haber" if zona == "ingreso" else "descuento"

        def _seccion(zona):
            return "haberes" if zona == "ingreso" else "descuentos"

        if len(mal_clasificados) == 1:
            m = mal_clasificados[0]
            que = (f"{_nombre(m)} figura entre los {_seccion(_zona_impresa(m))} de tu recibo, "
                   f"pero tu sindicato lo tiene cargado como {_rubro(_zona_catalogo(m))}. "
                   "Lo tomamos como figura en el recibo")
        else:
            cuales = ", ".join(
                f"{_nombre(m)} (en el recibo, entre los {_seccion(_zona_impresa(m))}; "
                f"cargado como {_rubro(_zona_catalogo(m))})" for m in mal_clasificados)
            que = (f"Hay conceptos que tu sindicato tiene cargados en otro rubro del que "
                   f"figuran en tu recibo: {cuales}. Los tomamos como figuran en el recibo")
        alertas.append({
            "tipo": "concepto_mal_clasificado",
            "codigos": [_clave(m.get("codigo")) for m in mal_clasificados],
            "detalle": f"{que}, porque así cierran los totales impresos. Conviene "
                       "avisarle al sindicato para que lo corrija en su catálogo.",
        })

    # Reintegros: no son un error, pero hacen que el recibo "no cierre" a
    # primera vista (un descuento en positivo, un total de descuentos que no
    # es la suma de los descuentos), así que se explica qué se hizo con ellos.
    if reintegros:
        cuales = ", ".join(
            f"{m.get('descripcion') or m.get('codigo') or '(sin descripción)'} "
            f"(${abs(m['importe']):,.2f})" for m in reintegros)
        uno = len(reintegros) == 1
        detalle = (
            f"Tu recibo trae {'un reintegro' if uno else f'{len(reintegros)} reintegros'} entre "
            f"los descuentos: {cuales}. Es plata que te devuelven (por ejemplo, Impuesto a las "
            "Ganancias retenido de más) y por eso figura con el signo contrario al de los "
            f"descuentos. No {'es' if uno else 'son'} parte de tu remuneración: no "
            f"{'suma' if uno else 'suman'} al bruto ni {'lleva' if uno else 'llevan'} aportes, así "
            "que no cambia el cálculo de jubilación, PAMI ni obra social, y se suma entero a tu neto."
        )
        if impreso_neto_de_reintegros:
            detalle += (f" El total de descuentos impreso (${abs(impreso_descuentos):,.2f}) ya "
                        f"tiene {'restado el reintegro' if uno else 'restados los reintegros'}.")
        alertas.append({"tipo": "reintegro", "detalle": detalle})

    # Tope de base imponible de la seguridad social: si hubo al menos una
    # fórmula sujeta a tope evaluada este recibo, se avisa cuando el dato de
    # referencia no es confiable -- sin tope cargado para el período (no se
    # topeó nada, se comparó contra el sueldo completo) o con el tope
    # marcado SOSPECHOSO (se topeó, pero el valor todavía no está
    # verificado contra la resolución oficial de ANSES).
    if conceptos_con_tope:
        lista_conceptos = ", ".join(conceptos_con_tope)
        if tope_periodo is None:
            alertas.append({
                "tipo": "tope_no_verificable",
                "detalle": f"No tenemos cargado el tope de aportes de la seguridad social "
                           f"para {periodo_recibo}, así que {lista_conceptos} se compararon "
                           "contra el sueldo completo, sin aplicar el tope. Si tu remuneración "
                           "de ese mes superó el tope vigente, el resultado de estos conceptos "
                           "puede no ser correcto.",
            })
        elif tope_periodo.get("estado") == "SOSPECHOSO":
            alertas.append({
                "tipo": "tope_sospechoso",
                "detalle": f"El valor de referencia que usamos para el tope de aportes de "
                           f"{periodo_recibo} todavía está pendiente de verificación contra la "
                           "resolución oficial de ANSES. Si más adelante se corrige, el "
                           f"resultado de {lista_conceptos} para este recibo podría cambiar.",
            })

    # Aclaración de las discrepancias en conceptos con tope (una sola vez por
    # recibo, no repetida por cada concepto -- ver NOTA_TOPE_DISCREPANCIA).
    # Solo para los que retuvieron de MENOS: es lo único que un tope alcanzado
    # entre dos recibos puede producir. El texto arranca igual sirva la línea
    # con un importe bajo o directamente no figure.
    if conceptos_tope_retuvo_de_menos:
        lista_disc = ", ".join(conceptos_tope_retuvo_de_menos)
        detalle = f"Que figure menos de lo esperado en {lista_disc} {NOTA_TOPE_DISCREPANCIA}"
        if aplico_piso_en_discrepancia:
            detalle += NOTA_PISO_PROPORCIONAL
        alertas.append({"tipo": "tope_posible_explicacion", "detalle": detalle})

    # El caso opuesto: el recibo retuvo MÁS de lo esperado en un aporte con
    # tope, y la app sí topeó la base (o sea, el sueldo del mes superaba el
    # tope y el recibo no lo aplicó). Acá no hay nada que conjeturar: el dato
    # es público y el exceso es una cuenta, así que se dice el hecho -- es
    # accionable frente al sindicato, a diferencia del "no se puede confirmar"
    # del caso de arriba. Si la app NO topeó (sueldo por debajo del tope, o
    # período sin tope cargado), el tope no explica nada y no se dice nada:
    # de ese caso ya avisa tope_no_verificable.
    if conceptos_tope_retuvo_de_mas and aplico_techo_en_discrepancia:
        techo_periodo = a_numero((tope_periodo or {}).get("tope_maximo"))
        lista_exc = ", ".join(conceptos_tope_retuvo_de_mas)
        verbo = "se calculó" if len(conceptos_tope_retuvo_de_mas) == 1 else "se calcularon"
        alertas.append({
            "tipo": "tope_no_aplicado",
            "detalle": (
                f"En {periodo_recibo} la base máxima para aportes de la seguridad "
                f"social era ${techo_periodo:,.2f}, y tu sueldo la superó. En tu recibo "
                f"{lista_exc} {verbo} igual sobre el sueldo completo: te retuvieron "
                f"${round(exceso_retenido_con_tope, 2):,.2f} de más. Un tope no puede hacer "
                "que te retengan de más, así que conviene consultarlo con tu sindicato."
            ),
        })

    # Ley 27.802 art. 133 / Dto 407/2026: tope global a las cargas sindicales de
    # convenio (cuota solidaria, fondos convencionales). NO es un error de cálculo:
    # es una advertencia de posible retención en exceso, separada de discrepancias.
    # Un reintegro de cuota (devolución de lo retenido de más) resta.
    def _retenido(m):
        importe = abs(m.get("importe", 0) or 0)
        return -importe if m.get("reintegro") else importe

    cargas_convenio = sum(
        _retenido(m) for m in matcheadas
        if m.get("tipo") == "aporte_trabajador" and m["concepto"].get("categoria_sindical") == "convenio"
    )
    cargas_afiliacion = sum(
        _retenido(m) for m in matcheadas
        if m.get("tipo") == "aporte_trabajador" and m["concepto"].get("categoria_sindical") == "afiliacion"
    )
    # Retención de cuota sindical (convenio + afiliación): la base para que el
    # trabajador, si quiere, se la envíe al sindicato como prueba de afiliado
    # cotizante (art. 21 bis, Dto 407/2026). Solo "convenio" cuenta para el tope.
    retencion_sindical = {
        "convenio": round(cargas_convenio, 2),
        "afiliacion": round(cargas_afiliacion, 2),
        "total": round(cargas_convenio + cargas_afiliacion, 2),
    }
    base_remunerativa = variables["base_remunerativa"]
    tope_sindical_pct = a_numero(tope_sindical_pct)
    tope_sindical_pct = 2.0 if tope_sindical_pct is None else tope_sindical_pct
    if base_remunerativa > 0:
        tope_pesos = tope_sindical_pct / 100 * base_remunerativa
        if cargas_convenio > tope_pesos:
            pct_real = round(cargas_convenio / base_remunerativa * 100, 2)
            alertas.append({
                "tipo": "tope_sindical",
                "detalle": f"Las cargas sindicales de convenio (${cargas_convenio:,.2f}, "
                           f"{pct_real}% de la remuneración) superan el tope legal del "
                           f"{tope_sindical_pct}% (art. 133 Ley 27.802). Puede ser una "
                           "retención en exceso: conviene revisarlo con el sindicato.",
            })

    return {
        "periodo": recibo.get("periodo"),
        "cuil": (recibo.get("empleado") or {}).get("cuil"),
        "estado": "OK" if not discrepancias else "CON_DISCREPANCIAS",
        "formulas_validadas": resultados,
        "discrepancias": discrepancias,
        "avisos": avisos,
        "alertas": alertas,
        "retencion_sindical": retencion_sindical,
        "base_remunerativa_aproximada": base_aproximada,
        "reintegros": [{"codigo": m.get("codigo"), "descripcion": m.get("descripcion"),
                        "importe": round(abs(m["importe"]), 2)} for m in reintegros],
        "totales": {
            "remunerativo": round(variables["base_remunerativa"], 2),
            "ingresos": round(variables["total_ingresos"], 2),
            "descuentos": round(total_descuentos, 2),
            "reintegros": round(total_reintegros, 2),
            "neto": round(variables["total_ingresos"] - total_descuentos + total_reintegros, 2),
        },
    }


def detectar_nuevos(conceptos: list, lineas: list, cuit_empleador: str = None) -> list:
    """Devuelve las líneas del recibo cuyo concepto no está en el catálogo
    (genérico o específico del `cuit_empleador` del recibo, si se pasa).

    Cada una viene con el tipo según la SECCIÓN del recibo donde está impresa
    (ver repartir_por_zona), y solo si la IA no la dijo, según el signo. Un
    reintegro (impreso entre los descuentos con el signo contrario) es un
    descuento, sale marcado `reintegro` y nunca remunerativo: antes el signo
    lo convertía en un haber remunerativo y entraba a la base de los aportes.
    Estos conceptos se dan de alta como pendientes de revisión.
    """
    idx = indexar_conceptos(conceptos, cuit_empleador)
    legibles, _ = lineas_legibles({"lineas": lineas})
    signo = repartir_por_zona(legibles, _zona_leida)["signo"]
    nuevos, vistos = [], set()
    for ln in lineas:
        if not isinstance(ln, dict):
            continue
        codigo = _clave(ln.get("codigo"))
        if _concepto_de_linea(ln, idx):
            continue
        # Clave para no duplicar si el mismo concepto nuevo aparece dos veces.
        clave = codigo or codigo_provisorio(ln.get("descripcion"))
        if clave in vistos:
            continue
        vistos.add(clave)
        importe = a_numero(ln.get("importe")) or 0
        tipo = _zona_leida(ln)
        reintegro = tipo == "descuento" and importe * signo < 0
        nuevos.append({
            "codigo": clave,
            # a texto sí o sí: esta descripción termina como Concepto.nombre
            # en la base, y una columna de texto no acepta un número.
            "descripcion": str(ln.get("descripcion") or "(sin descripción)"),
            "importe": importe,
            "tipo": tipo,
            # Para un descuento no significa nada (la base solo suma haberes),
            # pero se guarda en False para que no quede un "remunerativo" que
            # nadie eligió si después alguien le cambia el tipo.
            "remunerativo": (tipo == "ingreso" and seccion_de(ln) != "no_remunerativos"
                             and not dice_no_remunerativo(ln.get("descripcion"))),
            "reintegro": reintegro,
            "categoria_universal": ln.get("categoria_universal"),
        })
    return nuevos


def es_codigo_provisorio(codigo) -> bool:
    return str(codigo or "").startswith(PREFIJO_PROVISORIO)


def _clave_similitud(texto: str) -> str:
    """Normalización agresiva SOLO para comparar parecidos entre sí.
    NO se usa para matchear líneas del recibo: ahí la comparación sigue siendo
    por código exacto o por nombre/alias normalizado (ver indexar_conceptos)."""
    return re.sub(r"[^A-Z0-9]", "", normalizar(texto))


def similitud(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, _clave_similitud(a), _clave_similitud(b)).ratio()


def buscar_similar(nombre: str, conceptos: list, excluir_codigo=None) -> dict | None:
    """El concepto de código real más parecido a `nombre`, o None.

    Solo mira conceptos con código real: uno provisorio no sirve de referencia.
    """
    # `nombre` se normaliza UNA vez, y un candidato que por largo o por letras no puede
    # llegar al umbral ni superar al mejor se descarta sin la comparación cara (las dos
    # cotas de difflib nunca dan menos que ratio()): el resultado es el mismo que comparar todo.
    mejor, mejor_ratio = None, 0.0
    sm = difflib.SequenceMatcher(None)
    sm.set_seq1(_clave_similitud(nombre))
    for c in conceptos:
        if es_codigo_provisorio(c.get("codigo")):
            continue
        if excluir_codigo is not None and c.get("codigo") == excluir_codigo:
            continue
        for candidato in [c.get("nombre") or ""] + _alias_de(c):
            sm.set_seq2(_clave_similitud(candidato))
            piso = max(mejor_ratio, UMBRAL_SIMILITUD)
            if sm.real_quick_ratio() < piso or sm.quick_ratio() < piso:
                continue
            r = sm.ratio()
            if r > mejor_ratio:
                mejor, mejor_ratio = c, r
    if mejor is not None and mejor_ratio >= UMBRAL_SIMILITUD:
        return {"concepto": mejor, "ratio": round(mejor_ratio, 3)}
    return None


def detectar_provisorios(conceptos: list) -> list:
    """Conceptos con código provisorio, con el existente más parecido si lo hay.

    Un código provisorio nunca va a matchear por código contra un recibo real
    (ningún recibo trae 'NUEVO-...'), así que solo puede matchear por nombre:
    son frágiles y hay que revisarlos, sean duplicados o no.

    Por qué se filtra por código provisorio y no solo por similitud de nombre:
    medido sobre un catálogo real de 33 conceptos, comparar por nombre a secas
    da 6 falsos positivos por cada duplicado real — las variantes por grado del
    escalafón ('PERMANENCIA EN EL GRUPO' vs '...GRUPO 26', 0.95) se parecen MÁS
    entre sí que el duplicado verdadero (0.82). El umbral solo no los separa.
    """
    resultado = []
    for c in conceptos:
        if not es_codigo_provisorio(c.get("codigo")):
            continue
        resultado.append({
            "concepto": c,
            "similar": buscar_similar(c.get("nombre", ""), conceptos, excluir_codigo=c.get("codigo")),
        })
    return resultado
