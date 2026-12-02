"""Normalización de las fotos de los modelos de diseño (PLAN_TEMAS.md, D5).

Puro: recibe bytes y devuelve bytes. Toda foto que entra a la biblioteca
sale de acá en DOS versiones del mismo tamaño: la **normalizada**, en escala
de grises, con los niveles estirados (el 2% más oscuro y el 2% más claro se
recortan), el brillo medio llevado a un valor fijo y el lado largo acotado;
y la **original en color**, tal cual vino (solo orientada y acotada al mismo
lado largo). Con la normalizada el color lo pone cada modelo al mostrarla
(duotono, velos, fundidos), con su paleta o la del sindicato: así dos fotos
sacadas con luz muy distinta quedan parejas y ninguna rompe los efectos
difusos o luminosos del diseño. La de color existe porque los sindicatos
pidieron verlas a veces en color (2026-10-29): cada uno elige, por modelo,
cuánto color mostrar (`SATURACIONES`), y la pantalla funde la de color sobre
la normalizada con esa opacidad. Nunca se elige por foto: es un ajuste del
sindicato que vale para la foto que tenga de portada.

**Un solo lugar para las reglas de imagen de portada** (2026-11-06): el
formato aceptado, los tamaños y los niveles de color salen de las constantes
de este archivo, y las dos pantallas que suben fotos (`/plataforma` ->
Biblioteca de fotos y `/admin` -> Apariencia) leen sus textos de ayuda y los
topes del JS de `reglas()`: ningún número se repite a mano en una plantilla.
"""
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

import imagenes
from imagenes import PIXELES_MAXIMOS

LADO_MAXIMO = 1600      # px del lado largo: alcanza para una portada de escritorio
LADO_MINIMO = 600       # una foto más chica se vería pixelada como fondo
BRILLO_MEDIO = 0.46     # luminancia media buscada (0 a 1), la de las fotos de muestra
RECORTE = 2             # % que se recorta en cada punta del histograma
CALIDAD = 82            # webp de la normalizada
CALIDAD_COLOR = 85      # webp de la original en color (se ve sin velo: un poco más)
MAX_BYTES = 8 * 1024 * 1024
MAX_MB = MAX_BYTES // (1024 * 1024)
FORMATOS = "JPG, PNG o WEBP"      # lo que se le dice a la persona
# Para el selector de archivos del navegador (el que decide es `normalizar`).
ACCEPT = "image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"

# Cuánto color muestra el sindicato sobre la normalizada: 0 = la normalizada
# sola (la de siempre, teñida por el modelo), 100 = la original a todo color,
# y en el medio la de color fundida con esa opacidad sobre la normalizada,
# así el tinte del modelo sigue abajo. Se guarda el número; la etiqueta es
# de la pantalla.
SATURACIONES = (
    (0, "Normalizada"),
    (25, "25 % de color"),
    (50, "50 % de color"),
    (75, "75 % de color"),
    (100, "Full color"),
)
SATURACION_DEFECTO = 0


class FotoInvalida(ValueError):
    """La foto no se puede usar; el mensaje se muestra tal cual."""


def reglas() -> dict:
    """Las reglas de la foto de portada, para las plantillas y su JS: así el
    texto de ayuda y los topes del navegador no repiten ningún número."""
    return {"max_mb": MAX_MB, "max_bytes": MAX_BYTES, "lado_minimo": LADO_MINIMO,
            "lado_maximo": LADO_MAXIMO, "formatos": FORMATOS, "accept": ACCEPT,
            "saturaciones": SATURACIONES}


def saturacion_valida(valor):
    """El nivel del catálogo que nombra `valor` (texto o número), o None."""
    try:
        n = int(str(valor).strip().rstrip("%").strip())
    except (TypeError, ValueError):
        return None
    return n if n in {nivel for nivel, _ in SATURACIONES} else None


def normalizar(datos: bytes) -> dict:
    """Devuelve {"datos", "mime", "ancho", "alto", "datos_color", "mime_color"}:
    la foto normalizada (gris) y la original en color, las dos del mismo
    tamaño y con la misma orientación, así una se funde sobre la otra.

    Lanza FotoInvalida si no es una imagen, es muy chica o muy pesada."""
    if not datos:
        raise FotoInvalida("No llegó ninguna foto.")
    if len(datos) > MAX_BYTES:
        raise FotoInvalida(f"La foto pesa más de {MAX_MB} MB.")
    try:
        imagen = imagenes.abrir_imagen(datos, imagenes.FORMATOS_FOTO)
        # Los píxeles se miran ANTES de decodificar (como en imagenes.py): un
        # PNG liso de 11.000 x 11.000 pesa poco y ocupa 600 MB al abrirlo. Ahora
        # la ruta la usa también el Super Admin de cada sindicato.
        if imagen.width * imagen.height > PIXELES_MAXIMOS:
            raise FotoInvalida("La foto tiene demasiados píxeles: achicala antes de subirla.")
        imagen.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise FotoInvalida(f"No se pudo leer la imagen: subí un {FORMATOS}.") from e
    # La orientación que guardó el teléfono, antes de cualquier otra cosa.
    imagen = ImageOps.exif_transpose(imagen)
    if max(imagen.size) < LADO_MINIMO:
        raise FotoInvalida(f"La foto es muy chica: el lado largo tiene que medir al menos {LADO_MINIMO} px.")
    # Un solo achique para las dos versiones: así miden exactamente lo mismo
    # y el punto de interés vale para ambas.
    color = imagen.convert("RGB")
    color.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.LANCZOS)
    gris = color.convert("L")
    gris = ImageOps.autocontrast(gris, cutoff=RECORTE)
    gris = _llevar_brillo(gris, BRILLO_MEDIO)
    salida = BytesIO()
    gris.save(salida, "WEBP", quality=CALIDAD, method=6)
    salida_color = BytesIO()
    color.save(salida_color, "WEBP", quality=CALIDAD_COLOR, method=6)
    return {"datos": salida.getvalue(), "mime": "image/webp", "ancho": gris.width, "alto": gris.height,
            "datos_color": salida_color.getvalue(), "mime_color": "image/webp"}


def normalizar_imagen(datos: bytes) -> dict:
    """La versión NORMALIZADA (gris, niveles y brillo parejos, webp) de una
    imagen que ya está guardada en color: las fotos de Noticias y Beneficios
    (2026-10-29), que no tienen el tamaño mínimo de la biblioteca de portada
    porque son contenido, no fondo. Devuelve {"datos", "mime", "ancho",
    "alto"}; lanza FotoInvalida si no es una imagen."""
    if not datos:
        raise FotoInvalida("No hay imagen.")
    try:
        imagen = imagenes.abrir_imagen(datos)
        imagen.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise FotoInvalida("No se pudo leer la imagen.") from e
    imagen = ImageOps.exif_transpose(imagen)
    gris = imagen.convert("L")
    gris.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.LANCZOS)
    gris = ImageOps.autocontrast(gris, cutoff=RECORTE)
    gris = _llevar_brillo(gris, BRILLO_MEDIO)
    salida = BytesIO()
    gris.save(salida, "WEBP", quality=CALIDAD, method=6)
    return {"datos": salida.getvalue(), "mime": "image/webp", "ancho": gris.width, "alto": gris.height}


def brillo_medio(imagen: Image.Image) -> float:
    """Luminancia media de 0 a 1 (para los tests y la pantalla)."""
    hist = imagen.convert("L").histogram()
    total = sum(hist) or 1
    return sum(i * n for i, n in enumerate(hist)) / total / 255


def _llevar_brillo(gris: Image.Image, objetivo: float) -> Image.Image:
    """Corrección gamma para que la media quede cerca del objetivo, sin
    tocar los extremos (el negro sigue negro y el blanco sigue blanco)."""
    import math
    # Una pasada alcanza en una foto común; con histogramas muy partidos
    # (mucha sombra y mucho cielo) hacen falta dos o tres.
    for _ in range(4):
        media = min(0.95, max(0.05, brillo_medio(gris)))
        if abs(media - objetivo) < 0.02:
            break
        gamma = math.log(objetivo) / math.log(media)
        gris = gris.point([round(255 * ((i / 255) ** gamma)) for i in range(256)])
    return gris
