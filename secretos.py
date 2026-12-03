"""Cifrado de secretos guardados en la base (PLAN_EVENTOS.md, E11).

Hoy lo usan las credenciales de MercadoPago de cada sindicato. Fernet
(AES-128-CBC + HMAC) con una clave que vive FUERA de la base: la variable
`SECRETOS_CLAVE`, que se lee en CADA llamada para que los tests la simulen.

Reglas:
- **Puro**: no importa `db`.
- **Sin clave, o con una clave inválida, cifrar falla con `ErrorSecretos`** (un
  mensaje claro, que la ruta de plataforma convierte en un aviso) y **descifrar
  devuelve ""**: el cobro queda apagado, nunca un 500.
- **No se deriva de `SESSION_SECRET` a propósito**: rotar ese secreto (cortar
  sesiones) no tiene que dejar ilegibles las credenciales.
- Nada de esto se loguea: ni la clave, ni el texto, ni el cifrado.
- Generar una clave: `python -c "from secretos import generar_clave; print(generar_clave())"`.
"""
import os

from cryptography.fernet import Fernet, InvalidToken


class ErrorSecretos(Exception):
    """No se puede cifrar: falta la clave o no sirve."""


def _fernet():
    clave = os.getenv("SECRETOS_CLAVE", "").strip()
    if not clave:
        return None
    try:
        return Fernet(clave.encode("utf-8"))
    except (ValueError, TypeError):
        return None


def disponible() -> bool:
    """¿Hay una `SECRETOS_CLAVE` utilizable?"""
    return _fernet() is not None


def generar_clave() -> str:
    """Una clave nueva para `SECRETOS_CLAVE`."""
    return Fernet.generate_key().decode("ascii")


def cifrar(texto: str) -> str:
    """El texto cifrado (ASCII). `ErrorSecretos` si no hay clave utilizable."""
    f = _fernet()
    if f is None:
        raise ErrorSecretos("Falta SECRETOS_CLAVE (o no es válida): no se pueden guardar "
                            "credenciales cifradas en este entorno.")
    return f.encrypt(str(texto or "").encode("utf-8")).decode("ascii")


def descifrar(cifrado: str) -> str:
    """El texto original, o "" si no hay clave, la clave cambió o el dato está
    dañado. Nunca lanza."""
    f = _fernet()
    if f is None or not cifrado:
        return ""
    try:
        return f.decrypt(str(cifrado).encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError):
        return ""
