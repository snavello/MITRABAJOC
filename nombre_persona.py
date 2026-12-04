"""Apellidos y nombres de una persona, y el texto compuesto que los junta.

La persona tiene DOS datos (`apellidos` y `nombres`) y una columna compuesta,
`CuentaTrabajador.nombre`, con la forma «Apellidos, Nombres» (ej.: «Pérez, Juan
Carlos»). El compuesto sigue siendo lo que se muestra, se busca y se ordena en
toda la app; los dos datos separados existen para que los formularios no
dependan de que alguien escriba la coma en el lugar correcto.

Módulo puro: no importa `db` ni `main`, para que lo usen los dos y los tests
sin armar una base.

`partir` es deliberadamente conservador: solo parte un texto con exactamente
UNA coma y algo a cada lado. «Juan Molina» (sin coma) no se adivina: no hay
forma de saber cuál es el apellido. Esos datos viejos quedan «sin partir».
"""

MAX_APELLIDOS = 100
MAX_NOMBRES = 100
MAX_COMPUESTO = 200


def _limpio(texto) -> str:
    return " ".join(str(texto or "").split())


def componer(apellidos, nombres) -> str:
    """«Apellidos, Nombres». Si falta uno devuelve el otro solo; recorta
    espacios de más."""
    a, n = _limpio(apellidos), _limpio(nombres)
    if a and n:
        return "%s, %s" % (a, n)
    return a or n


def partir(nombre) -> tuple:
    """`(apellidos, nombres)` si el texto tiene exactamente una coma y las dos
    partes no están vacías; en cualquier otro caso `("", "")`. No adivina."""
    texto = str(nombre or "")
    if texto.count(",") != 1:
        return ("", "")
    a, n = (_limpio(p) for p in texto.split(","))
    if not a or not n:
        return ("", "")
    return (a, n)


def primer_nombre(nombre) -> str:
    """El primer nombre de pila: con coma, la primera palabra de lo que sigue
    a la primera coma; sin coma, la primera palabra. Nunca devuelve una coma
    pegada. Con texto vacío devuelve ""."""
    texto = str(nombre or "")
    if "," in texto:
        texto = texto.split(",", 1)[1]
    palabras = texto.replace(",", " ").split()
    return palabras[0] if palabras else ""
