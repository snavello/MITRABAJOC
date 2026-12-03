"""Afiliación en línea, PRUEBA (Herramientas de /entornos, 2026-12-01).

Simula el procedimiento que un delegado del sindicato haría con una persona que
quiere afiliarse: DNI (frente y dorso), selfie, un recibo de sueldo de no más de
seis meses y la firma en pantalla. Este módulo solo tiene las reglas PURAS
(antigüedad del recibo, a quién pertenece, si la firma tiene trazo, el cartel de
bienvenida); la identidad la verifica `identidad.py` y el recibo lo lee el mismo
extractor de la app. NADA se guarda en la base: se muestran el procedimiento y
las validaciones, y el resultado no lleva CUIL, nombre ni DNI.
"""
import base64
import io
import re

import cuit
import fiesta
import imagenes
import identidad

# Para esta prueba son 3 años (pedido de SDN, 2026-12-01); la regla pensada es de 6 meses.
MESES_MAX_RECIBO = 36
TOPE_RECIBO_BYTES = 10 * 1024 * 1024
TOPE_FIRMA_BYTES = 1024 * 1024
FIRMA_TINTA_MINIMA = 150          # píxeles con trazo: un punto o un roce no es una firma
FIRMA_ANCHO_MINIMO = 40           # y tiene que ocupar algo de ancho y de alto
FIRMA_ALTO_MINIMO = 12
FIRMA_LADO_MAXIMO = 3000

# El orden en que se corre y se muestra. `gasta`: llamadas que cuestan plata.
FASES = [
    ("local", "Controlando tus datos", False),
    ("recibo", "Leyendo tu recibo", True),
    ("documento", "Leyendo el DNI", True),
    ("vida", "Prueba de vida", True),
    ("cara", "Comparando la cara", True),
    ("renaper", "Consultando RENAPER", True),
]


def texto_antiguedad(meses: int = None) -> str:
    """El tope dicho como lo lee una persona: «6 meses», «3 años». Sin
    argumento, el de la herramienta de prueba."""
    m = MESES_MAX_RECIBO if meses is None else int(meses)
    if m % 12 == 0:
        n = m // 12
        return "%d %s" % (n, "año" if n == 1 else "años")
    return "%d meses" % m


def meses_de_antiguedad(periodo, hoy_texto: str):
    """Cuántos meses pasaron desde el período del recibo hasta hoy (AAAA-MM-DD).
    0 = el mes en curso; negativo = período del futuro; None = no se entiende.
    Acepta "AAAA-MM" y "MM/AAAA"."""
    texto = str(periodo or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", texto) or None
    if m:
        anio, mes = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{4})", texto)
        if not m:
            return None
        mes, anio = int(m.group(1)), int(m.group(2))
    if not 1 <= mes <= 12:
        return None
    h = re.match(r"(\d{4})-(\d{2})", str(hoy_texto or ""))
    if not h:
        return None
    return (int(h.group(1)) * 12 + int(h.group(2))) - (anio * 12 + mes)


def chequear_recibo(recibo: dict, declarado: dict, hoy_texto: str, meses_max: int = None) -> dict:
    """Mira un recibo ya leído. Devuelve {estado, chequeos, resumen}: estado es
    aprobado / revisar / rechazado. Un recibo ajeno o vencido se rechaza; lo que
    no se pudo leer o parece adulterado pasa a revisión de una persona. El
    resumen no lleva CUIL ni nombre: solo período, empleador y antigüedad.
    `meses_max`: la antigüedad máxima (por sindicato en la afiliación real);
    sin él, la de la herramienta de prueba."""
    meses_max = MESES_MAX_RECIBO if meses_max is None else int(meses_max)
    recibo = recibo or {}
    emp = recibo.get("empleado") or {}
    chequeos = []

    def sumar(clave, ok, detalle):
        chequeos.append({"clave": clave, "ok": ok, "detalle": detalle})

    if recibo.get("confianza") == "baja":
        sumar("lectura", False, "No se pudo leer bien el recibo: sacá otra foto o subí el PDF original.")
        return {"estado": "rechazado", "chequeos": chequeos, "resumen": {}}

    cuil_declarado = cuit.normalizar(declarado.get("cuil"))
    cuil_leido = cuit.normalizar(emp.get("cuil"))
    if not cuil_leido:
        sumar("cuil_del_recibo", None, "No se pudo leer el CUIL del recibo: lo revisa una persona.")
    elif cuil_leido == cuil_declarado:
        sumar("cuil_del_recibo", True, "El recibo es de la persona que se afilia.")
    else:
        sumar("cuil_del_recibo", False, "El recibo es de otra persona.")

    apellido_nombre = emp.get("apellido_nombre")
    if identidad.palabras(apellido_nombre):
        junto = "%s %s" % (declarado.get("nombre") or "", declarado.get("apellido") or "")
        ok = identidad.mismo_nombre(junto, apellido_nombre)
        sumar("nombre_del_recibo", ok, "El nombre del recibo coincide con el declarado." if ok
              else "El nombre del recibo no coincide con el declarado.")
    else:
        sumar("nombre_del_recibo", None, "No se pudo leer el nombre del recibo.")

    meses = meses_de_antiguedad(recibo.get("periodo"), hoy_texto)
    if meses is None:
        sumar("antiguedad", None, "No se pudo leer el período del recibo.")
    elif meses < 0:
        sumar("antiguedad", False, "El período del recibo es posterior a hoy.")
    elif meses > meses_max:
        sumar("antiguedad", False, "El recibo tiene más de %s." % texto_antiguedad(meses_max))
    else:
        sumar("antiguedad", True, "%s: está dentro de los %s permitidos."
              % (("El recibo es de este mes" if meses == 0 else "El recibo tiene 1 mes" if meses == 1
                  else "El recibo tiene %d meses" % meses), texto_antiguedad(meses_max)))

    alerta = recibo.get("alerta_adulteracion") or {}
    if alerta.get("detectada"):
        sumar("adulteracion", None, "El recibo muestra señales de edición: lo revisa una persona.")

    if any(c["ok"] is False for c in chequeos):
        estado = "rechazado"
    elif any(c["ok"] is None for c in chequeos):
        estado = "revisar"
    else:
        estado = "aprobado"
    resumen = {"periodo": recibo.get("periodo") or "",
               "empleador": ((recibo.get("empleador") or {}).get("nombre") or ""),
               "meses": meses}
    return {"estado": estado, "chequeos": chequeos, "resumen": resumen}


def fase_recibo(paso_recibo: dict) -> dict:
    """El paso del recibo con la forma de los pasos de identidad (clave, ms,
    chequeos, estado) para que se dibuje igual."""
    return {"clave": "recibo", **paso_recibo}


def resultado_final(estado_identidad: str, estado_recibo: str) -> str:
    """aprobable / revisar / rechazar. Aprobable NO es afiliado: es lo que sigue
    a la firma y, en producción, pasa a la mesa del sindicato."""
    if "rechazar" == estado_identidad or estado_recibo == "rechazado":
        return "rechazar"
    if estado_identidad == "revisar" or estado_recibo in ("revisar", "error"):
        return "revisar"
    return "aprobable"


def firma_valida(datos: bytes) -> tuple:
    """(ok, motivo). La firma llega como PNG del lienzo (fondo transparente,
    trazo oscuro). Se exige que tenga trazo suficiente y que ocupe algo de ancho
    y de alto: un punto, un roce o un lienzo vacío no son una firma."""
    if not datos:
        return False, "Firmá en el recuadro para continuar."
    if len(datos) > TOPE_FIRMA_BYTES:
        return False, "La firma pesa de más."
    try:
        from PIL import Image
        img = imagenes.abrir_imagen(datos, ("PNG",))
        if img.format != "PNG":
            return False, "La firma tiene que ser una imagen PNG."
        if max(img.size) > FIRMA_LADO_MAXIMO or min(img.size) < 20:
            return False, "La firma tiene un tamaño no admitido."
        img.load()
        if "A" in img.getbands():
            tinta = img.getchannel("A").point(lambda v: 255 if v > 40 else 0)
        else:
            tinta = img.convert("L").point(lambda v: 255 if v < 128 else 0)
        caja = tinta.getbbox()
        if not caja:
            return False, "Firmá en el recuadro para continuar."
        cantidad = tinta.histogram()[255]
        if cantidad < FIRMA_TINTA_MINIMA or caja[2] - caja[0] < FIRMA_ANCHO_MINIMO \
                or caja[3] - caja[1] < FIRMA_ALTO_MINIMO:
            return False, "La firma es muy corta: probá de nuevo con un trazo completo."
    except Exception:
        return False, "No se pudo leer la firma."
    return True, ""


def firma_de_dataurl(texto: str) -> bytes:
    """Los bytes de un `data:image/png;base64,...`; vacío si no es eso."""
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=\s]+)", str(texto or "").strip())
    if not m:
        return b""
    try:
        return base64.b64decode(m.group(1), validate=False)
    except Exception:
        return b""


def bienvenida(nombre: str, sindicato: str) -> str:
    """El cartel final. Solo el primer nombre, con la inicial en mayúscula."""
    primero = (str(nombre or "").strip().split() or [""])[0].capitalize()
    return ("Bienvenido/a %s al sindicato %s" % (primero, sindicato) if primero
            else "Bienvenido/a al sindicato %s" % sindicato)


# =====================================================================
# Afiliación en línea REAL, por delegado (PLAN_AFILIACION_ONLINE.md)
# =====================================================================
# Todo lo de abajo es PURO (no importa `db`): reglas de estado, texto del
# disclaimer, nombre que ve el delegado y validación de los datos declarados.
# La herramienta de prueba de arriba no usa nada de esto.

MESES_RECIBO_DEFECTO = 6              # A12: antigüedad máxima del recibo por sindicato
TOPE_DIARIO_DEFECTO = 20              # A10: verificaciones por delegado y por día
DIAS_FOTOS_PENDIENTE = 30             # A5: las fotos de una pendiente se borran a los 30 días
HORAS_VERIFICADA_SIN_FIRMAR = 24      # una verificada que nadie firmó se descarta entera
PASE_MINUTOS = 60                     # A9: lo que dura el pase de quien escaneó el QR
CLAVE_ENLACE_DIAS = 7                 # A15: el enlace del mail para elegir la clave

# Propósitos de los tokens firmados (auth.firmar_paso): uno por cosa, para que
# un token de un flujo no sirva en otro.
PROPOSITO_PASE = "afiliacion_pase"
PROPOSITO_MAIL = "afiliacion_mail"            # el código se mandó (paso intermedio)
PROPOSITO_MAIL_OK = "afiliacion_mail_ok"      # el mail quedó confirmado
PROPOSITO_SOLICITUD = "afiliacion_solicitud"  # la referencia que /firmar exige
PROPOSITO_CLAVE = "afiliacion_clave"          # el enlace del mail de aceptación
PREFIJO_QR = "afiliar:"                       # A9: lo que firma el QR del delegado

ESTADOS = ("verificada", "pendiente", "aceptada", "rechazada")
ESTADOS_ABIERTOS = ("verificada", "pendiente")
# A18: cómo ve el delegado cada estado (la «verificada» todavía no es una
# solicitud enviada y no se le muestra).
ESTADO_PARA_DELEGADO = {"pendiente": "enviada", "aceptada": "aceptada", "rechazada": "rechazada"}
TRANSICIONES = {"verificada": ("pendiente",), "pendiente": ("aceptada", "rechazada")}

TIPOS_IMAGEN = ("dni_frente", "dni_dorso", "selfie", "recibo")
TIPOS_IMAGEN_OBLIGATORIOS = ("dni_frente", "selfie", "recibo")
RESULTADOS = ("aprobable", "revisar")

# Texto de MUESTRA (A7, A17): lo va a revisar Legales. `{porcentaje}` es el
# número (sin el signo %, que va en el texto) y `{sindicato}` el nombre del gremio.
DISCLAIMER_MUESTRA = (
    "Al enviar esta solicitud declaro que:\n"
    "1. Solicito mi afiliación a {sindicato} de forma libre y voluntaria, y acepto "
    "el proceso de afiliación que establece la ley.\n"
    "2. Acepto que se me descuente de mi sueldo la cuota sindical, que es del "
    "{porcentaje} % del sueldo.\n"
    "3. Presto mi consentimiento para que {sindicato} trate los datos personales que "
    "informo y las imágenes que envío para verificar mi identidad, conforme a la "
    "Ley 25.326. Entiendo que las imágenes se eliminan cuando el sindicato resuelve "
    "mi solicitud.")
TOPE_DISCLAIMER = 4000


def porcentaje_texto(valor) -> str:
    """2 -> «2»; 2.5 -> «2,5»: el número del descuento en formato argentino,
    sin ceros de más. Vacío si no es un número mayor que cero."""
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return ""
    if not n > 0:
        return ""
    texto = ("%.2f" % n).rstrip("0").rstrip(".")
    return texto.replace(".", ",")


MARCADOR_PORCENTAJE = "{porcentaje}"


def dice_la_cuota(texto: str, porcentaje) -> bool:
    """¿El texto PROPIO de un sindicato le dice a la persona la cuota que acepta?

    Sí, de dos maneras: con el marcador `{porcentaje}` (se reemplaza solo y
    acompaña a la cuota si cambia) o escribiendo el número de la cuota cargada
    como porcentaje: «2 %», «2,5%», «2.5 por ciento». Lo segundo existe porque
    quien arma el texto no tiene por qué conocer un marcador: escribe lo que
    quiere que se lea. Un «12 %» no vale por un «2 %», ni un «2,5 %» por un
    «2 %». Sin cuota mayor que cero solo vale el marcador."""
    texto = texto or ""
    if MARCADOR_PORCENTAJE in texto:
        return True
    pct = porcentaje_texto(porcentaje)                    # «2», «2,5»
    if not pct:
        return False
    entero, _, decimales = pct.partition(",")
    numero = re.escape(entero) + (r"[.,]%s0*" % re.escape(decimales) if decimales else r"(?:[.,]0+)?")
    patron = r"(?<![\d.,])%s\s*(?:%%|por\s+ciento)" % numero
    return re.search(patron, texto, flags=re.IGNORECASE) is not None


def error_de_texto_sin_cuota(porcentaje) -> str:
    """El mensaje para un texto propio que no dice la cuota (`dice_la_cuota`)."""
    pct = porcentaje_texto(porcentaje)
    if not pct:
        return ("Cargá primero la cuota: el texto tiene que decir ese porcentaje, "
                "o llevar el marcador {porcentaje}, que se reemplaza solo.")
    return ("El texto no dice la cuota. Tiene que decir «%s %%», que es la cuota cargada, "
            "o llevar el marcador {porcentaje}, que se reemplaza solo." % pct)


def texto_disclaimer(plantilla: str, porcentaje, sindicato: str) -> str:
    """El texto FINAL que lee y acepta la persona: la plantilla del sindicato
    (o la de muestra si está vacía) con `{porcentaje}` y `{sindicato}` ya
    puestos. Sin porcentaje mayor que cero devuelve "": no hay texto que diga
    «X %», y por eso tampoco hay QR (A17). Reemplazo literal, no `format`: una
    llave suelta en el texto de un sindicato no puede romper nada."""
    pct = porcentaje_texto(porcentaje)
    if not pct:
        return ""
    base = (plantilla or "").strip() or DISCLAIMER_MUESTRA
    return base.replace("{porcentaje}", pct).replace("{sindicato}", (sindicato or "").strip())


def nombre_corto(nombre, apellido) -> str:
    """Lo que ve el delegado de cada solicitud (A18): primer nombre e inicial
    del apellido, «Juan P.». Nunca el nombre completo."""
    primero = (str(nombre or "").strip().split() or [""])[0].capitalize()
    inicial = (str(apellido or "").strip()[:1]).upper()
    if primero and inicial:
        return "%s %s." % (primero, inicial)
    return primero or (inicial + "." if inicial else "")


def puede_pasar(de: str, a: str) -> bool:
    return a in TRANSICIONES.get(de, ())


def meses_validos(valor) -> int:
    """La antigüedad máxima del recibo de un sindicato: entre 1 y 36 meses; lo
    que no se entiende vuelve al valor por defecto."""
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return MESES_RECIBO_DEFECTO
    return n if 1 <= n <= 36 else MESES_RECIBO_DEFECTO


def tope_valido(valor) -> int:
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return TOPE_DIARIO_DEFECTO
    return n if 1 <= n <= 500 else TOPE_DIARIO_DEFECTO


TOPE_DOMICILIO = 80          # largo máximo de provincia y localidad


# Una sola implementación, en fiesta.py (puro): se reexportan por compatibilidad.
tiene_control = fiesta.tiene_control
sin_control = fiesta.sin_control


def validar_domicilio(provincia, localidad) -> tuple:
    """(domicilio, errores) de provincia y localidad: sin caracteres de control
    y de hasta TOPE_DOMICILIO. No mira que estén completas (`geo.faltan_campos`)."""
    errs = {}
    dom = {}
    for clave, valor in (("provincia", provincia), ("localidad", localidad)):
        crudo = str(valor or "")
        if tiene_control(crudo):
            errs[clave] = "Hay caracteres que no se pueden usar."
        elif len(crudo.strip()) > TOPE_DOMICILIO:
            errs[clave] = "Es demasiado largo (hasta %d caracteres)." % TOPE_DOMICILIO
        dom[clave] = crudo.strip()[:TOPE_DOMICILIO]
    return dom, errs


EDAD_MINIMA = 16             # menos que eso no se afilia por este medio
EDAD_MAXIMA = 100            # más que eso es casi seguro un error de tipeo
TOPES_TEXTO = {"nombre": 80, "apellido": 80, "telefono": 30, "mail": 120}


def edad_en_anios(nacimiento: str, hoy_texto: str):
    """Años cumplidos a `hoy_texto` (ambos AAAA-MM-DD); None si no se entiende."""
    n = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(nacimiento or ""))
    h = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(hoy_texto or ""))
    if not n or not h:
        return None
    ny, nm, nd = (int(x) for x in n.groups())
    hy, hm, hd = (int(x) for x in h.groups())
    return hy - ny - (1 if (hm, hd) < (nm, nd) else 0)


def error_de_nacimiento(nacimiento: str, hoy_texto: str) -> str:
    """El mensaje de una fecha de nacimiento que no sirve, o "" si sirve. Se
    dice qué corregir: nunca se manda a «consultar» algo que la persona puede
    arreglar sola."""
    if not nacimiento:
        return "Elegí tu fecha de nacimiento en el calendario."
    if nacimiento < "1900-01-01":
        return "Revisá la fecha de nacimiento."
    if hoy_texto and nacimiento > hoy_texto:
        return "La fecha de nacimiento no puede ser futura: revisala."
    edad = edad_en_anios(nacimiento, hoy_texto)
    if edad is None:
        return ""
    if edad < EDAD_MINIMA:
        return "Para afiliarte tenés que tener al menos %d años." % EDAD_MINIMA
    if edad > EDAD_MAXIMA:
        return "Revisá la fecha de nacimiento."
    return ""


def validar_datos(datos: dict, hoy_texto: str = "") -> tuple:
    """Normaliza y valida lo que la persona declara. Devuelve (limpios, errores):
    `errores` es {campo: mensaje} (vacío si todo está bien). No mira el CUIL (el
    verificador lo pone quien lo recibe), ni el mail (`correo.destino_valido`),
    ni provincia y localidad (`geo.faltan_campos`). `hoy_texto` (AAAA-MM-DD,
    hora de Buenos Aires) lo pone quien llama: este módulo no lee el reloj.
    Sin él no se controla la edad. Un texto que pasa el tope se RECHAZA."""
    errores = {}
    juntos = {c: " ".join(str(datos.get(c) or "").split()) for c in ("nombre", "apellido", "telefono")}
    limpios = {
        "cuil": cuit.normalizar(datos.get("cuil")),
        "dni": identidad.solo_digitos(datos.get("dni")),
        "nombre": juntos["nombre"],
        "apellido": juntos["apellido"],
        "nacimiento": identidad.fecha_iso(datos.get("nacimiento")),
        "genero": str(datos.get("genero") or "").strip().upper(),
        "telefono": juntos["telefono"],
    }
    for clave in ("nombre", "apellido", "telefono"):
        if tiene_control(datos.get(clave)):
            errores[clave] = "Hay caracteres que no se pueden usar."
        elif len(limpios[clave]) > TOPES_TEXTO[clave]:
            errores[clave] = "Es demasiado largo (hasta %d caracteres)." % TOPES_TEXTO[clave]
    if not (identidad.palabras(limpios["nombre"]) and identidad.palabras(limpios["apellido"])):
        errores.setdefault("nombre", "Escribí tu nombre y tu apellido.")
    if not 7 <= len(limpios["dni"]) <= 8:
        errores["dni"] = "El DNI tiene 7 u 8 números."
    msj = error_de_nacimiento(limpios["nacimiento"], hoy_texto)
    if msj:
        errores["nacimiento"] = msj
    if limpios["genero"] not in identidad.GENEROS:
        errores["genero"] = "Elegí tu género (M o F)."
    if limpios["telefono"] and len(identidad.solo_digitos(limpios["telefono"])) < 6:
        errores.setdefault("telefono", "El teléfono no parece válido.")
    return limpios, errores
