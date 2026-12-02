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


def texto_antiguedad() -> str:
    """El tope dicho como lo lee una persona: «6 meses», «3 años»."""
    m = MESES_MAX_RECIBO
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


def chequear_recibo(recibo: dict, declarado: dict, hoy_texto: str) -> dict:
    """Mira un recibo ya leído. Devuelve {estado, chequeos, resumen}: estado es
    aprobado / revisar / rechazado. Un recibo ajeno o vencido se rechaza; lo que
    no se pudo leer o parece adulterado pasa a revisión de una persona. El
    resumen no lleva CUIL ni nombre: solo período, empleador y antigüedad."""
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
    elif meses > MESES_MAX_RECIBO:
        sumar("antiguedad", False, "El recibo tiene más de %s." % texto_antiguedad())
    else:
        sumar("antiguedad", True, "El recibo tiene %d mes(es): está dentro de los %s permitidos."
              % (meses, texto_antiguedad()))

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
