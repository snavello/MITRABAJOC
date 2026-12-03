"""Modelos de ticket del módulo Eventos (PLAN_EVENTOS.md, E17 y E18).

El sindicato elige, por evento, con qué apariencia sale la entrada. Los modelos
son estilos del catálogo XSD (`.claude/skills/xsd/catalogo/`, los números son
los del concurso de diseño) llevados a la forma de un ticket, más «Gala», que
es el de siempre y el que vale por defecto.

Puro: no importa `db` ni nada de la app. La hoja de cada modelo vive en
`static/fiesta/tickets/<clave>.css`; acá está solo el catálogo, que es lo que
valida el servidor y lo que lista la pantalla de configuración. Un valor fuera
del catálogo no se guarda y, si aparece en la base, vale el por defecto (misma
regla que `temas.py`).
"""

GALA = "gala"

# clave -> datos. El orden es el que pidió SDN (2026-12-03) y es el orden en que
# se ofrecen. `numero`: el del catálogo XSD (0 = no viene del catálogo).
# `estilo`: el id del estilo en el catálogo, de donde salen colores, tipografía
# y firma. `foto`: si el modelo tiene variante con la foto del evento.
MODELOS = {
    GALA:                     {"numero": 0,   "nombre": "Gala",                         "estilo": "",                       "foto": True},
    "electrico-laguna":       {"numero": 162, "nombre": "Eléctrico laguna",             "estilo": "electrico-laguna",       "foto": True},
    "noticiero-indigo-claro": {"numero": 147, "nombre": "Noticiero índigo claro",       "estilo": "noticiero-indigo-claro", "foto": True},
    "oro-sueco":              {"numero": 116, "nombre": "Oro sueco",                    "estilo": "oro-sueco",              "foto": True},
    "pop-color-pleno":        {"numero": 21,  "nombre": "Pop",                          "estilo": "pop-color-pleno",        "foto": True},
    "precision":              {"numero": 102, "nombre": "Precisión",                    "estilo": "precision",              "foto": True},
    "aluminio":               {"numero": 114, "nombre": "Aluminio",                     "estilo": "aluminio",               "foto": True},
    "tapa-revista-gigante":   {"numero": 7,   "nombre": "Tapa",                         "estilo": "tapa-revista-gigante",   "foto": True},
    "impulso-voltio":         {"numero": 97,  "nombre": "Impulso",                      "estilo": "impulso-voltio",         "foto": True},
    "electrico-sobrio-fluor": {"numero": 158, "nombre": "Eléctrico sobrio con un flúor", "estilo": "electrico-sobrio-fluor", "foto": True},
    "cine-subtitulo":         {"numero": 26,  "nombre": "Cine",                         "estilo": "cine-subtitulo",         "foto": True},
    "estadio-led":            {"numero": 23,  "nombre": "Estadio",                      "estilo": "estadio-led",            "foto": True},
    "esfera-relojeria":       {"numero": 111, "nombre": "Esfera",                       "estilo": "esfera-relojeria",       "foto": True},
    "hipercoche":             {"numero": 101, "nombre": "Hipercoche",                   "estilo": "hipercoche",             "foto": True},
}


def es_valido(clave) -> bool:
    """¿Es una clave del catálogo? Vacío NO es válido: quien guarda manda la
    clave entera (el por defecto se llama `gala`)."""
    return isinstance(clave, str) and clave in MODELOS


def normalizar(clave) -> str:
    """La clave si está en el catálogo; si no (vacío, None, basura, un modelo
    que se sacó), el por defecto. Es lo que se usa al LEER de la base."""
    return clave if es_valido(clave) else GALA


def usa_foto(clave, quiere_foto: bool, hay_foto: bool) -> bool:
    """¿Este ticket se dibuja con la foto del evento? Hacen falta las tres
    cosas: que el modelo tenga variante con foto, que el evento la haya pedido
    y que haya una foto subida."""
    return bool(MODELOS[normalizar(clave)]["foto"] and quiere_foto and hay_foto)


def catalogo() -> list:
    """Los modelos en el orden en que se ofrecen, para la pantalla."""
    return [{"clave": c, "numero": d["numero"], "nombre": d["nombre"], "foto": d["foto"]}
            for c, d in MODELOS.items()]
