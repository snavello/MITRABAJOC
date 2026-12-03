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
    "pruebas": "https://pruebas.micolmena.com.ar",
    "demo": "https://demo.micolmena.com.ar",
}


def url_publica():
    """El origen público del entorno: la variable URL_PUBLICA si está fijada
    (sin barra final), si no la de `URLS`, si no "" (local)."""
    return (os.getenv("URL_PUBLICA", "").strip() or URLS.get(ENTORNO, "")).rstrip("/")


# Direcciones de Render con las que nacieron los dos servicios. Siguen en la
# lista de hosts aceptados, pero un pedido que llega por una de ellas se
# reenvía a la dirección pública del entorno (`reenvio_de_host`).
HOSTS_ANTERIORES = ("mitrabajo-pruebas.onrender.com", "mitrabajo.onrender.com")


def _nombre_de_host(texto):
    """El nombre de host de una URL o de una cabecera `Host`, en minúsculas y
    sin esquema, puerto ni ruta."""
    return (texto or "").strip().lower().split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0]


def reenvio_de_host(host_cabecera):
    """Origen público al que se reenvía un pedido que llegó por una de las
    direcciones anteriores de Render, o "" si se atiende donde llegó.

    Solo en los entornos desplegados, y solo si el entorno tiene una dirección
    pública que no sea, a su vez, una de las anteriores (así nunca se reenvía
    en círculo). `REENVIO_HOST_ANTERIOR=0` lo apaga sin tocar código."""
    if ENTORNO not in ("pruebas", "demo", "prod"):
        return ""
    if os.getenv("REENVIO_HOST_ANTERIOR", "").strip().lower() in ("0", "no", "off", "false"):
        return ""
    if _nombre_de_host(host_cabecera) not in HOSTS_ANTERIORES:
        return ""
    destino = url_publica()
    if not destino.startswith("https://") or _nombre_de_host(destino) in HOSTS_ANTERIORES:
        return ""
    return destino


def hosts_permitidos():
    """Nombres de host con los que la app acepta pedidos en los entornos
    desplegados: los de `URLS` (el dominio propio de cada entorno), las
    direcciones de Render de los dos servicios y los que se sumen en la
    variable HOSTS_PERMITIDOS (separados por coma)."""
    nombres = {u.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower() for u in URLS.values()}
    nombres.update(HOSTS_ANTERIORES)
    nombres.update(("pruebas.micolmena.com.ar", "demo.micolmena.com.ar"))
    # Nombres que no son de un dominio ajeno: local y el cliente de pruebas.
    nombres.update(("localhost", "127.0.0.1", "testserver"))
    publica = os.getenv("URL_PUBLICA", "").strip()
    if publica:
        nombres.add(publica.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].lower())
    for n in os.getenv("HOSTS_PERMITIDOS", "").split(","):
        if n.strip():
            nombres.add(n.strip().lower())
    return nombres


def host_permitido(host_cabecera):
    """¿Se acepta el `Host` del pedido? Solo se exige en los entornos
    desplegados; en local se acepta todo."""
    if ENTORNO not in ("pruebas", "demo", "prod"):
        return True
    host = (host_cabecera or "").strip().lower().split(":", 1)[0]
    return host in hosts_permitidos()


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
