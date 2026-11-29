"""Recursos del proyecto en la landing /entornos: la documentación (planes,
guías, videos, capturas, enlaces) catalogada en un solo lugar, cada pieza
con miniatura, descripción de una línea y fecha, ordenada de la más nueva
a la más vieja. Pedido de Sd (2026-09-07): los documentos estaban
repartidos entre el celular, la nube y la PC, y eso no escala.

Dos orígenes, una sola lista:

- **Del repositorio** (SEMILLA, abajo): archivos versionados en
  `recursos/` con su miniatura al lado. Viajan con el código a cualquier
  entorno, no hay que sembrarlos y no se pierden si se regenera o se clona
  la base. Se agregan con un commit (y una entrada acá).
- **Subidos desde la landing**: bytes en la base (tabla Recurso de db.py),
  igual que los logos y los adjuntos -- en Render no hay disco persistente.
  La miniatura la arma el navegador al subir (imágenes y videos) o la elige
  quien sube; sin miniatura, la landing dibuja una portada con el título.

Quién ve y quién sube. La landing entera (entornos y recursos) está
detrás del PIN de entorno.PIN_LANDING: son documentos internos (modelo
económico, plan de cuentas) en un host público. El PIN se ingresa una vez
por dispositivo y deja un "pase" firmado en una cookie de 30 días, que es
lo que abrir, subir y quitar recursos exigen. NO es una sesión de rol
(COOKIES_POR_ROL en main.py): no se renueva por actividad ni vence a los
15 minutos, porque no abre ningún panel -- solo esta landing. Una sesión
de plataforma vigente también vale.
"""
import hashlib
import hmac
import mimetypes
import time
from datetime import date
from pathlib import Path

import fechas
import auth

CARPETA = Path(__file__).resolve().parent / "recursos"

# Tope de lo que se sube desde la landing. Un video de difusión pesa 10-15
# MB; el tope deja margen sin que un archivo pueda tumbar el servicio
# (Starlette lo recibe en disco temporal, pero la base lo guarda entero).
TAMANIO_MAX = 30 * 1024 * 1024

COOKIE_PASE = "pase_entornos"
PASE_SEGUNDOS = 30 * 24 * 3600

# Tipos con los que la landing elige ícono, portada y cómo se sirve el
# archivo. "archivo" es el genérico (Word, Excel, zip...).
TIPOS = {
    "html": "Página", "pdf": "PDF", "imagen": "Imagen", "video": "Video",
    "audio": "Audio", "enlace": "Enlace", "archivo": "Archivo",
}

# Recursos que viven en el repositorio. `clave` es la parte de la URL
# (/recursos/{clave}/archivo) y no cambia aunque cambie el título; `fecha`
# es la del documento, no la del commit; `fragmento` es la ancla o pestaña
# con la que conviene abrirlo. El archivo y la miniatura están en CARPETA.
# El MP4 del video de difusión viene de la rama
# claude/recibos-tramites-video-0v4zmo del repo MiTrabajo, donde quedó la
# composición (HyperFrames) para regenerarlo; acá va solo el render. El
# video "Panel de Control" (la Sala de mando en 20 s) se regenera desde
# disenos/video-panel-control/ (fuera de git, ver su LEEME.md); acá va la
# versión liviana del render. La
# documentación técnica se regenera con docs/generador/ (lee db.py, main.py
# y migrations/); su miniatura es una captura de la portada.
SEMILLA = [
    {
        "clave": "xsii-tutorial-bancaria",
        "titulo": "XSII para implementar La Bancaria",
        "descripcion": "Guía de uso de XSII para el equipo que implementa La Bancaria: 15 páginas con capturas reales "
                       "y datos inventados. La Guía y la barra de navegación, los estados, la ficha de una tarea, "
                       "pedir un dato por la Mesa, la carga asistida de seccionales, padrón y conceptos, "
                       "«Preguntame», el Tablero, el Mapa, los hitos y qué hacer cuando algo no sale como se espera. "
                       "Se regenera con docs/xsii/tutorial-bancaria/armar.py --recursos.",
        "fecha": date(2026, 11, 29),
        "archivo": "xsii-tutorial-bancaria.html",
        "miniatura": "xsii-tutorial-bancaria.jpg",
        "fragmento": "",
    },
    {
        "clave": "xsii-tutorial",
        "titulo": "XSII: tutorial paso a paso",
        "descripcion": "Cómo se sigue una implementación con XSII, con las pantallas reales y datos simulados de la "
                       "demo: la Guía y el Play, abrir una tarea, pedir un dato al sindicato, confirmar, un error, "
                       "completar a mano y deshacer, no aplica y posponer, el Tablero, el Mapa y el registro, y desde "
                       "el bloque 2 «Preguntame» (el asistente de lectura, con respuestas simuladas) y el reclamo de "
                       "un dato en la Mesa, y la carga de las seccionales y del padrón desde una planilla, con "
                       "preguntas frecuentes, y la carga de conceptos leyendo recibos de muestra, y desde el bloque 5 la vuelta a la Mesa: usar el archivo que sube el sindicato y marcar los hitos. Versión del bloque 5; crece con cada bloque. "
                       "Se regenera con docs/xsii/tutorial/armar.py.",
        "fecha": date(2026, 11, 28),
        "archivo": "xsii-tutorial.html",
        "miniatura": "xsii-tutorial.jpg",
        "fragmento": "",
    },
    {
        "clave": "plan-general-implementacion",
        "titulo": "Plan general de implementación",
        "descripcion": "El plan de referencia para poner en marcha Colm3na en cualquier sindicato: seis fases "
                       "(preparar, acordar, relevar, configurar, piloto e implementación total), con qué hace "
                       "el equipo y qué el sindicato, qué se entrega y cuándo se pasa a la siguiente; roles, "
                       "ritmo, la Mesa de implementación, datos para el alta, riesgos, indicadores y soporte. "
                       "12 hojas A4. Reemplaza a «Implementación en el sindicato» y al «Plan Maestro». "
                       "Fuente: docs/implementacion/plan-general.html.",
        "fecha": date(2026, 11, 14),
        "archivo": "colm3na-plan-general-implementacion.html",
        "miniatura": "colm3na-plan-general-implementacion.jpg",
        "fragmento": "",
    },
    {
        "clave": "documento-integrador",
        "titulo": "Colm3na, de punta a punta: documento integrador",
        "descripcion": "Para quien se suma al equipo o necesita ponerse al día: el ecosistema, actores y "
                       "módulos, ventajas, el mapa de las cuatro aplicaciones y /entornos, cada funcionalidad "
                       "con capturas reales (recibos, trámites, padrón, notificaciones, encuestas, "
                       "configuración y marca), el modelo técnico, la seguridad y la implementación. "
                       "Imprimible en A4. Se regenera con docs/integrador/armar.py.",
        "fecha": date(2026, 11, 12),
        "archivo": "colm3na-integrador.html",
        "miniatura": "colm3na-integrador.jpg",
        "fragmento": "",
    },
    {
        "clave": "instructivo-montaje",
        "titulo": "Instructivo de montaje: cuentas y entornos a nombre de XP",
        "descripcion": "Paso a paso para rearmar las cuentas de Colm3na a nombre de XP sin cortar nada: "
                       "AKG titular; SDN, ARS y GCF invitados (GCF como miembro de Claude Team). "
                       "Correo y dominio, GitHub, Render, Cloudflare, Anthropic, AWS y observabilidad, "
                       "los certificados de seguridad (HTTPS) paso a paso, con quién se sienta en cada "
                       "paso y el control final. Interno del equipo.",
        "fecha": date(2026, 10, 14),
        "archivo": "colm3na-instructivo-montaje.html",
        "miniatura": "colm3na-instructivo-montaje.jpg",
        "fragmento": "",
    },
    {
        "clave": "instructivo-montaje-pdf",
        "titulo": "Instructivo de montaje (PDF para imprimir)",
        "descripcion": "El mismo instructivo en A4, 39 páginas, para seguirlo en papel o adjuntarlo.",
        "fecha": date(2026, 10, 14),
        "archivo": "colm3na-instructivo-montaje.pdf",
        "miniatura": "",
        "fragmento": "",
    },
    {
        "clave": "tramites-bancaria-resumen",
        "titulo": "Trámites de La Bancaria en Colm3na: resumen (Word, 6 páginas)",
        "descripcion": "Para leer primero: lo que hay que saber, los sistemas que ya tiene el sindicato, la "
                       "propuesta de kit de inicio y las 81 gestiones del afiliado de un vistazo, cada una con "
                       "su código. Control de cambios activado. Fuente: docs/bancaria/generar_tramites_docx.js.",
        "fecha": date(2026, 10, 13),
        "archivo": "colm3na-tramites-bancaria-resumen.docx",
        "miniatura": "colm3na-tramites-bancaria-resumen.jpg",
        "fragmento": "",
    },
    {
        "clave": "tramites-bancaria-completo",
        "titulo": "Trámites de La Bancaria en Colm3na: catálogo completo (Word)",
        "descripcion": "Las 81 gestiones verificadas una por una: cómo se hacen hoy y con qué fuentes, cómo "
                       "las resuelve Colm3na (formulario, encadenados, área) y qué validar con el sindicato, "
                       "con un recuadro de observaciones por gestión. Para consultar por código desde el resumen.",
        "fecha": date(2026, 10, 13),
        "archivo": "colm3na-tramites-bancaria-completo.docx",
        "miniatura": "colm3na-tramites-bancaria-completo.jpg",
        "fragmento": "",
    },
    {
        "clave": "plan-implementacion-bancaria",
        "titulo": "Plan de implementación en La Bancaria: seis fases (borrador v0.2)",
        "descripcion": "La propuesta para consensuar con las autoridades: preparación, definición del plan, "
                       "relevamiento, configuración, piloto con 50 a 1.000 afiliados e implementación total, "
                       "con el entorno de prueba en la semana 4, responsables, datos e indicadores. 4 hojas A4.",
        "fecha": date(2026, 10, 11),
        "archivo": "colm3na-plan-implementacion-bancaria.html",
        "miniatura": "colm3na-plan-implementacion-bancaria.jpg",
        "fragmento": "",
    },
    {
        "clave": "plan-implementacion-bancaria-pdf",
        "titulo": "Plan de implementación en La Bancaria (PDF)",
        "descripcion": "El mismo plan v0.2 en PDF, 4 hojas A4, para imprimir o adjuntar.",
        "fecha": date(2026, 10, 11),
        "archivo": "colm3na-plan-implementacion-bancaria.pdf",
        "miniatura": "",
        "fragmento": "",
    },
    {
        "clave": "plan-implementacion-bancaria-word",
        "titulo": "Plan de implementación en La Bancaria (Word editable)",
        "descripcion": "El mismo plan v0.2 en Word, con control de cambios activado, para corregirlo "
                       "y devolverlo. Fuente: docs/bancaria/generar_docx.js.",
        "fecha": date(2026, 10, 11),
        "archivo": "colm3na-plan-implementacion-bancaria-v0.2.docx",
        "miniatura": "",
        "fragmento": "",
    },
    {
        "clave": "guia-reunion-bancaria",
        "titulo": "Guía de la reunión estratégica con las autoridades de La Bancaria (v0.2)",
        "descripcion": "Una hoja para conducir la reunión: orden del día de 90 minutos, lo que buscamos "
                       "acordar, funcionalidades prioritarias y datos disponibles para el alta de afiliados.",
        "fecha": date(2026, 10, 11),
        "archivo": "colm3na-guia-reunion-autoridades-bancaria.html",
        "miniatura": "colm3na-guia-reunion-autoridades-bancaria.jpg",
        "fragmento": "",
    },
    {
        "clave": "guia-reunion-bancaria-pdf",
        "titulo": "Guía de la reunión con La Bancaria (PDF)",
        "descripcion": "La misma hoja guía v0.2 en PDF, una hoja A4, para imprimir y llevar a la reunión.",
        "fecha": date(2026, 10, 11),
        "archivo": "colm3na-guia-reunion-autoridades-bancaria.pdf",
        "miniatura": "",
        "fragmento": "",
    },
    {
        "clave": "guia-reunion-bancaria-word",
        "titulo": "Guía de la reunión con La Bancaria (Word editable)",
        "descripcion": "La misma hoja guía v0.2 en Word, con control de cambios activado, para corregirla "
                       "y devolverla. Fuente: docs/bancaria/generar_docx.js.",
        "fecha": date(2026, 10, 11),
        "archivo": "colm3na-guia-reunion-autoridades-bancaria-v0.2.docx",
        "miniatura": "",
        "fragmento": "",
    },
    {
        "clave": "prompt-mapa-funcional",
        "titulo": "Prompt reutilizable: mapa funcional de un proyecto",
        "descripcion": "Para pegar en Claude Code en OTRO proyecto y construir su mapa funcional "
                       "(app, funcionalidad, pantalla, código, tablas y servicios, en Lista y Grafo), "
                       "con lo aprendido acá y lo que ya se sabe que no sirve. Botón para copiarlo. "
                       "Fuente: docs/prompts/MAPA_FUNCIONAL.md; el de Colm3na está en la pestaña Mapa funcional.",
        "fecha": date(2026, 9, 30),
        "archivo": "prompt-mapa-funcional.html",
        "miniatura": "prompt-mapa-funcional.jpg",
        "fragmento": "",
    },
    {
        "clave": "relevamiento-sindicatos-resumen-ejecutivo",
        "titulo": "Resumen ejecutivo: cuánto de lo que prestan los sindicatos cubre Colm3na",
        "descripcion": "Tres páginas para dirección, socios e inversores: 47 sindicatos y 715 "
                       "servicios relevados, 75 % cubiertos por Colm3na (versión actual + ola de "
                       "bajo esfuerzo), vacancia digital por gremio y diez sindicatos en detalle. "
                       "Imprimible; también en PDF (relevamiento-sindicatos-resumen-ejecutivo.pdf).",
        "fecha": date(2026, 9, 26),
        "archivo": "relevamiento-sindicatos-resumen-ejecutivo.html",
        "miniatura": "relevamiento-sindicatos-resumen-ejecutivo.jpg",
        "fragmento": "",
    },
    {
        "clave": "relevamiento-sindicatos",
        "titulo": "Relevamiento de servicios sindicales: 47 gremios, 715 servicios, 34 propuestas",
        "descripcion": "Informe interactivo: hallazgos, cobertura de Colm3na (hoy, corto plazo, "
                       "potencial) por sindicato y por servicio, 34 propuestas de funcionalidad con "
                       "diseño y evidencia, fichas de cada sindicato y matriz. La planilla con los "
                       "mismos datos está en relevamiento-sindicatos-planilla.xlsx.",
        "fecha": date(2026, 9, 26),
        "archivo": "relevamiento-sindicatos.html",
        "miniatura": "relevamiento-sindicatos.jpg",
        "fragmento": "",
    },
    {
        "clave": "relevamiento-sindicatos-planilla",
        "titulo": "Planilla del relevamiento de servicios sindicales",
        "descripcion": "Excel con las 34 propuestas, las 47 fichas, los 715 servicios con modalidad "
                       "y cobertura, la cobertura por sindicato y la matriz sindicato × propuesta.",
        "fecha": date(2026, 9, 26),
        "archivo": "relevamiento-sindicatos-planilla.xlsx",
        "miniatura": "",
        "fragmento": "",
    },
    {
        "clave": "anatomia-analisis-inteligente",
        "titulo": "Anatomía del análisis inteligente: IA, aprendizaje y reglas (caso Marina)",
        "descripcion": "Diagrama animado y educativo del recorrido de un recibo, bloque por bloque: "
                       "qué hace cada uno, qué datos maneja y cómo se ve con un caso real de "
                       "bancarios (grilla oficial de agosto 2026). Portada con el recibo y "
                       "controles de reproducción. Para el equipo y para el sindicato.",
        "fecha": date(2026, 9, 26),
        "archivo": "anatomia-analisis-inteligente.html",
        "miniatura": "anatomia-analisis-inteligente.jpg",
        "fragmento": "",
    },
    {
        "clave": "video-panel-de-control",
        "titulo": "Video: Panel de Control, la arquitectura en 20 segundos",
        "descripcion": "La Sala de mando en movimiento, al ritmo del tango del proyecto: un recibo "
                       "de punta a punta, el vuelo 3D por el camino de un cambio y las cajas que se "
                       "amplían. Pieza de venta, sin locución.",
        "fecha": date(2026, 9, 22),
        "archivo": "colm3na-panel-de-control.mp4",
        "miniatura": "colm3na-panel-de-control.jpg",
        "fragmento": "",
    },
    {
        # Una página de la app, no un archivo: el esquema físico vivo
        # (esquema.py + templates/esquema.html) con los indicadores de este
        # entorno. `url` en vez de `archivo` = recurso de tipo enlace.
        "clave": "sala-de-mando",
        "titulo": "Sala de mando: el esquema físico de la plataforma, en vivo",
        "descripcion": "Quién entra, por dónde, qué lee el recibo, dónde se guarda, quién mira y a quién avisa. Con los indicadores reales de este entorno, el semáforo de Grafana y tres recorridos animados para contarlo.",
        "fecha": date(2026, 9, 21),
        "url": "/entornos/esquema",
    },
    {
        "clave": "observabilidad",
        "titulo": "Observabilidad: cómo nos enteramos de que algo falla",
        "descripcion": "Qué mira cada herramienta (uptime, errores, métricas), qué avisa por mail, cómo se ve en la pestaña de Entornos, qué hacer ante un aviso y el procedimiento para replicarlo en Demo y Producción.",
        "fecha": date(2026, 9, 20),
        "archivo": "observabilidad.html",
        "miniatura": "observabilidad.jpg",
        "fragmento": "",
    },
    {
        "clave": "bitacora",
        "titulo": "Bitácora del proyecto",
        "descripcion": "Qué se hizo cada día, con qué herramienta (Chat, Code, Cowork) y "
                       "dónde está el detalle. Se regenera desde BITACORA.md con generar_bitacora.py.",
        "fecha": date(2026, 9, 17),
        "archivo": "bitacora.html",
        "miniatura": "bitacora.jpg",
        "fragmento": "",
    },
    {
        "clave": "motor-recibos",
        "titulo": "Motor de recibos: de la foto al veredicto",
        "descripcion": "Cómo se lee y se valida un recibo hoy, qué falla, y qué cambia con "
                       "el motor v2: tres lecturas, confianza por renglón y enmascarado.",
        "fecha": date(2026, 9, 13),
        "archivo": "motor-recibos.html",
        "miniatura": "motor-recibos.jpg",
        "fragmento": "",
    },
    {
        "clave": "anexo-servicios-mensuales",
        "titulo": "Anexo Servicios Mensuales",
        "descripcion": "Costo mensual aproximado de operar la plataforma: Render, Postgres, "
                       "S3, IA por uso, licencias y operación, con fuentes y titularidad.",
        "fecha": date(2026, 9, 7),
        "archivo": "anexo-servicios-mensuales.html",
        "miniatura": "anexo-servicios-mensuales.jpg",
        "fragmento": "",
    },
    {
        "clave": "documentacion-tecnica",
        "titulo": "Documentación técnica",
        "descripcion": "Funcionalidades por rol, arquitectura con diagramas, componentes y rutas, "
                       "y el modelo de datos completo. Generada del código.",
        "fecha": date(2026, 9, 7),
        "archivo": "documentacion-tecnica.html",
        "miniatura": "documentacion-tecnica.jpg",
        "fragmento": "",
    },
    {
        "clave": "plan-maestro",
        "titulo": "Plan Maestro Colm3na (reemplazado)",
        "descripcion": "Reemplazado por el Plan general de implementación. Quién es quién, hitos con "
                       "fecha y tareas semana a semana de la primera implementación (La Bancaria).",
        "fecha": date(2026, 9, 7),
        "archivo": "colm3na-plan-maestro.html",
        "miniatura": "colm3na-plan-maestro.jpg",
        "fragmento": "",
    },
    {
        "clave": "plan-implementacion-sindicato",
        "titulo": "Plan de implementación en el sindicato (reemplazado)",
        "descripcion": "Reemplazado por el Plan general de implementación. Estrategia, plan por "
                       "etapas con checklist, formularios de relevamiento y registro de decisiones.",
        "fecha": date(2026, 9, 4),
        "archivo": "colm3na-plan-implementacion-sindicato.html",
        "miniatura": "colm3na-plan-implementacion-sindicato.jpg",
        "fragmento": "#estrategia",
    },
    {
        "clave": "video-recibos-tramites",
        "titulo": "Video: tu recibo y tus trámites, en tu bolsillo",
        "descripcion": "Pieza de difusión para afiliados (55 s) sobre la verificación "
                       "del recibo y los trámites on line, en criollo.",
        "fecha": date(2026, 9, 5),
        "archivo": "mi-trabajo-recibos-tramites.mp4",
        "miniatura": "mi-trabajo-recibos-tramites.jpg",
        "fragmento": "",
    },
]


# ---------- Tipo, fechas y tamaños ----------
def tipo_de(mime: str, nombre: str = "", url: str = "") -> str:
    """Clasifica por el MIME que declaró el navegador y, si no alcanza, por
    la extensión. Un enlace sin archivo es "enlace"."""
    if url and not nombre:
        return "enlace"
    mime = (mime or "").split(";")[0].strip().lower()   # sin "; charset=..."
    if not mime or mime == "application/octet-stream":
        mime = mimetypes.guess_type(nombre or "")[0] or ""
    if mime in ("text/html", "application/xhtml+xml"):
        return "html"
    if mime == "application/pdf":
        return "pdf"
    if mime.startswith("image/"):
        return "imagen"
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "archivo"


def mime_de(mime: str, nombre: str) -> str:
    """MIME para servir el archivo: el declarado, o el de la extensión. Las
    páginas se sirven siempre como text/html con charset (los documentos
    exportados desde Claude son UTF-8)."""
    mime = (mime or "").lower()
    if not mime or mime == "application/octet-stream":
        mime = mimetypes.guess_type(nombre or "")[0] or "application/octet-stream"
    if mime in ("text/html", "application/xhtml+xml"):
        return "text/html; charset=utf-8"
    return mime


MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def fecha_legible(d: date) -> str:
    return f"{d.day} {MESES[d.month - 1]} {d.year}"


def tamanio_legible(n: int) -> str:
    if not n:
        return ""
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} KB"
    return f"{n / (1024 * 1024):.1f} MB".replace(".0 MB", " MB")


def leer_fecha(texto: str) -> date:
    """La fecha del formulario (AAAA-MM-DD); vacía o inválida = hoy."""
    try:
        return date.fromisoformat((texto or "").strip())
    except ValueError:
        return fechas.hoy()


def normalizar_fragmento(texto: str) -> str:
    """"estrategia" o "#estrategia" -> "#estrategia"; vacío queda vacío."""
    texto = (texto or "").strip()
    if not texto:
        return ""
    return texto if texto.startswith("#") else "#" + texto


# ---------- Pase (el PIN de la landing, una vez por dispositivo) ----------
def crear_pase() -> str:
    """Token "vence.firma": el vencimiento absoluto (30 días) firmado con
    SESSION_SECRET. Distinto de auth.crear_sesion a propósito: aquel vence
    por inactividad y se renueva en cada request
    (main.renovar_sesion_por_actividad); este se emite una vez y dura lo
    que dura. Sin base64 para que la cookie no lleve '=' ni comillas."""
    vence = int(time.time()) + PASE_SEGUNDOS
    return f"{vence}.{_firma_pase(vence)}"


def _firma_pase(vence: int) -> str:
    return hmac.new(auth.SECRETO.encode(), f"recursos:{vence}".encode(), hashlib.sha256).hexdigest()[:32]


def pase_valido(token: str) -> bool:
    if not token or "." not in token:
        return False
    vence, firma = token.split(".", 1)
    if not vence.isdigit() or not hmac.compare_digest(firma, _firma_pase(int(vence))):
        return False
    return time.time() < int(vence)


# ---------- Catálogo ----------
def _sello(ruta: Path) -> str:
    """Mismo criterio que main._sello_static: mtime + tamaño, para que la
    miniatura cacheada se renueve si el archivo cambia."""
    try:
        st = ruta.stat()
        return f"{int(st.st_mtime)}-{st.st_size}"
    except OSError:
        return "0"


def del_repositorio() -> list[dict]:
    """Los recursos versionados, con el mismo formato que los de la base."""
    lista = []
    for item in SEMILLA:
        if item.get("url"):                      # una página de la app, sin archivo
            f = _ficha(ref=item["clave"], origen="repo", titulo=item["titulo"],
                       descripcion=item["descripcion"], fecha=item["fecha"], tipo="enlace",
                       url=item["url"], nombre_archivo="", tamanio=0,
                       fragmento=item.get("fragmento", ""), miniatura_url="")
            f["href"] = item["url"]
            f["portada"] = "en vivo"
            lista.append(f)
            continue
        ruta = CARPETA / item["archivo"]
        mini = CARPETA / item["miniatura"] if item.get("miniatura") else None
        tamanio = ruta.stat().st_size if ruta.exists() else 0
        lista.append(_ficha(
            ref=item["clave"], origen="repo", titulo=item["titulo"],
            descripcion=item["descripcion"], fecha=item["fecha"],
            tipo=tipo_de("", item["archivo"]), url="", nombre_archivo=item["archivo"],
            tamanio=tamanio, fragmento=item.get("fragmento", ""),
            miniatura_url=(f"/recursos/{item['clave']}/miniatura?v={_sello(mini)}"
                           if mini and mini.exists() else ""),
        ))
    return lista


def del_repositorio_por_clave(clave: str) -> dict | None:
    """Ruta del archivo y de la miniatura de un recurso del repositorio."""
    for item in SEMILLA:
        if item["clave"] == clave and item.get("archivo"):
            return {
                "ruta": CARPETA / item["archivo"],
                "nombre_archivo": item["archivo"],
                "mime": mime_de("", item["archivo"]),
                "miniatura": (CARPETA / item["miniatura"]) if item.get("miniatura") else None,
            }
    return None


def texto_portada(tipo: str, url: str, nombre_archivo: str) -> str:
    """Lo que la tarjeta escribe grande cuando no hay miniatura: el host de
    un enlace, la extensión de un archivo, o el tipo. El título ya va
    debajo, repetirlo en la portada era ruido."""
    if url and not nombre_archivo:
        try:
            return url.split("//", 1)[1].split("/", 1)[0].removeprefix("www.")
        except IndexError:
            return "enlace"
    ext = Path(nombre_archivo).suffix.lstrip(".").upper() if nombre_archivo else ""
    return ext or TIPOS.get(tipo, "Archivo").upper()


def _ficha(ref, origen, titulo, descripcion, fecha, tipo, url, nombre_archivo,
           tamanio, fragmento, miniatura_url) -> dict:
    return {
        "portada": texto_portada(tipo, url, nombre_archivo),
        "ref": ref, "origen": origen, "titulo": titulo, "descripcion": descripcion,
        "fecha": fecha, "fecha_legible": fecha_legible(fecha), "fecha_iso": fecha.isoformat(),
        "tipo": tipo, "tipo_nombre": TIPOS.get(tipo, "Archivo"), "url": url,
        "nombre_archivo": nombre_archivo, "tamanio": tamanio,
        "tamanio_legible": tamanio_legible(tamanio), "fragmento": fragmento,
        "href": f"/recursos/{ref}/archivo{fragmento}", "miniatura_url": miniatura_url,
        # Solo lo que tiene archivo se baja: un enlace no tiene qué descargar.
        "descarga": f"/recursos/{ref}/archivo?descargar=1" if nombre_archivo else "",
    }


def catalogo() -> list[dict]:
    """Repositorio + base, de la fecha más nueva a la más vieja; a igual
    fecha, lo subido último va primero y lo del repositorio al final."""
    import db
    lista = del_repositorio()
    for r in db.listar_recursos():
        lista.append(_ficha(
            ref=str(r["id"]), origen="base", titulo=r["titulo"], descripcion=r["descripcion"],
            fecha=r["fecha"], tipo=r["tipo"], url=r["url"], nombre_archivo=r["nombre_archivo"],
            tamanio=r["tamanio"], fragmento=r["fragmento"],
            miniatura_url=f"/recursos/{r['id']}/miniatura" if r["miniatura_mime"] else "",
        ))
    # Los del repositorio no tienen id: 0 los deja detrás de los subidos con
    # la misma fecha.
    lista.sort(key=lambda x: (x["fecha"], int(x["ref"]) if x["ref"].isdigit() else 0), reverse=True)
    return lista
