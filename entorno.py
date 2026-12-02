"""En qué entorno corre la app (local / pruebas / demo / prod).

Se lee de la variable de entorno ENTORNO, que cada servicio de Render fija
en su configuración (ver DESPLIEGUE_RENDER.md). Sirve para dos cosas:

- Mostrar un distintivo visible ("PRUEBAS · v0.28.01") en los entornos
  que NO son de cara al cliente, para que nadie confunda una pantalla de
  pruebas con la demo en una presentación. En demo y prod no se muestra
  nada.
- Dejar el entorno en el "Acerca de" de cada app, junto a la versión.

Sin la variable, el distintivo NO se muestra: así el deploy que agrega
esta feature no cambia lo que ven los sindicatos en el servicio actual
aunque a alguien se le olvide fijar ENTORNO=demo. Que el silencio sea el
default seguro es a propósito.
"""
import hmac
import os

ENTORNOS_VALIDOS = ("local", "pruebas", "demo", "prod")

# Entornos donde el distintivo se muestra. demo y prod NUNCA.
CON_DISTINTIVO = ("local", "pruebas")


def normalizar(valor):
    """Devuelve el entorno en minúsculas, o "" si no está definido o no es
    uno de los conocidos (un valor con error de tipeo no puede terminar
    mostrando un distintivo raro en la demo)."""
    valor = (valor or "").strip().lower()
    return valor if valor in ENTORNOS_VALIDOS else ""


def muestra_distintivo(valor):
    return normalizar(valor) in CON_DISTINTIVO


ENTORNO = normalizar(os.getenv("ENTORNO"))
MUESTRA_DISTINTIVO = muestra_distintivo(ENTORNO)

# URL pública de cada entorno desplegado (DESPLIEGUE_RENDER.md). La landing
# /entornos arma con esto sus 8 accesos, y le pide a cada uno /api/version
# para mostrar qué corre ahí. El orden es el de la pantalla.
URLS = {
    "pruebas": "https://mitrabajo-pruebas.onrender.com",
    "demo": "https://mitrabajo.onrender.com",
}

# PIN de la landing /entornos y de sus recursos: una puerta mínima para que
# la página del equipo no quede abierta a cualquiera que adivine la URL.
# Pedido de Sd (2026-09-07): ocho dígitos alcanzan por ahora. Se cambia con
# la variable PIN_ENTORNOS, sin tocar código. Quien lo ingresa una vez queda
# con un pase de 30 días en ese navegador (recursos.crear_pase).
PIN_LANDING = os.getenv("PIN_ENTORNOS", "09211999")


def _bandera(nombre: str) -> bool:
    return os.getenv(nombre, "").strip().lower() in ("1", "si", "sí", "true", "on")


# Cierre de la transición de R1 (SPRINT_R1.md etapa 4, XSK H-0002/H-0003/H-0016).
# Por defecto AMBOS quedan APAGADOS: la plataforma y la landing entran SOLO con
# usuario nominal (usuario + clave). El genérico 20000000000 y el PIN de 8
# dígitos dejan de funcionar. Son reversibles por variable de entorno para una
# emergencia (mientras no exista recuperación de clave por mail): poner
# LOGIN_GENERICO=1 o PIN_ENTORNOS_HABILITADO=1 los vuelve a encender.
LOGIN_GENERICO_HABILITADO = _bandera("LOGIN_GENERICO")
PIN_LANDING_HABILITADO = _bandera("PIN_ENTORNOS_HABILITADO")


def verificar_pin(texto) -> bool:
    """Compara solo los dígitos de lo tecleado (un espacio o un guion no
    lo invalidan) en tiempo constante."""
    digitos = "".join(ch for ch in (texto or "") if ch.isdigit())
    return bool(digitos) and hmac.compare_digest(digitos, PIN_LANDING)


def cookies_seguras(entorno: str | None = None, http_en_pruebas: str | None = None,
                    en_render: str | None = None) -> bool:
    """¿Las cookies de sesión llevan la marca de conexión segura (y se manda HSTS)?

    Siempre en demo y prod; en pruebas también, salvo que el arnés de tests
    (que habla HTTP) pida lo contrario con COOKIES_HTTP_EN_PRUEBAS=1. Esa
    variable se ignora en demo y prod. En local va apagada (HTTP).

    Y siempre que la app corra en Render, que sirve todo por HTTPS y pone la
    variable RENDER en cada servicio: ahí la marca va aunque ENTORNO falte o
    esté mal escrito, y la variable del arnés no la apaga."""
    e = ENTORNO if entorno is None else entorno
    if e in ("demo", "prod"):
        return True
    r = os.getenv("RENDER") if en_render is None else en_render
    if (r or "").strip().lower() == "true":
        return True
    if e == "pruebas":
        v = os.getenv("COOKIES_HTTP_EN_PRUEBAS") if http_en_pruebas is None else http_en_pruebas
        return (v or "").strip() != "1"
    return False
